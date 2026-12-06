"""Extract visit purposes and related review keywords."""

from collections.abc import Iterable, Mapping

from .matching import PARTICLES, mentions, normalize

DEFAULT_PURPOSE_TERMS = {
    "혼밥": ("혼자 먹기", "혼자 식사", "1인석", "바 자리"),
    "데이트": ("기념일", "아늑한 분위기"),
    "회식": ("단체 모임", "단체석", "룸"),
    "가성비": ("가격 대비", "저렴한", "푸짐한"),
}
_PURPOSE_SUFFIXES = ("할", "하기", "하는", "하려고", *PARTICLES)


def visit_purposes(
    query: str, purpose_terms: Mapping[str, Iterable[str]] | None
) -> tuple[list[str], list[str]]:
    purposes = DEFAULT_PURPOSE_TERMS if purpose_terms is None else purpose_terms
    tags = []
    keywords = []
    for label, expressions in purposes.items():
        terms = tuple(dict.fromkeys(filter(None, map(normalize, (label, *expressions)))))
        if any(mentions(query, term, _PURPOSE_SUFFIXES) for term in terms):
            tags.append(label)
            keywords.extend(terms)
    return tags, keywords
