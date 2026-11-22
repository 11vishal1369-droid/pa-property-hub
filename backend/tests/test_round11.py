import os

import httpx
from dotenv import dotenv_values

API = os.environ["TEST_API"]
ENV = dotenv_values(os.path.join(os.path.dirname(__file__), "..", ".env"))


def admin():
    t = httpx.post(f"{API}/auth/login", json={"email": "admin@pa.com", "password": "Admin@123"}).json()["token"]
    return {"Authorization": f"Bearer {t}"}


def editor():
    r = httpx.post(f"{API}/webcontent/auth/login", json={"email": ENV["WEB_EDITOR_EMAIL"], "password": ENV["WEB_EDITOR_PASSWORD"]})
    assert r.status_code == 200
    return {"Authorization": f"Bearer {r.json()['token']}"}


def test_public_pages_under_api():
    for slug in ("home", "terms-conditions", "privacy-policy", "refund-policy", "contact-us"):
        r = httpx.get(f"{API}/webcontent/public/pages/{slug}")
        assert r.status_code == 200 and r.headers["content-type"].startswith("application/json") and r.json()["content"]
    assert httpx.get(f"{API}/webcontent/public/pages/nope").status_code == 404
    assert httpx.get(f"{API}/webcontent/public/site").json()["footer"]["footer_brand"]


def test_support_email_added_once():
    rows = httpx.get(f"{API}/webcontent/public/pages/contact-us").json()["content"]["details"]
    vals = [r["value"].lower() for r in rows]
    assert vals.count("support@propertysavailable.com") == 1 and "assistantpresent@gmail.com" in vals


def test_editor_save_conflict_history_restore():
    h = editor()
    assert httpx.get(f"{API}/webcontent/auth/me").status_code == 401
    p = httpx.get(f"{API}/webcontent/pages/home", headers=h).json()
    c = dict(p["content"], tagline="TEST tagline")
    r = httpx.put(f"{API}/webcontent/pages/home", headers=h, json={"content": c, "version": p["version"]})
    assert r.status_code == 200 and httpx.get(f"{API}/webcontent/public/pages/home").json()["content"]["tagline"] == "TEST tagline"
    assert httpx.put(f"{API}/webcontent/pages/home", headers=h, json={"content": c, "version": p["version"]}).status_code == 409
    bad = dict(c)
    bad.pop("tagline")
    assert httpx.put(f"{API}/webcontent/pages/home", headers=h, json={"content": bad, "version": p["version"] + 1}).status_code == 400
    assert httpx.post(f"{API}/webcontent/pages/home/restore/{p['version']}", headers=h).status_code == 200
    assert httpx.get(f"{API}/webcontent/public/pages/home").json()["content"]["tagline"] == p["content"]["tagline"]


def test_webcontent_login_separate_from_admin():
    assert httpx.post(f"{API}/webcontent/auth/login", json={"email": "admin@pa.com", "password": "Admin@123"}).status_code == 401
    assert httpx.get(f"{API}/settings", headers=editor()).status_code == 401


def test_intro_video_disabled_without_firebase():
    h = admin()
    d = httpx.get(f"{API}/banners/intro-video", headers=h).json()
    assert d["firestore_path"] == "app_config/intro_video" and d["firebase_enabled"] is False
    r = httpx.post(f"{API}/banners/intro-video", headers=h, files={"file": ("a.mp4", b"x", "video/mp4")}, data={"reason": "TEST"})
    assert r.status_code == 503
    ro = httpx.post(f"{API}/auth/login", json={"email": "readonly@pa.com", "password": "Staff@123"}).json()["token"]
    r = httpx.post(f"{API}/banners/intro-video", headers={"Authorization": f"Bearer {ro}"}, files={"file": ("a.mp4", b"x", "video/mp4")}, data={"reason": "TEST"})
    assert r.status_code == 403
