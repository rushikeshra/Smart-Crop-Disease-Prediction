import os

bind = f"0.0.0.0:{os.getenv('PORT', '5000')}"
# Single worker prevents duplicating TensorFlow MobileNetV2 models across processes on low-RAM Render hosts
workers = int(os.getenv("WEB_CONCURRENCY", "1"))
worker_class = "gthread"
threads = int(os.getenv("GUNICORN_THREADS", "4"))
timeout = int(os.getenv("GUNICORN_TIMEOUT", "120"))
graceful_timeout = 30
keepalive = 5
max_requests = 0
accesslog = "-"
errorlog = "-"
loglevel = os.getenv("LOG_LEVEL", "info")
