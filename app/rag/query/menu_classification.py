"""Classify catalog menu names with the rules verified by the menu audit."""

from collections.abc import Iterable
from functools import lru_cache
import json
from pathlib import Path
import re
import unicodedata


_DICTIONARY_DIR = Path(__file__).resolve().parents[3] / "dictionaries"
MENU_GROUPS_PATH = _DICTIONARY_DIR / "menu_groups.json"
MENU_EXCEPTIONS_PATH = _DICTIONARY_DIR / "menu_group_exceptions.json"


def load_rules() -> dict:
    """Read the menu-group rules shared by the service and the audit."""
    return json.loads(MENU_GROUPS_PATH.read_text(encoding="utf-8"))


def build_search_groups(catalog: Iterable[str], groups: dict[str, list[str]]) -> dict[str, list[str]]:
    """이미 분류된 등록 메뉴를 MVP의 넓은 검색 표현별로 한 번만 묶는다."""
    rules = json.loads((_DICTIONARY_DIR / "menu_search_groups.json").read_text(encoding="utf-8"))
    base = load_rules()
    compact = {name: re.sub(r"\s+", "", normalize_name(name)) for name in catalog}
    classified = set().union(*(groups[key] for key in base))
    option = re.compile(r"^(?:추가메뉴|\(추가\))|(?:사리|추가메뉴|맛변경|추가)$")
    resolved = {}

    def resolve(label, path=()):
        if label in resolved:
            return resolved[label]
        if label in path:
            raise ValueError(f"순환 메뉴군 관계: {path} -> {label}")
        rule = rules[label]
        sources = set(rule.get("groups", []))
        sources.update(key for key, spec in base.items()
                       if spec["category"] in rule.get("categories", [])
                       and key not in rule.get("skip", []))
        names = {name for name, key in compact.items() if key == label}
        # 혼합 세트도 명시된 재료별로 중복 분류해야 제외 요청 시 함께 빠진다.
        if ingredients := rule.get("ingredients"):
            names.update(name for name in classified
                         if any(term in compact[name] for term in ingredients))
        for source in sources:
            names.update(resolve(source, (*path, label)) if source in rules else groups[source])
        # 스테이크처럼 재료가 다양한 음식은 메뉴명에 근거가 있을 때만 연결한다.
        for item in rule.get("qualified", []):
            for group in item["groups"]:
                names.update(name for name in groups[group]
                             if any(term in compact[name] for term in item["terms"]))
        if rule.get("cuts"):
            cuts = "|".join(map(re.escape, rule["cuts"]))
            cut = re.compile(rf"(?:국내산|호주산)?(?:{cuts})(?:\d+g|\(\d+g\))?")
            names.update(name for name, key in compact.items() if cut.fullmatch(key))
        resolved[label] = [
            name for name, key in compact.items()
            if name in names and not option.search(key)
            and not any(term in key for term in rule.get("exclude", []))
        ]
        return resolved[label]

    lookup = {}
    for label, rule in rules.items():
        for term in [label, *rule.get("aliases", [])]:
            lookup[term.replace(" ", "")] = resolve(label)
    return lookup


# ==================================================
# [2] 메뉴명 정규화
# ==================================================

def normalize_name(name):
    # 문자 표기 방식과 영문 대소문자 통일
    name = unicodedata.normalize("NFKC", name)
    name = name.lower().strip()

    return name



def remove_volume_description(name):

    # 메뉴명 뒤에 붙은 무게 및 용량 표현만 제거한다.
    # 상품명 자체에 포함된 숫자는 유지한다.

    name = normalize_name(name)

    volume = r"\d+(?:\.\d+)?\s*(?:kg|mg|ml|cl|dl|cc|g|l|그램|밀리리터|리터|킬로그램)"

    pattern = (
        rf"(?:"
        rf"\(\s*{volume}\s*\)"
        rf"|\[\s*{volume}\s*\]"
        rf"|{volume}"
        rf")\s*$"
    )

    return re.sub(pattern, "", name).strip()



