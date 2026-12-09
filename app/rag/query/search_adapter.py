"""Convert preprocessed text to the team search input model."""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
import re
from typing import TYPE_CHECKING, Literal

from .candidate_filters import MenuCondition, eligible_place_ids
from .constraints import LocatedLimit, QueryLimit, inspect_query_limits
from .matching import normalize, find_review_evidence
from .dictionaries import PurposeRule, EvidenceRule
from .menus import MenuAnalysis, analyze_menu_query
from .pipeline import preprocess_query
from .purposes import PurposeAnalysis, analyze_purposes

if TYPE_CHECKING:
    from app.rag.csv_repository import InMemoryHybridSearchRepository
    from app.rag.documents import (
        EvidenceReview, HybridSearchCandidate, PlaceSearchDocument, SearchContextPayload, SearchQueryInput,
    )

_OR = re.compile(r"(?<![가-힣a-z0-9])(?:또는|혹은|아니면)(?![가-힣a-z0-9])")
_ATTACHED_OR = re.compile(r"(?:이나|나)\s+")
_AND = re.compile(r"(?<!\d),(?!\d)|(?<![가-힣])그리고(?![가-힣])")
_MENU_SALE = re.compile(r"(?:판매하는|취급하는|파는)\s*(?:곳|매장|식당)")
_NON_SUPPORTING_CONTINUATION = re.compile(
    r"\s*(?:이|가|을|를|은|는|인|이라)?\s*"
    r"(?:않|못|없|아니|원했|기대했|생각하(?:고|며)|였으면|줄\s*알|지\s*(?:않|못|는))"
)


@dataclass(frozen=True)
class ReviewConditionAssessment:
    status: Literal["충족", "미충족", "확인 불가"]
    review_keys: tuple[str, ...] = ()


@dataclass
class CsvSearchReport:
    candidates: list[HybridSearchCandidate]
    context: SearchContextPayload
    issues: tuple[str, ...]
    review_assessments: dict[str, dict[str, ReviewConditionAssessment]]


class UnsupportedSearchConditions(ValueError):
    """Compatibility entry point cannot represent these conditions safely."""


@dataclass
class _SearchClause:
    text: str
    menu: MenuAnalysis
    purpose: PurposeAnalysis
    limits: list[LocatedLimit]
    menu_conditions: list[MenuCondition]


def build_search_query(
    query: str,
    *,
    menu_names: Iterable[str] = (),
    menu_aliases: Mapping[str, Iterable[str]] | None = None,
    purpose_terms: Mapping[str, PurposeRule | Iterable[str]] | None = None,
    menu_groups: Mapping[str, Iterable[str]] | None = None,
    direct_purpose_terms: Mapping[str, Iterable[str]] | None = None,
    preference_terms: Mapping[str, EvidenceRule | Iterable[str]] | None = None,
    facility_terms: Mapping[str, EvidenceRule | Iterable[str]] | None = None,
) -> SearchQueryInput:
    """사용자 입력을 실제 검색 요청으로 변환한다."""

    fields = preprocess_query(
        query,
        menu_names=menu_names,
        menu_aliases=menu_aliases,
        purpose_terms=purpose_terms,
        menu_groups=menu_groups,
        direct_purpose_terms=direct_purpose_terms,
        preference_terms=preference_terms,
        facility_terms=facility_terms,
    )

    from app.rag.documents import SearchQueryInput

    return SearchQueryInput(**fields)


def _menu_conditions(
    menu: MenuAnalysis, located: list[LocatedLimit], text: str,
) -> tuple[list[MenuCondition], list[str]]:
    bounds: list[list[QueryLimit]] = [[] for _ in menu.mentions]
    general = []
    issues = []
    for item in located:
        if item.limit.kind != "price_krw":
            continue
        previous = [i for i, mention in enumerate(menu.mentions) if mention.end <= item.start]
        if previous:
            index = previous[-1]
            intervening = text[menu.mentions[index].end:item.start]
            parts = _AND.split(intervening)
            if len(parts) > 1 and re.search(r"[가-힣]+(?:는|은|를|을)\s*$", parts[-1]):
                issues.append(f"가격을 연결할 메뉴를 확인할 수 없습니다: {item.limit.expression}")
                continue
            bounds[index].append(item.limit)
        elif len(menu.mentions) == 1:
            bounds[0].append(item.limit)
        elif not menu.mentions:
            general.append(item.limit)
        else:
            issues.append(f"가격을 연결할 메뉴를 확인할 수 없습니다: {item.limit.expression}")
    conditions = [MenuCondition(mention.names, tuple(prices)) for mention, prices in zip(menu.mentions, bounds)]
    if general:
        conditions.append(MenuCondition(price_limits=tuple(general)))
    if not menu.mentions and _MENU_SALE.search(menu.ranking_text):
        issues.append("판매 여부를 확인할 등록 메뉴를 찾지 못했습니다.")
    return conditions, issues


