import io
import os
import gc
import sys
import time
import subprocess

# Suppress verbose TensorFlow C++ logs before TF is imported anywhere
os.environ.setdefault("TF_CPP_MIN_LOG_LEVEL", "2")

# Auto-forward to project's virtual environment if executed via system python
_PROJ_DIR = os.path.dirname(os.path.abspath(__file__))
os.chdir(_PROJ_DIR)

_CANDIDATE_VENV_PYTHONS = [
    os.path.join(_PROJ_DIR, ".venv", "Scripts", "python.exe"),
    os.path.join(os.path.dirname(_PROJ_DIR), "My_Project", ".venv", "Scripts", "python.exe"),
    os.path.join(os.path.dirname(_PROJ_DIR), "My-Project", ".venv", "Scripts", "python.exe"),
    r"C:\Users\ASUS\OneDrive\Desktop\My_Project\.venv\Scripts\python.exe",
    r"C:\Users\ASUS\OneDrive\Desktop\My-Project\.venv\Scripts\python.exe"
]

_target_python = None
for _p in _CANDIDATE_VENV_PYTHONS:
    if os.path.exists(_p):
        _target_python = os.path.abspath(_p)
        break

if _target_python:
    _curr = os.path.abspath(sys.executable).lower()
    if _curr != _target_python.lower():
        sys.exit(subprocess.call([_target_python] + sys.argv, cwd=_PROJ_DIR))

import re
import uuid
import json
import base64
import threading
import numpy as np
from functools import wraps
from PIL import Image

from flask import (
    Flask, render_template, request, redirect, url_for,
    flash, session, jsonify
)
from flask_cors import CORS
from itsdangerous import URLSafeTimedSerializer, BadSignature, SignatureExpired
from werkzeug.security import generate_password_hash, check_password_hash

from config import Config
from database.db import (
    init_db, create_user, get_user_by_email, get_user_by_id,
    save_prediction, get_user_predictions, get_prediction_by_id,
    get_user_statistics, get_disease_recommendation,
    save_crop_recommendation, get_user_crop_recommendations,
    get_crop_recommendation_by_id, get_crop_catalog_info,
    get_all_crop_catalog, get_disease_info_cache
)
import database.db as db_module
from translations import (
    t, get_current_language, set_current_language,
    get_crop_display, get_disease_display, SUPPORTED_LANGUAGES
)

app = Flask(__name__)
app.config.from_object(Config)
app.config["SEND_FILE_MAX_AGE_DEFAULT"] = 86400

_cors_origins = list(Config.CORS_ALLOWED_ORIGINS)
if Config.CORS_ALLOW_VERCEL_PREVIEWS:
    _cors_origins.append(re.compile(r"^https://[a-zA-Z0-9-]+\.vercel\.app$"))

CORS(
    app,
    resources={
        r"/api/*": {"origins": _cors_origins},
        r"/health": {"origins": _cors_origins},
        r"/static/uploads/*": {"origins": _cors_origins},
    },
    supports_credentials=True,
    allow_headers=["Content-Type", "Authorization", "X-Requested-With", "Accept"],
    methods=["GET", "POST", "OPTIONS"],
)

_TOKEN_SERIALIZER = URLSafeTimedSerializer(app.config["SECRET_KEY"], salt="smartcrop-auth-v1")

os.makedirs(app.config["UPLOAD_FOLDER"], exist_ok=True)

_MODEL = None
_CLASS_NAMES = None
_VALIDATOR = None
_ML_LOAD_ERROR = None
_MODEL_LOCK = threading.Lock()
_CROP_RECOMMENDER = None
_RECOMMENDER_LOCK = threading.Lock()

def parse_class_name(class_name):
    """Cleanly parse class names into human-readable Crop and Disease labels."""
    if "___" in class_name:
        parts = class_name.split("___", 1)
        raw_crop, raw_disease = parts[0], parts[1]
    else:
        parts = class_name.split("_", 1)
        raw_crop = parts[0]
        raw_disease = parts[1] if len(parts) > 1 else "Unknown"

    crop = raw_crop.replace("(maize)", "(Corn)").replace("__bell", " (Bell)").replace("_", " ").strip()
    disease = raw_disease.replace("_", " ").strip()
    if disease.lower() == "healthy":
        disease = "Healthy Foliage"
    return crop, disease

def is_likely_foliar_image(image_path):
    """
    Quality & domain verification: checks whether an uploaded image contains
    sufficient foliar/vegetation colors (green, chlorotic yellow, or necrotic brown)
    and has adequate image detail (non-blank).
    """
    try:
        with Image.open(image_path) as img:
            img_rgb = img.convert("RGB").resize((128, 128))
            arr = np.array(img_rgb, dtype=np.float32)

            r, g, b = arr[:, :, 0], arr[:, :, 1], arr[:, :, 2]
            std_dev = float(np.std(arr))

            # Reject blank or solid color pictures (low contrast)
            if std_dev < 14.0:
                return False, "Image appears blank or lacks visual variation."

            # Leaf pixel masks:
            # 1. Healthy green foliage
            green_mask = (g > r * 1.05) & (g > b * 1.05) & (g > 35)
            # 2. Chlorotic or yellowish leaf tissue
            yellow_mask = (r > 65) & (g > 65) & (r > b * 1.2) & (g > b * 1.2)
            # 3. Necrotic / blight / leaf spot brown tissue
            brown_mask = (r > 40) & (g > 25) & (r > g * 1.05) & (g > b * 1.05) & (r < 210) & (b < 110)

            foliar_coverage = float(np.mean(green_mask | yellow_mask | brown_mask))

            # If image has under 7% plant/leaf coloration, flag as non-leaf
            if foliar_coverage < 0.07:
                return False, "Image does not have sufficient foliar or plant leaf characteristics."

            return True, None
    except Exception as e:
        # If inspection encounters an issue, proceed to model prediction
        return True, None

