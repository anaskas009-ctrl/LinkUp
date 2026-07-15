"""
routes/media_routes.py
------------------------
Local-disk media upload for the demo. In production, swap `UPLOAD_DIR` for
a direct-to-S3/Cloudinary presigned-upload flow (the original spec's
"AWS S3 or Cloudinary" requirement) — the API shape (POST -> {url}) stays
identical, only the storage backend changes.
"""
import os
import uuid

from flask import Blueprint, request, jsonify, send_from_directory, current_app

from app.auth import require_auth

media_bp = Blueprint("media", __name__, url_prefix="/api/media")

ALLOWED_EXT = {
    "png", "jpg", "jpeg", "gif", "webp",            # images
    "mp4", "mov", "webm",                            # video
    "mp3", "wav", "ogg", "m4a",                       # audio / voice notes
    "pdf", "doc", "docx", "xls", "xlsx", "ppt", "pptx", "txt", "zip",  # documents
}
MAX_FILE_SIZE = 50 * 1024 * 1024  # 50MB


def _ext(filename):
    return filename.rsplit(".", 1)[-1].lower() if "." in filename else ""


@media_bp.post("/upload")
@require_auth
def upload_media():
    if "file" not in request.files:
        return jsonify({"error": "No file provided"}), 400
    file = request.files["file"]
    if file.filename == "":
        return jsonify({"error": "Empty filename"}), 400

    ext = _ext(file.filename)
    if ext not in ALLOWED_EXT:
        return jsonify({"error": f"File type .{ext} is not allowed"}), 400

    file.seek(0, os.SEEK_END)
    size = file.tell()
    file.seek(0)
    if size > MAX_FILE_SIZE:
        return jsonify({"error": "File exceeds 50MB limit"}), 400

    upload_dir = current_app.config["UPLOAD_DIR"]
    os.makedirs(upload_dir, exist_ok=True)
    stored_name = f"{uuid.uuid4()}.{ext}"
    file.save(os.path.join(upload_dir, stored_name))

    return jsonify({
        "url": f"/api/media/file/{stored_name}",
        "originalName": file.filename,
        "sizeBytes": size,
        "mimeType": file.mimetype,
    }), 201


@media_bp.get("/file/<filename>")
def get_media(filename):
    upload_dir = current_app.config["UPLOAD_DIR"]
    return send_from_directory(upload_dir, filename)
