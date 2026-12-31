"""서버가 색인 CLI가 만든 Chroma 색인을 열어 검색기로 쓰는지 Docker와 외부 API 없이 검사한다.

임베딩은 DemoEmbeddings로 바꿔 끼우고, Chroma 서버 대신 디스크에 저장하는 client를 쓴다.
"""

import asyncio
import json
import sys
from dataclasses import replace
from unittest.mock import AsyncMock, MagicMock, Mock

import chromadb
import pytest

from src import main
from src.chunking.embedding_input import read_chunks
from src.config import ConfigurationError, ParentChildConfig, load_settings
from src.embeddings import openai_embeddings
from src.embeddings.demo_embeddings import DemoEmbeddings
from src.pipelines.rag import build_index
from src.retrieval.chroma_retriever import ChromaRetriever, ParentChildRetriever
from src.retrieval.factory import create_retriever, read_parents
from src.retrieval.sample_retriever import SampleRetriever
from src.vectorstore import chroma

CREATE_CLIENT = chroma.create_client

ROWS = [
    dict(chunk_id="R006#0000", doc_id="R006", duplicate_doc_ids=["R075"], org="가온시청", biz="스마트 가로등 통합관제",
         method="structure_v2", text="[가온시청 | 스마트 가로등 통합관제]\n사업 예산은 3억 5천만 원이다.",
         pages=[12, 13], page_start=12, page_end=13,
         # 본문의 "사업 예산은"은 12쪽, "3억 5천만 원이다."는 13쪽이다.
         spans=[["\n\n", 12, 40, 46], [" ", 13, 0, 11]]),
    dict(chunk_id="R947#0000", doc_id="R947", org="나래대학교", biz="학사정보시스템 고도화",
         method="structure_v2", text="[나래대학교 | 학사정보시스템 고도화]\n관리자 계정은 2단계 인증을 적용한다.",
         pages=[31], page_start=31, page_end=31),
]


@pytest.fixture
def embedded_models(monkeypatch):
    """실제 OpenAI 대신 DemoEmbeddings로 임베딩하고, 설정에서 받은 모델 이름을 모은다."""
    models = []

    def fake_openai(*, model, api_key, **local_options):
        models.append(model)
        return DemoEmbeddings()

    monkeypatch.setattr(openai_embeddings, "OpenAIEmbeddings", fake_openai)
    return models


@pytest.fixture
def settings(tmp_path, embedded_models):
    """설정 파일의 [chunking] path 위치에 청크 파일을 둔 설정."""
    env = tmp_path / "server.env"
    env.write_text("")
    settings = replace(load_settings(env), data_dir=tmp_path / "data")
    settings.chunk_file.parent.mkdir(parents=True)
    settings.chunk_file.write_text("\n".join(json.dumps(row, ensure_ascii=False) for row in ROWS), encoding="utf-8")
    return settings


@pytest.fixture
def client(tmp_path, monkeypatch):
    """Chroma 서버 대신 디스크에 저장하는 client. 색인 CLI와 서버가 닫아도 테스트에서 계속 쓸 수 있게 close만 바꾼다."""
    with chromadb.PersistentClient(path=str(tmp_path / "chroma")) as client:
        monkeypatch.setattr(client, "close", Mock())
        yield client


@pytest.fixture
def indexed(settings, client, monkeypatch):
    """색인 CLI를 문서에 적힌 그대로(--openai) 실행해 색인을 만든다."""
    monkeypatch.setattr(chroma, "create_client", lambda *_: client)
    monkeypatch.setattr(build_index, "load_settings", lambda: settings)
    monkeypatch.setattr(sys, "argv", ["build_index", "--openai"])
    build_index.main()
    client.close.reset_mock()
    return client


