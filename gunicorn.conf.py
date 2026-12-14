import os

bind = f"0.0.0.0:{os.getenv('PORT', '5000')}"
# Single worker prevents duplicating TensorFlow MobileNetV2 models across processes on low-RAM Render hosts
workers = int(os.getenv("WEB_CONCURRENCY", "1"))
preload_app = False
worker_class = "gthread"
threads = int(os.getenv("GUNICORN_THREADS", "4"))
timeout = int(os.getenv("GUNICORN_TIMEOUT", "120"))
graceful_timeout = 30
keepalive = 5
max_requests = 0
accesslog = "-"
errorlog = "-"
loglevel = os.getenv("LOG_LEVEL", "info")


def post_worker_init(worker):
    """Initialize DB, recommender, and preload TensorFlow strictly inside the forked worker."""
    import threading
    from app import init_db, get_disease_info_cache, load_crop_recommender, load_ml_model

    init_db()
    get_disease_info_cache()
    load_crop_recommender()
    threading.Thread(target=load_ml_model, name="ml-preloader", daemon=True).start()
