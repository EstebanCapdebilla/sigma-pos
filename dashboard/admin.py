"""Panel de administración (http://localhost:8000/admin/), solo para usuarios con "Es staff".

Desde aquí el administrador crea usuarios, les asigna el rol (grupo Administrador o Encargado)
y ajusta los datos de cada insumo que el ETL no trae desde Odoo.
"""
from django.contrib import admin

from .models import BitacoraAccion, DimInsumo


@admin.register(DimInsumo)
class InsumoAdmin(admin.ModelAdmin):
    list_display = ('nombre', 'unidad_medida', 'stock_minimo', 'vida_util_dias', 'es_perecible', 'es_critico', 'costo_unitario')
    list_editable = ('stock_minimo', 'vida_util_dias', 'es_perecible', 'es_critico')
    list_filter = ('es_perecible', 'es_critico', 'unidad_medida')
    search_fields = ('nombre',)
    ordering = ('nombre',)
    # Nombre, unidad y costo vienen de Odoo: se editan allá para no perder el cambio en el próximo ETL
    readonly_fields = ('odoo_product_id', 'nombre', 'unidad_medida', 'costo_unitario')

    def has_add_permission(self, request):
        return False  # los insumos nacen en Odoo

    def has_delete_permission(self, request, obj=None):
        return False  # borrar un insumo borraría su historial


@admin.register(BitacoraAccion)
class BitacoraAdmin(admin.ModelAdmin):
    list_display = ('fecha_hora', 'nombre_usuario', 'accion', 'detalle', 'ip')
    list_filter = ('accion',)
    search_fields = ('nombre_usuario', 'detalle')
    date_hierarchy = 'fecha_hora'

    # La bitácora no se puede editar ni borrar desde el panel
    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
