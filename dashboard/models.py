from django.conf import settings
from django.db import models

# Base analítica (OLAP) de SIGMA: esquema estrella descrito en el Anexo 1 del informe.
# Dimensiones (dim_*), hechos (fact_*) y resultados del motor predictivo.
# Los campos odoo_* guardan el identificador de origen en Odoo y evitan duplicados
# cuando el ETL corre más de una vez; quedan vacíos en los datos de prueba.


# ---------------------------------------------------------------------------
# Dimensiones
# ---------------------------------------------------------------------------

class DimFecha(models.Model):
    fecha =models.DateField(primary_key=True)
    dia_semana = models.SmallIntegerField()  # 1 = lunes … 7 = domingo
    es_fin_de_semana = models.BooleanField()
    es_feriado = models.BooleanField()
    nombre_feriado = models.CharField(max_length=100, blank=True)
    es_quincena = models.BooleanField()
    mes = models.SmallIntegerField()
    anio = models.SmallIntegerField()

    class Meta:
        db_table = 'dim_fecha'

    def __str__(self):
        return str(self.fecha)


class DimProducto(models.Model):
    producto_id = models.AutoField(primary_key=True)
    odoo_product_id = models.IntegerField(unique=True, null=True, blank=True)
    nombre = models.CharField(max_length=150)
    categoria = models.CharField(max_length=80)
    precio_venta = models.DecimalField(max_digits=10, decimal_places=2)
    activo = models.BooleanField(default=True)

    class Meta:
        db_table = 'dim_producto'

    def __str__(self):
        return self.nombre


class DimInsumo(models.Model):
    insumo_id = models.AutoField(primary_key=True)
    odoo_product_id = models.IntegerField(unique=True, null=True, blank=True)
    nombre = models.CharField(max_length=150)
    unidad_medida = models.CharField(max_length=10)  # kg, L, u
    costo_unitario = models.DecimalField(max_digits=10, decimal_places=2)
    # Los textos de ayuda se muestran en el panel (Usuarios e insumos → Insumos) para que el administrador
    # sepa qué está marcando
    stock_minimo = models.DecimalField(
        'stock mínimo', max_digits=10, decimal_places=3, default=0,
        help_text='Cantidad que siempre debería quedar como respaldo. La compra sugerida busca dejar el stock sobre este '
                  'mínimo. Si el insumo tiene una regla de reabastecimiento en Odoo, este valor se reemplaza por el de Odoo '
                  'en cada actualización.')
    vida_util_dias = models.SmallIntegerField(
        'vida útil (días)', null=True, blank=True,
        help_text='Cuántos días dura en buen estado. Si lo indicas, la compra sugerida no cubre más días que estos, '
                  'para no comprar algo que se va a echar a perder.')
    es_perecible = models.BooleanField(
        'perecible', default=False,
        help_text='Se echa a perder rápido (carnes, verduras, pan). Se identifica en Inventario y en Mermas se compara '
                  'cuánto se bota frente a lo que se compra.')
    es_critico = models.BooleanField(
        'crítico', default=False,
        help_text='Márcalo si el insumo es clave para preparar los platos. SIGMA proyecta su consumo y lo muestra en '
                  'Compras con una cantidad sugerida. Si no lo marcas, solo aparece en Inventario (stock frente al mínimo) '
                  'y su compra queda a tu criterio.')
    # Solo para insumos con menos de 8 semanas de historia: el modelo todavía no puede proyectarlos
    consumo_semanal_estimado = models.DecimalField(
        'consumo semanal estimado', max_digits=10, decimal_places=3, null=True, blank=True,
        help_text='Cuánto se usa en una semana normal. Solo se usa mientras el insumo tenga menos de 8 semanas de historia.')
    # Issue #3: el ETL crea los insumos nuevos de Odoo sin revisar; se marca al guardarlo en el panel
    revisado = models.BooleanField(
        'revisado', default=False,
        help_text='Se marca solo al guardar el insumo en el panel. Los insumos nuevos que llegan desde Odoo quedan sin '
                  'revisar y SIGMA avisa en Inicio hasta que alguien los configure.')

    class Meta:
        db_table = 'dim_insumo'
        verbose_name = 'insumo'
        verbose_name_plural = 'insumos'

    def __str__(self):
        return self.nombre


