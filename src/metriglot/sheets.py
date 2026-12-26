"""Spreadsheets that come in with a question, and results that go out as one."""

from __future__ import annotations

import csv
import io
import re
from collections.abc import Iterable
from datetime import date, datetime, time
from decimal import Decimal, InvalidOperation
from typing import Literal
from zipfile import BadZipFile, ZipFile

from openpyxl import Workbook, load_workbook
from openpyxl.cell import WriteOnlyCell
from openpyxl.styles import Font
from openpyxl.utils import get_column_letter
from pydantic import BaseModel, ConfigDict, Field

from .i18n import MetriglotError

ROWS, COLUMNS, CELL = 2000, 30, 200
UNPACKED = 100 * 1024 * 1024  # a small file can unpack to a huge one
NUMBER = re.compile(r"\(?[-+]?[¥￥$€£]?\s?[-+]?(\d{1,3}(,\d{3})+|\d+)?(\.\d+)?\s?(%|万|亿)?元?\)?")
FACTORS = {"%": Decimal("0.01"), "万": Decimal(10_000), "亿": Decimal(100_000_000)}
DATE = re.compile(r"(\d{4})[-/.年](\d{1,2})[-/.月](\d{1,2})日?")
FORMATS = {
    "integer": "#,##0",
    "number": "#,##0.##",
    "currency": "#,##0.00",
    "percent": "0.0%",
    "date": "yyyy-mm-dd",
}


def read_sheet(name: str, content: bytes) -> dict:
    """The first sheet with something in it: `columns`, `rows`, and `truncated` if there is more."""
    try:
        if content[:2] == b"PK":
            lines = _excel(content)
        elif content[:4] == b"\xd0\xcf\x11\xe0":
            raise ValueError("old .xls file")
        else:
            lines = _text(content)
        # Titles above the table fill only one cell.
        width = max((len([c for c in line if c not in (None, "")]) for line in lines), default=0)
        while lines and len([c for c in lines[0] if c not in (None, "")]) < min(width, 2):
            lines.pop(0)
        if len(lines) < 2:
            raise ValueError("no rows")
    except (ValueError, KeyError, BadZipFile, csv.Error, OSError) as e:
        raise MetriglotError("FILE_NOT_READ", name=name) from e
    head, *body = lines
    used = [i for i in range(len(head)) if any(line[i] not in (None, "") for line in lines)]
    truncated = len(body) > ROWS or len(used) > COLUMNS
    columns, cells = [], []
    for n, i in enumerate(used[:COLUMNS], 1):
        kind, values = _typed([line[i] for line in body[:ROWS]])
        label = _plain(head[i]) or get_column_letter(i + 1)
        column = {"name": f"c{n}", "label": label, "type": kind}
        if kind == "number" and any("%" in str(line[i]) for line in body[:ROWS]):
            column["format"] = "percent"
        columns.append(column)
        cells.append(values)
    names = [c["name"] for c in columns]
    rows = [dict(zip(names, row, strict=True)) for row in zip(*cells, strict=True)]
    return {"columns": columns, "rows": rows, "truncated": truncated}


def _excel(content: bytes) -> list[list]:
    if sum(f.file_size for f in ZipFile(io.BytesIO(content)).infolist()) > UNPACKED:
        raise ValueError("too large")
    book = load_workbook(io.BytesIO(content), read_only=True, data_only=True)
    try:
        for sheet in book.worksheets:
            if lines := _lines(sheet.iter_rows(max_col=200, values_only=True)):
                return lines
    finally:
        book.close()
    return []


def _text(content: bytes) -> list[list]:
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = content.decode("gb18030")  # what Excel in China writes. Raises a ValueError, too
    if "\0" in text:
        raise ValueError("not text")
    first = next((line for line in text.splitlines() if line.strip()), "")
    delimiter = max("\t,;", key=first.count)
    return _lines(csv.reader(io.StringIO(text), delimiter=delimiter))


def _lines(found: Iterable) -> list[list]:
    """Rows of equal length, without empty ones. One more than wanted shows that there are more."""
    lines = []
    for line in found:
        if any(c not in (None, "") for c in line):
            lines.append(list(line))
        if len(lines) > ROWS + 20:
            break
    width = max(map(len, lines), default=0)
    return [line + [None] * (width - len(line)) for line in lines]


def _typed(values: list) -> tuple[str, list]:
    """Numbers and dates if all cells are, otherwise text."""
    filled = [v for v in values if v not in (None, "")]
    for kind, parse in (("number", _number), ("date", _date)):
        if filled and all(parse(v) is not None for v in filled):
            return kind, [None if v in (None, "") else parse(v) for v in values]
    return "string", [_plain(v) or None for v in values]


def _number(value: object) -> int | float | None:
    if isinstance(value, bool) or isinstance(value, date | time):
        return None
    if isinstance(value, int | float):
        return value
    text = str(value).strip()
    # 007 is a number of something, not an amount.
    if not NUMBER.fullmatch(text) or re.match(r"0\d", text):
        return None
    unit = next((u for u in FACTORS if u in text), "")
    digits = re.sub(r"[^\d.\-]", "", text)
    try:
        number = Decimal(digits) * FACTORS.get(unit, 1)
    except InvalidOperation:
        return None
    if text.startswith("(") and text.endswith(")"):  # accountants write losses like this
        number = -number
    return int(number) if number == number.to_integral_value() else float(number)


def _date(value: object) -> str | None:
    if isinstance(value, datetime | date):
        return value.isoformat()[:10]
    found = DATE.fullmatch(str(value).strip())
    try:
        return date(*map(int, found.groups())).isoformat() if found else None
    except ValueError:
        return None


def _plain(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, datetime | date):
        return value.isoformat()[:10]
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    return " ".join(str(value).split())[:CELL]


class SheetColumn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    label: str = Field(max_length=200)
    format: Literal["text", "integer", "number", "currency", "percent", "date"] = "text"


class SheetBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str = Field(max_length=200)
    columns: list[SheetColumn] = Field(min_length=1, max_length=100)
    rows: list[list[str | int | float | bool | None]] = Field(max_length=5000)


def write_sheet(body: SheetBody) -> bytes:
    book = Workbook(write_only=True)
    # Characters that the name of a sheet must not have.
    title = re.sub(r"[\\/*?:\[\]\x00-\x1f']", " ", body.title).strip()[:31]
    sheet = book.create_sheet(title or "Metriglot")
    sheet.freeze_panes = "A2"
    for i, c in enumerate(body.columns):
        longest = max([len(str(r[i])) for r in body.rows[:200] if i < len(r)], default=0)
        wide = sum(2 if ord(x) > 0x2E80 else 1 for x in c.label)
        width = min(40, max(10, wide, longest) + 3)
        sheet.column_dimensions[get_column_letter(i + 1)].width = width

    def cell(value: object, kind: str, bold: bool = False) -> WriteOnlyCell:
        if kind == "date" and isinstance(value, str):
            try:
                value = date.fromisoformat(value[:10])
            except ValueError:
                pass
        if isinstance(value, str):
            value = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", value)
        out = WriteOnlyCell(sheet, value)
        if isinstance(value, str):
            out.data_type = "s"  # text that starts with = must not become a formula
        elif kind in FORMATS:
            out.number_format = FORMATS[kind]
        if bold:
            out.font = Font(bold=True)
        return out

    sheet.append([cell(c.label, "text", bold=True) for c in body.columns])
    for row in body.rows:
        kinds = [c.format for c in body.columns]
        sheet.append([cell(v, k) for v, k in zip(row, kinds, strict=False)])
    out = io.BytesIO()
    book.save(out)
    return out.getvalue()
