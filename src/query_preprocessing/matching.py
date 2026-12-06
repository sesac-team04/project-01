"""Shared text normalization and expression matching."""

import re
import unicodedata


_WORD = r"[0-9a-z가-힣]"
PARTICLES = (
    "으로는", "에서는", "에서", "으로", "이나", "라도", "하고", "이랑",
    "까지", "부터", "을", "를", "은", "는", "도", "만", "에", "과", "와", "랑", "이", "가", "로",
)
_NEGATION = re.compile(
    r"\s*(?:말고|빼고|대신(?:에)?|제외(?:하고)?|(?:이|가)?\s*아닌|"
    r"싫(?:어(?:서|요)?|고|은|으니))(?![a-z가-힣])"
)


def normalize(text: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", text).casefold().split())


def mentions(query: str, term: str, suffixes: tuple[str, ...]) -> bool:
    suffix = "|".join(map(re.escape, suffixes))
    pattern = rf"(?<!{_WORD}){re.escape(term)}(?:{suffix})?(?!{_WORD})"
    return any(not _NEGATION.match(query, match.end()) for match in re.finditer(pattern, query))
