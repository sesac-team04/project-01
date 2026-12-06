"""Expand mentions of menu names from the supplied catalog."""

from collections.abc import Iterable, Mapping

from .matching import PARTICLES, mentions, normalize

_MENU_SUFFIXES = ("집", "전문점", *(f"집{particle}" for particle in PARTICLES), *PARTICLES)


def menu_keywords(
    query: str,
    menu_names: Iterable[str],
    menu_aliases: Mapping[str, Iterable[str]] | None,
) -> list[str]:
    menus = dict.fromkeys(map(normalize, menu_names), ())
    if menu_aliases is not None:
        menus.update((normalize(name), aliases) for name, aliases in menu_aliases.items())

    keywords = []
    for name, aliases in menus.items():
        terms = tuple(dict.fromkeys(filter(None, (name, *map(normalize, aliases)))))
        if any(mentions(query, term, _MENU_SUFFIXES) for term in terms):
            keywords.extend(terms)
    return keywords
