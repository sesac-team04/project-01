# 신촌 한 끼 ERD 초안

완성본 기준으로 필요한 `naver` 스키마 테이블을 정리한 팀 검토용 초안이다. 이미 있는 테이블은 [data/sql](../data/sql/)의 DDL을 그대로 옮겼고, 새 테이블은 Linear 이슈 YIJ-38~41에서 정한 기능을 기준으로 제안한다. 새 테이블은 공용 DB에 만들기 전에 팀이 합의한다. 각 테이블이 어느 화면에 쓰이는지는 [API 명세](api-spec.md)를 따른다.

## 전체 구조

```mermaid
erDiagram
    restaurants ||--o{ menus : "판매"
    restaurants ||--o{ reviews : "받음"
    reviews ||--o{ review_sentences : "문장 분리"
    review_sentences ||--o| review_sentence_embeddings : "임베딩"
    reviews ||--o| review_sentiment : "감성"
    reviews ||--o{ review_keywords : "키워드"
    restaurants ||--o{ place_keywords : "칭찬·불만 상위"
    restaurants ||--o{ place_monthly_stats : "월별 리뷰·감성"
    restaurants ||--o{ place_monthly_keywords : "월별 키워드"
    restaurants ||--o| place_trust : "신뢰도"
    restaurants ||--o| place_insights : "AI 한 줄·최근 변화"

    restaurants {
        text place_id PK
        text place_name
        text road_address
        text category_name
        int menu_count
        int collected_review_count
        int photo_review_count
        numeric photo_review_rate
    }
    menus {
        bigserial menu_id PK
        text place_id FK
        text menu_name
        text price_raw
        int price
    }
    reviews {
        text review_key PK
        text place_id FK
        text review_text
        bool has_photo
        text visit_date_raw
        date visit_date
    }
    review_sentences {
        text review_key PK, FK
        int sentence_idx PK
        text place_id FK
        text sentence_text
        int char_start
        int char_end
        text text_hash
    }
    review_sentence_embeddings {
        text review_key PK, FK
        int sentence_idx PK, FK
        text place_id FK
        text model_name
        vector embedding
    }
    review_sentiment {
        text review_key PK, FK
        text label
        real score
        text model
    }
    review_keywords {
        text review_key PK, FK
        text keyword PK
    }
    place_keywords {
        text place_id PK, FK
        text polarity PK
        text keyword PK
        int count
        int rank
    }
    place_monthly_stats {
        text place_id PK, FK
        text month PK
        int review_count
        int photo_review_count
        int positive_count
        int neutral_count
        int negative_count
    }
    place_monthly_keywords {
        text place_id PK, FK
        text month PK
        text keyword PK
        text polarity PK
        int count
    }
    place_trust {
        text place_id PK, FK
        text status
        text_array caution
        jsonb detail
        timestamptz analyzed_at
    }
    place_insights {
        text place_id PK, FK
        jsonb one_liner
        jsonb recent_change
        text model
        timestamptz analyzed_at
    }
```

`restaurants`, `menus`, `reviews`는 화면에 쓰는 주요 컬럼만 그렸다. 전체 컬럼은 [01_create_naver_schema.sql](../data/sql/01_create_naver_schema.sql)에 있다.

`restaurants.photo_review_count`, `photo_review_rate`(0~100, %)는 `reviews.has_photo`로 계산한 매장별 사진 리뷰 수·비율이다. [08_add_restaurant_photo_columns.sql](../data/sql/08_add_restaurant_photo_columns.sql)로 추가하고 채우며, 리뷰가 없는 매장은 `NULL`이다. 이전에 쓰던 `naver.photo_review_rates` 테이블을 대신한다.

## 테이블 목록

| 테이블 | 상태 | 담당 | 쓰는 곳 |
| --- | --- | --- | --- |
| `restaurants` | 있음 (01) | 공통 | 매장 기본 정보, 검색 후보 |
| `menus` | 있음 (01, 가격은 03) | 공통 | SQL 1차 필터, 이렇게 주문하세요 |
| `reviews` | 있음 (01, 방문일은 03) | 공통 | 모든 분석의 원본 |
| `review_sentences` | 있음 (04) | 검색 (YIJ-38) | 문장 단위 검색, 근거 하이라이트 위치 |
| `review_sentence_embeddings` | 있음 (05) | 검색 (YIJ-38) | 의미 검색 (pgvector HNSW) |
| `review_sentiment` | 새로 만듦 | 감성 분석 (YIJ-39) | 감성 비율, 워드클라우드, 월별 집계 |
| `review_keywords` | 새로 만듦 | 공통 전처리 (YIJ-39·41) | 칭찬·불만 키워드, 워드클라우드, 월별 키워드 |
| `place_keywords` | 새로 만듦 | 감성 분석 (YIJ-39) | 많이 칭찬한 것 / 아쉬워한 것 |
| `place_monthly_stats` | 새로 만듦 | 공통 베이스 (YIJ-40·41) | 사진 비율, 날짜 몰림, 평판 하락 후 급증, 월별 그래프 |
| `place_monthly_keywords` | 새로 만듦 | 공통 베이스 (YIJ-40·41) | 최근 달라진 점, 평판 하락 후 급증 |
| `place_trust` | 새로 만듦 | 신뢰도 (YIJ-40) | 리뷰 믿어도 될까? |
| `place_insights` | 새로 만듦 | 리뷰 분석 (YIJ-41) | AI 한 줄, 최근 달라진 점 문구 |

