"""Shared text normalization and expression matching."""

import re
import unicodedata
from collections.abc import Iterator


_WORD = r"[0-9a-z가-힣]"
PARTICLES = (
    "으로는", "에서는", "에서", "으로", "이나", "라도", "하고", "이랑",
    "까지", "부터", "을", "를", "은", "는", "도", "만", "에", "과", "와", "랑", "이", "가", "로", "나",
)
_NEGATION = re.compile(
    r"\s*(?:말고|빼고|대신(?:에)?|제외(?:하고)?|(?:이|가)?\s*아닌|"
    r"싫(?:어(?:서|요)?|고|은|으니)|먹고\s*싶지\s*않(?:아(?:서|요)?|고|은)|"
    r"필요\s*없(?:어(?:서|요)?|고|는)|원하지\s*않(?:아(?:서|요)?|고|는))(?![a-z가-힣])"
)


def normalize(text: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", text).casefold().split())


def mention_matches(query: str, term: str, suffixes: tuple[str, ...]) -> Iterator[re.Match[str]]:
    suffix = "|".join(map(re.escape, suffixes))
    pattern = rf"(?<!{_WORD})(?P<term>{re.escape(term)})(?:{suffix})?(?!{_WORD})"
    return re.finditer(pattern, query)


def exclusion_end(query: str, end: int) -> int | None:
    match = _NEGATION.match(query, end)
    return match.end() if match else None


def mentions(query: str, term: str, suffixes: tuple[str, ...]) -> bool:
    return any(exclusion_end(query, match.end()) is None
               for match in mention_matches(query, term, suffixes))
