import base64
import re
import secrets
from io import BytesIO
from pathlib import Path
from typing import Annotated
from zipfile import ZipFile

import httpx
from fastapi import FastAPI, HTTPException, Query, Request, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, RootModel, StringConstraints
from starlette.middleware.trustedhost import TrustedHostMiddleware

import storage as db
from accounts import authenticate, routes, sender
from dispatch import dispatch, file_name, read_pdf
from document import Box, build, dimensions
from guests import parse_table, phone_number
from gujarati import spell

ROOT = Path(__file__).resolve().parent
app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
app.include_router(routes)
if not db.cloud:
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
    if req.url.path.startswith("/api/") and not req.url.path.startswith("/api/auth/"):
        try:
            user = authenticate(req)
            req.state.user = user
            if req.url.path not in ("/api/me", "/api/logout", "/api/senders"):
                sid = req.headers.get("x-sender", "")
                if not re.fullmatch("[0-9a-f]{32}", sid):
                    raise HTTPException(403)
                entry = db.get("sender/" + sid)
                if not entry or entry["owner"] != user["uid"]:
                    raise HTTPException(403)
                req.state.sender = entry
        except HTTPException as exc:
            from fastapi.responses import JSONResponse

            return JSONResponse(
                {"detail": "Sign in or select one of your own senders."},
                status_code=exc.status_code,
            )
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


CHUNK = db.CHUNK


def unsaved():
    raise HTTPException(503, "Couldn't save the PDF. Please try again.")


@app.post("/api/upload")
async def upload(
    req: Request,
    transfer: str = Query("", pattern="^[a-f0-9]{0,32}$"),
    part: int = Query(0, ge=0, le=8),
    count: int = Query(1, ge=1, le=9),
):
    data = await req.body()
    if count > 1:
        if len(transfer) != 32 or part >= count or len(data) > CHUNK:
            fail("Invalid upload part.")
        prefix = f"upload/{req.state.user['uid']}/{transfer}/"
        if part < count - 1:
            try:
                db.put(prefix + str(part), base64.b64encode(data).decode(), 600)
            except httpx.HTTPError:
                unsaved()
            return {"accepted": part}
        blocks = []
        for i in range(part):
            raw = db.get(prefix + str(i))
            if not raw:
                fail("Upload expired. Try again.")
            blocks.append(base64.b64decode(raw))
            db.delete(prefix + str(i))
        data = b"".join(blocks) + data
    if len(data) > 25_000_000 or not data.startswith(b"%PDF-"):
        fail("Choose a PDF up to 25 MB.")
    try:
        sizes = dimensions(data)
    except Exception:  # noqa: BLE001 - present a stable error for malformed uploads
        fail("Choose a readable, unlocked PDF with up to 50 standard-size pages.")
    key = secrets.token_hex(16)
    try:
        db.put_file("pdf/" + req.state.user["uid"] + "/" + key, data)
    except httpx.HTTPError:
        unsaved()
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


class Names(RootModel):
    root: list[Annotated[str, StringConstraints(max_length=500)]] = Field(
        max_length=200
    )


@app.post("/api/gujarati")
def gujarati(names: Names):
    return spell(names.root)


class Design(BaseModel):
    doc: str
    boxes: list[Box] = Field(max_length=100)
    rows: list[dict[str, str]] = Field(min_length=1, max_length=2000)
    filename: str = Field(default="", max_length=100)


def download(req, data, mime):
    if not db.cloud or len(data) <= CHUNK:
        return Response(data, media_type=mime)
    if len(data) > 40_000_000:
        fail("Cloud export exceeds 40 MB. Export fewer guests at a time.")
    transfer = secrets.token_hex(16)
    for n, start in enumerate(range(0, len(data), CHUNK)):
        db.put(
            f"export/{req.state.user['uid']}/{transfer}/{n}",
            base64.b64encode(data[start : start + CHUNK]).decode(),
            600,
        )
    return {"transfer": transfer, "count": n + 1, "mime": mime}


@app.get("/api/export/{transfer}/{part}")
def part(req: Request, transfer: str, part: int):
    if not re.fullmatch("[a-f0-9]{32}", transfer):
        fail("Invalid download.")
    key = f"export/{req.state.user['uid']}/{transfer}/{part}"
    data = db.get(key)
    if not data:
        fail("Export expired. Try again.")
    db.delete(key)
    return Response(base64.b64decode(data), media_type="application/octet-stream")


@app.post("/api/render")
def render(req: Request, design: Design, page: int | None = None):
    data = read_pdf(req.state.user["uid"], design.doc)
    try:
        if page is not None or len(design.rows) == 1:
            result = build(data, design.boxes, design.rows[0], page)
            return download(
                req,
                result,
                "image/png" if page is not None else "application/pdf",
            )
        out = BytesIO()
        used = set()
        with ZipFile(out, "w") as z:
            for i, row in enumerate(design.rows, 1):
                if out.tell() > (40_000_000 if db.cloud else 150_000_000):
                    fail("Export fewer guests at a time.")
                try:
                    name = base = file_name(design.filename, row)
                    copy = 1
                    while name.casefold() in used:
                        copy += 1
                        name = f"{base[:-4]} ({copy}).pdf"
                    used.add(name.casefold())
                    z.writestr(name, build(data, design.boxes, row))
                except ValueError as e:
                    fail(f"Guest {i} — {e}")
        return download(req, out.getvalue(), "application/zip")
    except ValueError as e:
        fail(e)
    except (IndexError, RuntimeError):
        fail("Could not render this page. Check the PDF and fields.")


# delivery routes


class Batch(Design):
    phone: str
    message: str = Field(max_length=1000)
    approved: bool
    immediate: bool = False


@app.get("/api/status")
def status(req: Request):
    return dispatch(sender(req), "status")


@app.post("/api/stop")
def stop(req: Request):
    return dispatch(sender(req), "stop")


@app.post("/api/link")
def link(req: Request):
    return dispatch(sender(req), "link")


@app.post("/api/close-window")
def close_window(req: Request):
    return dispatch(sender(req), "close-window")


class Resolution(BaseModel):
    phone: str
    sent: bool


@app.post("/api/resolve")
def resolve(req: Request, result: Resolution):
    return dispatch(sender(req), "resolve", result.model_dump())


class Expedite(BaseModel):
    phone: str
    wait_id: str


@app.post("/api/expedite")
def expedite(req: Request, request: Expedite):
    return dispatch(sender(req), "expedite", request.model_dump())


@app.post("/api/start")
def start(req: Request, batch: Batch):
    if (
        not batch.approved
        or not batch.boxes
        or batch.doc == "sample"
        or len(batch.rows) > 15
    ):
        fail("Approve up to 15 guests with your own PDF.")
    return dispatch(sender(req), "start", batch.model_dump())


if not db.cloud:
    app.mount("/fonts", StaticFiles(directory=ROOT / "fonts"))
    app.mount("/", StaticFiles(directory=ROOT / "dist", html=True, check_dir=False))
