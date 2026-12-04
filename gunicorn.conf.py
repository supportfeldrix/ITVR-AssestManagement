"""Gunicorn settings. Everything can be overridden with environment variables.

  BIND       address to listen on          (default 127.0.0.1:5051)
  CERT_FILE  PEM certificate -> serve HTTPS directly   (omit when a proxy / OpenShift route does TLS)
  KEY_FILE   PEM private key for CERT_FILE
"""
import os

bind = os.environ.get("BIND", "127.0.0.1:5051")

# IMPORTANT: keep ONE worker process. The backup scheduler runs inside the app and the data lives in
# SQLite; several workers would run the scheduler several times over. Concurrency comes from threads.
workers = 1
threads = int(os.environ.get("THREADS", "8"))
timeout = 60
graceful_timeout = 20

certfile = os.environ.get("CERT_FILE") or None
keyfile = os.environ.get("KEY_FILE") or None

accesslog = "-"
errorlog = "-"
loglevel = os.environ.get("LOG_LEVEL", "info")
