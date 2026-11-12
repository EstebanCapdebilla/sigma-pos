"""Configuración SOLO para ver el rediseño sin Docker: usa una base SQLite de demostración.

No toca la base analítica real (PostgreSQL). Los datos los crea scripts/crear_demo.py.
Uso:
    venv\\Scripts\\python.exe scripts\\crear_demo.py
    venv\\Scripts\\python.exe manage.py runserver 8001 --settings=core.settings_demo
"""
import os

os.environ.setdefault('DJANGO_SECRET_KEY', 'clave-solo-para-la-demo-del-rediseno')
os.environ.setdefault('WAREHOUSE_USER', 'demo')
os.environ.setdefault('WAREHOUSE_PASSWORD', 'demo')

from .settings import *  # noqa: E402,F401,F403
from .settings import BASE_DIR  # noqa: E402

DATABASES = {'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': BASE_DIR / 'demo_rediseno.sqlite3'}}
LOGGING = {'version': 1, 'disable_existing_loggers': False}