def remove_quantity_description(name):

    # 메뉴명 뒤에 붙은 수량 표현만 제거한다.
    # 상품명 자체에 포함된 숫자는 유지한다.

    name = normalize_name(name)

    quantity = (
        r"\d+\s*"
        r"(?:pcs|pc|pieces|piece|ea|p|"
        r"개입|개|조각|인분|접시|마리|"
        r"병|잔|캔|팩|꼬치|본|本|個|枚|杯)"
    )

    pattern = (
        rf"(?:"
        rf"\(\s*{quantity}\s*\)"
        rf"|\[\s*{quantity}\s*\]"
        rf"|{quantity}"
        rf")\s*$"
    )

    return re.sub(pattern, "", name).strip()



def remove_size_description(name):

    # 메뉴명 뒤에 별도로 표시된 크기 표현만 제거한다.
    # 대방어, 대창, 소갈비처럼 음식명 자체에
    # 포함된 표현은 유지한다.

    name = normalize_name(name)

    size = (
        r"(?:특대|특소|대|중|소|大|中|小|"
        r"xxl|xl|xs|s|m|l|"
        r"small|medium|large|extra large)"
    )

    pattern = (
        rf"(?:"
        rf"\(\s*{size}\s*\)"
        rf"|\[\s*{size}\s*\]"
        rf"|\s+{size}"
        rf")\s*$"
    )

    return re.sub(pattern, "", name).strip()



def remove_extra_descriptions(name):

    name = normalize_name(name)

    # [1] 메뉴명 양쪽의 장식용 기호 제거
    name = name.strip("★☆♥♡◆◇●○■□▶▷※! ")

    # [2] 음식 종류와 관계없는 홍보 표현
    promotional_terms = (
        "best",
        "new",
        "hot",
        "추천",
        "인기",
        "인기메뉴",
        "추천메뉴",
        "신메뉴",
        "대표메뉴",
    )

    # [3] 원산지 표시
    origin_terms = (
        "국내산",
        "국산",
        "수입산",
        "미국산",
        "호주산",
        "캐나다산",
        "뉴질랜드산",
        "스페인산",
        "칠레산",
        "독일산",
        "중국산",
        "일본산",
        "베트남산",
        "태국산",
        "노르웨이산",
    )

    removable_terms = set(promotional_terms + origin_terms)

    # [4] 괄호 안의 내용이 제거 대상과
    # 완전히 일치하는 경우에만 제거
    def replace_description(match):

        description = compact_name(match.group()[1:-1])

        if description in removable_terms:
            return ""

        return match.group()

    name = re.sub(
        r"\([^()]*\)|\[[^\[\]]*\]",
        replace_description,
        name,
    )

    # [5] 메뉴명 앞뒤에 독립적으로 표시된 원산지 제거
    origins = "|".join(re.escape(term) for term in origin_terms)

    name = re.sub(
        rf"^(?:{origins})\s+",
        "",
        name.strip(),
    )

    name = re.sub(
        rf"\s+(?:{origins})$",
        "",
        name.strip(),
    )

    # [6] 불필요한 공백과 남은 장식용 기호 제거
    name = re.sub(r"\s+", " ", name)

    return name.strip("★☆♥♡◆◇●○■□▶▷※! ")


@lru_cache(maxsize=32768)
def compact_name(name):
    # 띄어쓰기가 달라도 동일한 표현으로 비교
    # 예: "삼겹살 구이" → "삼겹살구이"
    return re.sub(r"\s+", "", normalize_name(name))


# ==================================================
# [3] 추가 옵션 제외
# ==================================================

# ==================================================
# 독립적인 소스 및 식재료 제외
# ==================================================

