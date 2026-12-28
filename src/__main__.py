"""Run with python -m src check from the repository root.

계정 등록: python -m src add-consultant --email consultant1@example.com --name 김입찰
공고 적재: python -m src load-documents --file data/processed/metadata_100.csv
고객사 적재: python -m src load-clients --file data/raw/clients_profiles.csv
"""

import argparse
import asyncio
import csv
import getpass
import sys
from pathlib import Path

from sqlalchemy.exc import OperationalError

from .config import ConfigurationError, Settings, load_settings
from .db.database import create_engine, create_session_factory
from .db.migrate import upgrade_to_head
from .services.auth_service import AuthService, DuplicateEmailError, InvalidPasswordError
from .services.client_service import CHILD_TABLES, ClientService, read_clients_csv
from .services.document_service import CsvError, DocumentService, find_pdf, pdf_name, read_documents_csv


def check(env_file: Path | None) -> int:
    try:
        settings = load_settings(env_file)
        if not settings.data_dir.is_dir():
            raise ConfigurationError("RFP_DATA_DIR에 해당하는 디렉터리가 없습니다.")
    except (ConfigurationError, OSError, ValueError):
        # Do not print values, paths, or raw exception details from local settings.
        print("FAIL: 로컬 설정을 확인하세요 (환경파일, RFP_DATA_DIR, RFP_LOG_LEVEL, RFP_CONFIG_FILE과 설정 파일).", file=sys.stderr)
        return 1

    print("OK: Python 3.12 / 로컬 설정 / 설정 파일 / 데이터 디렉터리")
    print("외부 API 및 모델 연결: 검증 대상 아님")
    return 0


def read_database_settings(env_file: Path | None) -> Settings | None:
    """DB에 쓰는 명령이 함께 쓴다. 설정이 틀리면 이유를 출력하고 None."""
    try:
        settings = load_settings(env_file)
    except ConfigurationError:
        print("FAIL: 로컬 설정을 확인하세요 (환경파일, RFP_LOG_LEVEL, RFP_CONFIG_FILE과 설정 파일).", file=sys.stderr)
        return None
    if settings.database_url is None:
        print("FAIL: RFP_DATABASE_URL이 없습니다. .env.example을 참고해 설정하세요.", file=sys.stderr)
        return None
    return settings


def read_password() -> str | None:
    """화면에서 실행하면 두 번 입력받고, 아니면 표준 입력 한 줄을 읽는다. 다르게 입력하면 None."""
    if not sys.stdin.isatty():
        return sys.stdin.readline().rstrip("\r\n")
    password = getpass.getpass("비밀번호: ")
    return password if getpass.getpass("비밀번호 확인: ") == password else None


async def register(database_url: str, email: str, name: str, password: str) -> tuple[int, str]:
    # 서버와 같은 순서로 DB 구조를 최신으로 맞춘 뒤 등록한다.
    engine = create_engine(database_url)
    try:
        await upgrade_to_head(engine)
        async with create_session_factory(engine)() as session:
            consultant = await AuthService(session).add_consultant(email, name, password)
            return consultant.id, consultant.email
    finally:
        await engine.dispose()


def add_consultant(email: str, name: str, env_file: Path | None) -> int:
    if "@" not in email or not name.strip():
        print("FAIL: email과 이름을 확인하세요.", file=sys.stderr)
        return 1
    password = read_password()
    if password is None:
        print("FAIL: 두 비밀번호가 다릅니다.", file=sys.stderr)
        return 1
    settings = read_database_settings(env_file)
    if settings is None:
        return 1
    try:
        consultant_id, saved_email = asyncio.run(register(settings.database_url, email, name, password))
    except (DuplicateEmailError, InvalidPasswordError) as error:
        print(f"FAIL: {error}", file=sys.stderr)
        return 1
    except (OperationalError, OSError):
        print("FAIL: DB에 연결할 수 없습니다 (RFP_DATABASE_URL 확인).", file=sys.stderr)
        return 1
    print(f"OK: consultant_id={consultant_id} {saved_email} 등록")
    return 0


async def store_documents(database_url: str, rows: list[dict]) -> tuple[int, int]:
    # 서버와 같은 순서로 DB 구조를 최신으로 맞춘 뒤 적재한다.
    engine = create_engine(database_url)
    try:
        await upgrade_to_head(engine)
        async with create_session_factory(engine)() as session:
            return await DocumentService(session).load(rows)
    finally:
        await engine.dispose()


def read_csv(read, file: Path) -> list[dict] | None:
    """적재 명령이 함께 쓴다. read(file)의 결과를 돌려주고, CSV가 틀리면 틀린 곳을 모두 출력하고 None."""
    try:
        return read(file)
    except CsvError as error:
        print(f"FAIL: CSV에 틀린 곳이 {len(error.errors)}개 있어 적재하지 않았습니다.", file=sys.stderr)
        for line in error.errors:
            print(f"  {line}", file=sys.stderr)
    except (OSError, UnicodeDecodeError, csv.Error):
        print("FAIL: CSV 파일을 읽을 수 없습니다 (경로와 UTF-8 encoding 확인).", file=sys.stderr)
    return None


