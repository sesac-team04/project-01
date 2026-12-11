"""듀얼 쿼리(원문/의미 질의 + 방문 목적 확장어) + SQL 하드 필터 pgvector Retriever.

- 입력은 app.rag.query.mvp.MvpQueryResult 규격과 100% 호환됩니다.
- 리뷰 전체 단위(naver.review_embeddings)와 문장 단위(naver.review_sentence_embeddings)를
  동일한 인터페이스로 검색·비교할 수 있습니다.
- menus와 price_min/price_max가 함께 주어지면 동일 naver.menus 행에서 결합 필터링합니다.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Callable
from typing import Any, Literal

from pgvector.psycopg import register_vector
from pydantic import BaseModel, Field

from app.rag.embeddings import OpenAIEmbedder, get_openai_embedder


class RetrievalFilters(BaseModel):
    """SQL 사전 필터 조건."""

    menus: list[str] = Field(default_factory=list)
    price_min: int | None = Field(default=None, ge=0)
    price_max: int | None = Field(default=None, gt=0)


class DualRetrievalInput(BaseModel):
    """전처리(MvpQueryInterpreter) 출력과 호환되는 검색 입력."""

    raw_query: str = Field(..., min_length=1)
    filters: RetrievalFilters = Field(default_factory=RetrievalFilters)
    purpose: dict[str, list[str]] | list[str] = Field(default_factory=dict)
    semantic_query: str = ""

    def build_primary_query(self) -> str:
        """1차 벡터 검색에 사용할 질의 문자열을 반환합니다."""
        candidate = self.semantic_query.strip()
        return candidate if candidate else self.raw_query.strip()

    def build_purpose_query(self) -> str | None:
        """2차(방문 목적) 벡터 검색용 평탄화 문자열을 반환합니다."""
        terms: list[str] = []
        if isinstance(self.purpose, dict):
            for key, values in self.purpose.items():
                if key and key.strip():
                    terms.append(key.strip())
                for val in values:
                    if val and val.strip():
                        terms.append(val.strip())
        else:
            for val in self.purpose:
                if val and val.strip():
                    terms.append(val.strip())

        deduped = list(dict.fromkeys(terms))
        return " ".join(deduped) if deduped else None


class RetrievedEvidence(BaseModel):
    """Retriever가 반환하는 단일 근거 리뷰/문장 항목."""

    restaurant_id: str
    id: str
    text: str
    review_id: str
    restaurant_name: str = ""
    sentence_idx: int | None = None
    similarity: float
    matched_by: list[str] = Field(default_factory=list)


class DualRetrievalResult(BaseModel):
    """듀얼 쿼리 Retriever 실행 결과."""

    mode: Literal["review", "sentence"]
    primary_query: str
    purpose_query: str | None = None
    primary_hits: list[RetrievedEvidence] = Field(default_factory=list)
    purpose_hits: list[RetrievedEvidence] = Field(default_factory=list)
    merged_hits: list[RetrievedEvidence] = Field(default_factory=list)


def _build_menu_price_where(
    filters: RetrievalFilters,
    *,
    place_alias: str,
    menu_match_mode: Literal["exact", "ilike"] = "exact",
) -> tuple[str, list[Any]]:
    """menus + price_min/price_max SQL 사전 필터 WHERE 절을 조립합니다.

    - menus와 가격 조건이 함께 있으면 동일 naver.menus 행에서 결합 필터링합니다.
    - 가격 조건만 있으면 가격 단독 EXISTS 조건을 생성합니다.
    """
    cleaned_menus = [m.strip() for m in filters.menus if m and m.strip()]
    has_price = filters.price_min is not None or filters.price_max is not None

    if not cleaned_menus and not has_price:
        return "", []

    sub_clauses: list[str] = [f"m.place_id = {place_alias}.place_id"]
    params: list[Any] = []

    if cleaned_menus:
        if menu_match_mode == "exact":
            sub_clauses.append("m.menu_name = ANY(%s)")
            params.append(cleaned_menus)
        else:
            ilike_patterns = [f"%{kw}%" for kw in cleaned_menus]
            sub_clauses.append("m.menu_name ILIKE ANY(%s)")
            params.append(ilike_patterns)

    if has_price:
        sub_clauses.append("m.price IS NOT NULL")
        sub_clauses.append("m.price > 0")
        if filters.price_min is not None:
            sub_clauses.append("m.price >= %s")
            params.append(filters.price_min)
        if filters.price_max is not None:
            sub_clauses.append("m.price <= %s")
            params.append(filters.price_max)

    where_sql = f"WHERE EXISTS (SELECT 1 FROM naver.menus AS m WHERE {' AND '.join(sub_clauses)})"
    return where_sql, params


def build_dual_vector_sql(
    query_vector: list[float],
    filters: RetrievalFilters,
    *,
    mode: Literal["review", "sentence"],
    limit: int,
    menu_match_mode: Literal["exact", "ilike"] = "exact",
) -> tuple[str, list[Any]]:
    """리뷰 단위 또는 문장 단위 pgvector 코사인 검색 SQL을 생성합니다."""
    if mode == "review":
        where_sql, filter_params = _build_menu_price_where(
            filters, place_alias="e", menu_match_mode=menu_match_mode
        )
        sql = f"""
            SELECT
                e.place_id AS restaurant_id,
                e.review_key AS item_id,
                e.cleaned_text AS text,
                e.review_key AS review_id,
                COALESCE(r.place_name, '') AS restaurant_name,
                NULL::integer AS sentence_idx,
                (1.0 - (e.embedding <=> %s::vector)) AS similarity
            FROM naver.review_embeddings AS e
            JOIN naver.restaurants AS r
              ON r.place_id = e.place_id
            {where_sql}
            ORDER BY e.embedding <=> %s::vector
            LIMIT %s
        """.strip()
    elif mode == "sentence":
        where_sql, filter_params = _build_menu_price_where(
            filters, place_alias="s", menu_match_mode=menu_match_mode
        )
        sql = f"""
            SELECT
                s.place_id AS restaurant_id,
                (s.review_key || ':' || s.sentence_idx::text) AS item_id,
                s.sentence_text AS text,
                s.review_key AS review_id,
                COALESCE(r.place_name, '') AS restaurant_name,
                s.sentence_idx AS sentence_idx,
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
    else:
        raise ValueError(f"지원하지 않는 검색 모드입니다: {mode}")

    params: list[Any] = [query_vector, *filter_params, query_vector, limit]
    return sql, params


