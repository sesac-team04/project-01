import argparse
import csv
import hashlib
import re
from collections import Counter
from contextlib import ExitStack
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path
from time import sleep
from unicodedata import normalize
from urllib.parse import urlsplit

from selenium import webdriver
from selenium.common.exceptions import (
    ElementClickInterceptedException,
    ElementNotInteractableException,
    NoSuchFrameException,
    NoSuchWindowException,
    StaleElementReferenceException,
    TimeoutException,
    WebDriverException,
)
from selenium.webdriver.common.by import By
from selenium.webdriver.common.keys import Keys
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait


PROJECT_DIR = Path(__file__).resolve().parents[2]
OUTPUT_DIR = PROJECT_DIR / "outputs" / "naver"
MAP_URL = "https://map.naver.com/p"
DEFAULT_RESTAURANT = "해물기와"
DEFAULT_CSV = OUTPUT_DIR / "naver_reviews.csv"
DEFAULT_MENU_CSV = OUTPUT_DIR / "naver_menus.csv"
DEFAULT_LOG = OUTPUT_DIR / "naver_collection_log.csv"
BROWSER_RESTART_INTERVAL = 10
MAX_REVIEWS_PER_PLACE = 500
MORE_CLICK_DELAY_SECONDS = 1
KST = timezone(timedelta(hours=9))
COLUMNS = (
    "place_id",
    "place_name",
    "review_key",
    "visit_date_raw",
    "review_text",
    "has_photo",
    "collected_at",
)
LOG_COLUMNS = (
    "logged_at", "place_name", "place_id", "event", "stage", "reason",
    "reviews_read", "reviews_saved", "duplicates_skipped",
)
MENU_COLUMNS = ("place_id", "menu_name", "price_raw")

CARD_SELECTOR = "#_review_list > li.place_apply_pui"
SEARCH_INPUT = (By.CSS_SELECTOR, '#home_search_input_box input.input_search[role="combobox"]')
DETAIL_FRAMES = (By.CSS_SELECTOR, 'iframe#entryIframe, iframe[src*=".place.naver.com/"]')
MENU_CARD = "li.E2jtL, .place_section .Gdglf:has(.lZCdr)"
MENU_NAME = ".PozwP, .lZCdr"
PLACE_MENU_PRICE = ".N4UFh"
MENU_TAB_AREA = "mpl_tab.menus"
ORDER_MENU_PATH = re.compile(r"/order/bizes/\d+/items/\d+/?")
ORDER_MENU_CARD = '[class*="MenuContent__info_detail__"]'
ORDER_MENU_NAME = '[class*="MenuContent__tit__"]'
ORDER_MENU_PRICE = '[class*="MenuContent__price__"]'
MENU_PRICE = re.compile(
    r"(?:[0-9][0-9,]*\s*(?:원\s*)?[~∼–-]\s*)?[0-9][0-9,]*\s*원|변동|시가|무료"
)
REVIEW_TAB = (By.CSS_SELECTOR, 'a[role="tab"][data-nlog-area="mpl_tab.reviews"]')
REVIEW_TAB_TEXT = (By.XPATH, '//a[@role="tab" and normalize-space(.)="리뷰"]')
REVIEW_SORT_TRIGGER = (By.CSS_SELECTOR, '[role="button"][aria-selected="true"][data-nlog-area^="plc_rrv.sort"]')
REVIEW_SORT_LATEST = (By.CSS_SELECTOR, '[data-nlog-area="plc_rrv.sortrecent"]')
REVIEW_SORT_LATEST_SELECTED = (By.CSS_SELECTOR, f'{REVIEW_SORT_LATEST[1]}[aria-selected="true"]')
MORE_LOCATOR = (By.CSS_SELECTOR, 'a[role="button"][data-nlog-area="plc_rrv.more"]')
EXPAND_SELECTOR = '.pui__vn15t2 a[data-pui-click-code="rvshowmore"][aria-expanded="false"]'
EXPANDED_SELECTOR = '.pui__vn15t2 a[aria-expanded="true"]'
BODY_SELECTOR = ".pui__vn15t2 > a:not([aria-expanded])"
PHOTO_SELECTOR = 'a[data-nlog-area="plc_rrv.rrvphoto"], img[alt="방문자리뷰사진"]'
PLACE_PATH = re.compile(r"/(?:restaurant|place)/(\d+)(?:/|$)")
VISITOR_REVIEW_COUNT = re.compile(
    r"\s*방문자\s*리뷰(?:\s*(?:총|수|개수))?\s*[:：]?\s*\(?\s*"
    r"([0-9]{1,3}(?:,[0-9]{3})+|[0-9]+)\s*(?:건|개)?\s*\)?\s*"
)


