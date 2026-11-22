import asyncio
import time

import httpx
import pytest
from fastapi import HTTPException

import account_deletion as ad
from core import db

from conftest import SHARED_LOOP as LOOP
run = LOOP.run_until_complete
ADMIN = {"id": "a1", "email": "admin@pa.com", "name": "Admin", "role": "Super Admin"}


class Req:
    client = None


def body(**k):
    d = dict(role="tenant", full_name="Riya Shah", email="riya@x.com", account_id="TEN900001", mobile="9876543210", id_token="tok")
    d.update(k)
    return ad.DeletionIn(**d)


@pytest.fixture(autouse=True)
def setup(monkeypatch):
    monkeypatch.setenv("FIREBASE_SERVICE_ACCOUNT_JSON", "{}")
    claims = {"phone_number": "+919876543210", "uid": "fb-uid", "auth_time": time.time()}
    monkeypatch.setattr(ad, "verify_token", lambda t: claims if t == "tok" else (_ for _ in ()).throw(HTTPException(401, "bad")))
    blocked = []
    monkeypatch.setattr(ad, "_block_in_app", lambda uid, mobile: (blocked.append((uid, mobile)), [uid])[1])

    async def seed():
        await db.deletion_requests.delete_many({})
        await db.tenants.delete_many({"id": {"$in": ["t-del", "t-other"]}})
        await db.tenants.insert_one({"id": "t-del", "code": "TEN900001", "name": "Riya Shah", "email": "riya@x.com", "mobile": "9876543210",
                                     "status": "active", "aadhaar_enc": "x", "aadhaar_masked": "XXXX-XXXX-1111", "dob": "2000-01-01"})
        await db.payments.delete_many({"id": "pay-del"})
        await db.payments.insert_one({"id": "pay-del", "tenant_id": "t-del", "amount": 500.0, "txn_ref": "DELTEST1"})
    run(seed())
    yield blocked


def test_rejects_bad_token_wrong_phone_unknown_id_wrong_mobile(monkeypatch):
    with pytest.raises(HTTPException) as e:
        run(ad.submit(body(id_token="nope"), Req()))
    assert e.value.status_code == 401
    with pytest.raises(HTTPException) as e:
        run(ad.submit(body(mobile="9876500000"), Req()))
    assert "does not match" in e.value.detail
    with pytest.raises(HTTPException) as e:
        run(ad.submit(body(account_id="TEN000000"), Req()))
    assert e.value.status_code == 404
    run(db.tenants.update_one({"id": "t-del"}, {"$set": {"mobile": "9000000000"}}))
    with pytest.raises(HTTPException) as e:
        run(ad.submit(body(), Req()))
    assert "not the one registered" in e.value.detail
    monkeypatch.setattr(ad, "verify_token", lambda t: {"phone_number": "+919876543210", "uid": "u", "auth_time": time.time() - 3600})
    run(db.tenants.update_one({"id": "t-del"}, {"$set": {"mobile": "9876543210"}}))
    with pytest.raises(HTTPException) as e:
        run(ad.submit(body(), Req()))
    assert e.value.status_code == 401


def test_submit_then_duplicate_blocked_and_no_otp_stored():
    r = run(ad.submit(body(), Req()))
    assert r["message"] == ad.SUCCESS
    doc = run(db.deletion_requests.find_one({"id": r["id"]}, {"_id": 0}))
    assert doc["status"] == "pending" and doc["phone_verified"] and doc["account_id"] == "t-del" and doc["name_matches"]
    assert "id_token" not in doc and not any("otp" in k for k in doc)
    with pytest.raises(HTTPException) as e:
        run(ad.submit(body(), Req()))
    assert e.value.status_code == 409


def test_approve_blocks_hides_personal_keeps_payments_and_audits(setup):
    rid = run(ad.submit(body(), Req()))["id"]
    with pytest.raises(HTTPException):
        run(ad.decide(rid, "approved", "", ADMIN))
    out = run(ad.decide(rid, "approved", "User asked via website", ADMIN))
    assert out["status"] == "approved" and out["decided_by"] == "admin@pa.com" and out["app_logins_disabled"] == ["t-del"]
    t = run(db.tenants.find_one({"id": "t-del"}, {"_id": 0}))
    assert t["status"] == "blocked" and t["name"] == "Deleted user" and not any(k in t for k in ("mobile", "email", "aadhaar_enc", "aadhaar_masked", "dob"))
    assert run(db.payments.find_one({"id": "pay-del"}))["amount"] == 500.0
    assert setup == [("t-del", "9876543210")]
    a = run(db.audit_logs.find_one({"record_id": rid, "action": "account_deletion_approved"}, {"_id": 0}))
    assert a and a["reason"] == "User asked via website"
    with pytest.raises(HTTPException) as e:
        run(ad.decide(rid, "rejected", "again", ADMIN))
    assert e.value.status_code == 409


def test_reject_leaves_account(setup):
    rid = run(ad.submit(body(), Req()))["id"]
    out = run(ad.decide(rid, "rejected", "Has an active agreement", ADMIN))
    assert out["status"] == "rejected" and setup == []
    assert run(db.tenants.find_one({"id": "t-del"}))["name"] == "Riya Shah"


def test_api_permissions_and_firebase_off_on_test_server():
    import os
    API = os.environ["TEST_API"]
    r = httpx.post(f"{API}/public/account-deletion", json=body().model_dump())
    assert r.status_code == 503
    tok = lambda e, p: httpx.post(f"{API}/auth/login", json={"email": e, "password": p}).json()["token"]  # noqa: E731
    sa = {"Authorization": f"Bearer {tok('admin@pa.com', 'Admin@123')}"}
    ro = {"Authorization": f"Bearer {tok('readonly@pa.com', 'Staff@123')}"}
    assert httpx.get(f"{API}/deletion-requests?role=owner", headers=sa).status_code == 200
    assert httpx.get(f"{API}/deletion-requests?role=owner", headers=ro).status_code == 200
    assert httpx.post(f"{API}/deletion-requests/DEL-X/approve", headers=ro, json={"reason": "x"}).status_code == 403
    assert httpx.post(f"{API}/deletion-requests/DEL-X/approve", headers=sa, json={"reason": "x"}).status_code == 404
