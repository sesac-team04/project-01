"""E5 임베딩 모듈 단위 테스트 (WBS 1.6)."""

from __future__ import annotations

import numpy as np

from app.rag.embeddings import (
    DEFAULT_E5_DIMS,
    E5Embedder,
    format_passage_text,
    format_query_text,
    l2_normalize,
)


class _FakeEncoder:
    def __init__(self, dims: int = DEFAULT_E5_DIMS) -> None:
        self.dims = dims
        self.calls: list[list[str]] = []

    def encode(
        self,
        sentences: list[str],
        *,
        batch_size: int = 32,
        normalize_embeddings: bool = True,
        show_progress_bar: bool = False,
    ) -> np.ndarray:
        self.calls.append(sentences)
        rng = np.random.default_rng(42)
        return rng.normal(size=(len(sentences), self.dims)).astype(np.float32)


def test_prefix_formatting_is_idempotent() -> None:
    assert format_query_text("조용한 카페") == "query: 조용한 카페"
    assert format_query_text("query: 조용한 카페") == "query: 조용한 카페"
    assert format_passage_text("분위기가 좋아요.") == "passage: 분위기가 좋아요."
    assert format_passage_text("passage: 분위기가 좋아요.") == "passage: 분위기가 좋아요."


def test_l2_normalize_handles_zero_and_nonzero_vectors() -> None:
    vecs = np.array([[3.0, 4.0], [0.0, 0.0]], dtype=np.float32)
    normed = l2_normalize(vecs)
    assert np.isclose(np.linalg.norm(normed[0]), 1.0, atol=1e-6)
    assert np.allclose(normed[1], [0.0, 0.0])


def test_embedder_applies_prefixes_and_returns_normalized_vectors() -> None:
    fake = _FakeEncoder(dims=384)
    embedder = E5Embedder(backend=fake)

    empty = embedder.embed_passages([])
    assert empty.shape == (0, 384)

    passages = embedder.embed_passages(["라멘 국물이 진해요.", "재방문 의사 있어요."])
    assert passages.shape == (2, 384)
    assert fake.calls[0] == ["passage: 라멘 국물이 진해요.", "passage: 재방문 의사 있어요."]
    assert np.allclose(np.linalg.norm(passages, axis=1), 1.0, atol=1e-5)

    q_vec = embedder.embed_query("국물 진한 라멘집")
    assert q_vec.shape == (384,)
    assert fake.calls[1] == ["query: 국물 진한 라멘집"]
    assert np.isclose(np.linalg.norm(q_vec), 1.0, atol=1e-5)