class AccessLimited(RuntimeError):
    pass


class MenuUnavailable(RuntimeError):
    pass


@dataclass
class CollectionProgress:
    place_id: str = ""
    stage: str = "매장 검색"
    expected_reviews: int | None = None
    checked: int = 0
    saved: int = 0
    duplicates: int = 0


def check_access(driver):
    heading = driver.execute_script(
        "return [document.title, ...Array.from(document.querySelectorAll('h1, h2, [role=alert]'),"
        " element => element.textContent)].join(' ');"
    ).lower()
    messages = ("비정상적인 접근", "요청이 너무 많", "접근이 제한", "이용이 제한", "too many requests")
    if any(message in heading for message in messages):
        raise AccessLimited("접근 제한 안내가 표시되어 전체 수집을 종료합니다.")


def start_browser(session):
    options = webdriver.ChromeOptions()
    options.add_argument("--window-size=1360,950")
    driver = session.enter_context(webdriver.Chrome(options=options))
    driver.set_page_load_timeout(30)
    driver.get(MAP_URL)
    return driver


def browser_wait(driver, timeout=15):
    return WebDriverWait(driver, timeout, ignored_exceptions=(StaleElementReferenceException,))


def recover_browser(driver, session):
    try:
        driver.switch_to.default_content()
        driver.refresh()
        check_access(driver)
        browser_wait(driver).until(
            EC.element_to_be_clickable(SEARCH_INPUT),
            message="새로고침 후 검색창이 나타나지 않았습니다.",
        )
    except WebDriverException:
        print("  새로고침 실패 · Chrome을 다시 엽니다.", flush=True)
        session.close()
        return start_browser(session)

    print("  새로고침 완료 · 같은 매장을 다시 검색합니다.", flush=True)
    return driver


def is_renderer_timeout(error):
    return "timed out receiving message from renderer" in (error.msg or "").lower()


def switch_to_frame(driver, frame_id):
    driver.switch_to.default_content()
    frames = driver.find_elements(By.ID, frame_id)
    if not frames:
        return False
    try:
        driver.switch_to.frame(frames[0])
    except (NoSuchFrameException, StaleElementReferenceException):
        return False
    return True


def detail_place_id(driver):
    driver.switch_to.default_content()
    for frame in driver.find_elements(*DETAIL_FRAMES):
        driver.switch_to.default_content()
        try:
            driver.switch_to.frame(frame)
            check_access(driver)
            match = PLACE_PATH.search(driver.execute_script("return location.pathname;"))
        except (NoSuchFrameException, StaleElementReferenceException):
            continue
        if match:
            return match[1]
    driver.switch_to.default_content()
    return None


def normalized_restaurant_name(name):
    return "".join(normalize("NFKC", name).split()).lower()


def restaurant_link(driver, wanted_name):
    return driver.execute_script(
        r"""
        const root = document.querySelector('#_pcmap_list_scroll_container');
        if (!root) return null;
        const normalize = text => text.normalize('NFKC').replace(/\s+/g, '').toLowerCase();
        const wanted = arguments[0];
        const visible = element => element.getClientRects().length > 0;
        const matches = element => visible(element) && normalize(element.textContent) === wanted;
        const links = [...root.querySelectorAll('a')];
        const link = links.find(element => matches(element) || (
            visible(element) && [...element.querySelectorAll('span, strong')].some(matches)
        ));
        return link || [...root.querySelectorAll('div.CHC5F span, div.CHC5F strong')].find(matches) || null;
        """,
        wanted_name,
    )


def submit_search(driver, wait, name):
    driver.switch_to.default_content()
    check_access(driver)
    field = wait.until(EC.element_to_be_clickable(SEARCH_INPUT), message="네이버 지도 검색창을 찾지 못했습니다.")
    field.click()
    field.send_keys(Keys.CONTROL, "a")
    field.send_keys(Keys.BACKSPACE)
    field.send_keys(name)
    field.send_keys(Keys.ENTER)
    print(f"  검색창에 상호명 입력 후 Enter · {name}", flush=True)