def search_csv_with_report(
    engine: InMemoryHybridSearchRepository,
    query: str,
    *,
    campus_distances: Mapping[str, str],
    menus_by_place: Mapping[str, Sequence[tuple[str, str | None]]],
    menu_aliases: Mapping[str, Iterable[str]] | None = None,
    menu_groups: Mapping[str, Iterable[str]] | None = None,
    assess_review: Callable[
        [str, HybridSearchCandidate],
        ReviewConditionAssessment
    ] | None = None,
    required_review_conditions: Iterable[str] = (),
    purpose_terms: Mapping[str, PurposeRule | Iterable[str]] | None = None,
    direct_purpose_terms: Mapping[str, Iterable[str]] | None = None,
    preference_terms: Mapping[str, EvidenceRule | Iterable[str]] | None = None,
    facility_terms: Mapping[str, EvidenceRule | Iterable[str]] | None = None,
) -> CsvSearchReport:
    """검색 조건을 분석하고 조건에 맞는 음식점과 리뷰 근거를 반환한다."""

    from app.rag.csv_repository import InMemoryHybridSearchRepository
    from app.rag.documents import SearchContextPayload, SearchQueryInput

    # --------------------------------------------------------
    # 1. 사용자 입력 정규화 및 검색 사전 준비
    # --------------------------------------------------------

    normalized = normalize(query)

    if not normalized:
        raise ValueError("검색어를 입력해 주세요.")

    names = tuple(dict.fromkeys(
        name
        for rows in menus_by_place.values()
        for name, _ in rows
    ))

    aliases = {
        name: tuple(terms)
        for name, terms in (menu_aliases or {}).items()
    }

    groups = {
        name: tuple(terms)
        for name, terms in (menu_groups or {}).items()
    }

    additional_evidence = tuple(required_review_conditions)

    full_menu = analyze_menu_query(
        normalized,
        names,
        aliases,
        groups,
    )

    # --------------------------------------------------------
    # 2. OR 조건에 따른 검색 문장 분리
    # --------------------------------------------------------

    # 예: 초밥 또는 라멘
    separators = {
        match.span()
        for match in _OR.finditer(full_menu.ranking_text)
    }

    # 예: 초밥이나 라멘
    for mention in full_menu.mentions:

        marker = _ATTACHED_OR.match(
            normalized,
            mention.end,
        )

        if marker and any(
            other.start >= marker.end()
            for other in full_menu.mentions
        ):
            separators.add(marker.span())

    starts = [
        0,
        *(end for _, end in sorted(separators)),
    ]

    ends = [
        *(start for start, _ in sorted(separators)),
        len(normalized),
    ]

    plans = []
    issues = []
    notices = []

    # --------------------------------------------------------
    # 3. 검색 조건 분석 및 검색 계획 구성
    # --------------------------------------------------------

    for start, end in zip(starts, ends):

        text = normalized[start:end]

        # 메뉴 조건 분석
        menu = (
            full_menu
            if not separators
            else analyze_menu_query(
                text,
                names,
                aliases,
                groups,
            )
        )

        # 방문 목적, 선호 조건, 시설 조건 분석
        purpose = analyze_purposes(
            text,
            purpose_terms,
            direct_purpose_terms,
            preference_terms,
            facility_terms,
        )

        # 가격 및 거리 조건 분석
        located, unsupported = inspect_query_limits(
            text,
            origin_context=normalized[:start],
        )

        conditions, unscoped = _menu_conditions(
            menu,
            located,
            text,
        )

        issues.extend((*unsupported, *unscoped))

        # 메뉴 요청을 인식했지만 판매 정보를 확인하지
        # 못했다면 해당 조건을 무시하고 추천하지 않는다.
        for term in menu.unresolved_terms:
            notices.append(
                f"'{term}'에 해당하는 판매 메뉴를 "
                "현재 데이터에서 확인할 수 없습니다."
            )

        plans.append(
            _SearchClause(
                text,
                menu,
                purpose,
                located,
                conditions,
            )
        )

    # 여러 대안에 조건을 어떻게 적용할지 불분명한 경우
    if separators and (
        any(not plan.text.strip() for plan in plans)
        or len({bool(plan.limits) for plan in plans}) > 1
        or any(_AND.search(plan.text) for plan in plans)
        or (
            any(
                plan.menu.mentions or plan.menu.unresolved_terms
                for plan in plans
            )
            and any(
                not plan.menu.mentions
                and not plan.menu.unresolved_terms
                and not plan.purpose.required_evidence
                for plan in plans
            )
        )
    ):
        issues.append(
            "여러 대안에서 조건의 적용 범위를 확인할 수 없습니다."
        )

    # OR에서는 확인 가능한 대안만 검색한다.
    # AND 또는 단일 요청은 미확인 메뉴가 있으면 중단한다.
    if separators and not issues:
        plans = [
            plan for plan in plans
            if not plan.menu.unresolved_terms
        ]

        if not plans:
            issues.extend(notices)
    else:
        issues.extend(notices)

    if issues:
        return CsvSearchReport(
            [],
            SearchContextPayload(query=query),
            tuple(dict.fromkeys(issues)),
            {},
        )

    # --------------------------------------------------------
    # 4. 검색 결과 저장 공간 준비
    # --------------------------------------------------------

    candidates = {}
    cards = {}
    qualification_rank = {}
    assessments = {}
    missing = set()

    # --------------------------------------------------------
    # 5. 검색 계획별 음식점 검색
    # --------------------------------------------------------

    for plan in plans:

        menu = plan.menu
        purpose = plan.purpose

        # ----------------------------------------------------
        # 5-1. 메뉴·가격·거리 필수 조건 적용
        # ----------------------------------------------------

        allowed = eligible_place_ids(
            (doc.place_id for doc in engine.docs),
            limits=(
                item.limit
                for item in plan.limits
                if item.limit.kind == "distance_m"
            ),
            campus_distances=campus_distances,
            menus_by_place=menus_by_place,
            menu_conditions=plan.menu_conditions,
            excluded_place_menus=menu.store_exclusions,
        )

        filtered = InMemoryHybridSearchRepository(
            [
                doc
                for doc in engine.docs
                if doc.place_id in allowed
            ],
            engine.reviews_by_place,
        )

        # ----------------------------------------------------
        # 5-2. 제외 표현 제거 및 검색 요청 구성
        # ----------------------------------------------------

        ranking_text = list(menu.ranking_text)

        for start, end in purpose.excluded_spans:
            ranking_text[start:end] = " " * (end - start)

        semantic = "".join(ranking_text).strip() or " "

        # 사용자가 직접 입력한 표현 중심의 검색
        direct = SearchQueryInput(
            raw_query=semantic,
            expanded_keywords=purpose.direct,
            top_k_places=30,
        )

        # 메뉴 별칭 및 관련 검색 표현을 확장한 검색
        expanded = direct.model_copy(update={
            "expanded_keywords": list(dict.fromkeys((
                *purpose.direct,
                *menu.keywords,
                *purpose.inferred,
            ))),
            "purpose_tags": purpose.tags,
        })

        # ----------------------------------------------------
        # 5-3. 음식점 검색 및 초기 순위 결정
        # ----------------------------------------------------

        ordered = _rank_places(
            filtered,
            direct,
            expanded,
        )

        shortlist = InMemoryHybridSearchRepository(
            ordered,
            engine.reviews_by_place,
        )

        found, context = shortlist.search_and_build_context(
            expanded,
            max_cards=len(ordered),
        )

        by_id = {
            candidate.place.place_id: candidate
            for candidate in found
        }

        context_cards = {
            card.place_id: card
            for card in context.cards
        }

        # ----------------------------------------------------
        # 6. 음식점별 리뷰 분석 및 조건 검증
        # ----------------------------------------------------

        for rank, doc in enumerate(ordered):

            candidate = by_id.get(doc.place_id)

            if candidate is None:
                continue

            # ------------------------------------------------
            # 6-1. 관련 리뷰 검색 및 필수 조건 정리
            # ------------------------------------------------

            reviews = _rank_reviews(
                shortlist,
                doc.place_id,
                direct,
                candidate.evidence_reviews,
            )

            review_conditions = tuple(dict.fromkeys((
                *purpose.required_evidence,
                *additional_evidence,
            )))

            # ------------------------------------------------
            # 6-2. 직접·간접 선호 조건의 검색 순위 반영
            # ------------------------------------------------

            supported_reviews = {}
            preference_score = 0.0

            for label, evidence in purpose.preference_evidence.items():

                positive, negative = _condition_reviews(
                    shortlist,
                    doc.place_id,
                    direct,
                    evidence,
                )

                # 직접 요청한 조건에 더 높은 가중치를 부여한다.
                weight = (
                    3.0
                    if label in purpose.direct_preferences
                    else 1.0
                )

                # 긍정 근거만 존재하면 검색 순위를 높인다.
                if positive and not negative:

                    preference_score += weight

                    for review in positive:
                        supported_reviews.setdefault(
                            review.review_key,
                            review,
                        )

                # 부정 근거만 존재하면 검색 순위를 낮춘다.
                elif negative and not positive:

                    preference_score -= weight

                # 긍정·부정 근거가 모두 있거나
                # 근거가 없으면 순위를 조정하지 않는다.

            # 검색 순위가 지나치게 변경되지 않도록 제한한다.
            rank -= max(
                -6.0,
                min(preference_score, 6.0),
            )

            # 선호 조건을 뒷받침하는 리뷰를 추가한다.
            if supported_reviews and not review_conditions:

                reviews = [
                    *supported_reviews.values(),
                    *(
                        review
                        for review in reviews
                        if review.review_key not in supported_reviews
                    ),
                ]

                reviews = reviews[:direct.evidence_per_place]

            # ------------------------------------------------
            # 6-3. 필수 시설 조건의 리뷰 근거 확인
            # ------------------------------------------------

            dictionary_verdicts = {}
            condition_reviews = {}

            for condition in review_conditions:

                evidence = purpose.facility_evidence.get(
                    condition
                )

                if not evidence:
                    continue

                positive, negative = _condition_reviews(
                    shortlist,
                    doc.place_id,
                    direct,
                    evidence,
                )

                verdict = _assess_dictionary_condition(
                    positive,
                    negative,
                )

                dictionary_verdicts[condition] = verdict

                # 필수 조건 판단에 사용한 리뷰를 저장한다.
                for review in (*positive, *negative):

                    condition_reviews.setdefault(
                        review.review_key,
                        review,
                    )

            # 필수 조건의 판단 근거를 검색 결과에 포함한다.
            reviews = [
                *condition_reviews.values(),
                *(
                    review
                    for review in reviews
                    if review.review_key not in condition_reviews
                ),
            ]

            candidate = candidate.model_copy(update={
                "evidence_reviews": reviews,
            })

            # 외부 검증 함수가 있으면 우선 사용한다.
            if assess_review is not None:

                verdicts = _review_assessments(
                    candidate,
                    review_conditions,
                    assess_review,
                )

            # 외부 검증 함수가 없으면 사전 기반 결과를 사용한다.
            else:

                verdicts = {
                    condition: dictionary_verdicts.get(
                        condition,
                        ReviewConditionAssessment("확인 불가"),
                    )
                    for condition in review_conditions
                }

            # ------------------------------------------------
            # 6-4. 필수 조건 미충족 음식점 제외
            # ------------------------------------------------

            if doc.place_id not in candidates:

                assessments.setdefault(
                    doc.place_id,
                    {},
                ).update(verdicts)

            unresolved = [
                condition
                for condition, result in verdicts.items()
                if result.status != "충족"
            ]

            # 필수 조건을 충족하지 못했거나
            # 충족 여부를 확인할 수 없는 음식점은 제외한다.
            if unresolved:

                missing.update(unresolved)

                continue

            # ------------------------------------------------
            # 6-5. 최종 후보 및 리뷰 근거 저장
            # ------------------------------------------------

            # 처음 등장한 매장은 순위와 관계없이 저장하고,
            # 이미 저장된 매장은 기존보다 순위가 높을 때 갱신한다.
            if rank < qualification_rank.get(
                doc.place_id,
                float("inf"),
            ):

                candidates[doc.place_id] = candidate

                qualification_rank[doc.place_id] = rank

                assessments[doc.place_id] = verdicts

                if doc.place_id in context_cards:

                    quotes = [
                        f"[{review.visit_date or '날짜미상'}] "
                        f"{review.review_text}"
                        for review in reviews
                    ]

                    cards[doc.place_id] = (
                        context_cards[doc.place_id].model_copy(
                            update={"evidence_quotes": quotes}
                        )
                    )

    # --------------------------------------------------------
    # 7. 검색 결과 정렬 및 최종 반환
    # --------------------------------------------------------

    # 필수 조건을 충족한 음식점이 없는 경우
    if not candidates and missing:

        issues.append(
            "리뷰 근거로 조건 충족을 확인하지 못했습니다: "
            f"{', '.join(sorted(missing))}"
        )

    # 조정된 검색 순위를 기준으로 음식점을 정렬한다.
    ranked = sorted(
        candidates,
        key=qualification_rank.__getitem__,
    )

    # 답변 생성에 사용할 상위 3개 음식점의 자료
    context = SearchContextPayload(
        query=query,
        cards=[
            cards[key]
            for key in ranked
            if key in cards
        ][:3],
    )

    # 최종 검색 결과는 상위 10개 음식점으로 제한한다.
    return CsvSearchReport(
        [candidates[key] for key in ranked[:10]],
        context,
        tuple(dict.fromkeys((*issues, *notices))),
        assessments,
    )


