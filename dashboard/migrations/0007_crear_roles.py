"""Crea los grupos de usuarios (roles) de SIGMA: Administrador y Encargado.

Ver dashboard/roles.py para lo que puede hacer cada uno.
"""
from django.db import migrations

ROLES = ['Administrador', 'Encargado']


def crear(apps, schema_editor):
    Group = apps.get_model('auth', 'Group')
    for nombre in ROLES:
        Group.objects.get_or_create(name=nombre)


def quitar(apps, schema_editor):
    apps.get_model('auth', 'Group').objects.filter(name__in=ROLES, user__isnull=True).delete()


class Migration(migrations.Migration):

    dependencies = [
        ('auth', '0012_alter_user_first_name_max_length'),
        ('dashboard', '0006_bitacora_accion'),
    ]

    operations = [migrations.RunPython(crear, quitar)]