def load_ml_model():
    """Load all ML models ONCE via the shared CropSystemValidator singleton (no duplicate weights in RAM)."""
    global _MODEL, _CLASS_NAMES, _VALIDATOR, _ML_LOAD_ERROR
    if _VALIDATOR is not None and _MODEL is not None and _CLASS_NAMES is not None:
        return _MODEL, _CLASS_NAMES

    with _MODEL_LOCK:
        if _VALIDATOR is None:
            try:
                _ML_LOAD_ERROR = None
                from ml.crop_validator import CropSystemValidator
                _VALIDATOR = CropSystemValidator.get_instance()
                _MODEL = _VALIDATOR.disease_model
                _CLASS_NAMES = _VALIDATOR.disease_classes
            except Exception as e:
                _ML_LOAD_ERROR = str(e)
                print(f"[ML ERROR] Failed to initialize CropSystemValidator: {e}", flush=True)
                _VALIDATOR = None
        return _MODEL, _CLASS_NAMES


def get_validator():
    """Return preloaded CropSystemValidator singleton."""
    global _VALIDATOR
    if _VALIDATOR is None:
        load_ml_model()
    return _VALIDATOR


def load_crop_recommender():
    """Load CropRecommender model singleton."""
    global _CROP_RECOMMENDER
    if _CROP_RECOMMENDER is None:
        with _RECOMMENDER_LOCK:
            if _CROP_RECOMMENDER is None:
                try:
                    from ml.crop_recommendation.predict import get_recommender
                    _CROP_RECOMMENDER = get_recommender()
                    print("[ML SUCCESS] CropRecommender model loaded successfully.")
                except Exception as e:
                    print(f"[ML ERROR] Failed to load CropRecommender: {e}")
                    _CROP_RECOMMENDER = None
    return _CROP_RECOMMENDER


def _is_ajax_request():
    return (
        request.headers.get("X-Requested-With") == "XMLHttpRequest"
        or "application/json" in request.headers.get("Accept", "")
    )


def _encode_preview_data_uri(img_pil, max_size=320):
    """Create a small in-memory JPEG thumbnail data URI for rejected images without writing to disk."""
    try:
        thumb = img_pil if img_pil.mode == "RGB" else img_pil.convert("RGB")
        thumb = thumb.copy()
        thumb.thumbnail((max_size, max_size))
        buf = io.BytesIO()
        thumb.save(buf, format="JPEG", quality=80, optimize=True)
        b64 = base64.b64encode(buf.getvalue()).decode("ascii")
        return f"data:image/jpeg;base64,{b64}"
    except Exception:
        return None


def _save_compressed_leaf_image(img_pil, prefix="leaf"):
    """Save a compact JPEG copy (max 800px) to static/uploads only for persisted successful predictions."""
    saved_filename = f"{prefix}_{uuid.uuid4().hex[:12]}.jpg"
    save_path = os.path.join(app.config["UPLOAD_FOLDER"], saved_filename)
    out_img = img_pil if img_pil.mode == "RGB" else img_pil.convert("RGB")
    if max(out_img.size) > 800:
        out_img = out_img.copy()
        out_img.thumbnail((800, 800))
    out_img.save(save_path, format="JPEG", quality=85, optimize=True)
    return saved_filename

def allowed_file(filename):
    """Check if file extension is allowed."""
    return "." in filename and filename.rsplit(".", 1)[1].lower() in app.config["ALLOWED_EXTENSIONS"]


def create_auth_token(user_id):
    """Generate a signed, expiring token for decoupled Vercel -> Render API authentication."""
    return _TOKEN_SERIALIZER.dumps({"uid": int(user_id)})


def verify_auth_token(token):
    """Verify a Bearer token and return user_id or None."""
    if not token:
        return None
    try:
        data = _TOKEN_SERIALIZER.loads(token, max_age=app.config["TOKEN_MAX_AGE_SECONDS"])
        return data.get("uid")
    except (BadSignature, SignatureExpired, Exception):
        return None


def _get_authenticated_user_id():
    """Resolve user_id from Flask session or Authorization: Bearer <token> header."""
    if "user_id" in session:
        return session["user_id"]
    auth_header = request.headers.get("Authorization", "")
    if auth_header.startswith("Bearer "):
        token = auth_header[7:].strip()
        return verify_auth_token(token)
    return None


def login_required(f):
    """Decorator to enforce user authentication on routes."""
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if "user_id" not in session:
            flash("Please log in to access this page.", "warning")
            return redirect(url_for("login", next=request.url))
        return f(*args, **kwargs)
    return decorated_function


