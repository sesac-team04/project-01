# dictionaries

질문 전처리와 감성 분석에 쓰는 JSON 사전입니다.

- [메뉴 별칭](menu_aliases.json)은 배포 메뉴의 등록명에 같은 메뉴를 가리키는 다른 표기를 연결합니다. 예를 들어 `돈가스`와 `돈까스`는 같은 조건으로 검색할 수 있습니다.
- [메뉴군](menu_groups.json)은 메뉴군 625개의 포함·제외 표현, 별칭, 상위군을 정의합니다. [개별 예외](menu_group_exceptions.json)는 메뉴명 전체를 비교해 적용합니다. 서비스 로더와 CSV 검증 스크립트는 [공용 분류 모듈](../app/rag/query/menu_classification.py)을 함께 사용합니다. `초밥`은 `연어초밥`을 포함합니다. `연어초밥` 요청에는 같은 그룹의 `광어초밥`을 추가하지 않습니다.
- [검색 확장어](query_expansion.json)는 방문 목적과 분위기에 관련된 표현을 추가합니다. `direct_purpose_terms`의 표현은 질문에 나타날 때만 사용합니다. 시설 요청은 전처리의 시설 판정 규칙을 따르며 리뷰 근거가 필요합니다.

`app.rag.query.load_query_dictionaries()`로 불러온 값을 `preprocess_query()`, `build_search_query()`, `search_csv_with_report()`에 전달할 수 있습니다. 메뉴군을 쓰는 호출에는 현재 매장에서 제공하는 등록 메뉴 목록을 함께 전달합니다.

사전을 불러올 때 메뉴 목록을 넘기면 `참치 김밥`과 `참치김밥`처럼 띄어쓰기만 다르고 실제 목록에 모두 있는 한글 이름도 연결합니다. 재료, 메뉴 크기, 세트 구성이 다르면 별도로 유지합니다. `어묵탕/오뎅탕`처럼 띄어쓰기 이외의 표기 차이는 JSON에서 검수한 항목을 사용합니다.

```python
from app.rag.query import load_query_dictionaries, preprocess_query

# 서비스 초기화 때 실제 메뉴 목록으로 한 번 준비합니다.
names = ("연어초밥", "광어초밥", "아이스 아메리카노")
dictionaries = load_query_dictionaries(names)
query = preprocess_query(
    "데이트하기 좋은 스시집",
    menu_names=names,
    **dictionaries,
)
```

메뉴 목록이 바뀌면 사전을 다시 초기화합니다. `menu_groups`의 값은 실제 등록 메뉴명 목록이며, 메뉴군 별칭도 같은 목록을 찾을 수 있습니다. 개별 메뉴 표기 별칭은 별도 `menu_aliases`에 유지합니다. 이전의 목록형 규칙과 `include_exact` 규칙도 지원합니다.

사전은 `python -m scripts.build_menu_audit_rules`로 생성합니다. 이 명령은 서비스용 `menu_groups.json`을 갱신합니다. `python -m scripts.audit_menu_frequency --csv data/csv/menus.csv`는 분류 통계를 `outputs/menu_audit/`에 저장합니다.
