
# ==================================================
# 포토리뷰 비율 분석 및 RDB 적재 파이프라인
# 담당: 민경
#
# 1. PostgreSQL 원본 데이터 조회
# 2. 음식점별 사진 리뷰 비율 집계
# 3. CSV 파일 저장
# 4. CSV 데이터 검증
# 5. RDB 테이블 생성
# 6. CSV 데이터 RDB 적재
# 7. 적재 결과 검증
# ==================================================

import os
from pathlib import Path
from decimal import Decimal, ROUND_HALF_UP, InvalidOperation

import pandas as pd
import psycopg2
from psycopg2.extras import execute_values
from dotenv import load_dotenv


# ==================================================
# 1. 환경변수 및 경로 설정
# ==================================================

# 프로젝트 루트 경로
PROJECT_ROOT = Path(__file__).resolve().parents[2]

# CSV 파일 경로
CSV_PATH = (
    PROJECT_ROOT
    / "data"
    / "csv"
    / "photo_review_rate.csv"
)

# 환경변수 불러오기
load_dotenv(PROJECT_ROOT / ".env")

DATABASE_URL = os.getenv("DATABASE_URL")

if not DATABASE_URL:
    raise ValueError(
        "DATABASE_URL을 .env 파일에서 찾을 수 없습니다."
    )

# SQLAlchemy 연결 주소를 psycopg2 형식으로 변환
DATABASE_URL = DATABASE_URL.replace(
    "postgresql+psycopg://",
    "postgresql://"
).replace(
    "postgresql+psycopg2://",
    "postgresql://"
)


# ==================================================
# 2. 음식점별 사진 리뷰 집계 SQL
# ==================================================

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


# ==================================================
# 3. RDB 테이블 생성 SQL
# ==================================================

CREATE_TABLE_SQL = """
CREATE SCHEMA IF NOT EXISTS naver;

CREATE TABLE IF NOT EXISTS naver.photo_review_rates (

    place_id TEXT PRIMARY KEY,

    place_name TEXT NOT NULL,

    total_review_count BIGINT NOT NULL,

    photo_review_count BIGINT NOT NULL,

    photo_review_rate NUMERIC(5, 1),

    CONSTRAINT chk_photo_review_counts
    CHECK (
        total_review_count >= 0
        AND photo_review_count >= 0
        AND photo_review_count <= total_review_count
    ),

    CONSTRAINT chk_photo_review_rate
    CHECK (
        (
            total_review_count = 0
            AND photo_review_rate IS NULL
        )
        OR
        (
            total_review_count > 0
            AND photo_review_rate IS NOT NULL
            AND photo_review_rate BETWEEN 0 AND 100
            AND photo_review_rate =
                ROUND(
                    photo_review_count::NUMERIC
                    / NULLIF(total_review_count, 0) * 100,
                    1
                )
        )
    )

);
"""


# ==================================================
# 4. RDB INSERT SQL
# ==================================================

INSERT_SQL = """
INSERT INTO naver.photo_review_rates (
    place_id,
    place_name,
    total_review_count,
    photo_review_count,
    photo_review_rate
)
VALUES %s;
"""


# ==================================================
# 5. PostgreSQL 데이터 조회
# ==================================================

def fetch_data(conn):

    with conn.cursor() as cursor:

        cursor.execute(QUERY)

        # 조회 결과
        rows = cursor.fetchall()

        # 컬럼명 추출
        columns = [
            description[0]
            for description in cursor.description
        ]

    df = pd.DataFrame(rows, columns=columns)

    if df.empty:
        raise ValueError("SQL 조회 결과가 없습니다.")

    print(
        f"사진 리뷰 집계 완료: {len(df):,}개 음식점"
    )

    return df


# ==================================================
# 6. CSV 파일 저장
# ==================================================

def save_csv(df):

    # CSV 저장 폴더 생성
    CSV_PATH.parent.mkdir(
        parents=True,
        exist_ok=True
    )

    # CSV 저장
    df.to_csv(
        CSV_PATH,
        index=False,
        encoding="utf-8-sig"
    )

    print(f"CSV 저장 완료: {CSV_PATH}")


# ==================================================
# 7. 정수형 데이터 검증 함수
# ==================================================

def parse_integer(value, column_name, row_number):

    if pd.isna(value):
        raise ValueError(
            f"CSV {row_number}행: {column_name} 값이 비어 있습니다."
        )

    try:
        number = Decimal(str(value).strip())

    except InvalidOperation:
        raise ValueError(
            f"CSV {row_number}행: {column_name}이 숫자가 아닙니다."
        )

    if not number.is_finite():
        raise ValueError(
            f"CSV {row_number}행: {column_name} 값이 유효하지 않습니다."
        )

    if number < 0 or number != number.to_integral_value():
        raise ValueError(
            f"CSV {row_number}행: {column_name}은 0 이상의 정수여야 합니다."
        )

    # PostgreSQL BIGINT 최대값 확인
    if number > Decimal("9223372036854775807"):
        raise ValueError(
            f"CSV {row_number}행: {column_name}이 BIGINT 범위를 초과합니다."
        )

    return int(number)