def _rank_places(
    engine: InMemoryHybridSearchRepository, direct: SearchQueryInput, expanded: SearchQueryInput,
) -> list[PlaceSearchDocument]:
    """Use the original-query ranking more heavily than the expansion ranking."""
    scores = {}
    docs = {}
    for request, weight in ((direct, 1.0), (expanded, 0.25)):
        for rank, doc in enumerate(engine.search_places_hybrid(request), start=1):
            key = doc.place_id
            docs[key] = doc
            scores[key] = scores.get(key, 0.0) + weight / rank
    return [docs[key] for key in sorted(scores, key=scores.get, reverse=True)[:30]]


def _rank_reviews(
    engine: InMemoryHybridSearchRepository, place_id: str, direct: SearchQueryInput,
    expanded: list[EvidenceReview],
) -> list[EvidenceReview]:
    direct_reviews = engine.search_evidence_reviews(place_id, direct)
    scores = {}
    reviews = {}
    for ranked, weight in ((direct_reviews, 1.0), (expanded, 0.25)):
        for rank, review in enumerate(ranked, start=1):
            key = review.review_key
            reviews[key] = review
            scores[key] = scores.get(key, 0.0) + weight / rank
    return [reviews[key] for key in sorted(scores, key=scores.get, reverse=True)[:direct.evidence_per_place]]