def api_login_required(f):
    """Decorator enforcing session or Bearer token authentication for JSON API routes."""
    @wraps(f)
    def decorated_function(*args, **kwargs):
        uid = _get_authenticated_user_id()
        if not uid:
            return jsonify({"success": False, "error": "Authentication required. Please log in."}), 401
        return f(*args, **kwargs)
    return decorated_function

@app.context_processor
def inject_template_context():
    """Inject session-backed user metadata, language state, and translation helpers without DB queries."""
    current_user = None
    if "user_id" in session:
        current_user = {
            "id": session["user_id"],
            "name": session.get("user_name", "User"),
        }

    cur_lang = get_current_language()
    return {
        "current_user": current_user,
        "current_language": cur_lang,
        "current_language_name": SUPPORTED_LANGUAGES.get(cur_lang, "English"),
        "supported_languages": SUPPORTED_LANGUAGES,
        "t": t,
        "get_crop_display": get_crop_display,
        "get_disease_display": get_disease_display
    }


@app.route("/health")
@app.route("/api/health")
def health_check():
    """Lightweight health check endpoint for Render / Vercel frontend / load balancers."""
    ml_ready = _VALIDATOR is not None
    rec_ready = _CROP_RECOMMENDER is not None
    if ml_ready and rec_ready:
        status_str = "ok"
    elif _ML_LOAD_ERROR:
        status_str = "error"
    else:
        status_str = "warming_up"

    payload = {
        "status": status_str,
        "ml_ready": ml_ready,
        "recommender_ready": rec_ready,
        "db_engine": db_module.DB_ENGINE,
    }
    if _ML_LOAD_ERROR:
        payload["error"] = _ML_LOAD_ERROR

    # Render deploy probe (/health) waits until TensorFlow models are loaded before routing traffic
    if request.path == "/health" and not ml_ready:
        return jsonify(payload), 503
    return jsonify(payload), 200

@app.route("/set-language/<lang_code>")
def set_language(lang_code):
    """Change the active interface language and redirect back to previous page."""
    if lang_code in SUPPORTED_LANGUAGES:
        session["language"] = lang_code
    next_url = request.args.get("next") or request.referrer or url_for("index")
    if not next_url.startswith("/") or "set-language" in next_url:
        next_url = url_for("index")
    return redirect(next_url)

# ==========================================================
# AUTHENTICATION ROUTES
# ==========================================================

@app.route("/")
def index():
    """Landing page."""
    return render_template("index.html")

@app.route("/register", methods=["GET", "POST"])
def register():
    """User registration."""
    if "user_id" in session:
        return redirect(url_for("dashboard"))

    if request.method == "POST":
        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        confirm_password = request.form.get("confirm_password", "")

        if not name or not email or not password:
            flash("All fields are required.", "danger")
            return render_template("register.html", name=name, email=email)

        if len(password) < 6:
            flash("Password must be at least 6 characters long.", "danger")
            return render_template("register.html", name=name, email=email)

        if password != confirm_password:
            flash("Passwords do not match.", "danger")
            return render_template("register.html", name=name, email=email)

        try:
            existing = get_user_by_email(email)
            if existing:
                flash("An account with this email already exists. Please log in.", "warning")
                return redirect(url_for("login"))

            pwd_hash = generate_password_hash(password)
            user_id = create_user(name, email, pwd_hash)
            session["user_id"] = user_id
            session["user_name"] = name
            flash(f"Welcome, {name}! Your account has been registered successfully.", "success")
            return redirect(url_for("dashboard"))
        except Exception as e:
            flash(f"Database error during registration: {e}", "danger")
            return render_template("register.html", name=name, email=email)

    return render_template("register.html")

@app.route("/login", methods=["GET", "POST"])
def login():
    """User login."""
    if "user_id" in session:
        return redirect(url_for("dashboard"))

    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")

        if not email or not password:
            flash("Please enter both email and password.", "danger")
            return render_template("login.html", email=email)

        try:
            user = get_user_by_email(email)
            if not user or not check_password_hash(user["password_hash"], password):
                flash("Invalid email address or password.", "danger")
                return render_template("login.html", email=email)

            session["user_id"] = user["id"]
            session["user_name"] = user["name"]
            flash(f"Welcome back, {user['name']}!", "success")
            next_page = request.args.get("next")
            return redirect(next_page if next_page else url_for("dashboard"))
        except Exception as e:
            flash(f"Error communicating with database: {e}", "danger")
            return render_template("login.html", email=email)

    return render_template("login.html")

@app.route("/logout")
def logout():
    """User logout."""
    session.clear()
    flash("You have been logged out successfully.", "info")
    return redirect(url_for("login"))

# ==========================================================
# APPLICATION DASHBOARD & PREDICTION ROUTES
# ==========================================================

@app.route("/dashboard")
@login_required
def dashboard():
    """User dashboard showing summary statistics and recent predictions."""
    user_id = session["user_id"]
    try:
        stats = get_user_statistics(user_id)
        recent_preds = get_user_predictions(user_id, limit=5)
        recent_crops = get_user_crop_recommendations(user_id, limit=3)
        return render_template("dashboard.html", stats=stats, recent_predictions=recent_preds, recent_crops=recent_crops)
    except Exception as e:
        flash(f"Failed to load dashboard data: {e}", "danger")
        return render_template("dashboard.html", stats={}, recent_predictions=[], recent_crops=[])

