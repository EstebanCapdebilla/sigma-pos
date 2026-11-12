"""Evaluador del motor de proyección. NO escribe en la base analítica.

Sirve para comparar versiones del modelo (por ejemplo v5 contra v6) en locales distintos,
sin inventar datos nuevos: arma variantes ("escenarios") a partir del historial que ya existe.

    A  Local actual            el historial tal cual
    B  Abre de lunes a viernes  sábados y domingos sin ventas
    C  Feriados inconsistentes  la mitad de los feriados en que se abría, ahora cerrados (al azar, fijo)
    D  6 meses de historia      solo los últimos 182 días
    E  6 semanas de historia    solo los últimos 42 días
    F  Sin historia             ningún dato

Para cada escenario e insumo crítico:
  - "flujo": corre lo mismo que proyeccion_bd.py (validación + entrenamiento + proyección) y anota si falla.
  - "pruebas con el pasado": desde varios cortes proyecta 14 días y compara con lo real, igual para todas las
    versiones del motor y contra la regla simple "repetir la semana anterior".

Uso (desde la raíz del proyecto):
    venv\\Scripts\\python.exe scripts\\evaluar_modelo.py --exportar     (lee la base una vez y guarda evaluacion/datos_base.csv)
    venv\\Scripts\\python.exe scripts\\evaluar_modelo.py --motor v5     (evalúa y guarda evaluacion/resultados_v5.csv)
"""
import argparse
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor

import numpy as np
import pandas as pd

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(RAIZ, 'scripts'))

CARPETA = os.path.join(RAIZ, 'evaluacion')
DATOS = os.path.join(CARPETA, 'datos_base.csv')
INSUMOS = os.path.join(CARPETA, 'insumos.csv')

# Último día completo de los datos de prueba: después solo hay unos pocos pedidos de prueba de Odoo.
FIN = '2026-10-30'
HORIZONTE = 14
CORTES = 26            # cortes de las pruebas con el pasado, cada 2 semanas: cubren cada día del último año una vez
SEPARACION = 14
MIN_ENTRENAMIENTO = 28  # un corte con menos días de historia no se evalúa
SEMILLA = 7

ESCENARIOS = {
    'A': 'Local actual',
    'B': 'Abre de lunes a viernes',
    'C': 'Feriados inconsistentes',
    'D': '6 meses de historia',
    'E': '6 semanas de historia',
    'F': 'Sin historia',
}


# ---------------------------------------------------------------------------
# 1. Exportar los datos (única parte que usa Django; solo lee)
# ---------------------------------------------------------------------------

def exportar():
    sys.path.insert(0, RAIZ)
    os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'core.settings')
    import django
    django.setup()
    from django.db.models import Count

    from dashboard.models import DimInsumo, FactVenta
    from proyeccion_bd import consumo_diario

    criticos = list(DimInsumo.objects.filter(es_critico=True).order_by('insumo_id'))
    consumo = consumo_diario([i.insumo_id for i in criticos])
    tickets = pd.Series({f['fecha']: f['n'] for f in FactVenta.objects.values('fecha').annotate(n=Count('pk'))}, dtype=float)
    tickets.index = pd.to_datetime(tickets.index)
    datos = consumo.copy()
    datos.columns = [str(c) for c in datos.columns]
    datos.insert(0, 'tickets', tickets.reindex(datos.index, fill_value=0.0))
    os.makedirs(CARPETA, exist_ok=True)
    datos.to_csv(DATOS, index_label='fecha')
    pd.DataFrame([{'insumo_id': i.insumo_id, 'nombre': i.nombre} for i in criticos]).to_csv(INSUMOS, index=False)
    print(f'Exportado: {len(datos)} días ({datos.index.min().date()} a {datos.index.max().date()}), '
          f'{len(criticos)} insumos críticos -> {DATOS}')


# ---------------------------------------------------------------------------
# 2. Escenarios
# ---------------------------------------------------------------------------

