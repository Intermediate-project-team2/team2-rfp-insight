"""고객사 프로필 CSV의 적재(BACKLOG 14단계). CSV는 data/raw/clients_profiles.csv 하나이고 table 열로 어느 테이블의 행인지 구분한다.

열 이름과 값의 형식을 여기에 따로 적지 않는다. src/db/models.py의 컬럼(type, nullable, info)을 읽어 정하므로,
컬럼을 추가하면 models.py, revision, CSV의 열만 고치면 된다.
"""

import csv
import json
import re
from pathlib import Path

from pydantic import TypeAdapter, ValidationError
from sqlalchemy import Boolean, Column, Date, Integer
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.ext.asyncio import AsyncSession

from src.db import crud
from src.db.models import Base, Client
from src.services.document_service import CsvError, boolean, iso_date, positive_integer

# CSV의 table 값 → 그 행이 들어갈 Client의 relationship 이름. client는 고객사 자신이다.
CLIENT_TABLE = "client"
CHILD_TABLES = {"qualification": "qualifications", "project": "projects", "staff": "staff"}
LIST_SEPARATOR = ";"


def _models() -> dict[str, type[Base]]:
    relationships = Client.__mapper__.relationships
    return {CLIENT_TABLE: Client, **{table: relationships[name].mapper.class_ for table, name in CHILD_TABLES.items()}}


def _columns(model: type[Base]) -> list[Column]:
    """CSV에서 읽는 컬럼. DB가 매기는 순번(id)은 뺀다."""
    return [column for column in model.__table__.columns if column.identity is None]


def _check_text(column: Column, value: str) -> str:
    info = column.info
    if "choices" in info and value not in info["choices"]:
        raise ValueError(f"{', '.join(info['choices'])} 중 하나가 아닙니다")
    if "pattern" in info and not re.fullmatch(info["pattern"], value):
        raise ValueError(f"{info['example']}과 같은 형식이 아닙니다")
    return value


def _json(column: Column, value: str):
    try:
        parsed = json.loads(value)
    except json.JSONDecodeError:
        raise ValueError("JSON 형식이 아닙니다") from None
    if "schema" in column.info:
        try:
            TypeAdapter(column.info["schema"]).validate_python(parsed, strict=True)
        except ValidationError as error:
            first = error.errors()[0]
            where = ".".join(map(str, first["loc"]))
            raise ValueError(f"형식이 다릅니다. {where}: {first['msg']}") from None
    return parsed


def _convert_cell(column: Column, value: str):
    """CSV의 칸 하나를 컬럼의 type에 맞는 값으로 바꾼다. 틀리면 ValueError."""
    if isinstance(column.type, ARRAY):
        return [_check_text(column, item.strip()) for item in value.split(LIST_SEPARATOR) if item.strip()]
    if not value:
        if column.nullable:
            return None
        raise ValueError("값이 없습니다")
    if isinstance(column.type, Boolean):
        return boolean(value)
    if isinstance(column.type, Date):
        return iso_date(value)
    if isinstance(column.type, Integer):
        return positive_integer(value)
    if isinstance(column.type, JSONB):
        return _json(column, value)
    return _check_text(column, value)


def read_clients_csv(path: Path) -> list[dict]:
    """CSV를 고객사 목록으로 바꾼다. 고객사 하나는 clients의 컬럼과, relationship 이름(qualifications 등)마다 하위 행 목록을 가진다.

    틀린 곳이 하나라도 있으면 모두 모아 CsvError.
    """
    models = _models()
    known = {column.name for model in models.values() for column in _columns(model)}
    with path.open(encoding="utf-8-sig", newline="") as file:
        reader = csv.DictReader(file)
        missing = [name for name in ("table", *sorted(known)) if name not in (reader.fieldnames or [])]
        if missing:
            raise CsvError([f"필요한 열이 없습니다: {', '.join(missing)}"])
        raw_rows = list(reader)

    clients: dict[str, dict] = {}
    children: list[tuple[str, str, dict]] = []  # (오류에 쓸 이름, relationship 이름, 행)
    errors: list[str] = []
    for line, raw in enumerate(raw_rows, start=2):
        value = {name: (raw[name] or "").strip() for name in ("table", *known)}
        table = value["table"]
        label = f"{line}번째 줄({table} {value['client_id']})"
        if table not in models:
            errors.append(f"{label}: table, {', '.join(models)} 중 하나가 아닙니다 ({table})")
            continue
        columns = _columns(models[table])
        row: dict = {}
        for column in columns:
            try:
                row[column.name] = _convert_cell(column, value[column.name])
            except ValueError as error:
                shown = f" ({value[column.name]})" if value[column.name] else ""
                errors.append(f"{label}: {column.name}, {error}{shown}")
        # 행이 한 칸씩 밀린 CSV를 찾는다.
        for name in sorted(known - {column.name for column in columns}):
            if value[name]:
                errors.append(f"{label}: {name}, {table} 행에 쓰지 않는 열에 값이 있습니다 ({value[name]})")
        if table == CLIENT_TABLE:
            for column in columns:
                if not (column.primary_key or column.unique) or column.name not in row:
                    continue
                if any(client.get(column.name) == row[column.name] for client in clients.values()):
                    errors.append(f"{label}: {column.name}, 파일에 두 번 이상 있습니다 ({row[column.name]})")
            row.update({name: [] for name in CHILD_TABLES.values()})
            clients.setdefault(value["client_id"], row)
        else:
            children.append((label, CHILD_TABLES[table], row))

    if not clients:
        errors.append("고객사(table이 client인 행)가 한 건도 없습니다.")
    for label, relationship, row in children:
        client = clients.get(row.get("client_id"))
        if client is None:
            errors.append(f"{label}: client_id, 이 파일의 client 행에 없는 고객사입니다 ({row.get('client_id')})")
        else:
            client[relationship].append(row)
    if errors:
        raise CsvError(errors)
    return list(clients.values())


class ClientService:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def load(self, clients: list[dict]) -> None:
        """read_clients_csv의 결과로 고객사 테이블 전체를 바꾼다. CSV에서 지운 고객사와 하위 행은 DB에서도 없어진다."""
        await crud.replace_clients(self._session, clients)
        await self._session.commit()
