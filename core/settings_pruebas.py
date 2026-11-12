"""Configuración solo para las pruebas automáticas: usa SQLite en memoria.

Así las pruebas no necesitan Docker y nunca tocan la base analítica real.
Uso:  venv\\Scripts\\python.exe manage.py test --settings=core.settings_pruebas
"""
import os

os.environ.setdefault('DJANGO_SECRET_KEY', 'clave-solo-para-pruebas')
os.environ.setdefault('WAREHOUSE_USER', 'pruebas')
os.environ.setdefault('WAREHOUSE_PASSWORD', 'pruebas')

from .settings import *  # noqa: E402,F401,F403

DATABASES = {'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}}
PASSWORD_HASHERS = ['django.contrib.auth.hashers.MD5PasswordHasher']  # más rápido; solo en pruebas
LOGGING = {'version': 1, 'disable_existing_loggers': False}
