"""Local CSV Repository & In-Memory Hybrid Search Prototype for YIJ-26.

DB 연결 전 outputs/data/(restaurants.csv, menus.csv, reviews_part_*.csv)를
직접 로드하여 정제 -> 매장 Document 생성 -> Stage 1/2 검색 -> Context 직렬화를 수행합니다.
"""

from __future__ import annotations

import csv
import glob
import math
import os
import re
from collections import Counter, defaultdict
from pathlib import Path

from src.search.schemas import (
    DEFAULT_CONTEXT_CHARS,
    DEFAULT_CONTEXT_K,
    EvidenceReview,
    HybridSearchCandidate,
    MenuAggregationResult,
    NormalizedReview,
    PlaceContextCard,
    PlaceSearchDocument,
    RawMenuRow,
    RawPlaceMaster,
    RawReviewRow,
    SearchContextPayload,
    SearchQueryInput,
)

_TOKEN_RE = re.compile(r"[가-힣a-zA-Z0-9]{2,}")

# 리뷰 키워드 빈도 추출 시 제외할 일반 불용어
_STOPWORDS = {
    "너무", "정말", "진짜", "완전", "엄청", "조금", "약간", "여기", "이곳",
    "그냥", "항상", "자주", "다시", "다음", "오늘", "어제", "방문", "먹고",
    "먹었", "맛있", "좋아", "좋았", "괜찮", "있어", "없어", "같아", "해서",
    "하고", "인데", "에서", "으로", "입니다", "습니다", "했어요", "좋아요",
    "맛있어요", "맛있게", "잘먹었", "친절", "사장님", "직원분", "가게", "매장",
}

_PURPOSE_PATTERNS: dict[str, tuple[str, ...]] = {
    "혼밥": ("혼밥", "혼자 먹", "혼자 왔", "혼자 가", "1인석", "다찌", "바테이블", "바 좌석"),
    "데이트": ("데이트", "기념일", "소개팅", "커플", "분위기 좋"),
    "회식·모임": ("회식", "단체", "모임", "청모", "여러명", "여러 명"),
    "가성비": ("가성비", "저렴", "혜자", "푸짐", "가격 대비"),
    "조용한·대화": ("조용", "아늑", "대화하기", "시끄럽지"),
    "웨이팅": ("웨이팅", "줄 서", "줄서", "대기"),
}


def _tokenize(text: str) -> list[str]:
    return [t.lower() for t in _TOKEN_RE.findall(text)]


class LocalCsvPlaceSourceRepository:
    """outputs/data/ 폴더의 CSV 파일들을 읽어 PlaceSourceRepository 인터페이스를 제공합니다."""

    def __init__(self, data_dir: str | Path = "outputs/data") -> None:
        self.data_dir = Path(data_dir)

    def load_places(self) -> list[RawPlaceMaster]:
        path = self.data_dir / "restaurants.csv"
        places: list[RawPlaceMaster] = []
        with path.open(encoding="utf-8-sig", newline="") as f:
            for row in csv.DictReader(f):
                places.append(RawPlaceMaster.from_restaurants_csv_row(row))
        return places

    def load_menus_by_place(self) -> dict[str, list[RawMenuRow]]:
        path = self.data_dir / "menus.csv"
        grouped: dict[str, list[RawMenuRow]] = defaultdict(list)
        with path.open(encoding="utf-8-sig", newline="") as f:
            for row in csv.DictReader(f):
                pid = str(row["place_id"]).strip()
                grouped[pid].append(
                    RawMenuRow(
                        place_id=pid,
                        menu_name=row.get("menu_name") or "",
                        price_raw=row.get("price_raw"),
                    )
                )
        return dict(grouped)

    def load_reviews_by_place(self) -> dict[str, list[RawReviewRow]]:
        pattern = str(self.data_dir / "reviews_part_*.csv")
        files = sorted(glob.glob(pattern))
        if not files:
            fallback = self.data_dir / "reviews.csv"
            if fallback.exists():
                files = [str(fallback)]

        grouped: dict[str, list[RawReviewRow]] = defaultdict(list)
        seen_keys: set[str] = set()
        for file_path in files:
            with open(file_path, encoding="utf-8-sig", newline="") as f:
                for row in csv.DictReader(f):
                    rkey = str(row["review_key"]).strip()
                    if rkey in seen_keys:
                        continue
                    seen_keys.add(rkey)
                    pid = str(row["place_id"]).strip()
                    has_photo_raw = str(row.get("has_photo") or "").strip().lower()
                    grouped[pid].append(
                        RawReviewRow(
                            place_id=pid,
                            place_name=row.get("place_name"),
                            review_key=rkey,
                            visit_date_raw=row.get("visit_date_raw"),
                            review_text=row.get("review_text"),
                            has_photo=has_photo_raw in {"true", "1", "yes"},
                            collected_at=row.get("collected_at"),
                        )
                    )
        return dict(grouped)


