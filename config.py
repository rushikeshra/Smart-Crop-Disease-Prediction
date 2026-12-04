import os
from urllib.parse import urlparse, unquote
from dotenv import load_dotenv

BASE_DIR = os.path.abspath(os.path.dirname(__file__))
load_dotenv(os.path.join(BASE_DIR, ".env"))


def _parse_mysql_url(url_str):
    if not url_str:
        return {}
    parsed = urlparse(url_str)
    if not parsed.scheme.startswith("mysql"):
        return {}
    return {
        "host": parsed.hostname,
        "port": parsed.port or 3306,
        "user": unquote(parsed.username) if parsed.username else None,
        "password": unquote(parsed.password) if parsed.password else "",
        "database": parsed.path.lstrip("/") if parsed.path else None,
    }


_URL_CFG = _parse_mysql_url(os.getenv("MYSQL_URL") or os.getenv("DATABASE_URL") or "")


class Config:
    # Flask Settings
    SECRET_KEY = os.getenv("SECRET_KEY", "smart_crop_default_secret_key_2026")
    DEBUG = os.getenv("FLASK_DEBUG", "False").lower() in ("true", "1", "yes")
    TOKEN_MAX_AGE_SECONDS = int(os.getenv("TOKEN_MAX_AGE_SECONDS", str(7 * 24 * 3600)))

    # MySQL Configuration (supports individual MYSQL_* vars or MYSQL_URL / DATABASE_URL)
    MYSQL_HOST = os.getenv("MYSQL_HOST") or _URL_CFG.get("host") or "localhost"
    MYSQL_PORT = int(os.getenv("MYSQL_PORT") or _URL_CFG.get("port") or 3306)
    MYSQL_USER = os.getenv("MYSQL_USER") or _URL_CFG.get("user") or "root"
    MYSQL_PASSWORD = os.getenv("MYSQL_PASSWORD") if os.getenv("MYSQL_PASSWORD") is not None else (_URL_CFG.get("password") or "")
    MYSQL_DATABASE = os.getenv("MYSQL_DATABASE") or _URL_CFG.get("database") or "smart_crop_db"
    MYSQL_SSL = os.getenv("MYSQL_SSL", "False").lower() in ("true", "1", "yes")
    MYSQL_SSL_CA = os.getenv("MYSQL_SSL_CA", "")

    # CORS Configuration (Vercel frontend origins + optional local dev origins)
    _raw_origins = os.getenv(
        "CORS_ALLOWED_ORIGINS",
        "http://localhost:3000,http://127.0.0.1:3000,http://localhost:5500,http://127.0.0.1:5500,http://localhost:5000,http://127.0.0.1:5000"
    )
    CORS_ALLOWED_ORIGINS = [o.strip().rstrip("/") for o in _raw_origins.split(",") if o.strip()]
    CORS_ALLOW_VERCEL_PREVIEWS = os.getenv("CORS_ALLOW_VERCEL_PREVIEWS", "False").lower() in ("true", "1", "yes")

    # SQLAlchemy Database URI
    SQLALCHEMY_DATABASE_URI = (
        f"mysql+pymysql://{MYSQL_USER}:{MYSQL_PASSWORD}@{MYSQL_HOST}:{MYSQL_PORT}/{MYSQL_DATABASE}?charset=utf8mb4"
    )
    SQLALCHEMY_TRACK_MODIFICATIONS = False

    # Uploads & Storage
    UPLOAD_FOLDER = os.path.join(BASE_DIR, "static", "uploads")
    ALLOWED_EXTENSIONS = {"png", "jpg", "jpeg"}
    MAX_CONTENT_LENGTH = 16 * 1024 * 1024  # 16 MB max upload size

    # ML Inference Settings
    CONFIDENCE_THRESHOLD = float(os.getenv("CONFIDENCE_THRESHOLD", "0.60"))
    IMAGE_SIZE = (224, 224)
    _model_path = os.getenv("MODEL_PATH", os.path.join("models", "disease_model.h5"))
    MODEL_PATH = _model_path if os.path.isabs(_model_path) else os.path.join(BASE_DIR, _model_path)
    _crop_model_path = os.getenv("CROP_MODEL_PATH", os.path.join("models", "crop_model_best.h5"))
    CROP_MODEL_PATH = _crop_model_path if os.path.isabs(_crop_model_path) else os.path.join(BASE_DIR, _crop_model_path)
    _class_names_path = os.getenv("CLASS_NAMES_PATH", os.path.join("models", "class_names.json"))
    CLASS_NAMES_PATH = _class_names_path if os.path.isabs(_class_names_path) else os.path.join(BASE_DIR, _class_names_path)
    _disease_info_path = os.getenv("DISEASE_INFO_PATH", os.path.join("database", "disease_info.json"))
    DISEASE_INFO_PATH = _disease_info_path if os.path.isabs(_disease_info_path) else os.path.join(BASE_DIR, _disease_info_path)

    # TensorFlow CPU Threading (safe defaults for low-resource containers like Render)
    TF_INTRA_OP_THREADS = int(os.getenv("TF_INTRA_OP_THREADS", str(min(2, os.cpu_count() or 2))))
    TF_INTER_OP_THREADS = int(os.getenv("TF_INTER_OP_THREADS", "1"))