class RecetaInsumo(models.Model):
    """Detalle de la receta (BOM) de cada plato: convierte ventas en consumo de insumos."""
    receta_id = models.AutoField(primary_key=True)
    producto = models.ForeignKey(DimProducto, on_delete=models.CASCADE, related_name='receta')
    insumo = models.ForeignKey(DimInsumo, on_delete=models.PROTECT, related_name='recetas')
    cantidad_por_unidad = models.DecimalField(max_digits=10, decimal_places=4)
    odoo_bom_line_id = models.IntegerField(unique=True, null=True, blank=True)

    class Meta:
        db_table = 'receta_insumo'
        constraints = [models.UniqueConstraint(fields=['producto', 'insumo'], name='receta_producto_insumo_unico')]


# ---------------------------------------------------------------------------
# Hechos
# ---------------------------------------------------------------------------

class FactVenta(models.Model):
    """Un registro por ticket del POS."""
    venta_id = models.BigAutoField(primary_key=True)
    odoo_order_id = models.IntegerField(unique=True, null=True, blank=True)
    ticket = models.CharField(max_length=50)
    fecha = models.ForeignKey(DimFecha, on_delete=models.PROTECT, db_column='fecha')
    fecha_hora = models.DateTimeField()
    total_venta = models.DecimalField(max_digits=12, decimal_places=2)
    metodo_pago = models.CharField(max_length=20, blank=True)

    class Meta:
        db_table = 'fact_venta'

    def __str__(self):
        return f"{self.ticket} - ${self.total_venta}"


class FactVentaDetalle(models.Model):
    """Una fila por línea de ticket."""
    detalle_id = models.BigAutoField(primary_key=True)
    venta = models.ForeignKey(FactVenta, on_delete=models.CASCADE, related_name='detalle')
    producto = models.ForeignKey(DimProducto, on_delete=models.PROTECT)
    cantidad = models.DecimalField(max_digits=10, decimal_places=3)
    precio_unitario = models.DecimalField(max_digits=10, decimal_places=2)
    subtotal = models.DecimalField(max_digits=12, decimal_places=2)

    class Meta:
        db_table = 'fact_venta_detalle'


class FactConsumoInsumo(models.Model):
    """Consumo diario por insumo; es la serie que usa el modelo predictivo."""
    ORIGENES = [('receta', 'Receta'), ('movimiento', 'Movimiento de stock')]

    consumo_id = models.BigAutoField(primary_key=True)
    fecha = models.ForeignKey(DimFecha, on_delete=models.PROTECT, db_column='fecha')
    insumo = models.ForeignKey(DimInsumo, on_delete=models.PROTECT)
    cantidad_consumida = models.DecimalField(max_digits=12, decimal_places=3)
    origen = models.CharField(max_length=10, choices=ORIGENES, default='receta')

    class Meta:
        db_table = 'fact_consumo_insumo'
        constraints = [models.UniqueConstraint(fields=['fecha', 'insumo', 'origen'], name='consumo_fecha_insumo_unico')]


class FactCompra(models.Model):
    """Recepciones de insumos del proveedor."""
    compra_id = models.BigAutoField(primary_key=True)
    odoo_move_id = models.IntegerField(unique=True, null=True, blank=True)
    fecha = models.ForeignKey(DimFecha, on_delete=models.PROTECT, db_column='fecha')
    insumo = models.ForeignKey(DimInsumo, on_delete=models.PROTECT)
    cantidad = models.DecimalField(max_digits=12, decimal_places=3)
    costo_unitario = models.DecimalField(max_digits=10, decimal_places=2)
    costo_total = models.DecimalField(max_digits=12, decimal_places=2)

    class Meta:
        db_table = 'fact_compra'


class FactMerma(models.Model):
    """Bajas de inventario por pérdida (stock.scrap en Odoo)."""
    MOTIVOS = [
        ('caducidad', 'Caducidad'),
        ('descomposicion', 'Descomposición'),
        ('dano_operativo', 'Daño operativo'),
    ]

    merma_id = models.BigAutoField(primary_key=True)
    odoo_scrap_id = models.IntegerField(unique=True, null=True, blank=True)
    fecha = models.ForeignKey(DimFecha, on_delete=models.PROTECT, db_column='fecha')
    insumo = models.ForeignKey(DimInsumo, on_delete=models.PROTECT)
    cantidad = models.DecimalField(max_digits=10, decimal_places=3)
    motivo = models.CharField(max_length=30, choices=MOTIVOS)
    costo_total = models.DecimalField(max_digits=12, decimal_places=2)

    class Meta:
        db_table = 'fact_merma'


class FactStockDiario(models.Model):
    """Foto diaria del stock de cada insumo (04:00)."""
    stock_id = models.BigAutoField(primary_key=True)
    fecha = models.ForeignKey(DimFecha, on_delete=models.PROTECT, db_column='fecha')
    insumo = models.ForeignKey(DimInsumo, on_delete=models.PROTECT)
    cantidad_disponible = models.DecimalField(max_digits=12, decimal_places=3)
    valor_stock = models.DecimalField(max_digits=12, decimal_places=2)

    class Meta:
        db_table = 'fact_stock_diario'
        constraints = [models.UniqueConstraint(fields=['fecha', 'insumo'], name='stock_fecha_insumo_unico')]


