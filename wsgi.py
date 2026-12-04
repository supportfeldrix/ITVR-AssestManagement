"""Production entry point:  gunicorn -c gunicorn.conf.py wsgi:application"""
import app as _app

_app.startup()  # create/upgrade the database and start the backup scheduler
application = _app.app
