"""Request and response data exchanged with the demo browser."""

from dataclasses import dataclass
from typing import TypedDict


@dataclass(frozen=True)
class SearchRequest:
    query: str
    ai: bool = False

    @classmethod
    def from_payload(cls, payload: object) -> "SearchRequest":
        if not isinstance(payload, dict) or not isinstance(payload.get("query"), str):
            raise ValueError("검색어를 1~200자로 입력해 주세요.")
        query = payload["query"].strip()
        if not 0 < len(query) <= 200:
            raise ValueError("검색어를 1~200자로 입력해 주세요.")
        return cls(query, payload.get("ai") is True)


class ReviewExcerpt(TypedDict):
    id: str
    text: str
    date: str | None
    photo: bool


class WordCount(TypedDict):
    word: str
    count: int


class ReviewInsight(TypedDict):
    title: str
    text: str
    refs: list[str]


class MenuEntry(TypedDict):
    name: str
    price: str


class PlaceResult(TypedDict):
    name: str
    address: str | None
    category: str | None
    distance: str | None
    review_count: int
    menu_count: int
    photo_ratio: float
    signals: dict[str, int]
    word_cloud: list[WordCount]
    menus: list[MenuEntry]
    reviews: list[ReviewExcerpt]


class _SearchFields(TypedDict):
    query: str
    issues: list[str]
    count: int
    keywords: list[str]
    tags: list[str]
    mode: str


class SearchResult(_SearchFields, total=False):
    place: PlaceResult
    insights: list[ReviewInsight]
    notice: str
