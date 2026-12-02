"""Proyección de insumos críticos leyendo y guardando en la base analítica.

Usa el mismo modelo que proyeccion.py (Prophet con día de la semana, inicio de mes, feriados y,
con al menos un año de historia, la temporada del año), pero en vez de los CSV lee fact_consumo_insumo,
fact_venta, fact_stock_diario, fact_compra y fact_merma, y guarda los resultados en prediccion_demanda,
sugerencia_compra y metrica_modelo. El dashboard (/compras/) muestra la última ejecución.

Calendario del local (prophet-v6):
  - Un día sin ningún ticket se considera cerrado: no se usa para entrenar.
  - Los días que el local no abrirá (horario semanal y días cerrados del panel) se proyectan en 0.
  - Un insumo con menos de 8 semanas de historia no se proyecta con el modelo: se usa el consumo
    semanal estimado que indique el administrador en el panel. Si no lo indicó, no se sugiere compra.

Uso (desde la raíz del proyecto):
    venv\\Scripts\\python.exe scripts\\proyeccion_bd.py            (con validación histórica, ~5 min)
    venv\\Scripts\\python.exe scripts\\proyeccion_bd.py --rapido   (sin validación, ~1 min)
"""
import os
import sys
from datetime import timedelta
from decimal import Decimal

import django
import pandas as pd

# Este archivo está en scripts/; se agrega la raíz del proyecto para encontrar core/ y dashboard/
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'core.settings')
django.setup()

from django.db import transaction
from django.db.models import Max, Sum
from django.utils import timezone

from dashboard.models import (
    DimInsumo,
    FactCompra,
    FactConsumoInsumo,
    FactMerma,
    FactStockDiario,
    FactVenta,
    HorarioLocal,
    MetricaModelo,
    PrediccionDemanda,
    SugerenciaCompra,
    dias_cerrados,
)
from proyeccion import (
    HORIZONTE,
    HORIZONTES_COMPRA,
    VERSION_ESTIMADO,
    VERSION_MODELO,
    entrenar,
    marcar_cerrados,
    nivel,
    proyectar_corregido,
    proyectar_estimado,
    validar,
)


def dec(valor, decimales=3):
    return Decimal(str(round(float(valor), decimales)))


def consumo_diario(insumo_ids):
    """Serie diaria de consumo por insumo (días sin consumo = 0). Vacía si no hay datos."""
    filas = (FactConsumoInsumo.objects.filter(insumo_id__in=insumo_ids)
             .values('fecha', 'insumo_id').annotate(total=Sum('cantidad_consumida')))
    df = pd.DataFrame(list(filas))
    if df.empty:
        return pd.DataFrame(index=pd.DatetimeIndex([]), dtype=float)
    tabla = df.pivot_table(index='fecha', columns='insumo_id', values='total', aggfunc='sum', fill_value=0).astype(float)
    tabla.index = pd.to_datetime(tabla.index)
    return tabla.reindex(pd.date_range(tabla.index.min(), tabla.index.max(), freq='D'), fill_value=0.0)


def dias_abiertos():
    """True en cada fecha con al menos un ticket: ese día el local abrió."""
    fechas = sorted(set(FactVenta.objects.values_list('fecha', flat=True)))
    return pd.Series(True, index=pd.to_datetime(fechas), dtype=bool)


def stock_al_cierre(fecha):
    """Stock al final del día: foto de las 04:00 + compras − consumo − mermas de ese día."""
    stock = {s['insumo_id']: float(s['cantidad_disponible'])
             for s in FactStockDiario.objects.filter(fecha=fecha).values('insumo_id', 'cantidad_disponible')}
    for modelo, campo, signo in ((FactCompra, 'cantidad', 1), (FactConsumoInsumo, 'cantidad_consumida', -1),
                                 (FactMerma, 'cantidad', -1)):
        for f in modelo.objects.filter(fecha=fecha).values('insumo_id').annotate(total=Sum(campo)):
            stock[f['insumo_id']] = stock.get(f['insumo_id'], 0.0) + signo * float(f['total'])
    return {k: max(0.0, v) for k, v in stock.items()}


def inicio_y_fecha_stock(ultimo_dia):
    """Desde qué día proyectar y de qué día tomar el stock.

    El stock es el de la última foto (el ETL deja una cada vez que corre) más los movimientos de ese día:
    así una recepción registrada hoy en Odoo ya se descuenta de la compra sugerida. La proyección parte
    el día siguiente a la última venta, pero nunca antes del día de esa foto: si los datos de ventas se
    quedaron atrás, no tiene sentido sugerir compras para días que ya pasaron.
    """
    fecha_stock = FactStockDiario.objects.aggregate(f=Max('fecha'))['f']
    desde = ultimo_dia + pd.Timedelta(days=1)
    if fecha_stock is not None and pd.Timestamp(fecha_stock) > desde:
        desde = pd.Timestamp(fecha_stock)
    return desde, fecha_stock or ultimo_dia.date()


