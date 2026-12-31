import base64
import json
import os
import re
import sqlite3
import subprocess
import sys
import tempfile
import threading
from datetime import date
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

import httpx
import pymupdf
import pytest
from fastapi.testclient import TestClient
from openpyxl import Workbook
from playwright.sync_api import Locator, sync_playwright

import delivery
from document import Box, build
from guests import parse_table, phone_number

os.environ["INVITER_HOME"] = tempfile.mkdtemp()
import storage
from dispatch import file_name, personalize, read_pdf
from main import app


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


def test_encoded_fields():
    row = {"phone": "9876543210", "નામ": "પ્રિયા", "Phone (IN)": "12", "Blank": " "}
    assert personalize("x?p={{btoa(phone)}}", row) == "x?p=OTg3NjU0MzIxMA"
    assert personalize("{{phone}} {{btoa(phone)}}", row) == "9876543210 OTg3NjU0MzIxMA"
    assert personalize("{{btoa(નામ)}}", row) == "4Kqq4KuN4Kqw4Kq/4Kqv4Kq+"
    assert personalize("{{btoa(Phone (IN))}}", row) == "MTI"
    # A column whose heading looks like the function keeps its own value.
    assert personalize("{{btoa(phone)}}", {**row, "btoa(phone)": "own"}) == "own"
    with pytest.raises(ValueError, match="Unknown message field Missing"):
        personalize("{{btoa(Missing)}}", row)
    # Blank details are left out together with the space before them.
    assert personalize("Hi {{phone}} {{Blank}}, x", row) == "Hi 9876543210, x"
    assert personalize("x?p={{btoa(Blank)}}", row) == "x?p="


def test_site_runs_without_the_browser_package():
    # The website leaves Playwright out to stay under the hosting size limit.
    code = "import sys; sys.modules['playwright'] = None; import main"
    done = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True, check=False
    )
    assert done.returncode == 0, done.stderr


def test_gujarati_names():
    import gujarati

    def spell(name):
        return gujarati.spell([name])[0]

    def first(name):
        return "".join(
            p["options"][0] if p["options"] else p["text"] for p in spell(name)
        )

    for name, expected in {
        "Priya Shah": "પ્રિયા શાહ",
        # The model alone gets these surnames wrong. દોષી means guilty.
        "AMIT DOSHI": "અમિત દોશી",
        "Hetal  Mehta": "હેતલ  મહેતા",
        "Mr. & Mrs. Dave": "શ્રી અને શ્રીમતી દવે",
        "Dr Rameshbhai K. Patel and family": "ડૉ. રમેશભાઈ કે. પટેલ અને પરિવાર",
        "Kokilaben (Surat)": "કોકિલાબેન (સુરત)",
        "Shah-Patel": "શાહ-પટેલ",
        "પ્રિયા Shah 2": "પ્રિયા શાહ 2",
        "Zoë": first("Zoe"),
        "": "",
    }.items():
        assert first(name) == expected, name
    parts = spell("Hansika Doshi")
    assert [p["text"] for p in parts] == ["Hansika", " ", "Doshi"]
    assert [p["sure"] for p in parts] == [False, True, True]
    assert "હંસિકા" in parts[0]["options"] and len(parts[0]["options"]) > 1
    # Never offer another script or a word with a case ending stuck on.
    for word in ["Mrs", "Joshi", "Raj", "Nikunj", "Doshi", "Chaudhary"]:
        for option in spell(word)[0]["options"]:
            assert re.fullmatch("[\u0a80-\u0aff.]+", option)
            assert not option.endswith("એ")
    # Too long to be a word, so leave it for the user.
    assert gujarati.spell(["Raj", "", "Raj"]) == [spell("Raj"), [], spell("Raj")]
    assert spell("x" * 60) == [{"text": "x" * 60, "options": [], "sure": False}]


def test_gujarati_route():
    c = TestClient(app, base_url="http://localhost", headers={"x-inviter": "1"})
    assert c.post("/api/gujarati", json=["Raj"]).status_code == 401
    c.post(
        "/api/auth/signup",
        json={"username": "gujarati", "password": "test-only-password"},
    )
    c.headers["x-sender"] = c.post(
        "/api/senders", json={"label": "Mine", "phone": "+12025550129"}
    ).json()["id"]
    res = c.post("/api/gujarati", json=["Raj", "Shah"]).json()
    assert [r[0]["options"][0] for r in res] == ["રાજ", "શાહ"]
    assert c.post("/api/gujarati", json=["Raj"] * 201).status_code == 422
    assert c.post("/api/gujarati", json=["x" * 501]).status_code == 422