def open_restaurant(driver, wait, name):
    wanted_name = normalized_restaurant_name(name)
    previous_place_id = detail_place_id(driver)
    mismatched_name = ""

    def matching_detail(browser):
        nonlocal mismatched_name
        place_id = detail_place_id(browser)
        if not place_id:
            return False

        headings = browser.find_elements(By.CSS_SELECTOR, "h1#_header")
        displayed_name = (headings[0].get_property("textContent") or "").strip() if headings else ""
        if normalized_restaurant_name(displayed_name) == wanted_name:
            return place_id
        if displayed_name and place_id != previous_place_id:
            mismatched_name = displayed_name
        return False

    def search_result(browser):
        browser.switch_to.default_content()
        check_access(browser)
        place_id = matching_detail(browser)
        if place_id:
            return place_id
        if switch_to_frame(browser, "searchIframe"):
            check_access(browser)
            return restaurant_link(browser, wanted_name)
        return False

    submit_search(driver, wait, name)
    try:
        result = wait.until(search_result, message="Enter 입력 후 상호명이 일치하는 검색 결과가 나타나지 않았습니다.")
        if isinstance(result, str):
            return result

        result.click()
        return wait.until(matching_detail, message="상세 패널에서 상호명 일치를 확인하지 못했습니다.")
    except TimeoutException as error:
        if mismatched_name and not is_renderer_timeout(error):
            raise TimeoutException(f"{error.msg} 열린 매장: {mismatched_name}") from error
        raise


def find_menu_tab(driver, wait, place_id):
    def detail_tabs(browser):
        if detail_place_id(browser) != place_id:
            return False
        return browser.find_elements(By.CSS_SELECTOR, 'a[role="tab"]')

    tabs = wait.until(detail_tabs, message="매장 상세 탭을 찾지 못했습니다.")
    tab = next(
        (item for item in tabs
         if item.get_dom_attribute("data-nlog-area") == MENU_TAB_AREA or item.text.strip() == "메뉴"),
        None,
    )
    if tab is None:
        raise MenuUnavailable("메뉴 탭이 없습니다.")
    return tab


def open_place_menu_tab(driver, wait, place_id, tab):
    if tab.get_dom_attribute("aria-selected") != "true":
        href = urlsplit(tab.get_dom_attribute("href") or "")
        match = PLACE_PATH.search(href.path)
        if (
            (href.netloc and href.hostname not in {"pcmap.place.naver.com", "m.place.naver.com"})
            or not match
            or match[1] != place_id
            or "menu" not in href.path.split("/")
        ):
            raise MenuUnavailable("플레이스 내부 메뉴 목록 링크를 확인하지 못했습니다.")
        driver.execute_script("arguments[0].scrollIntoView({block:'center', inline:'center'});", tab)
        tab.click()

    def first_menu_card(browser):
        if detail_place_id(browser) != place_id:
            return False
        path = browser.execute_script("return location.pathname;")
        if "menu" not in path.split("/"):
            selected_tabs = browser.find_elements(
                By.CSS_SELECTOR, f'a[data-nlog-area="{MENU_TAB_AREA}"][aria-selected="true"]'
            )
            if not selected_tabs:
                return False
        return next((card for card in browser.find_elements(By.CSS_SELECTOR, MENU_CARD)
                     if card.is_displayed()), False)

    return wait.until(first_menu_card, message="메뉴 탭에서 텍스트 메뉴 카드를 찾지 못했습니다.")


def is_order_menu_url(url):
    address = urlsplit(url)
    return (
        address.scheme == "https"
        and address.netloc == "m.booking.naver.com"
        and ORDER_MENU_PATH.fullmatch(address.path) is not None
    )


def collect_order_menu(driver, wait, place_id, url):
    map_window = driver.current_window_handle
    driver.switch_to.new_window("tab")
    order_window = driver.current_window_handle
    try:
        driver.get(url)

        def first_order_item(browser):
            check_access(browser)
            return next((card for card in browser.find_elements(By.CSS_SELECTOR, ORDER_MENU_CARD)
                         if card.is_displayed()), False)

        first_card = wait.until(first_order_item, message="네이버 주문 페이지에서 텍스트 메뉴를 찾지 못했습니다.")
        return collect_menu_items(driver, first_card, place_id, ORDER_MENU_CARD, ORDER_MENU_NAME, ORDER_MENU_PRICE)
    finally:
        try:
            driver.switch_to.window(order_window)
            driver.close()
        except NoSuchWindowException:
            pass
        finally:
            driver.switch_to.window(map_window)


