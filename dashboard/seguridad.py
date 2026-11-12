"""Seguridad de SIGMA: bloqueo por intentos fallidos, cabeceras HTTP y bitácora.

- Bloqueo: tras LOGIN_MAX_INTENTOS fallos seguidos con el mismo usuario (o desde la misma IP),
  se bloquea el inicio de sesión durante LOGIN_BLOQUEO_MINUTOS. Evita adivinar contraseñas.
- Cabeceras: Content-Security-Policy con nonce (solo se ejecutan los scripts de SIGMA y Chart.js),
  Permissions-Policy y no guardar en caché las páginas con datos del local.
- Bitácora: registra quién hizo cada acción importante (tabla bitacora_accion + logs/seguridad.log).
"""
import logging
import secrets

from django.conf import settings
from django.core.cache import cache
from django.db import transaction

registro = logging.getLogger('sigma.seguridad')

# Orígenes externos permitidos para scripts (biblioteca de gráficos)
CDN_SCRIPTS = 'https://cdn.jsdelivr.net'


# ---------------------------------------------------------------------------
# Bloqueo por intentos fallidos
# ---------------------------------------------------------------------------

def ip_cliente(request):
    # En modo local no hay proxy: se usa la dirección directa (no se confía en X-Forwarded-For)
    return request.META.get('REMOTE_ADDR', '')


def _claves(usuario, ip):
    return [f'sigma:login:usuario:{(usuario or "").strip().lower()}', f'sigma:login:ip:{ip}']


def esta_bloqueado(usuario, ip):
    return any(cache.get(c, 0) >= settings.LOGIN_MAX_INTENTOS for c in _claves(usuario, ip))


def registrar_fallo(usuario, ip):
    segundos = settings.LOGIN_BLOQUEO_MINUTOS * 60
    for c in _claves(usuario, ip):
        cache.add(c, 0, segundos)
        try:
            cache.incr(c)
        except ValueError:
            cache.set(c, 1, segundos)
    registro.warning('Inicio de sesión fallido usuario=%r ip=%s', usuario, ip)
    if esta_bloqueado(usuario, ip):
        registro.warning('Bloqueo temporal de inicio de sesión usuario=%r ip=%s', usuario, ip)


def limpiar_fallos(usuario, ip):
    cache.delete_many(_claves(usuario, ip))


# ---------------------------------------------------------------------------
# Cabeceras de seguridad
# ---------------------------------------------------------------------------

class CabecerasSeguridadMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        request.csp_nonce = secrets.token_urlsafe(16)
        respuesta = self.get_response(request)
        nonce = request.csp_nonce
        respuesta.setdefault('Content-Security-Policy', '; '.join([
            "default-src 'self'",
            f"script-src 'self' 'nonce-{nonce}' {CDN_SCRIPTS}",
            "style-src 'self' 'unsafe-inline'",
            "img-src 'self' data:",
            "connect-src 'self'",
            "font-src 'self'",
            "object-src 'none'",
            "base-uri 'self'",
            "form-action 'self'",
            "frame-ancestors 'none'",
        ]))
        respuesta.setdefault('Permissions-Policy', 'camera=(), microphone=(), geolocation=(), payment=()')
        # Las páginas con datos del local no quedan guardadas en el navegador ni en equipos compartidos
        if getattr(request, 'user', None) is not None and request.user.is_authenticated:
            respuesta['Cache-Control'] = 'no-store, private'
        return respuesta


# ---------------------------------------------------------------------------
# Bitácora
# ---------------------------------------------------------------------------

def anotar(request, accion, detalle=''):
    """Guarda una acción en la bitácora. Si la tabla aún no existe (falta migrate), solo la deja en el log."""
    from .models import BitacoraAccion  # import local: evita ciclos al cargar la app

    user = request.user if request.user.is_authenticated else None
    nombre = user.get_username() if user else ''
    ip = ip_cliente(request)
    registro.info('%s usuario=%r ip=%s %s', accion, nombre, ip, detalle)
    try:
        with transaction.atomic():  # punto de guardado: un error aquí no arrastra la operación principal
            BitacoraAccion.objects.create(usuario=user, nombre_usuario=nombre, accion=accion, detalle=detalle[:500], ip=ip or None)
    except Exception:  # noqa: BLE001 - la bitácora nunca debe impedir trabajar
        registro.exception('No se pudo guardar la bitácora (¿falta ejecutar migrate?)')
