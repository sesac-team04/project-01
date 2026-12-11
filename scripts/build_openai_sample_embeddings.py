"""초밥 2만원 이하 필터 식당 샘플(식당당 최신 유효 리뷰 N건) OpenAI 1536차원 임베딩 적재 스크립트.

- 리뷰 전체 단위 -> naver.review_embeddings (vector(1536))
- 문장 단위      -> naver.review_sentences + naver.review_sentence_embeddings (vector(1536))
- 기존 naver.review_sentence_embeddings가 vector(384)인 경우 1536차원으로 자동 전환(멱등).
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

from dotenv import load_dotenv
from pgvector.psycopg import register_vector
from sqlalchemy import text

_PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

from app.rag.embeddings import OpenAIEmbedder
from app.rag.sentences import (
    clean_review_text,
    compute_text_hash,
    split_review_sentences,
)
from data.sql.db import get_engine

DEFAULT_MENU_KEYWORDS = ("초밥", "연어초밥", "광어초밥", "모둠초밥")
DEFAULT_PRICE_MAX = 20000


def ensure_1536_schema(engine) -> dict[str, str]:
    """1536차원 임베딩 테이블 2종(review_sentence_embeddings, review_embeddings)을 보장합니다."""
    status: dict[str, str] = {}
    with engine.begin() as conn:
        conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))

        current_type = conn.execute(
            text(
                """
                SELECT pg_catalog.format_type(a.atttypid, a.atttypmod)
                FROM pg_catalog.pg_attribute a
                JOIN pg_catalog.pg_class c ON a.attrelid = c.oid
                JOIN pg_catalog.pg_namespace n ON c.relnamespace = n.oid
                WHERE n.nspname = 'naver'
                  AND c.relname = 'review_sentence_embeddings'
                  AND a.attname = 'embedding'
                  AND a.attnum > 0
                  AND NOT a.attisdropped
                """
            )
        ).scalar()

        if current_type == "vector(384)":
            conn.execute(text("TRUNCATE TABLE naver.review_sentence_embeddings"))
            conn.execute(
                text(
                    "DROP INDEX IF EXISTS naver.review_sentence_embeddings_hnsw_idx"
                )
            )
            conn.execute(
                text(
                    """
                    ALTER TABLE naver.review_sentence_embeddings
                        ALTER COLUMN embedding TYPE vector(1536),
                        ALTER COLUMN dims SET DEFAULT 1536
                    """
                )
            )
            conn.execute(
                text(
                    """
                    CREATE INDEX IF NOT EXISTS review_sentence_embeddings_hnsw_idx
                        ON naver.review_sentence_embeddings
                        USING hnsw (embedding vector_cosine_ops)
                    """
                )
            )
            status["review_sentence_embeddings"] = "migrated vector(384) -> vector(1536)"
        elif current_type == "vector(1536)":
            status["review_sentence_embeddings"] = "already vector(1536)"
        else:
            ddl_05 = (_PROJECT_ROOT / "data" / "sql" / "05_create_sentence_embeddings.sql").read_text(
                encoding="utf-8"
            )
            conn.exec_driver_sql(ddl_05)
            status["review_sentence_embeddings"] = "created vector(1536)"

        ddl_06 = (_PROJECT_ROOT / "data" / "sql" / "06_create_review_embeddings.sql").read_text(
            encoding="utf-8"
        )
        conn.exec_driver_sql(ddl_06)
        status["review_embeddings"] = "ensured vector(1536)"

    return status


def fetch_sample_reviews(
    engine,
    *,
    menu_keywords: tuple[str, ...] = DEFAULT_MENU_KEYWORDS,
    price_max: int = DEFAULT_PRICE_MAX,
    per_place_limit: int = 10,
) -> list[dict[str, str]]:
    """필터 통과 식당에서 식당당 최신 유효 리뷰를 per_place_limit건씩 추출합니다."""
    like_clauses = " OR ".join(f"m.menu_name ILIKE :kw_{i}" for i in range(len(menu_keywords)))
    params: dict[str, object] = {
        f"kw_{i}": f"%{kw}%" for i, kw in enumerate(menu_keywords)
    }
    params["price_max"] = price_max
    params["per_place_limit"] = per_place_limit

    sql = f"""
        WITH filtered_places AS (
            SELECT DISTINCT m.place_id
            FROM naver.menus AS m
            WHERE ({like_clauses})
              AND m.price IS NOT NULL
              AND m.price > 0
              AND m.price <= :price_max
        ),
        ranked_reviews AS (
            SELECT
                r.review_key,
                r.place_id,
                r.review_text,
                ROW_NUMBER() OVER (
                    PARTITION BY r.place_id
                    ORDER BY r.visit_date DESC NULLS LAST, r.review_key DESC
                ) AS rn
            FROM naver.reviews AS r
            JOIN filtered_places AS fp ON fp.place_id = r.place_id
            WHERE r.review_text IS NOT NULL
              AND r.review_text ~ '[가-힣a-zA-Z0-9]'
        )
        SELECT review_key, place_id, review_text
        FROM ranked_reviews
        WHERE rn <= :per_place_limit
        ORDER BY place_id, rn
    """

    with engine.connect() as conn:
        rows = conn.execute(text(sql), params).mappings().all()
    return [dict(row) for row in rows]


def _embed_unique_texts(
    embedder: OpenAIEmbedder,
    hash_to_text: dict[str, str],
) -> dict[str, list[float]]:
    """동일 text_hash는 한 번만 OpenAI 임베딩 API를 호출합니다."""
    if not hash_to_text:
        return {}
    hashes = list(hash_to_text.keys())
    texts = [hash_to_text[h] for h in hashes]
    vectors = embedder.embed_passages(texts)
    return {h: vec.tolist() for h, vec in zip(hashes, vectors, strict=True)}


def main() -> None:
    parser = argparse.ArgumentParser(
        description="초밥 2만원 이하 식당 샘플 리뷰/문장 OpenAI 1536차원 임베딩 적재"
    )
    parser.add_argument("--per-place-limit", type=int, default=10)
    parser.add_argument("--price-max", type=int, default=DEFAULT_PRICE_MAX)
    parser.add_argument("--batch-size", type=int, default=64)
    args = parser.parse_args()

    load_dotenv(_PROJECT_ROOT / ".env")
    engine = get_engine()
    embedder = OpenAIEmbedder(batch_size=args.batch_size)

    t0 = time.perf_counter()
    schema_status = ensure_1536_schema(engine)
    print("=== SCHEMA STATUS ===")
    for k, v in schema_status.items():
        print(f"  {k}: {v}")

    raw_reviews = fetch_sample_reviews(
        engine,
        price_max=args.price_max,
        per_place_limit=args.per_place_limit,
    )
    distinct_places = {r["place_id"] for r in raw_reviews}

    # 1) 리뷰 전체 단위 전처리
    review_items: list[dict[str, str]] = []
    skipped_reviews = 0
    for r in raw_reviews:
        cleaned = clean_review_text(r["review_text"])
        if not cleaned:
            skipped_reviews += 1
            continue
        review_items.append(
            {
                "review_key": r["review_key"],
                "place_id": r["place_id"],
                "cleaned_text": cleaned,
                "text_hash": compute_text_hash(cleaned),
            }
        )

    # 2) 문장 단위 분리
    sentence_items = []
    for r in raw_reviews:
        sentence_items.extend(
            split_review_sentences(
                r["review_text"],
                review_key=r["review_key"],
                place_id=r["place_id"],
            )
        )

    # 3) 기존 동일 해시/모델 임베딩 제외 후 고유 텍스트만 OpenAI 호출
    with engine.connect() as conn:
        existing_review_keys = {
            (row[0], row[1], row[2])
            for row in conn.execute(
                text(
                    "SELECT review_key, text_hash, model_name FROM naver.review_embeddings"
                )
            ).all()
        }
        existing_sentence_keys = {
            (row[0], row[1], row[2], row[3])
            for row in conn.execute(
                text(
                    """
                    SELECT review_key, sentence_idx, text_hash, model_name
                    FROM naver.review_sentence_embeddings
                    """
                )
            ).all()
        }

    pending_reviews = [
        item
        for item in review_items
        if (item["review_key"], item["text_hash"], embedder.model_name)
        not in existing_review_keys
    ]
    pending_sentences = [
        s
        for s in sentence_items
        if (s.review_key, s.sentence_idx, s.text_hash, embedder.model_name)
        not in existing_sentence_keys
    ]

    unique_review_texts = {
        item["text_hash"]: item["cleaned_text"] for item in pending_reviews
    }
    unique_sentence_texts = {
        s.text_hash: s.sentence_text for s in pending_sentences
    }

    review_vec_map = _embed_unique_texts(embedder, unique_review_texts)
    sentence_vec_map = _embed_unique_texts(embedder, unique_sentence_texts)

    # 4) DB 적재 (psycopg raw connection으로 vector 등록 후 executemany)
    raw_conn = engine.raw_connection()
    try:
        register_vector(raw_conn.driver_connection)
        with raw_conn.cursor() as cur:
            if pending_reviews:
                cur.executemany(
                    """
                    INSERT INTO naver.review_embeddings
                        (review_key, place_id, cleaned_text, model_name, dims, text_hash, embedding)
                    VALUES (%s, %s, %s, %s, %s, %s, %s)
                    ON CONFLICT (review_key) DO UPDATE SET
                        cleaned_text = EXCLUDED.cleaned_text,
                        model_name = EXCLUDED.model_name,
                        dims = EXCLUDED.dims,
                        text_hash = EXCLUDED.text_hash,
                        embedding = EXCLUDED.embedding,
                        updated_at = now()
                    """,
                    [
                        (
                            item["review_key"],
                            item["place_id"],
                            item["cleaned_text"],
                            embedder.model_name,
                            embedder.dims,
                            item["text_hash"],
                            review_vec_map[item["text_hash"]],
                        )
                        for item in pending_reviews
                    ],
                )

            if sentence_items:
                cur.executemany(
                    """
                    INSERT INTO naver.review_sentences
                        (review_key, sentence_idx, place_id, sentence_text, char_start, char_end, text_hash)
                    VALUES (%s, %s, %s, %s, %s, %s, %s)
                    ON CONFLICT (review_key, sentence_idx) DO UPDATE SET
                        sentence_text = EXCLUDED.sentence_text,
                        char_start = EXCLUDED.char_start,
                        char_end = EXCLUDED.char_end,
                        text_hash = EXCLUDED.text_hash
                    """,
                    [
                        (
                            s.review_key,
                            s.sentence_idx,
                            s.place_id,
                            s.sentence_text,
                            s.char_start,
                            s.char_end,
                            s.text_hash,
                        )
                        for s in sentence_items
                    ],
                )

            if pending_sentences:
                cur.executemany(
                    """
                    INSERT INTO naver.review_sentence_embeddings
                        (review_key, sentence_idx, place_id, model_name, dims, text_hash, embedding)
                    VALUES (%s, %s, %s, %s, %s, %s, %s)
                    ON CONFLICT (review_key, sentence_idx) DO UPDATE SET
                        model_name = EXCLUDED.model_name,
                        dims = EXCLUDED.dims,
                        text_hash = EXCLUDED.text_hash,
                        embedding = EXCLUDED.embedding,
                        updated_at = now()
                    """,
                    [
                        (
                            s.review_key,
                            s.sentence_idx,
                            s.place_id,
                            embedder.model_name,
                            embedder.dims,
                            s.text_hash,
                            sentence_vec_map[s.text_hash],
                        )
                        for s in pending_sentences
                    ],
                )
        raw_conn.commit()
    finally:
        raw_conn.close()

    # 5) DB 검증 통계 출력
    with engine.connect() as conn:
        rev_cnt, rev_dims = conn.execute(
            text(
                """
                SELECT count(*), COALESCE(MIN(vector_dims(embedding)), 0)
                FROM naver.review_embeddings
                """
            )
        ).one()
        sent_cnt = conn.execute(
            text("SELECT count(*) FROM naver.review_sentences")
        ).scalar()
        sent_emb_cnt, sent_dims = conn.execute(
            text(
                """
                SELECT count(*), COALESCE(MIN(vector_dims(embedding)), 0)
                FROM naver.review_sentence_embeddings
                """
            )
        ).one()

    elapsed = time.perf_counter() - t0
    print("\n=== SAMPLE EMBEDDING SUMMARY ===")
    print(f"  model: {embedder.model_name} (dims={embedder.dims})")
    print(f"  filtered places: {len(distinct_places)}")
    print(f"  extracted reviews: {len(raw_reviews)} (skipped_noise={skipped_reviews})")
    print(f"  valid reviews: {len(review_items)} (api_embedded_unique={len(unique_review_texts)})")
    print(f"  split sentences: {len(sentence_items)} (api_embedded_unique={len(unique_sentence_texts)})")
    print(f"  DB naver.review_embeddings: {rev_cnt} rows (vector_dims={rev_dims})")
    print(f"  DB naver.review_sentences: {sent_cnt} rows")
    print(f"  DB naver.review_sentence_embeddings: {sent_emb_cnt} rows (vector_dims={sent_dims})")
    print(f"  elapsed: {elapsed:.2f}s")


if __name__ == "__main__":
    main()
