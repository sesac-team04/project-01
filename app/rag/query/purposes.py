"""Extract visit purposes, preferences and facility requirements."""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
import re

from .matching import (
    PARTICLES,
    exclusion_end,
    mention_matches,
    normalize,
    optional_end,
)


# ------------------------------------------------------------
# 1. 기본 검색 조건 및 표현
# ------------------------------------------------------------

DEFAULT_PURPOSE_TERMS = {
    "혼밥": ("혼자 먹기", "혼자 식사"),
    "데이트": ("연인과 식사",),
    "회식": ("회사 모임",),
    "단체 모임": ("여럿이 식사", "단체 식사"),
    "가족 식사": ("가족 모임",),
    "친구 모임": ("친구와 식사",),
    "기념일": ("기념일 식사",),
    "소개팅": (),
    "혼술": ("혼자 술 마시기",),
    "점심 식사": (),
    "저녁 식사": (),
}

_PREFERENCES = {
    "가성비": ("가격 대비", "저렴한"),
}

_FACILITIES = {
    "룸": ("개별 룸", "프라이빗 룸", "룸"),
    "단체석": ("단체석",),
    "아기 의자": ("아기 의자", "유아 의자"),
    "유모차 출입": ("유모차",),
    "계단 없는 출입": ("계단 없이", "무단차"),
    "주차": ("주차장", "주차 가능"),
    "예약": ("예약 가능",),
    "1인석": ("일인석",),
    "바 좌석": ("바 테이블",),
}

# 시설 조건을 찾을 때 추가로 사용할 입력 표현
_FACILITY_INPUT_ALIASES = {
    "주차": ("주차장",),
    "개별 룸": ("룸",),
    "유아 의자": ("아기 의자",),
    "무단차 출입": ("계단 없는 출입",),
}

_PURPOSE_SUFFIXES = (
    "할", "하기", "하는", "하려고", "하기에",
    "용", "의", *PARTICLES,
)

# 기존 시설 조건 이름과의 호환성을 유지한다.
_FACILITY_LABELS = {
    "개별 룸": "룸",
    "유아 의자": "아기 의자",
    "무단차 출입": "계단 없는 출입",
}

# 해당 시설이 없는 곳을 요청하는 경우
_ABSENCE = re.compile(
    r"\s*(?:(?:이|가)\s*)?"
    r"(?:없(?:는|어야)|불가(?:한)?|"
    r"안\s*되(?:는|어야))"
    r"(?![가-힣])"
)

# 시설이 없는 매장을 제외하는 경우
# 예: 주차 안 되는 곳 제외
_NEGATIVE_PLACE_EXCLUSION = re.compile(
    r"\s*(?:(?:이|가)\s*)?"
    r"(?:없는|안\s*되는|불가능한|불가인)"
    r"\s*(?:곳|매장|식당)(?:은|는|을|를)?"
    r"\s*(?:제외(?:하고|해\s*줘)?|빼고|말고|빼줘)"
)


# ------------------------------------------------------------
# 2. 분석 결과 구조
# ------------------------------------------------------------

@dataclass
class PurposeAnalysis:
    tags: list[str]
    direct: list[str]
    inferred: list[str]
    required_evidence: tuple[str, ...]
    excluded_spans: list[tuple[int, int]]
    review_preferences: list[tuple[str, ...]]

    # 직접 요청한 선호 조건
    direct_preferences: list[str] = field(
        default_factory=list
    )

    # 방문 목적에서 간접적으로 추론한 선호 조건
    inferred_preferences: list[str] = field(
        default_factory=list
    )

    # 방문 목적을 확인하기 위한 리뷰 표현
    purpose_review_terms: dict[str, tuple[str, ...]] = field(
        default_factory=dict
    )

    # 선호 조건별 긍정·부정 리뷰 표현
    preference_evidence: dict = field(
        default_factory=dict
    )

    # 시설 조건별 긍정·부정 리뷰 표현
    facility_evidence: dict = field(
        default_factory=dict
    )