def armar_escenarios(base):
    from calendario import nombre_feriado

    base = base[:FIN]
    feriado = pd.Series([bool(nombre_feriado(d.date())) for d in base.index], index=base.index)
    b = base.copy()
    b.loc[b.index.dayofweek >= 5, :] = 0.0
    c = base.copy()
    azar = np.random.default_rng(SEMILLA).random(len(c))
    c.loc[(feriado & (c['tickets'] > 0) & (azar < 0.5)).values, :] = 0.0
    return {'A': base, 'B': b, 'C': c, 'D': base.iloc[-182:], 'E': base.iloc[-42:], 'F': base.iloc[:0]}


# ---------------------------------------------------------------------------
# 3. Motores: cada versión del modelo se conecta aquí con la misma firma
#    pronosticar(consumo_entrenamiento, tickets_entrenamiento, desde, dias, cerrados) -> lista de cantidades,
#    o None si el motor no proyecta ese insumo (por ejemplo, por falta de historia).
#    cerrados: días del tramo proyectado en que el local no abre (lo que el administrador deja en el calendario).
# ---------------------------------------------------------------------------

def motor_v5(serie, tickets, desde, dias, cerrados=()):
    from proyeccion_v5 import entrenar, proyectar_corregido
    return proyectar_corregido(entrenar(serie, muestras_incertidumbre=0), serie, desde, dias)['yhat'].values


def flujo_v5(serie, tickets):
    """Lo que hace proyeccion_bd.py con un insumo (sin --rapido): validar, entrenar y proyectar."""
    from proyeccion_v5 import validar
    validar(serie)
    desde = (serie.index.max() if len(serie) else pd.Timestamp(FIN)) + pd.Timedelta(days=1)
    return motor_v5(serie, tickets, desde, HORIZONTE)


def motor_v6(serie, tickets, desde, dias, cerrados=()):
    from proyeccion import entrenar, marcar_cerrados, nivel, proyectar_corregido
    serie = marcar_cerrados(serie, tickets > 0)
    if nivel(serie) == 'estimado':
        return None  # en producción se usaría el consumo semanal que indique el administrador
    return proyectar_corregido(entrenar(serie, muestras_incertidumbre=0), serie, desde, dias, cerrados)['yhat'].values


def flujo_v6(serie, tickets):
    """Lo que hace proyeccion_bd.py con un insumo (sin --rapido), versión con calendario del local."""
    from proyeccion import marcar_cerrados, validar
    validar(marcar_cerrados(serie, tickets > 0))
    desde = (serie.index.max() if len(serie) else pd.Timestamp(FIN)) + pd.Timedelta(days=1)
    return motor_v6(serie, tickets, desde, HORIZONTE)


def sin_temporada_anual(funcion):
    """Variante de v6 sin la temporada del año, para medir por separado cuánto aporta."""
    def envuelta(*args, **kwargs):
        import proyeccion
        proyeccion.MIN_DIAS_ANUAL = 10 ** 6
        return funcion(*args, **kwargs)
    return envuelta


MOTORES = {'v5': (motor_v5, flujo_v5), 'v6': (motor_v6, flujo_v6),
           'v6-sin-anual': (sin_temporada_anual(motor_v6), sin_temporada_anual(flujo_v6))}
SIN_PRONOSTICO = 'sin pronóstico: poca historia'


# ---------------------------------------------------------------------------
# 4. Evaluación de un escenario e insumo (corre en procesos paralelos)
# ---------------------------------------------------------------------------

