"""Proyección de consumo de insumos críticos con Prophet y sugerencias de compra.

Versión prophet-v6: los días en que el local no abrió no se usan para entrenar y se proyectan en 0;
según la historia del insumo se usa el consumo estimado por el administrador (menos de 8 semanas),
Prophet semanal (desde 8 semanas) o Prophet con temporada del año (desde 1 año).

Lee los datos de prueba de datos/sinteticos/ (generados por generar_dataset.py),
proyecta el consumo diario de cada insumo crítico a 14 días usando el día de la
semana, el inicio de mes y los feriados de Chile, datos que sirven para cualquier
local, ajusta el resultado según lo ocurrido en los últimos 14 días, valida el modelo contra ventas reales (validación histórica) y
calcula la compra sugerida:

    compra sugerida = demanda proyectada + stock mínimo − stock actual  (0 si es negativa)

Uso (desde la raíz del proyecto):  venv\\Scripts\\python.exe scripts\\proyeccion.py
Salida: datos/sinteticos/proyeccion/ (CSV y gráfico).
"""
import logging
import os
from datetime import datetime

import numpy as np
import pandas as pd
from matplotlib import pyplot as plt
from prophet import Prophet

from calendario import nombre_feriado

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # raíz del proyecto (este archivo está en scripts/)
DATOS = os.path.join(RAIZ, "datos", "sinteticos")
SALIDA = os.path.join(DATOS, "proyeccion")
HORIZONTE = 14
HORIZONTES_COMPRA = (7, 14)
ORIGENES_VALIDACION = 13  # cortes de la validación histórica, separados por 4 semanas (cubren todo el año)
VERSION_MODELO = "prophet-v6"
VERSION_ESTIMADO = "estimado-admin"  # proyección plana con el consumo semanal que indica el administrador

# Niveles según cuánta historia tiene el insumo (días desde su primer consumo):
#   menos de 8 semanas  -> no se usa el modelo: se usa el consumo semanal estimado por el administrador
#   desde 8 semanas     -> Prophet con día de la semana, inicio de mes y feriados
#   desde 1 año         -> además, la temporada del año (suave, con pocas curvas)
MIN_DIAS_MODELO = 56
MIN_DIAS_ANUAL = 365
ORDEN_ANUAL = 3

# Días cerrados: en la serie de consumo van como NaN (sin dato). Así el modelo no aprende
# "ese día se vendió 0", y al proyectar esos días quedan en 0.

# Corrección reciente: compara lo real con lo esperado en los últimos días y ajusta la proyección.
DIAS_CORRECCION = 14
FUERZA_CORRECCION = 0.5  # aplica la mitad de la diferencia, para no sobrerreaccionar a una baja pasajera
LIMITE_CORRECCION = 0.25  # nunca mueve la proyección más de 25 %

logging.getLogger("cmdstanpy").setLevel(logging.WARNING)
logging.getLogger("prophet").setLevel(logging.WARNING)


def cargar_datos():
    """Lee los CSV de prueba. Cuando exista la base analítica, este es el único punto a cambiar."""
    leer = lambda nombre: pd.read_csv(os.path.join(DATOS, nombre + ".csv"), parse_dates=["fecha"] if nombre not in ("insumos", "recetas") else None)
    return {n: leer(n) for n in ("ventas_diarias", "recetas", "insumos", "stock_diario", "compras", "consumo_insumos", "mermas")}


def consumo_por_insumo(ventas, recetas):
    """Convierte ventas de platos en consumo diario de insumos (ventas × receta)."""
    x = ventas.merge(recetas[["producto_id", "insumo_id", "cantidad_por_unidad"]], on="producto_id")
    x["consumo"] = x["cantidad"] * x["cantidad_por_unidad"]
    return x.pivot_table(index="fecha", columns="insumo_id", values="consumo", aggfunc="sum", fill_value=0.0)


def variables_calendario(fechas):
    """Variables conocidas de antemano para cualquier fecha (pasada o futura)."""
    fechas = pd.to_datetime(fechas)
    return pd.DataFrame({"inicio_mes": [float(f.day <= 5) for f in fechas],
                         "es_feriado": [float(bool(nombre_feriado(f.date()))) for f in fechas]}, index=fechas)


def marcar_cerrados(serie, abierto):
    """Pone NaN (sin dato) en los días en que el local no abrió. abierto: serie booleana por fecha."""
    return serie.where(abierto.reindex(serie.index, fill_value=False))