def collect_restaurant_menus(driver, wait, place_id):
    tab = find_menu_tab(driver, wait, place_id)
    url = tab.get_property("href") or ""
    if is_order_menu_url(url):
        print("  네이버 주문 메뉴 열기", flush=True)
        return collect_order_menu(driver, wait, place_id, url)
    first_card = open_place_menu_tab(driver, wait, place_id, tab)
    return collect_menu_items(driver, first_card, place_id, MENU_CARD, MENU_NAME, PLACE_MENU_PRICE)


def collect_menu_items(driver, first_card, place_id, card_selector, name_selector, price_selector=""):
    panel = driver.execute_script("""
        for (let el = arguments[0].parentElement; el; el = el.parentElement) {
            if (/auto|scroll|overlay/.test(getComputedStyle(el).overflowY) &&
                el.scrollHeight > el.clientHeight) return el;
        }
        return document.scrollingElement;
    """, first_card)
    driver.execute_script("arguments[0].scrollTop = 0;", panel)
    menus = {}
    unchanged = 0

    while True:
        previous_count = len(menus)
        cards = driver.execute_script(r"""
            const [cardSelector, nameSelector, priceSelector] = arguments;
            return [...document.querySelectorAll(cardSelector)]
                .filter(card => card.getClientRects().length)
                .map(card => ({
                    name: card.querySelector(nameSelector)?.textContent.trim() ?? '',
                    price: priceSelector ? (card.querySelector(priceSelector)?.innerText.trim() ?? '') : '',
                    lines: card.innerText.split('\n').map(line => line.trim())
                }));
        """, card_selector, name_selector, price_selector)
        for card in cards:
            name = card["name"]
            if not name:
                continue
            price = card["price"] or next((line for line in card["lines"] if MENU_PRICE.fullmatch(line)), "")
            menus[(place_id, name, price)] = {
                "place_id": place_id, "menu_name": name, "price_raw": price,
            }

        before = driver.execute_script("""
            const panel = arguments[0];
            const previous = [panel.scrollTop, panel.scrollHeight];
            panel.scrollTop += Math.max(200, panel.clientHeight * 0.8);
            return previous;
        """, panel)
        sleep(0.5)
        after = driver.execute_script(
            "return [arguments[0].scrollTop, arguments[0].scrollHeight];", panel
        )
        if after == before and len(menus) == previous_count:
            unchanged += 1
            if unchanged == 3:
                return list(menus.values())
        else:
            unchanged = 0


def open_review_tab(driver, wait, place_id, *, latest_first=False):
    def clickable_review_tab(browser):
        if detail_place_id(browser) != place_id:
            return False
        for locator in (REVIEW_TAB, REVIEW_TAB_TEXT):
            for tab in browser.find_elements(*locator):
                if tab.is_displayed() and tab.is_enabled():
                    return tab
        return False

    tab = wait.until(clickable_review_tab, message="상세 패널에 리뷰 탭이 없습니다.")
    if tab.get_dom_attribute("aria-selected") != "true":
        driver.execute_script("arguments[0].scrollIntoView({block:'center', inline:'center'});", tab)
        tab.click()
        print("  리뷰 탭 클릭", flush=True)

    def loaded_review_count(browser):
        if detail_place_id(browser) != place_id:
            return False
        path = browser.execute_script("return location.pathname;")
        if "review" not in path.split("/"):
            return False
        loaded = count_cards(browser)
        expected = displayed_visitor_review_count(browser)
        return (loaded, expected) if loaded or expected == 0 else False

    loaded, expected = wait.until(loaded_review_count, message="리뷰 탭에서 방문자 리뷰 카드가 로딩되지 않았습니다.")
    if not latest_first or loaded == 0:
        return loaded, expected

    latest = wait.until(EC.presence_of_element_located(REVIEW_SORT_LATEST), message="최신순 정렬 옵션이 없습니다.")
    if latest.get_dom_attribute("aria-selected") != "true":
        previous_first = card_at(driver, 0)
        trigger = wait.until(EC.element_to_be_clickable(REVIEW_SORT_TRIGGER), message="리뷰 정렬 메뉴를 열 수 없습니다.")
        driver.execute_script("arguments[0].scrollIntoView({block:'center', inline:'center'});", trigger)
        trigger.click()
        wait.until(EC.element_to_be_clickable(REVIEW_SORT_LATEST), message="최신순 옵션을 선택할 수 없습니다.").click()

        def latest_review_count(browser):
            result = loaded_review_count(browser)
            if not result or not browser.find_elements(*REVIEW_SORT_LATEST_SELECTED):
                return False
            first = card_at(browser, 0)
            return result if first and first != previous_first else False

        loaded, expected = wait.until(latest_review_count, message="최신순 리뷰 목록이 로딩되지 않았습니다.")

    print("  리뷰 최신순 확인", flush=True)
    return loaded, expected


