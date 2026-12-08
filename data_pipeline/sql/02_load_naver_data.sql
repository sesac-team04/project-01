-- 네이버 식당 CSV 적재 (naver 스키마)
-- \copy는 psql 전용 명령이라 pgAdmin Query Tool에서는 실행되지 않는다.
-- (pgAdmin에서는 PSQL Tool을 쓰거나, 테이블 우클릭 > Import/Export Data에서 Format csv, Encoding UTF8, Header 켜기)
--
-- 실행 순서: 01_create_naver_schema.sql -> 02_load_naver_data.sql -> 03_derive_naver_columns.sql
-- 실행 방법: 프로젝트 루트에서 psql로 접속한 뒤
--   \i data_pipeline/sql/02_load_naver_data.sql
-- CSV 위치: outputs/data/ (restaurants.csv, menus.csv, reviews_part_1~3.csv, Git에 올리지 않음)
--
-- 다시 넣을 때(데이터 갱신 후): 아래 TRUNCATE 주석을 풀고 실행한다.

SET client_encoding = 'UTF8';
SET search_path TO naver;

-- TRUNCATE reviews, menus, restaurants RESTART IDENTITY;

-- FK 때문에 restaurants를 먼저 넣는다.
\copy restaurants FROM 'outputs/data/restaurants.csv' WITH (FORMAT csv, HEADER true, ENCODING 'UTF8')
\copy menus (place_id, menu_name, price_raw) FROM 'outputs/data/menus.csv' WITH (FORMAT csv, HEADER true, ENCODING 'UTF8')
\copy reviews (place_id, place_name, review_key, visit_date_raw, review_text, has_photo, collected_at) FROM 'outputs/data/reviews_part_1.csv' WITH (FORMAT csv, HEADER true, ENCODING 'UTF8')
\copy reviews (place_id, place_name, review_key, visit_date_raw, review_text, has_photo, collected_at) FROM 'outputs/data/reviews_part_2.csv' WITH (FORMAT csv, HEADER true, ENCODING 'UTF8')
\copy reviews (place_id, place_name, review_key, visit_date_raw, review_text, has_photo, collected_at) FROM 'outputs/data/reviews_part_3.csv' WITH (FORMAT csv, HEADER true, ENCODING 'UTF8')

-- 건수 확인 (2026-12-08 기준: 786 / 17130 / 195156)
SELECT 'restaurants' AS table_name, count(*) FROM restaurants
UNION ALL SELECT 'menus',   count(*) FROM menus
UNION ALL SELECT 'reviews', count(*) FROM reviews;
