# 신촌 한 끼 API 명세 초안

서대문캠퍼스 주변에서 식당을 찾는 사용자가 자연어로 검색하면, 첫 버전은 1위 매장 한 곳의 리뷰 분석 대시보드를 보여준다. 검색 API가 추천 매장의 ID를 반환하면 화면이 그 ID로 대시보드를 조회한다. 대시보드에는 매장별 리뷰 분석과 유사한 내용을 걸러 고른 리뷰가 들어간다. 아래 응답 형식은 최종 화면 구성을 기준으로 한 팀 검토용 제안이다.

| 메서드 | 경로 | 용도 |
| --- | --- | --- |
| `POST` | `/api/v1/search` | 검색어를 받아 1위 추천 매장의 ID를 반환 |
| `GET` | `/api/v1/places/{place_id}/dashboard` | 미리 분석한 매장 리포트와 화면에 펼쳐 볼 리뷰 최대 20건을 반환 |
| `GET` | `/health` | DB와 검색 모델이 요청을 처리할 준비가 됐는지 확인 |

요청 본문이 있는 경우 `Content-Type: application/json`을 사용한다. 모든 API 응답은 JSON이며 `X-Request-ID` 응답 헤더로 로그와 연결한다. `place_id`와 `review_key`는 문자열, 가격은 원 단위 정수, 거리는 서대문캠퍼스 기준 미터 단위 정수다. 아래 식당명과 값은 명세 설명용 예시다.

## 검색 `POST /api/v1/search`

### 요청

`query`는 필수 문자열이다. 앞뒤 공백을 제거한 뒤 1~200자를 허용한다.

```json
{
  "query": "혼밥하기 편하고 조용한 식당"
}
```

### 응답 `200 OK`

| 필드 | 타입 | 의미 |
| --- | --- | --- |
| `results` | `object[]` | 추천 매장 목록. 첫 버전에서는 최대 1건이며, 결과가 없으면 `[]` |
| `results[].place_id` | `string` | 추천 매장 ID. 화면이 매장 대시보드를 조회할 때 사용 |

추천 결과가 있는 경우

```json
{
  "results": [
    { "place_id": "100001" }
  ]
}
```

추천 결과가 없는 경우

```json
{
  "results": []
}
```

## 매장 대시보드 `GET /api/v1/places/{place_id}/dashboard`

경로의 `place_id`에는 검색 응답의 `results[]`에 담긴 `place_id`를 전달한다. 매장 정보와 미리 집계한 리뷰 분석을 조회한다. 매장이 있으면 분석 데이터가 일부 비어 있어도 `200 OK`로 응답한다. 등록된 매장을 찾을 수 없는 경우에는 `404`와 `place_not_found`를 반환한다.

### 화면별 응답 필드

필드 이름의 `[]`는 배열 원소 한 건을 가리킨다. `null` 허용 여부와 날짜·비율의 형식은 각 설명에 적었다.

