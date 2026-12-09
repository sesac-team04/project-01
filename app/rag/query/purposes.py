"""Extract visit purposes and related review keywords."""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
import re

from .matching import PARTICLES, exclusion_end, mention_matches, normalize

DEFAULT_PURPOSE_TERMS = {
    "혼밥": ("혼자 먹기", "혼자 식사", "1인석", "바 자리"),
    "데이트": ("기념일", "아늑한 분위기"),
    "회식": ("단체 모임", "단체석"),
}
_PREFERENCES = {"가성비": ("가격 대비", "저렴한", "푸짐한")}
_FACILITIES = {
    "룸": ("개별 룸", "프라이빗 룸", "룸"),
    "단체석": ("단체석",),
    "아기 의자": ("아기 의자", "유아 의자"),
    "유모차 출입": ("유모차",),
    "계단 없는 출입": ("계단 없이", "무단차"),
    "짧은 대기": ("웨이팅이 짧은", "대기가 짧은", "웨이팅 없는", "대기 없는"),
}
_ABSENCE = re.compile(r"\s*없(?:는|어야)(?![가-힣])")
_PURPOSE_SUFFIXES = ("할", "하기", "하는", "하려고", "의", *PARTICLES)


@dataclass
class PurposeAnalysis:
    tags: list[str]
    direct: list[str]
    inferred: list[str]
    required_evidence: tuple[str, ...]
    excluded_spans: list[tuple[int, int]]
    review_preferences: list[tuple[str, ...]]


def analyze_purposes(
    query: str,
    purpose_terms: Mapping[str, Iterable[str]] | None,
    direct_purpose_terms: Mapping[str, Iterable[str]] | None = None,
    preference_terms: Mapping[str, Iterable[str]] | None = None,
) -> PurposeAnalysis:
    purposes = DEFAULT_PURPOSE_TERMS if purpose_terms is None else purpose_terms
    direct_purpose_terms = direct_purpose_terms or {}
    preferences = {**_PREFERENCES, **(preference_terms or {})}
    vocabulary = dict.fromkeys(
        normalize(term)
        for groups in (purposes, direct_purpose_terms, preferences, _FACILITIES)
        for label, expressions in groups.items()
        for term in (label, *expressions)
        if normalize(term)
    )
    matched = set()
    excluded = set()
    absence = set()
    excluded_spans = []
    facility_terms = {term for label, expressions in _FACILITIES.items() for term in (label, *expressions)}
    for term in vocabulary:
        for match in mention_matches(query, term, _PURPOSE_SUFFIXES):
            end = exclusion_end(query, match.end())
            absent = _ABSENCE.match(query, match.end()) if term in facility_terms else None
            if absent:
                absence.add(term)
                excluded.add(term)
                excluded_spans.append((match.start(), absent.end()))
            elif end is None:
                matched.add(term)
            else:
                excluded.add(term)
                excluded_spans.append((match.start(), end))
    excluded -= matched
    tags = []
    direct = []
    inferred = []
    for label in dict.fromkeys((*purposes, *direct_purpose_terms)):
        expressions = purposes.get(label, ())
        terms = tuple(dict.fromkeys(filter(None, map(normalize, (label, *expressions)))))
        direct_terms = tuple(dict.fromkeys(filter(None, map(normalize, direct_purpose_terms.get(label, ())))))
        triggers = set((*terms, *direct_terms))
        if purpose_terms is None:
            triggers -= facility_terms.difference(direct_terms)
        if matched.intersection(triggers) and normalize(label) not in excluded:
            tags.append(label)
            direct.extend(term for term in (*terms, *direct_terms) if term in matched)
            inferred.extend(term for term in terms if term not in direct_terms and term not in excluded)
    review_preferences = []
    for label, expressions in preferences.items():
        terms = tuple(map(normalize, (label, *expressions)))
        if matched.intersection(terms):
            direct.extend(term for term in terms if term in matched)
            related = tuple(term for term in terms if term and term not in excluded)
            inferred.extend(related)
            if preference_terms and label in preference_terms and related:
                review_preferences.append(related)
    required = []
    for label, expressions in _FACILITIES.items():
        terms = (label, *expressions)
        if matched.intersection(terms):
            required.append(label)
            direct.extend(term for term in terms if term in matched)
        if absence.intersection(terms):
            required.append(f"{label} 없음")
    direct = list(dict.fromkeys(direct))
    return PurposeAnalysis(
        tags, direct, list(dict.fromkeys(inferred)), tuple(required), excluded_spans, review_preferences,
    )


def visit_purposes(
    query: str,
    purpose_terms: Mapping[str, Iterable[str]] | None,
    direct_purpose_terms: Mapping[str, Iterable[str]] | None = None,
    preference_terms: Mapping[str, Iterable[str]] | None = None,
) -> tuple[list[str], list[str]]:
    analysis = analyze_purposes(query, purpose_terms, direct_purpose_terms, preference_terms)
    return analysis.tags, list(dict.fromkeys((*analysis.inferred, *analysis.direct)))
