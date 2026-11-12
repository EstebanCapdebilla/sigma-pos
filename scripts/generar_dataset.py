"""Genera un dataset sintético para SIGMA a partir de train.csv (Kaggle).

Simula 2 años de un local pequeño de comida rápida en Talca, a 200 m de una
universidad: ventas por ticket, recetas con gramaje, compras del dueño "a ojo",
inventario por lotes (FIFO), mermas y quiebres de stock.

Uso (desde la raíz del proyecto):  venv\\Scripts\\python.exe scripts\\generar_dataset.py
Entrada: datos/train.csv
Salida: carpeta datos/sinteticos/ (CSV UTF-8, separador coma, decimal punto).
"""
import math
import os
from datetime import date, timedelta

import numpy as np
import pandas as pd

from calendario import fila_fecha

# Periodos de la universidad cercana: solo los usa este generador antiguo para simular la demanda
INICIOS_SEMESTRE = [date(2025, 3, 3), date(2025, 7, 28), date(2026, 3, 2), date(2026, 7, 27)]
RECESOS_INVIERNO = [(date(2025, 7, 7), date(2025, 7, 25)), (date(2026, 7, 6), date(2026, 7, 24))]
VACACIONES_VERANO = [(date(2024, 12, 21), date(2025, 3, 2)), (date(2025, 12, 20), date(2026, 3, 1))]
FIESTAS_PATRIAS = [(date(2025, 9, 15), date(2025, 9, 21)), (date(2026, 9, 14), date(2026, 9, 20))]


def en_rango(d, rangos):
    return any(a <= d <= b for a, b in rangos)


def periodo_universitario(d):
    """clases, inicio_semestre, examenes, receso_invierno, vacaciones_verano o fiestas_patrias."""
    if en_rango(d, FIESTAS_PATRIAS):
        return "fiestas_patrias"
    if en_rango(d, RECESOS_INVIERNO):
        return "receso_invierno"
    if en_rango(d, VACACIONES_VERANO):
        return "vacaciones_verano"
    recesos = [a for a, _ in RECESOS_INVIERNO] + [a for a, _ in VACACIONES_VERANO]
    if any(0 < (r - d).days <= 14 for r in recesos):
        return "examenes"
    if any(0 <= (d - s).days < 7 for s in INICIOS_SEMESTRE):
        return "inicio_semestre"
    return "clases"


RAIZ =os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # raíz del proyecto (este archivo está en scripts/)
SALIDA = os.path.join(RAIZ, "datos", "sinteticos")
rng = np.random.default_rng(42)

INICIO = date(2024, 10, 29)
DIAS = 730
TIENDA_KAGGLE = 7

# ---------------------------------------------------------------------------
# Menú: (id, nombre, categoría, precio CLP, venta media en día de clases mar–jue)
# ---------------------------------------------------------------------------
PRODUCTOS = [
    (1, "Churrasco italiano", "churrasco", 5900, 12),
    (2, "Churrasco luco", "churrasco", 5200, 7),
    (3, "Churrasco chacarero", "churrasco", 6300, 6),
    (4, "Completo italiano", "completo", 2300, 22),
    (5, "Completo dinámico", "completo", 2600, 13),
    (6, "Completo clásico", "completo", 2200, 10),
    (7, "Hamburguesa clásica", "hamburguesa", 4900, 10),
    (8, "Hamburguesa italiana", "hamburguesa", 5200, 7),
    (9, "Hamburguesa doble queso tocino", "hamburguesa", 6900, 5),
    (10, "Churrasca con palta", "churrasca", 1800, 14),
    (11, "Churrasca con queso", "churrasca", 1600, 9),
    (12, "Churrasca palta queso", "churrasca", 2200, 8),
    (13, "Churrasca con pebre", "churrasca", 1300, 4),
    (14, "Papas fritas chicas", "papas", 1800, 18),
    (15, "Papas fritas medianas", "papas", 2900, 15),
    (16, "Papas fritas familiares", "papas", 4500, 7),
    (17, "Bebida cola lata 350 ml", "bebida", 1300, 22),
    (18, "Bebida cola zero lata 350 ml", "bebida", 1300, 14),
    (19, "Bebida naranja lata 350 ml", "bebida", 1300, 8),
    (20, "Bebida cola 591 ml", "bebida", 1800, 10),
    (21, "Bebida cola zero 591 ml", "bebida", 1800, 6),
    (22, "Bebida cola 1,5 L", "bebida", 3000, 3),
    (23, "Agua mineral 500 ml", "bebida", 1100, 8),
    (24, "Jugo natural de frutilla 500 ml", "bebida", 2200, 6),
]