def _extract_and_verify_leaf_image():
    """
    Validate and decode uploaded leaf file or camera_base64 completely in memory.
    Returns (img_pil, source_prefix, error_msg, status_code).
    """
    file = request.files.get("image")
    camera_base64 = request.form.get("camera_base64", "").strip()
    if not camera_base64 and request.is_json:
        json_body = request.get_json(silent=True) or {}
        camera_base64 = str(json_body.get("camera_base64", "")).strip()

    if (not file or file.filename == "") and not camera_base64:
        return None, None, "Please select a leaf image file to upload or capture a leaf photo using the camera.", 400

    img_bytes = None
    source_prefix = "leaf"
    try:
        if file and file.filename != "":
            if not allowed_file(file.filename):
                return None, None, "Unsupported file format. Please upload JPG, JPEG, or PNG images.", 400
            img_bytes = file.read()
        elif camera_base64:
            source_prefix = "leaf_cam"
            encoded = camera_base64.split(",", 1)[1] if "," in camera_base64 else camera_base64
            img_bytes = base64.b64decode(encoded)

        if not img_bytes:
            return None, None, "Uploaded image file is empty.", 400

        if len(img_bytes) > app.config["MAX_CONTENT_LENGTH"]:
            return None, None, "The uploaded image file is too large (maximum allowed size: 16 MB).", 413

        with Image.open(io.BytesIO(img_bytes)) as verify_img:
            verify_img.verify()

        with Image.open(io.BytesIO(img_bytes)) as loaded_img:
            loaded_img.load()
            return loaded_img.copy(), source_prefix, None, 200
    except Exception as e:
        return None, None, f"Invalid or corrupted image: {e}", 400


def _run_leaf_diagnosis_pipeline(img_pil, source_prefix, user_id, lang="en"):
    """
    Shared Crop-Constrained Disease Prediction + Persistence helper used by both /predict and /api/predict.
    """
    t_req_start = time.perf_counter()
    validator = get_validator()
    if validator is None:
        return None, "Prediction engine is currently unavailable. Please try again shortly.", 503

    diagnosis = validator.diagnose_leaf_image(img_pil)
    status = diagnosis.get("status")
    lang = lang if lang in SUPPORTED_LANGUAGES else "en"

    if status in ("unsupported_crop", "invalid_image", "ambiguous_disease"):
        preview_uri = _encode_preview_data_uri(img_pil)
        return {
            "status": status,
            "is_low_confidence": status == "ambiguous_disease",
            "title": diagnosis.get("title"),
            "message": diagnosis.get("message"),
            "detected_candidate": diagnosis.get("detected_candidate") or diagnosis.get("crop"),
            "supported_crops": diagnosis.get("supported_crops", []),
            "confidence": diagnosis.get("confidence"),
            "preview_data_uri": preview_uri,
            "timings": diagnosis.get("timings"),
            "total_request_ms": round((time.perf_counter() - t_req_start) * 1000.0, 2),
        }, None, 200

    if status != "success":
        return None, f"Diagnosis unavailable: {diagnosis.get('message', 'Uncertain prediction')}", 422

    rec_info = diagnosis.get("recommendation", {})
    crop_clean = diagnosis["crop"]
    disease_clean = diagnosis["disease"]
    predicted_class = diagnosis.get("class_name", "")
    confidence = diagnosis.get("confidence", 95.0)

    saved_filename = _save_compressed_leaf_image(img_pil, prefix=source_prefix)
    preview_uri = _encode_preview_data_uri(img_pil, max_size=480)

    cure_treatment_text = "\n".join(rec_info.get("treatment_or_cure", [])) if isinstance(rec_info.get("treatment_or_cure"), list) else str(rec_info.get("treatment_or_cure", ""))
    prevention_text = "\n".join(rec_info.get("prevention", [])) if isinstance(rec_info.get("prevention"), list) else str(rec_info.get("prevention", ""))
    chemical_info_text = str(rec_info.get("chemical_information", ""))
    recovery_period_text = str(rec_info.get("recovery_period", ""))
    rec_1_text = str(rec_info.get("recommendation_1", ""))
    rec_2_text = str(rec_info.get("recommendation_2", ""))

    pred_id = save_prediction(
        user_id=user_id,
        crop=crop_clean,
        disease=disease_clean,
        class_name=predicted_class,
        confidence=confidence,
        image_name=saved_filename,
        cure_treatment=cure_treatment_text,
        chemical_info=chemical_info_text,
        prevention=prevention_text,
        recovery_period=recovery_period_text,
        recommendation_1=rec_1_text,
        recommendation_2=rec_2_text,
    )

    localized_rec = get_disease_recommendation(predicted_class, lang=lang) or rec_info
    total_req_ms = round((time.perf_counter() - t_req_start) * 1000.0, 2)
    print(f"[TIMING] Leaf prediction saved id={pred_id} in {total_req_ms:.1f}ms (class={predicted_class}, conf={confidence}%)")

    return {
        "status": "success",
        "prediction_id": pred_id,
        "crop": crop_clean,
        "disease": disease_clean,
        "class_name": predicted_class,
        "confidence": confidence,
        "image_name": saved_filename,
        "image_url": url_for("static", filename=f"uploads/{saved_filename}", _external=True),
        "preview_data_uri": preview_uri,
        "localized_crop": get_crop_display(crop_clean, lang=lang),
        "localized_disease": get_disease_display(predicted_class, lang=lang),
        "recommendation": localized_rec,
        "prediction": {
            "id": pred_id,
            "crop": crop_clean,
            "disease": disease_clean,
            "class_name": predicted_class,
            "confidence": confidence,
            "image_name": saved_filename,
            "cure_treatment": cure_treatment_text,
            "chemical_information": chemical_info_text,
            "prevention": prevention_text,
            "recovery_period": recovery_period_text,
            "recommendation_1": rec_1_text,
            "recommendation_2": rec_2_text,
        },
        "timings": diagnosis.get("timings"),
        "total_request_ms": total_req_ms,
    }, None, 200


