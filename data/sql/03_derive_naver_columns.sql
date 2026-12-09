-- 적재 후 파생 컬럼 채우기 (menus.price, reviews.visit_date)
-- pgAdmin Query Tool이나 psql에서 실행할 수 있다. 다시 실행해도 결과가 같다.

SET client_encoding = 'UTF8';
SET search_path TO naver;

-- 가격 문자열 -> 숫자. 첫 번째 금액을 쓴다.
--   "11,000원"            -> 11000
--   "12,900~21,900원"     -> 12900 (범위는 최저가)
--   "10%21,600원24,000원" -> 21600 (할인율 뒤의 할인가)
--   "무료" -> 0, "가격 변동" -> NULL
UPDATE menus
SET price = CASE
        WHEN price_raw = '무료' THEN 0
        ELSE replace(substring(regexp_replace(price_raw, '^[0-9]+%', ''),
                               '[0-9][0-9,]*'), ',', '')::int
    END;

-- 연도가 있는 형식: "24.11.17.일" -> 2024-11-17
UPDATE reviews
SET visit_date = make_date(2000 + split_part(visit_date_raw, '.', 1)::int,
                           split_part(visit_date_raw, '.', 2)::int,
                           split_part(visit_date_raw, '.', 3)::int)
WHERE visit_date_raw ~ '^\d{2}\.\d{1,2}\.\d{1,2}\.';

-- 연도가 없는 형식: "11.22.일" -> 수집한 해로 계산하고, 수집일보다 미래면 작년으로 본다.
UPDATE reviews
SET visit_date = CASE
        WHEN make_date(extract(year FROM collected_at)::int,
                       split_part(visit_date_raw, '.', 1)::int,
                       split_part(visit_date_raw, '.', 2)::int) > collected_at::date
        THEN make_date(extract(year FROM collected_at)::int - 1,
                       split_part(visit_date_raw, '.', 1)::int,
                       split_part(visit_date_raw, '.', 2)::int)
        ELSE make_date(extract(year FROM collected_at)::int,
                       split_part(visit_date_raw, '.', 1)::int,
                       split_part(visit_date_raw, '.', 2)::int)
    END
WHERE visit_date_raw ~ '^\d{1,2}\.\d{1,2}\.\D';

-- 변환되지 않은 값 확인 (형식이 다른 소수 행)
SELECT visit_date_raw, count(*) FROM reviews WHERE visit_date IS NULL GROUP BY 1 ORDER BY 2 DESC;
SELECT price_raw,      count(*) FROM menus   WHERE price IS NULL      GROUP BY 1 ORDER BY 2 DESC;
