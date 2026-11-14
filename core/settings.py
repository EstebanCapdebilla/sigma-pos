"""
Configuración de Django para SIGMA (versión final, uso local).

Los datos secretos (clave secreta y contraseñas) se leen del archivo .env
de la raíz del proyecto. Para crearlo, copia .env.ejemplo como .env y revisa los valores.
"""
from pathlib import Path

from .entorno import booleano, cargar_env, lista, texto

BASE_DIR = Path(__file__).resolve().parent.parent
cargar_env(BASE_DIR / '.env')

# ---------------------------------------------------------------------------
# Seguridad básica
# ---------------------------------------------------------------------------
SECRET_KEY = texto('DJANGO_SECRET_KEY')
DEBUG = booleano('DJANGO_DEBUG', False)
# Solo se aceptan visitas al propio computador (modo local)
ALLOWED_HOSTS = lista('DJANGO_ALLOWED_HOSTS', '127.0.0.1,localhost')

INSTALLED_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    'dashboard',
]

MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    # Todas las páginas piden iniciar sesión, salvo las marcadas con @login_not_required
    'django.contrib.auth.middleware.LoginRequiredMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
    'dashboard.seguridad.CabecerasSeguridadMiddleware',
]

ROOT_URLCONF = 'core.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        # Carpeta templates/: reemplaza plantillas de Django (el panel de administración con la estética de SIGMA)
        'DIRS': [BASE_DIR / 'templates'],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
                'dashboard.roles.contexto_roles',
            ],
        },
    },
]

WSGI_APPLICATION = 'core.wsgi.application'

# ---------------------------------------------------------------------------
# Base de datos analítica (PostgreSQL en Docker, puerto 5434)
# ---------------------------------------------------------------------------
DATABASES = {
    'default': {
        'ENGINE': 'django.db.backends.postgresql',
        'NAME': texto('WAREHOUSE_DB', 'django_warehouse'),
        'USER': texto('WAREHOUSE_USER'),
        'PASSWORD': texto('WAREHOUSE_PASSWORD'),
        'HOST': texto('WAREHOUSE_HOST', '127.0.0.1'),
        'PORT': texto('WAREHOUSE_PORT', '5434'),
        'CONN_MAX_AGE': 60,
    }
}

# ---------------------------------------------------------------------------
# Inicio de sesión y contraseñas
# ---------------------------------------------------------------------------
LOGIN_URL = 'login'
LOGIN_REDIRECT_URL = 'dashboard:inicio'
LOGOUT_REDIRECT_URL = 'login'

AUTH_PASSWORD_VALIDATORS = [
    {'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator'},
    {'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator', 'OPTIONS': {'min_length': 10}},
    {'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator'},
    {'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator'},
]

# Bloqueo por intentos fallidos (dashboard/seguridad.py)
LOGIN_MAX_INTENTOS = int(texto('LOGIN_MAX_INTENTOS', '5'))
LOGIN_BLOQUEO_MINUTOS = int(texto('LOGIN_BLOQUEO_MINUTOS', '15'))

# La sesión dura un turno de trabajo y se cierra al cerrar el navegador
SESSION_COOKIE_AGE = 60 * 60 * 10
SESSION_EXPIRE_AT_BROWSER_CLOSE = True
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = 'Lax'
CSRF_COOKIE_HTTPONLY = True
CSRF_COOKIE_SAMESITE = 'Lax'

# En modo local se usa http; si algún día se publica con HTTPS, poner DJANGO_HTTPS=true en .env
if booleano('DJANGO_HTTPS', False):
    SESSION_COOKIE_SECURE = True
    CSRF_COOKIE_SECURE = True
    SECURE_SSL_REDIRECT = True
    SECURE_HSTS_SECONDS = 60 * 60 * 24 * 30
    SECURE_PROXY_SSL_HEADER = ('HTTP_X_FORWARDED_PROTO', 'https')

SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = 'same-origin'
SECURE_CROSS_ORIGIN_OPENER_POLICY = 'same-origin'
X_FRAME_OPTIONS = 'DENY'

# Memoria para contar intentos fallidos de inicio de sesión
CACHES = {'default': {'BACKEND': 'django.core.cache.backends.locmem.LocMemCache', 'LOCATION': 'sigma'}}

# ---------------------------------------------------------------------------
# Idioma, hora y archivos estáticos
# ---------------------------------------------------------------------------
LANGUAGE_CODE = 'es-cl'
TIME_ZONE = 'America/Santiago'  # la base guarda en UTC porque USE_TZ = True
USE_I18N = True
USE_TZ = True

STATIC_URL = 'static/'
STATIC_ROOT = BASE_DIR / 'staticfiles'

# Registro de eventos de seguridad (inicios de sesión, bloqueos, cambios) en logs/seguridad.log
(BASE_DIR / 'logs').mkdir(exist_ok=True)
LOGGING = {
    'version': 1,
    'disable_existing_loggers': False,
    'formatters': {'simple': {'format': '{asctime} {levelname} {message}', 'style': '{'}},
    'handlers': {
        'archivo': {'class': 'logging.FileHandler', 'filename': BASE_DIR / 'logs' / 'seguridad.log',
                    'formatter': 'simple', 'encoding': 'utf-8'},
        'consola': {'class': 'logging.StreamHandler', 'formatter': 'simple'},
    },
    'loggers': {'sigma.seguridad': {'handlers': ['archivo', 'consola'], 'level': 'INFO'}},
}

# Correos: no se envían; si Django genera uno, se muestra en la consola
EMAIL_BACKEND = 'django.core.mail.backends.console.EmailBackend'