@app.route("/predict", methods=["GET", "POST"])
@login_required
def predict():
    """Leaf disease prediction page (Upload Leaf Photo or Camera Capture)."""
    if request.method == "GET":
        return render_template("predict.html")

    user_id = session["user_id"]
    is_ajax = _is_ajax_request()

    img_pil, source_prefix, err_msg, err_code = _extract_and_verify_leaf_image()
    if err_msg:
        if is_ajax:
            return jsonify({"success": False, "error": err_msg}), err_code
        flash(err_msg, "warning" if "Please select" in err_msg else "danger")
        return redirect(url_for("predict"))

    try:
        cur_lang = get_current_language()
        outcome, diag_err, diag_code = _run_leaf_diagnosis_pipeline(img_pil, source_prefix, user_id, lang=cur_lang)
        if diag_err:
            if is_ajax:
                return jsonify({"success": False, "error": diag_err}), diag_code
            flash(diag_err, "warning" if diag_code == 422 else "danger")
            return redirect(url_for("predict"))

        status = outcome["status"]
        if status != "success":
            ctx = dict(
                status="unsupported_crop" if status == "ambiguous_disease" else status,
                is_low_confidence=outcome["is_low_confidence"],
                image_name=None,
                preview_data_uri=outcome["preview_data_uri"],
                title=outcome["title"] or ("Unsupported Crop" if status == "unsupported_crop" else "Invalid / Non-Leaf Image"),
                message=outcome["message"],
                detected_candidate=outcome["detected_candidate"],
                supported_crops=outcome["supported_crops"],
                confidence=outcome["confidence"],
                prediction=None,
                recommendation=None,
            )
            if is_ajax:
                return jsonify({
                    "success": True,
                    "status": status,
                    "result_html": render_template("result.html", is_partial=True, **ctx),
                    "timings": outcome.get("timings"),
                })
            return render_template("result.html", **ctx)

        pred_id = outcome["prediction_id"]
        if is_ajax:
            result_html = render_template(
                "result.html",
                is_partial=True,
                status="success",
                is_low_confidence=False,
                prediction=outcome["prediction"],
                recommendation=outcome["recommendation"],
                image_name=outcome["image_name"],
                confidence=outcome["confidence"],
                localized_crop=outcome["localized_crop"],
                localized_disease=outcome["localized_disease"],
            )
            return jsonify({
                "success": True,
                "status": "success",
                "prediction_id": pred_id,
                "redirect_url": url_for("view_result", prediction_id=pred_id),
                "result_html": result_html,
                "timings": outcome.get("timings"),
                "total_request_ms": outcome.get("total_request_ms"),
            })

        return redirect(url_for("view_result", prediction_id=pred_id))
    except Exception as e:
        msg = f"Error occurred during image inference: {e}"
        if is_ajax:
            return jsonify({"success": False, "error": msg}), 500
        flash(msg, "danger")
        return redirect(url_for("predict"))

@app.route("/result/<int:prediction_id>")
@login_required
def view_result(prediction_id):
    """Display full prediction result and agricultural recommendations."""
    user_id = session["user_id"]
    try:
        pred_record = get_prediction_by_id(prediction_id, user_id)
        if not pred_record:
            flash("Prediction record not found or unauthorized.", "warning")
            return redirect(url_for("dashboard"))

        req_lang = request.args.get("lang")
        if req_lang in SUPPORTED_LANGUAGES:
            session["language"] = req_lang

        cur_lang = get_current_language()
        rec_info = get_disease_recommendation(pred_record["class_name"], lang=cur_lang)

        return render_template(
            "result.html",
            status="success",
            is_low_confidence=False,
            prediction=pred_record,
            recommendation=rec_info,
            image_name=pred_record["image_name"],
            confidence=pred_record["confidence"],
            localized_crop=get_crop_display(pred_record["crop"], lang=cur_lang),
            localized_disease=get_disease_display(pred_record["class_name"], lang=cur_lang)
        )
    except Exception as e:
        flash(f"Failed to load prediction result: {e}", "danger")
        return redirect(url_for("dashboard"))