# ==================================================
# 8. CSV 데이터 불러오기 및 검증
# ==================================================

def load_csv():

    if not CSV_PATH.exists():
        raise FileNotFoundError(
            f"CSV 파일을 찾을 수 없습니다: {CSV_PATH}"
        )

    # 문자열 형태로 읽어 place_id의 앞자리 및 정밀도 보존
    df = pd.read_csv(
        CSV_PATH,
        encoding="utf-8-sig",
        dtype={
            "place_id": "string",
            "place_name": "string",
            "total_review_count": "string",
            "photo_review_count": "string",
            "photo_review_rate": "string"
        }
    )

    # 컬럼명 공백 제거
    df.columns = df.columns.str.strip()

    required_columns = [
        "place_id",
        "place_name",
        "total_review_count",
        "photo_review_count",
        "photo_review_rate"
    ]

    missing_columns = (
        set(required_columns) - set(df.columns)
    )

    if missing_columns:
        raise ValueError(
            f"CSV 필수 컬럼 누락: {missing_columns}"
        )

    # 필요한 컬럼만 사용
    df = df[required_columns].copy()

    if df.empty:
        raise ValueError(
            "CSV 파일에 데이터가 없습니다."
        )

    # --------------------------------------------------
    # 8-1. 문자열 데이터 검증
    # --------------------------------------------------

    df["place_id"] = df["place_id"].str.strip()
    df["place_name"] = df["place_name"].str.strip()

    if (
        df["place_id"].isna().any()
        or (df["place_id"] == "").any()
    ):
        raise ValueError(
            "place_id에 빈 값이 존재합니다."
        )

    if (
        df["place_name"].isna().any()
        or (df["place_name"] == "").any()
    ):
        raise ValueError(
            "place_name에 빈 값이 존재합니다."
        )

    # 중복 음식점 확인
    if df["place_id"].duplicated().any():

        duplicates = (
            df.loc[
                df["place_id"].duplicated(keep=False),
                "place_id"
            ]
            .tolist()
        )

        raise ValueError(
            f"중복된 place_id가 존재합니다: {duplicates[:10]}"
        )

    # --------------------------------------------------
    # 8-2. 리뷰 수 검증
    # --------------------------------------------------

    count_columns = [
        "total_review_count",
        "photo_review_count"
    ]

    for column in count_columns:

        df[column] = [
            parse_integer(value, column, index + 2)
            for index, value in enumerate(df[column])
        ]

        df[column] = df[column].astype("int64")

    # 사진 리뷰 수가 전체 리뷰 수보다 큰지 확인
    invalid_counts = (
        df["photo_review_count"]
        > df["total_review_count"]
    )

    if invalid_counts.any():

        invalid_ids = df.loc[
            invalid_counts,
            "place_id"
        ].tolist()

        raise ValueError(
            f"사진 리뷰 수가 전체 리뷰 수보다 큰 음식점: {invalid_ids[:10]}"
        )

    # --------------------------------------------------
    # 8-3. 사진 리뷰 비율 검증
    # --------------------------------------------------

    rate_values = []

    for index, value in enumerate(
        df["photo_review_rate"],
        start=2
    ):

        # 빈 값은 None 처리
        if pd.isna(value) or str(value).strip() == "":
            rate_values.append(None)
            continue

        try:
            rate = Decimal(str(value).strip())

        except InvalidOperation:
            raise ValueError(
                f"CSV {index}행: 사진 리뷰 비율이 숫자가 아닙니다."
            )

        if not rate.is_finite():
            raise ValueError(
                f"CSV {index}행: 사진 리뷰 비율이 유효하지 않습니다."
            )

        if rate < 0 or rate > 100:
            raise ValueError(
                f"CSV {index}행: 사진 리뷰 비율은 0~100 사이여야 합니다."
            )

        # 소수점 한 자리까지 확인
        rounded_rate = rate.quantize(
            Decimal("0.1"),
            rounding=ROUND_HALF_UP
        )

        if rate != rounded_rate:
            raise ValueError(
                f"CSV {index}행: 사진 리뷰 비율은 소수점 한 자리여야 합니다."
            )

        rate_values.append(rate)

    # Decimal 객체 유지
    df["photo_review_rate"] = pd.Series(
        rate_values,
        dtype="object"
    )

    # --------------------------------------------------
    # 8-4. 리뷰 수와 사진 리뷰 비율 일치 여부 확인
    # --------------------------------------------------

    for row in df.itertuples(index=False):

        place_id = row.place_id

        total_count = int(row.total_review_count)

        photo_count = int(row.photo_review_count)

        actual_rate = row.photo_review_rate

        # 리뷰가 없는 음식점
        if total_count == 0:

            if photo_count != 0 or actual_rate is not None:

                raise ValueError(
                    f"리뷰가 없는 음식점의 데이터 오류: "
                    f"place_id={place_id}"
                )

            continue

        # 리뷰가 존재하는데 비율이 NULL인 경우
        if actual_rate is None:

            raise ValueError(
                f"사진 리뷰 비율 누락: place_id={place_id}"
            )

        # PostgreSQL ROUND()와 동일한 반올림
        expected_rate = (
            Decimal(photo_count)
            * Decimal("100")
            / Decimal(total_count)
        ).quantize(
            Decimal("0.1"),
            rounding=ROUND_HALF_UP
        )

        # 비율 비교
        if expected_rate != actual_rate:

            raise ValueError(
                f"사진 리뷰 비율 불일치: "
                f"place_id={place_id}, "
                f"전체 리뷰={total_count}, "
                f"사진 리뷰={photo_count}, "
                f"기대값={expected_rate}, "
                f"실제값={actual_rate}"
            )

    print(
        f"CSV 데이터 검증 완료: {len(df):,}건"
    )

    return df