def displayed_visitor_review_count(driver):
    labels = driver.execute_script("""
        const root = document.getElementById('app-root') || document.body;
        if (!root) return [];
        const nodes = root.querySelectorAll('h1, h2, h3, h4, div, a, button, span, strong, [aria-label]');
        return [...nodes]
            .filter(node => !node.closest('#_review_list') && node.getClientRects().length)
            .flatMap(node => [node.textContent, node.getAttribute('aria-label')])
            .filter(text => text && text.length < 48 && text.includes('방문자'));
    """)
    counts = set()
    for label in labels:
        match = VISITOR_REVIEW_COUNT.fullmatch(label)
        if match:
            counts.add(int(match[1].replace(",", "")))
    return counts.pop() if len(counts) == 1 else None


def count_cards(driver):
    return driver.execute_script("return document.querySelectorAll(arguments[0]).length;", CARD_SELECTOR)


def card_at(driver, index):
    return driver.execute_script(
        "return document.querySelectorAll(arguments[0])[arguments[1]] || null;", CARD_SELECTOR, index
    )


def read_review(driver, wait, index, place_id, place_name, fallback_occurrences):
    card = card_at(driver, index)
    driver.execute_script("arguments[0].scrollIntoView({block:'center', behavior:'instant'});", card)
    sleep(0.3)
    card = card_at(driver, index)
    has_photo = bool(card.find_elements(By.CSS_SELECTOR, PHOTO_SELECTOR))
    expand_buttons = card.find_elements(By.CSS_SELECTOR, EXPAND_SELECTOR)

    if expand_buttons:
        expand_buttons[0].click()

        def expanded(browser):
            current_card = card_at(browser, index)
            return current_card and current_card.find_elements(By.CSS_SELECTOR, EXPANDED_SELECTOR)

        wait.until(expanded, message="리뷰 원문을 펼치지 못했습니다.")
        card = card_at(driver, index)

    bodies = card.find_elements(By.CSS_SELECTOR, BODY_SELECTOR)
    if not bodies:
        bodies = card.find_elements(By.CSS_SELECTOR, ".pui__vn15t2")
    text = bodies[0].text.strip() if bodies else ""

    dates = card.find_elements(By.CSS_SELECTOR, "time")
    date = dates[0].text.strip() if dates else ""
    date_key = (dates[0].get_dom_attribute("datetime") or date) if dates else ""
    review_id = card.get_dom_attribute("data-review-id")
    if review_id:
        key = f"{place_id}:{review_id}"
    else:
        content_key = text or f"card-index:{index}"
        key = hashlib.sha256(f"{place_id}\n{date_key}\n{content_key}".encode("utf-8")).hexdigest()
        fallback_occurrences[key] += 1
        occurrence = fallback_occurrences[key]
        if occurrence > 1:
            # Preserve the first card's existing key so earlier CSVs can be resumed.
            key = hashlib.sha256(f"{key}\n{occurrence}".encode("utf-8")).hexdigest()

    return {
        "place_id": place_id,
        "place_name": place_name,
        "review_key": key,
        "visit_date_raw": date,
        # NUL 문자는 PostgreSQL 텍스트에 저장할 수 없고 psql \copy를 실패시킨다.
        # review_key는 기존 CSV와 이어받을 수 있도록 원문 기준으로 계산하고, 저장 값에서만 제거한다.
        "review_text": text.replace("\x00", ""),
        "has_photo": has_photo,
        "collected_at": datetime.now(KST).isoformat(timespec="seconds"),
    }


def more_button(driver):
    check_access(driver)
    return next((button for button in driver.find_elements(*MORE_LOCATOR)
                 if button.is_displayed() and button.is_enabled()), None)


