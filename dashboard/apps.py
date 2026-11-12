from django.apps import AppConfig
from django.db.models.signals import post_migrate

# Permisos del panel de administración que recibe el rol Administrador (además de ver todo SIGMA)
PERMISOS_ADMINISTRADOR = [
    ('auth', 'user', ['add', 'change', 'view']),
    ('auth', 'group', ['view']),
    ('dashboard', 'diminsumo', ['change', 'view']),
    ('dashboard', 'horariolocal', ['change', 'view']),
    ('dashboard', 'diacerrado', ['add', 'change', 'delete', 'view']),
    ('dashboard', 'bitacoraaccion', ['view']),
]


def asignar_permisos_roles(sender, **kwargs):
    """Después de cada migrate: crea los roles si faltan y da al Administrador los permisos del panel."""
    from django.contrib.auth.models import Group, Permission

    from .roles import ROLES, ADMINISTRADOR

    for nombre in ROLES:
        Group.objects.get_or_create(name=nombre)
    grupo = Group.objects.get(name=ADMINISTRADOR)
    for app, modelo, acciones in PERMISOS_ADMINISTRADOR:
        codigos = [f'{a}_{modelo}' for a in acciones]
        grupo.permissions.add(*Permission.objects.filter(content_type__app_label=app, codename__in=codigos))


class DashboardConfig(AppConfig):
    name = 'dashboard'
    verbose_name = 'SIGMA'

    def ready(self):
        post_migrate.connect(asignar_permisos_roles, sender=self)
