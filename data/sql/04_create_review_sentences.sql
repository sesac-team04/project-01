-- 리뷰 문장 분리 테이블 생성 (WBS 1.3)
-- 대상: teamdb, naver 스키마
-- 선행: 01_create_naver_schema.sql (naver.restaurants, naver.reviews)
--
-- 설계 기준:
-- 1. (review_key, sentence_idx) 복합 기본키로 리뷰 내 문장 순서를 고유하게 식별
-- 2. place_id 비정규화 FK를 두어 매장별 문장 조회 시 reviews 조인 비용 절감
-- 3. char_start / char_end는 근거 문장 하이라이트(WBS 5.6) 위치 매핑용
-- 4. text_hash는 문장 임베딩(WBS 1.6) 시 중복 호출 방지용 원문 해시

SET client_encoding = 'UTF8';
SET search_path TO naver;

CREATE TABLE IF NOT EXISTS review_sentences (
    review_key      text NOT NULL REFERENCES reviews (review_key) ON DELETE CASCADE,
    sentence_idx    integer NOT NULL,
    place_id        text NOT NULL REFERENCES restaurants (place_id) ON DELETE CASCADE,
    sentence_text   text NOT NULL,
    char_start      integer,
    char_end        integer,
    text_hash       text NOT NULL,
    created_at      timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (review_key, sentence_idx)
);

CREATE INDEX IF NOT EXISTS review_sentences_place_id_idx
    ON review_sentences (place_id);

CREATE INDEX IF NOT EXISTS review_sentences_text_hash_idx
    ON review_sentences (text_hash);
