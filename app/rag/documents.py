"""Pydantic Interface Contracts & lightweight normalization rules for YIJ-26.

팀 간 경계(준하: 전처리 입력 <-> 기훈: 검색/Context <-> 이지: 크롤링/DB 적재)를
명시적 타입으로 정의하며, 3일 뒤 DB 연결 시 로컬 CSV 어댑터를 PostgreSQL/pgvector
어댑터로 무중단 교체할 수 있도록 Repository Protocol을 함께 제공합니다.
"""

from __future__ import annotations

import re
from datetime import date, datetime
from statistics import median
from typing import Protocol, Sequence
from zoneinfo import ZoneInfo

from pydantic import BaseModel, ConfigDict, Field, field_validator

KST = ZoneInfo("Asia/Seoul")

PRICE_UPPER_THRESHOLD = 500_000
MENU_EXCLUDE_KEYWORD = "리뷰"
SHORT_REVIEW_MAX_LEN = 5
DEFAULT_CONTEXT_K = 3
DEFAULT_CONTEXT_CHARS = 9000

_EMOTICON_HINTS: dict[str, str] = {
    "👍": "추천 최고",
    "❤️": "좋아요 만족",
    "❤": "좋아요 만족",
    "♥": "좋아요 만족",
    "💕": "좋아요 만족",
    "😋": "맛있어요",
    "😍": "최고 만족",
    "🥰": "만족 좋아요",
    "🔥": "인기 맛집",
    "✨": "분위기 좋아요",
    "🍣": "초밥 스시",
    "🍜": "라멘 우동 국수",
    "🍺": "맥주 술",
    "🍻": "술 회식 모임",
    "😭": "아쉬움 슬픔",
    "😡": "불만족 화남",
    "^^": "친절 만족",
    ":)": "만족 좋아요",
    ":D": "매우 만족",
}

_PURE_NOISE_RE = re.compile(r"^[\s.,!?~^;:'\"`\-_=+*#@&()\[\]{}ㄱ-ㅎㅏ-ㅣ]+$")


def parse_collected_at_kst(
    raw_collected_at: str | datetime | None,
    fallback_now: datetime | None = None,
) -> datetime:
    """Parse collected_at into KST timezone-aware datetime.

    하드코딩된 기준일 대신, 값이 없으면 fallback_now 또는 현재 시각(datetime.now(KST))을 사용합니다.
    """
    if raw_collected_at is None or (isinstance(raw_collected_at, str) and not raw_collected_at.strip()):
        base = fallback_now or datetime.now(KST)
        return base.replace(tzinfo=KST) if base.tzinfo is None else base.astimezone(KST)

    if isinstance(raw_collected_at, datetime):
        dt = raw_collected_at
    else:
        text = raw_collected_at.strip()
        if text.endswith("Z"):
            text = text[:-1] + "+00:00"
        try:
            dt = datetime.fromisoformat(text)
        except ValueError:
            base = fallback_now or datetime.now(KST)
            return base.replace(tzinfo=KST) if base.tzinfo is None else base.astimezone(KST)

    if dt.tzinfo is None:
        return dt.replace(tzinfo=KST)
    return dt.astimezone(KST)


def parse_visit_date_lightweight(
    visit_date_raw: str | None,
    collected_at: str | datetime | None = None,
    fallback_now: datetime | None = None,
) -> date | None:
    """Lightweight Python parser for Naver review visit_date_raw -> date | None.

    원천 적재를 차단하지 않기 위해 파싱 불가/미래 날짜/윤년 오류 시 예외를 던지지 않고 None을 반환합니다.
    """
    if not visit_date_raw or not str(visit_date_raw).strip():
        return None

    col_dt = parse_collected_at_kst(collected_at, fallback_now=fallback_now).date()
    cleaned = re.sub(r"\s+", "", str(visit_date_raw))

    # ISO dates can appear in exports even though the crawler usually emits dotted dates.
    try:
        parsed_iso = date.fromisoformat(cleaned[:10])
    except ValueError:
        parsed_iso = None
    if parsed_iso is not None and len(cleaned) >= 10:
        return parsed_iso if parsed_iso <= col_dt else None

    # 1) 연도 포함 형식: 23.10.14.토 / 2023.10.14.토 / 23.10.14
    m_full = re.match(r"^(\d{2,4})\.(\d{1,2})\.(\d{1,2})(?:\.[^\d.]+)?\.?$", cleaned)
    if m_full:
        y_str, m_str, d_str = m_full.groups()
        year = int(y_str) + 2000 if len(y_str) == 2 else int(y_str)
        try:
            parsed = date(year, int(m_str), int(d_str))
        except ValueError:
            return None
        return parsed if parsed <= col_dt else None

    # 2) 연도 생략 형식: 11.22.일 / 11.22
    m_short = re.match(r"^(\d{1,2})\.(\d{1,2})(?:\.[^\d.]+)?\.?$", cleaned)
    if m_short:
        m_str, d_str = m_short.groups()
        month, day = int(m_str), int(d_str)
        year = col_dt.year - 1 if (month, day) > (col_dt.month, col_dt.day) else col_dt.year
        try:
            parsed = date(year, month, day)
        except ValueError:
            return None
        return parsed if parsed <= col_dt else None

    return None


