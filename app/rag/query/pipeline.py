"""Assemble search input fields from the query and matched expressions."""

from collections.abc import Iterable, Mapping
from typing import TypedDict

from .matching import normalize
from .menus import menu_keywords
from .purposes import visit_purposes


class SearchQueryFields(TypedDict):
    raw_query: str
    expanded_keywords: list[str]
    purpose_tags: list[str]


def preprocess_query(
    query: str,
    *,
    menu_names: Iterable[str] = (),
    menu_aliases: Mapping[str, Iterable[str]] | None = None,
    purpose_terms: Mapping[str, Iterable[str]] | None = None,
    menu_groups: Mapping[str, Iterable[str]] | None = None,
    direct_purpose_terms: Mapping[str, Iterable[str]] | None = None,
    preference_terms: Mapping[str, Iterable[str]] | None = None,
) -> SearchQueryFields:
    """Return the fields shared with the search draft without applying hard filters."""
    normalized = normalize(query)
    if not normalized:
        raise ValueError("검색어를 입력해 주세요.")

    menus = menu_keywords(normalized, menu_names, menu_aliases, menu_groups)
    tags, purpose_keywords = visit_purposes(normalized, purpose_terms, direct_purpose_terms, preference_terms)
    return {
        "raw_query": query,
        "expanded_keywords": list(dict.fromkeys([*menus, *purpose_keywords])),
        "purpose_tags": tags,
    }