def is_ingredient_menu(name):

    compact = compact_name(name)

    # [1] 독립적인 조리용 제품 공통 제외
    # 복합 메뉴 전체를 제외하지 않고
    # 개별 구성 요소에서 판단한다.

    ingredient_suffixes = (
        "소스",
        "육수",
        "양념",
        "시즈닝",
        "반죽",
        "식재료",
        "조리용재료",
    )

    components = split_menu_components(name)

    if len(components) <= 1:

        if compact.endswith(ingredient_suffixes):
            return True

    # [2] 실제 CSV에서 확인된 독립적인 식재료 항목
    ingredient_names = {
        "온육수",
        "올리고당양념",
        "꿀파민양념",
        "매운맛양념",
        "케이밤양념",
        "갈릭시즈닝",
        "구운갈릭시즈닝",
        "매콤치즈시즈닝",
        "메가팡시즈닝",
        "멕시칸칠리시즈닝",
        "샤워크림어니언시즈닝",
        "쉐킷쉐킷시즈닝",
        "스윗어니언시즈닝",
        "치즈트러플시즈닝",
        "핫스터시즈닝",
        "시즈닝",
    }

    if compact in ingredient_names:
        return True

    # 실제 CSV에서 확인된 독립적인 소스 항목
    sauce_names = {
        "갈릭디핑소스",
        "갈릭맛디핑소스",
        "갈릭소스",
        "갈릭인더딥소스",
        "고추크러시양념소스",
        "대파올리브마요소스",
        "데리야끼소스",
        "델리소스",
        "디아블로소스",
        "레드디핑소스",
        "레드마요소스",
        "마블크림소스",
        "마요네즈소스",
        "맛있게매운양념소스",
        "매실고추장소스",
        "매운데리야끼소스",
        "매운양념소스",
        "맵슐랭소스",
        "맵싸한디핑소스",
        "머스타드소스",
        "명란마요소스",
        "바른새우젓소스",
        "바른쌈장소스",
        "발사믹소스",
        "버터크림소스",
        "볼케이노소스",
        "불닭마요소스",
        "불마왕소스",
        "살사소스",
        "새콤소이소스",
        "생생비빔소스",
        "쇼킹핫소스",
        "수제렌치소스",
        "숯불매운치킨소스(30g)",
        "스끼야끼디핑소스",
        "스리라차마요소스",
        "스위트칠리소스",
        "스파이시소스",
        "알싸한마늘소스",
        "양념소스",
        "양념치킨디핑소스",
        "양념치킨소스(30g)",
        "어간장소스",
        "오리엔탈마늘소스",
        "오리엔탈소스",
        "오리엔탈파닭소스",
        "와사비드레싱소스",
        "의성마늘소스",
        "잠발라야소스",
        "찍어바요소스",
        "청양마요소스",
        "치요링소스",
        "치즈딥소스",
        "칠리소스",
        "칼칼한청양소스",
        "크리미양파소스",
        "크리미언소스",
        "타르타르소스",
        "트리플레드소스",
        "파닭소스",
        "파파노쇼가야끼소스",
        "파파노초밥소스",
        "하바네로마요소스",
        "핫블랙소스",
        "핫소스",
        "허니머드타드소스",
        "허니머스타드소스",
        "허니케찹소스",
        "화끈한불소스",
        "화이트크림소스",
        "흑임자소스",
    }

    return compact in sauce_names


# ==================================================
# 추가 옵션 메뉴 판별
# ==================================================

