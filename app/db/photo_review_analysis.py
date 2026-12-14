#포토리뷰 몇% 인가? -민경


import os
import psycopg2
import pandas as pd
from dotenv import load_dotenv

# 환경변수 불러오기
load_dotenv()

DATABASE_URL = os.getenv("DATABASE_URL")

if not DATABASE_URL:
    raise ValueError("DATABASE_URL을 .env 파일에서 찾을 수 없습니다.")

# SQLAlchemy 연결 주소를 psycopg2 형식으로 변환
DATABASE_URL = DATABASE_URL.replace(
    "postgresql+psycopg://",
    "postgresql://"
).replace(
    "postgresql+psycopg2://",
    "postgresql://"
)

# 음식점별 사진 리뷰 집계 SQL
QUERY = """
WITH photo_stats AS (
    SELECT
        place_id,
        COUNT(*) AS total_review_count,
        COUNT(*) FILTER (
            WHERE has_photo = TRUE
        ) AS photo_review_count
    FROM naver.reviews
    WHERE place_id IS NOT NULL
    GROUP BY place_id
)

SELECT
    r.place_id,
    r.place_name,
    COALESCE(p.total_review_count, 0) AS total_review_count,
    COALESCE(p.photo_review_count, 0) AS photo_review_count,
    ROUND(
        p.photo_review_count::NUMERIC
        / NULLIF(p.total_review_count, 0) * 100,
        1
    ) AS photo_review_rate

FROM naver.restaurants r

LEFT JOIN photo_stats p
    ON r.place_id = p.place_id

ORDER BY photo_review_rate DESC NULLS LAST;
"""

conn = None

try:
    # DB 연결
    conn = psycopg2.connect(DATABASE_URL)

    print("DB 연결 성공!")

    # SQL 실행 및 결과 가져오기
    df = pd.read_sql_query(QUERY, conn)

    # 결과 확인
    print("\n[음식점별 사진 리뷰 비율]")
    print(df.head(10).to_string(index=False))

    print(f"\n전체 음식점 수: {len(df):,}개")
    print(f"사진 리뷰 집계 완료")

    # CSV 저장
    output_dir = "data/csv"
    os.makedirs(output_dir, exist_ok=True)

    output_path = os.path.join(
        output_dir,
        "photo_review_rate.csv"
    )

    df.to_csv(
        output_path,
        index=False,
        encoding="utf-8-sig"
    )

    print(f"\nCSV 저장 완료: {output_path}")

except Exception as e:
    print("오류 발생:", e)

finally:
    if conn:
        conn.close()
        print("\nDB 연결 종료")