def dias_de_historia(serie):
    """Días desde el primer consumo registrado del insumo hasta el último día de la serie."""
    usados = serie[serie > 0]
    return 0 if usados.empty else (serie.index.max() - usados.index.min()).days + 1


def nivel(serie):
    """'estimado' (poca historia), 'semanal' (desde 8 semanas) o 'anual' (desde 1 año)."""
    dias = dias_de_historia(serie)
    if dias < MIN_DIAS_MODELO:
        return "estimado"
    return "anual" if dias >= MIN_DIAS_ANUAL else "semanal"


def entrenar(serie, muestras_incertidumbre=1000):
    """Ajusta Prophet a una serie diaria (índice fecha, NaN en días cerrados) y lo devuelve.

    Se modela log(1 + consumo): así los efectos (día de la semana, feriado, inicio de mes)
    se multiplican entre sí y un domingo feriado no da consumo negativo.
    Solo se usan los días abiertos desde el primer consumo del insumo; la temporada del año
    se agrega cuando hay al menos un año de historia.
    """
    s = serie.dropna()
    usados = s[s > 0]
    if len(usados):
        s = s[s.index >= usados.index.min()]
    if len(s) < 2:
        raise ValueError(f"Muy poca historia para entrenar ({len(s)} días con datos).")
    df = pd.DataFrame({"ds": s.index, "y": np.log1p(s.values)})
    df = df.join(variables_calendario(s.index), on="ds")
    anual = nivel(serie) == "anual"
    m = Prophet(weekly_seasonality=True, yearly_seasonality=ORDEN_ANUAL if anual else False, daily_seasonality=False,
                interval_width=0.80, uncertainty_samples=muestras_incertidumbre)
    # Un solo efecto para todos los feriados en que se abre: hay muy pocos casos de cada feriado por separado
    for col in ["inicio_mes", "es_feriado"]:
        m.add_regressor(col)
    m.fit(df)
    return m


def predecir(modelo, fechas):
    """Predicción de Prophet para unas fechas (en unidades de consumo, nunca negativa)."""
    fechas = pd.DatetimeIndex(fechas)
    p = modelo.predict(pd.DataFrame({"ds": fechas}).join(variables_calendario(fechas), on="ds"))
    for c in ("yhat", "yhat_lower", "yhat_upper"):
        if c in p:  # sin muestras de incertidumbre Prophet no entrega los límites
            p[c] = np.expm1(p[c]).clip(lower=0)
    return p.set_index("ds")


def proyectar(modelo, desde, dias, cerrados=()):
    """Proyección de los próximos días; los días cerrados quedan en 0."""
    p = predecir(modelo, pd.date_range(desde, periods=dias, freq="D"))
    cerrado = p.index.normalize().isin(pd.DatetimeIndex(list(cerrados)))
    for c in ("yhat", "yhat_lower", "yhat_upper"):
        if c in p:
            p.loc[cerrado, c] = 0.0
    return p


def factor_reciente(modelo, serie):
    """Factor de ajuste: 1 si los últimos días abiertos fueron como se esperaba; menor a 1 si se consumió menos."""
    ultimos = serie.dropna().iloc[-DIAS_CORRECCION:]
    if ultimos.empty:
        return 1.0
    esperado = predecir(modelo, ultimos.index)["yhat"].sum()
    if esperado <= 0:
        return 1.0
    diferencia = ultimos.sum() / esperado - 1
    return 1 + np.clip(FUERZA_CORRECCION * diferencia, -LIMITE_CORRECCION, LIMITE_CORRECCION)


def proyectar_corregido(modelo, serie, desde, dias, cerrados=()):
    """Proyección de Prophet ajustada con la corrección reciente; serie son los datos usados al entrenar."""
    p = proyectar(modelo, desde, dias, cerrados)
    factor = factor_reciente(modelo, serie)
    for c in ("yhat", "yhat_lower", "yhat_upper"):
        if c in p:
            p[c] = p[c] * factor
    return p