def test_server_opens_the_index_made_by_the_cli(settings, indexed, embedded_models):
    retriever = create_retriever(settings, indexed)

    assert isinstance(retriever, ChromaRetriever)
    hits = asyncio.run(retriever.retrieve("2단계 인증", doc_ids=["R947"], top_k=1))
    assert [(hit.chunk_id, hit.page_start, hit.page_end) for hit in hits] == [("R947#0000", 31, 31)]
    # 머리말은 빼고 본문만 돌려준다.
    assert hits[0].text == "관리자 계정은 2단계 인증을 적용한다."
    # 색인할 때와 서버가 열 때 모두 설정 파일의 모델을 쓴다.
    assert embedded_models == [settings.embedding.model] * 2


def test_search_results_carry_the_spans_of_the_chunk_file(settings, indexed):
    # 색인에는 spans가 없다. 서버가 시작할 때 읽은 청크 파일에서 chunk_id로 찾아 붙인다.
    retriever = create_retriever(settings, indexed)

    hits = asyncio.run(retriever.retrieve("사업 예산", doc_ids=["R006"], top_k=1))
    assert hits[0].spans == [("\n\n", 12, 40, 46), (" ", 13, 0, 11)]
    # 청크 파일에 spans가 없는 청크는 빈 리스트다.
    hits = asyncio.run(retriever.retrieve("2단계 인증", doc_ids=["R947"], top_k=1))
    assert hits[0].spans == []


def test_malformed_spans_stop_the_server(settings, indexed):
    # 색인 이름은 해시로 정하므로, 형식 검사가 색인을 열기 전에 실패하는지 본다.
    rows = [dict(ROWS[0], spans=[["\n\n", "12쪽", 40, 46]]), ROWS[1]]
    settings.chunk_file.write_text("\n".join(json.dumps(row, ensure_ascii=False) for row in rows), encoding="utf-8")

    with pytest.raises(ValueError, match="R006#0000"):
        create_retriever(settings, indexed)


def test_duplicate_notice_id_finds_the_representative_chunks(settings, indexed):
    retriever = create_retriever(settings, indexed)

    hits = asyncio.run(retriever.retrieve("사업 예산", doc_ids=["R075"], top_k=4))

    assert [hit.doc_id for hit in hits] == ["R006"]


def test_missing_index_is_reported(settings, client):
    with pytest.raises(chroma.IndexUnavailable, match="색인 없음"):
        create_retriever(settings, client)


def test_index_of_another_chunk_file_is_not_used(settings, indexed):
    # 청크 파일이 바뀌면 해시가 달라져 다른 이름의 색인을 찾는다.
    path = settings.chunk_file
    path.write_text(path.read_text(encoding="utf-8") + "\n", encoding="utf-8")

    with pytest.raises(chroma.IndexUnavailable, match="색인 없음"):
        create_retriever(settings, indexed)


def test_moved_chunk_file_uses_the_same_index(settings, indexed):
    # 색인 이름에는 경로가 아니라 내용의 해시가 들어간다. 파일을 옮기고 설정의 path만 바꾸면 다시 색인하지 않는다.
    moved = replace(settings, chunking=settings.chunking.model_copy(update={"path": "processed/chunks/moved-v1/chunks.jsonl"}))
    moved.chunk_file.parent.mkdir(parents=True)
    settings.chunk_file.rename(moved.chunk_file)

    retriever = create_retriever(moved, indexed)

    hits = asyncio.run(retriever.retrieve("2단계 인증", doc_ids=["R947"], top_k=1))
    assert [hit.chunk_id for hit in hits] == ["R947#0000"]


def test_another_config_selects_another_chunk_file(settings, indexed):
    # 내용이 다른 파일을 설정에 적으면 그 파일의 색인을 찾는다. 코드는 고치지 않는다.
    other = replace(settings, chunking=settings.chunking.model_copy(update={"path": "processed/chunks/other-v1/chunks.jsonl"}))
    other.chunk_file.parent.mkdir(parents=True)
    other.chunk_file.write_text(json.dumps(ROWS[0], ensure_ascii=False), encoding="utf-8")

    with pytest.raises(chroma.IndexUnavailable, match="색인 없음"):
        create_retriever(other, indexed)
    assert isinstance(create_retriever(settings, indexed), ChromaRetriever)