@app.route("/history")
@login_required
def history():
    """User-isolated prediction history."""
    user_id = session["user_id"]
    try:
        records = get_user_predictions(user_id)
        return render_template("history.html", predictions=records)
    except Exception as e:
        flash(f"Failed to load history: {e}", "danger")
        return render_template("history.html", predictions=[])

# ==========================================================
# CROP RECOMMENDATION ROUTES
# ==========================================================

@app.route("/crop-recommendation", methods=["GET", "POST"])
@app.route("/recommend-crop", methods=["GET", "POST"])
@login_required
def recommend_crop():
    """Precision Agriculture: Soil & Climate based Crop Recommendation."""
    if request.method == "GET":
        return render_template("crop_recommendation.html")

    user_id = session["user_id"]
    try:
        n = float(request.form.get("nitrogen", 0))
        p = float(request.form.get("phosphorus", 0))
        k = float(request.form.get("potassium", 0))
        temp = float(request.form.get("temperature", 0))
        hum = float(request.form.get("humidity", 0))
        ph = float(request.form.get("ph", 0))
        rainfall = float(request.form.get("rainfall", 0))
    except (ValueError, TypeError):
        flash("Invalid numerical values provided. Please enter valid soil and climate numbers.", "danger")
        return redirect(url_for("recommend_crop"))

    recommender = load_crop_recommender()
    if recommender is None:
        flash("Crop recommendation engine is temporarily unavailable. Please try again later.", "danger")
        return redirect(url_for("recommend_crop"))

    res = recommender.predict(n, p, k, temp, hum, ph, rainfall)
    if not res.get("success"):
        flash(res.get("error", "Failed to compute crop recommendation."), "danger")
        return redirect(url_for("recommend_crop"))

    recommended_crop = res["recommended_crop"]
    confidence = res["confidence"]
    top_suggestions = res["top_recommendations"]
    inputs = res["inputs"]

    crop_info = get_crop_catalog_info(recommended_crop)

    rec_id = save_crop_recommendation(
        user_id=user_id,
        nitrogen=n,
        phosphorus=p,
        potassium=k,
        temperature=temp,
        humidity=hum,
        ph=ph,
        rainfall=rainfall,
        recommended_crop=recommended_crop,
        confidence=confidence,
        top_suggestions=top_suggestions
    )

    return render_template(
        "crop_result.html",
        recommended_crop=recommended_crop,
        confidence=confidence,
        top_suggestions=top_suggestions,
        inputs=inputs,
        crop_info=crop_info,
        recommendation_id=rec_id
    )

@app.route("/crop-result/<int:rec_id>")
@login_required
def view_crop_result(rec_id):
    """View historical crop recommendation record."""
    user_id = session["user_id"]
    rec = get_crop_recommendation_by_id(rec_id, user_id)
    if not rec:
        flash("Crop recommendation record not found or unauthorized.", "warning")
        return redirect(url_for("crop_history"))

    crop_info = get_crop_catalog_info(rec["recommended_crop"])
    inputs = {
        "N": rec["nitrogen"], "P": rec["phosphorus"], "K": rec["potassium"],
        "temperature": rec["temperature"], "humidity": rec["humidity"],
        "ph": rec["ph"], "rainfall": rec["rainfall"]
    }
    return render_template(
        "crop_result.html",
        recommended_crop=rec["recommended_crop"],
        confidence=rec["confidence"],
        top_suggestions=rec.get("top_suggestions", []),
        inputs=inputs,
        crop_info=crop_info,
        recommendation_id=rec["id"]
    )

@app.route("/crop-history")
@login_required
def crop_history():
    """User-isolated past crop recommendation history."""
    user_id = session["user_id"]
    try:
        records = get_user_crop_recommendations(user_id)
        return render_template("crop_history.html", recommendations=records)
    except Exception as e:
        flash(f"Failed to load crop history: {e}", "danger")
        return render_template("crop_history.html", recommendations=[])

# ==========================================================
# REST API ENDPOINTS (Vercel Frontend + External Clients)
# ==========================================================

@app.route("/api/auth/register", methods=["POST"])
def api_register():
    """Register a new user and return signed Bearer token."""
    data = request.get_json(silent=True) or {}
    name = str(data.get("name", "")).strip()
    email = str(data.get("email", "")).strip().lower()
    password = str(data.get("password", ""))
    confirm_password = data.get("confirm_password")

    if not name or not email or not password:
        return jsonify({"success": False, "error": "Name, email, and password are required."}), 400
    if len(password) < 6:
        return jsonify({"success": False, "error": "Password must be at least 6 characters long."}), 400
    if confirm_password is not None and password != str(confirm_password):
        return jsonify({"success": False, "error": "Passwords do not match."}), 400

    try:
        if get_user_by_email(email):
            return jsonify({"success": False, "error": "An account with this email already exists."}), 409
        user_id = create_user(name, email, generate_password_hash(password))
        session["user_id"] = user_id
        session["user_name"] = name
        token = create_auth_token(user_id)
        return jsonify({
            "success": True,
            "token": token,
            "user": {"id": user_id, "name": name, "email": email},
        }), 201
    except Exception as e:
        return jsonify({"success": False, "error": f"Database error during registration: {e}"}), 500