# ---------------------------------------------------------------------------
# Insumos: (nombre, unidad, costo CLP/unidad, perecible, vida útil días,
#           frecuencia de compra, crítico, paso de compra, es fruta/verdura)
# ---------------------------------------------------------------------------
INSUMOS = [
    ("Pan frica", "u", 150, True, 2, "diaria", True, 1, False),
    ("Pan de completo", "u", 170, True, 4, "lun-jue", True, 1, False),
    ("Pan de hamburguesa", "u", 250, True, 5, "lun-jue", True, 1, False),
    ("Vienesa", "u", 190, True, 20, "semanal", True, 1, False),
    ("Carne de vacuno en lámina", "kg", 11000, True, 3, "lun-mie-vie", True, 0.5, False),
    ("Carne molida", "kg", 8500, True, 2, "diaria", True, 0.5, False),
    ("Tocino", "kg", 12000, True, 12, "semanal", False, 0.5, False),
    ("Queso laminado", "kg", 9500, True, 15, "semanal", True, 0.5, False),
    ("Palta hass", "kg", 4500, True, 4, "lun-jue", True, 0.5, True),
    ("Tomate", "kg", 1500, True, 6, "lun-jue", True, 0.5, True),
    ("Lechuga", "kg", 1200, True, 4, "lun-jue", False, 0.25, True),
    ("Porotos verdes", "kg", 2500, True, 4, "lun-jue", False, 0.25, True),
    ("Ají verde", "kg", 3000, True, 7, "lun-jue", False, 0.1, True),
    ("Cebolla", "kg", 1100, True, 30, "semanal", False, 0.5, True),
    ("Cilantro", "kg", 3000, True, 4, "lun-jue", False, 0.05, True),
    ("Chucrut", "kg", 3500, True, 20, "semanal", False, 0.5, False),
    ("Salsa americana", "kg", 3000, True, 20, "semanal", False, 0.5, False),
    ("Mayonesa", "kg", 3800, True, 25, "semanal", False, 1, False),
    ("Harina", "kg", 1000, False, 180, "semanal", False, 1, False),
    ("Manteca", "kg", 3500, False, 90, "semanal", False, 1, False),
    ("Polvos de hornear", "kg", 6000, False, 365, "semanal", False, 0.25, False),
    ("Sal", "kg", 600, False, 999, "semanal", False, 1, False),
    ("Aceite vegetal", "L", 2200, False, 365, "semanal", False, 1, False),
    ("Papas prefritas congeladas", "kg", 2800, False, 180, "semanal", False, 1, False),
    ("Lata cola 350 ml", "u", 550, False, 270, "semanal", False, 1, False),
    ("Lata cola zero 350 ml", "u", 550, False, 270, "semanal", False, 1, False),
    ("Lata naranja 350 ml", "u", 550, False, 270, "semanal", False, 1, False),
    ("Botella cola 591 ml", "u", 850, False, 270, "semanal", False, 1, False),
    ("Botella cola zero 591 ml", "u", 850, False, 270, "semanal", False, 1, False),
    ("Botella cola 1,5 L", "u", 1500, False, 270, "semanal", False, 1, False),
    ("Agua mineral 500 ml", "u", 400, False, 365, "semanal", False, 1, False),
    ("Frutilla", "kg", 3000, True, 3, "lun-mie-vie", True, 0.5, True),
    ("Azúcar", "kg", 1200, False, 999, "semanal", False, 1, False),
]