def merge_dual_hits(
    primary_hits: list[RetrievedEvidence],
    purpose_hits: list[RetrievedEvidence],
    *,
    primary_top_k: int = 5,
    purpose_top_k: int = 3,
    max_total: int = 8,
    max_per_restaurant: int | None = 2,
) -> tuple[list[RetrievedEvidence], list[RetrievedEvidence], list[RetrievedEvidence]]:
    """1차/2차 검색 결과를 중복 제거하고 식당당 노출 상한을 적용해 병합합니다."""

    def _select_with_cap(
        pool: list[RetrievedEvidence],
        limit: int,
        per_rest_counts: dict[str, int],
        seen_ids: set[str],
    ) -> list[RetrievedEvidence]:
        picked: list[RetrievedEvidence] = []
        for hit in pool:
            if len(picked) >= limit:
                break
            if hit.id in seen_ids:
                continue
            if (
                max_per_restaurant is not None
                and per_rest_counts[hit.restaurant_id] >= max_per_restaurant
            ):
                continue
            picked.append(hit.model_copy(deep=True))
            seen_ids.add(hit.id)
            per_rest_counts[hit.restaurant_id] += 1
        return picked

    # 1) 각 축별 top_k 표본(중복/캡 확인용)
    primary_selected = _select_with_cap(
        primary_hits, primary_top_k, defaultdict(int), set()
    )
    purpose_selected = _select_with_cap(
        purpose_hits, purpose_top_k, defaultdict(int), set()
    )

    # 2) 통합 병합 (primary 우선 + purpose 보강, 동일 id는 matched_by 병합)
    merged: list[RetrievedEvidence] = []
    by_id: dict[str, RetrievedEvidence] = {}
    rest_counts: dict[str, int] = defaultdict(int)

    for hit in primary_selected:
        if len(merged) >= max_total:
            break
        copied = hit.model_copy(deep=True)
        copied.matched_by = ["primary"]
        merged.append(copied)
        by_id[copied.id] = copied
        rest_counts[copied.restaurant_id] += 1

    purpose_added = 0
    for hit in purpose_hits:
        if len(merged) >= max_total or purpose_added >= purpose_top_k:
            break
        if hit.id in by_id:
            existing = by_id[hit.id]
            if "purpose" not in existing.matched_by:
                existing.matched_by.append("purpose")
            existing.similarity = max(existing.similarity, hit.similarity)
            continue
        if (
            max_per_restaurant is not None
            and rest_counts[hit.restaurant_id] >= max_per_restaurant
        ):
            continue
        copied = hit.model_copy(deep=True)
        copied.matched_by = ["purpose"]
        merged.append(copied)
        by_id[copied.id] = copied
        rest_counts[copied.restaurant_id] += 1
        purpose_added += 1

    return primary_selected, purpose_selected, merged