def parse_price_int(price_raw: str | int | float | None) -> int | None:
    """Extract integer KRW price from raw price string (e.g. '11,000원' -> 11000)."""
    if price_raw is None:
        return None
    if isinstance(price_raw, bool):
        return None
    if isinstance(price_raw, (int, float)):
        val = int(price_raw)
        return val if val >= 0 else None

    digits = re.sub(r"[^\d]", "", str(price_raw))
    if not digits:
        return None
    return int(digits)


def is_review_event_menu(menu_name: str | None) -> bool:
    """Check whether a menu row is a review-event placeholder to be excluded completely."""
    if not menu_name:
        return False
    return MENU_EXCLUDE_KEYWORD in str(menu_name)


def normalize_review_text(text: str | None) -> tuple[str, bool, bool]:
    """Normalize review text while preserving short reviews and emoticon meanings.

    Returns:
        (normalized_text, is_short_review, is_noise_only)
    """
    if text is None:
        return "", False, True

    raw = re.sub(r"\s+", " ", str(text)).strip()
    if not raw:
        return "", False, True

    is_short = len(raw) < SHORT_REVIEW_MAX_LEN

    hints: list[str] = []
    for token, hint in _EMOTICON_HINTS.items():
        if token in raw and hint not in hints:
            hints.append(hint)

    # 순수 구두점/단자음만 있는 경우는 별도 noise 플래그 부여 (단, 이모티콘 힌트가 매핑된 ^^ 등은 살림)
    is_noise_only = bool(_PURE_NOISE_RE.match(raw)) and not hints

    if hints:
        normalized = f"{raw} ({', '.join(hints)})"
    else:
        normalized = raw

    return normalized, is_short, is_noise_only


# ---------------------------------------------------------------------------
# 1. 팀원 간 원천/적재 계약 (이지 <-> 기훈)
# ---------------------------------------------------------------------------

class RawPlaceMaster(BaseModel):
    """매장 마스터 규격 (places 테이블 및 이지님 마스터 조인 계약)."""

    model_config = ConfigDict(str_strip_whitespace=True)

    place_id: str
    place_name: str
    category: str | None = None
    address: str | None = None
    dong: str | None = None
    lat: float | None = None
    lon: float | None = None
    distance_m: int | None = None
    kakao_place_id: str | None = None
    is_active: bool = True
    cluster_label: str | None = None

    @classmethod
    def from_restaurants_csv_row(cls, row: dict[str, object]) -> "RawPlaceMaster":
        """Map outputs/data/restaurants.csv row into RawPlaceMaster."""
        road_addr = str(row.get("road_address") or "").strip()
        lot_addr = str(row.get("lot_address") or "").strip()
        address = road_addr or lot_addr or None

        dong: str | None = None
        if lot_addr:
            for token in lot_addr.split():
                if token.endswith(("동", "가", "로")):
                    dong = token
                    break

        def _to_float(val: object) -> float | None:
            s = str(val or "").strip()
            return float(s) if s else None

        def _to_int(val: object) -> int | None:
            s = str(val or "").strip()
            return int(float(s)) if s else None

        cat_raw = str(row.get("category_name") or row.get("category") or "").strip() or None
        kakao_id = str(row.get("kakao_place_id") or "").strip() or None

        return cls(
            place_id=str(row["place_id"]).strip(),
            place_name=str(row["place_name"]).strip(),
            category=cat_raw,
            address=address,
            dong=dong,
            lat=_to_float(row.get("latitude") or row.get("lat")),
            lon=_to_float(row.get("longitude") or row.get("lon")),
            distance_m=_to_int(row.get("distance_m")),
            kakao_place_id=kakao_id,
        )


