"""E5 임베딩 모듈 (intfloat/multilingual-e5-small, 384차원, WBS 1.6).

- 질문은 'query: ', 문서는 'passage: ' 접두어를 붙인다.
- L2 정규화한다.

담당: 검색·RAG
참고 강의: Day31 app/rag/embeddings.py
"""

from __future__ import annotations

import os
from collections.abc import Sequence
from functools import lru_cache
from typing import Protocol

import numpy as np

DEFAULT_E5_MODEL_NAME = "intfloat/multilingual-e5-small"
DEFAULT_E5_DIMS = 384
DEFAULT_OPENAI_EMBEDDING_MODEL = "text-embedding-3-small"
DEFAULT_OPENAI_EMBEDDING_DIMS = 1536
QUERY_PREFIX = "query: "
PASSAGE_PREFIX = "passage: "


class _EncoderBackend(Protocol):
    def encode(
        self,
        sentences: list[str],
        *,
        batch_size: int = 32,
        normalize_embeddings: bool = True,
        show_progress_bar: bool = False,
    ) -> np.ndarray: ...


def format_query_text(query: str) -> str:
    """E5 검색 질의용 'query: ' 접두어를 보장합니다."""
    cleaned = query.strip()
    if cleaned.startswith(QUERY_PREFIX):
        return cleaned
    return f"{QUERY_PREFIX}{cleaned}"


def format_passage_text(text: str) -> str:
    """E5 문서(리뷰 문장)용 'passage: ' 접두어를 보장합니다."""
    cleaned = text.strip()
    if cleaned.startswith(PASSAGE_PREFIX):
        return cleaned
    return f"{PASSAGE_PREFIX}{cleaned}"


def l2_normalize(vectors: np.ndarray) -> np.ndarray:
    """행 단위로 L2 정규화를 수행합니다 (0-벡터는 그대로 유지)."""
    arr = np.asarray(vectors, dtype=np.float32)
    if arr.ndim == 1:
        arr = arr.reshape(1, -1)
    norms = np.linalg.norm(arr, axis=1, keepdims=True)
    safe_norms = np.where(norms > 0.0, norms, 1.0)
    return (arr / safe_norms).astype(np.float32)


class E5Embedder:
    """intfloat/multilingual-e5-small 기반 문장/질의 임베더."""

    def __init__(
        self,
        model_name: str | None = None,
        *,
        dims: int = DEFAULT_E5_DIMS,
        batch_size: int = 32,
        backend: _EncoderBackend | None = None,
    ) -> None:
        self.model_name = model_name or os.getenv("LOCAL_EMBEDDING_MODEL") or DEFAULT_E5_MODEL_NAME
        self.dims = dims
        self.batch_size = batch_size
        self._backend = backend

    def _get_backend(self) -> _EncoderBackend:
        if self._backend is None:
            from sentence_transformers import SentenceTransformer

            self._backend = SentenceTransformer(self.model_name)
        return self._backend

    def embed_passages(self, texts: Sequence[str]) -> np.ndarray:
        """리뷰 문장 목록을 'passage: ' 접두어를 붙여 임베딩합니다."""
        items = [format_passage_text(t) for t in texts]
        if not items:
            return np.empty((0, self.dims), dtype=np.float32)
        raw = self._get_backend().encode(
            items,
            batch_size=self.batch_size,
            normalize_embeddings=True,
            show_progress_bar=False,
        )
        return l2_normalize(raw)

    def embed_query(self, query: str) -> np.ndarray:
        """검색 질의를 'query: ' 접두어를 붙여 1차원 정규화 벡터로 반환합니다."""
        raw = self._get_backend().encode(
            [format_query_text(query)],
            batch_size=1,
            normalize_embeddings=True,
            show_progress_bar=False,
        )
        return l2_normalize(raw)[0]


@lru_cache(maxsize=2)
def get_e5_embedder(model_name: str | None = None) -> E5Embedder:
    """서버/스크립트에서 재사용할 싱글턴 E5Embedder를 반환합니다."""
    return E5Embedder(model_name=model_name)


class OpenAIEmbedder:
    """OpenAI text-embedding-3-small(1536차원) 기반 임베더."""

    def __init__(
        self,
        model_name: str | None = None,
        *,
        dims: int = DEFAULT_OPENAI_EMBEDDING_DIMS,
        batch_size: int = 64,
        api_key: str | None = None,
        client: object | None = None,
    ) -> None:
        self.model_name = (
            model_name
            or os.getenv("OPENAI_EMBEDDING_MODEL")
            or DEFAULT_OPENAI_EMBEDDING_MODEL
        )
        self.dims = dims
        self.batch_size = batch_size
        self._api_key = api_key
        self._client = client

    def _get_client(self):
        if self._client is None:
            from openai import OpenAI

            api_key = self._api_key or os.getenv("OPENAI_API_KEY")
            if not api_key:
                raise RuntimeError("OPENAI_API_KEY 환경변수가 설정되어 있지 않습니다.")
            self._client = OpenAI(api_key=api_key)
        return self._client

    def embed_texts(self, texts: Sequence[str]) -> np.ndarray:
        """텍스트 목록을 배치 단위로 임베딩해 (N, dims) float32 배열로 반환합니다."""
        items = [t.strip() for t in texts]
        if not items:
            return np.empty((0, self.dims), dtype=np.float32)

        client = self._get_client()
        vectors: list[list[float]] = []
        for start in range(0, len(items), self.batch_size):
            batch = items[start : start + self.batch_size]
            response = client.embeddings.create(model=self.model_name, input=batch)
            ordered = sorted(response.data, key=lambda item: item.index)
            vectors.extend(item.embedding for item in ordered)

        arr = np.asarray(vectors, dtype=np.float32)
        if arr.shape[1] != self.dims:
            raise ValueError(
                f"임베딩 차원 불일치: expected={self.dims}, actual={arr.shape[1]}"
            )
        return l2_normalize(arr)

    def embed_passages(self, texts: Sequence[str]) -> np.ndarray:
        """문서(리뷰/문장) 목록을 임베딩합니다."""
        return self.embed_texts(texts)

    def embed_query(self, query: str) -> np.ndarray:
        """단일 검색 질의를 1차원 정규화 벡터로 반환합니다."""
        return self.embed_texts([query])[0]


@lru_cache(maxsize=2)
def get_openai_embedder(model_name: str | None = None) -> OpenAIEmbedder:
    """서버/스크립트에서 재사용할 싱글턴 OpenAIEmbedder를 반환합니다."""
    return OpenAIEmbedder(model_name=model_name)