def main():
    rapido = '--rapido' in sys.argv
    criticos = list(DimInsumo.objects.filter(es_critico=True).order_by('insumo_id'))
    if not criticos:
        print('No hay insumos marcados como críticos en dim_insumo.')
        return 1
    consumo = consumo_diario([i.insumo_id for i in criticos])
    if consumo.empty:
        ultima_venta = FactVenta.objects.aggregate(f=Max('fecha'))['f']
        ultimo_dia = pd.Timestamp(ultima_venta or timezone.localdate() - timedelta(days=1))
    else:
        ultimo_dia = consumo.index.max()
    abierto = dias_abiertos()
    desde, fecha_stock = inicio_y_fecha_stock(ultimo_dia)
    cerrados = dias_cerrados(desde.date(), (desde + pd.Timedelta(days=HORIZONTE - 1)).date())
    horario = HorarioLocal.actual()
    abre_por_semana = sum(horario.abre(desde.date() + timedelta(days=n)) for n in range(7))
    generacion = timezone.now().replace(microsecond=0)
    print(f'Ventas hasta {ultimo_dia.date()}; stock del {fecha_stock}; proyectando {HORIZONTE} días desde {desde.date()}.')
    if cerrados:
        print('Días cerrados en ese tramo (se proyectan en 0): ' + ', '.join(f'{d:%d-%m}' for d in sorted(cerrados)))

    predicciones, metricas, sin_estimado = {}, [], []
    for insumo in criticos:
        serie = consumo[insumo.insumo_id] if insumo.insumo_id in consumo else pd.Series(0.0, index=consumo.index)
        serie = marcar_cerrados(serie, abierto)
        if nivel(serie) == 'estimado':
            if insumo.consumo_semanal_estimado is None:
                sin_estimado.append(insumo.nombre)
                continue
            print(f'- {insumo.nombre}: menos de 8 semanas de historia, se usa el consumo estimado '
                  f'({insumo.consumo_semanal_estimado} {insumo.unidad_medida} por semana)')
            predicciones[insumo.insumo_id] = (
                proyectar_estimado(insumo.consumo_semanal_estimado, desde, HORIZONTE, cerrados, abre_por_semana), VERSION_ESTIMADO)
            continue
        print(f'- {insumo.nombre}')
        if not rapido:
            resumen = validar(serie).groupby('metodo')[['mape_semanal', 'rmse_diario']].mean()
            if {'prophet', 'semana_anterior'} <= set(resumen.index):  # sin cortes evaluables queda "sin evaluar"
                metricas.append(MetricaModelo(
                    insumo=insumo, fecha_evaluacion=ultimo_dia.date(), version_modelo=VERSION_MODELO,
                    mape=dec(resumen.at['prophet', 'mape_semanal'], 2), rmse=dec(resumen.at['prophet', 'rmse_diario']),
                    mape_referencia=dec(resumen.at['semana_anterior', 'mape_semanal'], 2),
                    rmse_referencia=dec(resumen.at['semana_anterior', 'rmse_diario'])))
        predicciones[insumo.insumo_id] = (proyectar_corregido(entrenar(serie), serie, desde, HORIZONTE, cerrados), VERSION_MODELO)

    # compra sugerida = demanda proyectada + stock mínimo − stock actual (0 si es negativa);
    # para perecibles el horizonte no supera su vida útil
    stock = stock_al_cierre(fecha_stock)
    sugerencias = []
    for insumo in criticos:
        if insumo.insumo_id not in predicciones:
            continue
        p = predicciones[insumo.insumo_id][0]
        for h in HORIZONTES_COMPRA:
            h_util = min(h, insumo.vida_util_dias or h)
            demanda = p['yhat'].iloc[:h_util].sum()
            actual, minimo = stock.get(insumo.insumo_id, 0.0), float(insumo.stock_minimo)
            sugerencias.append(SugerenciaCompra(
                insumo=insumo, fecha_generacion=generacion, horizonte_dias=h, demanda_proyectada=dec(demanda),
                stock_actual=dec(actual), stock_minimo=dec(minimo), cantidad_sugerida=dec(max(0.0, demanda + minimo - actual))))

    with transaction.atomic():
        PrediccionDemanda.objects.bulk_create([
            PrediccionDemanda(insumo_id=iid, fecha_objetivo=fecha.date(), fecha_generacion=generacion,
                              cantidad_predicha=dec(r['yhat']), limite_inferior=dec(r['yhat_lower']),
                              limite_superior=dec(r['yhat_upper']), version_modelo=version)
            for iid, (p, version) in predicciones.items() for fecha, r in p.iterrows()])
        SugerenciaCompra.objects.bulk_create(sugerencias)
        MetricaModelo.objects.bulk_create(metricas)

    print(f'\nGuardado: {sum(len(p) for p, _ in predicciones.values())} predicciones, {len(sugerencias)} sugerencias, '
          f'{len(metricas)} métricas (ejecución {generacion:%Y-%m-%d %H:%M}).')
    if metricas:
        mape = sum(float(m.mape) for m in metricas) / len(metricas)
        ref = sum(float(m.mape_referencia) for m in metricas) / len(metricas)
        print(f'Error promedio (MAPE semanal): Prophet {mape:.1f} % | repetir semana anterior {ref:.1f} %')
    if sin_estimado:
        print(f'\nATENCIÓN: {len(sin_estimado)} insumo(s) con menos de 8 semanas de historia y sin consumo semanal estimado; '
              'no se sugiere compra para ellos. Indícalo en el panel (Insumos > Consumo semanal estimado):')
        print('  ' + ', '.join(sin_estimado))
    print('Ver en el navegador: http://127.0.0.1:8000/compras/')
    return 0


if __name__ == '__main__':
    sys.exit(main())