def test_index_of_another_provider_is_not_used(settings, indexed):
    local = replace(settings, embedding=settings.embedding.model_copy(update={"provider": "local"}),
                    local_embedding_base_url="http://localhost:8001/v1")

    with pytest.raises(chroma.IndexUnavailable, match="색인 없음"):
        create_retriever(local, indexed)


def test_missing_chunk_file_is_reported(settings, client):
    settings.chunk_file.unlink()

    with pytest.raises(ConfigurationError, match="구조 청크 파일이 없습니다") as error:
        create_retriever(settings, client)
    # 찾은 경로와 고칠 설정 항목을 알려 준다.
    assert str(settings.chunk_file) in str(error.value) and "[chunking]" in str(error.value)


def test_missing_key_is_reported_before_reading_the_chunk_file(settings, client):
    settings.chunk_file.unlink()

    with pytest.raises(ConfigurationError, match="OPENAI_API_KEY"):
        create_retriever(replace(settings, openai_api_key=None), client)


@pytest.fixture
def start_server(settings, monkeypatch):
    """DB 없이 lifespan만 실행한다. graph_builder가 받은 검색기를 돌려준다."""
    monkeypatch.setattr(main, "create_engine", lambda _: AsyncMock())
    monkeypatch.setattr(main, "check_connection", AsyncMock())
    monkeypatch.setattr(main, "upgrade_to_head", AsyncMock())
    monkeypatch.setattr(main, "create_session_factory", Mock())
    monkeypatch.setattr(main, "create_checkpointer_pool", MagicMock())
    monkeypatch.setattr(main, "AsyncPostgresSaver", Mock(return_value=AsyncMock()))

    def start(**changes):
        server_settings = replace(settings, database_url="test", session_secret="x" * 32, **changes)
        monkeypatch.setattr(main, "load_settings", lambda: server_settings)
        graph_builder = Mock()

        async def run():
            app = main.create_app(graph_builder=graph_builder)
            async with app.router.lifespan_context(app):
                pass

        asyncio.run(run())
        return graph_builder.call_args.args[3]

    return start


def test_server_searches_the_index_when_chroma_host_is_set(start_server, indexed, monkeypatch):
    # 색인 CLI가 쓰던 가짜 create_client를 지우고, 서버가 실제 create_client로 HttpClient를 부르게 한다.
    monkeypatch.setattr(chroma, "create_client", CREATE_CLIENT)
    connect = Mock(return_value=indexed)
    monkeypatch.setattr(chroma.chromadb, "HttpClient", connect)

    retriever = start_server(chroma_host="chroma", chroma_port=8000)

    assert isinstance(retriever, ChromaRetriever)
    connect.assert_called_once_with(host="chroma", port=8000)
    # 서버가 끝날 때 연결을 닫는다.
    indexed.close.assert_called_once()


def test_server_does_not_start_without_the_index(start_server, client, monkeypatch):
    monkeypatch.setattr(chroma.chromadb, "HttpClient", Mock(return_value=client))

    with pytest.raises(chroma.IndexUnavailable, match="색인 없음"):
        start_server(chroma_host="chroma", chroma_port=8000)

    # 가상 공고로 바꿔 시작하지도, 색인을 새로 만들지도 않는다. 연결은 닫는다.
    assert client.count_collections() == 0
    client.close.assert_called_once()


def test_server_searches_sample_notices_without_chroma_host(start_server, monkeypatch, caplog):
    connect = Mock()
    monkeypatch.setattr(chroma.chromadb, "HttpClient", connect)

    with caplog.at_level("WARNING"):
        retriever = start_server(chroma_host=None)

    assert isinstance(retriever, SampleRetriever)
    connect.assert_not_called()
    assert "가상 공고" in caplog.text


