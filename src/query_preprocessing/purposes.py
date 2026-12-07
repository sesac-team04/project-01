"""Extract visit purposes and related review keywords."""

from collections.abc import Iterable, Mapping

from .matching import PARTICLES, mentions, normalize

DEFAULT_PURPOSE_TERMS = {
    "혼밥": ("혼자 먹기", "혼자 식사", "1인석", "바 자리"),
    "데이트": ("기념일", "아늑한 분위기"),
    "회식": ("단체 모임", "단체석"),
    "가성비": ("가격 대비", "저렴한", "푸짐한"),
}
DEFAULT_DIRECT_PURPOSE_TERMS = {"회식": ("룸",)}
_PURPOSE_SUFFIXES = ("할", "하기", "하는", "하려고", *PARTICLES)


def visit_purposes(
    query: str,
    purpose_terms: Mapping[str, Iterable[str]] | None,
    direct_purpose_terms: Mapping[str, Iterable[str]] | None = None,
) -> tuple[list[str], list[str]]:
    purposes = DEFAULT_PURPOSE_TERMS if purpose_terms is None else purpose_terms
    if direct_purpose_terms is None:
        direct_purpose_terms = DEFAULT_DIRECT_PURPOSE_TERMS if purpose_terms is None else {}
    tags = []
    keywords = []
    for label in dict.fromkeys((*purposes, *direct_purpose_terms)):
        expressions = purposes.get(label, ())
        terms = tuple(dict.fromkeys(filter(None, map(normalize, (label, *expressions)))))
        direct_terms = tuple(dict.fromkeys(filter(None, map(normalize, direct_purpose_terms.get(label, ())))))
        matched_direct = [term for term in direct_terms if mentions(query, term, _PURPOSE_SUFFIXES)]
        if matched_direct or any(mentions(query, term, _PURPOSE_SUFFIXES) for term in terms):
            tags.append(label)
            keywords.extend(term for term in terms if term not in direct_terms)
            keywords.extend(matched_direct)
    return tags, keywords