def _preference_reviews(
    engine: InMemoryHybridSearchRepository,
    place_id: str,
    request: SearchQueryInput,
    preferences: Iterable[tuple[str, ...]],
) -> list[EvidenceReview]:
    """Look for review text that supports a preference explicitly mentioned in the query."""
    supported = {}
    for terms in preferences:
        lookup = request.model_copy(update={
            "raw_query": "", "expanded_keywords": list(terms), "evidence_per_place": 10,
        })
        for review in engine.search_evidence_reviews(place_id, lookup):
            text = normalize(review.normalized_text)
            if any(
                not _NON_SUPPORTING_CONTINUATION.match(text, match.end())
                for term in terms for match in re.finditer(re.escape(term), text)
            ):
                supported.setdefault(review.review_key, review)
                break
    return list(supported.values())


def _condition_reviews(
    engine: InMemoryHybridSearchRepository,
    place_id: str,
    request: SearchQueryInput,
    evidence: Mapping[str, Iterable[str]],
) -> tuple[list[EvidenceReview], list[EvidenceReview]]:
    """조건을 충족하거나 충족하지 않는 리뷰를 구분한다."""

    positive_terms = tuple(evidence.get("positive", ()))
    negative_terms = tuple(evidence.get("negative", ()))

    positive_reviews = {}
    negative_reviews = {}

    # 긍정 표현과 부정 표현을 각각 검색한다.
    for terms in (positive_terms, negative_terms):

        if not terms:
            continue

        lookup = request.model_copy(update={
            "raw_query": "",
            "expanded_keywords": list(terms),
            "evidence_per_place": 10,
        })

        for review in engine.search_evidence_reviews(
            place_id,
            lookup,
        ):

            hits = find_review_evidence(
                review.normalized_text,
                positive_terms,
                negative_terms,
            )

            if hits["positive"]:
                positive_reviews[review.review_key] = review

            if hits["negative"]:
                negative_reviews[review.review_key] = review

    return (
        list(positive_reviews.values()),
        list(negative_reviews.values()),
    )