class RawMenuRow(BaseModel):
    """원본 메뉴 행 규격 (Yiji_data/naver_menus_full_v2.csv 기준)."""

    model_config = ConfigDict(str_strip_whitespace=True)

    place_id: str
    menu_name: str
    price_raw: str | None = None

    @field_validator("place_id", mode="before")
    @classmethod
    def _coerce_place_id(cls, value: object) -> str:
        return str(value).strip()


class RawReviewRow(BaseModel):
    """원본 리뷰 행 규격 (Yiji_data/naver_reviews_full_v2.csv 기준)."""

    model_config = ConfigDict(str_strip_whitespace=True)

    place_id: str
    place_name: str | None = None
    review_key: str
    visit_date_raw: str | None = None
    review_text: str | None = None
    has_photo: bool = False
    collected_at: str | datetime | None = None

    @field_validator("place_id", "review_key", mode="before")
    @classmethod
    def _coerce_id(cls, value: object) -> str:
        return str(value).strip()


class CleanedMenuItem(BaseModel):
    """정제된 단일 메뉴 항목 ('리뷰' 키워드 행 제외 후)."""

    place_id: str
    menu_name: str
    price_raw: str | None = None
    price_int: int | None = None
    is_price_outlier: bool = False


class MenuAggregationResult(BaseModel):
    """매장 단위 메뉴 정제 및 가격 집계 결과 (LEFT JOIN 안전)."""

    place_id: str
    has_menu_info: bool = False
    menu_count: int = 0
    dropped_review_event_count: int = 0
    outlier_price_count: int = 0
    min_price: int | None = None
    median_price: int | None = None
    max_price: int | None = None
    representative_menus: list[CleanedMenuItem] = Field(default_factory=list)
    valid_menu_names: list[str] = Field(default_factory=list)

    @classmethod
    def from_raw_rows(
        cls,
        place_id: str,
        rows: Sequence[RawMenuRow],
        max_representative: int = 5,
    ) -> "MenuAggregationResult":
        """'리뷰' 키워드 메뉴를 완전 삭제하고 50만원 이상 가격 이상치를 분리해 집계합니다."""
        valid_items: list[CleanedMenuItem] = []
        dropped_review_events = 0
        outlier_count = 0

        for row in rows:
            if is_review_event_menu(row.menu_name):
                dropped_review_events += 1
                continue
            price_int = parse_price_int(row.price_raw)
            is_outlier = price_int is None or price_int <= 0 or price_int >= PRICE_UPPER_THRESHOLD
            if is_outlier:
                outlier_count += 1
            valid_items.append(
                CleanedMenuItem(
                    place_id=place_id,
                    menu_name=row.menu_name,
                    price_raw=row.price_raw,
                    price_int=price_int,
                    is_price_outlier=is_outlier,
                )
            )

        normal_prices = [
            item.price_int
            for item in valid_items
            if not item.is_price_outlier and item.price_int is not None
        ]
        normal_items = [item for item in valid_items if not item.is_price_outlier]
        rep_items = (normal_items or valid_items)[:max_representative]
        rep_prices = [
            item.price_int
            for item in rep_items
            if not item.is_price_outlier and item.price_int is not None
        ]
        median_source = rep_prices or normal_prices

        return cls(
            place_id=place_id,
            has_menu_info=len(valid_items) > 0,
            menu_count=len(valid_items),
            dropped_review_event_count=dropped_review_events,
            outlier_price_count=outlier_count,
            min_price=min(normal_prices) if normal_prices else None,
            median_price=int(median(median_source)) if median_source else None,
            max_price=max(normal_prices) if normal_prices else None,
            representative_menus=rep_items,
            valid_menu_names=[item.menu_name for item in valid_items],
        )


