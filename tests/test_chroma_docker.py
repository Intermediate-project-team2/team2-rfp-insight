"""명시적으로 요청한 경우에만 독립 Compose 프로젝트와 임시 볼륨을 사용한다."""

import json
import os
import subprocess
import sys
from pathlib import Path
from uuid import uuid4

import pytest


@pytest.mark.skipif(os.getenv("RFP_TEST_CHROMA_DOCKER") != "1", reason="Docker 통합 테스트 선택 실행")
def test_persist_after_recreate(tmp_path):
    root = Path(__file__).resolve().parents[1]
    project = f"rfp-test-{uuid4().hex}"
    env = dict(os.environ, RFP_SESSION_SECRET=uuid4().hex, RFP_CHROMA_PORT="0",
               RFP_CHROMA_HOST="127.0.0.1", RFP_CONFIG_FILE="configs/01-baseline.toml",
               RFP_DATA_DIR=str(tmp_path), PYTHONPATH=str(root))
    compose = ["docker", "compose", "--env-file", os.devnull, "-f", str(root / "compose.yaml"),
               "-p", project]

    def run(*args):
        return subprocess.check_output(args, cwd=tmp_path, env=env, text=True, timeout=180)

    def start():
        run(*compose, "up", "-d", "--wait", "chroma")
        port = run(*compose, "port", "chroma", "8000").strip().rsplit(":", 1)[1]
        env["RFP_CHROMA_PORT"] = port

    # configs/01-baseline.toml의 [chunking] path
    path = tmp_path / "processed/chunks/structure-v2/structure_chunks.jsonl"
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps(dict(chunk_id="A#1", doc_id="A", method="structure_v2",
                                    org="가시청", biz="도로", page_start=1, page_end=1,
                                    text="[가시청]\n사업 예산 100원")))
    index = [sys.executable, "-m", "src.pipelines.rag.build_index"]
    try:
        start()
        assert "색인 완료" in run(*index)
        run(*compose, "down")
        env["RFP_CHROMA_PORT"] = "0"
        start()
        assert "기존 색인 재사용" in run(*index)
        assert "100원" in run(sys.executable, "-m", "src.pipelines.rag.search", "예산")
    finally:
        # 매번 새 UUID를 쓰므로 이 테스트 전용 볼륨만 제거한다.
        run(*compose, "down", "-v")
