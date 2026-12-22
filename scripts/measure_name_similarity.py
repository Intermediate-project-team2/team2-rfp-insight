"""기관명, 사업명 fuzzy matching의 점수를 실제 공고로 재서 configs/의 min_name_similarity를 정한다.

실행: 실제 공고 100건을 적재한 DB에서
    python -m src load-documents --file data/processed/metadata_100.csv
    python scripts/measure_name_similarity.py
LLM을 부르지 않으므로 비용이 없다.

CASES는 V1 평가 질문에서 사람이 뽑은 (기관명, 사업명)과 정답 공고다. LLM이 넣을 법한 값으로 적었다.
"""

import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.config import load_settings  # noqa: E402
from src.db import crud  # noqa: E402
from src.db.database import create_engine, create_session_factory  # noqa: E402

# (이름, 기관명, 사업명, 정답 doc_id). 정답이 None이면 100건에 없는 공고다.
CASES: list[tuple[str, str | None, str | None, str | None]] = [
    # V1 평가 질문의 표현
    ("F01", "한국로봇산업진흥원", "온라인평가 체계 구축", "R073"),
    ("F02", None, "e나라도움 웹 접근성 컨설팅", "R092"),
    ("F03", "국립중앙의료원", "차세대 응급의료 상황관리시스템 구축", "R020"),
    ("F04", "조선대학교", "WeHub 구축", "R061"),
    ("F05", "한국해양조사협회", "항해용 간행물 품질관리 시스템 구축", "R099"),
    ("F06", None, "아이돌봄인력 인적성 검사 정보시스템 운영", "R068"),
    ("F07", "국민연금공단", "2024년 이러닝시스템 운영", "R021"),
    ("F08", "강릉어선안전국", None, "R045"),
    ("F08b", None, "강릉어선안전국", "R045"),
    ("F09", "전북대학교", "JST 공유대학 LRS 시스템 구축", "R059"),
    ("F10", "고려대학교", "차세대 포털·학사 정보시스템 구축", "R013"),
    ("S01", "한국로봇산업진흥원", "온라인평가 시스템", "R073"),
    ("S03", "국립중앙의료원", "응급의료 상황관리시스템 구축", "R020"),
    ("S04", "조선대학교", "WeHub 시스템", "R061"),
    ("S05", "한국해양조사협회", "항해용 간행물 품질검사", "R099"),
    ("S07", "경희대학교", "산학협력단 정보시스템 운영", "R012"),
    ("S08", "국민연금공단", "이러닝시스템 운영", "R021"),
    ("S09", "한국수자원공사", "수도사업장 사고분석솔루션 구축", "R084"),
    ("S10", "전북대학교", "xAPI 기반 LRS 시스템", "R059"),
    ("M01b", "전북대학교", "LRS 구축", "R059"),
    ("M02a", "한국로봇산업진흥원", "사업관리시스템 구축", "R073"),
    ("M02b", "조선대학교", "사업관리시스템 구축", "R061"),
    ("M03a", "국립중앙의료원", "상황관리시스템 구축", "R020"),
    ("M03b", "수협중앙회", "상황관리시스템 구축", "R045"),
    ("M04a", "한국재정정보원", "웹 접근성 컨설팅", "R092"),
    ("M04b", "한국수자원공사", "사고분석솔루션 구축", "R084"),
    ("M05a", "국민연금공단", "이러닝시스템", "R021"),
    ("M05b", "전북대학교", "LRS 시스템", "R059"),
    ("M06b", "경기도사회서비스원", "통합사회정보시스템 운영 지원", "R010"),
    ("M08a", "한국재정정보원", None, "R092"),
    ("M08b", "조선대학교", None, "R061"),
    ("M08c", "전북대학교", None, "R059"),
    ("M09a", "고려대학교", "차세대 정보시스템", "R013"),
    ("M09c", "서울시립대학교", "학업성취도 분석 시스템", "R040"),
    ("M10a", "서울특별시", "지도정보 플랫폼 고도화", "R042"),
    ("N03", "기초과학연구원", "극저온시스템", "R026"),
    ("N04", "국민연금공단", "이러닝시스템 운영 용역", "R021"),
    ("N05", "광주과학기술원", "학사시스템 기능개선", "R016"),
    ("N06", "한국철도공사", "운행정보기록 자동분석시스템 개량", "R095"),
    ("N07", "평택시", "버스정보시스템(BIS) 구축사업", "R009"),
    ("N08", "봉화군", "재난통합관리시스템 고도화", "R011"),
    ("N09", "울산", "버스정보시스템", "R047"),
    ("N10", "한국원자력연구원", "선량평가시스템 고도화", "R091"),
    # 띄어쓰기나 낱말이 정식 이름과 다른 경우
    ("H01", None, "강릉어선안전국 상황관제 구축", "R045"),
    ("H02", "수협", "어선안전조업국 관제시스템", "R045"),
    ("H03", None, "로봇산업진흥원 온라인 평가", "R073"),
    ("H04", "국민연금 공단", "이러닝 시스템 운영 사업", "R021"),
    ("H05", None, "응급의료 상황관리 시스템 구축 사업", "R020"),
    ("H06", None, "아이돌봄 인적성검사 시스템", "R068"),
    ("H07", "한국수자원공사", "사고분석 솔루션", "R084"),
    ("H08", None, "평택시 BIS 구축", "R009"),
    ("H09", "경희대", "산학협력단 정보시스템", "R012"),
    ("H10", None, "지도정보 플랫폼 고도화 사업", "R042"),
    # 100건에 없는 공고
    ("N01", "한국전력공사", "전력설비 관제시스템", None),
    ("N01b", "한국전력공사", None, None),
    ("X01", "서울교통공사", "승강장 안전문 교체", None),
    ("X02", None, "블록체인 기반 전자투표 시스템", None),
    ("X03", "한국도로공사", None, None),
    ("X04", "국방부", "차세대 전술통신 체계", None),
    ("X07", "한국전력공사", "관제시스템 구축", None),
    ("X08", None, "스마트시티 통합플랫폼 구축", None),
]