def test_worker_logs_stalls(monkeypatch, capfd):
    import dispatch

    class Stop(BaseException):
        pass

    commands = iter([{"sid": "s", "op": "stop", "data": {}}, None])
    monkeypatch.setattr(
        storage, "get", lambda key, *_: next(commands) if key == "cmd" else {}
    )
    monkeypatch.setattr(storage, "put", lambda *_: True)
    monkeypatch.setattr(storage, "delete", lambda *_: None)
    monkeypatch.setattr(dispatch, "operate", lambda *_: None)
    armed = []
    monkeypatch.setattr(
        dispatch.faulthandler,
        "dump_traceback_later",
        lambda seconds, repeat: armed.append(seconds),
    )

    def sleep(_):
        if len(armed) == 2:
            raise Stop

    monkeypatch.setattr(dispatch.time, "sleep", sleep)
    with pytest.raises(Stop):
        dispatch.worker()
    assert armed == [60, 60]
    assert "Request stop memory" in capfd.readouterr().out


@pytest.mark.skipif(
    not os.getenv("TEST_BROWSER"), reason="Requires a local Chromium process"
)
def test_stale_profile_lock(tmp_path, monkeypatch):
    # Left by a container with another hostname, which Chromium refuses to open.
    monkeypatch.setenv("SUPABASE_URL", "https://storage.test")
    monkeypatch.setenv("INVITER_HEADLESS", "1")
    monkeypatch.setattr(delivery.WhatsApp, "url", "about:blank")
    profile = tmp_path / "whatsapp"
    profile.mkdir()
    (profile / "SingletonLock").symlink_to("old-container-7")
    with delivery.WhatsApp(profile) as client:
        assert client.alive()


def test_file_names():
    row = {"Name": "શ્રી પટેલ", "Odd": "../A/B: C\n"}
    assert (
        file_name("Darshita_Pranshav_{{Name}}", row) == "Darshita_Pranshav_શ્રી પટેલ.pdf"
    )
    assert file_name("Invite.PDF", row) == "Invite.pdf"
    assert file_name("", row) == file_name(" .. ", row) == "Invitation.pdf"
    assert file_name("{{Odd}}", row) == "A B C.pdf"
    assert len(file_name("x" * 100, row)) == 84
    with pytest.raises(ValueError):
        file_name("{{Missing}}", row)
    c = TestClient(app, base_url="http://localhost", headers={"x-inviter": "1"})
    c.post(
        "/api/auth/signup", json={"username": "names", "password": "test-only-password"}
    )
    c.headers["x-sender"] = c.post(
        "/api/senders", json={"label": "Mine", "phone": "+12025550123"}
    ).json()["id"]
    res = c.post(
        "/api/render",
        json={
            "doc": "sample",
            "boxes": [],
            "rows": [{"Name": n} for n in ["Priya", "priya", "Raj"]],
            "filename": "D_P_{{Name}}",
        },
    )
    assert ZipFile(BytesIO(res.content)).namelist() == [
        "D_P_Priya.pdf",
        "D_P_priya (2).pdf",
        "D_P_Raj.pdf",
    ]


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
    with pymupdf.open(
        stream=build(data, [field], {"name": " "}), filetype="pdf"
    ) as doc:
        assert min(doc[1].get_pixmap().samples) == 255


def test_start_without_fields(monkeypatch):
    c = TestClient(app, base_url="http://localhost", headers={"x-inviter": "1"})
    c.post(
        "/api/auth/signup", json={"username": "plain", "password": "test-only-password"}
    )
    c.headers["x-sender"] = c.post(
        "/api/senders", json={"label": "Mine", "phone": "+12025550123"}
    ).json()["id"]
    calls = []
    monkeypatch.setattr(
        "main.dispatch", lambda sender, op, data: calls.append(op) or {}
    )
    batch = {
        "doc": "0" * 32,
        "boxes": [],
        "rows": [{"Phone": "+12025550124"}],
        "phone": "Phone",
        "message": "Hi",
        "approved": True,
    }
    assert c.post("/api/start", json=batch).status_code == 200
    assert c.post("/api/start", json={**batch, "doc": "sample"}).status_code == 422
    rows = [{"Phone": f"+120255501{i:02}"} for i in range(36)]
    assert c.post("/api/start", json={**batch, "rows": rows}).status_code == 422
    assert c.post("/api/start", json={**batch, "rows": rows[:35]}).status_code == 200
    assert calls == ["start", "start"]


