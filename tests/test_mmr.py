import asyncio
from unittest.mock import Mock

import pytest

from src.retrieval.mmr import mmr_select
from src.retrieval.mmr_retriever import MMRRetriever


def test_selection_order_and_ties():
    scores = [0.9, 0.8, 0.8]
    vectors = [[1, 0], [2, 0], [0, 1]]
    assert mmr_select(scores, vectors, 4, 1) == [0, 1, 2]
    assert mmr_select(scores, vectors, 2, 0.7) == [0, 2]
    assert mmr_select(scores, vectors, 3, 0) == [0, 2, 1]
    assert mmr_select([], [], 1, 0.7) == []


@pytest.mark.parametrize("vectors", [[], [[0, 0]], [[float("nan")]], [[float("inf")]]])
def test_invalid_vectors(vectors):
    with pytest.raises(ValueError):
        mmr_select([1], vectors, 1, 0.7)


def test_child_selection_restores_dense_order_and_score():
    store = Mock()
    store._collection.query.return_value = {
        "ids": [["a", "b", "c", "d"]],
        "documents": [["a", "b", "c", "d"]],
        "metadatas": [[{"chunk_id": key} for key in "abcd"]],
        "distances": [[0.1, 0.2, 0.3, 0.4]],
        "embeddings": [[[1, 0], [1, 0], [1, 0], [0, 1]]],
    }
    retriever = MMRRetriever(store, {}, 4, 0.7)
    pairs = asyncio.run(retriever._search("query", 3, None))
    assert [(doc.page_content, distance) for doc, distance in pairs] == [("a", 0.1), ("b", 0.2), ("d", 0.4)]
