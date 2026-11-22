import asyncio
import os
import re
import time
import uuid

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel

import firebase_sync
from core import audit, clean, db, now_iso, require, require_reason

# Account deletion requests: public form (phone verified with Firebase Phone Auth) + admin review.
router = APIRouter(prefix="/api")
SUCCESS = "Your account deletion request has been successfully submitted. Your account and associated data will be permanently deleted within 72 hours."
COLL = {"tenant": "tenants", "owner": "owners"}
PERSONAL = ["email", "mobile", "dob", "address", "current_address", "permanent_address", "father_name", "mother_name", "occupation",
            "emergency_contact_phone", "aadhaar_enc", "aadhaar_last4", "aadhaar_masked", "photo"]
MAX_TOKEN_AGE = 15 * 60


def last10(v):
    return re.sub(r"\D", "", str(v or ""))[-10:]


def verify_token(token):
    from firebase_admin import auth
    import firebase_admin
    firebase_sync.client()
    try:
        return auth.verify_id_token(token, app=firebase_admin.get_app("pa-admin"))
    except Exception:
        raise HTTPException(401, "Mobile number verification failed or expired. Please verify the OTP again.")


class DeletionIn(BaseModel):
    role: str
    full_name: str
    email: str
    account_id: str
    mobile: str
    id_token: str


@router.post("/public/account-deletion")
async def submit(body: DeletionIn, request: Request):
    if body.role not in COLL:
        raise HTTPException(400, "role must be tenant or owner")
    label = "Tenant ID" if body.role == "tenant" else "Owner ID"
    name, email, acc = body.full_name.strip(), body.email.strip().lower(), body.account_id.strip().upper()
    if len(name) < 2 or not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email) or not acc or len(last10(body.mobile)) != 10:
        raise HTTPException(400, f"Please enter your full name, a valid email, your {label} and 10-digit mobile number")
    if not os.environ.get("FIREBASE_SERVICE_ACCOUNT_JSON"):
        raise HTTPException(503, "Mobile verification is not available right now")
    claims = await asyncio.to_thread(verify_token, body.id_token)
    if last10(claims.get("phone_number")) != last10(body.mobile):
        raise HTTPException(400, "The verified mobile number does not match the number entered")
    if time.time() - claims.get("auth_time", 0) > MAX_TOKEN_AGE:
        raise HTTPException(401, "Verification expired. Please verify the OTP again.")
    rec = await db[COLL[body.role]].find_one({"$or": [{"code": acc}, {"id": body.account_id.strip()}]}, {"_id": 0})
    if not rec:
        raise HTTPException(404, f"We couldn't find an account with this {label}")
    if last10(rec.get("mobile")) != last10(body.mobile):
        raise HTTPException(400, f"This mobile number is not the one registered for this {label}")
    if await db.deletion_requests.find_one({"account_id": rec["id"], "role": body.role, "status": "pending"}):
        raise HTTPException(409, "A deletion request for this account is already pending")
    doc = {"id": f"DEL-{uuid.uuid4().hex[:8].upper()}", "role": body.role, "full_name": name, "email": email, "account_code": acc,
           "account_id": rec["id"], "account_name": rec.get("name"), "mobile": last10(body.mobile), "phone_verified": True,
           "verified_phone": claims.get("phone_number"), "firebase_uid": claims.get("uid"),
           "name_matches": name.lower() == (rec.get("name") or "").strip().lower(), "email_matches": email == (rec.get("email") or "").lower(),
           "status": "pending", "created_at": now_iso(), "ip": request.client.host if request.client else ""}
    await db.deletion_requests.insert_one(dict(doc))
    return {"ok": True, "id": doc["id"], "message": SUCCESS}