def is_option_menu(name):

    compact = compact_name(name)

    # [1] 독립적인 음식으로 판매되는 추가 메뉴
    # 예: 추가메뉴:물냉면
    if compact.startswith(("추가메뉴:", "추가메뉴：")):
        return False

    # [2] 실제 데이터에서 확인된 정상 메뉴 및 예외 표현
    normal_exceptions = {
        "고사리들기름파스타",
        "고사리삼겹살",
        "치즈에꼽사리낀명란",
    }

    if compact in normal_exceptions:
        return False

    # [3] 괄호 안의 부가 설명 및 수량 제거
    cleaned = re.sub(
        r"\([^()]*\)|\[[^\[\]]*\]",
        "",
        compact,
    )

    cleaned = re.sub(
        r"\d+(?:\.\d+)?(?:kg|ml|g|l|ea|개|조각|인분|접시|마리)$",
        "",
        cleaned,
    )

    # [4] 괄호 자체가 추가 옵션을 나타내는 경우
    if compact in {
        "[정식접시추가]",
        "체다치즈(토핑추가)",
        "(볶음밥)치즈추가",
    }:
        return True

    # [5] 여러 음식이 결합된 메뉴는
    # 전체를 제외하지 않고 구성 요소별로 판단
    if re.search(r"[+&,]", cleaned):
        return False

    # [6] 추가 옵션 표현 확인
    if cleaned.startswith("추가"):
        return True

    if cleaned.endswith(("추가", "토핑")):
        return True

    # [7] 독립적인 사리 메뉴 확인
    if cleaned.endswith("사리"):

        if cleaned.endswith(("고사리", "미사리", "꼽사리")):
            return False

        return True

    # [8] 수량이 추가 뒤에 붙는 경우
    # 예: 샤브 소고기 추가 200g
    if re.search(
        r"추가\d+(?:\.\d+)?(?:kg|ml|g|l|ea|개|조각|인분|접시|마리)?$",
        compact,
    ):
        return True

    return False


# ==================================================
# [3-2] 괄호 안의 추가 옵션 안내 제외
# ==================================================


# ==================================================
# [8-9-6-3-3] 홍보 문구 및 유료 추가 옵션 제거
# ==================================================

def remove_promotional_and_paid_options(name):

    name = normalize_name(name)

    def replace_description(match):

        description = compact_name(match.group()[1:-1])

        # [1] 홍보 목적의 괄호 문구 제거
        if re.search(
            r"(?:필수템|안주추천|와인추천|맥주추천|강력추천)$",
            description,
        ):
            return ""

        # [2] 별도 가격이 표시된 괄호 안 추가 옵션 제거
        if re.fullmatch(
            r"\+[^0-9]+\d[\d,]*(?:원)?",
            description,
        ):
            return ""

        return match.group()

    name = re.sub(
        r"\([^()]*\)|\[[^\[\]]*\]",
        replace_description,
        name,
    )

    # [3] 슬래시 뒤에 별도 가격이 표시된 추가 옵션 제거
    name = re.sub(
        r"\s*/\s*[^/()+&\d]+\+\s*\d[\d,]*(?:\s*원)?\s*$",
        "",
        name,
    )

    # [4] 옵션 제거 후 남은 슬래시 정리
    return name.strip().rstrip("/").strip()


def remove_option_descriptions(name):

    def replace_description(match):
        description = compact_name(match.group())

        patterns = (
            r"추가(?:가)?가능",
            r"추가(?:할)?수있",
            r"추가시",
            r"토핑추가",
            r"사리추가",
            r"면사리",
        )

        # 추가 옵션 안내에 해당하면 괄호 내용 제거
        if any(re.search(p, description) for p in patterns):
            return ""

        # 일반적인 메뉴 설명은 유지
        return match.group()

    return re.sub(
        r"\([^()]*\)|\[[^\[\]]*\]",
        replace_description,
        name,
    )


# ==================================================
# [3-1] 복합 메뉴 분리
# ==================================================

def split_menu_components(name):
    # 괄호 안의 설명은 유지하면서 괄호 밖의
    # +, &, 쉼표를 기준으로 메뉴 분리
    components = []
    current = []
    depth = 0

    for char in normalize_name(name):

        if char in "([":
            depth += 1

        elif char in ")]":
            depth = max(0, depth - 1)

        if char in "+&," and depth == 0:
            component = "".join(current).strip()

            if component:
                components.append(component)

            current = []

        else:
            current.append(char)

    component = "".join(current).strip()

    if component:
        components.append(component)

    return components

# ==================================================
# [4] 독립된 단어 일치 여부 확인
# ==================================================

def matches_word(name, term):
    name = normalize_name(name)
    term = normalize_name(term)

    if not term:
        return False

    pattern = (
        rf"(?<![0-9a-z가-힣])"
        rf"{re.escape(term)}"
        rf"(?![0-9a-z가-힣])"
    )

    return bool(re.search(pattern, name))