def test_guard():
    with TestClient(app, base_url="http://localhost") as client:
        assert client.post("/api/link").status_code == 403
        assert client.get("/api/status").status_code == 401


def test_sender_access():
    def account(name):
        c = TestClient(app, base_url="http://localhost", headers={"x-inviter": "1"})
        assert (
            c.post(
                "/api/auth/signup",
                json={"username": name, "password": "test-only-password"},
            ).status_code
            == 200
        )
        return c

    def add(c, label, number):
        r = c.post("/api/senders", json={"label": label, "phone": number})
        assert r.status_code == 200
        c.headers["x-sender"] = r.json()["id"]
        return r.json()["id"]

    a = account("tester1")
    b = account("tester2")
    first = add(a, "Mine", "+12025550123")
    assert a.post("/api/upload", content=b"bad").status_code == 422
    doc = a.post("/api/upload", content=Path("sample.pdf").read_bytes()).json()["doc"]
    assert a.post("/api/draft", json={"rows": ["guest"]}).status_code == 200
    second = add(a, "Family", "+12025550124")
    assert first != second and a.get("/api/draft").json() is None
    b.headers["x-sender"] = first
    for path in ["status", "draft"]:
        assert b.get("/api/" + path).status_code == 403
    for path in ["link", "start", "stop", "close-window", "resolve", "expedite"]:
        assert b.post("/api/" + path, json={}).status_code == 403
    add(b, "Mine", "+12025550123")
    assert (
        b.post("/api/render", json={"doc": doc, "rows": [{}], "boxes": []}).status_code
        == 404
    )
    a.headers["x-sender"] = first
    assert a.get("/api/draft").json() == {"rows": ["guest"]}
    assert a.post("/api/logout").status_code == 200
    assert a.get("/api/me").status_code == 401
    assert (
        a.post(
            "/api/auth/login",
            json={"username": "tester1", "password": "test-only-password"},
        ).status_code
        == 200
    )
    assert a.get("/api/status").json()["today"] == 0


def test_large_pdf(monkeypatch):
    real = storage.rpc
    limit = 6_000_000

    def limited(op, key="", value=None, ttl=None):
        if value and len(value) > limit:
            req = httpx.Request("POST", "https://storage.test")
            raise httpx.HTTPStatusError(
                "too large", request=req, response=httpx.Response(500, request=req)
            )
        return real(op, key, value, ttl)

    monkeypatch.setattr(storage, "rpc", limited)
    doc = pymupdf.open()
    doc.new_page()
    doc.embfile_add("padding", os.urandom(7_000_000))
    data = doc.tobytes()
    c = TestClient(app, base_url="http://localhost", headers={"x-inviter": "1"})
    uid = c.post(
        "/api/auth/signup",
        json={"username": "large", "password": "test-only-password"},
    ).json()["uid"]
    c.headers["x-sender"] = c.post(
        "/api/senders", json={"label": "Mine", "phone": "+12025550123"}
    ).json()["id"]

    def upload(transfer):
        for part in range(3):
            res = c.post(
                f"/api/upload?transfer={transfer * 32}&part={part}&count=3",
                content=data[part * 3_000_000 : (part + 1) * 3_000_000],
            )
            if res.status_code != 200:
                break
        return res

    res = upload("a")
    assert res.status_code == 200
    assert read_pdf(uid, res.json()["doc"]) == data
    # PDFs saved whole by earlier versions still open.
    storage.put(f"pdf/{uid}/{'b' * 32}", base64.b64encode(b"%PDF-old").decode())
    assert read_pdf(uid, "b" * 32) == b"%PDF-old"
    limit = 1000
    res = upload("c")
    assert res.status_code == 503 and "Couldn't save" in res.json()["detail"]


