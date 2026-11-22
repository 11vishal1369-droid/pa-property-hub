import asyncio
import os
import re
import uuid

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from firebase_admin import firestore, storage

import firebase_sync
from core import audit, db, now_iso, require

# APK intro video: file in the app's Firebase Storage, current URL in Firestore app_config/intro_video.
router = APIRouter(prefix="/api/banners/intro-video")
DOC = ("app_config", "intro_video")
PREFIX = "propomanage/app_intro_video"
TYPES = {"video/mp4": "mp4", "video/webm": "webm", "video/quicktime": "mov"}
MAX_BYTES = 100 * 1024 * 1024


def enabled():
    if not os.environ.get("FIREBASE_SERVICE_ACCOUNT_JSON"):
        raise HTTPException(503, "Firebase is not configured, so the app intro video can't be changed here")


def _upload(path, data, content_type):
    import firebase_admin
    firebase_sync.client()
    bucket = storage.bucket(os.environ["FIREBASE_STORAGE_BUCKET"], app=firebase_admin.get_app("pa-admin"))
    token = uuid.uuid4().hex
    blob = bucket.blob(path)
    blob.metadata = {"firebaseStorageDownloadTokens": token}
    blob.upload_from_string(data, content_type=content_type)
    return f"https://firebasestorage.googleapis.com/v0/b/{bucket.name}/o/{path.replace('/', '%2F')}?alt=media&token={token}"


def _publish(rec):
    fs = firebase_sync.client()
    ref = fs.collection(DOC[0]).document(DOC[1])
    data = {k: rec[k] for k in ("id", "url", "storage_path", "content_type", "size_bytes", "file_name", "version", "uploaded_at", "uploaded_by")}
    ref.set({**data, "published_at": firestore.SERVER_TIMESTAMP})
    ref.collection("history").document(rec["id"]).set(data)


async def publish(rec, admin, action, reason):
    await asyncio.to_thread(_publish, rec)
    prev = await db.intro_videos.find_one({"current": True}, {"_id": 0})
    await db.intro_videos.update_many({"current": True}, {"$set": {"current": False}})
    await db.intro_videos.update_one({"id": rec["id"]}, {"$set": {"current": True, "published_at": now_iso()}})
    await audit(admin, action, "banners", "intro_video", {"id": prev["id"], "url": prev["url"]} if prev else None, {"id": rec["id"], "url": rec["url"]}, reason)


@router.get("")
async def get_video(admin=Depends(require("banners", "view"))):
    cur = await db.intro_videos.find_one({"current": True}, {"_id": 0})
    hist = [v async for v in db.intro_videos.find({}, {"_id": 0}).sort("version", -1).limit(50)]
    return {"current": cur, "history": hist, "firestore_path": "/".join(DOC), "firebase_enabled": bool(os.environ.get("FIREBASE_SERVICE_ACCOUNT_JSON"))}


@router.post("")
async def upload_video(file: UploadFile = File(...), reason: str = Form(...), admin=Depends(require("banners", "edit"))):
    enabled()
    if len(reason.strip()) < 3:
        raise HTTPException(400, "Please give a reason (at least 3 characters)")
    ext = TYPES.get(file.content_type or "")
    if not ext:
        raise HTTPException(400, "Upload an MP4, WebM or MOV video")
    data = await file.read(MAX_BYTES + 1)
    if not data:
        raise HTTPException(400, "The file is empty")
    if len(data) > MAX_BYTES:
        raise HTTPException(400, "Video must be 100 MB or smaller")
    last = await db.intro_videos.find_one({}, {"_id": 0, "version": 1}, sort=[("version", -1)])
    version = (last["version"] if last else 0) + 1
    vid = f"IV-{version:04d}-{uuid.uuid4().hex[:6]}"
    name = re.sub(r"[^A-Za-z0-9._-]", "_", file.filename or f"intro.{ext}")[:80]
    path = f"{PREFIX}/{vid}/{name}"
    url = await asyncio.to_thread(_upload, path, data, file.content_type)
    rec = {"id": vid, "version": version, "url": url, "storage_path": path, "content_type": file.content_type, "size_bytes": len(data),
           "file_name": name, "uploaded_at": now_iso(), "uploaded_by": admin["email"], "reason": reason.strip(), "current": False}
    await db.intro_videos.insert_one(dict(rec))
    await publish(rec, admin, "intro_video_changed", reason.strip())
    return await db.intro_videos.find_one({"id": vid}, {"_id": 0})


@router.post("/{vid}/restore")
async def restore_video(vid: str, reason: str = Form(...), admin=Depends(require("banners", "edit"))):
    enabled()
    rec = await db.intro_videos.find_one({"id": vid}, {"_id": 0})
    if not rec:
        raise HTTPException(404, "Video not found")
    if rec.get("current"):
        raise HTTPException(400, "This video is already the current one")
    await publish(rec, admin, "intro_video_restored", reason.strip() or "Restored")
    return await db.intro_videos.find_one({"id": vid}, {"_id": 0})