PARENT_ROWS = [
    dict(chunk_id="R006#0000", doc_id="R006", duplicate_doc_ids=["R075"], org="가온시청", biz="스마트 가로등 통합관제",
         method="structure_v2",
         text="[가온시청 | 스마트 가로등 통합관제]\n사업 예산은 3억 5천만 원이다.\n\n사업 기간은 계약일부터 150일이다.",
         pages=[12, 13], page_start=12, page_end=13,
         # 예산은 12쪽, 기간은 13쪽이다.
         spans=[["", 12, 40, 58], ["\n\n", 13, 0, 20]]),
    dict(chunk_id="R947#0000", doc_id="R947", org="나래대학교", biz="학사정보시스템 고도화",
         method="structure_v2", text="[나래대학교 | 학사정보시스템 고도화]\n관리자 계정은 2단계 인증을 적용한다.",
         pages=[31], page_start=31, page_end=31),
]


def child_row(parent, number, body, page):
    header = parent["text"].partition("\n")[0]
    return {**parent, "chunk_id": f"{parent['chunk_id']}:c{number:04}", "parent_chunk_id": parent["chunk_id"],
            "text": f"{header}\n{body}", "pages": [page], "page_start": page, "page_end": page,
            "spans": [["", page, 0, len(body)]]}


CHILD_ROWS = [
    child_row(PARENT_ROWS[0], 1, "사업 예산은 3억 5천만 원이다.", 12),
    child_row(PARENT_ROWS[0], 2, "사업 기간은 계약일부터 150일이다.", 13),
    child_row(PARENT_ROWS[1], 1, "관리자 계정은 2단계 인증을 적용한다.", 31),
]


