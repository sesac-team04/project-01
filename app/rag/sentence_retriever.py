"""문장 단위 pgvector 검색 + SQL 메타데이터 필터 + LangChain Retriever (WBS 5.1).

1. 가격(max_price), 거리(max_distance_m), 업종(category)은 SQL WHERE 절로 먼저 거른다.
2. 통과한 매장의 문장 임베딩(naver.review_sentence_embeddings)만 코사인 거리(<=>)로 검색한다.
3. LangChain BaseRetriever 래퍼를 제공해 Runnable 체인에 바로 연결할 수 있게 한다.

담당: 검색·RAG
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from langchain_core.callbacks import CallbackManagerForRetrieverRun
from langchain_core.documents import Document
from langchain_core.retrievers import BaseRetriever
from pgvector.psycopg import register_vector
from pydantic import BaseModel, ConfigDict, Field

from app.rag.embeddings import E5Embedder, get_e5_embedder


class SentenceSearchFilter(BaseModel):
    """SQL 사전 필터 조건."""

    max_price: int | None = Field(default=None, gt=0)
    max_distance_m: int | None = Field(default=None, gt=0)
    category: str | None = None
    top_k: int = Field(default=10, ge=1, le=100)


class SentenceSearchHit(BaseModel):
    """문장 단위 벡터 검색 결과 1건."""

    place_id: str
    place_name: str
    category_name: str | None = None
    distance_m: int | None = None
    review_key: str
    sentence_idx: int
    sentence_text: str
    char_start: int | None = None
    char_end: int | None = None
    similarity: float


def build_filtered_sentence_sql(
    query_vector: list[float],
    filters: SentenceSearchFilter,
) -> tuple[str, list[Any]]:
    """가격·거리·업종 SQL 사전 필터 + pgvector 코사인 검색 쿼리를 조립합니다."""
    where_clauses: list[str] = []
    filter_params: list[Any] = []

    if filters.max_distance_m is not None:
        where_clauses.append("r.distance_m IS NOT NULL AND r.distance_m <= %s")
        filter_params.append(filters.max_distance_m)

    if filters.category:
        where_clauses.append("r.category_name ILIKE %s")
        filter_params.append(f"%{filters.category.strip()}%")

    if filters.max_price is not None:
        where_clauses.append(
            """
            EXISTS (
                SELECT 1
                FROM naver.menus AS m
                WHERE m.place_id = r.place_id
                  AND m.price IS NOT NULL
                  AND m.price > 0
                  AND m.price <= %s
            )
            """.strip()
        )
        filter_params.append(filters.max_price)

    where_sql = ("WHERE " + " AND ".join(where_clauses)) if where_clauses else ""

    sql = f"""
        SELECT
            s.place_id,
            r.place_name,
            r.category_name,
            r.distance_m,
            s.review_key,
            s.sentence_idx,
            s.sentence_text,
            s.char_start,
            s.char_end,
            (1.0 - (e.embedding <=> %s::vector)) AS similarity
        FROM naver.review_sentence_embeddings AS e
        JOIN naver.review_sentences AS s
          ON s.review_key = e.review_key
         AND s.sentence_idx = e.sentence_idx
        JOIN naver.restaurants AS r
          ON r.place_id = s.place_id
        {where_sql}
        ORDER BY e.embedding <=> %s::vector
        LIMIT %s
    """.strip()

    params: list[Any] = [query_vector, *filter_params, query_vector, filters.top_k]
    return sql, params


class PgVectorSentenceSearcher:
    """E5 질의 임베딩 + PostgreSQL pgvector 문장 검색기."""

    def __init__(
        self,
        connection_factory: Callable[[], Any],
        embedder: E5Embedder | None = None,
    ) -> None:
        self._connection_factory = connection_factory
        self._embedder = embedder

    def _get_embedder(self) -> E5Embedder:
        return self._embedder or get_e5_embedder()

    def search(
        self,
        query: str,
        filters: SentenceSearchFilter | None = None,
    ) -> list[SentenceSearchHit]:
        active_filters = filters or SentenceSearchFilter()
        q_vec = self._get_embedder().embed_query(query).tolist()
        sql, params = build_filtered_sentence_sql(q_vec, active_filters)

        with self._connection_factory() as conn:
            register_vector(conn)
            with conn.cursor() as cur:
                cur.execute(sql, params)
                rows = cur.fetchall()

        return [
            SentenceSearchHit(
                place_id=row[0],
                place_name=row[1] or "",
                category_name=row[2],
                distance_m=row[3],
                review_key=row[4],
                sentence_idx=row[5],
                sentence_text=row[6],
                char_start=row[7],
                char_end=row[8],
                similarity=round(float(row[9]), 4),
            )
            for row in rows
        ]

    def as_langchain_retriever(
        self,
        filters: SentenceSearchFilter | None = None,
    ) -> "PgVectorSentenceRetriever":
        return PgVectorSentenceRetriever(
            searcher=self,
            filters=filters or SentenceSearchFilter(),
        )


class PgVectorSentenceRetriever(BaseRetriever):
    """LangChain BaseRetriever 래퍼 (WBS 5.1)."""

    model_config = ConfigDict(arbitrary_types_allowed=True)

    searcher: PgVectorSentenceSearcher
    filters: SentenceSearchFilter = Field(default_factory=SentenceSearchFilter)

    def _get_relevant_documents(
        self,
        query: str,
        *,
        run_manager: CallbackManagerForRetrieverRun,
    ) -> list[Document]:
        hits = self.searcher.search(query, filters=self.filters)
        return [
            Document(
                page_content=hit.sentence_text,
                metadata={
                    "place_id": hit.place_id,
                    "place_name": hit.place_name,
                    "category_name": hit.category_name,
                    "distance_m": hit.distance_m,
                    "review_key": hit.review_key,
                    "sentence_idx": hit.sentence_idx,
                    "char_start": hit.char_start,
                    "char_end": hit.char_end,
                    "similarity": hit.similarity,
                },
            )
            for hit in hits
        ]
