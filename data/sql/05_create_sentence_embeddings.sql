-- 문장 OpenAI 임베딩 테이블 및 HNSW 인덱스 생성 (WBS 1.6)
-- 대상: teamdb, naver 스키마
-- 선행: 04_create_review_sentences.sql (naver.review_sentences), pgvector 확장(CREATE EXTENSION vector)
--
-- 설계 기준:
-- 1. (review_key, sentence_idx) 복합 기본키로 문장 1건당 임베딩 1건 매핑
-- 2. model_name, dims, text_hash를 함께 저장해 모델 교체·원문 수정 시 재임베딩 여부 판별
-- 3. OpenAI text-embedding-3-small 1536차원 벡터 기준 cosine 거리(<=>) HNSW 인덱스 생성

SET client_encoding = 'UTF8';
SET search_path TO naver, public;

CREATE TABLE IF NOT EXISTS review_sentence_embeddings (
    review_key    text NOT NULL,
    sentence_idx  integer NOT NULL,
    place_id      text NOT NULL REFERENCES restaurants (place_id) ON DELETE CASCADE,
    model_name    text NOT NULL,
    dims          integer NOT NULL DEFAULT 1536,
    text_hash     text NOT NULL,
    embedding     vector(1536) NOT NULL,
    created_at    timestamptz NOT NULL DEFAULT now(),
    updated_at    timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (review_key, sentence_idx),
    FOREIGN KEY (review_key, sentence_idx)
        REFERENCES review_sentences (review_key, sentence_idx)
        ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS review_sentence_embeddings_place_id_idx
    ON review_sentence_embeddings (place_id);

CREATE INDEX IF NOT EXISTS review_sentence_embeddings_text_hash_idx
    ON review_sentence_embeddings (text_hash);

CREATE INDEX IF NOT EXISTS review_sentence_embeddings_hnsw_idx
    ON review_sentence_embeddings
    USING hnsw (embedding vector_cosine_ops);