def write_rows(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("\n".join(json.dumps(row, ensure_ascii=False) for row in rows), encoding="utf-8")


@pytest.fixture
def parent_child_settings(settings):
    """[chunking] path에는 child, [parent_child] parent_path에는 parent 청크 파일을 둔 설정."""
    settings = replace(settings, parent_child=ParentChildConfig(
        parent_path="processed/chunks/parent-v1/structure_chunks.jsonl", candidate_k=20))
    write_rows(settings.chunk_file, CHILD_ROWS)
    write_rows(settings.parent_chunk_file, PARENT_ROWS)
    return settings


@pytest.fixture
def child_index(parent_child_settings, client, monkeypatch):
    monkeypatch.setattr(chroma, "create_client", lambda *_: client)
    monkeypatch.setattr(build_index, "load_settings", lambda: parent_child_settings)
    monkeypatch.setattr(sys, "argv", ["build_index", "--openai"])
    build_index.main()
    client.close.reset_mock()
    return client


def test_only_the_children_are_indexed(child_index):
    collection, = child_index.list_collections()
    assert set(collection.get()["ids"]) == {row["chunk_id"] for row in CHILD_ROWS}


def test_parent_child_setting_returns_the_parent_of_the_found_child(parent_child_settings, child_index):
    retriever = create_retriever(parent_child_settings, child_index)

    assert isinstance(retriever, ParentChildRetriever)
    hits = asyncio.run(retriever.retrieve("사업 기간", top_k=4))
    # child는 3개지만 parent는 2개다. 부족해도 다른 것으로 채우지 않는다.
    assert sorted(hit.chunk_id for hit in hits) == ["R006#0000", "R947#0000"]
    found = next(hit for hit in hits if hit.doc_id == "R006")
    assert found.text == "사업 예산은 3억 5천만 원이다.\n\n사업 기간은 계약일부터 150일이다."
    assert (found.page_start, found.page_end) == (12, 13)
    assert found.spans == [("", 12, 40, 58), ("\n\n", 13, 0, 20)]


def test_parent_child_search_stays_in_the_given_notices(parent_child_settings, child_index):
    retriever = create_retriever(parent_child_settings, child_index)

    # 중복 공고(R075)로 찾아도 대표 공고(R006)의 parent가 나온다.
    assert [hit.doc_id for hit in asyncio.run(retriever.retrieve("2단계 인증", ["R075"]))] == ["R006"]
    assert asyncio.run(retriever.retrieve("2단계 인증", [])) == []


def test_server_uses_parent_child_when_the_setting_has_it(start_server, parent_child_settings, child_index, monkeypatch):
    monkeypatch.setattr(chroma, "create_client", CREATE_CLIENT)
    monkeypatch.setattr(chroma.chromadb, "HttpClient", Mock(return_value=child_index))

    retriever = start_server(chroma_host="chroma", chroma_port=8000, parent_child=parent_child_settings.parent_child)

    assert isinstance(retriever, ParentChildRetriever)


def test_missing_parent_file_stops_the_server(parent_child_settings, child_index):
    parent_child_settings.parent_chunk_file.unlink()

    with pytest.raises(ConfigurationError, match="parent 청크 파일이 없습니다"):
        create_retriever(parent_child_settings, child_index)


@pytest.mark.parametrize("change", [
    lambda rows: rows[:1],                                                   # parent가 빠진 파일
    lambda rows: [rows[0], dict(rows[1], doc_id="R948")],                    # 다른 공고
    # chunk_id는 같고 나눈 방법이 다른 청크 파일. ID만 보면 맞는 것처럼 보인다
    lambda rows: [rows[0], dict(rows[1], text="[나래대학교]\n비밀번호는 90일마다 바꾼다.")],
])
def test_parent_file_that_does_not_match_the_children_stops_the_server(parent_child_settings, child_index, change):
    write_rows(parent_child_settings.parent_chunk_file, change(PARENT_ROWS))

    with pytest.raises(ConfigurationError, match="짝이 맞지 않습니다.*R947#0000:c0001"):
        create_retriever(parent_child_settings, child_index)


def test_parent_file_may_have_another_method(parent_child_settings):
    # [chunking] method는 색인하는 child의 것이다. child와 parent를 다른 방법으로 나눴어도 짝이 맞으면 쓴다.
    settings = replace(parent_child_settings, chunking=parent_child_settings.chunking.model_copy(update={"method": "child_v1"}))
    write_rows(settings.chunk_file, [dict(row, method="child_v1") for row in CHILD_ROWS])

    parent_of = read_parents(settings, read_chunks(settings.chunk_file))

    assert {child: parent.chunk_id for child, parent in parent_of.items()} == {
        "R006#0000:c0001": "R006#0000", "R006#0000:c0002": "R006#0000", "R947#0000:c0001": "R947#0000"}


@pytest.mark.parametrize("line, reason", [
    ("{", "JSON 형식 오류"),
    ("[]", "객체"),
    (json.dumps({**PARENT_ROWS[1], "spans": [["", "31쪽", 0, 20]]}), "spans 형식"),
    (json.dumps({key: value for key, value in PARENT_ROWS[1].items() if key != "text"}), "text 없음"),
    (json.dumps({**PARENT_ROWS[1], "org": None}), "메타데이터 누락: org"),
])
def test_malformed_parent_file_is_reported_with_its_path(parent_child_settings, child_index, line, reason):
    # 명령줄 진입점은 ConfigurationError만 안내 문구로 보여 준다. 다른 예외는 traceback이 나온다.
    path = parent_child_settings.parent_chunk_file
    path.write_text(json.dumps(PARENT_ROWS[0], ensure_ascii=False) + "\n" + line, encoding="utf-8")

    with pytest.raises(ConfigurationError, match=reason) as error:
        create_retriever(parent_child_settings, child_index)
    assert str(path) in str(error.value) and "[parent_child]" in str(error.value)


def test_chunk_file_without_parent_ids_cannot_be_the_child_file(parent_child_settings, child_index):
    write_rows(parent_child_settings.chunk_file, ROWS)

    with pytest.raises(ConfigurationError, match="짝이 맞지 않습니다.*R006#0000"):
        create_retriever(parent_child_settings, child_index)


def test_ce_parent_factory_and_agent_tool_keep_document_scope_and_sources(parent_child_settings, child_index, monkeypatch):
    from src.config import RerankingConfig
    from src.retrieval.parent_reranker import PairScore, ParentRerankingRetriever
    from src.agents.tools.retrieve import build_retrieve_tool
    scorer = Mock()
    scorer.identity = {"model": "fake"}
    scorer.score = AsyncMock(side_effect=lambda query, texts: [PairScore(float(i), 10, 10) for i, _ in enumerate(texts)])
    constructor = Mock(return_value=scorer)
    monkeypatch.setattr('src.retrieval.bge_reranker.BgeCrossEncoder', constructor)
    settings = replace(parent_child_settings, reranking=RerankingConfig())
    retriever = create_retriever(settings, child_index)
    assert isinstance(retriever, ParentRerankingRetriever)
    hits = asyncio.run(retriever.retrieve('사업 예산', ['R075']))
    assert [h.doc_id for h in hits] == ['R006']
    assert hits[0].spans and hits[0].page_end == 13
    asyncio.run(retriever.retrieve('다시', ['R947']))
    constructor.assert_called_once_with(settings.reranking, settings.data_dir / 'models')
    # 에이전트가 이미 쓰는 도구에 그대로 주입된다. DB는 가짜 세션으로 대체한다.
    sessions = Mock(); session = AsyncMock()
    sessions.return_value.__aenter__ = AsyncMock(return_value=session)
    sessions.return_value.__aexit__ = AsyncMock(return_value=False)
    monkeypatch.setattr('src.agents.tools.retrieve.crud.get_documents', AsyncMock(return_value=[]))
    tool = build_retrieve_tool(retriever, sessions, 4)
    _, sources = asyncio.run(tool.coroutine('사업 예산', ['R075']))
    assert sources[0]['source_id'] == hits[0].chunk_id and sources[0]['spans'] == hits[0].spans


def test_ce_profile_does_not_silently_use_sample_data(start_server):
    from src.config import RerankingConfig
    with pytest.raises(ConfigurationError, match="RFP_CHROMA_HOST"):
        start_server(chroma_host=None, reranking=RerankingConfig())


def test_hybrid_setting_does_not_silently_use_sample_data(start_server):
    from src.config import HybridConfig
    with pytest.raises(ConfigurationError, match="RFP_CHROMA_HOST"):
        start_server(chroma_host=None, hybrid=HybridConfig(method="rrf"))


def test_agent_run_info_records_the_hybrid_setting(parent_child_settings):
    from evaluation.agent.agent_run import build_run_info
    from src.config import HybridConfig
    settings = replace(parent_child_settings, hybrid=HybridConfig(method="bm25_first", n_bm25=4))
    info = build_run_info('test', 'test', settings, question_set='V1', question_data={}, index={}, recursion_limit=25)
    assert info['retrieval']['hybrid']['method'] == 'bm25_first' and info['retrieval']['reranking'] is None
    plain = build_run_info('test', 'test', parent_child_settings, question_set='V1', question_data={}, index={}, recursion_limit=25)
    assert plain['retrieval']['hybrid'] is None


def test_agent_run_info_records_ce_policy_without_calling_model(parent_child_settings, monkeypatch):
    from evaluation.agent.agent_run import build_run_info
    from src.config import RerankingConfig
    monkeypatch.setattr('evaluation.runs.version', lambda name: 'test')
    settings = replace(parent_child_settings, reranking=RerankingConfig(device='mps'))
    info = build_run_info('test', 'test', settings, question_set='V1', question_data={}, index={}, recursion_limit=25)
    policy = info['retrieval']['reranking']
    assert policy['target'] == 'parent' and policy['precision'] == 'float16'
    assert policy['score_semantics'] == 'raw_cross_encoder_logit'
    assert policy['input_policy'] == 'body-only-v2'
