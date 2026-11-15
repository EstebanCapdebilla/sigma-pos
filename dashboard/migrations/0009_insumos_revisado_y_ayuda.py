"""Insumos: textos de ayuda en el panel y el campo «revisado» (issue #3).

Los insumos que ya existen quedan como revisados (el administrador ya los conoce); solo los que
el ETL cree desde ahora quedan sin revisar y aparecen en el aviso de Inicio y del panel.
Los textos de ayuda no cambian ningún dato.
"""
from django.db import migrations, models


def marcar_existentes(apps, schema_editor):
    apps.get_model('dashboard', 'DimInsumo').objects.update(revisado=True)


class Migration(migrations.Migration):

    dependencies = [
        ('dashboard', '0008_calendario_local'),
    ]

    operations = [
        migrations.AddField(
            model_name='diminsumo',
            name='revisado',
            field=models.BooleanField(default=False, help_text='Se marca solo al guardar el insumo en el panel. Los insumos nuevos que llegan desde Odoo quedan sin revisar y SIGMA avisa en Inicio hasta que alguien los configure.', verbose_name='revisado'),
        ),
        migrations.AlterField(
            model_name='diminsumo',
            name='es_critico',
            field=models.BooleanField(default=False, help_text='Márcalo si el insumo es clave para preparar los platos. SIGMA proyecta su consumo y lo muestra en Compras con una cantidad sugerida. Si no lo marcas, solo aparece en Inventario (stock frente al mínimo) y su compra queda a tu criterio.', verbose_name='crítico'),
        ),
        migrations.AlterField(
            model_name='diminsumo',
            name='es_perecible',
            field=models.BooleanField(default=False, help_text='Se echa a perder rápido (carnes, verduras, pan). Se identifica en Inventario y en Mermas se compara cuánto se bota frente a lo que se compra.', verbose_name='perecible'),
        ),
        migrations.AlterField(
            model_name='diminsumo',
            name='stock_minimo',
            field=models.DecimalField(decimal_places=3, default=0, help_text='Cantidad que siempre debería quedar como respaldo. La compra sugerida busca dejar el stock sobre este mínimo. Si el insumo tiene una regla de reabastecimiento en Odoo, este valor se reemplaza por el de Odoo en cada actualización.', max_digits=10, verbose_name='stock mínimo'),
        ),
        migrations.AlterField(
            model_name='diminsumo',
            name='vida_util_dias',
            field=models.SmallIntegerField(blank=True, help_text='Cuántos días dura en buen estado. Si lo indicas, la compra sugerida no cubre más días que estos, para no comprar algo que se va a echar a perder.', null=True, verbose_name='vida útil (días)'),
        ),
        migrations.RunPython(marcar_existentes, migrations.RunPython.noop),
    ]