# ==================================================
# [5] 개별 메뉴군 분류
# ==================================================

def matches_group(name, rule):

    normalized = normalize_name(name)
    compact = compact_name(name)

    # [1] 완전 일치 제외
    # 메뉴명 전체가 제외 표현과 동일할 때만 제외
    for term in rule.get("exclude_exact", []):
        if compact == compact_name(term):
            return False

    # [2] 부분 일치 제외
    # 다른 음식에 해당하는 표현이 포함되어 있으면 제외
    for term in rule.get("exclude", []):
        if compact_name(term) in compact:
            return False

    # [3] 부분 일치 포함
    # 기본 검색 표현 및 동의어 확인
    terms = rule.get("include", []) + rule.get("aliases", [])

    for term in terms:
        if compact_name(term) in compact:
            return True

    # [4] 독립 단어 일치 포함
    for term in rule.get("include_word", []):
        if matches_word(normalized, normalize_name(term)):
            return True

    # [5] 완전 일치 포함
    for term in rule.get("exact", []):
        if compact == compact_name(term):
            return True

    return False


# ==================================================
# [6] 전체 메뉴군 분류
# ==================================================


def refine_component_groups(groups):
    groups = set(groups)

    # 완성된 음식: 독립 메뉴로 분류하지 않을 식재료
    rules = {
        "셔벗": {"과일", "요거트"},
        "아이스티": {"과일"},
        "샐러드": {"타코", "치킨", "스테이크"},
        "버거": {"불고기", "바비큐", "치즈구이", "치킨"},
        "랩": {"치킨", "스테이크"},
        "샌드위치": {"베이글", "치킨", "과일"},
        "파스타": {"치킨"},
        "덮밥": {"치킨", "두부김치", "보쌈", "스크램블에그"},
        "부리토": {"치킨"},
        "반미": {"치킨"},
        "케밥": {"치킨"},
        "김밥": {"어묵"},
        "찌개": {"국", "우삼겹구이"},
        "된장찌개": {"국"},
        "박소": {"미트볼"},
    }

    # [2차] 식재료, 맛, 조리 방식에 따른 오분류 제거
    additional_rules = {
        # 밥류
        "리소토": {"불고기"},
        "비빔밥": {"육회", "불고기"},
        "포케": {
            "우삼겹구이", "육회", "제육볶음",
            "바비큐", "스테이크", "훈제오리",
            "새우장", "불고기",
        },
        "덮밥": {
            "육회", "어향가지", "목살구이",
            "스테이크", "돈가스", "풀드포크",
        },
        "김밥": {"튀김", "볶음김치", "소시지"},
        "주먹밥": {"장조림"},
        "볶음밥": {"콘치즈"},
        "잡채밥": {"불고기"},
        "필라프": {"우삼겹구이"},
        "죽": {"불고기"},

        # 면류
        "우동": {"어묵", "파스타"},
        "파스타": {
            "스테이크", "우삼겹구이",
            "미트볼", "제육볶음",
        },
        "국수": {"육회", "과일"},
        "막국수": {"육회", "과일"},
        "쫄면": {"육회"},
        "수제비": {"파스타"},
        "라면": {"볶음면"},
        "뇨키": {"파스타"},

        # 국물 요리
        "전골": {"어묵", "불고기", "카레", "수육"},
        "훠궈": {"우유"},
        "곱도리탕": {"대창구이"},
        "삼계탕": {"누룽지"},
        "술국": {"순대"},
        "찜닭": {"김치찜", "해산물찜"},

        # 육류 및 해산물 요리
        "치킨": {"카레", "바비큐", "모찌"},
        "닭발": {"대창구이"},
        "돈가스": {"유린기"},
        "초밥": {"스테이크", "육회", "타다끼"},
        "가리비구이": {"치즈구이"},
        "보쌈": {"가브리살구이"},
        "제육볶음": {"불고기"},
        "소시지": {"카레"},

        # 기타 완성 요리
        "샐러드": {"훈제오리", "우삼겹구이"},
        "랩": {"볶음김치", "나초", "풀드포크", "타코", "바비큐"},
        "샌드위치": {
            "팔라펠", "불고기", "치아바타", "크루아상",
        },
        "반미": {"불고기"},
        "피자": {"치킨", "불고기", "파스타"},
        "퀘사디아": {"치킨"},
        "몬자야키": {"카레"},
        "치즈볼": {"퐁뒤"},

        # 빵 및 디저트
        "떡": {"과일"},
        "페이스트리": {"소시지"},
        "쿠키": {"치즈케이크", "케이크", "홍차"},
        "베이글": {"프레첼"},
        "케이크": {"에스프레소"},

        # 음료 및 주류
        "스무디": {
            "쿠키", "요구르트음료", "아메리카노", "말차",
        },
        "탄산음료": {"과일"},
        "막걸리": {"과일", "슬러시", "말차"},
        "맥주": {"말차"},
        "생맥주": {"말차"},
        "소주": {"과일"},
        "사와": {"과일"},
        "하이볼": {"막걸리"},
    }

    # 기존 1차 규칙을 유지하면서 2차 규칙 추가
    for main_group, ingredient_groups in additional_rules.items():
        rules.setdefault(main_group, set()).update(ingredient_groups)

    excluded = set()

    for main_group, ingredient_groups in rules.items():
        if main_group in groups:
            excluded.update(ingredient_groups)

    return groups - excluded