def _assess_dictionary_condition(
    positive_reviews: list[EvidenceReview],
    negative_reviews: list[EvidenceReview],
) -> ReviewConditionAssessment:
    """리뷰 근거를 바탕으로 필수 조건의 충족 여부를 판단한다."""

    # 긍정·부정 근거가 동시에 존재하면 확정하지 않는다.
    if positive_reviews and negative_reviews:

        return ReviewConditionAssessment("확인 불가")

    if positive_reviews:

        return ReviewConditionAssessment(
            status="충족",
            review_keys=tuple(
                review.review_key
                for review in positive_reviews
            ),
        )

    if negative_reviews:

        return ReviewConditionAssessment(
            status="미충족",
            review_keys=tuple(
                review.review_key
                for review in negative_reviews
            ),
        )

    return ReviewConditionAssessment("확인 불가")


def _review_assessments(
    candidate: HybridSearchCandidate, conditions: Iterable[str],
    assessor: Callable[[str, HybridSearchCandidate], ReviewConditionAssessment] | None,
) -> dict[str, ReviewConditionAssessment]:
    available = {review.review_key for review in candidate.evidence_reviews}
    verdicts = {}
    for condition in conditions:
        verdict = assessor(condition, candidate) if assessor else ReviewConditionAssessment("확인 불가")
        if verdict.status not in ("충족", "미충족") or not verdict.review_keys or not set(verdict.review_keys) <= available:
            verdict = ReviewConditionAssessment("확인 불가")
        verdicts[condition] = verdict
    return verdicts