def test_slow_storage_is_retried(monkeypatch):
    replies = []

    def answer(request):
        reply = replies.pop(0)
        if reply == "dropped":
            raise httpx.RemoteProtocolError("dropped")
        return httpx.Response(reply, json="ok" if reply == 200 else {"code": "57014"})

    fake = httpx.Client(
        base_url="https://storage.test", transport=httpx.MockTransport(answer)
    )
    for name, value in {
        "cloud": True,
        "client": fake,
        "secret": "s",
        "store_function": "f",
    }.items():
        monkeypatch.setattr(storage, name, value, raising=False)
    monkeypatch.setattr(storage.time, "sleep", lambda _: None)
    replies[:] = [500, "dropped", 200]
    assert storage.rpc("put", "k", "v") == "ok" and not replies
    # Give up after three tries. Never repeat a refusal or a run-once request.
    for op, given, used in [
        ("put", [500] * 4, 3),
        ("put", [401] * 4, 1),
        ("create", [500] * 4, 1),
        ("take", ["dropped"] * 4, 1),
    ]:
        replies[:] = given
        with pytest.raises(httpx.HTTPError):
            storage.rpc(op, "k", "v")
        assert len(given) - len(replies) == used


def test_queue(tmp_path, monkeypatch):
    q = delivery.Queue(tmp_path)

    class Mock:
        def __init__(self, profile):
            pass

        def alive(self):
            return True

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
    monkeypatch.setattr(q.wake, "wait", lambda seconds: waits.append(seconds))
    job = lambda phone: (phone, "Hi", lambda: b"pdf", "Invite.pdf")
    q.run([job("1"), job("2"), job("3")])
    assert q.state()["history"] == {"1": "sent", "2": "uncertain"}
    assert 479 <= waits[0] <= 600
    with pytest.raises(ValueError):
        q.start([job("2")])
    with pytest.raises(ValueError):
        q.start([job("3"), job("4")], immediate=True)
    waits.clear()
    original = q.client
    q.run([job("5")], immediate=True)
    assert original is not None and q.client is original
    assert not waits and q.state()["history"]["5"] == "sent"
    q.resolve("2", False)
    q.run([job("2")])
    assert q.state()["today"] == 4
    q.running = True

    def prioritize(delay):
        snapshot = q.state()
        assert delay > 0
        if "7" in snapshot["waiting"]:
            q.expedite("7", snapshot["wait_id"])
            with pytest.raises(ValueError):
                q.expedite("6", snapshot["wait_id"])
        else:
            q.stop()

    monkeypatch.setattr(q.wake, "wait", prioritize)
    q.run([job("6"), job("7")])
    assert q.state()["history"]["7"] == "sent"
    assert "6" not in q.state()["history"]
    q.close_window()
    assert not q.state()["window_open"]
    with pytest.raises(ValueError):
        q.start([job("1")])
    # Five attempts are used, so 30 of today's 35 remain.
    assert q.state()["today"] == 5
    with pytest.raises(ValueError, match="today's limit"):
        q.start([job(str(i)) for i in range(10, 41)])
    monkeypatch.setattr(q.wake, "wait", lambda seconds: None)
    q.start([job(str(i)) for i in range(10, 40)])
    q.worker.submit(lambda: None).result(timeout=30)
    assert q.state()["today"] == 35
    # The last check before sending holds even if a batch gets past start().
    q.run([job("40")])
    assert q.state()["today"] == 35 and "40" not in q.state()["history"]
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
        client.install_handlers()
        client.url = "https://fixture.invalid/"
        client.verify_wait = 0.5
        page.route(
            "**/*",
            lambda route: route.fulfill(
                content_type="text/html; charset=utf-8",
                body="""
  <dialog open role="dialog" style="position:fixed;inset:0;z-index:5;width:100%;height:100%">What’s new on WhatsApp Web<button aria-label="Close" onclick="this.parentElement.remove()">Close</button></dialog>
  <div id="main"><header><button data-testid="conversation-info-header-button" onclick="document.querySelector('aside').hidden=false"><span data-testid="conversation-info-header-chat-title">Guest</span></button><span title="online">online</span></header>
  <aside hidden data-testid="drawer-right"><div data-testid="contact-info-header">+1 202 555 0123</div></aside>
  <script>document.onkeydown=e=>{if(e.key==='Escape')document.querySelector('aside').hidden=true}</script>
  <footer><button aria-label="Attach" onclick="document.querySelector('label').hidden=false">+</button><div contenteditable=true role=textbox aria-label="Type a message to Guest"></div><button aria-label="Send" onclick="throw Error('Wrong composer')">Send</button></footer>
  <label hidden>Document<input hidden type=file onchange="document.querySelector('p').textContent=this.files[0].name"></label>
  <p></p><div role=textbox contenteditable=true></div>
  <div role="button" aria-label="Send 1 selected" onclick="document.querySelector('p').dataset.testid='msg-container'; document.querySelector('p').innerHTML+='<span data-testid=msg-meta><i aria-label=&quot; Read &quot;></i></span>'">Send</div>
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
        assert page.get_by_role("textbox").last.inner_text() == "નમસ્તે પ્રિયા"
        assert not delivery.same_number("+1 202 555 0123", "+12025550124")
        with pytest.raises(ValueError, match="phone number"):
            client.deliver(
                "+12025550124", b"", "test", "wrong.pdf", lambda: clicks.append(False)
            )
        assert clicks == [True]
        with pytest.raises(ValueError, match="attachment changed"):
            client.send_preview("Guest", "absent.pdf", lambda: clicks.append(False))
        assert clicks == [True]
        browser.close()


@pytest.mark.skipif(
    not os.getenv("TEST_BROWSER"), reason="Requires a local Chromium process"
)
def test_sender_check():
    # An announcement covers the page, and the self-chat stays open between checks.
    os.environ["PLAYWRIGHT_BROWSERS_PATH"] = str(Path(".inviter/browsers").resolve())
    body = """<header><button aria-label="New chat">New</button></header>
      <div id="pane-side">Chats</div>
      <div style="position:fixed;inset:0;background:white">Calling is now available</div>
      <div id="main"><header><span data-testid="conversation-info-header-chat-title">Me</span>%s
      </header><footer>Type a message</footer></div>"""
    own = "+12025550123"
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chromium")
        page = browser.new_page()
        page.set_default_timeout(2500)
        # Only the linked account's own chat carries the "(You)" label.
        page.route(
            "**/*",
            lambda route: route.fulfill(
                content_type="text/html",
                body=body
                % (
                    '<span data-testid="you-label">(You)</span>'
                    if route.request.url.endswith("phone=" + own[1:])
                    else ""
                ),
            ),
        )
        client = delivery.WhatsApp(None)
        client.page = page
        client.url = "https://fixture.invalid/"
        client.you_wait = 1000
        page.goto(client.url)
        client.check_number(own)
        loads = []
        page.on("load", loads.append)
        client.check_number(own)
        assert not loads  # Already checked in this login, so no heavy reload.
        page.evaluate("document.querySelector('#pane-side').remove()")
        client.check_number(own)
        assert loads
        with pytest.raises(ValueError, match="does not match"):
            client.check_number("+12025550124")
        browser.close()


@pytest.mark.skipif(
    not os.getenv("TEST_BROWSER"), reason="Requires a local Chromium process"
)
def test_popups():
    os.environ["PLAYWRIGHT_BROWSERS_PATH"] = str(Path(".inviter/browsers").resolve())
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chromium")
        for text, buttons, dismissed in [
            ("What’s new on WhatsApp Web", ["Close"], "Close"),
            ("WhatsApp Web has a new look", ["Continue"], "Continue"),
            ("Turn on notifications", ["Turn on", "Not now"], "Not now"),
            ("Delete this chat?", ["Delete", "Close"], None),
        ]:
            page = browser.new_page()
            page.set_default_timeout(1500)
            page.set_content(
                "<button onclick=\"document.title+='target'\">Target</button>"
                '<div role="dialog" style="position:fixed;inset:0;background:white">'
                f"<h1>{text}</h1>"
                + "".join(
                    f"<button onclick=\"document.title+='{b},';"
                    f'this.parentElement.remove()">{b}</button>'
                    for b in buttons
                )
                + "</div>"
            )
            client = delivery.WhatsApp(None)
            client.page = page
            client.install_handlers()
            target = page.get_by_text("Target", exact=True)
            if dismissed:
                target.click()
                assert page.title() == dismissed + ",target"
            else:
                with pytest.raises(delivery.BrowserError):
                    target.click()
                assert page.title() == ""
            page.close()
        browser.close()


@pytest.mark.skipif(
    not os.getenv("TEST_BROWSER"), reason="Requires a local Chromium process"
)
def test_snapshot():
    os.environ["PLAYWRIGHT_BROWSERS_PATH"] = str(Path(".inviter/browsers").resolve())
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chromium")
        page = browser.new_page()
        page.set_content(
            """
  <div id="main"><header>Priya Shah</header><p>Private message</p>
  <footer><button aria-label="Attach">+</button><div contenteditable aria-label="Type a message to Priya Shah">Draft</div></footer></div>
  <div role="dialog" style="position:fixed;inset:0"><h1>Call 98765</h1><button>Not now</button></div>
  <header>"""
            + "<span>nav</span>" * 20
            + "</header><ul><li>File</li></ul>"
        )
        client = delivery.WhatsApp(None)
        client.page = page
        text = client.snapshot()
        seen = json.loads(text)
        assert seen["attach"][0]["covered"]
        assert seen["attach"][0]["topIn"]["role"] == "dialog"
        assert "File" in seen["floating"] and "nav" not in seen["floating"]
        assert seen["dialogs"][0]["buttons"] == ["Not now"]
        assert seen["dialogs"][0]["title"] == "Call #####"
        assert not any(x in text for x in ("Priya", "Private", "Draft", "98765"))
        browser.close()


@pytest.mark.skipif(
    not os.getenv("TEST_BROWSER"), reason="Requires a local Chromium process"
)
@pytest.mark.parametrize("problem", ["ignored", "closes", "covered", "never"])
def test_attach_menu_retries(problem):
    os.environ["PLAYWRIGHT_BROWSERS_PATH"] = str(Path(".inviter/browsers").resolve())
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chromium")
        page = browser.new_page()
        page.set_default_timeout(2500)
        page.set_content(
            """
  <div id="main"><div data-testid="msg-container"><span>Document</span></div>
  <footer><button aria-label="Attach">+</button></footer></div>
  <script>let n=0; const problem="PROBLEM";
  document.querySelector('button').onclick=()=>{
    n++; document.querySelector('[role=menu]')?.remove();
    if (problem=='never' || (problem=='ignored' && n==1)) return;
    const m=document.createElement('div'); m.setAttribute('role','menu');
    m.innerHTML='<label>Document<input hidden type=file></label>';
    if (problem=='closes' && n==1) { m.style.visibility='hidden'; setTimeout(()=>m.remove(),50); }
    document.body.append(m);
  }</script>""".replace("PROBLEM", problem)
        )
        client = delivery.WhatsApp(None)
        client.page = page
        client.menu_wait = 400
        if problem == "covered":
            page.evaluate("""() => { const d = document.createElement('div');
              d.style = 'position:fixed;top:0;left:0;right:0;height:100px';
              document.body.append(d); const m = document.createElement('style');
              m.textContent = '[role=menu]{position:fixed;top:150px}';
              document.body.append(m); }""")
        file = {"name": "a.pdf", "mimeType": "application/pdf", "buffer": b"%PDF-"}
        if problem == "never":
            with pytest.raises(delivery.BrowserError):
                client.attach(file)
        else:
            client.attach(file)
            name = page.locator("input").evaluate("e => e.files[0].name")
            assert name == "a.pdf"
        browser.close()


@pytest.mark.skipif(
    not os.getenv("TEST_BROWSER"), reason="Requires a local Chromium process"
)
def test_uncertain_send_is_logged(tmp_path, monkeypatch, capsys):
    os.environ["PLAYWRIGHT_BROWSERS_PATH"] = str(Path(".inviter/browsers").resolve())

    class Stuck(delivery.WhatsApp):
        def __enter__(self):
            self.driver = sync_playwright().start()
            self.browser = self.driver.chromium.launch(channel="chromium")
            self.page = self.browser.new_page()
            return self

        def deliver(self, phone, payload, caption, filename, before_click):
            self.page.set_content(
                f"""<div id="main"><div data-testid="msg-container">{filename}
                <p>{caption}</p><i data-icon="msg-time"></i></div></div>
                <div contenteditable><span>{caption}</span></div>"""
            )
            before_click()
            self.progress("Waiting for WhatsApp confirmation")
            self.wait_for_confirmation(filename, timeout=300)

    monkeypatch.setattr(delivery, "WhatsApp", Stuck)
    q = delivery.Queue(tmp_path)
    q.worker.submit(
        q.run, [("1", "Dear Priya", lambda: b"pdf", "Invite_Priya.pdf")]
    ).result(20)
    q.close_window()
    log = capsys.readouterr().out
    assert q.state()["history"] == {"1": "uncertain"}
    assert "Waiting for WhatsApp confirmation: TimeoutError" in log
    assert 'Message: [["msg-time"]]' in log and "On screen: {" in log
    assert "Priya" not in log


@pytest.mark.skipif(
    not os.getenv("TEST_BROWSER"), reason="Requires a local Chromium process"
)
@pytest.mark.parametrize("case", ["slow", "elsewhere", "wrong"])
def test_verify_saved_contact(case, capsys):
    os.environ["PLAYWRIGHT_BROWSERS_PATH"] = str(Path(".inviter/browsers").resolve())
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chromium")
        page = browser.new_page()
        page.set_default_timeout(2500)
        page.set_content(
            """
  <div id="main"><header><button data-testid="conversation-info-header-button">
  <span data-testid="conversation-info-header-chat-title">Priya</span></button></header>
  <p>+1 202 555 0124</p>
  <footer><div contenteditable aria-label="Type a message to Priya"></div></footer></div>
  <aside hidden data-testid="drawer-right"><div data-testid="contact-info-header">Priya</div><p id="more"></p></aside>
  <script>const d=document, panel=d.querySelector('aside');
  d.querySelector('button').onclick=()=>{ panel.hidden=false;
    setTimeout(()=>{ d.querySelector('CASE'=='slow' ? 'aside div' : '#more').innerHTML =
      '<b>Priya</b><br><span>+1 202 555 0123</span>' }, 'CASE'=='slow' ? 700 : 0); };
  d.onkeydown=e=>{ if(e.key=='Escape') panel.hidden=true };</script>""".replace(
                "CASE", case
            )
        )
        client = delivery.WhatsApp(None)
        client.page = page
        client.verify_wait = 1.5
        if case == "wrong":
            # The other number appears in the chat, which must not count.
            with pytest.raises(ValueError, match="could not be verified"):
                client.verify("+12025550124")
            log = capsys.readouterr().out
            assert '"digits": 11' in log and "contact-info-header" in log
            assert "Priya" not in log and "0123" not in log
        else:
            assert client.verify("+12025550123") == "Priya"
        assert page.locator("aside").is_hidden()
        browser.close()


@pytest.mark.skipif(
    not os.getenv("TEST_BROWSER"), reason="Requires a local Chromium process"
)
@pytest.mark.parametrize("case", ["number", "profile name", "not on WhatsApp"])
def test_unsaved_contact(case):
    os.environ["PLAYWRIGHT_BROWSERS_PATH"] = str(Path(".inviter/browsers").resolve())
    title = "+1 202 555 0123" if case == "number" else "~Priya"
    body = f"""<div id="main"><header><button data-testid="conversation-info-header-button"
      onclick="document.querySelector('aside').hidden=false">
      <span data-testid="conversation-info-header-chat-title">{title}</span></button></header>
      <footer><div contenteditable aria-label="Type a message to {title}"></div></footer></div>
      <aside hidden data-testid="drawer-right"><div>+1 202 555 0123</div><div>~Priya</div></aside>
      <script>document.onkeydown=e=>{{if(e.key=='Escape')document.querySelector('aside').hidden=true}}</script>"""
    if case == "not on WhatsApp":
        body = """<div role="dialog">Starting chat</div><script>setTimeout(()=>{
          document.querySelector('div').innerHTML=
          'Phone number shared via url is invalid.<button>OK</button>'},300)</script>"""
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chromium")
        page = browser.new_page()
        page.set_default_timeout(2500)
        opened = []
        page.route(
            "**/*",
            lambda route: (
                opened.append(route.request.url),
                route.fulfill(content_type="text/html", body=body),
            ),
        )
        client = delivery.WhatsApp(None)
        client.page = page
        client.url = "https://fixture.invalid/"
        if case == "not on WhatsApp":
            with pytest.raises(ValueError, match="isn’t on WhatsApp"):
                client.open_chat("+12025550123")
        else:
            assert client.open_chat("+12025550123") == title
        assert opened[0].endswith("send?phone=12025550123")
        browser.close()


@pytest.mark.skipif(
    not os.getenv("TEST_BROWSER"), reason="Requires a local Chromium process"
)
@pytest.mark.parametrize("ids", [True, False])
def test_confirmation_ignores_earlier_copy(ids):
    os.environ["PLAYWRIGHT_BROWSERS_PATH"] = str(Path(".inviter/browsers").resolve())
    row = lambda i, icon: (
        f"<div {f'data-id=true_{i}' if ids else ''}><div data-testid=msg-container>"
        f"Invite_Priya.pdf<i data-icon={icon}></i></div></div>"
    )
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chromium")
        page = browser.new_page()
        client = delivery.WhatsApp(None)
        client.page = page
        name = "Invite_Priya.pdf"
        old = row(1, "msg-dblcheck")
        page.set_content(f"<div id=main>{old}</div>")
        assert not client.attached(name).count()
        earlier = client.sent_ids(name)
        assert len(earlier) == 1
        for body in (old, old + row(2, "msg-time")):
            page.set_content(f"<div id=main>{body}</div>")
            with pytest.raises(delivery.BrowserTimeout):
                client.wait_for_confirmation(name, earlier, timeout=400)
        page.set_content(f"<div id=main>{old + row(2, 'msg-check')}</div>")
        client.wait_for_confirmation(name, earlier, timeout=400)
        browser.close()


@pytest.mark.skipif(
    not os.getenv("TEST_BROWSER"), reason="Requires a local Chromium process"
)
def test_link_survives_qr_disappearing(monkeypatch):
    os.environ["PLAYWRIGHT_BROWSERS_PATH"] = str(Path(".inviter/browsers").resolve())
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chromium")
        page = browser.new_page()
        page.set_content('<canvas aria-label="QR code" width=80 height=80></canvas>')
        capture = Locator.screenshot

        def scanned_during_capture(qr, **options):
            page.evaluate("""() => {
              document.body.textContent = 'Loading your chats';
              setTimeout(() => {
                document.body.innerHTML = '<div id="pane-side">Chats</div>'}, 2500);
            }""")
            return capture(qr, **options)

        monkeypatch.setattr(Locator, "screenshot", scanned_during_capture)
        client = delivery.WhatsApp(None)
        client.page = page
        client.qr_wait = 500
        checked, shown, stages = [], [], []
        client.progress = stages.append
        monkeypatch.setattr(client, "check_number", checked.append)
        client.link("+12025550123", shown.append, threading.Event())
        assert checked == ["+12025550123"] and shown[-1] is None
        assert "Waiting for WhatsApp to load your chats" in stages
        browser.close()


def test_parallel_senders(tmp_path, monkeypatch):
    opened = threading.Barrier(3, timeout=8)
    sent = []

    class Linked:
        def __init__(self, profile):
            self.profile = profile

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

        def check_number(self, expected):
            assert self.profile.parent.name == expected

        def deliver(self, phone, payload, caption, filename, reserve):
            opened.wait()
            reserve()
            sent.append((self.profile.parent.name, phone, caption))

    monkeypatch.setattr(delivery, "WhatsApp", Linked)
    queues = []
    for name in ["friends", "dad", "mom"]:
        home = tmp_path / name
        home.mkdir()
        queue = delivery.Queue(home)
        queue.expected = name
        queue.start([(name + "-guest", name, lambda: b"pdf", "Invite.pdf")])
        queues.append(queue)
    for queue in queues:
        queue.worker.submit(lambda: None).result(timeout=10)
        assert queue.state()["today"] == 1
        queue.close_window()
    assert sorted(sent) == [(n, n + "-guest", n) for n in ["dad", "friends", "mom"]]


@pytest.mark.parametrize("font", ["serif", "sans"])
def test_weighted_pdf_shapes(font):
    doc = pymupdf.open()
    doc.new_page(width=350, height=60)
    data = doc.tobytes()
    box = Box(
        id="1",
        key="name",
        font=font,
        align="center",
        color="#000000",
        size=26,
        page=0,
        x=0,
        y=0,
        w=350,
        h=60,
    )
    assert box.weight == 400
    row = {"name": "શ્રી કૃષ્ણ Shah"}

    def ink(weight):
        output = build(data, [box.model_copy(update={"weight": weight})], row)
        with pymupdf.open(stream=output, filetype="pdf") as result:
            return sum(
                pixel < 128
                for pixel in result[0].get_pixmap(colorspace=pymupdf.csGRAY).samples
            )

    thin, regular, bold, black = map(ink, [100, 400, 700, 900])
    assert 0 < thin < regular < bold < black
    assert ink(400) == regular
