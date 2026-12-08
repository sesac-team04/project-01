-- ============================================================================
-- [YIJ-26] sesac-team04 하이브리드 검색 & Context Engineering DB 스키마
-- 작성 기준: PostgreSQL 16+ / 18 + pgvector + pg_trgm (순수 SQL 마이그레이션)
--
-- 설계 원칙:
-- 1. 팀 공용 원천 스키마(naver.*) 호환:
--    - 공용 DB(teamdb)에 적재된 naver.restaurants, naver.menus, naver.reviews를
--      그대로 참조(IF NOT EXISTS)하여 기존 원천 테이블을 변경·차단하지 않습니다.
-- 2. 증분 크롤링 및 메뉴 누락 매장 보호:
--    - 리뷰는 review_key 기반 중복 제거(UPSERT / DO NOTHING)를 지원합니다.
--    - 메뉴가 없는 매장도 검색에서 누락되지 않도록 집계 시 LEFT JOIN을 사용합니다.
-- 3. 임베딩 차원 정책:
--    - 현재 구현(OpenAI text-embedding-3-small) 기준 vector(1536)를 사용합니다.
--    - 로컬 모델(intfloat/multilingual-e5-small, 384차원) 전환 시 별도 조정합니다.
-- ============================================================================

CREATE EXTENSION IF NOT EXISTS vector;
CREATE EXTENSION IF NOT EXISTS pg_trgm;
CREATE SCHEMA IF NOT EXISTS naver;

-- ----------------------------------------------------------------------------
-- 1. 원천 데이터 테이블 (팀 공용 DB naver 스키마 호환 레이어)
--    * 공용 DB에는 이미 존재하므로 IF NOT EXISTS로 안전하게 통과하며,
--      로컬 테스트 DB에서는 동일 구조로 생성해 CSV 적재 테스트에 사용합니다.
-- ----------------------------------------------------------------------------

CREATE TABLE IF NOT EXISTS naver.restaurants (
    place_id                TEXT PRIMARY KEY,
    place_name              TEXT NOT NULL,
    kakao_place_id          TEXT,
    road_address            TEXT,
    lot_address             TEXT,
    longitude               DOUBLE PRECISION,
    latitude                DOUBLE PRECISION,
    category_name           TEXT,
    distance_m              INTEGER,
    kakao_match_method      TEXT,
    menu_count              INTEGER,
    collected_review_count  INTEGER
);

CREATE TABLE IF NOT EXISTS naver.menus (
    menu_id         BIGSERIAL PRIMARY KEY,
    place_id        TEXT NOT NULL REFERENCES naver.restaurants(place_id) ON DELETE CASCADE,
    menu_name       TEXT NOT NULL,
    price_raw       TEXT,
    price           INTEGER
);

CREATE INDEX IF NOT EXISTS idx_naver_menus_place_id
    ON naver.menus (place_id);

CREATE TABLE IF NOT EXISTS naver.reviews (
    review_key      TEXT PRIMARY KEY,
    place_id        TEXT NOT NULL REFERENCES naver.restaurants(place_id) ON DELETE CASCADE,
    place_name      TEXT,
    visit_date_raw  TEXT,
    review_text     TEXT,
    has_photo       BOOLEAN NOT NULL DEFAULT FALSE,
    collected_at    TIMESTAMPTZ,
    visit_date      DATE
);

CREATE INDEX IF NOT EXISTS idx_naver_reviews_place_id
    ON naver.reviews (place_id);

-- ----------------------------------------------------------------------------
-- 2. Stage 1: 매장 단위 하이브리드 검색 테이블 (Vector + 정형 + 키워드)
-- ----------------------------------------------------------------------------

