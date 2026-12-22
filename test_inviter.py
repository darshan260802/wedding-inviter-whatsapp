import os
import sqlite3
import tempfile
from datetime import date
from io import BytesIO
from pathlib import Path

import pymupdf
import pytest
from fastapi.testclient import TestClient
from openpyxl import Workbook
from playwright.sync_api import sync_playwright

import delivery
from document import Box, build
from guests import parse_table, phone_number

os.environ["INVITER_HOME"] = tempfile.mkdtemp()
from main import app, personalize


def test_data():
    book = Workbook()
    book.active.append(["નામ", "Phone"])
    book.active.append(["શ્રી પટેલ", 9876543210])
    output = BytesIO()
    book.save(output)
    row = parse_table(output.getvalue(), True)[0]
    assert phone_number(row["Phone"], "IN") == "+919876543210"
    assert phone_number("+1 (202) 555-0123", "IN") == "+12025550123"
    assert phone_number("123", "IN") is None
    assert personalize("નમસ્તે {{નામ}}", row) == "નમસ્તે શ્રી પટેલ"
    with pytest.raises(ValueError):
        personalize("{{Missing}}", row)
    with pytest.raises(ValueError):
        parse_table(b"Name,Name\nA,B", False)


def test_render():
    doc = pymupdf.open()
    doc.new_page()
    doc.new_page(width=600, height=400).set_rotation(90)
    data = doc.tobytes()
    field = Box(
        id="a",
        page=1,
        x=25,
        y=75,
        w=350,
        h=50,
        size=30,
        key="name",
        align="center",
        font="sans",
        color="#123456",
    )
    result = build(data, [field], {"name": "શ્રી કૃષ્ણ Patel"})
    with pymupdf.open(stream=result, filetype="pdf") as doc:
        assert len(doc) == 2 and doc[1].rect.width == 400
        pixels = doc[1].get_pixmap(clip=pymupdf.Rect(25, 75, 375, 125)).samples
        assert min(pixels) < 100
    with pytest.raises(ValueError):
        build(data, [field], {"name": "X" * 400})
    with pytest.raises(ValueError):
        build(data, [field], {})


def test_guard():
    with TestClient(app, base_url="http://localhost") as client:
        assert client.post("/api/link").status_code == 403
        assert (
            client.post(
                "/api/upload", content=b"bad", headers={"x-inviter": "1"}
            ).status_code
            == 422
        )
        assert client.get("/api/status").json()["today"] == 0


def test_queue(tmp_path, monkeypatch):
    q = delivery.Queue(tmp_path)

    class Mock:
        def __init__(self, profile):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def deliver(self, phone, payload, caption, filename, reserve):
            reserve()
            if phone == "2":
                raise RuntimeError()

    monkeypatch.setattr(delivery, "WhatsApp", Mock)
    waits = []
    monkeypatch.setattr(q.cancel, "wait", lambda seconds: waits.append(seconds))
    job = lambda phone: (phone, "Hi", lambda: b"pdf")
    q.run([job("1"), job("2"), job("3")])
    assert q.state()["history"] == {"1": "sent", "2": "uncertain"}
    assert 299 <= waits[1] <= 480
    with pytest.raises(ValueError):
        q.start([job("2")])
    q.resolve("2", False)
    q.run([job("2")])
    assert q.state()["today"] == 3
    with pytest.raises(ValueError):
        q.start([job("1")])
    with pytest.raises(ValueError):
        q.start([job(str(i)) for i in range(10, 23)])
    with sqlite3.connect(q.file) as db:
        db.execute(
            "INSERT INTO attempts VALUES(?,?,?,?,?)",
            ("4", date.today().isoformat(), 1, "sending", "demo.pdf"),
        )
    assert delivery.Queue(tmp_path).state()["history"]["4"] == "uncertain"


@pytest.mark.skipif(
    not os.getenv("TEST_BROWSER"), reason="Requires a local Chromium process"
)
def test_whatsapp_fixture():
    # Intercept every request. No account, real recipients or external network.
    os.environ["PLAYWRIGHT_BROWSERS_PATH"] = str(Path(".inviter/browsers").resolve())
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chromium")
        page = browser.new_page()
        page.set_default_timeout(2500)
        client = delivery.WhatsApp(None)
        client.page = page
        client.url = "https://fixture.invalid/"
        page.route(
            "**/*",
            lambda route: route.fulfill(
                content_type="text/html",
                body="""
  <div id="main"><header><span title="Guest">+1 202 555 0123</span></header>
  <footer><button data-icon="plus">+</button></footer>
  <input type=file accept="*" onchange="document.querySelector('p').textContent=this.files[0].name">
  <p></p><div role=textbox contenteditable=true></div>
  <button data-icon="send" onclick="document.querySelector('p').className='message-out'; document.querySelector('p').innerHTML+='<i data-icon=msg-check></i>'">Send</button>
  </div>""",
            ),
        )
        clicks = []
        client.deliver(
            "+12025550123",
            Path("sample.pdf").read_bytes(),
            "નમસ્તે પ્રિયા",
            "Invite.pdf",
            lambda: clicks.append(True),
        )
        assert clicks == [True]
        assert page.get_by_role("textbox").inner_text() == "નમસ્તે પ્રિયા"
        assert not delivery.same_number("+1 202 555 0123", "+12025550124")
        browser.close()
