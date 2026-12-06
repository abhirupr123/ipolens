"""Turn a CSV or XLSX upload into page text the extractors can cite.

A CSV is stored as its own text. A spreadsheet has no stable page text, so
each sheet is rendered to one page: a header line and rows joined by ` | `.
Citations point at that rendering. The rendering is deterministic, so the
same workbook cites the same characters.
"""

from io import BytesIO

from ipolens.errors import PermanentJobError
from ipolens.parsing import ParsedPage, parse_pdf


def parse_upload(data: bytes, *, ocr: object, min_text_chars: int) -> list[ParsedPage]:
    if data.startswith(b"%PDF"):
        return parse_pdf(data, ocr=ocr, min_text_chars=min_text_chars)  # type: ignore[arg-type]
    if data[:2] == b"PK":
        return parse_xlsx(data)
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        raise PermanentJobError("file is not a PDF, CSV, or XLSX") from exc
    return parse_csv_text(text)


def parse_csv_text(text: str) -> list[ParsedPage]:
    normalised = text.replace("\x00", "").replace("\r\n", "\n").replace("\r", "\n")
    if not normalised.strip():
        raise PermanentJobError("CSV is empty")
    return [
        ParsedPage(
            page_number=1,
            text=normalised,
            extraction_method="tabular",
            ocr_engine=None,
            image_count=0,
            width=None,
            height=None,
        )
    ]


def parse_xlsx(data: bytes) -> list[ParsedPage]:
    try:
        from openpyxl import load_workbook
    except ImportError as exc:
        raise PermanentJobError("openpyxl is not installed") from exc
    try:
        workbook = load_workbook(BytesIO(data), data_only=False, read_only=True)
    except Exception as exc:
        raise PermanentJobError(f"unreadable spreadsheet: {exc}") from exc
    pages: list[ParsedPage] = []
    try:
        for index, sheet in enumerate(workbook.worksheets, start=1):
            lines = [f"Sheet: {sheet.title}"]
            for row in sheet.iter_rows(values_only=True):
                cells = [_cell(value) for value in row]
                if not any(cell.strip() for cell in cells):
                    continue
                lines.append(" | ".join(cell.strip() for cell in cells))
            text = "\n".join(lines)
            pages.append(
                ParsedPage(
                    page_number=index,
                    text=text,
                    extraction_method="tabular",
                    ocr_engine=None,
                    image_count=0,
                    width=None,
                    height=None,
                )
            )
    finally:
        workbook.close()
    if not pages:
        raise PermanentJobError("spreadsheet has no sheets")
    return pages


def _cell(value: object) -> str:
    if value is None:
        return ""
    return str(value)
