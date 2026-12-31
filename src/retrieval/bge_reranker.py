"""BGE scalar Cross-Encoder. torch/transformers는 CE를 켰을 때만 import한다."""

import asyncio
import importlib.metadata
import threading
from collections.abc import Sequence
from pathlib import Path

from src.config import ConfigurationError, RerankingConfig
from src.retrieval.parent_reranker import PairScore


class BgeCrossEncoder:
    def __init__(self, config: RerankingConfig, cache_dir: Path):
        try:
            import torch
            from transformers import AutoModelForSequenceClassification, AutoTokenizer
        except ImportError as error:
            raise ConfigurationError("CE 의존성이 없습니다. requirements-reranking.txt를 설치하세요.") from error

        self._torch = torch
        self._config = config
        self._lock = threading.Lock()
        device = config.device
        if device == "auto":
            device = "cuda" if torch.cuda.is_available() else ("mps" if torch.backends.mps.is_available() else "cpu")
        if device == "cuda" and not torch.cuda.is_available():
            raise ConfigurationError("선택한 CUDA 장치를 사용할 수 없습니다.")
        if device == "mps" and not torch.backends.mps.is_available():
            raise ConfigurationError("선택한 MPS 장치를 사용할 수 없습니다.")
        self._device = device
        options = dict(revision=config.revision, cache_dir=cache_dir, trust_remote_code=False,
                       local_files_only=config.local_files_only)
        try:
            self._tokenizer = AutoTokenizer.from_pretrained(config.model, **options)
            if self._tokenizer.model_max_length < config.max_length:
                raise ConfigurationError("CE max_length가 tokenizer 한도를 넘습니다.")
            self._model = AutoModelForSequenceClassification.from_pretrained(
                config.model, dtype=getattr(torch, config.precision), **options,
            ).to(device).eval()
        except OSError as error:
            raise ConfigurationError("BGE 모델을 읽을 수 없습니다. 고정 revision과 로컬 모델 캐시를 확인하세요.") from error
        if self._model.config.num_labels != 1:
            raise ConfigurationError("CE 모델은 scalar relevance logit 하나를 반환해야 합니다.")
        self.identity = {
            **config.model_dump(), "device": device,
            "dtype": str(next(self._model.parameters()).dtype),
            "pad_to_multiple_of": 32, "truncation": "only_second", "input_policy": "body-only-v2",
            "torch": torch.__version__, "transformers": importlib.metadata.version("transformers"),
        }

    async def score(self, query: str, texts: Sequence[str]) -> list[PairScore]:
        # 이벤트 루프를 막지 않고, 동시 검색의 모델 접근은 직렬화한다. 취소돼도 worker의 lock은 유지된다.
        return await asyncio.to_thread(self._score_sync, query, tuple(texts))

    def _score_sync(self, query: str, texts: Sequence[str]) -> list[PairScore]:
        if not texts:
            return []
        with self._lock:
            try:
                return self._score_batches(query, texts)
            finally:
                if self._device == "mps":
                    self._torch.mps.empty_cache()

    def _score_batches(self, query: str, texts: Sequence[str]) -> list[PairScore]:
        tokenizer, config = self._tokenizer, self._config
        query_tokens = len(tokenizer(query, add_special_tokens=False, truncation=False)["input_ids"])
        if query_tokens + tokenizer.num_special_tokens_to_add(pair=True) >= config.max_length:
            raise ValueError("질문이 CE 입력 한도를 넘습니다. 질문은 자동 절단하지 않습니다.")
        results = []
        for start in range(0, len(texts), config.batch_size):
            batch = list(texts[start:start + config.batch_size])
            lengths = [len(tokenizer(query, text, add_special_tokens=True, truncation=False)["input_ids"]) for text in batch]
            tokens = tokenizer(
                [query] * len(batch), batch, padding=True, truncation="only_second",
                max_length=config.max_length, pad_to_multiple_of=32, return_tensors="pt",
            )
            used = tokens["attention_mask"].sum(dim=1).tolist()
            with self._torch.inference_mode():
                scores = self._model(**tokens.to(self._device)).logits.reshape(-1).float().cpu().tolist()
            if len(scores) != len(batch) or len(used) != len(batch):
                raise ValueError("CE 모델의 점수/토큰 개수가 입력과 다릅니다.")
            results.extend(PairScore(float(score), original, int(kept)) for score, original, kept in zip(scores, lengths, used))
            del tokens
        return results