def collect_restaurant_reviews(driver, wait, name, writer, output, seen, saved_counts, more_limit, progress,
                               *, latest_first=False):
    progress.stage = "리뷰 탭"
    place_id = progress.place_id
    if saved_counts[place_id] >= MAX_REVIEWS_PER_PLACE:
        return "리뷰 상한 도달", f"기존 CSV에 이미 {saved_counts[place_id]:,}건 저장됨"

    total, progress.expected_reviews = open_review_tab(driver, wait, place_id, latest_first=latest_first)
    fallback_occurrences = Counter()
    clicks = 0

    while True:
        progress.stage = "리뷰 본문 수집"
        for index in range(progress.checked, min(total, MAX_REVIEWS_PER_PLACE)):
            review = read_review(driver, wait, index, place_id, name, fallback_occurrences)
            if review["review_key"] in seen:
                progress.duplicates += 1
            else:
                writer.writerow(review)
                seen.add(review["review_key"])
                saved_counts[place_id] += 1
                progress.saved += 1
            progress.checked += 1
            if saved_counts[place_id] >= MAX_REVIEWS_PER_PLACE:
                break

        output.flush()
        print(
            f"  확인한 카드 {progress.checked}건 · 새로 저장 {progress.saved}건"
            f" · 중복 제외 {progress.duplicates}건",
            flush=True,
        )

        if progress.checked >= MAX_REVIEWS_PER_PLACE or saved_counts[place_id] >= MAX_REVIEWS_PER_PLACE:
            return "리뷰 상한 도달", f"매장당 리뷰 수집 상한 ({MAX_REVIEWS_PER_PLACE:,}건) 도달"

        progress.stage = "목록 더보기"
        if more_button(driver) is None:
            return None
        if more_limit is not None and clicks >= more_limit:
            return "일부만 수집", f"설정한 더보기 횟수 도달 ({clicks}회)"

        sleep(MORE_CLICK_DELAY_SECONDS)
        wait.until(more_button, message="목록 더보기 버튼을 클릭할 수 없습니다.").click()
        clicks += 1

        def new_review_count(browser):
            check_access(browser)
            count = count_cards(browser)
            return count if count > progress.checked else False

        total = wait.until(new_review_count, message="더보기 이후 새 리뷰를 확인하지 못했습니다.")


def restaurants_from_csv(path):
    with path.open(encoding="utf-8-sig", newline="") as source:
        reader = csv.DictReader(source)
        if "place_name" not in (reader.fieldnames or []):
            raise ValueError("카카오 CSV에 place_name 열이 없습니다.")
        restaurants = []
        for row in reader:
            name = (row.get("place_name") or "").strip()
            if name:
                restaurants.append(name)
    return restaurants


def existing_reviews(path):
    if not path.exists() or path.stat().st_size == 0:
        return set(), Counter(), True
    with path.open(encoding="utf-8-sig", newline="") as source:
        reader = csv.DictReader(source)
        if reader.fieldnames != list(COLUMNS):
            raise ValueError(f"CSV 열 구성이 다릅니다. --output으로 새 파일을 지정해주세요. {path}")
        seen = set()
        saved_counts = Counter()
        for row in reader:
            if row["review_key"] and row["place_id"]:
                seen.add(row["review_key"])
                saved_counts[row["place_id"]] += 1
        return seen, saved_counts, False


def existing_menus(path):
    if not path.exists() or path.stat().st_size == 0:
        return set(), True
    with path.open(encoding="utf-8-sig", newline="") as source:
        reader = csv.DictReader(source)
        if reader.fieldnames != list(MENU_COLUMNS):
            raise ValueError(f"메뉴 CSV 열 구성이 다릅니다. --menu-output으로 새 파일을 지정해주세요. {path}")
        return {tuple(row[column] for column in MENU_COLUMNS) for row in reader}, False


def log_needs_header(path):
    if not path.exists() or path.stat().st_size == 0:
        return True
    with path.open(encoding="utf-8-sig", newline="") as source:
        if next(csv.reader(source), None) != list(LOG_COLUMNS):
            raise ValueError(f"로그 CSV 열 구성이 다릅니다. --log로 새 파일을 지정해주세요. {path}")
    return False


def record_event(log_writer, log_output, name, progress, event, reason):
    if progress.expected_reviews is not None:
        reason = f"{reason} · 표시된 방문자 리뷰 총수 {progress.expected_reviews:,}건"
    log_writer.writerow({
        "logged_at": datetime.now(KST).isoformat(timespec="seconds"),
        "place_name": name,
        "place_id": progress.place_id,
        "event": event,
        "stage": progress.stage,
        "reason": reason,
        "reviews_read": progress.checked,
        "reviews_saved": progress.saved,
        "duplicates_skipped": progress.duplicates,
    })
    log_output.flush()


