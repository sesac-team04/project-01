"""Load the reviewed dictionaries for the team's distributed CSV catalog."""

from collections import defaultdict
from collections.abc import Iterable
import json
from pathlib import Path
import re
from typing import TypedDict

from .matching import normalize


class DictionarySettings(TypedDict):
    menu_aliases: dict[str, list[str]]
    menu_groups: dict[str, list[str]]
    purpose_terms: dict[str, list[str]]
    direct_purpose_terms: dict[str, list[str]]
    preference_terms: dict[str, list[str]]


def load_query_dictionaries(menu_names: Iterable[str] = ()) -> DictionarySettings:
    """Return keyword arguments accepted by the preprocessing and CSV search entry points."""
    directory = Path(__file__).resolve().parents[3] / "dictionaries"
    aliases = json.loads((directory / "menu_aliases.json").read_text(encoding="utf-8"))
    groups = json.loads((directory / "menu_groups.json").read_text(encoding="utf-8"))
    expansion = json.loads((directory / "query_expansion.json").read_text(encoding="utf-8"))
    spacing_groups = defaultdict(set)
    for name in menu_names:
        name = normalize(name)
        compact = name.replace(" ", "")
        if re.fullmatch(r"[가-힣]{3,}", compact):
            spacing_groups[compact].add(name)

    spacing_aliases = {}
    for observed in spacing_groups.values():
        if len(observed) < 2:
            continue
        for name in sorted(observed):
            spacing_aliases[name] = sorted(observed - {name})

    aliases = {normalize(name): terms for name, terms in aliases.items()}
    for name, terms in spacing_aliases.items():
        aliases[name] = list(dict.fromkeys((*aliases.get(name, ()), *terms)))
    groups = {
        label: list(dict.fromkeys(
            name for member in members for name in (member, *spacing_aliases.get(normalize(member), ()))
        ))
        for label, members in groups.items()
    }
    return {
        "menu_aliases": aliases,
        "menu_groups": groups,
        "purpose_terms": expansion["purpose_terms"],
        "direct_purpose_terms": expansion["direct_purpose_terms"],
        "preference_terms": expansion["preference_terms"],
    }
