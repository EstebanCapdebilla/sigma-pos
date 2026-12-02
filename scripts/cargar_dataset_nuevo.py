"""Carga los CSV de "Dataset Nuevo/dataset/" en la base analítica (esquema estrella).

Vacía primero las tablas del esquema estrella, incluidas las predicciones y sugerencias,
así que después hay que ejecutar proyeccion_bd.py. Exige confirmar con --reemplazar.
No toca la bitácora etl_ejecucion.

Este dataset se diferencia de la base en tres cosas, que se convierten al cargar:
- Los identificadores son texto (PLT-001, INS-001) y la base usa números (1, 1).
- dia_semana viene como texto (lunes) y la base usa números (1 = lunes … 7 = domingo).
- fact_stock_diario trae el stock al CIERRE del día y la base guarda la foto de las 04:00.
  Por eso la foto de cada día es el cierre del día anterior; el primer día parte en cero.
No trae consumo de insumos: se calcula como ventas × receta.

Uso (desde la raíz del proyecto):
    venv\\Scripts\\python.exe scripts\\cargar_dataset_nuevo.py --reemplazar
"""
import os
import sys
from datetime import datetime

import django
import pandas as pd

# Este archivo está en scripts/; se agrega la raíz del proyecto para encontrar core/ y dashboard/
RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RAIZ)
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'core.settings')
django.setup()

from django.db import transaction
from django.utils import timezone

from cargar_datos_sinteticos import TABLAS, insertar, reiniciar_secuencias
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
    RecetaInsumo,
)

DATOS = os.path.join(RAIZ, 'Dataset nuevo', 'dataset')
DIAS = {'lunes': 1, 'martes': 2, 'miércoles': 3, 'jueves': 4, 'viernes': 5, 'sábado': 6, 'domingo': 7}


def leer(nombre):
    """Lee un CSV y deja los códigos PLT-001 e INS-001 como números."""
    df = pd.read_csv(os.path.join(DATOS, nombre + '.csv'), encoding='utf-8')
    for col in ('producto_id', 'insumo_id'):
        if col in df:
            df[col] = df[col].str[4:].astype(int)
    return df


def consumo_diario(ventas, detalle, recetas):
    """Consumo de cada insumo por día: unidades vendidas × cantidad de la receta."""
    x = detalle.merge(ventas[['venta_id', 'fecha']], on='venta_id').merge(recetas, on='producto_id')
    x['consumo'] = x['cantidad'] * x['cantidad_por_unidad']
    return x.groupby(['fecha', 'insumo_id'], as_index=False)['consumo'].sum()


def foto_apertura(stock):
    """Convierte el stock al cierre en la foto de las 04:00 (el cierre del día anterior)."""
    s = stock.sort_values(['insumo_id', 'fecha']).copy()
    por_insumo = s.groupby('insumo_id')
    s['cantidad_disponible'] = por_insumo['cantidad_disponible'].shift(1, fill_value=0)
    s['valor_stock'] = por_insumo['valor_stock'].shift(1, fill_value=0)
    return s


def main():
    if '--reemplazar' not in sys.argv:
        print('Esto borra los datos actuales de la base analítica. Vuelve a ejecutar con --reemplazar para confirmar.')
        return 1

    ventas, detalle, recetas = leer('fact_venta'), leer('fact_venta_detalle'), leer('receta_insumo')

    with transaction.atomic():
        print('Vaciando tablas del esquema estrella...')
        for modelo in TABLAS:
            modelo.objects.all().delete()

        print('Cargando dimensiones...')
        insertar(DimFecha, [DimFecha(fecha=r.fecha, dia_semana=DIAS[r.dia_semana], es_fin_de_semana=r.es_fin_de_semana,
                                     es_feriado=r.es_feriado, nombre_feriado=r.nombre_feriado if isinstance(r.nombre_feriado, str) else '',
                                     es_quincena=r.es_quincena, mes=r.mes, anio=r.anio)
                            for r in leer('dim_fecha').itertuples()])
        insertar(DimProducto, [DimProducto(producto_id=r.producto_id, nombre=r.nombre, categoria=r.categoria,
                                           precio_venta=r.precio_venta, activo=r.activo)
                               for r in leer('dim_producto').itertuples()])
        insertar(DimInsumo, [DimInsumo(insumo_id=r.insumo_id, nombre=r.nombre, unidad_medida=r.unidad_medida,
                                       costo_unitario=r.costo_unitario, stock_minimo=r.stock_minimo,
                                       vida_util_dias=r.vida_util_dias, es_perecible=r.es_perecible, es_critico=r.es_critico)
                             for r in leer('dim_insumo').itertuples()])
        insertar(RecetaInsumo, [RecetaInsumo(producto_id=r.producto_id, insumo_id=r.insumo_id,
                                             cantidad_por_unidad=r.cantidad_por_unidad) for r in recetas.itertuples()])

        print('Cargando hechos...')
        insertar(FactVenta, [FactVenta(venta_id=r.venta_id, ticket=r.ticket, fecha_id=r.fecha,
                                       fecha_hora=timezone.make_aware(datetime.fromisoformat(r.fecha_hora)),
                                       total_venta=r.total_venta, metodo_pago=r.metodo_pago)
                             for r in ventas.itertuples()])
        insertar(FactVentaDetalle, [FactVentaDetalle(venta_id=r.venta_id, producto_id=r.producto_id, cantidad=r.cantidad,
                                                     precio_unitario=r.precio_unitario, subtotal=r.subtotal)
                                    for r in detalle.itertuples()])
        insertar(FactConsumoInsumo, [FactConsumoInsumo(fecha_id=r.fecha, insumo_id=r.insumo_id, cantidad_consumida=round(r.consumo, 3),
                                                       origen='receta')
                                     for r in consumo_diario(ventas, detalle, recetas).itertuples()])
        insertar(FactCompra, [FactCompra(fecha_id=r.fecha, insumo_id=r.insumo_id, cantidad=r.cantidad,
                                         costo_unitario=r.costo_unitario, costo_total=r.costo_total)
                              for r in leer('fact_compra').itertuples()])
        insertar(FactMerma, [FactMerma(fecha_id=r.fecha, insumo_id=r.insumo_id, cantidad=r.cantidad, motivo=r.motivo,
                                       costo_total=r.costo_total) for r in leer('fact_merma').itertuples()])
        insertar(FactStockDiario, [FactStockDiario(fecha_id=r.fecha, insumo_id=r.insumo_id, cantidad_disponible=r.cantidad_disponible,
                                                   valor_stock=r.valor_stock)
                                   for r in foto_apertura(leer('fact_stock_diario')).itertuples()])
        reiniciar_secuencias()
    print('Carga terminada.')
    return 0


if __name__ == '__main__':
    sys.exit(main())
