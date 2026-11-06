"""Safe storage of uploaded files: UUID names, kept outside the web root."""
import hashlib
import os
import uuid
from pathlib import Path

from werkzeug.utils import secure_filename

from config import Config
from src.database.errors import AppError


def upload_dir():
    return Path(Config.UPLOAD_DIR).resolve()


def resolve(stored_filename):
    base = upload_dir()
    p = (base / stored_filename).resolve()
    if base not in p.parents:
        raise AppError("FORBIDDEN", "Invalid file path.", 403)
    return p


def save_upload(file_storage):
    """Stream the upload to disk under a random name. Returns metadata."""
    original = file_storage.filename or ""
    display = secure_filename(original) or "dataset"
    ext = display.rsplit(".", 1)[-1].lower() if "." in display else ""
    if ext not in ("csv", "xlsx"):
        raise AppError("INVALID_FILE_TYPE", "Only .csv and .xlsx files are accepted.", 422)
    stored = f"{uuid.uuid4().hex}.{ext}"
    path = resolve(stored)
    h = hashlib.sha256()
    size = 0
    limit = Config.MAX_UPLOAD_MB * 1024 * 1024
    try:
        with open(path, "wb") as out:
            while True:
                chunk = file_storage.stream.read(65536)
                if not chunk:
                    break
                size += len(chunk)
                if size > limit:
                    raise AppError("FILE_TOO_LARGE", f"Files are limited to {Config.MAX_UPLOAD_MB} MB.", 413)
                h.update(chunk)
                out.write(chunk)
    except Exception:
        if path.exists():
            os.remove(path)
        raise
    if size == 0:
        os.remove(path)
        raise AppError("EMPTY_DATASET", "The file is empty.", 422)
    return {"original_filename": original[:255] or display, "display_name": display, "stored_filename": stored,
            "ext": ext, "size": size, "sha256": h.hexdigest(), "path": path}


def delete_file(stored_filename):
    try:
        p = resolve(stored_filename)
        if p.exists():
            os.remove(p)
            return True
    except (OSError, AppError):
        pass
    return False