# ---------------------------------------------------------------------------
# Recetas: cantidad por 1 unidad del producto, en la unidad base del insumo
# ---------------------------------------------------------------------------
BASE_CHURRASCA = [("Harina", 0.080), ("Manteca", 0.010), ("Polvos de hornear", 0.002), ("Sal", 0.001)]
RECETAS = {
    1: [("Pan frica", 1), ("Carne de vacuno en lámina", 0.120), ("Palta hass", 0.060), ("Tomate", 0.050), ("Mayonesa", 0.020), ("Aceite vegetal", 0.005)],
    2: [("Pan frica", 1), ("Carne de vacuno en lámina", 0.120), ("Queso laminado", 0.040), ("Aceite vegetal", 0.005)],
    3: [("Pan frica", 1), ("Carne de vacuno en lámina", 0.120), ("Porotos verdes", 0.060), ("Tomate", 0.050), ("Ají verde", 0.005), ("Mayonesa", 0.015), ("Aceite vegetal", 0.005)],
    4: [("Pan de completo", 1), ("Vienesa", 1), ("Palta hass", 0.050), ("Tomate", 0.040), ("Mayonesa", 0.020)],
    5: [("Pan de completo", 1), ("Vienesa", 1), ("Palta hass", 0.040), ("Tomate", 0.035), ("Chucrut", 0.025), ("Salsa americana", 0.020), ("Mayonesa", 0.020)],
    6: [("Pan de completo", 1), ("Vienesa", 1), ("Tomate", 0.040), ("Chucrut", 0.030), ("Salsa americana", 0.020), ("Mayonesa", 0.020)],
    7: [("Pan de hamburguesa", 1), ("Carne molida", 0.150), ("Queso laminado", 0.020), ("Lechuga", 0.020), ("Tomate", 0.030), ("Mayonesa", 0.015), ("Aceite vegetal", 0.005)],
    8: [("Pan de hamburguesa", 1), ("Carne molida", 0.150), ("Palta hass", 0.050), ("Tomate", 0.040), ("Mayonesa", 0.020), ("Aceite vegetal", 0.005)],
    9: [("Pan de hamburguesa", 1), ("Carne molida", 0.300), ("Queso laminado", 0.040), ("Tocino", 0.040), ("Mayonesa", 0.015), ("Aceite vegetal", 0.008)],
    10: BASE_CHURRASCA + [("Palta hass", 0.050)],
    11: BASE_CHURRASCA + [("Queso laminado", 0.030)],
    12: BASE_CHURRASCA + [("Palta hass", 0.040), ("Queso laminado", 0.025)],
    13: BASE_CHURRASCA + [("Tomate", 0.030), ("Cebolla", 0.015), ("Cilantro", 0.003), ("Ají verde", 0.003)],
    14: [("Papas prefritas congeladas", 0.200), ("Aceite vegetal", 0.020), ("Sal", 0.002)],
    15: [("Papas prefritas congeladas", 0.350), ("Aceite vegetal", 0.030), ("Sal", 0.003)],
    16: [("Papas prefritas congeladas", 0.600), ("Aceite vegetal", 0.050), ("Sal", 0.005)],
    17: [("Lata cola 350 ml", 1)],
    18: [("Lata cola zero 350 ml", 1)],
    19: [("Lata naranja 350 ml", 1)],
    20: [("Botella cola 591 ml", 1)],
    21: [("Botella cola zero 591 ml", 1)],
    22: [("Botella cola 1,5 L", 1)],
    23: [("Agua mineral 500 ml", 1)],
    24: [("Frutilla", 0.150), ("Azúcar", 0.020)],
}

# ---------------------------------------------------------------------------
# Factores de demanda
# ---------------------------------------------------------------------------
# Acompañamientos: si se acaban, el plato se vende igual sin ellos (no bloquean la venta)
NO_BLOQUEAN = {"Lechuga", "Ají verde", "Cilantro", "Cebolla", "Mayonesa", "Chucrut", "Salsa americana",
               "Aceite vegetal", "Sal", "Polvos de hornear", "Azúcar"}