@dataclass
class ConditionMatch:
    included: list[str]
    excluded: list[str]
    absent: list[str]
    excluded_spans: list[tuple[int, int]]


# ------------------------------------------------------------
# 3. 기존 사전과 신규 사전 구조 처리
# ------------------------------------------------------------

def _unique_terms(
    terms: Iterable[str],
) -> tuple[str, ...]:
    """표현을 정규화하고 중복을 제거한다."""

    return tuple(
        dict.fromkeys(
            normalize(term)
            for term in terms
            if isinstance(term, str) and normalize(term)
        )
    )


def _input_terms(
    label: str,
    rule,
) -> tuple[str, ...]:
    """사용자 입력에서 찾을 표현을 반환한다."""

    if isinstance(rule, Mapping):
        expressions = rule.get("input_terms", ())
    else:
        expressions = rule or ()

    return _unique_terms((label, *expressions))


def _review_terms(
    label: str,
    rule,
) -> tuple[str, ...]:
    """방문 목적에 해당하는 리뷰 표현을 반환한다."""

    if isinstance(rule, Mapping):
        expressions = rule.get("review_terms", ())
    else:
        expressions = rule or ()

    return _unique_terms((label, *expressions))


def _evidence_terms(
    label: str,
    rule,
) -> dict[str, tuple[str, ...]]:
    """긍정·부정 리뷰 표현을 구분하여 반환한다."""

    if isinstance(rule, Mapping):
        positive = rule.get("positive_review_terms", ())
        negative = rule.get("negative_review_terms", ())
    else:
        positive = (label, *(rule or ()))
        negative = ()

    return {
        "positive": _unique_terms(positive),
        "negative": _unique_terms(negative),
    }


# ------------------------------------------------------------
# 4. 사용자 입력의 조건 포함·제외 여부 확인
# ------------------------------------------------------------

def _match_conditions(
    query: str,
    terms: Iterable[str],
    *,
    facility: bool = False,
) -> ConditionMatch:

    included = []
    excluded = []
    absent = []
    excluded_spans = []

    matches = [
        match
        for term in _unique_terms(terms)
        for match in mention_matches(
            query,
            term,
            _PURPOSE_SUFFIXES,
        )
    ]

    for match in sorted(
        matches,
        key=lambda item: (
            item.start(),
            -len(item["term"]),
        ),
    ):

        # 긴 표현 안에 포함된 짧은 표현은 중복 처리하지 않는다.
        if any(
            other.start() <= match.start()
            and match.end("term") <= other.end("term")
            and len(other["term"]) > len(match["term"])
            for other in matches
        ):
            continue

        term = match["term"]
        end = match.end()

        # 조건 해제
        # 예: 룸 없어도 괜찮아
        optional = optional_end(query, end)

        if optional is not None:
            excluded.append(term)
            excluded_spans.append(
                (match.start(), optional)
            )
            continue

        # 시설이 없는 매장을 제외하는 경우
        # 예: 주차 안 되는 곳 제외
        if facility:

            negative_place = (
                _NEGATIVE_PLACE_EXCLUSION.match(
                    query, end
                )
            )

            if negative_place:
                included.append(term)
                continue

        # 일반적인 제외 요청
        # 예: 데이트 말고 혼밥
        exclusion = exclusion_end(query, end)

        if exclusion is not None:
            excluded.append(term)
            excluded_spans.append(
                (match.start(), exclusion)
            )
            continue

        # 시설이 없는 매장을 요청하는 경우
        if facility:

            absence = _ABSENCE.match(query, end)

            if absence:
                absent.append(term)
                excluded_spans.append(
                    (match.start(), absence.end())
                )
                continue

        included.append(term)

    return ConditionMatch(
        included=list(dict.fromkeys(included)),
        excluded=list(dict.fromkeys(excluded)),
        absent=list(dict.fromkeys(absent)),
        excluded_spans=excluded_spans,
    )


