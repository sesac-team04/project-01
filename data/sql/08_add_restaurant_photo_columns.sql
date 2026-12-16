-- 음식점별 사진 리뷰 수·비율 컬럼 추가 (naver.photo_review_rates를 대신함)
-- pgAdmin Query Tool이나 psql에서 실행할 수 있다. 다시 실행해도 결과가 같다.
-- 03_derive_naver_columns.sql 다음에 실행한다 (reviews 적재 후).

SET client_encoding = 'UTF8';
SET search_path TO naver;

BEGIN;

ALTER TABLE restaurants
    ADD COLUMN IF NOT EXISTS photo_review_count integer,        -- 사진이 있는 리뷰 수
    ADD COLUMN IF NOT EXISTS photo_review_rate  numeric(5, 1);  -- 0~100 (%), 리뷰가 없으면 NULL

-- reviews.has_photo로 매장별 사진 리뷰 수·비율을 채운다.
-- 리뷰가 없는 매장은 두 컬럼 모두 NULL로 남는다.
UPDATE restaurants AS r
SET photo_review_count = s.photo_count,
    photo_review_rate  = ROUND(s.photo_count::numeric / NULLIF(s.total, 0) * 100, 1)
FROM (SELECT place_id,
             COUNT(*) AS total,
             COUNT(*) FILTER (WHERE has_photo) AS photo_count
      FROM reviews
      GROUP BY place_id) AS s
WHERE s.place_id = r.place_id;

COMMIT;

-- 확인: 값이 채워진 매장 수 / 전체 매장 수
SELECT COUNT(photo_review_rate) AS filled, COUNT(*) AS total FROM restaurants;