def load_documents(file: Path, env_file: Path | None) -> int:
    """CSV에 틀린 곳이 하나라도 있으면 모두 출력하고 아무것도 저장하지 않는다. PDF가 없는 공고는 저장하고 경고만 한다."""
    rows = read_csv(read_documents_csv, file)
    if rows is None:
        return 1
    settings = read_database_settings(env_file)
    if settings is None:
        return 1
    try:
        added, updated = asyncio.run(store_documents(settings.database_url, rows))
    except (OperationalError, OSError):
        print("FAIL: DB에 연결할 수 없습니다 (RFP_DATABASE_URL 확인).", file=sys.stderr)
        return 1
    print(f"OK: 공고 {len(rows)}건 적재 (새로 {added}, 갱신 {updated})")
    # 중복 공고는 대표 공고의 PDF를 보여 주므로 확인하지 않는다.
    originals = [row for row in rows if row["duplicate_of"] is None]
    without_pdf = [row for row in originals if find_pdf(settings.data_dir, row["file_name"]) is None]
    if without_pdf:
        print(f"WARN: PDF가 없는 공고 {len(without_pdf)}건. RFP_DATA_DIR의 raw/PDF/에 아래 파일을 두세요.", file=sys.stderr)
        for row in without_pdf:
            print(f"  {row['doc_id']}: {pdf_name(row['file_name'])}", file=sys.stderr)
    return 0


async def store_clients(database_url: str, clients: list[dict]) -> None:
    # 서버와 같은 순서로 DB 구조를 최신으로 맞춘 뒤 적재한다.
    engine = create_engine(database_url)
    try:
        await upgrade_to_head(engine)
        async with create_session_factory(engine)() as session:
            await ClientService(session).load(clients)
    finally:
        await engine.dispose()


def load_clients(file: Path, env_file: Path | None) -> int:
    """CSV에 틀린 곳이 하나라도 있으면 모두 출력하고 아무것도 저장하지 않는다. 적재하면 고객사 테이블 전체가 CSV의 내용으로 바뀐다."""
    clients = read_csv(read_clients_csv, file)
    if clients is None:
        return 1
    settings = read_database_settings(env_file)
    if settings is None:
        return 1
    try:
        asyncio.run(store_clients(settings.database_url, clients))
    except (OperationalError, OSError):
        print("FAIL: DB에 연결할 수 없습니다 (RFP_DATABASE_URL 확인).", file=sys.stderr)
        return 1
    counts = ", ".join(f"{table} {sum(len(client[name]) for client in clients)}행" for table, name in CHILD_TABLES.items())
    print(f"OK: 고객사 {len(clients)}곳 적재 ({counts})")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="RFP Insight 로컬 환경 점검 (외부 API 호출 없음)")
    commands = parser.add_subparsers(dest="command", required=True)
    check_parser = commands.add_parser("check", help="Python 버전과 로컬 설정 확인")
    check_parser.add_argument("--env-file", type=Path, help="선택할 환경변수 파일 경로")
    add_parser = commands.add_parser("add-consultant", help="login할 consultant 계정 등록. 비밀번호는 실행 후 입력")
    add_parser.add_argument("--email", required=True)
    add_parser.add_argument("--name", required=True)
    add_parser.add_argument("--env-file", type=Path, help="선택할 환경변수 파일 경로")
    load_parser = commands.add_parser("load-documents", help="공고 metadata CSV를 documents 테이블에 적재")
    load_parser.add_argument("--file", type=Path, required=True, help="데이터 파트가 만든 metadata CSV 경로")
    load_parser.add_argument("--env-file", type=Path, help="선택할 환경변수 파일 경로")
    clients_parser = commands.add_parser("load-clients", help="고객사 프로필 CSV로 고객사 테이블 4개의 내용을 바꿈")
    clients_parser.add_argument("--file", type=Path, required=True, help="data/raw/clients_profiles.csv 경로")
    clients_parser.add_argument("--env-file", type=Path, help="선택할 환경변수 파일 경로")
    args = parser.parse_args(argv)

    if sys.version_info[:2] != (3, 12):
        print("FAIL: Python 3.12 가상환경에서 실행하세요.", file=sys.stderr)
        return 1
    if args.command == "add-consultant":
        return add_consultant(args.email, args.name, args.env_file)
    if args.command == "load-documents":
        return load_documents(args.file, args.env_file)
    if args.command == "load-clients":
        return load_clients(args.file, args.env_file)
    return check(args.env_file)


if __name__ == "__main__":
    raise SystemExit(main())
