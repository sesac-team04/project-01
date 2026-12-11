"""Coordinate preprocessing, team search, and the optional AI features."""

import logging
import re

from app.core.config import PROJECT_ROOT, Settings
from app.db.csv_data import SearchData
from app.rag.semantic import SemanticReranker
from app.rag.summary import summarize_reviews
from app.schemas.search import SearchRequest, SearchResult
from app.services.reviews import review_excerpts, review_word_cloud
from src.query_preprocessing import build_search_query, search_csv_with_report

ALIASES = {
    "아이스 아메리카노": ("아아",), "아이스아메리카노": ("아아",),
    "돈까스": ("돈가스",), "비건 버거(Vegan Burger)": ("비건 버거",),
}
GROUPS = {
    "초밥": ("연어초밥", "광어초밥"),
    "라멘": ("시오라멘", "돈코츠라멘", "쇼유라멘"),
    "우동": ("김치우동", "어묵우동", "유부우동", "냉우동"),
    "칼국수": ("명동칼국수", "얼큰칼국수"),
    "죽": ("야채죽", "전복죽", "닭죽", "팥죽"),
}
REVIEW_REQUIREMENTS = {
    "속에 부담이 적은 메뉴": re.compile(r"속\s*(?:이\s*)?(?:편한|부담\s*(?:이\s*)?(?:없는|적은))"),
    "식이 조건": re.compile(r"(?:글루텐|유제품|견과류)(?:이|가|를)?\s*(?:없는|제외|못\s*먹)"),
}


class SearchService:
    def __init__(self, data: SearchData, settings: Settings) -> None:
        self.data = data
        self.settings = settings
        self.reranker = SemanticReranker(settings.embedding_model, PROJECT_ROOT / "outputs" / "cache")
        self.stats = {
            "places": len(data.engine.docs),
            "reviews": sum(map(len, data.engine.reviews_by_place.values())),
            "menus": sum(map(len, data.menus.values())),
            "ai": bool(settings.api_key),
        }

    def search(self, request: SearchRequest) -> SearchResult:
        query = request.query
        report = search_csv_with_report(
            self.data.engine, query, campus_distances=self.data.distances, menus_by_place=self.data.menus,
            menu_aliases=ALIASES, menu_groups=GROUPS,
            required_review_conditions=tuple(label for label, pattern in REVIEW_REQUIREMENTS.items()
                                             if pattern.search(query)),
        )
        search_input = build_search_query(
            query, menu_names=self.data.menu_names, menu_aliases=ALIASES, menu_groups=GROUPS,
        )
        result: SearchResult = {
            "query": query, "issues": list(report.issues), "count": len(report.candidates),
            "keywords": search_input.expanded_keywords, "tags": search_input.purpose_tags, "mode": "키워드 검색",
        }
        if not report.candidates:
            return result

        candidate = report.candidates[0]
        key = self.settings.api_key if request.ai else None
        if key and len(report.candidates) > 1:
            try:
                candidate = self.reranker.select(report.candidates[:3], query)
                result["mode"] = "의미 검색 · 상위 후보 3곳 이내"
            except Exception as exc:
                logging.warning("Semantic search unavailable (%s)", type(exc).__name__)
                result["notice"] = "의미 검색을 가져오지 못해 키워드 순위를 사용했습니다."

        place = candidate.place
        reviews = review_excerpts(candidate.evidence_reviews)
        result["place"] = {
            "name": place.place_name, "address": place.address, "category": place.category,
            "distance": self.data.distances.get(place.place_id), "review_count": place.non_empty_review_count,
            "menu_count": place.menu_count, "photo_ratio": place.photo_ratio, "signals": place.purpose_signals,
            "word_cloud": review_word_cloud(place, self.data.engine.reviews_by_place[place.place_id]),
            "menus": [{"name": name, "price": price} for name, price in self.data.menus.get(place.place_id, ())],
            "reviews": reviews,
        }
        if key and reviews:
            try:
                result["insights"] = summarize_reviews(query, reviews, api_key=key, model=self.settings.chat_model)
            except Exception as exc:
                logging.warning("Review summary unavailable (%s)", type(exc).__name__)
                result["notice"] = "AI 리뷰 요약을 가져오지 못했습니다. 순위와 원문 근거는 확인할 수 있습니다."
        return result
