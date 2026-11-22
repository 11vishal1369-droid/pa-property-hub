import copy
import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path

import bcrypt
import jwt
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel

import logging

from core import client, db

# Public website content + /webcontent editor. Lives in the main database (DB_NAME) in web_* collections, with its own editor login.
log = logging.getLogger("webcontent")
LEGACY_DB = "pa_webcontent"
COLLS = {"editors": "web_editors", "pages": "web_pages", "page_history": "web_page_history", "login_attempts": "web_login_attempts", "migrations": "web_migrations"}
DEFAULTS = json.loads((Path(__file__).parent / "webcontent_default.json").read_text(encoding="utf-8"))
MAX_TEXT = 20000
router = APIRouter(prefix="/api/webcontent")


def now():
    return datetime.now(timezone.utc)


def token_for(editor):
    return jwt.encode({"sub": editor["email"], "type": "web_editor", "exp": now() + timedelta(hours=12)}, os.environ["WEB_JWT_SECRET"], algorithm="HS256")


async def current_editor(request: Request):
    auth = request.headers.get("Authorization", "")
    if not auth.startswith("Bearer "):
        raise HTTPException(401, "Not authenticated")
    try:
        p = jwt.decode(auth[7:], os.environ["WEB_JWT_SECRET"], algorithms=["HS256"])
    except jwt.ExpiredSignatureError:
        raise HTTPException(401, "Session expired, please log in again")
    except jwt.InvalidTokenError:
        raise HTTPException(401, "Invalid token")
    ed = await db.web_editors.find_one({"email": p["sub"]}, {"_id": 0, "password_hash": 0})
    if p.get("type") != "web_editor" or not ed:
        raise HTTPException(401, "Invalid token")
    return ed


def conforms(value, template, path="content"):
    """Edited content must keep the shape of the original page (same keys, same kinds of values)."""
    if isinstance(template, dict):
        if not isinstance(value, dict) or set(value) != set(template):
            raise HTTPException(400, f"{path}: fields must be {sorted(template)}")
        for k in template:
            conforms(value[k], template[k], f"{path}.{k}")
    elif isinstance(template, list):
        if not isinstance(value, list) or len(value) > 500:
            raise HTTPException(400, f"{path}: must be a list (max 500 items)")
        for i, v in enumerate(value):
            conforms(v, template[0], f"{path}[{i}]")
    elif isinstance(template, str):
        if not isinstance(value, str) or len(value) > MAX_TEXT:
            raise HTTPException(400, f"{path}: must be text up to {MAX_TEXT} characters")
        if path.endswith(".type") and value not in ("heading", "paragraph", "bullet"):
            raise HTTPException(400, f"{path}: must be heading, paragraph or bullet")


async def get_page(slug):
    if slug not in DEFAULTS:
        raise HTTPException(404, "Page not found")
    doc = await db.web_pages.find_one({"slug": slug}, {"_id": 0})
    if not doc:
        raise HTTPException(404, "Page content not found")
    return doc


async def ensure_indexes():
    for coll, field, unique in (("web_editors", "email", True), ("web_pages", "slug", True), ("web_login_attempts", "identifier", False),
                                ("web_page_history", "slug", False)):
        try:
            await db[coll].create_index(field, unique=unique)
        except Exception as e:
            log.warning("webcontent: could not create index %s.%s: %s", coll, field, e)


async def copy_legacy():
    """One-time copy from the old separate pa_webcontent database (preview only; skipped where it isn't readable)."""
    if await db.web_migrations.find_one({"_id": "copied_from_pa_webcontent"}) or await db.web_pages.count_documents({}):
        return
    try:
        old = client[LEGACY_DB]
        copied = {}
        for src, dst in COLLS.items():
            docs = [d async for d in old[src].find({})]
            if docs:
                await db[dst].insert_many(docs)
            copied[dst] = len(docs)
        if copied.get("web_pages"):
            await db.web_migrations.insert_one({"_id": "copied_from_pa_webcontent", "at": now().isoformat(), "copied": copied})
            log.info("webcontent: copied legacy content %s", copied)
    except Exception as e:
        log.warning("webcontent: legacy copy skipped: %s", e)


async def setup():
    await ensure_indexes()
    await copy_legacy()
    email = os.environ["WEB_EDITOR_EMAIL"].lower()
    if not await db.web_editors.find_one({"email": email}):
        pw = bcrypt.hashpw(os.environ["WEB_EDITOR_PASSWORD"].encode(), bcrypt.gensalt()).decode()
        await db.web_editors.insert_one({"email": email, "name": "Website Editor", "password_hash": pw, "created_at": now().isoformat()})
    for slug, content in DEFAULTS.items():
        await db.web_pages.update_one({"slug": slug}, {"$setOnInsert": {"slug": slug, "content": content, "version": 1, "updated_at": now().isoformat(),
                                                                     "updated_by": "imported from uploaded document"}}, upsert=True)
    await add_support_email()