CREATE TABLE IF NOT EXISTS place_search_docs (
    place_id                TEXT PRIMARY KEY REFERENCES naver.restaurants(place_id) ON DELETE CASCADE,
    place_name              TEXT NOT NULL,
    category                TEXT,
    address                 TEXT,
    dong                    TEXT,
    lat                     DOUBLE PRECISION,
    lon                     DOUBLE PRECISION,
    distance_m              INTEGER,

    -- 메뉴 정제 결과 ("리뷰" 키워드 삭제, 500,000원 이상 이상치 분리 후 산출)
    has_menu_info           BOOLEAN NOT NULL DEFAULT FALSE,
    menu_count              INTEGER NOT NULL DEFAULT 0,
    min_price               INTEGER,
    median_price            INTEGER,
    max_price               INTEGER,
    representative_menus    JSONB NOT NULL DEFAULT '[]'::jsonb,
    valid_menu_names        TEXT[] NOT NULL DEFAULT ARRAY[]::TEXT[],

    -- 리뷰 통계 및 신뢰도 보조 지표 (분석 지표 연동 슬롯)
    total_review_count      INTEGER NOT NULL DEFAULT 0,
    non_empty_review_count  INTEGER NOT NULL DEFAULT 0,
    short_positive_count    INTEGER NOT NULL DEFAULT 0,
    photo_ratio             DOUBLE PRECISION NOT NULL DEFAULT 0.0,
    trust_score             DOUBLE PRECISION NOT NULL DEFAULT 1.0,
    latest_visit_date       DATE,

    -- 하이브리드 검색 텍스트 & 키워드 배열 & 임베딩 (text-embedding-3-small: 1536차원)
    search_keywords         TEXT[] NOT NULL DEFAULT ARRAY[]::TEXT[],
    summary_text            TEXT NOT NULL,
    embedding               vector(1536),

    indexed_at              TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_place_search_docs_embedding_hnsw
    ON place_search_docs USING hnsw (embedding vector_cosine_ops)
    WITH (m = 16, ef_construction = 64);

CREATE INDEX IF NOT EXISTS idx_place_search_docs_keywords_gin
    ON place_search_docs USING gin (search_keywords);

CREATE INDEX IF NOT EXISTS idx_place_search_docs_menus_gin
    ON place_search_docs USING gin (valid_menu_names);

CREATE INDEX IF NOT EXISTS idx_place_search_docs_name_trgm
    ON place_search_docs USING gin (place_name gin_trgm_ops);

CREATE INDEX IF NOT EXISTS idx_place_search_docs_summary_trgm
    ON place_search_docs USING gin (summary_text gin_trgm_ops);

CREATE INDEX IF NOT EXISTS idx_place_search_docs_median_price
    ON place_search_docs (median_price);

CREATE INDEX IF NOT EXISTS idx_place_search_docs_category
    ON place_search_docs (category);

CREATE INDEX IF NOT EXISTS idx_place_search_docs_distance_m
    ON place_search_docs (distance_m);

-- ----------------------------------------------------------------------------
-- 3. Stage 2: 근거 리뷰 추출용 벡터 테이블 (1 유효 리뷰 = 1 Row)
--    * 빈 본문 리뷰는 적재 제외, 5자 미만 단문·이모티콘은 normalized_text 보강 후 유지
-- ----------------------------------------------------------------------------

CREATE TABLE IF NOT EXISTS place_review_vectors (
    review_key          TEXT PRIMARY KEY REFERENCES naver.reviews(review_key) ON DELETE CASCADE,
    place_id            TEXT NOT NULL REFERENCES naver.restaurants(place_id) ON DELETE CASCADE,
    visit_date          DATE,
    visit_date_raw      TEXT,
    review_text         TEXT NOT NULL,
    normalized_text     TEXT NOT NULL,
    text_length         INTEGER NOT NULL DEFAULT 0,
    is_short_review     BOOLEAN NOT NULL DEFAULT FALSE,
    is_noise_only       BOOLEAN NOT NULL DEFAULT FALSE,
    has_photo           BOOLEAN NOT NULL DEFAULT FALSE,

    -- 리뷰 분석 지표 연동 슬롯 (감성/광고 의심)
    sentiment_score     DOUBLE PRECISION,
    is_ad_suspect       BOOLEAN NOT NULL DEFAULT FALSE,

    collected_at        TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    embedding           vector(1536)
);

CREATE INDEX IF NOT EXISTS idx_place_review_vectors_embedding_hnsw
    ON place_review_vectors USING hnsw (embedding vector_cosine_ops)
    WITH (m = 16, ef_construction = 64);

CREATE INDEX IF NOT EXISTS idx_place_review_vectors_place_date
    ON place_review_vectors (place_id, visit_date DESC NULLS LAST);

CREATE INDEX IF NOT EXISTS idx_place_review_vectors_text_trgm
    ON place_review_vectors USING gin (normalized_text gin_trgm_ops);