class NormalizedReview(BaseModel):
    """정제·정규화된 리뷰 (place_review_vectors 적재 단위)."""

    review_key: str
    place_id: str
    place_name: str | None = None
    visit_date_raw: str | None = None
    visit_date: date | None = None
    review_text: str
    normalized_text: str
    text_length: int
    is_short_review: bool = False
    is_noise_only: bool = False
    has_photo: bool = False
    sentiment_score: float | None = None
    is_ad_suspect: bool = False
    collected_at: datetime

    @classmethod
    def from_raw_row(
        cls,
        row: RawReviewRow,
        fallback_now: datetime | None = None,
    ) -> "NormalizedReview | None":
        """빈 본문은 None으로 제외하고, 단문·이모티콘은 의미 보강 후 유지합니다."""
        if row.review_text is None or not row.review_text.strip():
            return None

        raw_clean = re.sub(r"\s+", " ", row.review_text).strip()
        normalized_text, is_short, is_noise = normalize_review_text(raw_clean)
        col_dt = parse_collected_at_kst(row.collected_at, fallback_now=fallback_now)
        visit_dt = parse_visit_date_lightweight(
            row.visit_date_raw,
            collected_at=col_dt,
            fallback_now=fallback_now,
        )

        return cls(
            review_key=row.review_key,
            place_id=row.place_id,
            place_name=row.place_name,
            visit_date_raw=row.visit_date_raw,
            visit_date=visit_dt,
            review_text=raw_clean,
            normalized_text=normalized_text,
            text_length=len(raw_clean),
            is_short_review=is_short,
            is_noise_only=is_noise,
            has_photo=row.has_photo,
            collected_at=col_dt,
        )


# ---------------------------------------------------------------------------
# 2. 전처리 -> 검색 입력 계약 (준하 <-> 기훈)
# ---------------------------------------------------------------------------

class SearchQueryInput(BaseModel):
    """질의 전처리 모듈이 하이브리드 검색 엔진으로 전달하는 표준 입력 규격."""

    raw_query: str = Field(min_length=1, description="사용자 원문 질의")
    expanded_keywords: list[str] = Field(
        default_factory=list,
        description="형태소/동의어 확장 키워드 목록",
    )
    region_filter: str | None = Field(default=None, description="행정동/상권 필터 (예: 신촌동, 홍대)")
    category_filter: str | None = Field(default=None, description="업종 필터 (예: 일식, 한식)")
    min_price: int | None = Field(default=None, ge=0, description="최소 대표 가격(원)")
    max_price: int | None = Field(default=None, ge=0, description="최대 대표 가격(원)")
    purpose_tags: list[str] = Field(
        default_factory=list,
        description="방문 목적/분위기 태그 (예: 혼밥, 가성비, 회식, 데이트)",
    )
    top_k_places: int = Field(default=10, ge=1, le=30, description="Stage 1 후보 매장 수")
    evidence_per_place: int = Field(default=3, ge=1, le=10, description="Stage 2 매장당 근거 리뷰 수")


# ---------------------------------------------------------------------------
# 3. 하이브리드 검색 문서 & Context Engineering 출력 계약
# ---------------------------------------------------------------------------

class PlaceSearchDocument(BaseModel):
    """Stage 1 매장 단위 검색 문서 (place_search_docs 테이블 대응)."""

    place_id: str
    place_name: str
    category: str | None = None
    address: str | None = None
    dong: str | None = None
    lat: float | None = None
    lon: float | None = None

    has_menu_info: bool = False
    menu_count: int = 0
    min_price: int | None = None
    median_price: int | None = None
    max_price: int | None = None
    representative_menus: list[CleanedMenuItem] = Field(default_factory=list)
    valid_menu_names: list[str] = Field(default_factory=list)

    total_review_count: int = 0
    non_empty_review_count: int = 0
    short_positive_count: int = 0
    photo_ratio: float = 0.0
    trust_score: float = 1.0
    latest_visit_date: date | None = None

    search_keywords: list[str] = Field(default_factory=list)
    purpose_signals: dict[str, int] = Field(default_factory=dict)
    summary_text: str = ""

    def build_summary_text(self) -> str:
        """Stage 1 임베딩 및 pg_trgm 매칭용 매장 요약 Document 생성."""
        cat_label = self.category or "업종 미분류"
        loc_label = self.dong or self.address or "신촌·홍대 상권"

        if self.has_menu_info and self.representative_menus:
            menu_parts = [
                f"{m.menu_name}({m.price_int:,}원)" if m.price_int else m.menu_name
                for m in self.representative_menus[:5]
            ]
            menu_str = ", ".join(menu_parts)
            price_str = (
                f"대표메뉴 기준 약 {self.median_price:,}원"
                if self.median_price is not None
                else "가격 정보 일부 누락"
            )
        else:
            menu_str = "메뉴 정보 미제공(이미지 메뉴판 등)"
            price_str = "가격 미제공"

        purpose_str = (
            ", ".join(f"{k}({v}건)" for k, v in self.purpose_signals.items())
            if self.purpose_signals
            else "특정 목적 언급 적음"
        )
        kw_str = ", ".join(self.search_keywords[:12]) if self.search_keywords else "키워드 추출 전"
        return (
            f"[매장] {self.place_name} | [업종] {cat_label} | [위치] {loc_label}\n"
            f"[메뉴] {menu_str} | [가격] {price_str}\n"
            f"[방문특징] {purpose_str}\n"
            f"[리뷰지표] 유효리뷰 {self.non_empty_review_count}건, "
            f"포토비율 {self.photo_ratio:.0%}, 단문긍정 {self.short_positive_count}건\n"
            f"[핵심키워드] {kw_str}"
        )