async def add_support_email():
    """Round 11: add support@propertysavailable.com to Contact Us once (kept in page history, editable afterwards)."""
    if await db.web_migrations.find_one({"_id": "support_email_r11"}):
        return
    page = await db.web_pages.find_one({"slug": "contact-us"}, {"_id": 0})
    rows = page["content"]["details"]
    if not any("support@propertysavailable.com" in r["value"].lower() for r in rows):
        content = copy.deepcopy(page["content"])
        idx = next((i for i, r in enumerate(rows) if r["label"].lower() == "support email"), len(rows) - 1)
        content["details"].insert(idx + 1, {"label": "Support Email", "value": "support@propertysavailable.com"})
        await save(page, content, "system: added support email")
    await db.web_migrations.insert_one({"_id": "support_email_r11", "at": now().isoformat()})


async def save(cur, content, by):
    upd = {"content": content, "version": cur["version"] + 1, "updated_at": now().isoformat(), "updated_by": by}
    r = await db.web_pages.update_one({"slug": cur["slug"], "version": cur["version"]}, {"$set": upd})
    if not r.matched_count:
        raise HTTPException(409, "This page was changed in another window. Reload it before saving.")
    await db.web_page_history.insert_one({"slug": cur["slug"], "version": cur["version"], "content": copy.deepcopy(cur["content"]), "saved_at": cur["updated_at"],
                                       "saved_by": cur["updated_by"], "replaced_at": upd["updated_at"], "replaced_by": by})
    return {"slug": cur["slug"], **upd}


@router.get("/")
async def health():
    return {"status": "ok", "service": "webcontent"}


@router.get("/public/pages/{slug}")
async def public_page(slug: str):
    p = await get_page(slug)
    return {"slug": slug, "content": p["content"], "updated_at": p["updated_at"]}


@router.get("/public/site")
async def public_site():
    contact = await get_page("contact-us")
    home = await get_page("home")
    return {"contact": contact["content"], "footer": {k: home["content"][k] for k in ("footer_brand", "footer_byline", "footer_copyright")}}


class LoginIn(BaseModel):
    email: str
    password: str


@router.post("/auth/login")
async def login(body: LoginIn, request: Request):
    email = body.email.strip().lower()
    ident = f"{request.client.host if request.client else ''}:{email}"
    att = await db.web_login_attempts.find_one({"identifier": ident})
    if att and att.get("count", 0) >= 5 and att["locked_until"] > now().isoformat():
        raise HTTPException(429, "Too many failed attempts. Try again in 15 minutes.")
    ed = await db.web_editors.find_one({"email": email})
    if not ed or not bcrypt.checkpw(body.password.encode(), ed["password_hash"].encode()):
        if att and att["locked_until"] <= now().isoformat():
            await db.web_login_attempts.delete_one({"identifier": ident})
        await db.web_login_attempts.update_one({"identifier": ident}, {"$inc": {"count": 1}, "$setOnInsert": {"locked_until": (now() + timedelta(minutes=15)).isoformat()}}, upsert=True)
        raise HTTPException(401, "Invalid email or password")
    await db.web_login_attempts.delete_one({"identifier": ident})
    return {"token": token_for(ed), "editor": {"email": ed["email"], "name": ed["name"]}}


@router.get("/auth/me")
async def me(ed=Depends(current_editor)):
    return ed


class PasswordIn(BaseModel):
    current_password: str
    new_password: str


@router.post("/auth/change-password")
async def change_password(body: PasswordIn, ed=Depends(current_editor)):
    doc = await db.web_editors.find_one({"email": ed["email"]})
    if not bcrypt.checkpw(body.current_password.encode(), doc["password_hash"].encode()):
        raise HTTPException(400, "Current password is incorrect")
    if len(body.new_password) < 8:
        raise HTTPException(400, "New password must be at least 8 characters")
    await db.web_editors.update_one({"email": ed["email"]}, {"$set": {"password_hash": bcrypt.hashpw(body.new_password.encode(), bcrypt.gensalt()).decode()}})
    return {"ok": True}


@router.get("/pages")
async def list_pages(ed=Depends(current_editor)):
    return [{k: p[k] for k in ("slug", "version", "updated_at", "updated_by")} async for p in db.web_pages.find({}, {"_id": 0}).sort("slug", 1)]


@router.get("/pages/{slug}")
async def editor_page(slug: str, ed=Depends(current_editor)):
    return await get_page(slug)


class PageIn(BaseModel):
    content: dict
    version: int


@router.put("/pages/{slug}")
async def save_page(slug: str, body: PageIn, ed=Depends(current_editor)):
    cur = await get_page(slug)
    conforms(body.content, DEFAULTS[slug])
    if cur["version"] != body.version:
        raise HTTPException(409, "This page was changed in another window. Reload it before saving.")
    return await save(cur, body.content, ed["email"])


@router.get("/pages/{slug}/history")
async def page_history(slug: str, ed=Depends(current_editor)):
    await get_page(slug)
    return [h async for h in db.web_page_history.find({"slug": slug}, {"_id": 0, "content": 0}).sort("version", -1).limit(50)]


@router.post("/pages/{slug}/restore/{version}")
async def restore(slug: str, version: int, ed=Depends(current_editor)):
    h = await db.web_page_history.find_one({"slug": slug, "version": version}, {"_id": 0})
    if not h:
        raise HTTPException(404, "Version not found")
    cur = await get_page(slug)
    return await save(cur, h["content"], ed["email"])
