"""Calendario del local: horario semanal (una fila, todos los días abiertos al inicio) y días cerrados.
Además, el consumo semanal estimado de cada insumo (para insumos con poca historia).

Agrega dos tablas y una columna opcional (vacía) en dim_insumo: no cambia ningún dato existente.
"""
from django.db import migrations, models


def crear_horario(apps, schema_editor):
    apps.get_model('dashboard', 'HorarioLocal').objects.get_or_create(pk=1)


class Migration(migrations.Migration):

    dependencies = [
        ('dashboard', '0007_crear_roles'),
    ]

    operations = [
        migrations.CreateModel(
            name='DiaCerrado',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('fecha', models.DateField(unique=True)),
                ('motivo', models.CharField(blank=True, max_length=100)),
            ],
            options={
                'verbose_name': 'día cerrado',
                'verbose_name_plural': 'días cerrados',
                'db_table': 'dia_cerrado',
                'ordering': ['fecha'],
            },
        ),
        migrations.CreateModel(
            name='HorarioLocal',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('abre_lunes', models.BooleanField(default=True, verbose_name='Lunes')),
                ('abre_martes', models.BooleanField(default=True, verbose_name='Martes')),
                ('abre_miercoles', models.BooleanField(default=True, verbose_name='Miércoles')),
                ('abre_jueves', models.BooleanField(default=True, verbose_name='Jueves')),
                ('abre_viernes', models.BooleanField(default=True, verbose_name='Viernes')),
                ('abre_sabado', models.BooleanField(default=True, verbose_name='Sábado')),
                ('abre_domingo', models.BooleanField(default=True, verbose_name='Domingo')),
            ],
            options={
                'verbose_name': 'horario del local',
                'verbose_name_plural': 'horario del local',
                'db_table': 'horario_local',
            },
        ),
        migrations.AddField(
            model_name='diminsumo',
            name='consumo_semanal_estimado',
            field=models.DecimalField(blank=True, decimal_places=3, help_text='Cuánto se usa en una semana normal. Solo se usa mientras el insumo tenga menos de 8 semanas de historia.', max_digits=10, null=True, verbose_name='consumo semanal estimado'),
        ),
        migrations.AlterModelOptions(
            name='diminsumo',
            options={'verbose_name': 'insumo', 'verbose_name_plural': 'insumos'},
        ),
        migrations.RunPython(crear_horario, migrations.RunPython.noop),
    ]