# ==================================================
# 9. CSV 데이터를 RDB에 적재
# ==================================================

def insert_data(conn, df):

    records = []

    for row in df.itertuples(index=False):

        # Decimal 유지 및 NULL 처리
        rate = (
            None
            if row.photo_review_rate is None
            else row.photo_review_rate
        )

        records.append((
            str(row.place_id),
            str(row.place_name),
            int(row.total_review_count),
            int(row.photo_review_count),
            rate
        ))

    try:

        # 하나의 트랜잭션으로 처리
        with conn:

            with conn.cursor() as cursor:

                # 테이블 생성
                cursor.execute(CREATE_TABLE_SQL)

                # 기존 데이터 전체 삭제
                cursor.execute("""
                    TRUNCATE TABLE naver.photo_review_rates;
                """)

                # CSV 데이터 일괄 INSERT
                execute_values(
                    cursor,
                    INSERT_SQL,
                    records,
                    page_size=1000
                )

        print(
            f"RDB 적재 완료: {len(records):,}건"
        )

    except Exception:
        conn.rollback()
        raise


# ==================================================
# 10. RDB 적재 결과 검증
# ==================================================

def verify_data(conn, expected_count):

    with conn.cursor() as cursor:

        cursor.execute("""
            SELECT
                COUNT(*),
                COUNT(DISTINCT place_id)
            FROM naver.photo_review_rates;
        """)

        total_count, distinct_count = cursor.fetchone()

    print(
        f"RDB 전체 데이터: {total_count:,}건"
    )

    print(
        f"RDB 고유 음식점: {distinct_count:,}개"
    )

    if total_count != expected_count:

        raise ValueError(
            f"적재 건수 불일치: "
            f"CSV={expected_count}, RDB={total_count}"
        )

    if distinct_count != expected_count:

        raise ValueError(
            "RDB에 중복된 음식점 ID가 존재합니다."
        )

    print("RDB 데이터 검증 완료!")


# ==================================================
# 11. 전체 파이프라인 실행
# ==================================================

def main():

    conn = None

    try:

        print(
            "\n===== 포토리뷰 분석 파이프라인 시작 ====="
        )

        # --------------------------------------------------
        # STEP 1. DB 연결
        # --------------------------------------------------

        conn = psycopg2.connect(DATABASE_URL)

        print("\n[1] DB 연결 성공!")

        # --------------------------------------------------
        # STEP 2. 원본 데이터 조회 및 집계
        # --------------------------------------------------

        df = fetch_data(conn)

        # SELECT 트랜잭션 종료
        conn.commit()

        print(
            f"[2] 사진 리뷰 집계 완료: {len(df):,}개 음식점"
        )

        # --------------------------------------------------
        # STEP 3. CSV 저장
        # --------------------------------------------------

        save_csv(df)

        print("[3] CSV 저장 완료")

        # --------------------------------------------------
        # STEP 4. CSV 다시 읽기 및 검증
        # --------------------------------------------------

        load_df = load_csv()

        print("[4] CSV 데이터 검증 완료")

        # --------------------------------------------------
        # STEP 5. RDB 테이블 생성 및 적재
        # --------------------------------------------------

        insert_data(conn, load_df)

        print("[5] RDB 적재 완료")

        # --------------------------------------------------
        # STEP 6. 적재 결과 확인
        # --------------------------------------------------

        verify_data(
            conn,
            len(load_df)
        )

        print("[6] RDB 최종 검증 완료")

        print(
            "\n===== 포토리뷰 분석 파이프라인 완료 ====="
        )

    except Exception as e:

        if conn:
            conn.rollback()

        print(
            f"\n오류 발생: {e}"
        )

        raise

    finally:

        if conn:
            conn.close()

            print(
                "DB 연결 종료"
            )


# ==================================================
# 12. 프로그램 실행
# ==================================================

if __name__ == "__main__":

    main()
