"""검색 서비스 레이어 (docs/api-spec.md 검색 내부 흐름 5단계: 공개 응답 조립).

- app.rag.search_pipeline.SearchRecommendationPipeline을 호출해 내부 추천 결과를 받는다.
- review_key로 naver.reviews.visit_date를 조회해 공개 API 응답(results[])을 조립한다.
- 서버 시작 시 Lifespan에서 preload_default_pipeline()을 1회 호출해 첫 검색 지연을 줄인다.
"""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable, Sequence
from datetime import date
from typing import Any

from dotenv import load_dotenv

from app.rag.search_pipeline import SearchRecommendationPipeline
from app.schemas.search import SearchEvidenceItem, SearchResponse, SearchResultItem

logger = logging.getLogger(__name__)

_PIPELINE_LOCK = threading.Lock()
_DEFAULT_PIPELINE: SearchRecommendationPipeline | None = None


def get_default_pipeline() -> SearchRecommendationPipeline:
    """기본 SearchRecommendationPipeline 싱글톤을 지연 초기화(1회 로드) 후 반환합니다."""
    global _DEFAULT_PIPELINE
    if _DEFAULT_PIPELINE is None:
        with _PIPELINE_LOCK:
            if _DEFAULT_PIPELINE is None:
                load_dotenv()
                _DEFAULT_PIPELINE = SearchRecommendationPipeline()
    return _DEFAULT_PIPELINE


def preload_default_pipeline() -> bool:
    """FastAPI Lifespan에서 SearchRecommendationPipeline을 미리 1회 로드합니다.

    DB 미연결 등 환경 문제로 사전 로드에 실패하더라도 서버 부팅을 막지 않고 경고만 남깁니다.
    """
    try:
        get_default_pipeline()
        return True
    except Exception as exc:
        logger.warning(
            "SearchRecommendationPipeline 사전 로드 실패 (%s): %s",
            type(exc).__name__,
            exc,
        )
        return False


def reset_default_pipeline() -> None:
    """테스트 또는 설정 변경 시 캐시된 파이프라인을 초기화합니다."""
    global _DEFAULT_PIPELINE
    with _PIPELINE_LOCK:
        _DEFAULT_PIPELINE = None


def fetch_review_visit_dates(
    connection_factory: Callable[[], Any],
    review_keys: Sequence[str],
) -> dict[str, str | None]:
    """review_key 목록에 대응하는 naver.reviews.visit_date(YYYY-MM-DD | None)를 조회합니다."""
    unique_keys = list(dict.fromkeys(k for k in review_keys if k))
    if not unique_keys:
        return {}

    sql = """
        SELECT review_key, visit_date
        FROM naver.reviews
        WHERE review_key = ANY(%s)
    """.strip()

    with connection_factory() as conn:
        with conn.cursor() as cur:
            cur.execute(sql, (unique_keys,))
            rows = cur.fetchall()

    result: dict[str, str | None] = {}
    for rkey, vdate in rows:
        if isinstance(vdate, date):
            result[str(rkey)] = vdate.isoformat()
        elif vdate is None:
            result[str(rkey)] = None
        else:
            result[str(rkey)] = str(vdate)
    return result


def search_places(
    query: str,
    *,
    pipeline: SearchRecommendationPipeline | None = None,
    visit_date_lookup: Callable[[Sequence[str]], dict[str, str | None]] | None = None,
) -> SearchResponse:
    """POST /api/v1/search 공개 응답(SearchResponse)을 생성합니다.

    매칭 결과가 없거나 LLM이 추천을 보류하거나 일시적 오류가 발생해도
    500 오류 대신 빈 결과({"results": []})를 안전하게 반환합니다.
    """
    try:
        active_pipeline = pipeline or get_default_pipeline()
        recommendation = active_pipeline.search_and_recommend(query)
    except Exception as exc:
        logger.exception("검색 파이프라인 처리 중 오류 발생 (%s)", type(exc).__name__)
        return SearchResponse(results=[])

    if recommendation is None:
        return SearchResponse(results=[])

    review_keys = [ev.review_key for ev in recommendation.evidence]
    try:
        if visit_date_lookup is not None:
            visit_dates = visit_date_lookup(review_keys)
        elif active_pipeline._connection_factory is not None:
            visit_dates = fetch_review_visit_dates(
                active_pipeline._connection_factory, review_keys
            )
        else:
            visit_dates = {}
    except Exception as exc:
        logger.warning("방문일(visit_date) 조회 실패 (%s): %s", type(exc).__name__, exc)
        visit_dates = {}

    evidence_payload = [
        SearchEvidenceItem(
            review_key=ev.review_key,
            quote=ev.quote,
            visit_date=visit_dates.get(ev.review_key),
        )
        for ev in recommendation.evidence
    ]

    return SearchResponse(
        results=[
            SearchResultItem(
                place_id=recommendation.place_id,
                reason=recommendation.reason,
                evidence=evidence_payload,
            )
        ]
    )
