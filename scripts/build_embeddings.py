"""리뷰 문장을 E5로 임베딩해 naver.review_sentence_embeddings(pgvector)에 적재한다 (WBS 1.6).

- 모델 이름, 차원, 원문 해시(text_hash)를 함께 저장해 중복 임베딩을 방지한다.
- 전체 실행 전 소량 샘플(기본 3건)로 먼저 확인한다.

담당: 검색·RAG
참고 강의: Day25 scripts/index_overviews.py
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from pgvector.psycopg import register_vector

_PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

from app.rag.embeddings import E5Embedder
from scripts.build_review_sentences import _connect_from_env

_SCHEMA_PATH = _PROJECT_ROOT / "data" / "sql" / "05_create_sentence_embeddings.sql"


def _fetch_pending_sentences(
    conn,
    *,
    model_name: str,
    limit: int | None,
) -> list[tuple[str, int, str, str, str]]:
    """임베딩이 없거나(신규) 원문 해시·모델명이 바뀐 문장만 조회합니다."""
    sql = """
        SELECT s.review_key, s.sentence_idx, s.place_id, s.sentence_text, s.text_hash
        FROM naver.review_sentences AS s
        LEFT JOIN naver.review_sentence_embeddings AS e
          ON e.review_key = s.review_key
         AND e.sentence_idx = s.sentence_idx
        WHERE e.review_key IS NULL
           OR e.text_hash <> s.text_hash
           OR e.model_name <> %s
        ORDER BY s.review_key, s.sentence_idx
    """
    params: list[object] = [model_name]
    if limit is not None and limit > 0:
        sql += " LIMIT %s"
        params.append(limit)
    with conn.cursor() as cur:
        cur.execute(sql, params)
        return list(cur.fetchall())


def main() -> None:
    parser = argparse.ArgumentParser(description="리뷰 문장 E5 임베딩 및 pgvector 적재")
    parser.add_argument("--limit", type=int, default=3, help="처리할 최대 문장 수 (기본 3건, 0이면 전체)")
    parser.add_argument("--batch-size", type=int, default=32, help="임베딩 배치 크기")
    parser.add_argument("--apply-schema", action="store_true", help="임베딩 테이블 DDL을 먼저 적용")
    parser.add_argument("--dry-run", action="store_true", help="DB 저장 없이 임베딩 벡터 형태만 검증")
    args = parser.parse_args()

    embedder = E5Embedder(batch_size=args.batch_size)
    limit = args.limit if args.limit > 0 else None

    with _connect_from_env(_PROJECT_ROOT / ".env") as conn:
        register_vector(conn)
        if args.apply_schema:
            with conn.cursor() as cur:
                cur.execute(_SCHEMA_PATH.read_text(encoding="utf-8"))
            conn.commit()

        pending = _fetch_pending_sentences(conn, model_name=embedder.model_name, limit=limit)
        if not pending:
            print("적재할 신규/변경 문장이 없습니다.")
            return

        texts = [row[3] for row in pending]
        vectors = embedder.embed_passages(texts)
        print(f"임베딩 완료: {len(pending)}건, shape={vectors.shape}, model={embedder.model_name}")

        if args.dry_run:
            return

        upsert_rows = [
            (
                review_key,
                sentence_idx,
                place_id,
                embedder.model_name,
                embedder.dims,
                text_hash,
                vectors[i].tolist(),
            )
            for i, (review_key, sentence_idx, place_id, _, text_hash) in enumerate(pending)
        ]

        with conn.cursor() as cur:
            cur.executemany(
                """
                INSERT INTO naver.review_sentence_embeddings (
                    review_key, sentence_idx, place_id, model_name, dims, text_hash, embedding
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (review_key, sentence_idx) DO UPDATE SET
                    place_id = EXCLUDED.place_id,
                    model_name = EXCLUDED.model_name,
                    dims = EXCLUDED.dims,
                    text_hash = EXCLUDED.text_hash,
                    embedding = EXCLUDED.embedding,
                    updated_at = now()
                """,
                upsert_rows,
            )
        conn.commit()
        print(f"pgvector 적재 완료: {len(upsert_rows)}건")


if __name__ == "__main__":
    main()