def best(match: crud.DocumentMatch) -> float:
    return max(value for value in (match.agency_similarity, match.project_name_similarity) if value is not None)


async def measure() -> int:
    settings = load_settings()
    if settings.database_url is None:
        print("FAIL: RFP_DATABASE_URL이 없습니다.", file=sys.stderr)
        return 1
    engine = create_engine(settings.database_url)
    found: list[tuple[float, str]] = []  # 정답 공고의 점수
    absent: list[tuple[float, str, str]] = []  # 없는 공고를 물었을 때 가장 높은 점수
    not_first: list[str] = []
    try:
        async with create_session_factory(engine)() as session:
            for name, agency, project_name, answer in CASES:
                # 기준값 없이 모든 공고의 점수를 본다.
                result = await crud.search_documents(
                    session, agency=agency, project_name=project_name, min_name_similarity=0.0, limit=200
                )
                if answer is None:
                    top = max(result.matches, key=best)
                    absent.append((best(top), name, top.document.doc_id))
                    continue
                if result.matches[0].document.doc_id != answer:
                    not_first.append(name)
                score = next(best(match) for match in result.matches if match.document.doc_id == answer)
                found.append((score, name))
    finally:
        await engine.dispose()

    found.sort()
    absent.sort(reverse=True)
    print(f"있는 공고 {len(found)}건: 정답이 맨 위가 아닌 경우 {len(not_first)}건 {not_first}")
    print("  점수가 낮은 순:", ", ".join(f"{name} {score:.2f}" for score, name in found[:8]))
    print(f"없는 공고 {len(absent)}건")
    print("  점수가 높은 순:", ", ".join(f"{name} {score:.2f}({doc_id})" for score, name, doc_id in absent))
    threshold = settings.document_search.min_name_similarity
    lost = [name for score, name in found if score < threshold]
    shown = [name for score, name, _ in absent if score >= threshold]
    print(f"지금 기준값 {threshold}: 놓치는 정답 {len(lost)}건 {lost}, 후보로 나오는 없는 공고 {len(shown)}건 {shown}")
    return 0


if __name__ == "__main__":
    sys.exit(asyncio.run(measure()))
