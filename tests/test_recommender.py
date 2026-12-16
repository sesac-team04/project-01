"""app.rag.recommender 단위 테스트 (docs/api-spec.md 4단계 규격)."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from app.rag.dual_retriever import RetrievedEvidence
from app.rag.recommender import (
    EvidenceQuote,
    LLMRecommendationDecision,
    LLMRestaurantRecommender,
    ParentDocumentEvidence,
    PlaceMenuItem,
    build_parent_document_evidences,
    format_context_for_llm,
    format_review_count_label,
    is_quote_in_review,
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


def test_build_parent_document_evidences_and_format_with_menus_and_review_counts() -> None:
    evidences = _sample_evidences()
    menus = {
        "2028922353": [
            PlaceMenuItem(menu_name="모둠초밥", price=17000, price_raw="17,000원"),
            PlaceMenuItem(menu_name="연어초밥", price=19000, price_raw="19,000원"),
        ]
    }
    review_counts = {"2028922353": 342, "1433153629": 500}
    assert len(evidences) == 2
    assert "차완무시랑 우동" in evidences[0].parent_review_text
    assert format_review_count_label(342) == "342개"
    assert format_review_count_label(500) == "500개 이상"
    rendered = format_context_for_llm(
        evidences, menus_by_place=menus, review_counts_by_place=review_counts
    )
    assert "[후보 매장 정보]" in rendered
    assert "리뷰 수: 342개" in rendered
    assert "리뷰 수: 500개 이상" in rendered
    assert "모둠초밥 17,000원" in rendered
    assert "place_id=2028922353" in rendered
    assert "review_key=rev_a" in rendered
    assert "매칭 문장:" in rendered
    assert "리뷰 원문:" in rendered


def test_is_quote_in_review_ignores_whitespace() -> None:
    assert is_quote_in_review(
        "데이트하기에 최적인곳입니다!!",
        "분위기 넘 좋아요,, 데이트하기에 최적인 곳입니다!!",
    )
    assert not is_quote_in_review(
        "존재하지 않는 문장입니다",
        "분위기 넘 좋아요,, 데이트하기에 최적인 곳입니다!!",
    )


def test_validate_and_ground_filters_foreign_ids_and_hallucinated_quotes() -> None:
    evidences = _sample_evidences()
    decision = LLMRecommendationDecision(
        can_recommend=True,
        place_id="2028922353",
        reason="데이트하기 좋은 분위기라는 리뷰가 있고, 모둠초밥이 17,000원이라 2만 원 이하로 즐길 수 있어요.",
        evidence=[
            EvidenceQuote(
                review_key="rev_a",
                quote="데이트하기에 최적인 곳입니다!!",
            ),
            EvidenceQuote(
                review_key="rev_a",
                quote="리뷰에 없는 지어낸 문장",
            ),
            EvidenceQuote(
                review_key="rev_b",
                quote="신촌에서 겨울에 데이트하기 좋은 맛집으로 추천합니다!",
            ),
            EvidenceQuote(
                review_key="hallucinated_id",
                quote="데이트하기에 최적인 곳입니다!!",
            ),
        ],
    )
    grounded = validate_and_ground_recommendation(decision, evidences)
    assert grounded is not None
    assert grounded.place_id == "2028922353"
    assert len(grounded.evidence) == 1
    assert grounded.evidence[0].review_key == "rev_a"
    assert grounded.evidence[0].quote == "데이트하기에 최적인 곳입니다!!"


def test_validate_and_ground_returns_none_when_declined_or_ungrounded() -> None:
    evidences = _sample_evidences()

    # 1. LLM이 추천 보류
    declined = LLMRecommendationDecision(can_recommend=False)
    assert validate_and_ground_recommendation(declined, evidences) is None

    # 2. 후보에 없는 place_id
    unknown_place = LLMRecommendationDecision(
        can_recommend=True,
        place_id="9999999999",
        reason="없는 식당",
        evidence=[EvidenceQuote(review_key="rev_a", quote="데이트하기에 최적인 곳입니다!!")],
    )
    assert validate_and_ground_recommendation(unknown_place, evidences) is None

    # 3. quote가 원문에 하나도 맞지 않음 -> 결과 없음(None)
    bad_quote = LLMRecommendationDecision(
        can_recommend=True,
        place_id="2028922353",
        reason="근거 불일치",
        evidence=[EvidenceQuote(review_key="rev_a", quote="완전히 다른 지어낸 문장")],
    )
    assert validate_and_ground_recommendation(bad_quote, evidences) is None


def test_recommender_model_priority(monkeypatch) -> None:
    monkeypatch.setenv("LLM_MODEL", " preferred-model ")
    monkeypatch.setenv("OPENAI_MODEL", "alternate-model")
    assert LLMRestaurantRecommender("explicit-model").model_name == "explicit-model"
    assert LLMRestaurantRecommender().model_name == "preferred-model"
    monkeypatch.setenv("LLM_MODEL", "  ")
    assert LLMRestaurantRecommender().model_name == "alternate-model"


def test_recommender_requires_model(monkeypatch) -> None:
    monkeypatch.delenv("LLM_MODEL", raising=False)
    monkeypatch.delenv("OPENAI_MODEL", raising=False)
    with pytest.raises(RuntimeError, match="LLM_MODEL.*OPENAI_MODEL"):
        LLMRestaurantRecommender()


def test_llm_recommender_calls_structured_parse_and_handles_empty() -> None:
    evidences = _sample_evidences()
    menus = {"2028922353": [PlaceMenuItem(menu_name="모둠초밥", price=17000)]}
    expected = LLMRecommendationDecision(
        can_recommend=True,
        place_id="2028922353",
        reason="데이트하기 좋은 분위기라는 리뷰가 있어요. 대표 메뉴인 모둠초밥이 17,000원이라 2만 원 이하로 먹을 수 있어요.",
        evidence=[
            EvidenceQuote(
                review_key="rev_a",
                quote="분위기 넘 좋아요,, 데이트하기에 최적인 곳입니다!!",
            )
        ],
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

    recommender = LLMRestaurantRecommender(model_name="test-model", client=fake_client)

    # 후보가 비어 있으면 API 호출 없이 None 반환
    assert recommender.recommend("아무 질문", []) is None
    assert fake_completions.called_kwargs is None

    result = recommender.recommend(
        "신촌역 근처 2만 원 이하 조용한 초밥집, 데이트용",
        evidences,
        menus_by_place=menus,
        review_counts_by_place={"2028922353": 500},
    )

    assert result is not None
    assert result.place_id == "2028922353"
    assert len(result.evidence) == 1
    assert result.evidence[0].review_key == "rev_a"
    assert "모둠초밥 17,000원" in fake_completions.called_kwargs["messages"][1]["content"]
    assert "리뷰 수: 500개 이상" in fake_completions.called_kwargs["messages"][1]["content"]
    assert fake_completions.called_kwargs["model"] == "test-model"
    assert fake_completions.called_kwargs["response_format"] is LLMRecommendationDecision
