import os
import re
import secrets
from functools import partial
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.middleware.trustedhost import TrustedHostMiddleware

from delivery import Queue
from document import Box, build, dimensions
from guests import parse_table, phone_number

ROOT = Path(__file__).resolve().parent
DATA = Path(os.getenv("INVITER_HOME", ROOT / ".inviter"))
DATA.mkdir(mode=0o700, parents=True, exist_ok=True)
app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])


@app.middleware("http")
async def guard(req: Request, call_next):
    if req.method != "GET" and (
        req.headers.get("x-inviter") != "1"
        or req.headers.get("sec-fetch-site", "same-origin") != "same-origin"
    ):
        return Response(status_code=403)
    if int(req.headers.get("content-length", 0)) > 26_000_000:
        return Response(status_code=413)
    res = await call_next(req)
    res.headers.update(
        {
            "Cache-Control": "no-store",
            "X-Frame-Options": "DENY",
            "X-Content-Type-Options": "nosniff",
            "Referrer-Policy": "no-referrer",
        }
    )
    return res


def fail(reason):
    raise HTTPException(422, str(reason))


def read_pdf(doc: str):
    if doc == "sample":
        return (ROOT / "sample.pdf").read_bytes()
    if not re.fullmatch("[0-9a-f]{32}", doc) or not (DATA / doc).is_file():
        fail("Upload the invitation again.")
    return (DATA / doc).read_bytes()


@app.post("/api/upload")
async def upload(req: Request):
    data = await req.body()
    if len(data) > 25_000_000 or not data.startswith(b"%PDF-"):
        fail("Choose a PDF up to 25 MB.")
    try:
        sizes = dimensions(data)
    except Exception:  # noqa: BLE001 - present a stable error for malformed uploads
        fail("Choose a readable, unlocked PDF with up to 50 standard-size pages.")
    key = secrets.token_hex(16)
    (DATA / key).write_bytes(data)
    return {"doc": key, "sizes": sizes}


@app.post("/api/import")
async def guests(req: Request, excel: bool = False):
    data = await req.body()
    if len(data) > 3_000_000:
        fail("Guest file exceeds 3 MB.")
    try:
        return parse_table(data, excel)
    except UnicodeError:
        fail("Save the CSV as UTF-8.")
    except ValueError as e:
        fail(e)
    except Exception:  # noqa: BLE001 - present a stable error for malformed uploads
        fail("Use a valid UTF-8 CSV or XLSX file.")


@app.post("/api/phones")
def validate(numbers: list[str], region: str = "IN"):
    return [phone_number(x, region or None) for x in numbers]


class Design(BaseModel):
    doc: str
    boxes: list[Box] = Field(max_length=100)
    rows: list[dict[str, str]] = Field(min_length=1, max_length=2000)


@app.post("/api/render")
def render(design: Design, page: int | None = None):
    data = read_pdf(design.doc)
    try:
        if page is not None or len(design.rows) == 1:
            result = build(data, design.boxes, design.rows[0], page)
            return Response(
                result,
                media_type="image/png" if page is not None else "application/pdf",
            )
        out = BytesIO()
        with ZipFile(out, "w") as z:
            for i, row in enumerate(design.rows, 1):
                if out.tell() > 150_000_000:
                    fail("Export fewer guests at a time (150 MB limit).")
                try:
                    z.writestr(f"invitation-{i:04}.pdf", build(data, design.boxes, row))
                except ValueError as e:
                    fail(f"Guest {i} — {e}")
        return Response(out.getvalue(), media_type="application/zip")
    except ValueError as e:
        fail(e)
    except (IndexError, RuntimeError):
        fail("Could not render this page. Check the PDF and fields.")


# delivery routes
queue = Queue(DATA)


class Batch(Design):
    phone: str
    message: str = Field(max_length=1000)
    approved: bool


@app.get("/api/status")
def status():
    return queue.state()


@app.post("/api/stop")
def stop():
    queue.cancel.set()
    return queue.state()


@app.post("/api/link")
def link():
    try:
        queue.start([])
    except ValueError as e:
        fail(e)
    return queue.state()


class Resolution(BaseModel):
    phone: str
    sent: bool


@app.post("/api/resolve")
def resolve(result: Resolution):
    try:
        queue.resolve(result.phone, result.sent)
    except ValueError as e:
        fail(e)
    return queue.state()


def personalize(message, row):
    def replace(m):
        key = m[1]
        if not row.get(key, "").strip():
            raise ValueError(f"Missing message field {key}.")
        return row[key]

    if re.search(r"[{}]", re.sub(r"\{\{([^{}]+)\}\}", "", message)):
        raise ValueError("Use {{column}} for each field.")
    caption = re.sub(r"\{\{([^{}]+)\}\}", replace, message)
    if len(caption) > 1000:
        raise ValueError("Shorten the caption to 1,000 characters.")
    return caption


@app.post("/api/start")
def start(batch: Batch):
    if (
        not batch.approved
        or not batch.boxes
        or batch.doc == "sample"
        or len(batch.rows) > 15
    ):
        fail("Approve up to 15 guests with your own PDF.")
    data = read_pdf(batch.doc)
    jobs = []
    try:
        for row in batch.rows:
            number = phone_number(row.get(batch.phone, ""), "IN")
            if not number:
                fail("Invalid number.")
            caption = personalize(batch.message, row)
            make = partial(build, data, batch.boxes, row)
            make()
            jobs.append((number, caption, make))
        queue.start(jobs)
    except (ValueError, IndexError) as e:
        fail(e)
    return queue.state()


app.mount("/fonts", StaticFiles(directory=ROOT / "fonts"))
app.mount("/", StaticFiles(directory=ROOT / "dist", html=True, check_dir=False))
