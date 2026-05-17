"""Flask app for sorting photos into Listing Photos vs Other."""
import os
import tempfile
from pathlib import Path

try:
    from dotenv import load_dotenv
except ImportError:
    def load_dotenv():
        pass

from flask import Flask, jsonify


def _int_env(name, default):
    val = os.environ.get(name)
    if val is None:
        return default
    try:
        return int(val)
    except ValueError:
        return default


def create_app(config=None):
    load_dotenv()

    app = Flask(__name__, static_folder="static", template_folder="templates")
    app.config["SECRET_KEY"] = os.environ.get("SECRET_KEY", "dev-secret-change-in-production")
    app.config["MAX_CONTENT_LENGTH"] = _int_env("MAX_CONTENT_LENGTH", 500 * 1024 * 1024)  # 500 MB
    upload_folder = os.environ.get("UPLOAD_FOLDER")
    if upload_folder:
        path = Path(upload_folder)
        app.config["UPLOAD_FOLDER"] = path.resolve() if path.is_absolute() else (Path(app.root_path) / upload_folder).resolve()
    else:
        app.config["UPLOAD_FOLDER"] = Path(tempfile.gettempdir()) / "photo_sorter_uploads"
    app.config["MAX_PHOTOS_PER_SESSION"] = _int_env("MAX_PHOTOS_PER_SESSION", 500)
    if config:
        app.config.update(config)
    app.config["UPLOAD_FOLDER"].mkdir(parents=True, exist_ok=True)

    @app.errorhandler(413)
    def request_entity_too_large(_e):
        return jsonify({"error": "Files are too large. Try fewer or smaller photos."}), 413

    from app.routes import bp
    app.register_blueprint(bp)

    return app