def build_place_documents_and_reviews(
    source: LocalCsvPlaceSourceRepository,
) -> tuple[list[PlaceSearchDocument], dict[str, list[NormalizedReview]]]:
    """원천 CSV 데이터를 정제하여 Stage 1 매장 문서와 Stage 2 리뷰 목록을 생성합니다."""
    places = source.load_places()
    menus_by_place = source.load_menus_by_place()
    reviews_by_place = source.load_reviews_by_place()

    docs: list[PlaceSearchDocument] = []
    normalized_reviews_by_place: dict[str, list[NormalizedReview]] = {}

    for place in places:
        menu_agg = MenuAggregationResult.from_raw_rows(
            place_id=place.place_id,
            rows=menus_by_place.get(place.place_id, []),
        )

        raw_reviews = reviews_by_place.get(place.place_id, [])
        norm_reviews: list[NormalizedReview] = []
        photo_count = 0
        short_positive_count = 0
        latest_date = None
        token_counter: Counter[str] = Counter()
        purpose_counter: Counter[str] = Counter()

        for raw_rev in raw_reviews:
            norm = NormalizedReview.from_raw_row(raw_rev)
            if norm is None:
                continue
            norm_reviews.append(norm)
            if norm.has_photo:
                photo_count += 1
            if norm.is_short_review and not norm.is_noise_only:
                short_positive_count += 1
            if norm.visit_date is not None:
                if latest_date is None or norm.visit_date > latest_date:
                    latest_date = norm.visit_date
            if not norm.is_noise_only:
                lowered = norm.normalized_text.lower()
                for tag, patterns in _PURPOSE_PATTERNS.items():
                    if any(pat in lowered for pat in patterns):
                        purpose_counter[tag] += 1
                for tok in _tokenize(norm.normalized_text):
                    if tok not in _STOPWORDS and not tok.isdigit():
                        token_counter[tok] += 1

        normalized_reviews_by_place[place.place_id] = norm_reviews
        non_empty_cnt = len(norm_reviews)
        photo_ratio = round(photo_count / non_empty_cnt, 4) if non_empty_cnt > 0 else 0.0

        # 최소 2건 이상 언급된 방문 목적 시그널 추출 (건수 내림차순)
        purpose_signals = {
            tag: cnt
            for tag, cnt in purpose_counter.most_common()
            if cnt >= 2
        }
        top_review_kws = list(
            dict.fromkeys(
                list(purpose_signals.keys())
                + [kw for kw, _ in token_counter.most_common(12)]
            )
        )[:15]

        doc = PlaceSearchDocument(
            place_id=place.place_id,
            place_name=place.place_name,
            category=place.category,
            address=place.address,
            dong=place.dong,
            lat=place.lat,
            lon=place.lon,
            has_menu_info=menu_agg.has_menu_info,
            menu_count=menu_agg.menu_count,
            min_price=menu_agg.min_price,
            median_price=menu_agg.median_price,
            max_price=menu_agg.max_price,
            representative_menus=menu_agg.representative_menus,
            valid_menu_names=menu_agg.valid_menu_names,
            total_review_count=len(raw_reviews),
            non_empty_review_count=non_empty_cnt,
            short_positive_count=short_positive_count,
            photo_ratio=photo_ratio,
            latest_visit_date=latest_date,
            search_keywords=top_review_kws,
            purpose_signals=purpose_signals,
        )
        doc.summary_text = doc.build_summary_text()
        docs.append(doc)

    return docs, normalized_reviews_by_place