# ---------------------------------------------------------------------------
# Resultados del motor predictivo y bitácora del ETL
# ---------------------------------------------------------------------------

class PrediccionDemanda(models.Model):
    prediccion_id = models.BigAutoField(primary_key=True)
    insumo = models.ForeignKey(DimInsumo, on_delete=models.CASCADE)
    fecha_objetivo = models.DateField()  # fecha futura: no se exige que exista en dim_fecha
    fecha_generacion = models.DateTimeField()
    cantidad_predicha = models.DecimalField(max_digits=12, decimal_places=3)
    limite_inferior = models.DecimalField(max_digits=12, decimal_places=3)
    limite_superior = models.DecimalField(max_digits=12, decimal_places=3)
    version_modelo = models.CharField(max_length=20)

    class Meta:
        db_table = 'prediccion_demanda'
        indexes = [models.Index(fields=['insumo', 'fecha_objetivo'])]


class SugerenciaCompra(models.Model):
    ESTADOS = [('pendiente', 'Pendiente'), ('ajustada', 'Ajustada'), ('comprada', 'Comprada')]

    sugerencia_id = models.BigAutoField(primary_key=True)
    insumo = models.ForeignKey(DimInsumo, on_delete=models.CASCADE)
    fecha_generacion = models.DateTimeField()
    horizonte_dias = models.SmallIntegerField()  # 7 o 14
    demanda_proyectada = models.DecimalField(max_digits=12, decimal_places=3)
    stock_actual = models.DecimalField(max_digits=12, decimal_places=3)
    stock_minimo = models.DecimalField(max_digits=12, decimal_places=3)
    cantidad_sugerida = models.DecimalField(max_digits=12, decimal_places=3)  # demanda + stock mínimo − stock actual (0 si es negativa)
    cantidad_ajustada = models.DecimalField(max_digits=12, decimal_places=3, null=True, blank=True)  # la que decide el administrador
    estado = models.CharField(max_length=15, choices=ESTADOS, default='pendiente')

    class Meta:
        db_table = 'sugerencia_compra'

    @property
    def cantidad_final(self):
        """La cantidad ajustada por el administrador o, si no la cambió, la sugerida."""
        return self.cantidad_sugerida if self.cantidad_ajustada is None else self.cantidad_ajustada


class MetricaModelo(models.Model):
    """Precisión del modelo por insumo y versión (validación histórica)."""
    metrica_id = models.BigAutoField(primary_key=True)
    insumo = models.ForeignKey(DimInsumo, on_delete=models.CASCADE)
    fecha_evaluacion = models.DateField()
    mape = models.DecimalField(max_digits=7, decimal_places=2)
    rmse = models.DecimalField(max_digits=12, decimal_places=3)
    mape_referencia = models.DecimalField(max_digits=7, decimal_places=2, null=True, blank=True)  # repetir la semana anterior
    rmse_referencia = models.DecimalField(max_digits=12, decimal_places=3, null=True, blank=True)
    version_modelo = models.CharField(max_length=20)

    class Meta:
        db_table = 'metrica_modelo'


class EtlEjecucion(models.Model):
    ESTADOS = [('EN_CURSO', 'En curso'), ('OK', 'OK'), ('ERROR', 'Error'), ('PARCIAL', 'Parcial')]

    ejecucion_id = models.BigAutoField(primary_key=True)
    inicio = models.DateTimeField()
    fin = models.DateTimeField(null=True, blank=True)
    estado = models.CharField(max_length=10, choices=ESTADOS, default='EN_CURSO')
    registros_cargados = models.IntegerField(default=0)
    mensaje_error = models.TextField(blank=True)

    class Meta:
        db_table = 'etl_ejecucion'