@app.route("/api/auth/login", methods=["POST"])
def api_login():
    """Authenticate user and return signed Bearer token."""
    data = request.get_json(silent=True) or {}
    email = str(data.get("email", "")).strip().lower()
    password = str(data.get("password", ""))

    if not email or not password:
        return jsonify({"success": False, "error": "Please enter both email and password."}), 400

    try:
        user = get_user_by_email(email)
        if not user or not check_password_hash(user["password_hash"], password):
            return jsonify({"success": False, "error": "Invalid email address or password."}), 401
        session["user_id"] = user["id"]
        session["user_name"] = user["name"]
        token = create_auth_token(user["id"])
        return jsonify({
            "success": True,
            "token": token,
            "user": {"id": user["id"], "name": user["name"], "email": user["email"]},
        })
    except Exception as e:
        return jsonify({"success": False, "error": f"Error communicating with database: {e}"}), 500


@app.route("/api/auth/logout", methods=["POST"])
def api_logout():
    """Clear server session."""
    session.clear()
    return jsonify({"success": True, "message": "Logged out successfully."})


@app.route("/api/auth/me", methods=["GET"])
@api_login_required
def api_me():
    """Return authenticated user profile."""
    uid = _get_authenticated_user_id()
    user = get_user_by_id(uid)
    if not user:
        return jsonify({"success": False, "error": "User not found."}), 404
    return jsonify({"success": True, "user": user})


@app.route("/api/dashboard", methods=["GET"])
@api_login_required
def api_dashboard():
    """Return user statistics and recent prediction / crop recommendation records."""
    uid = _get_authenticated_user_id()
    try:
        stats = get_user_statistics(uid)
        recent_preds = get_user_predictions(uid, limit=5)
        recent_crops = get_user_crop_recommendations(uid, limit=3)
        for p in recent_preds:
            if p.get("image_name"):
                p["image_url"] = url_for("static", filename=f"uploads/{p['image_name']}", _external=True)
        return jsonify({
            "success": True,
            "stats": stats,
            "recent_predictions": recent_preds,
            "recent_crops": recent_crops,
        })
    except Exception as e:
        return jsonify({"success": False, "error": f"Failed to load dashboard data: {e}"}), 500


@app.route("/api/predict", methods=["POST"])
@api_login_required
def api_predict_disease():
    """JSON API endpoint for two-stage crop-constrained leaf disease diagnosis."""
    uid = _get_authenticated_user_id()
    lang = (
        request.form.get("lang")
        or request.args.get("lang")
        or (request.get_json(silent=True) or {}).get("lang")
        or "en"
    )
    if lang not in SUPPORTED_LANGUAGES:
        lang = "en"

    img_pil, source_prefix, err_msg, err_code = _extract_and_verify_leaf_image()
    if err_msg:
        return jsonify({"success": False, "error": err_msg}), err_code

    try:
        outcome, diag_err, diag_code = _run_leaf_diagnosis_pipeline(img_pil, source_prefix, uid, lang=lang)
        if diag_err:
            return jsonify({"success": False, "error": diag_err}), diag_code
        return jsonify({"success": True, **outcome})
    except Exception as e:
        return jsonify({"success": False, "error": f"Error occurred during image inference: {e}"}), 500


@app.route("/api/predictions", methods=["GET"])
@api_login_required
def api_predictions_history():
    """Return authenticated user's disease prediction history."""
    uid = _get_authenticated_user_id()
    lang = request.args.get("lang", "en")
    if lang not in SUPPORTED_LANGUAGES:
        lang = "en"
    try:
        records = get_user_predictions(uid)
        for rec in records:
            if rec.get("image_name"):
                rec["image_url"] = url_for("static", filename=f"uploads/{rec['image_name']}", _external=True)
            rec["localized_crop"] = get_crop_display(rec["crop"], lang=lang)
            rec["localized_disease"] = get_disease_display(rec["class_name"], lang=lang)
        return jsonify({"success": True, "count": len(records), "predictions": records})
    except Exception as e:
        return jsonify({"success": False, "error": f"Failed to load history: {e}"}), 500


@app.route("/api/predictions/<int:prediction_id>", methods=["GET"])
@api_login_required
def api_prediction_detail(prediction_id):
    """Return single prediction record with localized agronomic recommendation."""
    uid = _get_authenticated_user_id()
    lang = request.args.get("lang", "en")
    if lang not in SUPPORTED_LANGUAGES:
        lang = "en"
    try:
        pred_record = get_prediction_by_id(prediction_id, uid)
        if not pred_record:
            return jsonify({"success": False, "error": "Prediction record not found or unauthorized."}), 404
        if pred_record.get("image_name"):
            pred_record["image_url"] = url_for("static", filename=f"uploads/{pred_record['image_name']}", _external=True)
        rec_info = get_disease_recommendation(pred_record["class_name"], lang=lang)
        return jsonify({
            "success": True,
            "prediction": pred_record,
            "recommendation": rec_info,
            "localized_crop": get_crop_display(pred_record["crop"], lang=lang),
            "localized_disease": get_disease_display(pred_record["class_name"], lang=lang),
        })
    except Exception as e:
        return jsonify({"success": False, "error": f"Failed to load prediction result: {e}"}), 500


