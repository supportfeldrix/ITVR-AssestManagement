"""Entry point for the packaged (PyInstaller) builds of ITVR Asset Management.

  itvr-assets                          run the server
  itvr-assets reset-password <user>    admin recovery tools (same as manage.py)

Settings are environment variables (see README). On Windows they can also be put in
`itvr-assets.env` next to the program, one KEY=VALUE per line.
"""
import os
import sys

MANAGE_COMMANDS = ("reset-password", "unlock", "backup", "restore")
FROZEN = getattr(sys, "frozen", False)
EXE_DIR = os.path.dirname(sys.executable) if FROZEN else os.path.dirname(os.path.abspath(__file__))


def load_env_file(path):
    """Read KEY=VALUE lines. Real environment variables win over the file."""
    try:
        with open(path, encoding="utf-8") as fh:
            lines = fh.read().splitlines()
    except OSError:
        return
    for line in lines:
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        os.environ.setdefault(key.strip(), value)


def parse_bind(value):
    host, _, port = value.rpartition(":")
    return (host or "127.0.0.1", int(port))


def main():
    load_env_file(os.environ.get("ITVR_ENV_FILE") or os.path.join(EXE_DIR, "itvr-assets.env"))
    if FROZEN:  # the program folder is temporary or read-only, so keep data in its own folder
        os.environ.setdefault("DATA_DIR", os.path.join(EXE_DIR, "data"))

    if len(sys.argv) > 1 and sys.argv[1] in MANAGE_COMMANDS:
        import manage
        sys.exit(manage.main(["manage"] + sys.argv[1:]))
    if len(sys.argv) > 1:
        print(__doc__)
        sys.exit(2)

    import app as A
    from cheroot.wsgi import Server

    A.startup()
    bind = parse_bind(os.environ.get("BIND", "127.0.0.1:5051"))
    # One process only: the escalation checker, mailbox checker and backups run inside it.
    server = Server(bind, A.app, numthreads=int(os.environ.get("THREADS", "8")), server_name="ITVR")
    cert, key = os.environ.get("CERT_FILE"), os.environ.get("KEY_FILE")
    scheme = "http"
    if cert and key:
        import ssl
        from cheroot.ssl.builtin import BuiltinSSLAdapter
        adapter = BuiltinSSLAdapter(cert, key)
        adapter.context.minimum_version = ssl.TLSVersion.TLSv1_2
        server.ssl_adapter = adapter
        scheme = "https"
    try:
        with open(os.path.join(getattr(sys, "_MEIPASS", EXE_DIR), "VERSION")) as fh:
            version = fh.read().strip()
    except OSError:
        version = "dev"
    print("ITVR Asset Management %s listening on %s://%s:%d  (data folder: %s)" % (
        version, scheme, bind[0], bind[1], A.DATA_DIR), flush=True)
    try:
        server.start()
    except KeyboardInterrupt:
        server.stop()


if __name__ == "__main__":
    main()