F_DIASEMANA = [0.95, 1.00, 1.02, 1.05, 0.95, 0.55, 0.35]  # lunes..domingo
F_PERIODO = {"clases": 1.00, "inicio_semestre": 1.10, "examenes": 1.05,
             "receso_invierno": 0.55, "vacaciones_verano": 0.40, "fiestas_patrias": 0.45}
F_FERIADO = 0.45
F_BECA = 1.06  # días 1–5 de cada mes
RAMPA_VERANO = 7

# Distribución horaria de tickets (hora de inicio: peso); el local abre 11:00–23:00
PESO_HORA = {11: 4, 12: 8, 13: 14, 14: 13, 15: 8, 16: 6, 17: 7, 18: 10, 19: 11, 20: 9, 21: 6, 22: 4}
TAMANO_TICKET = ([1, 2, 3, 4], [0.35, 0.35, 0.20, 0.10])
METODOS_PAGO = (["debito", "efectivo", "credito", "transferencia"], [0.55, 0.25, 0.10, 0.10])


def f_categoria_mes(categoria, mes):
    if categoria == "bebida":
        return 1.20 if mes in (11, 12, 1, 2, 3) else 0.90 if mes in (6, 7, 8) else 1.0
    if categoria in ("churrasca", "papas"):
        return 1.10 if mes in (5, 6, 7, 8) else 1.0
    return 1.0


def factor_precio(nombre_insumo, mes):
    if nombre_insumo == "Palta hass":
        return 1.35 if mes in (6, 7, 8, 9) else 0.85 if mes in (12, 1, 2, 3) else 1.0
    return 1.0


def periodo_y_factor(d):
    """Periodo universitario del día y su factor de demanda."""
    periodo = periodo_universitario(d)
    if periodo == "vacaciones_verano":
        # rampa lineal al entrar y al salir de vacaciones
        a, b = next((a, b) for a, b in VACACIONES_VERANO if a <= d <= b)
        k = min((d - a).days, (b - d).days)
        base = F_PERIODO["vacaciones_verano"]
        return periodo, base + (1 - base) * max(0, RAMPA_VERANO - 1 - k) / RAMPA_VERANO
    return periodo, F_PERIODO[periodo]


def construir_calendario():
    filas = []
    for i in range(DIAS):
        d = INICIO + timedelta(days=i)
        fila = fila_fecha(d)
        del fila["mes"], fila["anio"]
        fila["periodo_universitario"] = periodo_universitario(d)
        fila["_f_periodo"] = periodo_y_factor(d)[1]
        filas.append(fila)
    return pd.DataFrame(filas)


def ruido_kaggle():
    """Multiplicador diario por ítem Kaggle sin la estacionalidad de EE.UU."""
    df = pd.read_csv(os.path.join(RAIZ, "datos", "train.csv"), parse_dates=["date"])
    df = df[df["store"] == TIENDA_KAGGLE]
    fin = df["date"].max()
    df = df[df["date"] > fin - pd.Timedelta(days=DIAS)]
    tabla = df.pivot(index="date", columns="item", values="sales").sort_index()
    media = tabla.mean()
    f_dow = tabla.groupby(tabla.index.dayofweek).mean() / media
    f_mes = tabla.groupby(tabla.index.month).mean() / media
    esperado = media.values * f_dow.loc[tabla.index.dayofweek].values * f_mes.loc[tabla.index.month].values
    mult = np.clip(tabla.values / esperado, 0.5, 1.8) ** 0.6
    mult = mult / mult.mean(axis=0)
    return pd.DataFrame(mult, columns=tabla.columns), media.sort_values(ascending=False)