class InMemoryHybridSearchRepository:
    """로컬 CSV 기반 Stage 1/2 키워드·정형 하이브리드 검색 엔진 (DB 연결 전 검증용)."""

    def __init__(
        self,
        docs: list[PlaceSearchDocument],
        reviews_by_place: dict[str, list[NormalizedReview]],
    ) -> None:
        self.docs = docs
        self.docs_by_id = {d.place_id: d for d in docs}
        self.reviews_by_place = reviews_by_place

    def _matches_filters(self, doc: PlaceSearchDocument, query: SearchQueryInput) -> bool:
        if query.region_filter:
            region = query.region_filter.strip()
            loc_blob = f"{doc.address or ''} {doc.dong or ''} {doc.place_name}"
            if region not in loc_blob:
                return False

        if query.category_filter:
            cat = query.category_filter.strip()
            cat_blob = f"{doc.category or ''} {' '.join(doc.valid_menu_names)}"
            if cat not in cat_blob:
                return False

        if query.min_price is not None and doc.median_price is not None:
            if doc.median_price < query.min_price:
                return False

        if query.max_price is not None and doc.median_price is not None:
            if doc.median_price > query.max_price:
                return False

        return True

    def _score_place(self, doc: PlaceSearchDocument, terms: list[str]) -> float:
        name_blob = doc.place_name.lower()
        cat_blob = (doc.category or "").lower()
        menu_blob = " ".join(doc.valid_menu_names).lower()
        kw_blob = " ".join(doc.search_keywords).lower()
        summary_blob = doc.summary_text.lower()

        score = 0.0
        for term in terms:
            if term in name_blob:
                score += 4.0
            if term in cat_blob:
                score += 2.5
            if term in menu_blob:
                score += 3.0
            if term in kw_blob:
                score += 2.0
            elif term in summary_blob:
                score += 1.0

        # 유효 리뷰 수 보정 (로그 스케일)
        if doc.non_empty_review_count > 0:
            score += 0.3 * math.log1p(doc.non_empty_review_count)
        return score

    def search_places_hybrid(self, query: SearchQueryInput) -> list[PlaceSearchDocument]:
        terms = list(
            dict.fromkeys(
                _tokenize(query.raw_query)
                + [k.lower() for k in query.expanded_keywords]
                + [p.lower() for p in query.purpose_tags]
            )
        )

        scored: list[tuple[float, PlaceSearchDocument]] = []
        for doc in self.docs:
            if not self._matches_filters(doc, query):
                continue
            score = self._score_place(doc, terms)
            if score > 0 or not terms:
                scored.append((score, doc))

        scored.sort(key=lambda x: x[0], reverse=True)
        return [doc for _, doc in scored[: query.top_k_places]]

    def search_evidence_reviews(
        self,
        place_id: str,
        query: SearchQueryInput,
    ) -> list[EvidenceReview]:
        terms = list(
            dict.fromkeys(
                _tokenize(query.raw_query)
                + [k.lower() for k in query.expanded_keywords]
                + [p.lower() for p in query.purpose_tags]
            )
        )
        reviews = self.reviews_by_place.get(place_id, [])
        scored: list[tuple[float, NormalizedReview]] = []

        for rev in reviews:
            if rev.is_noise_only:
                continue
            blob = rev.normalized_text.lower()
            hits = sum(1.0 for t in terms if t in blob)
            if hits == 0 and rev.is_short_review:
                continue
            # 길이·사진·최신성 가중치
            bonus = 0.2 if rev.has_photo else 0.0
            bonus += 0.1 if rev.text_length >= 25 else 0.0
            scored.append((hits + bonus, rev))

        scored.sort(
            key=lambda x: (x[0], x[1].visit_date.toordinal() if x[1].visit_date else 0),
            reverse=True,
        )
        return [
            EvidenceReview(
                review_key=rev.review_key,
                place_id=rev.place_id,
                visit_date=rev.visit_date,
                review_text=rev.review_text,
                normalized_text=rev.normalized_text,
                has_photo=rev.has_photo,
                is_short_review=rev.is_short_review,
                score=round(sc, 3),
            )
            for sc, rev in scored[: query.evidence_per_place]
        ]

    def search_and_build_context(
        self,
        query: SearchQueryInput,
        max_cards: int = DEFAULT_CONTEXT_K,
        max_context_chars: int = DEFAULT_CONTEXT_CHARS,
    ) -> tuple[list[HybridSearchCandidate], SearchContextPayload]:
        """Stage 1 + Stage 2 검색 후 LLM 프롬프트 주입용 ContextPayload를 생성합니다."""
        places = self.search_places_hybrid(query)
        candidates: list[HybridSearchCandidate] = []
        cards: list[PlaceContextCard] = []

        for doc in places:
            evidences = self.search_evidence_reviews(doc.place_id, query)
            candidates.append(
                HybridSearchCandidate(
                    place=doc,
                    keyword_score=1.0,
                    evidence_reviews=evidences,
                )
            )
            price_str = (
                f"대표메뉴 기준 약 {doc.median_price:,}원 (전체 메뉴 최저 {doc.min_price:,}원)"
                if doc.median_price is not None and doc.min_price is not None
                else "가격 정보 미제공"
            )
            menu_str = (
                ", ".join(
                    f"{m.menu_name}({m.price_int:,}원)" if m.price_int else m.menu_name
                    for m in doc.representative_menus[:4]
                )
                if doc.representative_menus
                else "메뉴 정보 미제공"
            )
            metrics_str = (
                f"유효리뷰 {doc.non_empty_review_count}건, "
                f"포토비율 {doc.photo_ratio:.0%}, "
                f"최근방문 {doc.latest_visit_date or '미상'}"
            )
            quotes = [
                f"[{ev.visit_date or '날짜미상'}] {ev.review_text}"
                for ev in evidences
            ]
            cards.append(
                PlaceContextCard(
                    place_id=doc.place_id,
                    place_name=doc.place_name,
                    category=doc.category,
                    location_hint=doc.address or doc.dong or "신촌·홍대 상권",
                    price_summary=price_str,
                    menu_summary=menu_str,
                    review_metrics=metrics_str,
                    evidence_quotes=quotes,
                )
            )

        payload = SearchContextPayload(
            query=query.raw_query,
            cards=cards[:max_cards],
            max_context_chars=max_context_chars,
        )
        return candidates, payload