def evaluar(tarea):
    motor, escenario, insumo_id, datos = tarea
    import logging
    logging.getLogger('cmdstanpy').disabled = True
    logging.getLogger('prophet').disabled = True
    from calendario import nombre_feriado

    pronosticar, flujo = MOTORES[motor]
    serie, tickets = datos[insumo_id], datos['tickets']
    resultado = {'escenario': escenario, 'insumo_id': int(insumo_id), 'flujo_ok': True, 'flujo_error': '', 'filas': []}

    try:
        flujo(serie, tickets)
    except Exception as e:  # se anota cualquier falla: es justamente lo que se quiere detectar
        resultado['flujo_ok'], resultado['flujo_error'] = False, f'{type(e).__name__}: {e}'[:200]

    if len(serie) == 0:
        return resultado
    fin = serie.index.max()
    for k in range(CORTES):
        desde = fin + pd.Timedelta(days=1) - pd.Timedelta(days=HORIZONTE + SEPARACION * k)
        entrenamiento = serie[serie.index < desde]
        if len(entrenamiento) < MIN_ENTRENAMIENTO:
            continue
        real = serie[desde:desde + pd.Timedelta(days=HORIZONTE - 1)]
        cerrados = [f for f in real.index if tickets.get(f, 0) == 0]
        try:
            pred = pronosticar(entrenamiento, tickets[tickets.index < desde], desde, HORIZONTE, cerrados)
        except Exception as e:
            resultado['filas'].append({'corte': desde.date(), 'error': f'{type(e).__name__}: {e}'[:200]})
            continue
        if pred is None:
            resultado['filas'].append({'corte': desde.date(), 'error': SIN_PRONOSTICO})
            continue
        pred = np.asarray(pred, dtype=float)
        ingenuo = np.tile(entrenamiento.iloc[-7:].values, 2)
        for n, (fecha, r) in enumerate(real.items()):
            resultado['filas'].append({
                'corte': desde.date(), 'fecha': fecha.date(), 'real': float(r), 'pred': float(pred[n]),
                'ingenuo': float(ingenuo[n]), 'cerrado': bool(tickets.get(fecha, 0) == 0),
                'feriado': bool(nombre_feriado(fecha.date())), 'error': '',
            })
    return resultado


# ---------------------------------------------------------------------------
# 5. Resumen
# ---------------------------------------------------------------------------

