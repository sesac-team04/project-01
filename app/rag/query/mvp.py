"""Interpret a user query for the MVP search input contract."""

from collections import defaultdict
from collections.abc import Iterable
from typing import TypedDict

from .constraints import extract_mvp_price_bounds
from .dictionaries import load_query_dictionaries
from .matching import normalize
from .menus import analyze_menu_query
from .purposes import expand_mvp_visit_purpose


class MvpQueryFilters(TypedDict):
    menus: list[str]
    price_max: int | None
    price_min: int | None


class MvpQueryResult(TypedDict):
    raw_query: str
    filters: MvpQueryFilters
    purpose: dict[str, list[str]]
    semantic_query: str


class MvpQueryInterpreter:
    """Prepare dictionaries for a menu catalog and reuse them across questions."""

    def __init__(self, menu_names: Iterable[str]) -> None:
        self._menu_names = tuple(dict.fromkeys(name for name in menu_names if name.strip()))
        self._dictionaries = load_query_dictionaries(self._menu_names)
        self._registered_names: dict[str, list[str]] = defaultdict(list)
        for name in self._menu_names:
            self._registered_names[normalize(name)].append(name)

    def interpret_query(self, query: str) -> MvpQueryResult:
        """Return a JSON-compatible dictionary with the original query preserved."""
        if not isinstance(query, str):
            raise TypeError("검색어는 문자열이어야 합니다.")
        if not query.strip():
            raise ValueError("검색어를 입력해 주세요.")

        settings = self._dictionaries
        menu = analyze_menu_query(
            query, self._menu_names, settings["menu_aliases"], settings["menu_groups"],
        )
        # Only names resolved to a registered menu can serve as a SQL filter.
        resolved = {name for mention in menu.mentions for name in mention.names}
        menus = [
            spelling
            for name in menu.keywords
            if name in resolved
            for spelling in self._registered_names[name]
        ]
        price_min, price_max = extract_mvp_price_bounds(query, menu_mentions=menu.mentions)
        purpose = expand_mvp_visit_purpose(
            query,
            purpose_terms=settings["purpose_terms"],
            direct_purpose_terms=settings["direct_purpose_terms"],
            preference_terms=settings["preference_terms"],
        )

        return {
            "raw_query": query,
            "filters": {"menus": menus, "price_max": price_max, "price_min": price_min},
            "purpose": purpose,
            "semantic_query": query,
        }