@lru_cache(maxsize=1)
def load_menu_exceptions() -> dict[str, dict[str, list[str]]]:
    """Load exceptions keyed by the complete normalized menu name."""
    return json.loads(MENU_EXCEPTIONS_PATH.read_text(encoding="utf-8-sig"))

def apply_menu_exceptions(name, groups, rules, *, exceptions=None):
    """메뉴명 전체가 일치하는 경우에만 예외 규칙을 적용한다."""
    groups = set(groups)
    if exceptions is None:
        exceptions = load_menu_exceptions()
    exception = exceptions.get(name)

    if exception is None:
        return groups

    remove = set(exception["remove"])
    keep = set(exception["keep"])

    if not keep <= set(rules):
        raise ValueError(f"등록되지 않은 메뉴군: {keep - set(rules)}")

    groups.difference_update(remove)
    groups.update(keep)

    return groups


def classify_menu(name: str, rules: dict, *, exceptions: dict | None = None) -> list[str]:

    # [1] 메뉴명 정규화 및 원본 메뉴명 보관
    name = normalize_name(name)
    original_name = name

    if not name:
        return []

    # [2] 독립적인 소스 및 식재료 제외
    if is_ingredient_menu(name):
        return []

    # [3] 독립적인 추가 옵션 제외
    if is_option_menu(name):
        return []

    # [4] 메뉴명에 포함된 추가 옵션 설명 제거
    name = remove_option_descriptions(name)
    name = remove_promotional_and_paid_options(name)

    # [4-1] 하나의 음식으로 판매되는 복합 표현 통합
    name = re.sub(
        r"골뱅이\s*[&+.,/]\s*소면",
        "골뱅이소면",
        name,
    )

    # [5] 결합된 메뉴를 개별 구성 요소로 분리
    components = split_menu_components(name)

    matched_groups = set()

    for component in components:

        # 구성 요소별 소스 및 식재료 제외
        if is_ingredient_menu(component):
            continue

        # 구성 요소별 추가 옵션 제외
        if is_option_menu(component):
            continue

        # 구성 요소의 용량, 수량 및 크기 표현 제거
        # 여러 표현이 함께 붙은 경우에도 반복해서 제거한다.
        while True:

            previous = component

            # 용량 제거 전 식재료 및 추가 옵션 확인
            if is_ingredient_menu(component) or is_option_menu(component):
                component = ""
                break

            component = remove_volume_description(component)

            # 용량 제거 후 식재료 및 추가 옵션 확인
            if is_ingredient_menu(component) or is_option_menu(component):
                component = ""
                break

            component = remove_quantity_description(component)

            # 수량 제거 후 식재료 및 추가 옵션 확인
            if is_ingredient_menu(component) or is_option_menu(component):
                component = ""
                break

            component = remove_size_description(component)

            # 크기 제거 후 식재료 및 추가 옵션 확인
            if is_ingredient_menu(component) or is_option_menu(component):
                component = ""
                break

            # 장식용 기호 및 부가 설명 제거
            component = remove_extra_descriptions(component)

            # 부가 설명 제거 후 식재료 및 추가 옵션 확인
            if is_ingredient_menu(component) or is_option_menu(component):
                component = ""
                break

            if component == previous:
                break

        if not component:
            continue

        # 용량 제거 후 소스 및 추가 옵션 재확인
        if is_ingredient_menu(component):
            continue

        if is_option_menu(component):
            continue

        # [6] 메뉴군별 검색 규칙 적용
        component_groups = set()

        for group, rule in rules.items():

            if matches_group(component, rule):
                component_groups.add(group)

        matched_groups.update(
            refine_component_groups(component_groups)
        )

    # [7] 메뉴명 전체가 일치하는 개별 예외 규칙 적용
    matched_groups = apply_menu_exceptions(
        original_name,
        matched_groups,
        rules,
        exceptions=exceptions,
    )

    # [8] 최종 메뉴군 반환
    return sorted(matched_groups)


