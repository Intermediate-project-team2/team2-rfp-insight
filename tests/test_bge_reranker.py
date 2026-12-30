"""No model downloads: verify pinned loading, original input, truncation and reuse."""
import asyncio
import sys
from contextlib import nullcontext
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from src.config import ConfigurationError, RerankingConfig
from src.retrieval.bge_reranker import BgeCrossEncoder


class Values:
    def __init__(self, values): self.values = values
    def sum(self, dim): return self
    def reshape(self, *args): return self
    def float(self): return self
    def cpu(self): return self
    def tolist(self): return self.values


class Tokens(dict):
    def to(self, device): return self


class Tokenizer:
    model_max_length = 8192
    def __init__(self): self.batches = []
    def num_special_tokens_to_add(self, pair=True): return 4
    def __call__(self, query, text=None, **kwargs):
        if isinstance(query, str):
            return {"input_ids": [0] * (len(query) + (len(text) + 4 if text is not None else 0))}
        self.batches.append((query, text, kwargs))
        used = [min(len(q) + len(t) + 4, kwargs["max_length"]) for q, t in zip(query, text)]
        return Tokens(input_ids=used, attention_mask=Values(used))


class Model:
    config = SimpleNamespace(num_labels=1)
    def __init__(self): self.calls = 0
    def to(self, device): return self
    def eval(self): return self
    def parameters(self): return iter([SimpleNamespace(dtype="torch.float16")])
    def __call__(self, **tokens):
        self.calls += 1
        return SimpleNamespace(logits=Values([float(v) for v in tokens["input_ids"]]))


@pytest.fixture
def backend(monkeypatch, tmp_path):
    tokenizer, model = Tokenizer(), Model()
    tok_loader, model_loader = Mock(return_value=tokenizer), Mock(return_value=model)
    torch = SimpleNamespace(
        cuda=SimpleNamespace(is_available=lambda: False),
        backends=SimpleNamespace(mps=SimpleNamespace(is_available=lambda: True)),
        mps=SimpleNamespace(empty_cache=Mock()), float16="float16", float32="float32",
        inference_mode=nullcontext, __version__="test",
    )
    monkeypatch.setitem(sys.modules, "torch", torch)
    monkeypatch.setitem(sys.modules, "transformers", SimpleNamespace(
        AutoTokenizer=SimpleNamespace(from_pretrained=tok_loader),
        AutoModelForSequenceClassification=SimpleNamespace(from_pretrained=model_loader),
    ))
    monkeypatch.setattr("src.retrieval.bge_reranker.importlib.metadata.version", lambda name: "test")
    scorer = BgeCrossEncoder(RerankingConfig(device="mps", max_length=32), tmp_path)
    return scorer, tokenizer, model, tok_loader, model_loader, torch


def test_load_once_pinned_offline_and_score_original_text_in_batches(backend):
    scorer, tokenizer, model, tok_loader, model_loader, torch = backend
    texts = ["본문\n그대로", "a" * 50, "기관명은 별도로 붙이지 않음"]
    scores = asyncio.run(scorer.score("질문", texts))
    assert [s.truncated for s in scores] == [False, True, False]
    assert scores[1].original_tokens == 56 and scores[1].input_tokens == 32
    assert len(tokenizer.batches) == 2 and model.calls == 2
    assert tokenizer.batches[0][:2] == (["질문", "질문"], texts[:2])
    assert tokenizer.batches[0][2] == dict(padding=True, truncation="only_second", max_length=32,
                                        pad_to_multiple_of=32, return_tensors="pt")
    asyncio.run(scorer.score("다시", ["본문"]))
    tok_loader.assert_called_once(); model_loader.assert_called_once()
    assert tok_loader.call_args.kwargs["local_files_only"] is True
    assert tok_loader.call_args.kwargs["trust_remote_code"] is False
    assert model_loader.call_args.kwargs["dtype"] == "float16"
    assert model_loader.call_args.kwargs["revision"] == RerankingConfig().revision
    assert torch.mps.empty_cache.call_count == 2


def test_long_query_stops_and_lock_is_released_after_failure(backend):
    scorer, _, model, _, _, torch = backend
    with pytest.raises(ValueError, match="질문"):
        asyncio.run(scorer.score("q" * 30, ["본문"]))
    assert model.calls == 0
    assert len(asyncio.run(scorer.score("q", ["본문"]))) == 1
    assert torch.mps.empty_cache.call_count == 2


def test_empty_input_does_not_run_model(backend):
    scorer, _, model, *_ = backend
    assert asyncio.run(scorer.score("q", [])) == []
    assert model.calls == 0


def test_explicit_unavailable_device_fails(backend, tmp_path):
    with pytest.raises(ConfigurationError, match="CUDA"):
        BgeCrossEncoder(RerankingConfig(device="cuda"), tmp_path)
