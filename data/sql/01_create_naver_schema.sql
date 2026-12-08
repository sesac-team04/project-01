-- 네이버 식당 데이터셋 테이블 생성
-- 대상: teamdb, naver 스키마
-- pgAdmin Query Tool이나 psql에서 그대로 실행할 수 있다.
--
-- [최초 1회] 스키마가 없으면 먼저 만든다 (team04 계정으로 실행 가능).
--   CREATE SCHEMA IF NOT EXISTS naver;
-- 그다음 team04 계정으로 이 파일을 실행한다. 이미 있는 테이블은 건너뛴다.
-- 실행 순서: 01_create_naver_schema.sql -> 02_load_naver_data.sql -> 03_derive_naver_columns.sql

-- 파일이 UTF-8이므로 Windows psql 기본값(UHC) 대신 UTF-8로 읽게 한다.
SET client_encoding = 'UTF8';
SET search_path TO naver;

CREATE TABLE IF NOT EXISTS restaurants (
    place_id               text PRIMARY KEY,           -- 네이버 플레이스 ID
    place_name             text,                       -- 식당명
    kakao_place_id         text,                       -- 카카오 장소 ID
    road_address           text,                       -- 도로명 주소
    lot_address            text,                       -- 지번 주소
    longitude              double precision,           -- 경도
    latitude               double precision,           -- 위도
    category_name          text,                       -- 업종 (예: 음식점 > 일식 > 일본식라면)
    distance_m             integer,                    -- 카카오 매칭 거리(m)
    kakao_match_method     text,                       -- 카카오 매칭 방식
    menu_count             integer,                    -- 수집한 메뉴 수
    collected_review_count integer                     -- 수집한 리뷰 수
);

CREATE TABLE IF NOT EXISTS menus (
    menu_id   bigserial PRIMARY KEY,                   -- 자동 번호
    place_id  text REFERENCES restaurants (place_id),  -- 식당
    menu_name text,                                    -- 메뉴명
    price_raw text,                                    -- 원본 가격 문자열 (예: "11,000원")
    price     integer                                  -- 숫자 가격 (03_derive_naver_columns.sql에서 채움)
);

CREATE TABLE IF NOT EXISTS reviews (
    review_key     text PRIMARY KEY,                   -- 리뷰 해시
    place_id       text REFERENCES restaurants (place_id),
    place_name     text,                               -- 원본 CSV 값 유지
    visit_date_raw text,                               -- 원본 방문일 (예: "11.22.일", "24.11.17.일")
    review_text    text,                               -- 리뷰 본문
    has_photo      boolean,                            -- 사진 첨부 여부
    collected_at   timestamptz,                        -- 수집 시각
    visit_date     date                                -- 방문일 (03_derive_naver_columns.sql에서 채움)
);

CREATE INDEX IF NOT EXISTS menus_place_id_idx   ON menus (place_id);
CREATE INDEX IF NOT EXISTS reviews_place_id_idx ON reviews (place_id);