# ------------------------------------------------------------
# 5. 방문 목적 및 검색 조건 분석
# ------------------------------------------------------------

def analyze_purposes(
    query: str,
    purpose_terms: Mapping | None,
    direct_purpose_terms: Mapping | None = None,
    preference_terms: Mapping | None = None,
    facility_terms: Mapping | None = None,
) -> PurposeAnalysis:
    """방문 목적, 선호 조건, 필수 시설 조건을 추출한다."""

    query = normalize(query)

    purposes = (
        DEFAULT_PURPOSE_TERMS
        if purpose_terms is None
        else purpose_terms
    )

    direct_purpose_terms = direct_purpose_terms or {}

    preferences = {
        **_PREFERENCES,
        **(preference_terms or {}),
    }

    facilities = (
        _FACILITIES
        if facility_terms is None
        else facility_terms
    )

    tags = []
    direct = []
    inferred = []
    required = []
    excluded_spans = []

    direct_preferences = []
    inferred_preferences = []
    excluded_preferences = set()

    purpose_review_terms = {}
    preference_evidence = {}
    facility_evidence = {}


    # --------------------------------------------------------
    # 5-1. 방문 목적 추출
    # --------------------------------------------------------

    for label in dict.fromkeys(
        (*purposes, *direct_purpose_terms)
    ):

        rule = purposes.get(label, ())

        explicit_terms = _unique_terms(
            direct_purpose_terms.get(label, ())
        )

        terms = _unique_terms((
            *_input_terms(label, rule),
            *explicit_terms,
        ))

        result = _match_conditions(query, terms)

        excluded_spans.extend(
            result.excluded_spans
        )

        if not result.included:
            continue

        tags.append(label)
        direct.extend(result.included)

        # 방문 목적과 관련된 리뷰 표현
        review_terms = _review_terms(label, rule)

        # 직접 요청해야 하는 표현은 자동 확장하지 않는다.
        # 예: 가족 식사 → 유모차 자동 추가 금지
        review_terms = tuple(
            term
            for term in review_terms
            if term not in result.excluded
            and (
                term not in explicit_terms
                or term in result.included
            )
        )

        purpose_review_terms[label] = review_terms

        inferred.extend(review_terms)

        # 신규 사전에서는 방문 목적에 따른
        # 간접 선호 조건을 별도로 처리한다.
        if isinstance(rule, Mapping):

            inferred_preferences.extend(
                rule.get("inferred_preferences", ())
            )


    # --------------------------------------------------------
    # 5-2. 직접 요청한 선호 조건 추출
    # --------------------------------------------------------

    for label, rule in preferences.items():

        terms = _input_terms(label, rule)

        result = _match_conditions(query, terms)

        excluded_spans.extend(
            result.excluded_spans
        )

        if result.excluded and not result.included:
            excluded_preferences.add(label)

        if not result.included:
            continue

        direct_preferences.append(label)
        direct.extend(result.included)

        evidence = _evidence_terms(label, rule)

        preference_evidence[label] = evidence

        inferred.extend(evidence["positive"])

        # 기존 필수 대기 조건 처리 방식을 유지한다.
        if label == "짧은 대기":
            required.append(label)
            facility_evidence[label] = evidence


    # --------------------------------------------------------
    # 5-3. 간접 추론 선호 조건 처리
    # --------------------------------------------------------

    inferred_preferences = list(
        dict.fromkeys(
            label
            for label in inferred_preferences
            if label in preferences
            and label not in direct_preferences
            and label not in excluded_preferences
        )
    )

    for label in inferred_preferences:

        evidence = _evidence_terms(
            label,
            preferences[label],
        )

        preference_evidence[label] = evidence

        inferred.extend(evidence["positive"])


    # --------------------------------------------------------
    # 5-4. 필수 시설 조건 추출
    # --------------------------------------------------------

    for label, rule in facilities.items():

        # 사전에 등록된 표현과 추가 입력 표현을 합친다.
        # 예: 주차 → 주차장
        terms = _unique_terms((
            *_input_terms(label, rule),
            *_FACILITY_INPUT_ALIASES.get(label, ()),
        ))

        result = _match_conditions(
            query,
            terms,
            facility=True,
        )

        excluded_spans.extend(
            result.excluded_spans
        )

        # 기존 검색 코드에서 사용하는 시설명으로 변환
        required_label = _FACILITY_LABELS.get(
            label, label
        )

        evidence = _evidence_terms(label, rule)

        # 해당 시설이 있는 매장을 요청한 경우
        if result.included:

            required.append(required_label)

            direct.extend(result.included)

            facility_evidence[required_label] = (
                evidence
            )

        # 해당 시설이 없는 매장을 요청한 경우
        # 예: 주차장이 없는 곳
        if result.absent:

            absence_label = f"{required_label} 없음"

            required.append(absence_label)

            # 시설이 없다는 리뷰가 긍정 근거가 되고,
            # 시설이 있다는 리뷰가 부정 근거가 된다.
            facility_evidence[absence_label] = {
                "positive": evidence["negative"],
                "negative": evidence["positive"],
            }


    # --------------------------------------------------------
    # 6. 분석 결과 정리
    # --------------------------------------------------------

    # 기존 검색 코드와의 호환성을 위한 리뷰 표현 목록
    review_preferences = [
        evidence["positive"]
        for evidence in preference_evidence.values()
        if evidence["positive"]
    ]

    return PurposeAnalysis(
        tags=list(dict.fromkeys(tags)),
        direct=list(dict.fromkeys(direct)),
        inferred=list(dict.fromkeys(inferred)),
        required_evidence=tuple(
            dict.fromkeys(required)
        ),
        excluded_spans=sorted(
            set(excluded_spans)
        ),
        review_preferences=review_preferences,
        direct_preferences=list(
            dict.fromkeys(direct_preferences)
        ),
        inferred_preferences=inferred_preferences,
        purpose_review_terms=purpose_review_terms,
        preference_evidence=preference_evidence,
        facility_evidence=facility_evidence,
    )


