"""app.rag.recommender 단위 테스트."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from app.rag.dual_retriever import RetrievedEvidence
from app.rag.recommender import (
    LLMRestaurantRecommender,
    ParentDocumentEvidence,
    RecommendationOutput,
    build_parent_document_evidences,
    format_context_for_llm,
    validate_and_ground_recommendation,
)


def _sample_evidences() -> list[ParentDocumentEvidence]:
    hits = [
        RetrievedEvidence(
            restaurant_id="2028922353",
            restaurant_name="스시잠비",
            id="rev_a:1",
            review_id="rev_a",
            text="분위기 넘 좋아요,, 데이트하기에 최적인 곳입니다!!",
            similarity=0.5318,
            matched_by=["purpose"],
        ),
        RetrievedEvidence(
            restaurant_id="1433153629",
            restaurant_name="이자카야 우규 신촌점",
            id="rev_b:3",
            review_id="rev_b",
            text="신촌에서 겨울에 데이트하기 좋은 맛집으로 추천합니다!",
            similarity=0.5979,
            matched_by=["primary", "purpose"],
        ),
    ]
    parents = {
        "rev_a": "분위기 넘 좋아요,, 데이트하기에 최적인 곳입니다!! 차완무시랑 우동도 포함돼요.",
        "rev_b": "인스타에서 방어 맛집이라고 해서 방문했어요. 신촌에서 겨울에 데이트하기 좋은 맛집으로 추천합니다!",
    }
    return build_parent_document_evidences(hits, parents, max_review_chars=200)


def test_build_parent_document_evidences_and_format() -> None:
    evidences = _sample_evidences()
    assert len(evidences) == 2
    assert "차완무시랑 우동" in evidences[0].parent_review_text
    rendered = format_context_for_llm(evidences)
    assert "restaurant_id=2028922353" in rendered
    assert "매칭 문장:" in rendered
    assert "리뷰 원문:" in rendered


def test_validate_and_ground_filters_foreign_review_ids() -> None:
    evidences = _sample_evidences()
    raw_out = RecommendationOutput(
        restaurant_id="2028922353",
        restaurant_name="스시잠비",
        reason="데이트 분위기와 구성이 우수합니다.",
        evidence_review_ids=["rev_a", "rev_b", "hallucinated_id"],
    )
    grounded = validate_and_ground_recommendation(raw_out, evidences)
    assert grounded.restaurant_id == "2028922353"
    assert grounded.evidence_review_ids == ["rev_a"]


def test_validate_and_ground_rejects_unknown_restaurant() -> None:
    evidences = _sample_evidences()
    raw_out = RecommendationOutput(
        restaurant_id="9999999999",
        restaurant_name="없는식당",
        reason="근거 없음",
        evidence_review_ids=["rev_a"],
    )
    with pytest.raises(ValueError, match="후보 목록에 없는 restaurant_id"):
        validate_and_ground_recommendation(raw_out, evidences)


def test_llm_recommender_calls_structured_parse() -> None:
    evidences = _sample_evidences()
    expected = RecommendationOutput(
        restaurant_id="2028922353",
        restaurant_name="스시잠비",
        reason="초밥 구성과 데이트 분위기가 모두 리뷰에서 확인됩니다.",
        evidence_review_ids=["rev_a"],
    )

    class _FakeCompletions:
        def __init__(self) -> None:
            self.called_kwargs = None

        def parse(self, **kwargs):
            self.called_kwargs = kwargs
            return SimpleNamespace(
                choices=[SimpleNamespace(message=SimpleNamespace(parsed=expected))]
            )

    fake_completions = _FakeCompletions()
    fake_client = SimpleNamespace(
        beta=SimpleNamespace(chat=SimpleNamespace(completions=fake_completions))
    )

    recommender = LLMRestaurantRecommender(model_name="gpt-4o-mini", client=fake_client)
    result = recommender.recommend("신촌역 근처 2만 원 이하 조용한 초밥집, 데이트용", evidences)

    assert result.restaurant_id == "2028922353"
    assert result.evidence_review_ids == ["rev_a"]
    assert fake_completions.called_kwargs["model"] == "gpt-4o-mini"
    assert fake_completions.called_kwargs["response_format"] is RecommendationOutput