class EvidenceReview(BaseModel):
    """Stage 2 근거 리뷰 단위."""

    review_key: str
    place_id: str
    visit_date: date | None = None
    review_text: str
    normalized_text: str
    has_photo: bool = False
    is_short_review: bool = False
    score: float = 0.0


class HybridSearchCandidate(BaseModel):
    """Stage 1 + Stage 2 결합 검색 결과 단위."""

    place: PlaceSearchDocument
    stage1_rrf_score: float = 0.0
    keyword_score: float = 0.0
    vector_score: float = 0.0
    rerank_score: float | None = None
    evidence_reviews: list[EvidenceReview] = Field(default_factory=list)


class PlaceContextCard(BaseModel):
    """LLM 프롬프트 주입용 압축 매장 카드 (Context Engineering 단위)."""

    place_id: str
    place_name: str
    category: str | None = None
    location_hint: str = "신촌·홍대 상권"
    price_summary: str = "가격 정보 미제공"
    menu_summary: str = "메뉴 정보 미제공(이미지 메뉴판 등)"
    review_metrics: str = ""
    evidence_quotes: list[str] = Field(default_factory=list)

    def render(self, max_quote_chars: int = 150) -> str:
        """Render concise structured text card for LLM prompt injection."""
        cat = self.category or "업종 미상"
        lines = [
            f"### {self.place_name} (ID: {self.place_id}, 업종: {cat}, 위치: {self.location_hint})",
            f"- 가격: {self.price_summary}",
            f"- 대표메뉴: {self.menu_summary}",
            f"- 리뷰지표: {self.review_metrics}",
            "- 근거리뷰:",
        ]
        if self.evidence_quotes:
            for idx, q in enumerate(self.evidence_quotes, start=1):
                trimmed = q[:max_quote_chars] + ("..." if len(q) > max_quote_chars else "")
                lines.append(f"  {idx}. {trimmed}")
        else:
            lines.append("  (조건에 부합하는 상세 근거 리뷰 없음)")
        return "\n".join(lines)


class SearchContextPayload(BaseModel):
    """LLM 최종 추천 응답 생성을 위한 전체 Context 컨테이너."""

    query: str
    cards: list[PlaceContextCard] = Field(default_factory=list)
    max_context_chars: int = Field(default=DEFAULT_CONTEXT_CHARS, ge=500)

    def render_context_text(self, max_cards: int = DEFAULT_CONTEXT_K) -> str:
        """CONTEXT_K 및 CONTEXT_CHARS 예산을 넘지 않도록 안전하게 Context를 직렬화합니다."""
        selected = self.cards[:max_cards]
        header = f"[검색 질의] {self.query}\n[후보 매장 수] {len(selected)}곳\n\n"
        chunks: list[str] = [header]
        current_len = len(header)

        for card in selected:
            block = card.render() + "\n\n"
            if current_len + len(block) > self.max_context_chars:
                break
            chunks.append(block)
            current_len += len(block)

        return "".join(chunks).strip()


# ---------------------------------------------------------------------------
# 4. Repository Adapter Interface (CSV <-> PostgreSQL/pgvector 교체 경계)
# ---------------------------------------------------------------------------

class PlaceSourceRepository(Protocol):
    """원천 데이터 로드 추상 인터페이스 (LocalCsvSource -> PgSource 교체용)."""

    def load_places(self) -> list[RawPlaceMaster]:
        ...

    def load_menus_by_place(self) -> dict[str, list[RawMenuRow]]:
        ...

    def load_reviews_by_place(self) -> dict[str, list[RawReviewRow]]:
        ...


class SearchIndexRepository(Protocol):
    """Stage 1/2 하이브리드 검색 추상 인터페이스 (InMemory -> PgVector 교체용)."""

    def search_places_hybrid(self, query: SearchQueryInput) -> list[PlaceSearchDocument]:
        ...

    def search_evidence_reviews(
        self,
        place_id: str,
        query: SearchQueryInput,
    ) -> list[EvidenceReview]:
        ...