class DualPgVectorRetriever:
    """OpenAI 1536차원 pgvector 기반 듀얼 쿼리 + SQL 하드 필터 Retriever."""

    def __init__(
        self,
        connection_factory: Callable[[], Any],
        embedder: OpenAIEmbedder | None = None,
    ) -> None:
        self._connection_factory = connection_factory
        self._embedder = embedder

    def _get_embedder(self) -> OpenAIEmbedder:
        return self._embedder or get_openai_embedder()

    def _query_db(
        self,
        query_vector: list[float],
        filters: RetrievalFilters,
        *,
        mode: Literal["review", "sentence"],
        limit: int,
        menu_match_mode: Literal["exact", "ilike"],
        source_tag: str,
    ) -> list[RetrievedEvidence]:
        sql, params = build_dual_vector_sql(
            query_vector,
            filters,
            mode=mode,
            limit=limit,
            menu_match_mode=menu_match_mode,
        )
        with self._connection_factory() as conn:
            driver_conn = getattr(conn, "driver_connection", conn)
            register_vector(driver_conn)
            with conn.cursor() as cur:
                cur.execute(sql, params)
                rows = cur.fetchall()

        return [
            RetrievedEvidence(
                restaurant_id=str(row[0]),
                id=str(row[1]),
                text=str(row[2]),
                review_id=str(row[3]),
                restaurant_name=str(row[4] or ""),
                sentence_idx=row[5],
                similarity=round(float(row[6]), 4),
                matched_by=[source_tag],
            )
            for row in rows
        ]

    def retrieve(
        self,
        payload: DualRetrievalInput | dict[str, Any],
        *,
        mode: Literal["review", "sentence"] = "sentence",
        primary_top_k: int = 5,
        purpose_top_k: int = 3,
        max_total: int = 8,
        max_per_restaurant: int | None = 2,
        menu_match_mode: Literal["exact", "ilike"] = "exact",
    ) -> DualRetrievalResult:
        """듀얼 쿼리(primary + purpose)를 실행하고 병합된 근거 최대 max_total건을 반환합니다."""
        req = (
            payload
            if isinstance(payload, DualRetrievalInput)
            else DualRetrievalInput.model_validate(payload)
        )
        primary_query = req.build_primary_query()
        purpose_query = req.build_purpose_query()

        embedder = self._get_embedder()
        queries_to_embed = [primary_query]
        if purpose_query:
            queries_to_embed.append(purpose_query)
        vectors = embedder.embed_texts(queries_to_embed)

        # 식당당 상한 적용 후에도 top_k를 채울 수 있도록 넉넉한 후보 풀 조회
        pool_multiplier = 4 if max_per_restaurant is not None else 1
        primary_pool = self._query_db(
            vectors[0].tolist(),
            req.filters,
            mode=mode,
            limit=max(primary_top_k * pool_multiplier, primary_top_k),
            menu_match_mode=menu_match_mode,
            source_tag="primary",
        )
        purpose_pool = (
            self._query_db(
                vectors[1].tolist(),
                req.filters,
                mode=mode,
                limit=max(purpose_top_k * pool_multiplier, purpose_top_k),
                menu_match_mode=menu_match_mode,
                source_tag="purpose",
            )
            if purpose_query
            else []
        )

        primary_hits, purpose_hits, merged_hits = merge_dual_hits(
            primary_pool,
            purpose_pool,
            primary_top_k=primary_top_k,
            purpose_top_k=purpose_top_k,
            max_total=max_total,
            max_per_restaurant=max_per_restaurant,
        )
        return DualRetrievalResult(
            mode=mode,
            primary_query=primary_query,
            purpose_query=purpose_query,
            primary_hits=primary_hits,
            purpose_hits=purpose_hits,
            merged_hits=merged_hits,
        )