@app.route("/api/crop/recommend", methods=["POST"])
def api_recommend_crop():
    """API endpoint for precision crop recommendation (persists when authenticated)."""
    data = request.get_json(silent=True) or {}
    try:
        n = float(data.get("N", data.get("nitrogen", 0)))
        p = float(data.get("P", data.get("phosphorus", 0)))
        k = float(data.get("K", data.get("potassium", 0)))
        temp = float(data.get("temperature", 0))
        hum = float(data.get("humidity", 0))
        ph = float(data.get("ph", 0))
        rainfall = float(data.get("rainfall", 0))
    except (ValueError, TypeError):
        return jsonify({"success": False, "error": "Invalid numerical parameters."}), 400

    recommender = load_crop_recommender()
    if not recommender:
        return jsonify({"success": False, "error": "Crop recommender service unavailable."}), 503

    res = recommender.predict(n, p, k, temp, hum, ph, rainfall)
    if not res.get("success"):
        return jsonify({"success": False, "error": res.get("error")}), 400

    crop_info = get_crop_catalog_info(res["recommended_crop"])
    rec_id = None
    uid = _get_authenticated_user_id()
    if uid:
        try:
            rec_id = save_crop_recommendation(
                user_id=uid,
                nitrogen=n,
                phosphorus=p,
                potassium=k,
                temperature=temp,
                humidity=hum,
                ph=ph,
                rainfall=rainfall,
                recommended_crop=res["recommended_crop"],
                confidence=res["confidence"],
                top_suggestions=res["top_recommendations"],
            )
        except Exception as e:
            print(f"[DB WARNING] Could not persist API crop recommendation: {e}")

    return jsonify({
        "success": True,
        "message": "Crop recommendation calculated successfully.",
        "data": {
            "recommendation_id": rec_id,
            "recommended_crop": res["recommended_crop"],
            "confidence": res["confidence"],
            "top_recommendations": res["top_recommendations"],
            "inputs": res["inputs"],
            "crop_information": crop_info,
        }
    })


@app.route("/api/crop/history", methods=["GET"])
@api_login_required
def api_crop_history():
    """Return authenticated user's crop recommendation history."""
    uid = _get_authenticated_user_id()
    try:
        records = get_user_crop_recommendations(uid)
        return jsonify({"success": True, "count": len(records), "recommendations": records})
    except Exception as e:
        return jsonify({"success": False, "error": f"Failed to load crop history: {e}"}), 500


@app.route("/api/crop/history/<int:rec_id>", methods=["GET"])
@api_login_required
def api_crop_history_detail(rec_id):
    """Return single crop recommendation record."""
    uid = _get_authenticated_user_id()
    rec = get_crop_recommendation_by_id(rec_id, uid)
    if not rec:
        return jsonify({"success": False, "error": "Crop recommendation record not found or unauthorized."}), 404
    crop_info = get_crop_catalog_info(rec["recommended_crop"])
    return jsonify({"success": True, "recommendation": rec, "crop_information": crop_info})


@app.route("/api/crops", methods=["GET"])
def api_crops_catalog():
    """API endpoint to list 22 supported crops catalog."""
    crops = get_all_crop_catalog()
    return jsonify({"success": True, "count": len(crops), "data": crops})


@app.route("/api/translations/<lang_code>", methods=["GET"])
def api_translations(lang_code):
    """Return translation dictionary for Vercel frontend localization."""
    if lang_code not in SUPPORTED_LANGUAGES:
        return jsonify({"success": False, "error": "Unsupported language code."}), 404
    from translations.i18n import _TRANSLATIONS
    return jsonify({
        "success": True,
        "language": lang_code,
        "language_name": SUPPORTED_LANGUAGES[lang_code],
        "translations": _TRANSLATIONS.get(lang_code, _TRANSLATIONS.get("en", {})),
    })

# ==========================================================
# ERROR HANDLERS
# ==========================================================

@app.errorhandler(404)
def page_not_found(e):
    if request.path.startswith("/api/"):
        return jsonify({"success": False, "error": "Endpoint not found."}), 404
    return render_template("404.html"), 404

@app.errorhandler(500)
def internal_server_error(e):
    if request.path.startswith("/api/"):
        return jsonify({"success": False, "error": "Internal server error."}), 500
    return render_template("500.html"), 500

@app.errorhandler(413)
def request_entity_too_large(e):
    msg = "The uploaded image file is too large (maximum allowed size: 16 MB)."
    if _is_ajax_request() or request.path.startswith("/api/"):
        return jsonify({"success": False, "error": msg}), 413
    flash(msg, "danger")
    return redirect(url_for("predict"))


def initialize_app():
    """Initialize DB, knowledge-base cache, and preload all ML models once."""
    t0 = time.perf_counter()
    init_db()
    get_disease_info_cache()
    load_ml_model()
    load_crop_recommender()
    gc.collect()
    print(f"[STARTUP] Smart Crop AI ready in {time.perf_counter() - t0:.3f}s")


if __name__ == "__main__":
    initialize_app()
    app.run(host="127.0.0.1", port=int(os.getenv("PORT", 5000)), debug=Config.DEBUG)