# ==================================================
# [6-1] 상위 메뉴군 연결
# ==================================================

def expand_parents(groups: Iterable[str], rules: dict) -> list[str]:
    # 중복 연결 방지
    result = set(groups)

    # 상위 메뉴군을 확인할 대상
    pending = list(groups)

    while pending:
        group = pending.pop()

        for parent in rules[group].get("parents", []):

            # 사전에 없는 상위 메뉴군 확인
            if parent not in rules:
                raise ValueError(
                    f"정의되지 않은 상위 메뉴군: {parent}"
                )

            # 아직 연결되지 않은 상위 메뉴군 추가
            if parent not in result:
                result.add(parent)
                pending.append(parent)

    return sorted(result)


def validate_parent_rules(rules: dict) -> None:

    # [기본 검증] 존재하지 않는 상위 메뉴군 확인
    for group, rule in rules.items():

        for parent in rule["parents"]:

            if parent not in rules:
                raise ValueError(
                    f"{group}: 정의되지 않은 상위 메뉴군 {parent}"
                )

            if parent == group:
                raise ValueError(
                    f"{group}: 자기 자신을 상위 메뉴군으로 지정"
                )

    # [순환 검증] 상위 메뉴군을 따라가며 관계 확인
    visited = set()
    visiting = set()

    def visit(group):

        # 현재 확인 중인 메뉴군에 다시 도달하면 순환 관계
        if group in visiting:
            raise ValueError(
                f"순환 관계 발견: {group}"
            )

        # 이미 검증이 끝난 메뉴군은 생략
        if group in visited:
            return

        visiting.add(group)

        for parent in rules[group]["parents"]:
            visit(parent)

        visiting.remove(group)
        visited.add(group)

    for group in rules:
        visit(group)


def build_catalog_menu_groups(
    menu_names: Iterable[str],
    rules: dict,
    exceptions: dict,
) -> dict[str, list[str]]:
    """Classify each distinct registered name and retain its original spelling."""
    validate_parent_rules(rules)
    for name, exception in exceptions.items():
        unknown = set(exception["remove"] + exception["keep"]) - rules.keys()
        if unknown:
            raise ValueError(f"{name}: 등록되지 않은 메뉴군 {sorted(unknown)}")

    groups = {group: [] for group in rules}
    for name in dict.fromkeys(menu_names):
        direct = classify_menu(name, rules, exceptions=exceptions)
        for group in expand_parents(direct, rules):
            groups[group].append(name)
    return groups
