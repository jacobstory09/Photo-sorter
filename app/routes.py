"""Session storage and routes for photo sorter web app."""
import io
import uuid
import zipfile
from pathlib import Path

from flask import Blueprint, current_app, jsonify, render_template, request, send_file, session
from tqdm import tqdm
from werkzeug.utils import secure_filename

# Mirror sort_media.py image extensions
IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".heic", ".gif", ".webp", ".bmp", ".tiff"}

# In-memory session store: session_id -> { temp_dir, files, classifications, listing_order }
sessions_store = {}

bp = Blueprint("main", __name__)


def _allowed_file(filename):
    if not filename:
        return False
    return Path(filename).suffix.lower() in IMAGE_EXTENSIONS


def _get_session_data():
    sid = session.get("session_id")
    if not sid or sid not in sessions_store:
        return None
    return sessions_store[sid]


def _ensure_session():
    sid = session.get("session_id")
    if not sid or sid not in sessions_store:
        sid = str(uuid.uuid4())
        session["session_id"] = sid
        temp_dir = current_app.config["UPLOAD_FOLDER"] / sid
        temp_dir.mkdir(parents=True, exist_ok=True)
        sessions_store[sid] = {
            "temp_dir": temp_dir,
            "files": [],
            "classifications": {},
            "listing_order": [],
        }
    return sessions_store[session["session_id"]]


@bp.route("/")
def index():
    return render_template("index.html")


@bp.route("/sort")
def sort_page():
    return render_template("sort.html")


@bp.route("/upload", methods=["POST"])
def upload():
    if "files" not in request.files and "files[]" not in request.files:
        return jsonify({"error": "No files"}), 400
    data = _ensure_session()
    temp_dir = data["temp_dir"]
    files_list = data["files"]
    files_list.clear()
    data["classifications"] = {}
    data["listing_order"] = []

    upload_files = request.files.getlist("files") or request.files.getlist("files[]")
    max_photos = current_app.config["MAX_PHOTOS_PER_SESSION"]
    skipped = 0
    to_save = []
    for f in upload_files:
        if not f.filename:
            continue
        if not _allowed_file(f.filename):
            skipped += 1
            continue
        if len(files_list) + len(to_save) >= max_photos:
            skipped += 1
            continue
        name = secure_filename(f.filename) or "image"
        photo_id = str(uuid.uuid4())
        ext = Path(name).suffix
        dest = temp_dir / f"{photo_id}{ext}"
        to_save.append((f, dest, photo_id, name))

    for f, dest, photo_id, name in tqdm(to_save, desc="Uploading", unit="photo"):
        try:
            f.save(dest)
        except OSError as e:
            return jsonify({"error": f"Failed to save file: {e}"}), 500
        files_list.append({"id": photo_id, "path": dest, "filename": name})

    result = {"photos": [{"id": p["id"], "filename": p["filename"]} for p in files_list]}
    if skipped:
        result["skipped"] = skipped
    return jsonify(result)


@bp.route("/photo/<photo_id>")
def photo(photo_id):
    data = _get_session_data()
    if not data:
        return "No session", 404
    for p in data["files"]:
        if p["id"] == photo_id and p["path"].exists():
            return send_file(p["path"], mimetype="application/octet-stream")
    return "Not found", 404


@bp.route("/classify", methods=["POST"])
def classify():
    data = _get_session_data()
    if not data:
        return jsonify({"error": "No session"}), 400
    body = request.get_json() or {}
    photo_id = body.get("photo_id")
    folder = body.get("folder")
    if folder not in ("listing", "other"):
        return jsonify({"error": "Invalid folder"}), 400
    file_ids = {p["id"] for p in data["files"]}
    if not photo_id or photo_id not in file_ids:
        return jsonify({"error": "Invalid photo_id"}), 400

    data["classifications"][photo_id] = folder
    if folder == "listing":
        data["listing_order"].append(photo_id)

    # Next unclassified photo
    for p in data["files"]:
        if p["id"] not in data["classifications"]:
            return jsonify({"next": {"id": p["id"], "filename": p["filename"]}})
    return jsonify({"next": None})


