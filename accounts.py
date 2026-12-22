import hashlib
import secrets
import time

from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, Field

import storage as db

routes = APIRouter(prefix="/api")
hasher = PasswordHasher(memory_cost=19456, time_cost=2, parallelism=1)
cookie = "__Host-inviter" if db.cloud else "inviter"


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def limited(request, kind, slots):
    addr = (
        request.headers.get("x-vercel-forwarded-for", "")
        if db.cloud
        else request.client.host
    )
    key = f"throttle/{kind}/{digest(addr)}/{int(time.time() / 60)}"
    for i in range(slots):
        if db.put(key + "/" + str(i), 1, 65, True):
            return
    raise HTTPException(429, "Try again in a minute.")


class Credentials(BaseModel):
    username: str = Field(pattern="^[a-zA-Z0-9._-]{3,40}$")
    password: str = Field(min_length=10, max_length=128)


def authenticate(request):
    token = request.cookies.get(cookie)
    session = db.get("session/" + digest(token)) if token else None
    if not session:
        raise HTTPException(401, "Sign in to continue.")
    return session


def sender(request):
    return request.state.sender


@routes.post("/auth/{mode}")
def login(mode: str, body: Credentials, request: Request, response: Response):
    name = body.username.lower()
    key = "user/" + name
    limited(request, "login", 12)
    if mode == "signup":
        account = {"uid": secrets.token_hex(16), "hash": hasher.hash(body.password)}
        if not db.put(key, account, unique=True):
            raise HTTPException(409, "That username is taken.")
    elif mode == "login":
        account = db.get(key)
        try:
            if not account or not hasher.verify(account["hash"], body.password):
                raise HTTPException(401, "Incorrect username or password.")
        except VerifyMismatchError:
            raise HTTPException(401, "Incorrect username or password.") from None
    else:
        raise HTTPException(404)
    token = secrets.token_urlsafe(32)
    session = {"uid": account["uid"], "username": name}
    db.put("session/" + digest(token), session, 7 * 86400)
    response.set_cookie(
        cookie,
        token,
        max_age=7 * 86400,
        httponly=True,
        secure=db.cloud,
        samesite="strict",
        path="/",
    )
    return session


@routes.post("/logout")
def logout(request: Request, response: Response):
    db.delete("session/" + digest(request.cookies[cookie]))
    response.delete_cookie(cookie, secure=db.cloud, httponly=True, samesite="strict")
    return {}


@routes.get("/me")
def me(request: Request):
    user = request.state.user
    return {**user, "senders": db.get("senders/" + user["uid"], []), "cloud": db.cloud}


class Sender(BaseModel):
    label: str = Field(min_length=1, max_length=48)
    phone: str = Field(min_length=5, max_length=28)


@routes.post("/senders")
def create_sender(body: Sender, request: Request):
    from guests import phone_number

    number = phone_number(body.phone.strip(), "IN")
    if not number or not body.label.strip():
        raise HTTPException(422, "Enter a label and valid WhatsApp number.")
    uid = request.state.user["uid"]
    key = "senders/" + uid
    if not db.put("lock/" + key, 1, 20, True):
        raise HTTPException(409, "Please try again.")
    try:
        items = db.get(key, [])
        if len(items) >= 6:
            raise HTTPException(409, "Up to six senders per account.")
        if any(item["phone"] == number for item in items):
            raise HTTPException(409, "Number already added.")
        item = {
            "id": secrets.token_hex(16),
            "label": body.label.strip(),
            "phone": number,
        }
        db.put("sender/" + item["id"], {**item, "owner": uid})
        db.put(key, [*items, item])
        return item
    finally:
        db.delete("lock/" + key)


@routes.get("/draft")
def read_draft(request: Request):
    return db.get("draft/" + sender(request)["id"])


@routes.post("/draft")
def save_draft(request: Request, data: dict):
    db.put("draft/" + sender(request)["id"], data)
    return {}
