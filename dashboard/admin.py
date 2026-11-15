"""Panel de administración (http://localhost:8000/admin/), solo para usuarios con "Es staff".

Desde aquí el administrador crea usuarios, les asigna el rol (grupo Administrador o Encargado)
y ajusta los datos de cada insumo que el ETL no trae desde Odoo.
"""
from django.contrib import admin

from .models import BitacoraAccion, DiaCerrado, DimInsumo, HorarioLocal


@admin.register(DimInsumo)
class InsumoAdmin(admin.ModelAdmin):
    # La explicación de cada columna está en templates/admin/dashboard/diminsumo/change_list.html
    list_display = ('nombre', 'revisado', 'unidad_medida', 'stock_minimo', 'vida_util_dias', 'es_perecible', 'es_critico',
                    'consumo_semanal_estimado', 'costo_unitario')
    list_editable = ('stock_minimo', 'vida_util_dias', 'es_perecible', 'es_critico', 'consumo_semanal_estimado')
    list_filter = ('revisado', 'es_perecible', 'es_critico', 'unidad_medida')
    search_fields = ('nombre',)
    ordering = ('revisado', 'nombre')  # los insumos nuevos sin revisar quedan arriba
    actions = ('marcar_revisados',)
    # Nombre, unidad y costo vienen de Odoo: se editan allá para no perder el cambio en el próximo ETL
    readonly_fields = ('odoo_product_id', 'nombre', 'unidad_medida', 'costo_unitario', 'revisado')
    fields = ('nombre', 'unidad_medida', 'costo_unitario', 'es_critico', 'stock_minimo', 'es_perecible', 'vida_util_dias',
              'consumo_semanal_estimado', 'revisado', 'odoo_product_id')

    def save_model(self, request, obj, form, change):
        # Guardar un insumo (en su ficha o en la tabla) cuenta como revisarlo
        obj.revisado = True
        super().save_model(request, obj, form, change)

    @admin.action(description='Marcar como revisados (sin cambiar nada más)')
    def marcar_revisados(self, request, queryset):
        n = queryset.filter(revisado=False).update(revisado=True)
        self.message_user(request, f'{n} insumo(s) marcados como revisados.')

    def has_add_permission(self, request):
        return False  # los insumos nacen en Odoo

    def has_delete_permission(self, request, obj=None):
        return False  # borrar un insumo borraría su historial


@admin.register(HorarioLocal)
class HorarioAdmin(admin.ModelAdmin):
    """Una sola fila: los días de la semana que abre el local."""
    fieldsets = ((None, {
        'fields': (('abre_lunes', 'abre_martes', 'abre_miercoles', 'abre_jueves', 'abre_viernes', 'abre_sabado', 'abre_domingo'),),
        'description': 'Marca los días de la semana que abre el local. SIGMA no proyecta consumo para los días que no abre. '
                       'Los feriados se consideran abiertos: si el local cierra alguno, agrégalo en «Días cerrados».',
    }),)

    def has_add_permission(self, request):
        return not HorarioLocal.objects.exists()

    def has_delete_permission(self, request, obj=None):
        return False


@admin.register(DiaCerrado)
class DiaCerradoAdmin(admin.ModelAdmin):
    list_display = ('fecha', 'motivo')
    date_hierarchy = 'fecha'
    search_fields = ('motivo',)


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