class EjecucionPipeline(models.Model):
    """Actualizaciones lanzadas desde la web con «Actualizar datos»: ETL desde Odoo + proyección rápida.

    Guarda cuánto demoró cada parte, para mostrarlo en Inicio. La corrida nocturna programada no pasa por aquí.
    """
    ESTADOS = [('EN_CURSO', 'En curso'), ('OK', 'OK'), ('ERROR', 'Error')]

    ejecucion_id = models.BigAutoField(primary_key=True)
    inicio = models.DateTimeField()
    fin_etl = models.DateTimeField(null=True, blank=True)
    fin = models.DateTimeField(null=True, blank=True)
    estado = models.CharField(max_length=10, choices=ESTADOS, default='EN_CURSO')
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True)
    mensaje = models.TextField(blank=True)

    class Meta:
        db_table = 'ejecucion_pipeline'
        ordering = ['-inicio']

    @staticmethod
    def segundos(desde, hasta):
        return round((hasta - desde).total_seconds()) if desde and hasta else None

    @property
    def duracion(self):
        return self.segundos(self.inicio, self.fin)

    @property
    def duracion_etl(self):
        return self.segundos(self.inicio, self.fin_etl)

    @property
    def duracion_proyeccion(self):
        return self.segundos(self.fin_etl, self.fin)


# ---------------------------------------------------------------------------
# Calendario del local: qué días abre. Lo define el administrador en el panel.
# El motor predictivo proyecta 0 en los días cerrados (ver scripts/proyeccion.py).
# ---------------------------------------------------------------------------

DIAS_SEMANA = ['lunes', 'martes', 'miercoles', 'jueves', 'viernes', 'sabado', 'domingo']


class HorarioLocal(models.Model):
    """Días de la semana que abre el local. Hay una sola fila (se crea con la migración)."""
    abre_lunes = models.BooleanField('Lunes', default=True)
    abre_martes = models.BooleanField('Martes', default=True)
    abre_miercoles = models.BooleanField('Miércoles', default=True)
    abre_jueves = models.BooleanField('Jueves', default=True)
    abre_viernes = models.BooleanField('Viernes', default=True)
    abre_sabado = models.BooleanField('Sábado', default=True)
    abre_domingo = models.BooleanField('Domingo', default=True)

    class Meta:
        db_table = 'horario_local'
        verbose_name = 'horario del local'
        verbose_name_plural = 'horario del local'

    def __str__(self):
        abiertos = [self._meta.get_field(f'abre_{d}').verbose_name for d in DIAS_SEMANA if getattr(self, f'abre_{d}')]
        return 'Abre: ' + (', '.join(abiertos) if abiertos else 'ningún día')

    @classmethod
    def actual(cls):
        return cls.objects.get_or_create(pk=1)[0]

    def abre(self, fecha):
        return getattr(self, f'abre_{DIAS_SEMANA[fecha.weekday()]}')


class DiaCerrado(models.Model):
    """Día puntual en que el local no abre (un feriado, vacaciones, un arreglo).

    Un feriado que no está en esta lista se considera abierto si su día de la semana está en el horario.
    """
    fecha = models.DateField(unique=True)
    motivo = models.CharField(max_length=100, blank=True)

    class Meta:
        db_table = 'dia_cerrado'
        ordering = ['fecha']
        verbose_name = 'día cerrado'
        verbose_name_plural = 'días cerrados'

    def __str__(self):
        return f'{self.fecha:%d-%m-%Y}' + (f' ({self.motivo})' if self.motivo else '')


def dias_cerrados(desde, hasta):
    """Fechas entre desde y hasta (incluidas) en que el local no abre, según el horario y los días cerrados."""
    from datetime import timedelta
    horario = HorarioLocal.actual()
    puntuales = set(DiaCerrado.objects.filter(fecha__gte=desde, fecha__lte=hasta).values_list('fecha', flat=True))
    dias = ((hasta - desde).days + 1) if hasta >= desde else 0
    return {d for d in (desde + timedelta(days=n) for n in range(dias)) if d in puntuales or not horario.abre(d)}


# ---------------------------------------------------------------------------
# Bitácora de acciones de los usuarios (versión final con inicio de sesión)
# ---------------------------------------------------------------------------

class BitacoraAccion(models.Model):
    """Quién hizo qué y cuándo: inicios de sesión, compras ajustadas o marcadas, descargas.

    Es una tabla nueva: no cambia ninguna tabla existente de la base analítica.
    """
    bitacora_id = models.BigAutoField(primary_key=True)
    fecha_hora = models.DateTimeField(auto_now_add=True, db_index=True)
    usuario = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True)
    nombre_usuario = models.CharField(max_length=150, blank=True)  # se conserva aunque se borre el usuario
    accion = models.CharField(max_length=40)
    detalle = models.CharField(max_length=500, blank=True)
    ip = models.GenericIPAddressField(null=True, blank=True)

    class Meta:
        db_table = 'bitacora_accion'
        ordering = ['-fecha_hora']
        verbose_name = 'acción de la bitácora'
        verbose_name_plural = 'bitácora de acciones'

    def __str__(self):
        return f'{self.fecha_hora:%d-%m-%Y %H:%M} {self.nombre_usuario} {self.accion}'