def mape_semanal(d, col):
    d = d.assign(semana=(pd.to_datetime(d['fecha']) - pd.to_datetime(d['corte'])).dt.days // 7)
    s = d.groupby(['insumo_id', 'corte', 'semana'])[['real', col]].sum()
    s = s[s['real'] > 0]
    return float((abs(s['real'] - s[col]) / s['real']).mean() * 100) if len(s) else np.nan


def resumir(motor, resultados, nombres, elegidos):
    filas, flujos = [], []
    for r in resultados:
        flujos.append({k: r[k] for k in ('escenario', 'insumo_id', 'flujo_ok', 'flujo_error')})
        for f in r['filas']:
            filas.append({'escenario': r['escenario'], 'insumo_id': r['insumo_id'], **f})
    detalle = pd.DataFrame(filas)
    flujos = pd.DataFrame(flujos)
    os.makedirs(CARPETA, exist_ok=True)
    detalle.to_csv(os.path.join(CARPETA, f'resultados_{motor}.csv'), index=False)
    flujos.to_csv(os.path.join(CARPETA, f'flujo_{motor}.csv'), index=False)

    resumen = []
    for esc, nombre in ESCENARIOS.items():
        if esc not in elegidos:
            continue
        fl =flujos[flujos['escenario'] == esc]
        d = detalle[(detalle['escenario'] == esc)] if len(detalle) else detalle
        fila = {'esc': esc, 'escenario': nombre,
                'flujo': f"{int(fl['flujo_ok'].sum())}/{len(fl)} OK"}
        validas = d[d['error'] == ''].astype({'cerrado': bool, 'feriado': bool}) if len(d) else d
        fila['cortes'] = int(validas['corte'].nunique()) if len(validas) else 0
        fila['cortes_con_falla'] = int(((d['error'] != '') & (d['error'] != SIN_PRONOSTICO)).sum()) if len(d) else 0
        fila['cortes_sin_pronostico'] = int((d['error'] == SIN_PRONOSTICO).sum()) if len(d) else 0
        if len(validas):
            abiertos = validas[~validas['cerrado']]
            cerrados = validas[validas['cerrado']]
            fer = abiertos[abiertos['feriado']]
            fila['mape_sem_modelo'] = round(mape_semanal(validas, 'pred'), 1)
            fila['mape_sem_ingenuo'] = round(mape_semanal(validas, 'ingenuo'), 1)
            fila['wape_abiertos'] = round(abs(abiertos['real'] - abiertos['pred']).sum() / abiertos['real'].sum() * 100, 1)
            fila['sesgo_feriados_abiertos_%'] = round((fer['pred'].sum() / fer['real'].sum() - 1) * 100, 1) if fer['real'].sum() else np.nan
            fila['n_feriados_abiertos'] = int(fer['fecha'].nunique())
            fila['pred_en_cerrados_%'] = round(cerrados['pred'].mean() / abiertos['real'].mean() * 100, 1) if len(cerrados) else np.nan
        resumen.append(fila)
    resumen = pd.DataFrame(resumen)
    resumen.to_csv(os.path.join(CARPETA, f'resumen_{motor}.csv'), index=False)

    errores = flujos[~flujos['flujo_ok']].groupby('escenario')['flujo_error'].first()
    peores = pd.DataFrame()
    if len(detalle):
        a = detalle[(detalle['escenario'] == 'A') & (detalle['error'] == '')]
        peores = pd.DataFrame([{'insumo_id': iid, 'modelo': mape_semanal(d, 'pred'), 'ingenuo': mape_semanal(d, 'ingenuo')}
                               for iid, d in a.groupby('insumo_id')])
        if len(peores):
            peores = peores.set_index('insumo_id')
    return resumen, errores, peores


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument('--exportar', action='store_true', help='leer la base y guardar evaluacion/datos_base.csv')
    p.add_argument('--motor', choices=sorted(MOTORES), help='versión del modelo a evaluar')
    p.add_argument('--escenarios', default=''.join(ESCENARIOS), help='por ejemplo ABC (por defecto todos)')
    p.add_argument('--procesos', type=int, default=max(1, (os.cpu_count() or 2) - 2))
    a = p.parse_args()
    if a.exportar:
        exportar()
    if not a.motor:
        return
    if not os.path.exists(DATOS):
        sys.exit('Falta evaluacion/datos_base.csv: corre primero con --exportar.')

    base = pd.read_csv(DATOS, index_col='fecha', parse_dates=['fecha'])
    nombres = pd.read_csv(INSUMOS).set_index('insumo_id')['nombre']
    escenarios = armar_escenarios(base)
    insumos = [c for c in base.columns if c != 'tickets']
    tareas = [(a.motor, esc, iid, escenarios[esc][['tickets', iid]]) for esc in a.escenarios for iid in insumos]
    print(f'Motor {a.motor}: {len(tareas)} combinaciones de escenario e insumo, {a.procesos} procesos en paralelo...')
    inicio = time.time()
    with ProcessPoolExecutor(max_workers=a.procesos) as pool:
        resultados = list(pool.map(evaluar, tareas))
    print(f'Listo en {(time.time() - inicio) / 60:.1f} min.\n')

    resumen, errores, peores = resumir(a.motor, resultados, nombres, a.escenarios)
    pd.set_option('display.width', 200)
    print(resumen.to_string(index=False))
    if len(errores):
        print('\nPrimer error del flujo por escenario:')
        for esc, err in errores.items():
            print(f'  {esc}: {err}')
    if len(peores):
        peores.index = [nombres.get(int(i), i) for i in peores.index]
        peores['gana'] = np.where(peores['modelo'] <= peores['ingenuo'], 'modelo', 'repetir semana')
        print('\nEscenario A por insumo (MAPE semanal %):')
        print(peores.round(1).sort_values('modelo', ascending=False).to_string())
    print(f'\nDetalle en {CARPETA}')


if __name__ == '__main__':
    main()
