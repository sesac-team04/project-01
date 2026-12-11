-- 리뷰 전체 단위 OpenAI 임베딩 테이블 및 HNSW 인덱스 생성
-- 대상: teamdb, naver 스키마
-- 선행: 01_create_naver_schema.sql (naver.restaurants, naver.reviews), pgvector 확장(CREATE EXTENSION vector)
--
-- 설계 기준:
-- 1. review_key 기본키로 유효 리뷰 1건당 임베딩 1건 매핑
-- 2. place_id 비정규화 FK를 두어 매장 필터링 시 reviews 조인 없이 바로 검색
-- 3. OpenAI text-embedding-3-small 1536차원 벡터 기준 cosine 거리(<=>) HNSW 인덱스 생성

SET client_encoding = 'UTF8';
SET search_path TO naver, public;

CREATE TABLE IF NOT EXISTS review_embeddings (
    review_key    text PRIMARY KEY REFERENCES reviews (review_key) ON DELETE CASCADE,
    place_id      text NOT NULL REFERENCES restaurants (place_id) ON DELETE CASCADE,
    cleaned_text  text NOT NULL,
    model_name    text NOT NULL,
    dims          integer NOT NULL DEFAULT 1536,
    text_hash     text NOT NULL,
    embedding     vector(1536) NOT NULL,
    created_at    timestamptz NOT NULL DEFAULT now(),
    updated_at    timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS review_embeddings_place_id_idx
    ON review_embeddings (place_id);

CREATE INDEX IF NOT EXISTS review_embeddings_text_hash_idx
    ON review_embeddings (text_hash);

CREATE INDEX IF NOT EXISTS review_embeddings_hnsw_idx
    ON review_embeddings
    USING hnsw (embedding vector_cosine_ops);