| 화면에서 보여주는 것 | 필요한 필드 | 각 설명 |
| --- | --- | --- |
| 매장 기본 정보 | `place.place_id` | `string`. 검색 결과와 대시보드가 같은 매장을 가리키는지 확인하는 ID |
| 매장 기본 정보 | `place.name` | `string`. 화면 상단에 표시할 매장명 |
| 매장 기본 정보 | `place.category` | `string` 또는 `null`. 매장 업종 |
| 매장 기본 정보 | `place.address` | `string` 또는 `null`. 매장 주소 |
| 매장 기본 정보 | `place.distance_m` | `integer` 또는 `null`. 서대문캠퍼스 기준 거리(m) |
| AI 한 줄 | `one_liner.text` | `string`. 미리 작성한 매장 소개 한 문장. 저장된 요약이 없으면 `one_liner`는 `null` |
| AI 한 줄 | `one_liner.evidence_review_keys` | `string[]`. 한 줄 요약을 뒷받침하는 리뷰 ID 목록 |
| 리뷰 요약 숫자 | `review_count` | 0 이상의 `integer`. 수집한 리뷰 수 |
| 리뷰 요약 숫자 | `review_count_label` | 선택 `string`. 수집 상한을 표기할 때 `500개 이상`처럼 표시한다. 필드가 없으면 화면에서 `review_count`를 표시한다 |
| 리뷰 요약 숫자 | `photo_ratio` | `number` 또는 `null`. 수집 리뷰 중 사진 첨부 리뷰 비율. `0`~`1` 범위 |
| 최근 달라진 점 | `recent_change.status` | `string`. 변화 감지(`detected`), 뚜렷한 변화 없음(`none`), 판단할 자료 부족(`insufficient_data`) |
| 최근 달라진 점 | `recent_change.headline`, `recent_change.detail` | 각각 `string` 또는 `null`. 변화 카드의 제목과 설명 |
| 최근 달라진 점 | `recent_change.comparison.topic`, `recent_change.comparison.polarity` | 각각 `string`. 비교하는 주제와 칭찬(`positive`)·불만(`negative`) 구분 |
| 최근 달라진 점 | `recent_change.comparison.older`, `recent_change.comparison.recent` | 각각 `object`. 기간 표시명 `period_label`은 `string`, 전체 리뷰 수 `review_count`와 주제 언급 수 `mention_count`는 `integer` |
| 최근 달라진 점 | `recent_change.evidence_review_keys` | `string[]`. 변화를 뒷받침하는 리뷰 ID 목록 |
| 리뷰에서 많이 말한 것 | `word_cloud[].word` | `string`. 워드클라우드에 표시할 단어 |
| 리뷰에서 많이 말한 것 | `word_cloud[].mention_count` | `integer`. 해당 단어를 언급한 리뷰 수. 글자 크기에 사용 |
| 리뷰에서 많이 말한 것 | `word_cloud[].positive_count`, `word_cloud[].negative_count` | 각각 `integer`. 단어별 칭찬·불만 건수. 글자 색과 단어를 눌렀을 때 표시할 숫자에 사용 |
| 리뷰에서 많이 말한 것 | `word_cloud[].positive_review_key`, `word_cloud[].negative_review_key` | 각각 `string` 또는 `null`. 단어별 대표 칭찬·불만 리뷰 ID |
| 감성 분석 | `sentiment.positive_count`, `sentiment.neutral_count`, `sentiment.negative_count` | 각각 `integer`. 본문이 있는 리뷰 중 긍정·중립·부정으로 분류된 건수 |
| 감성 분석 | `sentiment.praise[].label`, `sentiment.praise[].count` | `label`은 `string`으로 많이 칭찬한 주제, `count`는 `integer`로 언급 수 |
| 감성 분석 | `sentiment.complaints[].label`, `sentiment.complaints[].count` | `label`은 `string`으로 많이 아쉬워한 주제, `count`는 `integer`로 언급 수 |
| 리뷰 믿어도 될까? | `trust.status` | `string`. 신뢰도 배지 상태. `normal`, `caution`, `insufficient_data` |
| 리뷰 믿어도 될까? | `trust.signals[].type` | `string`. 이벤트·협찬(`review_event`), 높은 사진 비율(`high_photo_ratio`), 날짜 몰림(`review_date_spike`), 유사 문장(`similar_review_text`) |
| 리뷰 믿어도 될까? | `trust.signals[].warning` | `boolean`. 해당 신호를 주의 항목으로 강조할지 나타냄 |
| 리뷰 믿어도 될까? | `trust.signals[].count`, `trust.signals[].ratio` | 건수 `count`는 `integer` 또는 `null`, 비율 `ratio`는 `0`~`1` 범위의 `number` 또는 `null` |
| 리뷰 믿어도 될까? | `trust.signals[].detail`, `trust.signals[].evidence_review_keys` | `detail`은 신호 설명 `string`, `evidence_review_keys`는 근거 리뷰 ID를 담은 `string[]` |
| 리뷰 믿어도 될까? | `trust.monthly_review_counts[]` | 월별 그래프의 각 원소는 `object`. `month`는 `YYYY-MM` 형식의 `string`, `count`는 `integer`, 강조 여부 `warning`은 `boolean` |
| 근거 리뷰 팝업 | `evidence_reviews[].review_key` | `string`. 카드에서 인용한 ID와 팝업에 표시할 리뷰를 연결하는 값 |
| 근거 리뷰 팝업 | `evidence_reviews[].excerpt`, `evidence_reviews[].visit_date` | 원문 발췌 `excerpt`는 `string`, 방문 날짜 `visit_date`는 `YYYY-MM-DD` 형식의 `string` 또는 `null` |
| 근거 리뷰 팝업 | `evidence_reviews[].highlight` | `object` 또는 `null`. 발췌에서 강조할 시작 위치 `start`와 끝 위치 `end`는 각각 `integer` |
| 리뷰 N개 보기 | `reviews` | `object[]`. 본문 리뷰에서 유사한 내용을 걸러 고른 목록. 최대 20건 |
| 리뷰 N개 보기 | `reviews[].review_key`, `reviews[].text`, `reviews[].visit_date` | 리뷰 ID와 본문은 `string`, 방문 날짜는 `YYYY-MM-DD` 형식의 `string` 또는 `null` |

