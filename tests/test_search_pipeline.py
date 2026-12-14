"""app.rag.search_pipeline 및 POST /api/v1/search 통합 단위 테스트."""

from __future__ import annotations

from types import SimpleNamespace

from fastapi.testclient import TestClient

from app.main import app
from app.rag.dual_retriever import DualRetrievalResult, RetrievedEvidence
from app.rag.recommender import EvidenceQuote, RecommendationOutput
from app.rag.search_pipeline import SearchRecommendationPipeline
from app.services import search_service


class _FakeInterpreter:
    def interpret_query(self, raw_query: str) -> dict:
        return {
            "raw_query": raw_query,
            "filters": {"menus": ["초밥"], "price_min": None, "price_max": 20000},
            "purpose": {"데이트": ["데이트", "조용"]},
            "semantic_query": raw_query,
        }


class _FakeRetriever:
    def __init__(self, hits: list[RetrievedEvidence]) -> None:
        self._hits = hits
        self.last_mode = None

    def retrieve(self, interpreted, *, mode="review", **kwargs) -> DualRetrievalResult:
        self.last_mode = mode
        return DualRetrievalResult(
            mode=mode,
            primary_query=interpreted["raw_query"],
            purpose_query="데이트 조용",
            primary_hits=self._hits,
            purpose_hits=[],
            merged_hits=self._hits,
        )


class _FakeRecommender:
    def __init__(self, output: RecommendationOutput | None) -> None:
        self._output = output

    def recommend(self, raw_query, evidences, *, menus_by_place=None):
        return self._output


def test_search_pipeline_returns_recommendation_with_default_review_mode() -> None:
    hits = [
        RetrievedEvidence(
            restaurant_id="31378303",
            restaurant_name="라임",
            id="rev_01",
            review_id="rev_01",
            text="분위기 아늑하고 데이트하기 좋아요",
            similarity=0.69,
            matched_by=["primary"],
        )
    ]
    expected = RecommendationOutput(
        place_id="31378303",
        reason="아늑한 분위기에서 데이트하기 좋다는 리뷰가 있어요.",
        evidence=[EvidenceQuote(review_key="rev_01", quote="분위기 아늑하고 데이트하기 좋아요")],
    )
    retriever = _FakeRetriever(hits)
    pipeline = SearchRecommendationPipeline(
        interpreter=_FakeInterpreter(),
        retriever=retriever,
        recommender=_FakeRecommender(expected),
    )

    out = pipeline.search_and_recommend("2만 원 이하 조용한 초밥집, 데이트용")
    assert retriever.last_mode == "review"
    assert out is not None
    assert out.place_id == "31378303"
    assert out.evidence[0].review_key == "rev_01"


def test_search_pipeline_returns_none_when_no_hits() -> None:
    pipeline = SearchRecommendationPipeline(
        interpreter=_FakeInterpreter(),
        retriever=_FakeRetriever([]),
        recommender=_FakeRecommender(None),
    )
    assert pipeline.search_and_recommend("조건에 없는 질문") is None


def test_api_v1_search_assembles_visit_date_and_public_response(monkeypatch) -> None:
    expected = RecommendationOutput(
        place_id="31378303",
        reason="데이트하기 좋은 분위기라는 리뷰가 있어요.",
        evidence=[EvidenceQuote(review_key="rev_01", quote="분위기 아늑하고 데이트하기 좋아요")],
    )
    fake_pipeline = SimpleNamespace(
        search_and_recommend=lambda q: expected,
        _connection_factory=lambda: None,
    )
    monkeypatch.setattr(search_service, "get_default_pipeline", lambda: fake_pipeline)
    monkeypatch.setattr(
        search_service,
        "fetch_review_visit_dates",
        lambda conn_factory, keys: {k: "2026-11-29" for k in keys},
    )

    client = TestClient(app)
    res = client.post("/api/v1/search", json={"query": "2만 원 이하 조용한 초밥집, 데이트용"})
    assert res.status_code == 200
    body = res.json()
    assert len(body["results"]) == 1
    item = body["results"][0]
    assert item["place_id"] == "31378303"
    assert item["reason"] == "데이트하기 좋은 분위기라는 리뷰가 있어요."
    assert item["evidence"][0]["review_key"] == "rev_01"
    assert item["evidence"][0]["visit_date"] == "2026-11-29"


def test_search_places_service_attaches_visit_date() -> None:
    expected = RecommendationOutput(
        place_id="31378303",
        reason="데이트하기 좋아요.",
        evidence=[EvidenceQuote(review_key="rev_01", quote="분위기 아늑하고 데이트하기 좋아요")],
    )
    fake_pipeline = SimpleNamespace(
        search_and_recommend=lambda q: expected,
        _connection_factory=None,
    )
    resp = search_service.search_places(
        "2만 원 이하 조용한 초밥집",
        pipeline=fake_pipeline,
        visit_date_lookup=lambda keys: {"rev_01": "2026-11-29"},
    )
    assert len(resp.results) == 1
    assert resp.results[0]["evidence"][0]["visit_date"] == "2026-11-29"