@router.get("/deletion-requests")
async def list_requests(role: str = "tenant", status: str = "", admin=Depends(require("account_deletion", "view"))):
    q = {"role": role}
    if status:
        q["status"] = status
    items = [clean(d) async for d in db.deletion_requests.find(q, {"_id": 0, "ip": 0}).sort("created_at", -1).limit(500)]
    counts = {r: await db.deletion_requests.count_documents({"role": r, "status": "pending"}) for r in COLL}
    return {"items": items, "pending": counts}


class ReasonIn(BaseModel):
    reason: str


def _block_in_app(uid, mobile):
    from firebase_admin import auth, firestore
    import firebase_admin
    fs = firebase_sync.client()
    ref = fs.collection("users").document(uid)
    if ref.get().exists:
        ref.update({"full_name": "Deleted user", "email": None, "mobile": None, "address": None, "profile": {}, "photo_url": None,
                    "account_status": "deleted", "blocked": True, "deleted_at": firestore.SERVER_TIMESTAMP})
    app = firebase_admin.get_app("pa-admin")
    done = []
    for get in (lambda: auth.get_user(uid, app=app), lambda: auth.get_user_by_phone_number(f"+91{mobile}", app=app)):
        try:
            u = get()
        except Exception:
            continue
        if u.uid not in done:
            auth.update_user(u.uid, disabled=True, app=app)
            done.append(u.uid)
    return done


async def decide(rid, status, reason, admin):
    reason = require_reason(reason)
    req = await db.deletion_requests.find_one({"id": rid}, {"_id": 0})
    if not req:
        raise HTTPException(404, "Request not found")
    if req["status"] != "pending":
        raise HTTPException(409, f"This request was already {req['status']}")
    upd = {"status": status, "decided_at": now_iso(), "decided_by": admin["email"], "decided_by_name": admin.get("name"), "decision_reason": reason}
    r = await db.deletion_requests.update_one({"id": rid, "status": "pending"}, {"$set": upd})
    if not r.matched_count:
        raise HTTPException(409, "This request was already decided")
    if status == "approved":
        coll = COLL[req["role"]]
        acc = await db[coll].find_one({"id": req["account_id"]}, {"_id": 0}) or {}
        await db[coll].update_one({"id": req["account_id"]}, {
            "$set": {"name": "Deleted user", "status": "blocked", "deleted_by_request": rid, "deleted_at": now_iso()},
            "$unset": {k: "" for k in PERSONAL},
            "$push": {"status_history": {"at": now_iso(), "by": admin["email"], "from": acc.get("status"), "to": "blocked", "reason": f"Account deletion {rid}: {reason}"}}})
        if os.environ.get("FIREBASE_SERVICE_ACCOUNT_JSON"):
            disabled = await asyncio.to_thread(_block_in_app, req["account_id"], req["mobile"])
            await db.deletion_requests.update_one({"id": rid}, {"$set": {"app_logins_disabled": disabled}})
    await audit(admin, f"account_deletion_{status}", "account_deletion", rid, {"status": "pending"},
                {"status": status, "role": req["role"], "account_id": req["account_id"]}, reason)
    return clean(await db.deletion_requests.find_one({"id": rid}, {"_id": 0, "ip": 0}))


@router.post("/deletion-requests/{rid}/approve")
async def approve(rid: str, body: ReasonIn, admin=Depends(require("account_deletion", "edit"))):
    return await decide(rid, "approved", body.reason, admin)


@router.post("/deletion-requests/{rid}/reject")
async def reject(rid: str, body: ReasonIn, admin=Depends(require("account_deletion", "edit"))):
    return await decide(rid, "rejected", body.reason, admin)


async def migrate():
    await db.deletion_requests.create_index("id", unique=True)
    for r in [x async for x in db.roles.find({}, {"_id": 0, "name": 1, "permissions": 1})]:
        if "account_deletion" not in r["permissions"]:
            lvl = "edit" if r["name"] == "Super Admin" else ("view" if r["permissions"].get("settings") == "view" else "none")
            await db.roles.update_one({"name": r["name"]}, {"$set": {"permissions.account_deletion": lvl}})