# ------------------------------------------------------------
# 7. 외부 호출용 함수
# ------------------------------------------------------------

def expand_mvp_visit_purpose(
    query: str,
    *,
    purpose_terms: Mapping,
    direct_purpose_terms: Mapping | None = None,
    preference_terms: Mapping | None = None,
) -> dict[str, list[str]]:
    """Return review phrases and configured preferences for each recognized purpose."""
    analysis = analyze_purposes(
        query, purpose_terms, direct_purpose_terms, preference_terms, facility_terms={},
    )
    # An inferred preference can already be present as an explicit request.
    eligible_preferences = set(analysis.inferred_preferences).union(analysis.direct_preferences)
    result = {}
    for label in analysis.tags:
        rule = purpose_terms.get(label, ())
        configured = rule.get("inferred_preferences", ()) if isinstance(rule, Mapping) else ()
        result[label] = list(dict.fromkeys((
            *analysis.purpose_review_terms[label],
            *(term for term in configured if term in eligible_preferences),
        )))
    return result


def visit_purposes(
    query: str,
    purpose_terms: Mapping | None,
    direct_purpose_terms: Mapping | None = None,
    preference_terms: Mapping | None = None,
    facility_terms: Mapping | None = None,
) -> tuple[list[str], list[str]]:
    """방문 목적과 확장된 검색 표현을 반환한다."""

    analysis = analyze_purposes(
        query,
        purpose_terms,
        direct_purpose_terms,
        preference_terms,
        facility_terms,
    )

    return (
        analysis.tags,
        list(dict.fromkeys(
            (*analysis.inferred, *analysis.direct)
        )),
    )