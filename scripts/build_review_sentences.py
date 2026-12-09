"""리뷰 문장 분리 후 naver.review_sentences 테이블에 적재하는 스크립트 (WBS 1.3).

담당: 검색·RAG
"""

from __future__ import annotations

import argparse
import csv
import sys
from pathlib import Path

import psycopg
from dotenv import dotenv_values

_PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

from app.rag.sentences import split_review_sentences


def _connect_from_env(env_path: Path) -> psycopg.Connection:
    """DATABASE_URL 내 특수문자(?, # 등)가 있어도 안전하게 분리해 연결합니다."""
    env = dotenv_values(env_path)
    dsn = str(env.get("DATABASE_URL") or "").replace("postgresql+psycopg://", "postgresql://", 1)
    if "://" not in dsn or "@" not in dsn:
        raise ValueError(".env의 DATABASE_URL 형식을 확인해 주세요.")
    rest = dsn.split("://", 1)[1]
    creds, host_db = rest.rsplit("@", 1)
    user, password = creds.split(":", 1)
    host_port, dbname = host_db.split("/", 1)
    host, port = host_port.split(":", 1) if ":" in host_port else (host_port, "5432")
    return psycopg.connect(
        host=host,
        port=int(port),
        user=user,
        password=password,
        dbname=dbname,
        autocommit=False,
        connect_timeout=5,
    )


def _iter_csv_reviews(csv_dir: Path, limit: int | None):
    count = 0
    for path in sorted(csv_dir.glob("reviews_part_*.csv")):
        with path.open(encoding="utf-8-sig", newline="") as f:
            for row in csv.DictReader(f):
                yield row
                count += 1
                if limit and count >= limit:
                    return


def main() -> None:
    parser = argparse.ArgumentParser(description="리뷰 문장 분리 및 DB 적재")
    parser.add_argument("--csv-dir", type=Path, default=_PROJECT_ROOT / "data" / "csv")
    parser.add_argument("--limit", type=int, default=20, help="처리할 최대 리뷰 수 (0이면 전체)")
    parser.add_argument(
        "--seed-parents",
        action="store_true",
        help="로컬 테스트 DB에 restaurants/reviews가 비어 있을 때 샘플 부모 행도 함께 적재",
    )
    args = parser.parse_args()

    limit = args.limit if args.limit > 0 else None
    reviews = list(_iter_csv_reviews(args.csv_dir, limit))
    sentence_rows: list[tuple[str, int, str, str, int | None, int | None, str]] = []

    for r in reviews:
        for s in split_review_sentences(
            r.get("review_text"),
            review_key=r["review_key"],
            place_id=r["place_id"],
        ):
            sentence_rows.append(
                (
                    s.review_key,
                    s.sentence_idx,
                    s.place_id,
                    s.sentence_text,
                    s.char_start,
                    s.char_end,
                    s.text_hash,
                )
            )

    with _connect_from_env(_PROJECT_ROOT / ".env") as conn:
        with conn.cursor() as cur:
            if args.seed_parents and reviews:
                place_ids = {r["place_id"] for r in reviews}
                places_path = args.csv_dir / "restaurants.csv"
                with places_path.open(encoding="utf-8-sig", newline="") as f:
                    place_rows = [
                        (row["place_id"], row["place_name"])
                        for row in csv.DictReader(f)
                        if row["place_id"] in place_ids
                    ]
                cur.executemany(
                    "INSERT INTO naver.restaurants (place_id, place_name) VALUES (%s, %s) ON CONFLICT (place_id) DO NOTHING;",
                    place_rows,
                )
                review_parent_rows = [
                    (r["review_key"], r["place_id"], r.get("place_name"), r.get("review_text"))
                    for r in reviews
                ]
                cur.executemany(
                    """
                    INSERT INTO naver.reviews (review_key, place_id, place_name, review_text)
                    VALUES (%s, %s, %s, %s)
                    ON CONFLICT (review_key) DO NOTHING;
                    """,
                    review_parent_rows,
                )

            cur.executemany(
                """
                INSERT INTO naver.review_sentences
                    (review_key, sentence_idx, place_id, sentence_text, char_start, char_end, text_hash)
                VALUES (%s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (review_key, sentence_idx) DO NOTHING;
                """,
                sentence_rows,
            )
            cur.execute("SELECT COUNT(*) FROM naver.review_sentences;")
            total_in_db = cur.fetchone()[0]
        conn.commit()

    print(
        f"처리 완료: 리뷰 {len(reviews)}건 -> 문장 {len(sentence_rows)}건 분리 "
        f"(현재 DB naver.review_sentences 총 {total_in_db}건)"
    )


if __name__ == "__main__":
    main()