질문에 따라 달라지는 값(검색 추천 이유, 질문 키워드 언급 수, 이렇게 주문하세요)은 저장하지 않고 요청마다 만든다.

## 새 테이블 DDL 초안

```sql
SET search_path TO naver;

-- 리뷰 감성: 감성 모델로 리뷰 단위 분류 (YIJ-39)
CREATE TABLE IF NOT EXISTS review_sentiment (
    review_key text PRIMARY KEY REFERENCES reviews (review_key) ON DELETE CASCADE,
    label      text NOT NULL CHECK (label IN ('positive', 'neutral', 'negative')),
    score      real NOT NULL,                -- 모델 확신도
    model      text NOT NULL,                -- 분류에 쓴 모델 이름
    created_at timestamptz NOT NULL DEFAULT now()
);

-- 리뷰 키워드: kiwipiepy로 한 번만 뽑아 감성 키워드와 워드클라우드가 같이 쓴다 (YIJ-39·41)
CREATE TABLE IF NOT EXISTS review_keywords (
    review_key text NOT NULL REFERENCES reviews (review_key) ON DELETE CASCADE,
    keyword    text NOT NULL,                -- 불용어 제거, 동의어 합친 뒤 단어
    PRIMARY KEY (review_key, keyword)
);
CREATE INDEX IF NOT EXISTS review_keywords_keyword_idx ON review_keywords (keyword);

-- 매장별 칭찬·불만 상위 키워드 (YIJ-39)
CREATE TABLE IF NOT EXISTS place_keywords (
    place_id text NOT NULL REFERENCES restaurants (place_id) ON DELETE CASCADE,
    polarity text NOT NULL CHECK (polarity IN ('positive', 'negative')),
    keyword  text NOT NULL,
    count    integer NOT NULL,               -- 언급한 리뷰 수
    rank     integer NOT NULL,               -- 1~6
    PRIMARY KEY (place_id, polarity, keyword)
);

-- 월별 리뷰 수·사진 수·감성 (YIJ-40·41 공통 베이스)
CREATE TABLE IF NOT EXISTS place_monthly_stats (
    place_id           text NOT NULL REFERENCES restaurants (place_id) ON DELETE CASCADE,
    month              text NOT NULL,        -- 'YYYY-MM', visit_date 기준
    review_count       integer NOT NULL,
    photo_review_count integer NOT NULL,
    positive_count     integer NOT NULL,
    neutral_count      integer NOT NULL,
    negative_count     integer NOT NULL,
    PRIMARY KEY (place_id, month)
);

-- 월별 키워드 × 감성 (YIJ-40·41 공통 베이스)
CREATE TABLE IF NOT EXISTS place_monthly_keywords (
    place_id text NOT NULL REFERENCES restaurants (place_id) ON DELETE CASCADE,
    month    text NOT NULL,
    keyword  text NOT NULL,
    polarity text NOT NULL CHECK (polarity IN ('positive', 'negative')),
    count    integer NOT NULL,
    PRIMARY KEY (place_id, month, keyword, polarity)
);

-- 매장 신뢰도 (YIJ-40)
CREATE TABLE IF NOT EXISTS place_trust (
    place_id    text PRIMARY KEY REFERENCES restaurants (place_id) ON DELETE CASCADE,
    status      text NOT NULL CHECK (status IN ('normal', 'caution', 'insufficient_data')),
    caution     text[] NOT NULL DEFAULT '{}', -- 걸린 신호 type 목록
    detail      jsonb NOT NULL,               -- API trust.signals, 근거 리뷰 키
    analyzed_at timestamptz NOT NULL DEFAULT now()
);

-- AI 한 줄·최근 달라진 점 (YIJ-41)
CREATE TABLE IF NOT EXISTS place_insights (
    place_id      text PRIMARY KEY REFERENCES restaurants (place_id) ON DELETE CASCADE,
    one_liner     jsonb,                      -- API one_liner 형식, 없으면 NULL
    recent_change jsonb,                      -- API recent_change 형식
    model         text NOT NULL,              -- 문장을 쓴 LLM 이름
    analyzed_at   timestamptz NOT NULL DEFAULT now()
);
```

## 설계 메모

- **키 형식**: 모든 새 테이블은 기존 DB 키(`place_id`, `review_key`, 문자열)를 그대로 참조한다. 이슈 예시 스키마의 `restaurant_id BIGINT`, `review_id BIGINT`는 이 키로 바꾼다.
- **방문일 없는 리뷰**: 월별 집계 두 테이블은 `visit_date`가 있는 리뷰만 센다.
- **워드클라우드**: 따로 저장하지 않고 `review_keywords`와 `review_sentiment`를 조인해 센다. 대시보드가 느리면 매장 단위 집계 테이블을 추가한다.
- **JSONB 컬럼**: `place_trust.detail`, `place_insights`의 두 컬럼은 신호와 문구 구조가 아직 바뀔 수 있어 API 응답 모양 그대로 저장한다. 구조가 굳으면 컬럼으로 나눈다.
- **리뷰 단위 임베딩**: YIJ-38에서 리뷰 단위와 문장 단위 임베딩을 비교하기로 했다. 리뷰 단위를 쓰기로 하면 `review_sentence_embeddings`와 같은 구조로 `review_embeddings`(`review_key` 기준)를 추가한다.

## 팀이 정할 것

1. 공통 베이스(`review_keywords`, `place_monthly_stats`, `place_monthly_keywords`)를 누가 만들지 정한다.
2. 새 테이블 DDL을 `data/sql/06_...` 이후 번호로 둘지, `migrations/`(Alembic)로 관리할지 정한다.
