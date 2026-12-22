import csv
import re
from io import BytesIO, StringIO
from zipfile import ZipFile

import openpyxl
import phonenumbers as pn


def parse_table(data: bytes, excel: bool):
    if excel:
        with ZipFile(BytesIO(data)) as z:
            if sum(i.file_size for i in z.infolist()) > 16_000_000:
                raise ValueError("Workbook too large")
        book = openpyxl.load_workbook(
            BytesIO(data), read_only=True, data_only=True, keep_links=False
        )
        sheet = book.worksheets[0]
        sheet.reset_dimensions()
        source = sheet.values
    else:
        content = data.decode("utf-8-sig")
        source = csv.reader(
            StringIO(content),
            delimiter="\t" if "\t" in content.partition("\n")[0] else ",",
        )
    rows = []
    for n, values in enumerate(source):
        if n > 2000 or len(values) > 50:
            raise ValueError("Use up to 2,000 rows and 50 columns.")
        row = [str(v if v is not None else "").strip() for v in values]
        if not any(row):
            continue
        if any(len(v) > 500 for v in row):
            raise ValueError(
                f"Row {n + 1} contains a value longer than 500 characters."
            )
        rows.append(row)
    if len(rows) < 2:
        raise ValueError("Add column headings and at least one guest.")
    headers = rows.pop(0)
    while headers and not headers[-1]:
        headers.pop()
    if len(set(headers)) != len(headers) or any(
        not x or re.search(r"[{}\r\n]", x) for x in headers
    ):
        raise ValueError(
            "Use unique, nonempty column headings without braces or line breaks."
        )
    if any(any(row[len(headers) :]) for row in rows):
        raise ValueError("Some values have no column heading.")
    return [dict(zip(headers, row + [""] * len(headers))) for row in rows]


def phone_number(value: str, region: str | None):
    if not re.fullmatch(r"\+?[\d ()\-.]+", value):
        return None
    try:
        number = pn.parse(value, region)
        if pn.is_valid_number(number):
            return pn.format_number(number, pn.PhoneNumberFormat.E164)
    except pn.NumberParseException:
        pass
    return None
