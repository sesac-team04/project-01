"""Convert preprocessed text to the team search input model."""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from typing import TYPE_CHECKING

from .candidate_filters import eligible_place_ids
from .constraints import extract_query_limits
from .matching import normalize
from .menus import _excluded_catalog_names, _match_menu_terms, _normalize_menu_groups, menu_keywords
from .pipeline import preprocess_query

if TYPE_CHECKING:
    from src.search.csv_repository import InMemoryHybridSearchRepository
    from src.search.schemas import HybridSearchCandidate, SearchContextPayload, SearchQueryInput


def build_search_query(
    query: str,
    *,
    menu_names: Iterable[str] = (),
    menu_aliases: Mapping[str, Iterable[str]] | None = None,
    purpose_terms: Mapping[str, Iterable[str]] | None = None,
    menu_groups: Mapping[str, Iterable[str]] | None = None,
    direct_purpose_terms: Mapping[str, Iterable[str]] | None = None,
) -> SearchQueryInput:
    """Pass the original query, expansion keywords, and purpose tags to search."""
    fields = preprocess_query(
        query,
        menu_names=menu_names,
        menu_aliases=menu_aliases,
        purpose_terms=purpose_terms,
        menu_groups=menu_groups,
        direct_purpose_terms=direct_purpose_terms,
    )
    # Load the search dependency only when building a search request.
    from src.search.schemas import SearchQueryInput

    return SearchQueryInput(**fields)


def search_csv_with_constraints(
    engine: InMemoryHybridSearchRepository,
    query: str,
    *,
    campus_distances: Mapping[str, str],
    menus_by_place: Mapping[str, Sequence[tuple[str, str | None]]],
    menu_aliases: Mapping[str, Iterable[str]] | None = None,
    menu_groups: Mapping[str, Iterable[str]] | None = None,
) -> tuple[list[HybridSearchCandidate], SearchContextPayload]:
    """Apply CSV-backed conditions before ranking in the team's local engine."""
    from src.search.csv_repository import InMemoryHybridSearchRepository

    names = tuple(dict.fromkeys(name for rows in menus_by_place.values() for name, _ in rows))
    # The catalog is consulted more than once, so materialize caller-supplied iterables.
    aliases = {name: tuple(terms) for name, terms in (menu_aliases or {}).items()}
    groups = _normalize_menu_groups(menu_groups)
    request = build_search_query(query, menu_names=names, menu_aliases=aliases, menu_groups=groups)
    normalized = normalize(query)
    matches = _match_menu_terms(normalized, names, aliases, groups)
    # More than one independent menu mention may attach limits to different menus.
    spans = matches.included_spans
    single_menu_scope = bool(spans) and max(start for start, _ in spans) < min(end for _, end in spans)
    allowed = eligible_place_ids(
        (doc.place_id for doc in engine.docs),
        limits=extract_query_limits(query),
        campus_distances=campus_distances,
        menus_by_place=menus_by_place,
        requested_menus=menu_keywords(normalized, names, aliases, groups) if single_menu_scope else (),
        excluded_place_menus=_excluded_catalog_names(matches, matches.store_excluded, groups),
    )

    if matches.excluded_spans:
        text = list(normalized)
        for start, end in matches.excluded_spans:
            text[start:end] = " " * (end - start)
        request = request.model_copy(update={"raw_query": "".join(text)})
    filtered = InMemoryHybridSearchRepository(
        [doc for doc in engine.docs if doc.place_id in allowed], engine.reviews_by_place
    )
    candidates, context = filtered.search_and_build_context(request)
    return candidates, context.model_copy(update={"query": query})