@bp.route("/listing")
def listing():
    data = _get_session_data()
    if not data:
        return jsonify({"listing": [], "other": []})
    order = data["listing_order"]
    by_id = {p["id"]: p for p in data["files"]}
    classifications = data["classifications"]
    listing_photos = [{"id": pid, "filename": by_id[pid]["filename"]} for pid in order if pid in by_id and classifications.get(pid) == "listing"]
    other_photos = [{"id": p["id"], "filename": p["filename"]} for p in data["files"] if classifications.get(p["id"]) == "other"]
    return jsonify({"listing": listing_photos, "other": other_photos})


@bp.route("/reclassify", methods=["POST"])
def reclassify():
    data = _get_session_data()
    if not data:
        return jsonify({"error": "No session"}), 400
    body = request.get_json() or {}
    photo_id = body.get("photo_id")
    folder = body.get("folder")
    if folder not in ("listing", "other"):
        return jsonify({"error": "Invalid folder"}), 400
    file_ids = {p["id"] for p in data["files"]}
    if not photo_id or photo_id not in file_ids:
        return jsonify({"error": "Invalid photo_id"}), 400
    data["classifications"][photo_id] = folder
    if folder == "listing":
        if photo_id not in data["listing_order"]:
            data["listing_order"].append(photo_id)
    else:
        if photo_id in data["listing_order"]:
            data["listing_order"].remove(photo_id)
    return jsonify({"ok": True})


@bp.route("/order", methods=["POST"])
def order():
    data = _get_session_data()
    if not data:
        return jsonify({"error": "No session"}), 400
    body = request.get_json() or {}
    order_ids = body.get("order")
    if not isinstance(order_ids, list):
        return jsonify({"error": "order must be array"}), 400
    valid_ids = {p["id"] for p in data["files"]}
    listing_only = {pid for pid, f in data["classifications"].items() if f == "listing"}
    new_order = [pid for pid in order_ids if pid in valid_ids and pid in listing_only]
    data["listing_order"] = new_order
    return jsonify({"ok": True})


@bp.route("/download")
def download():
    data = _get_session_data()
    if not data:
        return "No session", 404

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        by_id = {p["id"]: p for p in data["files"]}
        classifications = data["classifications"]
        listing_order = data["listing_order"]

        # Listing Photos in order + listing_photos.txt (3-digit prefix for sort order)
        listing_names = []
        for idx, pid in enumerate(listing_order, start=1):
            if pid not in by_id or classifications.get(pid) != "listing":
                continue
            p = by_id[pid]
            prefix = f"{idx:03d}_"
            name = prefix + p["filename"]
            zf.write(p["path"], f"Listing Photos/{name}")
            listing_names.append(name)
        if listing_names:
            zf.writestr("Listing Photos/listing_photos.txt", ", ".join(listing_names))

        # Other
        other_used = set()
        for p in data["files"]:
            if classifications.get(p["id"]) == "other":
                name = p["filename"]
                if name in other_used:
                    stem, ext = Path(name).stem, Path(name).suffix
                    n = 1
                    while True:
                        candidate = f"{stem}_{n}{ext}"
                        if candidate not in other_used:
                            name = candidate
                            break
                        n += 1
                other_used.add(name)
                zf.write(p["path"], f"Other/{name}")

        # Unclassified
        uncl_used = set()
        for p in data["files"]:
            if p["id"] not in classifications:
                name = p["filename"]
                if name in uncl_used:
                    stem, ext = Path(name).stem, Path(name).suffix
                    n = 1
                    while True:
                        candidate = f"{stem}_{n}{ext}"
                        if candidate not in uncl_used:
                            name = candidate
                            break
                        n += 1
                uncl_used.add(name)
                zf.write(p["path"], f"Unclassified/{name}")

    buf.seek(0)
    return send_file(
        buf,
        mimetype="application/zip",
        as_attachment=True,
        download_name="sorted_photos.zip",
    )


@bp.route("/stats")
def stats():
    data = _get_session_data()
    if not data:
        return jsonify({"total": 0, "listing": 0, "other": 0, "unclassified": 0})
    total = len(data["files"])
    classifications = data["classifications"]
    listing = sum(1 for v in classifications.values() if v == "listing")
    other = sum(1 for v in classifications.values() if v == "other")
    unclassified = total - len(classifications)
    return jsonify({"total": total, "listing": listing, "other": other, "unclassified": unclassified})
