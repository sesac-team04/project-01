"""팀 DB의 샘플 리뷰에서 review_key, keyword를 추출해 엑셀에 저장한다."""

import argparse
import json
from collections import Counter
from collections.abc import Iterable
from functools import lru_cache
from itertools import chain
from pathlib import Path
from tempfile import TemporaryDirectory
from xml.sax.saxutils import escape
from zipfile import ZIP_DEFLATED, ZipFile

from kiwipiepy import Kiwi
from sqlalchemy import text

from app.rag.query.matching import normalize
from data.sql.db import get_engine

STOPWORDS = {
    "곳", "때", "수", "정도", "부분", "경우",
    "처음", "이번", "다음", "오늘", "어제", "올해",
}
NOUN_TAGS = {"NNG", "NNP"}
PROJECT_ROOT = Path(__file__).resolve().parents[1]
MENU_ALIASES_PATH = PROJECT_ROOT / "dictionaries" / "menu_aliases.json"
DEFAULT_OUTPUT = PROJECT_ROOT / "outputs" / "review_keywords_sample.xlsx"


@lru_cache(maxsize=1)
def prepare_extractor() -> tuple[Kiwi, dict[str, str]]:
    rules = json.loads(MENU_ALIASES_PATH.read_text(encoding="utf-8"))
    families = {}
    for name, variants in rules.items():
        spellings = frozenset(normalize(term) for term in (name, *variants))
        families.setdefault(spellings, normalize(name))

    memberships = Counter(term for spellings in families for term in spellings)
    aliases = {}
    kiwi = Kiwi()
    for spellings, representative in families.items():
        if any(memberships[term] > 1 for term in spellings):
            continue
        for term in sorted(spellings):
            aliases[term] = representative
            if len(term) > 1 and term.replace(" ", "").isalpha():
                kiwi.add_user_word(term, tag="NNG", score=3.0)

    return kiwi, aliases


def extract_keywords(review_text: str) -> list[str]:
    """한 리뷰에서 추출한 키워드를 처음 나온 순서대로 반환한다."""
    kiwi, aliases = prepare_extractor()
    keywords = []
    for token in kiwi.tokenize(review_text):
        if token.tag in NOUN_TAGS:
            word = normalize(token.form)
            keywords.append(aliases.get(word, word))
    return list(dict.fromkeys(word for word in keywords if word not in STOPWORDS))


def save_xlsx(output: Path, rows: Iterable[tuple[str, str]]) -> int:
    """추가 패키지 없이 두 텍스트 열을 담은 엑셀 파일을 저장한다."""
    spreadsheet_ns = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
    relationships_ns = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    package_relationships_ns = "http://schemas.openxmlformats.org/package/2006/relationships"

    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output.parent) as temp_dir:
        temporary_output = Path(temp_dir) / output.name
        with ZipFile(temporary_output, "w", ZIP_DEFLATED) as workbook:
            workbook.writestr("[Content_Types].xml", """\
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
  <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
  <Default Extension="xml" ContentType="application/xml"/>
  <Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>
  <Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>
</Types>""")
            workbook.writestr("_rels/.rels", f"""\
<Relationships xmlns="{package_relationships_ns}">
  <Relationship Id="rId1" Type="{relationships_ns}/officeDocument" Target="xl/workbook.xml"/>
</Relationships>""")
            workbook.writestr("xl/workbook.xml", f"""\
<workbook xmlns="{spreadsheet_ns}" xmlns:r="{relationships_ns}">
  <sheets><sheet name="review_keywords" sheetId="1" r:id="rId1"/></sheets>
</workbook>""")
            workbook.writestr("xl/_rels/workbook.xml.rels", f"""\
<Relationships xmlns="{package_relationships_ns}">
  <Relationship Id="rId1" Type="{relationships_ns}/worksheet" Target="worksheets/sheet1.xml"/>
</Relationships>""")
            with workbook.open("xl/worksheets/sheet1.xml", "w") as sheet:
                sheet.write(f'<worksheet xmlns="{spreadsheet_ns}"><sheetData>'.encode("utf-8"))
                for row_number, row in enumerate(chain([("review_key", "keyword")], rows), start=1):
                    if row_number > 1_048_576:
                        raise ValueError("엑셀 시트의 행 한도를 넘었습니다. --limit 값을 줄여 주세요.")
                    cells = "".join(
                        f'<c r="{column}{row_number}" t="inlineStr">'
                        f'<is><t xml:space="preserve">{escape(value)}</t></is></c>'
                        for column, value in zip("AB", row)
                    )
                    sheet.write(f'<row r="{row_number}">{cells}</row>'.encode("utf-8"))
                sheet.write(b"</sheetData></worksheet>")
        temporary_output.replace(output)
    return row_number - 1


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--limit", type=int, default=20, help="샘플 리뷰 수")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT, help="저장할 .xlsx 경로")
    args = parser.parse_args()
    if args.limit < 1:
        parser.error("--limit은 1 이상이어야 합니다.")
    if args.output.suffix.lower() != ".xlsx":
        parser.error("--output 경로의 확장자는 .xlsx여야 합니다.")

    query = text("""
        SELECT review_key, review_text
        FROM naver.reviews
        WHERE NULLIF(btrim(review_text), '') IS NOT NULL
        ORDER BY md5(review_key || 'kiwi-keywords-v0'), review_key
        LIMIT :limit
    """)
    with get_engine().connect() as connection:
        reviews = connection.execute(query, {"limit": args.limit}).all()

    rows = (
        (review_key, keyword)
        for review_key, review_text in reviews
        for keyword in extract_keywords(review_text)
    )
    row_count = save_xlsx(args.output, rows)
    print(f"{row_count:,}개 키워드 행 저장 · {args.output.resolve()}")


if __name__ == "__main__":
    main()
