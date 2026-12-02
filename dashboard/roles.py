"""Roles de SIGMA.

Cada usuario pertenece a un grupo de Django (se crean con: manage.py crear_roles):

  Administrador  (dueño del local): ve todo, ajusta compras, ve ventas, la bitácora
                 y entra al panel de administración para crear usuarios y editar insumos.
  Encargado      (cocina / compras): ve Inicio, Compras, Inventario y Mermas, y puede
                 ajustar o marcar compras. No ve los montos de ventas ni la bitácora.

Un superusuario cuenta como Administrador. Un usuario sin grupo no puede ver los datos.
"""
from functools import wraps

from django.core.exceptions import PermissionDenied

ADMINISTRADOR = 'Administrador'
ENCARGADO = 'Encargado'
ROLES = (ADMINISTRADOR, ENCARGADO)


def grupos(user):
    if not user.is_authenticated:
        return set()
    if not hasattr(user, '_sigma_grupos'):
        user._sigma_grupos = set(user.groups.values_list('name', flat=True))
    return user._sigma_grupos


def es_administrador(user):
    return user.is_authenticated and (user.is_superuser or ADMINISTRADOR in grupos(user))


def es_encargado(user):
    return user.is_authenticated and ENCARGADO in grupos(user)


def tiene_rol(user):
    return es_administrador(user) or es_encargado(user)


def nombre_rol(user):
    if es_administrador(user):
        return ADMINISTRADOR
    if es_encargado(user):
        return ENCARGADO
    return 'Sin rol'


def requiere_rol(*permitidos):
    """Decorador para vistas: deja pasar solo a los roles indicados (sin argumentos: cualquier rol)."""
    def decorador(vista):
        @wraps(vista)
        def envoltura(request, *args, **kwargs):
            user = request.user
            if permitidos:
                autorizado = (ADMINISTRADOR in permitidos and es_administrador(user)) or \
                             (ENCARGADO in permitidos and es_encargado(user))
            else:
                autorizado = tiene_rol(user)
            if not autorizado:
                raise PermissionDenied
            return vista(request, *args, **kwargs)
        return envoltura
    return decorador


def contexto_roles(request):
    """Variables para todas las plantillas: qué puede ver el usuario en el menú."""
    user = getattr(request, 'user', None)
    if user is None or not user.is_authenticated:
        return {}
    return {
        'rol_usuario': nombre_rol(user),
        'puede_admin': es_administrador(user),
        'puede_operar': tiene_rol(user),
        # Issue #3: insumos nuevos de Odoo que nadie ha revisado. Es una función: la consulta solo se hace
        # en las páginas que muestran el aviso (Inicio y el panel).
        'insumos_sin_revisar': insumos_sin_revisar,
        # Botón «Actualizar datos» del menú: se desactiva mientras corre una actualización
        'actualizacion_en_curso': actualizacion_en_curso,
    }


# Una actualización «en curso» más antigua que esto se da por colgada y se puede lanzar otra
MINUTOS_ACTUALIZACION = 30


def actualizacion_en_curso():
    from datetime import timedelta

    from django.utils import timezone

    from .models import EjecucionPipeline
    limite = timezone.now() - timedelta(minutes=MINUTOS_ACTUALIZACION)
    return EjecucionPipeline.objects.filter(estado='EN_CURSO', inicio__gte=limite).first()


def insumos_sin_revisar():
    from .models import DimInsumo
    return list(DimInsumo.objects.filter(revisado=False).order_by('nombre').values_list('nombre', flat=True))