def record_review_count(log_writer, log_output, name, progress):
    if progress.expected_reviews is None:
        event = "리뷰 총수 확인 불가"
        message = "화면에서 방문자 리뷰 총수를 확인하지 못했습니다."
    else:
        event = "리뷰 수 일치" if progress.checked == progress.expected_reviews else "리뷰 수 불일치"
        message = f"확인한 카드 {progress.checked:,}건"

    record_event(log_writer, log_output, name, progress, event, message)
    if progress.expected_reviews is not None:
        message = f"표시 {progress.expected_reviews:,}건 · {message}"
    print(f"  {event} · {message}", flush=True)


def main():
    parser = argparse.ArgumentParser(description="네이버 플레이스 메뉴와 방문자 리뷰를 각 CSV에 저장합니다.")
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--restaurant", action="append", metavar="상호명", help="반복해서 매장명을 지정합니다.")
    source.add_argument("--kakao-csv", type=Path, help="카카오 API로 수집한 매장 CSV")
    parser.add_argument("--start-row", type=int, default=1, help="매장 목록의 시작 번호 (첫 매장이 1)")
    parser.add_argument("--limit", type=int, help="처리할 최대 매장 수")
    parser.add_argument("--max-more-clicks", type=int, help="매장별 목록 더보기 최대 클릭 수")
    parser.add_argument("--latest-first", action="store_true", help="최신순 정렬이 확인된 방문자 리뷰를 수집")
    parser.add_argument("--output", type=Path, default=DEFAULT_CSV, help="리뷰 CSV 저장 경로")
    parser.add_argument("--menu-output", type=Path, default=DEFAULT_MENU_CSV, help="메뉴 CSV 저장 경로")
    parser.add_argument("--log", type=Path, default=DEFAULT_LOG, help="건너뜀 및 중복 제외 로그 CSV 경로")
    args = parser.parse_args()

    if args.start_row < 1:
        parser.error("--start-row는 1 이상이어야 합니다.")
    if args.limit is not None and args.limit < 1:
        parser.error("--limit은 1 이상이어야 합니다.")
    if args.max_more_clicks is not None and args.max_more_clicks < 0:
        parser.error("--max-more-clicks는 0 이상이어야 합니다.")
    if len({path.resolve() for path in (args.output, args.menu_output, args.log)}) != 3:
        parser.error("리뷰, 메뉴, 로그 CSV는 각각 다른 파일이어야 합니다.")

    if args.kakao_csv is not None:
        restaurants = restaurants_from_csv(args.kakao_csv)
    else:
        restaurants = args.restaurant or [DEFAULT_RESTAURANT]
    start_index = args.start_row - 1
    stop_index = None if args.limit is None else start_index + args.limit
    batch = restaurants[start_index:stop_index]
    if not batch:
        parser.error("설정한 시작 번호에 수집할 매장이 없습니다.")

    for path in (args.output, args.menu_output, args.log):
        path.parent.mkdir(parents=True, exist_ok=True)
    seen, saved_counts, write_header = existing_reviews(args.output)
    seen_menus, write_menu_header = existing_menus(args.menu_output)
    write_log_header = log_needs_header(args.log)
    with (
        ExitStack() as browser_session,
        args.output.open("a", encoding="utf-8-sig", newline="") as output,
        args.menu_output.open("a", encoding="utf-8-sig", newline="") as menu_output,
        args.log.open("a", encoding="utf-8-sig", newline="") as log_output,
    ):
        writer = csv.DictWriter(output, fieldnames=COLUMNS)
        menu_writer = csv.DictWriter(menu_output, fieldnames=MENU_COLUMNS)
        log_writer = csv.DictWriter(log_output, fieldnames=LOG_COLUMNS)
        if write_header:
            writer.writeheader()
            output.flush()
        if write_menu_header:
            menu_writer.writeheader()
            menu_output.flush()
        if write_log_header:
            log_writer.writeheader()
            log_output.flush()

        def collect_place(driver, wait, name, progress):
            progress.place_id = open_restaurant(driver, wait, name)
            print(f"  상세 패널 열림 · 네이버 매장 ID {progress.place_id}", flush=True)
            progress.stage = "메뉴 수집"
            try:
                menus = collect_restaurant_menus(driver, browser_wait(driver, timeout=25), progress.place_id)
                if not menus:
                    raise MenuUnavailable("읽을 수 있는 텍스트 메뉴가 없습니다.")
            except (MenuUnavailable, TimeoutException, ElementClickInterceptedException,
                    ElementNotInteractableException, StaleElementReferenceException) as error:
                if isinstance(error, TimeoutException) and is_renderer_timeout(error):
                    raise
                reason = error.msg if isinstance(error, WebDriverException) else str(error)
                reason = reason or type(error).__name__
                record_event(log_writer, log_output, name, progress, "메뉴 건너뜀", reason)
                print(f"  메뉴 건너뜀 · {reason}", flush=True)
            else:
                saved = 0
                for menu in menus:
                    key = tuple(menu[column] for column in MENU_COLUMNS)
                    if key not in seen_menus:
                        menu_writer.writerow(menu)
                        seen_menus.add(key)
                        saved += 1
                menu_output.flush()
                print(f"  메뉴 {len(menus)}개 확인 · 새로 저장 {saved}개", flush=True)

            return collect_restaurant_reviews(
                driver, wait, name, writer, output, seen, saved_counts, args.max_more_clicks, progress,
                latest_first=args.latest_first,
            )

        driver = start_browser(browser_session)
        wait = browser_wait(driver)
        print(f"대상 매장: {args.start_row}~{start_index + len(batch)}번 / 전체 {len(restaurants)}곳", flush=True)
        for row_number, name in enumerate(batch, start=args.start_row):
            print(f"\n[{row_number}/{len(restaurants)}] {name} 검색", flush=True)
            progress = CollectionProgress()
            first_attempt_checked = 0
            retried = False
            try:
                processed = row_number - args.start_row
                if processed and processed % BROWSER_RESTART_INTERVAL == 0:
                    progress.stage = "브라우저 재시작"
                    print(f"  매장 {processed:,}곳 처리 · Chrome을 종료하고 새로 엽니다.", flush=True)
                    browser_session.close()
                    driver = start_browser(browser_session)
                    wait = browser_wait(driver)
                    progress.stage = "매장 검색"

                try:
                    result = collect_place(driver, wait, name, progress)
                except TimeoutException as error:
                    output.flush()
                    first_attempt_checked = progress.checked
                    record_event(log_writer, log_output, name, progress, "재시도", error.msg or "대기 시간 초과")
                    print(f"  대기 시간 초과 · {name} 재시도 (1회)", flush=True)
                    progress.stage = "브라우저 복구"
                    driver = recover_browser(driver, browser_session)
                    wait = browser_wait(driver)
                    progress = CollectionProgress()
                    retried = True
                    result = collect_place(driver, wait, name, progress)

                if result:
                    event, reason = result
                    record_event(log_writer, log_output, name, progress, event, reason)
                    print(f"  {reason}", flush=True)
                else:
                    if retried:
                        record_event(log_writer, log_output, name, progress, "재시도 성공", "리뷰 목록 처리 완료")
                    record_review_count(log_writer, log_output, name, progress)
                    print("  목록 더보기 종료", flush=True)
            except (AccessLimited, KeyboardInterrupt) as error:
                reason = str(error) or "사용자가 실행을 중단했습니다."
                record_event(log_writer, log_output, name, progress, "전체 중단", reason)
                print(reason, flush=True)
                break
            except (TimeoutException, ElementClickInterceptedException, ElementNotInteractableException,
                    StaleElementReferenceException) as error:
                reason = error.msg or type(error).__name__
                if progress.stage in {"브라우저 복구", "브라우저 재시작"} or is_renderer_timeout(error):
                    record_event(log_writer, log_output, name, progress, "전체 중단", reason)
                    print(f"  브라우저 응답이 복구되지 않아 전체 수집을 종료합니다. · {reason}", flush=True)
                    break
                event = "일부만 수집" if progress.checked or first_attempt_checked else "매장 건너뜀"
                record_event(log_writer, log_output, name, progress, event, reason)
                print(f"  {event} · {reason}", flush=True)
            except WebDriverException as error:
                reason = error.msg or type(error).__name__
                record_event(log_writer, log_output, name, progress, "전체 중단", reason)
                print(f"  브라우저 연결 오류로 종료 · {reason}", flush=True)
                break
            finally:
                output.flush()
                if progress.duplicates:
                    record_event(log_writer, log_output, name, progress, "중복 제외", "이미 저장된 review_key")

    print(f"\nCSV 위치: {args.output.resolve()}")
    print(f"메뉴 CSV 위치: {args.menu_output.resolve()}")
    print(f"건너뜀 로그: {args.log.resolve()}")


if __name__ == "__main__":
    main()