def proyectar_estimado(consumo_semanal, desde, dias, cerrados=(), dias_abiertos_semana=7):
    """Para insumos con poca historia: reparte el consumo semanal que indicó el administrador
    en partes iguales entre los días que abre el local. Sin rango probable (se desconoce)."""
    fechas = pd.date_range(desde, periods=dias, freq="D")
    diario = float(consumo_semanal) / max(1, dias_abiertos_semana)
    valores = np.where(fechas.normalize().isin(pd.DatetimeIndex(list(cerrados))), 0.0, diario)
    return pd.DataFrame({"yhat": valores, "yhat_lower": valores, "yhat_upper": valores}, index=fechas)


def validar(serie):
    """Validación histórica: proyecta 14 días desde varios cortes y compara con lo real.

    Solo usa los cortes con al menos 8 semanas de historia antes; con un local nuevo puede no haber
    ninguno, y entonces devuelve una tabla vacía (el insumo queda "sin evaluar").
    Los días cerrados del tramo evaluado (NaN) se proyectan en 0, como en la proyección real.
    """
    fin = serie.index.max()
    resultados = []
    for k in range(ORIGENES_VALIDACION, 0, -1):
        corte = fin - pd.Timedelta(days=HORIZONTE + 28 * (k - 1))
        entrenamiento = serie[serie.index < corte]
        if nivel(entrenamiento) == "estimado":
            continue
        real = serie[corte:corte + pd.Timedelta(days=HORIZONTE - 1)]
        if len(real) < HORIZONTE:
            continue
        cerrados = real.index[real.isna()]
        pred = proyectar_corregido(entrenar(entrenamiento, muestras_incertidumbre=0), entrenamiento, corte, HORIZONTE, cerrados)["yhat"]
        real = real.fillna(0.0)
        ingenuo = np.tile(entrenamiento.iloc[-7:].fillna(0.0).values, 2)  # repetir la semana anterior
        for nombre, p in (("prophet", pred.values), ("semana_anterior", ingenuo)):
            semanal_real = real.values.reshape(2, 7).sum(axis=1)
            semanal_pred = p.reshape(2, 7).sum(axis=1)
            con_consumo = semanal_real > 0
            if not con_consumo.any():
                continue
            resultados.append({"corte": corte.date(), "metodo": nombre,
                               "mape_semanal": np.mean(np.abs(semanal_real - semanal_pred)[con_consumo] / semanal_real[con_consumo]) * 100,
                               "rmse_diario": np.sqrt(np.mean((real.values - p) ** 2))})
    return pd.DataFrame(resultados, columns=["corte", "metodo", "mape_semanal", "rmse_diario"])


def stock_al_cierre(d, fecha):
    """Stock al final del último día: foto de las 04:00 + compras − consumo − mermas de ese día."""
    s = d["stock_diario"]
    s = s[s["fecha"] == fecha].set_index("insumo_id")["cantidad_disponible"]
    for tabla, signo in (("compras", 1), ("consumo_insumos", -1), ("mermas", -1)):
        t = d[tabla]
        s = s.add(signo * t[t["fecha"] == fecha].groupby("insumo_id")["cantidad"].sum(), fill_value=0)
    return s.clip(lower=0)


def grafico(predicciones, historia, insumos, archivo):
    ids = list(predicciones)
    columnas = 2
    filas = int(np.ceil(len(ids) / columnas))
    fig, ejes = plt.subplots(filas, columnas, figsize=(13, 2.8 * filas), squeeze=False)
    for eje, iid in zip(ejes.flat, ids):
        h = historia[iid].iloc[-42:]
        p = predicciones[iid]
        fila = insumos.loc[iid]
        eje.plot(h.index, h.values, color="#7f7f7f", lw=1.2, label="Consumo real")
        eje.plot(p.index, p["yhat"], color="#2F5597", lw=1.8, label="Proyección")
        eje.fill_between(p.index, p["yhat_lower"], p["yhat_upper"], color="#2F5597", alpha=0.15, label="Intervalo 80 %")
        eje.set_title(f"{fila['nombre']} ({fila['unidad']}/día)", fontsize=10)
        eje.tick_params(labelsize=8)
        eje.grid(alpha=0.3)
    for eje in list(ejes.flat)[len(ids):]:
        eje.axis("off")
    ejes[0, 0].legend(fontsize=8)
    fig.tight_layout()
    fig.savefig(archivo, dpi=120)
    plt.close(fig)


