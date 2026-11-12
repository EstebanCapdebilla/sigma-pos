"""Carga los CSV de datos/sinteticos/ en la base analítica (esquema estrella).

Los datos de prueba no vienen de Odoo, así que los campos odoo_* quedan vacíos y se
conservan los identificadores de los CSV (producto_id, insumo_id, ticket_id...).

Como mezclar datos de prueba con datos reales falsearía los indicadores, el script
vacía primero las tablas del esquema estrella. Por eso exige confirmar con --reemplazar.
No toca la bitácora etl_ejecucion.

Uso (desde la raíz del proyecto):
    venv\\Scripts\\python.exe scripts\\cargar_datos_sinteticos.py --reemplazar
"""
import os
import sys
import time

import django
import pandas as pd

# Este archivo está en scripts/; se agrega la raíz del proyecto para encontrar core/ y dashboard/
RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RAIZ)
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'core.settings')
django.setup()

from django.db import connection, models, transaction

from dashboard.models import (
    DimFecha,
    DimInsumo,
    DimProducto,
    FactCompra,
    FactConsumoInsumo,
    FactMerma,
    FactStockDiario,
    FactVenta,
    FactVentaDetalle,
    MetricaModelo,
    PrediccionDemanda,
    RecetaInsumo,
    SugerenciaCompra,
)

DATOS = os.path.join(RAIZ, 'datos', 'sinteticos')
LOTE = 5000

# Orden de borrado: primero lo que depende de otras tablas
TABLAS = [SugerenciaCompra, PrediccionDemanda, MetricaModelo, FactVentaDetalle, FactVenta, FactConsumoInsumo,
          FactCompra, FactMerma, FactStockDiario, RecetaInsumo, DimProducto, DimInsumo, DimFecha]


def leer(nombre, **kw):
    return pd.read_csv(os.path.join(DATOS, nombre + '.csv'), **kw)


def insertar(modelo, filas):
    inicio = time.time()
    modelo.objects.bulk_create(filas, batch_size=LOTE)
    print(f'  {modelo._meta.db_table}: {len(filas):,} filas ({time.time() - inicio:.1f} s)')


def reiniciar_secuencias():
    """Ajusta los autoincrementales al máximo id cargado, para que el ETL siga desde ahí."""
    with connection.cursor() as c:
        for modelo in TABLAS:
            pk = modelo._meta.pk
            if not isinstance(pk, models.AutoField):  # dim_fecha usa la fecha como clave
                continue
            tabla, col = modelo._meta.db_table, pk.column
            c.execute(f"SELECT setval(pg_get_serial_sequence('{tabla}', '{col}'), "
                      f"COALESCE((SELECT MAX({col}) FROM {tabla}), 0) + 1, false)")


def main():
    if '--reemplazar' not in sys.argv:
        ocupadas = [m._meta.db_table for m in TABLAS if m.objects.exists()]
        if ocupadas:
            print('Estas tablas ya tienen datos y se borrarían: ' + ', '.join(ocupadas))
            print('Vuelve a ejecutar con --reemplazar para confirmar.')
            return 1

    with transaction.atomic():
        print('Vaciando tablas del esquema estrella...')
        for modelo in TABLAS:
            modelo.objects.all().delete()

        print('Cargando dimensiones...')
        cal = leer('calendario', parse_dates=['fecha'])
        insertar(DimFecha, [DimFecha(fecha=r.fecha.date(), dia_semana=r.dia_semana, es_fin_de_semana=r.es_fin_de_semana,
                                     es_feriado=r.es_feriado, nombre_feriado=r.nombre_feriado if isinstance(r.nombre_feriado, str) else '',
                                     es_quincena=r.es_quincena, mes=r.fecha.month, anio=r.fecha.year)
                            for r in cal.itertuples()])
        insertar(DimProducto, [DimProducto(producto_id=r.producto_id, nombre=r.nombre, categoria=r.categoria,
                                           precio_venta=r.precio_venta) for r in leer('productos').itertuples()])
        insertar(DimInsumo, [DimInsumo(insumo_id=r.insumo_id, nombre=r.nombre, unidad_medida=r.unidad,
                                       costo_unitario=r.costo_unitario, stock_minimo=r.stock_minimo,
                                       vida_util_dias=r.vida_util_dias, es_perecible=r.es_perecible, es_critico=r.es_critico)
                             for r in leer('insumos').itertuples()])
        insertar(RecetaInsumo, [RecetaInsumo(producto_id=r.producto_id, insumo_id=r.insumo_id,
                                             cantidad_por_unidad=r.cantidad_por_unidad) for r in leer('recetas').itertuples()])

        print('Cargando hechos...')
        tk = leer('ventas_tickets')
        fecha_hora = pd.to_datetime(tk['fecha_hora_utc']).dt.tz_localize('UTC')
        insertar(FactVenta, [FactVenta(venta_id=r.ticket_id, ticket=r.ticket, fecha_id=r.fecha_hora[:10], fecha_hora=fh,
                                       total_venta=r.total, metodo_pago=r.metodo_pago)
                             for r, fh in zip(tk.itertuples(), fecha_hora)])
        insertar(FactVentaDetalle, [FactVentaDetalle(detalle_id=r.detalle_id, venta_id=r.ticket_id, producto_id=r.producto_id,
                                                     cantidad=r.cantidad, precio_unitario=r.precio_unitario, subtotal=r.subtotal)
                                    for r in leer('ventas_detalle').itertuples()])
        insertar(FactConsumoInsumo, [FactConsumoInsumo(fecha_id=r.fecha, insumo_id=r.insumo_id, cantidad_consumida=r.cantidad,
                                                       origen='receta') for r in leer('consumo_insumos').itertuples()])
        insertar(FactCompra, [FactCompra(fecha_id=r.fecha, insumo_id=r.insumo_id, cantidad=r.cantidad,
                                         costo_unitario=r.costo_unitario, costo_total=r.costo_total)
                              for r in leer('compras').itertuples()])
        insertar(FactMerma, [FactMerma(fecha_id=r.fecha, insumo_id=r.insumo_id, cantidad=r.cantidad, motivo=r.motivo,
                                       costo_total=r.costo_total) for r in leer('mermas').itertuples()])
        insertar(FactStockDiario, [FactStockDiario(fecha_id=r.fecha, insumo_id=r.insumo_id, cantidad_disponible=r.cantidad_disponible,
                                                   valor_stock=r.valor_stock) for r in leer('stock_diario').itertuples()])
        reiniciar_secuencias()
    print('Carga terminada.')
    return 0


if __name__ == '__main__':
    sys.exit(main())