### 응답 예시

```json
{
  "place": {
    "place_id": "100001",
    "name": "예시 식당",
    "category": "한식",
    "address": "서울 서대문구 예시로 12",
    "distance_m": 420
  },
  "one_liner": {
    "text": "좌석 간격이 넉넉하고 조용했다는 이야기가 있어요.",
    "evidence_review_keys": ["example-review-04"]
  },
  "review_count": 24,
  "review_count_label": "24개",
  "photo_ratio": 0.25,
  "recent_change": {
    "status": "none",
    "headline": "뚜렷하게 달라진 점은 없어요.",
    "detail": null,
    "comparison": null,
    "evidence_review_keys": []
  },
  "word_cloud": [
    {
      "word": "조용함",
      "mention_count": 6,
      "positive_count": 5,
      "negative_count": 1,
      "positive_review_key": "example-review-04",
      "negative_review_key": null
    }
  ],
  "sentiment": {
    "positive_count": 14,
    "neutral_count": 4,
    "negative_count": 2,
    "praise": [{ "label": "조용한 분위기", "count": 5 }],
    "complaints": [{ "label": "점심시간 대기", "count": 2 }]
  },
  "trust": {
    "status": "caution",
    "signals": [
      {
        "type": "similar_review_text",
        "warning": true,
        "count": 2,
        "ratio": null,
        "detail": "표현이 거의 같은 리뷰가 있어요.",
        "evidence_review_keys": ["example-review-03", "example-review-04"]
      }
    ],
    "monthly_review_counts": [
      { "month": "2026-10", "count": 10, "warning": false },
      { "month": "2026-11", "count": 14, "warning": false }
    ]
  },
  "evidence_reviews": [
    {
      "review_key": "example-review-03",
      "excerpt": "좌석 간격이 넓고 조용했어요. 또 올게요!",
      "visit_date": "2026-11-28",
      "highlight": null
    },
    {
      "review_key": "example-review-04",
      "excerpt": "좌석 간격이 넓고 조용했어요. 또 방문할게요!",
      "visit_date": "2026-11-29",
      "highlight": null
    }
  ],
  "reviews": [
    {
      "review_key": "example-review-04",
      "text": "좌석 간격이 넓고 조용했어요. 또 방문할게요!",
      "visit_date": "2026-11-29"
    },
    {
      "review_key": "example-review-01",
      "text": "혼자 가기 편하고 조용했어요.",
      "visit_date": "2026-11-25"
    }
  ]
}
```

- 화면은 이전·최근 두 기간의 `mention_count / review_count`로 기간별 비율을 그린다. 변화가 없거나 표본이 부족하면 `recent_change.comparison`은 `null`이다.
- `sentiment`는 본문을 분류한 결과가 있을 때 제공한다. 각 감성 비율의 분모는 긍정·중립·부정 건수 합이다. 집계값이 없으면 `sentiment`는 `null`, 키워드가 없으면 `word_cloud`는 `[]`다.
- `trust.monthly_review_counts`는 오래된 월부터 반환한다.
- 리뷰 인용에 쓰는 키는 같은 API 응답의 `evidence_reviews`에 연결한다. 신뢰도 분석에서 유사 리뷰를 함께 인용할 수 있다.

### 리뷰 근거 형식

`evidence_reviews`의 `review_key`는 같은 리뷰를 연결하는 식별자이고 `excerpt`는 화면에 표시할 원문 발췌다. `visit_date`는 `YYYY-MM-DD` 문자열 또는 `null`이다. `highlight`는 `excerpt`를 Unicode 코드 포인트 단위로 센 0부터 시작하는 구간이다. `start`를 포함하고 `end`를 제외한다. 하이라이트할 구간이 없으면 `highlight`는 `null`이다.

### 매장 리뷰 더 보기

`reviews`는 해당 매장의 본문 리뷰를 대상으로 한다. 방문일이 최근인 리뷰부터 비교해 동일하거나 유사한 내용은 대표 한 건만 남긴다. 최대 20건을 반환하고, 고를 수 있는 리뷰가 20건보다 적으면 있는 만큼, 없으면 `[]`를 반환한다. `visit_date`는 `YYYY-MM-DD` 문자열 또는 `null`이다. 기존 선택 함수의 기준을 사용한다. [리뷰 선택 함수](../app/analysis/review_diversity.py)