def main():
    os.makedirs(SALIDA, exist_ok=True)
    cal = construir_calendario()
    fechas = list(cal["fecha"])

    # --- productos e ítems Kaggle (emparejados por ranking de ventas)
    prod = pd.DataFrame(PRODUCTOS, columns=["producto_id", "nombre", "categoria", "precio_venta", "venta_media"])
    mult, ranking_kaggle = ruido_kaggle()
    orden = prod.sort_values("venta_media", ascending=False, kind="stable").index
    posiciones = np.linspace(0, len(ranking_kaggle) - 1, len(prod)).round().astype(int)
    prod.loc[orden, "kaggle_item"] = ranking_kaggle.index[posiciones].values
    prod["kaggle_item"] = prod["kaggle_item"].astype(int)

    # --- insumos y matriz de recetas
    ins = pd.DataFrame(INSUMOS, columns=["nombre", "unidad", "costo_unitario", "es_perecible", "vida_util_dias",
                                         "frecuencia_compra", "es_critico", "paso_compra", "es_fruta_verdura"])
    ins.insert(0, "insumo_id", range(1, len(ins) + 1))
    idx_ins = {n: i for i, n in enumerate(ins["nombre"])}
    n_p, n_i = len(prod), len(ins)
    R = np.zeros((n_p, n_i))
    filas_receta = []
    for p, (pid, nombre_p, *_rest) in enumerate(PRODUCTOS):
        for nombre_i, cant in RECETAS[pid]:
            j = idx_ins[nombre_i]
            R[p, j] += cant
            unidad = ins.at[j, "unidad"]
            legible = f"{cant:g} u" if unidad == "u" else f"{cant * 1000:g} {'ml' if unidad == 'L' else 'g'}"
            filas_receta.append({"producto_id": pid, "producto": nombre_p, "insumo_id": j + 1, "insumo": nombre_i,
                                 "cantidad_por_unidad": cant, "unidad": unidad, "cantidad_g_ml": legible})

    # --- demanda diaria (λ) y ventas potenciales
    f_dia = np.array([F_DIASEMANA[d.weekday()] for d in fechas])
    f_fer = np.where(cal["es_feriado"], F_FERIADO, 1.0)
    f_per = cal["_f_periodo"].values
    f_cal = np.where(cal["periodo_universitario"] == "fiestas_patrias", np.minimum(f_per, f_fer), f_per * f_fer)
    f_beca = np.where([d.day <= 5 for d in fechas], F_BECA, 1.0)
    lam = np.zeros((DIAS, n_p))
    for p, fila in prod.iterrows():
        f_cat = np.array([f_categoria_mes(fila["categoria"], d.month) for d in fechas])
        lam[:, p] = fila["venta_media"] * f_dia * f_cal * f_beca * f_cat * mult[fila["kaggle_item"]].values
    demanda = rng.poisson(lam)

    # --- simulación de inventario
    costo = ins["costo_unitario"].values.astype(float)
    vida = ins["vida_util_dias"].values
    paso = ins["paso_compra"].values
    perecible = ins["es_perecible"].values
    fruta = ins["es_fruta_verdura"].values
    frec = ins["frecuencia_compra"].values
    consumo_esperado = lam[:7].mean(axis=0) @ R
    en_clases = (cal["periodo_universitario"] == "clases").values
    ins["stock_minimo"] = np.round((lam[en_clases].mean(axis=0) @ R) * 1.5, 3)

    lotes = [[[consumo_esperado[j] * 3, -1, -1 + vida[j] - 1]] for j in range(n_i)]  # [cantidad, llegada, último día]
    historial = np.zeros((DIAS, n_i))
    pedido_insumos = demanda @ R  # lo que pidieron los clientes, en insumos (el dueño ve también lo que no alcanzó a vender)
    vendidos = np.zeros((DIAS, n_p), dtype=int)
    compras, mermas, stock_rows, quiebres = [], [], [], []

    def dias_hasta_proxima(f, wd):
        if f == "diaria":
            return 1
        if f == "lun-jue":
            return 3 if wd == 0 else 4
        if f == "lun-mie-vie":
            return 3 if wd == 4 else 2
        return 7

    def es_dia_compra(f, wd):
        return (f == "diaria" or (f == "lun-jue" and wd in (0, 3)) or (f == "lun-mie-vie" and wd in (0, 2, 4))
                or (f == "semanal" and wd == 0))

    def quitar(j, cant):
        """Saca cantidad del insumo j (FIFO). Devuelve lo sacado."""
        sacado = 0.0
        for lote in lotes[j]:
            if cant - sacado <= 1e-9:
                break
            usar = min(lote[0], cant - sacado)
            lote[0] -= usar
            sacado += usar
        lotes[j] = [l for l in lotes[j] if l[0] > 1e-9]
        return sacado

    for t, d in enumerate(fechas):
        wd = d.weekday()
        stock = np.array([sum(l[0] for l in lotes[j]) for j in range(n_i)])
        for j in range(n_i):
            stock_rows.append((d, j + 1, round(stock[j], 3), round(stock[j] * costo[j] * factor_precio(ins.at[j, "nombre"], d.month))))

        # 1. compras del dueño ("a ojo"): repite lo que le pidieron el mismo día de las
        #    últimas 2 semanas, con un margen; no anticipa feriados ni vacaciones
        for j in range(n_i):
            if not es_dia_compra(frec[j], wd):
                continue
            cobertura = dias_hasta_proxima(frec[j], wd)
            if t >= 15:
                por_dia = [(pedido_insumos[t + k - 7, j] + pedido_insumos[t + k - 14, j]) / 2 for k in range(cobertura)]
                necesidad = sum(por_dia)
                # si ayer se vendió bastante más de lo habitual, sube el pedido (no lo baja)
                ref_ayer = (pedido_insumos[t - 8, j] + pedido_insumos[t - 15, j]) / 2
                sorpresa = pedido_insumos[t - 1, j] / ref_ayer if ref_ayer > 0 else 1.0
                if sorpresa > 1.3:
                    necesidad *= min(sorpresa, 2.0)
            else:
                por_dia = [consumo_esperado[j]] * cobertura
                necesidad = consumo_esperado[j] * cobertura
            # lo que vence hoy solo sirve para hoy; el resto cuenta completo
            vence_hoy = sum(l[0] for l in lotes[j] if l[2] <= t)
            utilizable = stock[j] - vence_hoy + min(vence_hoy, por_dia[0])
            # lo que dura poco (pan, carne, fruta) se pide con más margen; lo no perecible, con stock de reserva
            if not perecible[j]:
                margen = rng.uniform(1.40, 1.70)
            elif frec[j] in ("diaria", "lun-mie-vie"):
                margen = rng.uniform(1.20, 1.45)
            else:
                margen = rng.uniform(1.10, 1.30)
            pedido = necesidad * margen - utilizable
            if pedido <= 0:
                continue
            pedido = math.ceil(pedido / paso[j] - 1e-9) * paso[j]
            lotes[j].append([pedido, t, t + vida[j] - 1])
            precio = costo[j] * factor_precio(ins.at[j, "nombre"], d.month)
            compras.append((d, j + 1, round(pedido, 3), round(precio), round(pedido * precio)))
        stock = np.array([sum(l[0] for l in lotes[j]) for j in range(n_i)])

        # 2. ventas limitadas por el stock disponible
        req = demanda[t] @ R
        ratio = np.where(req > stock, stock / np.maximum(req, 1e-12), 1.0)
        for j in np.where(req > stock + 1e-9)[0]:  # se agotó (aunque sea un acompañamiento)
            quiebres.append((d, j + 1))
        bloquea = np.array([n not in NO_BLOQUEAN for n in ins["nombre"]])
        factor = np.array([ratio[(R[p] > 0) & bloquea].min() if ((R[p] > 0) & bloquea).any() else 1.0 for p in range(n_p)])
        vend = np.floor(demanda[t] * factor + 1e-9).astype(int)
        vendidos[t] = vend

        # 3. consumo FIFO
        uso = vend @ R
        for j in range(n_i):
            if uso[j] > 0:
                historial[t, j] = quitar(j, uso[j])

        # 4. mermas al cierre
        precio_dia = np.array([costo[j] * factor_precio(ins.at[j, "nombre"], d.month) for j in range(n_i)])
        for j in range(n_i):
            # caducidad: lotes cuyo último día útil es hoy
            vencido = sum(l[0] for l in lotes[j] if l[2] <= t)
            if vencido > 1e-9:
                lotes[j] = [l for l in lotes[j] if l[2] > t]
                mermas.append((d, j + 1, vencido, "caducidad"))
            # descomposición de frutas y verduras a mitad de su vida útil
            if fruta[j]:
                for l in lotes[j]:
                    if t - l[1] == vida[j] // 2 and rng.random() < 0.15:
                        perdida = l[0] * rng.uniform(0.05, 0.12)
                        l[0] -= perdida
                        mermas.append((d, j + 1, perdida, "descomposicion"))
            # daño operativo
            if perecible[j] and rng.random() < 0.03:
                total = sum(l[0] for l in lotes[j])
                if total > 0:
                    perdida = quitar(j, total * rng.uniform(0.01, 0.03))
                    mermas.append((d, j + 1, perdida, "dano_operativo"))

    # --- tickets y detalle
    horas = np.array(list(PESO_HORA.keys()))
    p_horas = np.array(list(PESO_HORA.values()), dtype=float)
    p_horas /= p_horas.sum()
    precios = prod["precio_venta"].values
    tickets, detalle = [], []
    tid = 0
    for t, d in enumerate(fechas):
        unidades = np.repeat(np.arange(n_p), vendidos[t])
        rng.shuffle(unidades)
        grupos = []
        i = 0
        while i < len(unidades):
            k = rng.choice(TAMANO_TICKET[0], p=TAMANO_TICKET[1])
            grupos.append(unidades[i:i + k])
            i += k
        segundos = np.sort(rng.choice(horas, size=len(grupos), p=p_horas) * 3600 + rng.integers(0, 3600, size=len(grupos)))
        pagos = rng.choice(METODOS_PAGO[0], size=len(grupos), p=METODOS_PAGO[1])
        for g, seg, pago in zip(grupos, segundos, pagos):
            tid += 1
            ids, cant = np.unique(g, return_counts=True)
            total = 0
            for p, c in zip(ids, cant):
                sub = int(precios[p] * c)
                total += sub
                detalle.append((tid, int(prod.at[p, "producto_id"]), int(c), int(precios[p]), sub))
            tickets.append((tid, f"Local/{tid:06d}", pd.Timestamp(d) + pd.Timedelta(seconds=int(seg)), total, pago))

    tk = pd.DataFrame(tickets, columns=["ticket_id", "ticket", "fecha_hora", "total", "metodo_pago"])
    local = tk["fecha_hora"].dt.tz_localize("America/Santiago", ambiguous=False, nonexistent="shift_forward")
    tk["fecha_hora_utc"] = local.dt.tz_convert("UTC").dt.strftime("%Y-%m-%d %H:%M:%S")
    tk["fecha_hora"] = tk["fecha_hora"].dt.strftime("%Y-%m-%d %H:%M:%S")
    tk = tk[["ticket_id", "ticket", "fecha_hora", "fecha_hora_utc", "total", "metodo_pago"]]
    det = pd.DataFrame(detalle, columns=["ticket_id", "producto_id", "cantidad", "precio_unitario", "subtotal"])
    det.insert(0, "detalle_id", range(1, len(det) + 1))

    # --- tablas diarias
    pids = prod["producto_id"].values
    ventas_diarias = pd.DataFrame([(d, pids[p], vendidos[t, p]) for t, d in enumerate(fechas) for p in range(n_p)],
                                  columns=["fecha", "producto_id", "cantidad"])
    no_atendida = demanda - vendidos
    na = pd.DataFrame([(d, pids[p], no_atendida[t, p]) for t, d in enumerate(fechas) for p in range(n_p) if no_atendida[t, p] > 0],
                      columns=["fecha", "producto_id", "cantidad"])
    consumo = pd.DataFrame([(d, j + 1, round(historial[t, j], 3)) for t, d in enumerate(fechas) for j in range(n_i) if historial[t, j] > 0],
                           columns=["fecha", "insumo_id", "cantidad"])
    cmp_df = pd.DataFrame(compras, columns=["fecha", "insumo_id", "cantidad", "costo_unitario", "costo_total"])
    mer = pd.DataFrame(mermas, columns=["fecha", "insumo_id", "cantidad", "motivo"])
    mer = mer.groupby(["fecha", "insumo_id", "motivo"], as_index=False)["cantidad"].sum()
    mer["costo_total"] = [round(c * costo[i - 1] * factor_precio(ins.at[i - 1, "nombre"], f.month))
                          for f, i, c in zip(mer["fecha"], mer["insumo_id"], mer["cantidad"])]
    mer["cantidad"] = mer["cantidad"].round(3)
    mer = mer[["fecha", "insumo_id", "cantidad", "motivo", "costo_total"]]
    stk = pd.DataFrame(stock_rows, columns=["fecha", "insumo_id", "cantidad_disponible", "valor_stock"])

    # --- escritura
    prod[["producto_id", "nombre", "categoria", "precio_venta", "kaggle_item"]].to_csv(os.path.join(SALIDA, "productos.csv"), index=False)
    ins[["insumo_id", "nombre", "unidad", "costo_unitario", "es_perecible", "vida_util_dias", "frecuencia_compra",
         "stock_minimo", "es_critico"]].to_csv(os.path.join(SALIDA, "insumos.csv"), index=False)
    pd.DataFrame(filas_receta).to_csv(os.path.join(SALIDA, "recetas.csv"), index=False)
    cal.drop(columns="_f_periodo").to_csv(os.path.join(SALIDA, "calendario.csv"), index=False)
    salidas = {"ventas_tickets": tk, "ventas_detalle": det, "ventas_diarias": ventas_diarias, "consumo_insumos": consumo,
               "compras": cmp_df, "mermas": mer, "stock_diario": stk, "demanda_no_atendida": na}
    for nombre, df in salidas.items():
        df.to_csv(os.path.join(SALIDA, nombre + ".csv"), index=False)

    # --- resumen
    tickets_por_dia = tk.groupby(tk["fecha_hora"].str[:10]).size()
    tickets_por_dia.index = pd.to_datetime(tickets_por_dia.index).date
    tpd = pd.Series(tickets_por_dia.reindex(fechas, fill_value=0).values, index=cal["periodo_universitario"])
    print("Tickets por día (promedio) según periodo:")
    print(tpd.groupby(level=0).mean().round(1).to_string())
    print(f"\nVenta diaria promedio: ${tk['total'].sum() / DIAS:,.0f} CLP")
    perec_ids = set(ins.loc[ins["es_perecible"], "insumo_id"])
    comp_p = cmp_df[cmp_df["insumo_id"].isin(perec_ids)]["costo_total"].sum()
    mer_p = mer[mer["insumo_id"].isin(perec_ids)]["costo_total"].sum()
    print(f"Merma de perecibles: {mer_p / comp_p:.1%} del valor comprado (${mer_p:,.0f} de ${comp_p:,.0f})")
    print(mer.groupby("motivo")["costo_total"].sum().apply(lambda v: f"${v:,.0f}").to_string())
    print(f"Demanda no atendida: {no_atendida.sum() / demanda.sum():.1%} de las unidades pedidas")
    q = pd.DataFrame(quiebres, columns=["fecha", "insumo_id"]).drop_duplicates()
    crit = ins[ins["es_critico"]].set_index("insumo_id")["nombre"]
    print("\nDías con quiebre por insumo crítico:")
    print(q[q["insumo_id"].isin(crit.index)].groupby("insumo_id").size().reindex(crit.index, fill_value=0)
          .rename(index=crit).to_string())
    print("\nFilas por archivo:")
    for f in sorted(x for x in os.listdir(SALIDA) if x.endswith(".csv")):
        print(f"  {f}: {sum(1 for _ in open(os.path.join(SALIDA, f), encoding='utf-8')) - 1}")


if __name__ == "__main__":
    main()
