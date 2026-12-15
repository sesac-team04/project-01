"""Interpret a user query for the MVP search input contract."""

import re
from collections import defaultdict
from collections.abc import Iterable
from typing import TypedDict

from .constraints import extract_mvp_price_bounds
from .dictionaries import load_query_dictionaries
from .matching import PARTICLES, normalize
from .menu_classification import build_search_groups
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


_ALCOHOL_FREE = re.compile(r"(?:무|논|비)알(?:코올|콜)")
_MODIFIER = re.compile(r"(?:무|논|비)알(?:코올|콜)|디카페인|비건|저당|무가당|무설탕|글루텐프리")
_WORD = re.compile(r"[가-힣a-z0-9]+")
_PARTICLE = "|".join(sorted(PARTICLES, key=len, reverse=True))
_MENU_ENDINGS = ("", *PARTICLES, "집", "전문점", *("집" + p for p in PARTICLES))
_AVOID = re.compile(
    rf"^(?:{_PARTICLE})?\s*(?:"
    r"없는(?!\s*(?:건|게|것은)\s*아니)|없어도\s*(?:좋아|괜찮아|돼)|"
    r"안\s*(?:파는|먹을래|먹고\s*싶어|마실래|마시고\s*싶어|먹고|먹는)|"
    r"(?:팔|판매하|취급하|먹|마시)지\s*않(?:는|을|아|고)|"
    r"(?:먹|마시)기\s*싫(?:어|고|은)|(?:먹|마시)고\s*싶지\s*않(?:아|고|은)|"
    r"부담(?:스러(?:워(?:서)?|운)|스럽(?:고|다|네요|습니다|지만)|돼(?:서)?|되고)"
    r")(?:요)?(?![가-힣a-z0-9])"
)


class MvpQueryInterpreter:
    """Prepare dictionaries for a menu catalog and reuse them across questions."""

    def __init__(self, menu_names: Iterable[str]) -> None:
        self._menu_names = tuple(dict.fromkeys(name for name in menu_names if name.strip()))
        self._dictionaries = load_query_dictionaries(self._menu_names)
        self._registered_names: dict[str, list[str]] = defaultdict(list)
        for name in self._menu_names:
            self._registered_names[normalize(name)].append(name)

        # 공백을 무시한 색인은 등록 메뉴와 메뉴군에만 적용한다.
        self._compact: dict[str, dict[str, None]] = defaultdict(dict)
        for name in self._registered_names:
            self._compact[name.replace(" ", "")][name] = None
        for group, members in self._dictionaries["menu_groups"].items():
            self._compact[group.replace(" ", "")].update(dict.fromkeys(members))
        self._search_groups = build_search_groups(self._menu_names, self._dictionaries["menu_groups"])
        self._alcohol_free = [
            name for name in self._registered_names
            if _ALCOHOL_FREE.search(name.replace(" ", ""))
            and not re.search(r"변경|추가|가능|불가", name)
        ]

    def _query_groups(self, text: str) -> dict[str, list[str]]:
        """한 질문 안에서만 띄어쓰기 변형과 수식어가 붙은 메뉴군을 추가한다."""
        groups = self._dictionaries["menu_groups"].copy()
        words = list(_WORD.finditer(text))
        for index, first in enumerate(words):
            for last in words[index:index + 4]:
                phrase = text[first.start():last.end()]
                if not all(_WORD.fullmatch(word) for word in phrase.split()):
                    break
                for suffix in _MENU_ENDINGS:
                    if not phrase.endswith(suffix):
                        continue
                    term = phrase.removesuffix(suffix).rstrip()
                    key = term.replace(" ", "")
                    if not key or term in groups:
                        continue
                    # '고기 요리는 싫고'도 요리까지 한 표현으로 읽어 기존 제외 규칙을 적용한다.
                    broad = re.sub(r"(?:요리|종류|류)$", "", key)
                    if key in self._search_groups or broad in self._search_groups:
                        groups[term] = self._search_groups[key if key in self._search_groups else broad]
                        continue
                    if key in self._compact and " " in term and len(key) >= 3:
                        groups[term] = list(self._compact[key])
                    if key.endswith("류") and key[:-1] in self._compact:
                        groups[term] = list(self._compact[key[:-1]])
                    modifier = _MODIFIER.match(key)
                    if not modifier:
                        continue
                    attr, base = modifier[0], key[modifier.end():]
                    alcohol_free = _ALCOHOL_FREE.fullmatch(attr)
                    if alcohol_free and base in ("", "음료"):
                        groups[term] = self._alcohol_free
                    elif alcohol_free and "무알코올" + base in self._compact:
                        groups[term] = list(self._compact["무알코올" + base])
                    elif base in self._compact:
                        # 수식어가 일치하지 않으면 일반 메뉴로 확장하지 않는다.
                        groups[term] = [
                            name for name in self._compact[base]
                            if (name in self._alcohol_free if alcohol_free else attr in name.replace(" ", ""))
                        ]
        return groups

    def interpret_query(self, query: str) -> MvpQueryResult:
        """Return a JSON-compatible dictionary with the original query preserved."""
        if not isinstance(query, str):
            raise TypeError("검색어는 문자열이어야 합니다.")
        if not query.strip():
            raise ValueError("검색어를 입력해 주세요.")

        settings = self._dictionaries
        original = text = normalize(query)
        groups = self._query_groups(text)
        menu = analyze_menu_query(text, self._menu_names, settings["menu_aliases"], groups)
        # 인식된 메뉴 바로 뒤의 기피 표현만 기존 제외 규칙으로 전달한다.
        # 뒤에서부터 바꿔 앞쪽 위치를 보존하고, 가격도 같은 위치 기준으로 해석한다.
        for mention in reversed(menu.mentions):
            if avoid := _AVOID.match(text[mention.end:]):
                text = text[:mention.end] + " 말고 " + text[mention.end + avoid.end():]
        if text != original:
            text = normalize(text)
            menu = analyze_menu_query(text, self._menu_names, settings["menu_aliases"], groups)
        # Only names resolved to a registered menu can serve as a SQL filter.
        resolved = {name for mention in menu.mentions for name in mention.names}
        menus = [
            spelling
            for name in menu.keywords
            if name in resolved
            for spelling in self._registered_names[name]
        ]
        price_min, price_max = extract_mvp_price_bounds(text, menu_mentions=menu.mentions)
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
