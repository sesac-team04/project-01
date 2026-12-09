"""Convert preprocessed text to the team search input model."""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
import re
from typing import TYPE_CHECKING, Literal

from .candidate_filters import MenuCondition, eligible_place_ids
from .constraints import LocatedLimit, QueryLimit, inspect_query_limits
from .matching import normalize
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
    purpose_terms: Mapping[str, Iterable[str]] | None = None,
    menu_groups: Mapping[str, Iterable[str]] | None = None,
    direct_purpose_terms: Mapping[str, Iterable[str]] | None = None,
    preference_terms: Mapping[str, Iterable[str]] | None = None,
) -> SearchQueryInput:
    """Pass the original query, expansion keywords, and purpose tags to search."""
    fields = preprocess_query(
        query,
        menu_names=menu_names,
        menu_aliases=menu_aliases,
        purpose_terms=purpose_terms,
        menu_groups=menu_groups,
        direct_purpose_terms=direct_purpose_terms,
        preference_terms=preference_terms,
    )
    # Load the search dependency only when building a search request.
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
    assess_review: Callable[[str, HybridSearchCandidate], ReviewConditionAssessment] | None = None,
    required_review_conditions: Iterable[str] = (),
    purpose_terms: Mapping[str, Iterable[str]] | None = None,
    direct_purpose_terms: Mapping[str, Iterable[str]] | None = None,
    preference_terms: Mapping[str, Iterable[str]] | None = None,
) -> CsvSearchReport:
    """Return ranked matches and report request conditions that cannot be established."""
    from app.rag.csv_repository import InMemoryHybridSearchRepository
    from app.rag.documents import SearchContextPayload, SearchQueryInput

    normalized = normalize(query)
    if not normalized:
        raise ValueError("검색어를 입력해 주세요.")
    names = tuple(dict.fromkeys(name for rows in menus_by_place.values() for name, _ in rows))
    aliases = {name: tuple(terms) for name, terms in (menu_aliases or {}).items()}
    groups = {name: tuple(terms) for name, terms in (menu_groups or {}).items()}
    additional_evidence = tuple(required_review_conditions)
    full_menu = analyze_menu_query(normalized, names, aliases, groups)
    separators = {m.span() for m in _OR.finditer(full_menu.ranking_text)}
    for mention in full_menu.mentions:
        marker = _ATTACHED_OR.match(normalized, mention.end)
        if marker and any(other.start >= marker.end() for other in full_menu.mentions):
            separators.add(marker.span())
    starts = [0, *(end for _, end in sorted(separators))]
    ends = [*(start for start, _ in sorted(separators)), len(normalized)]
    plans = []
    issues = []
    for start, end in zip(starts, ends):
        text = normalized[start:end]
        menu = full_menu if not separators else analyze_menu_query(text, names, aliases, groups)
        purpose = analyze_purposes(text, purpose_terms, direct_purpose_terms, preference_terms)
        located, unsupported = inspect_query_limits(text, origin_context=normalized[:start])
        conditions, unscoped = _menu_conditions(menu, located, text)
        issues.extend((*unsupported, *unscoped))
        plans.append(_SearchClause(text, menu, purpose, located, conditions))
    if separators and (
        any(not plan.text.strip() for plan in plans)
        or len({bool(plan.limits) for plan in plans}) > 1
        or any(_AND.search(plan.text) for plan in plans)
        or (any(plan.menu.mentions for plan in plans)
            and any(not plan.menu.mentions and not plan.purpose.required_evidence for plan in plans))
    ):
        issues.append("여러 대안에서 조건의 적용 범위를 확인할 수 없습니다.")
    if issues:
        return CsvSearchReport([], SearchContextPayload(query=query), tuple(dict.fromkeys(issues)), {})

    candidates = {}
    cards = {}
    qualification_rank = {}
    assessments = {}
    missing = set()
    for plan in plans:
        menu, purpose = plan.menu, plan.purpose
        allowed = eligible_place_ids(
            (doc.place_id for doc in engine.docs),
            limits=(item.limit for item in plan.limits if item.limit.kind == "distance_m"),
            campus_distances=campus_distances, menus_by_place=menus_by_place,
            menu_conditions=plan.menu_conditions, excluded_place_menus=menu.store_exclusions,
        )
        filtered = InMemoryHybridSearchRepository(
            [doc for doc in engine.docs if doc.place_id in allowed], engine.reviews_by_place
        )
        ranking_text = list(menu.ranking_text)
        for start, end in purpose.excluded_spans:
            ranking_text[start:end] = " " * (end - start)
        semantic = "".join(ranking_text).strip() or " "
        direct = SearchQueryInput(raw_query=semantic, expanded_keywords=purpose.direct, top_k_places=30)
        expanded = direct.model_copy(update={
            "expanded_keywords": list(dict.fromkeys((*purpose.direct, *menu.keywords, *purpose.inferred))),
            "purpose_tags": purpose.tags,
        })
        ordered = _rank_places(filtered, direct, expanded)
        shortlist = InMemoryHybridSearchRepository(ordered, engine.reviews_by_place)
        found, context = shortlist.search_and_build_context(expanded, max_cards=len(ordered))
        by_id = {candidate.place.place_id: candidate for candidate in found}
        context_cards = {card.place_id: card for card in context.cards}
        for rank, doc in enumerate(ordered):
            candidate = by_id.get(doc.place_id)
            if candidate is None:
                continue
            reviews = _rank_reviews(shortlist, doc.place_id, direct, candidate.evidence_reviews)
            review_conditions = tuple(dict.fromkeys((*purpose.required_evidence, *additional_evidence)))
            if purpose.review_preferences:
                supported = _preference_reviews(shortlist, doc.place_id, direct, purpose.review_preferences)
                if not review_conditions:
                    preferred_keys = {review.review_key for review in supported}
                    reviews = [*supported, *(review for review in reviews if review.review_key not in preferred_keys)]
                    reviews = reviews[:direct.evidence_per_place]
                # A preference can improve rank without removing a candidate.
                rank -= min(len(supported), 2) * 3
            candidate = candidate.model_copy(update={"evidence_reviews": reviews})
            verdicts = _review_assessments(candidate, review_conditions, assess_review)
            if doc.place_id not in candidates:
                assessments.setdefault(doc.place_id, {}).update(verdicts)
            unresolved = [condition for condition, result in verdicts.items() if result.status != "충족"]
            if unresolved:
                missing.update(unresolved)
                continue
            if rank < qualification_rank.get(doc.place_id, len(ordered)):
                candidates[doc.place_id] = candidate
                qualification_rank[doc.place_id] = rank
                assessments[doc.place_id] = verdicts
                if doc.place_id in context_cards:
                    quotes = [f"[{review.visit_date or '날짜미상'}] {review.review_text}" for review in reviews]
                    cards[doc.place_id] = context_cards[doc.place_id].model_copy(update={"evidence_quotes": quotes})
    if not candidates and missing:
        issues.append(f"리뷰 근거로 조건 충족을 확인하지 못했습니다: {', '.join(sorted(missing))}")
    ranked = sorted(candidates, key=qualification_rank.__getitem__)
    context = SearchContextPayload(query=query, cards=[cards[key] for key in ranked if key in cards][:3])
    return CsvSearchReport([candidates[key] for key in ranked[:10]], context, tuple(issues), assessments)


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
) -> tuple[list[HybridSearchCandidate], SearchContextPayload]:
    """Keep existing tuple callers and surface unverified conditions as an error."""
    report = search_csv_with_report(
        engine, query, campus_distances=campus_distances, menus_by_place=menus_by_place,
        menu_aliases=menu_aliases, menu_groups=menu_groups,
    )
    if report.issues:
        raise UnsupportedSearchConditions(" ".join(report.issues))
    return report.candidates, report.context