화면에서는 대시보드 하단의 **리뷰 N개 보기**를 눌러 목록을 펼치고 접을 수 있게 하는 구성을 제안한다. 카드에 달린 인용을 누를 때는 해당 리뷰 한 건과 인용 부분을 팝업으로 보여준다. 리뷰 목록을 펼칠 때는 대시보드 응답에 담긴 `reviews`를 사용한다.

## 서버 준비 상태 `GET /health`

DB 연결, 검색용 임베딩 테이블, 임베딩 모델과 재정렬 모델의 준비 상태를 확인한다. 아래 검사가 모두 `true`면 `200 OK`와 `ready`를 반환한다. 서비스에 필요한 검사 하나라도 실패하면 같은 형식으로 `503`과 `not_ready`를 반환하고 실패 항목을 `false`로 표시한다.

```json
{
  "status": "ready",
  "checks": {
    "database": true,
    "embedding_table": true,
    "embedding_model": true,
    "reranker": true
  }
}
```

## 오류 응답

검색과 대시보드의 오류는 같은 JSON 형식을 쓴다. `error.code`는 프런트엔드에서 분기할 코드이고 `error.message`는 화면에 표시할 안내다. 오류를 조사할 때는 `X-Request-ID` 응답 헤더를 사용하고, 예외 세부 정보는 서버 로그에서 확인한다.

| HTTP 상태 | `error.code` | 상황 |
| --- | --- | --- |
| `422` | `invalid_request` | 필수 입력 누락, 잘못된 타입, 빈 질문 또는 길이 초과 |
| `404` | `place_not_found` | 요청한 `place_id`가 존재하지 않음 |
| `503` | `service_unavailable` | DB나 검색에 필요한 모델과 연동 서비스를 사용할 수 없음 |
| `504` | `search_timeout` | 검색 요청이 제한 시간 안에 끝나지 않음 |
| `500` | `internal_error` | 예기치 않은 서버 오류 |

```json
{
  "error": {
    "code": "invalid_request",
    "message": "검색어를 1~200자로 입력해 주세요."
  }
}
```

## 구현할 때 맞출 모듈 경계

FastAPI 라우터는 HTTP 입력을 검증하고 `app/schemas/`의 Pydantic 응답 모델을 연결한다. 검색 서비스는 검색 파이프라인의 후보를 받아 추천 매장 ID를 공개 응답으로 반환한다. 대시보드 서비스는 `place_id`를 받아 Repository에서 집계 결과를 읽고 응답을 조립한다. 화면은 이 문서의 응답 필드를 사용한다. [검색 라우터](../app/api/search.py) · [내부 검색 모델](../app/rag/documents.py) · [대시보드 서비스](../app/services/dashboard_service.py)

통합할 때는 시연 질문 10개로 검색부터 대시보드까지 확인한다. API 테스트에는 추천 성공, 결과 없음, 유효하지 않은 질문, 없는 매장, 리뷰 분석이 비어 있는 매장을 포함한다. [검색 전처리 검증](query-preprocessing-validation.md)

### 입력 전처리와 검색 연동

화면은 자연어 검색어를 `query`로 전달한다. 전처리와 검색 사이의 내부 입력은 질문 원문과 거리·가격·메뉴·기타 요구사항을 기준으로 논의한다. 혼밥과 분위기처럼 각각 근거가 필요한 조건은 개별 항목으로 다룬다. 조건별 판단과 근거를 화면에 보여주는 필드는 검색 로직 합의 후 추가한다. [검색 전처리](query-preprocessing.md)

거리·가격은 원문 표현과 확인된 수치 범위를 함께 다룬다. 예를 들어 `750m 이내`와 `가까운 곳`을 구분할 수 있어야 한다. 수치 없는 표현을 어떤 기본값으로 해석할지, 각 조건의 필수·선호 구분을 전처리가 전달할지는 팀이 합의한다.

## 팀이 합의할 판단 기준

1. 조건별 판단 결과를 `yes`, `partly`, `no`, `unknown`으로 나누는 기준을 검색 담당과 합의한다.
2. 최근 변화의 비교 기간과 최소 리뷰 수, 신뢰도 배지가 켜지는 기준을 분석 담당과 합의한다.