def search_csv_with_constraints(
    engine: InMemoryHybridSearchRepository,
    query: str,
    *,
    campus_distances: Mapping[str, str],
    menus_by_place: Mapping[str, Sequence[tuple[str, str | None]]],
    menu_aliases: Mapping[str, Iterable[str]] | None = None,
    menu_groups: Mapping[str, Iterable[str]] | None = None,
    purpose_terms: Mapping[str, PurposeRule | Iterable[str]] | None = None,
    direct_purpose_terms: Mapping[str, Iterable[str]] | None = None,
    preference_terms: Mapping[str, EvidenceRule | Iterable[str]] | None = None,
    facility_terms: Mapping[str, EvidenceRule | Iterable[str]] | None = None,
) -> tuple[list[HybridSearchCandidate], SearchContextPayload]:
    """기존 검색 호출 방식을 유지하면서 신규 조건을 전달한다."""

    report = search_csv_with_report(
        engine,
        query,
        campus_distances=campus_distances,
        menus_by_place=menus_by_place,
        menu_aliases=menu_aliases,
        menu_groups=menu_groups,
        purpose_terms=purpose_terms,
        direct_purpose_terms=direct_purpose_terms,
        preference_terms=preference_terms,
        facility_terms=facility_terms,
    )

    if report.issues:
        raise UnsupportedSearchConditions(
            " ".join(report.issues)
        )

    return report.candidates, report.context