def main():
    os.makedirs(SALIDA, exist_ok=True)
    d = cargar_datos()
    insumos = d["insumos"].set_index("insumo_id")
    criticos = insumos[insumos["es_critico"]].index.tolist()
    consumo = consumo_por_insumo(d["ventas_diarias"], d["recetas"])
    # Los días sin ventas (local cerrado) quedan sin dato (NaN): no se aprenden como consumo 0
    consumo = consumo.reindex(pd.date_range(consumo.index.min(), consumo.index.max(), freq="D"))
    ultimo_dia = consumo.index.max()
    desde = ultimo_dia + pd.Timedelta(days=1)
    generacion = datetime.now().replace(microsecond=0)

    predicciones, metricas, filas_pred = {}, [], []
    for iid in criticos:
        nombre = insumos.at[iid, "nombre"]
        print(f"- {nombre}: validando y entrenando...")
        val = validar(consumo[iid])
        resumen = val.groupby("metodo")[["mape_semanal", "rmse_diario"]].mean()
        if "prophet" in resumen.index and "semana_anterior" in resumen.index:  # sin cortes evaluables: sin métrica
            metricas.append({"insumo_id": iid, "insumo": nombre, "fecha_evaluacion": ultimo_dia.date(),
                             "mape": round(resumen.at["prophet", "mape_semanal"], 2),
                             "rmse": round(resumen.at["prophet", "rmse_diario"], 3),
                             "mape_semana_anterior": round(resumen.at["semana_anterior", "mape_semanal"], 2),
                             "rmse_semana_anterior": round(resumen.at["semana_anterior", "rmse_diario"], 3),
                             "version_modelo": VERSION_MODELO})
        p = proyectar_corregido(entrenar(consumo[iid]), consumo[iid], desde, HORIZONTE)
        predicciones[iid] = p
        for fecha, r in p.iterrows():
            filas_pred.append({"insumo_id": iid, "fecha_objetivo": fecha.date(), "fecha_generacion": generacion,
                               "cantidad_predicha": round(r["yhat"], 3), "limite_inferior": round(r["yhat_lower"], 3),
                               "limite_superior": round(r["yhat_upper"], 3), "version_modelo": VERSION_MODELO})

    # Sugerencias de compra. Para perecibles el horizonte no puede superar su vida útil.
    stock = stock_al_cierre(d, ultimo_dia)
    sugerencias = []
    for iid in criticos:
        for h in HORIZONTES_COMPRA:
            h_util = min(h, int(insumos.at[iid, "vida_util_dias"]))
            demanda = predicciones[iid]["yhat"].iloc[:h_util].sum()
            s_actual, s_min = stock.get(iid, 0.0), insumos.at[iid, "stock_minimo"]
            sugerencias.append({"insumo_id": iid, "insumo": insumos.at[iid, "nombre"], "unidad": insumos.at[iid, "unidad"],
                                "fecha_generacion": generacion, "horizonte_dias": h, "horizonte_util_dias": h_util,
                                "demanda_proyectada": round(demanda, 3), "stock_actual": round(s_actual, 3),
                                "stock_minimo": s_min, "cantidad_sugerida": round(max(0.0, demanda + s_min - s_actual), 3),
                                "estado": "pendiente"})

    met = pd.DataFrame(metricas)
    sug = pd.DataFrame(sugerencias)
    pd.DataFrame(filas_pred).to_csv(os.path.join(SALIDA, "prediccion_demanda.csv"), index=False)
    met.to_csv(os.path.join(SALIDA, "metrica_modelo.csv"), index=False)
    sug.to_csv(os.path.join(SALIDA, "sugerencia_compra.csv"), index=False)
    grafico(predicciones, consumo, insumos, os.path.join(SALIDA, "proyeccion_insumos.png"))

    print(f"\nValidación histórica ({ORIGENES_VALIDACION} cortes de {HORIZONTE} días); MAPE sobre consumo semanal:")
    print(met[["insumo", "mape", "mape_semana_anterior", "rmse", "rmse_semana_anterior"]].to_string(index=False))
    print(f"Promedio: Prophet {met['mape'].mean():.1f} % | repetir semana anterior {met['mape_semana_anterior'].mean():.1f} %")
    print(f"\nSugerencias de compra a 7 días desde {desde.date()}:")
    print(sug[sug["horizonte_dias"] == 7][["insumo", "unidad", "horizonte_util_dias", "demanda_proyectada",
                                          "stock_actual", "stock_minimo", "cantidad_sugerida"]].to_string(index=False))
    print(f"\nArchivos en {SALIDA}")


if __name__ == "__main__":
    main()
