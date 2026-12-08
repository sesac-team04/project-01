# 데이터 파이프라인 (네이버 식당 데이터)

청년취업사관학교 서대문캠퍼스 반경 1km 음식점의 네이버 플레이스 리뷰·메뉴를 수집하고, 팀 PostgreSQL의 `naver` 스키마에 적재하는 코드와 SQL입니다.

DB 접속 정보, 테이블 설명, 데이터 주의사항은 Linear 문서 **[데이터] 팀 DB 접속·사용 가이드 (naver 스키마)** 를 참고하세요. 데이터 정리 내역은 YIJ-29, DB 업로드는 YIJ-28에서 관리합니다.

## 폴더 구성

```
data_pipeline/
├── collect/
│   ├── collect_kakao.py     # 1. 카카오 로컬 API로 반경 1km 음식점 수집
│   ├── check_license.py     # 2. 서울시 인허가 데이터와 대조해 영업 중인 곳만 추림
│   └── naver_crawler.py     # 3. 네이버 플레이스 리뷰·메뉴 크롤링 (Selenium)
└── sql/
    ├── 01_create_naver_schema.sql   # 테이블 생성
    ├── 02_load_naver_data.sql       # CSV 적재 (psql 전용)
    └── 03_derive_naver_columns.sql  # 숫자 가격, 날짜형 방문일 계산
```

## 최종 데이터 (2026-12-08)

CSV는 용량이 커서 Git에 올리지 않습니다. 이지님께 받아 `outputs/data/`에 넣습니다. `src/search/csv_repository.py`도 같은 위치를 읽습니다.

| 파일 | 건수 |
| -- | -- |
| `outputs/data/restaurants.csv` | 식당 786곳 |
| `outputs/data/menus.csv` | 메뉴 17,130건 |
| `outputs/data/reviews_part_1.csv` ~ `reviews_part_3.csv` | 리뷰 합계 195,156건 |

식당 786곳은 수집한 매장 중 카카오 주소와 네이버 플레이스 주소가 일치하는 곳만 남긴 결과입니다. 주소 검증은 수작업으로 진행했으며 이 폴더의 코드에는 포함되지 않습니다 (YIJ-29).

## 다시 수집하기

모든 명령은 프로젝트 루트에서 실행합니다. 필요한 패키지는 `requests`, `python-dotenv`, `selenium>=4.11,<5`입니다 (`requirements.txt`에는 아직 없음).

```powershell
# .env에 KAKAO_REST_KEY, SEOUL_API_KEY 입력 후
python data_pipeline/collect/collect_kakao.py
python data_pipeline/collect/check_license.py
python data_pipeline/collect/naver_crawler.py --kakao-csv outputs/kakao/kakao_restaurants_active.csv --latest-first
```

| 단계 | 결과 파일 |
| -- | -- |
| `collect_kakao.py` | `outputs/kakao/kakao_restaurants.csv` |
| `check_license.py` | `outputs/kakao/kakao_restaurants_checked.csv`, `kakao_restaurants_active.csv` |
| `naver_crawler.py` | `outputs/naver/naver_reviews.csv`, `naver_menus.csv`, `naver_collection_log.csv` |

* 크롤러는 매장당 최신 리뷰를 최대 500건 수집합니다. 중간에 멈추면 `--start-row`로 이어서 실행할 수 있고, 이미 저장한 리뷰는 `review_key`로 건너뜁니다.
* 옵션 전체는 `python data_pipeline/collect/naver_crawler.py --help`로 확인합니다.
* 크롤링 결과를 `outputs/data/` 형식(식당 정보 결합, 주소 검증, 리뷰 3분할)으로 만드는 단계는 수작업입니다.

## DB에 적재하기

psql로 `teamdb`에 `team04` 계정으로 접속한 뒤, 프로젝트 루트 기준으로 실행합니다.

```sql
CREATE SCHEMA IF NOT EXISTS naver;   -- 최초 1회
\i data_pipeline/sql/01_create_naver_schema.sql
\i data_pipeline/sql/02_load_naver_data.sql
\i data_pipeline/sql/03_derive_naver_columns.sql
```

다시 적재할 때는 `02_load_naver_data.sql`의 `TRUNCATE` 주석을 풀고 실행합니다.

### 알려진 문제

* Windows psql은 기본 인코딩이 UHC입니다. SQL 파일마다 `SET client_encoding = 'UTF8'`을 넣어 두었습니다.
* 리뷰 본문에 NUL 문자(`\x00`)가 있으면 `\copy`가 실패합니다. 현재 CSV는 제거된 상태이고, `naver_crawler.py`는 저장할 때 NUL 문자를 제거합니다.
* `sql/001_init_search_schema.sql`(검색용 `places` 계열 테이블)과는 별도의 스키마입니다. 두 스키마의 관계는 팀에서 정리 중입니다.
