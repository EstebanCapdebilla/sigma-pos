"""Genera el historial simulado de un local de comida chileno (2 años) en CSV.

Las cantidades se manejan internamente en milésimas (1 kg = 1000) para que el
balance de stock cuadre exacto, sin errores de punto flotante.
"""
import csv
import math
import random
from collections import Counter, defaultdict, deque
from datetime import date, datetime, time, timedelta
from pathlib import Path

SEED = 20261031
INICIO = date(2024, 10, 31)
FIN = date(2026, 10, 30)
FIN_CALENDARIO = date(2026, 12, 31)  # dim_fecha sigue para poder proyectar con feriados futuros
SALIDA = Path(__file__).parent / "dataset"
TICKETS_BASE = 62

rng = random.Random(SEED)

FERIADOS = {
    date(2024, 10, 31): "Día de las Iglesias Evangélicas y Protestantes",
    date(2024, 11, 1): "Día de Todos los Santos",
    date(2024, 12, 8): "Inmaculada Concepción",
    date(2024, 12, 25): "Navidad",
    date(2025, 1, 1): "Año Nuevo",
    date(2025, 4, 18): "Viernes Santo",
    date(2025, 4, 19): "Sábado Santo",
    date(2025, 5, 1): "Día Nacional del Trabajo",
    date(2025, 5, 21): "Día de las Glorias Navales",
    date(2025, 6, 20): "Día Nacional de los Pueblos Indígenas",
    date(2025, 6, 29): "San Pedro y San Pablo / Elecciones Primarias",
    date(2025, 7, 16): "Día de la Virgen del Carmen",
    date(2025, 8, 15): "Asunción de la Virgen",
    date(2025, 9, 18): "Independencia Nacional",
    date(2025, 9, 19): "Día de las Glorias del Ejército",
    date(2025, 10, 12): "Encuentro de Dos Mundos",
    date(2025, 10, 31): "Día de las Iglesias Evangélicas y Protestantes",
    date(2025, 11, 1): "Día de Todos los Santos",
    date(2025, 11, 16): "Elecciones Presidenciales y Parlamentarias",
    date(2025, 12, 8): "Inmaculada Concepción",
    date(2025, 12, 14): "Elecciones Presidenciales (segunda vuelta)",
    date(2025, 12, 25): "Navidad",
    date(2026, 1, 1): "Año Nuevo",
    date(2026, 4, 3): "Viernes Santo",
    date(2026, 4, 4): "Sábado Santo",
    date(2026, 5, 1): "Día Nacional del Trabajo",
    date(2026, 5, 21): "Día de las Glorias Navales",
    date(2026, 6, 21): "Día Nacional de los Pueblos Indígenas",
    date(2026, 6, 29): "San Pedro y San Pablo",
    date(2026, 7, 16): "Día de la Virgen del Carmen",
    date(2026, 8, 15): "Asunción de la Virgen",
    date(2026, 9, 18): "Independencia Nacional",
    date(2026, 9, 19): "Día de las Glorias del Ejército",
    date(2026, 10, 12): "Encuentro de Dos Mundos",
    date(2026, 10, 31): "Día de las Iglesias Evangélicas y Protestantes",
    date(2026, 11, 1): "Día de Todos los Santos",
    date(2026, 12, 8): "Inmaculada Concepción",
    date(2026, 12, 25): "Navidad",
}
# El local cierra solo en los feriados más fuertes.
CERRADO = {d for d in FERIADOS if (d.month, d.day) in {(1, 1), (5, 1), (9, 18), (9, 19), (12, 25)}}

DIAS = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]
FACTOR_DIA = [0.82, 0.86, 0.92, 1.00, 1.30, 1.34, 0.78]
FACTOR_MES = {1: 0.92, 2: 0.80, 3: 1.02, 4: 1.00, 5: 1.00, 6: 0.97, 7: 0.96,
              8: 1.00, 9: 0.97, 10: 1.03, 11: 1.03, 12: 1.08}
HORARIO = {0: ("11:30", "22:00"), 1: ("11:30", "22:00"), 2: ("11:30", "22:00"), 3: ("11:30", "22:30"),
           4: ("11:30", "23:30"), 5: ("12:00", "23:30"), 6: ("12:30", "21:00")}

PRODUCTOS = [
    ("PLT-001", "Churrasco italiano", "Churrascos", 5900),
    ("PLT-002", "Churrasco luco", "Churrascos", 5200),
    ("PLT-003", "Churrasco chacarero", "Churrascos", 6300),
    ("PLT-004", "Completo italiano", "Completos", 2300),
    ("PLT-005", "Completo dinámico", "Completos", 2600),
    ("PLT-006", "Completo clásico", "Completos", 2200),
    ("PLT-007", "Hamburguesa clásica", "Hamburguesas", 4900),
    ("PLT-008", "Hamburguesa italiana", "Hamburguesas", 5200),
    ("PLT-009", "Hamburguesa doble queso tocino", "Hamburguesas", 6900),
    ("PLT-010", "Churrasca con palta", "Churrascas", 1800),
    ("PLT-011", "Churrasca con queso", "Churrascas", 1600),
    ("PLT-012", "Churrasca palta queso", "Churrascas", 2200),
    ("PLT-013", "Churrasca con pebre", "Churrascas", 1300),
    ("PLT-014", "Papas fritas chicas", "Papas fritas", 1800),
    ("PLT-015", "Papas fritas medianas", "Papas fritas", 2900),
    ("PLT-016", "Papas fritas familiares", "Papas fritas", 4500),
    ("PLT-017", "Bebida cola lata 350 ml", "Bebidas", 1300),
    ("PLT-018", "Bebida cola zero lata 350 ml", "Bebidas", 1300),
    ("PLT-019", "Bebida naranja lata 350 ml", "Bebidas", 1300),
    ("PLT-020", "Bebida cola 591 ml", "Bebidas", 1800),
    ("PLT-021", "Bebida cola zero 591 ml", "Bebidas", 1800),
    ("PLT-022", "Bebida cola 1,5 L", "Bebidas", 3000),
    ("PLT-023", "Agua mineral 500 ml", "Bebidas", 1100),
    ("PLT-024", "Jugo natural de frutilla 500 ml", "Bebidas", 2200),
]
PRECIO = {p[0]: p[3] for p in PRODUCTOS}

TODOS = (0, 1, 2, 3, 4, 5, 6)
FERIA = (0, 2, 4)      # lunes, miércoles y viernes
CARNICERIA = (0, 3, 5)
SEMANAL = (1,)
QUINCENAL = (1, 4)
# clave: nombre, unidad, costo actual, vida útil, perecible, crítico, envase mínimo (milésimas),
# días de reparto, días de demanda como stock mínimo, prob. diaria de descomposición
INSUMOS = {
    "pan_frica":   ("Pan frica para churrasco", "u", 320, 2, True, True, 1000, TODOS, 0.25, 0),
    "pan_completo": ("Pan de completo", "u", 170, 2, True, True, 1000, TODOS, 0.25, 0),
    "pan_hamb":    ("Pan de hamburguesa", "u", 290, 3, True, True, 1000, TODOS, 0.25, 0),
    "churrasca":   ("Churrasca sureña", "u", 240, 2, True, True, 1000, TODOS, 0.25, 0),
    "carne":       ("Posta laminada de vacuno", "kg", 10900, 5, True, True, 1000, CARNICERIA, 1.0, 0.03),
    "hamb":        ("Hamburguesa de vacuno 120 g", "u", 780, 90, True, True, 10000, SEMANAL, 3.0, 0),
    "vienesa":     ("Vienesa", "u", 230, 30, True, True, 20000, SEMANAL, 3.0, 0),
    "palta":       ("Palta Hass", "kg", 4800, 6, True, True, 1000, FERIA, 1.0, 0.14),
    "tomate":      ("Tomate", "kg", 1650, 7, True, True, 1000, FERIA, 1.0, 0.12),
    "lechuga":     ("Lechuga", "kg", 2200, 4, True, False, 100, FERIA, 0.5, 0.10),
    "cebolla":     ("Cebolla", "kg", 1050, 21, True, False, 1000, SEMANAL, 2.0, 0.02),
    "cilantro":    ("Cilantro", "kg", 5200, 4, True, False, 100, FERIA, 0.5, 0.08),
    "aji":         ("Ají verde", "kg", 4300, 8, True, False, 100, FERIA, 0.5, 0.03),
    "porotos":     ("Porotos verdes congelados", "kg", 3600, 120, True, True, 2500, SEMANAL, 3.0, 0),
    "chucrut":     ("Chucrut", "kg", 3100, 20, True, False, 1000, SEMANAL, 2.0, 0),
    "queso":       ("Queso gauda laminado", "kg", 8900, 18, True, True, 1000, QUINCENAL, 2.0, 0),
    "tocino":      ("Tocino laminado", "kg", 9800, 20, True, True, 1000, SEMANAL, 2.0, 0),
    "mayo":        ("Mayonesa", "kg", 3700, 60, True, True, 1000, SEMANAL, 3.0, 0),
    "americana":   ("Salsa americana", "kg", 2900, 90, True, False, 1000, SEMANAL, 3.0, 0),
    "papa":        ("Papas prefritas congeladas", "kg", 2300, 180, True, True, 2500, QUINCENAL, 3.0, 0),
    "aceite":      ("Aceite vegetal", "L", 2100, 180, False, True, 5000, SEMANAL, 3.0, 0),
    "frutilla":    ("Frutilla congelada", "kg", 3700, 120, True, True, 1000, SEMANAL, 3.0, 0),
    "azucar":      ("Azúcar", "kg", 1200, 365, False, False, 1000, SEMANAL, 3.0, 0),
    "cola_lata":   ("Bebida cola lata 350 ml", "u", 670, 180, False, True, 24000, SEMANAL, 3.0, 0),
    "zero_lata":   ("Bebida cola zero lata 350 ml", "u", 670, 180, False, True, 24000, SEMANAL, 3.0, 0),
    "naranja_lata": ("Bebida naranja lata 350 ml", "u", 650, 180, False, True, 24000, SEMANAL, 3.0, 0),
    "cola_591":    ("Bebida cola 591 ml", "u", 890, 150, False, True, 12000, SEMANAL, 3.0, 0),
    "zero_591":    ("Bebida cola zero 591 ml", "u", 890, 150, False, True, 12000, SEMANAL, 3.0, 0),
    "cola_15":     ("Bebida cola 1,5 L", "u", 1560, 150, False, True, 6000, SEMANAL, 3.0, 0),
    "agua":        ("Agua mineral 500 ml", "u", 480, 365, False, True, 12000, SEMANAL, 3.0, 0),
}
ID_INSUMO = {k: f"INS-{i:03d}" for i, k in enumerate(INSUMOS, 1)}

# Recetas en gramos, mililitros o unidades × 1000.
RECETAS = {
    "PLT-001": {"pan_frica": 1000, "carne": 120, "tomate": 60, "palta": 60, "mayo": 25},
    "PLT-002": {"pan_frica": 1000, "carne": 120, "queso": 50},
    "PLT-003": {"pan_frica": 1000, "carne": 120, "porotos": 60, "tomate": 50, "aji": 5, "mayo": 20},
    "PLT-004": {"pan_completo": 1000, "vienesa": 1000, "tomate": 50, "palta": 50, "mayo": 25},
    "PLT-005": {"pan_completo": 1000, "vienesa": 1000, "tomate": 40, "palta": 40, "chucrut": 30,
                "americana": 15, "mayo": 25},
    "PLT-006": {"pan_completo": 1000, "vienesa": 1000, "tomate": 40, "chucrut": 30, "americana": 15, "mayo": 20},
    "PLT-007": {"pan_hamb": 1000, "hamb": 1000, "lechuga": 20, "tomate": 40, "mayo": 20},
    "PLT-008": {"pan_hamb": 1000, "hamb": 1000, "tomate": 50, "palta": 50, "mayo": 20},
    "PLT-009": {"pan_hamb": 1000, "hamb": 2000, "queso": 50, "tocino": 40, "cebolla": 20, "mayo": 20},
    "PLT-010": {"churrasca": 1000, "palta": 50},
    "PLT-011": {"churrasca": 1000, "queso": 40},
    "PLT-012": {"churrasca": 1000, "palta": 50, "queso": 40},
    "PLT-013": {"churrasca": 1000, "tomate": 40, "cebolla": 15, "cilantro": 3, "aji": 2},
    "PLT-014": {"papa": 200, "aceite": 12},
    "PLT-015": {"papa": 350, "aceite": 20},
    "PLT-016": {"papa": 700, "aceite": 40},
    "PLT-017": {"cola_lata": 1000},
    "PLT-018": {"zero_lata": 1000},
    "PLT-019": {"naranja_lata": 1000},
    "PLT-020": {"cola_591": 1000},
    "PLT-021": {"zero_591": 1000},
    "PLT-022": {"cola_15": 1000},
    "PLT-023": {"agua": 1000},
    "PLT-024": {"frutilla": 200, "azucar": 30},
}

PLATOS = {
    "Churrascos": (["PLT-001", "PLT-002", "PLT-003"], [55, 25, 20]),
    "Completos": (["PLT-004", "PLT-005", "PLT-006"], [60, 25, 15]),
    "Hamburguesas": (["PLT-007", "PLT-008", "PLT-009"], [35, 35, 30]),
    "Churrascas": (["PLT-010", "PLT-011", "PLT-012", "PLT-013"], [30, 15, 25, 30]),
}


def precio_en(pid, d):
    """El menú entregado es el actual: antes los precios eran algo más bajos."""
    if d >= date(2026, 3, 1):
        return PRECIO[pid]
    factor = 0.95 if d >= date(2025, 4, 1) else 0.90
    return int(round(PRECIO[pid] * factor / 100.0)) * 100


def costo_en(clave, d):
    """Costo de compra con inflación, estacionalidad agrícola y variación por proveedor."""
    base = INSUMOS[clave][2]
    inflacion = 1 - 0.045 * (FIN - d).days / 365
    m = d.month
    estacional = 1.0
    if clave == "palta":
        estacional = {3: 1.15, 4: 1.25, 5: 1.3, 6: 1.3, 7: 1.2, 8: 1.05, 9: 0.95, 10: 0.9}.get(m, 0.95)
    elif clave in ("tomate", "lechuga", "cilantro"):
        estacional = {6: 1.25, 7: 1.4, 8: 1.4, 9: 1.2, 12: 0.8, 1: 0.7, 2: 0.7, 3: 0.8}.get(m, 1.0)
    return max(10, int(round(base * inflacion * estacional * rng.uniform(0.97, 1.03) / 10)) * 10)


def es_quincena(d):
    return d.day == 15 or (d + timedelta(days=1)).month != d.month


def factor_demanda(d):
    f = FACTOR_DIA[d.weekday()] * FACTOR_MES[d.month] * (1 + 0.05 * (d - INICIO).days / 365)
    nombre = FERIADOS.get(d)
    if nombre:
        if "Santo" in nombre and d.weekday() == 4:
            f *= 0.70
        elif "Elecciones" in nombre:
            f *= 0.75
        else:
            f *= 0.80
    elif (d + timedelta(days=1)) in FERIADOS:
        f *= 1.12
    if d.day in (15, 16, 1, 2, 3) or es_quincena(d):
        f *= 1.10
    elif 22 <= d.day <= 27:
        f *= 0.94
    if d.month == 12 and d.day in (24, 31):
        f *= 0.70
    if d.month == 9 and 13 <= d.day <= 17:
        f *= 0.93
    if d.month == 9 and d.day in (20, 21):
        f *= 0.85
    return f


def hora_ticket(d):
    """Dos peaks: almuerzo y noche; la noche pesa más viernes y sábado."""
    abre, cierra = HORARIO[d.weekday()]
    if d.month == 12 and d.day in (24, 31):
        cierra = "18:00"
    a = int(abre[:2]) * 60 + int(abre[3:])
    c = int(cierra[:2]) * 60 + int(cierra[3:])
    finde = d.weekday() in (4, 5)
    pesos = [0.28, 0.10, 0.62] if finde else [0.50, 0.14, 0.36]
    while True:
        tramo = rng.choices([(13.6, 0.8), (17.3, 1.1), (20.6, 1.1)], pesos)[0]
        minutos = rng.gauss(tramo[0], tramo[1]) * 60
        if a <= minutos < c - 5:
            minuto = int(minutos)
            return datetime.combine(d, time(minuto // 60, minuto % 60, rng.randrange(60)))


def armar_ticket(d, instante):
    h = instante.hour
    verano = d.month in (12, 1, 2, 3)
    w = {"Completos": 30.0, "Churrascos": 23.0, "Hamburguesas": 20.0, "Churrascas": 17.0, "papas": 5.0, "bebida": 5.0}
    if d.day in (15, 16, 1, 2, 3) or es_quincena(d):
        w["Churrascos"] *= 1.15
        w["Hamburguesas"] *= 1.2
    elif 20 <= d.day <= 27:
        w["Completos"] *= 1.2
        w["Churrascas"] *= 1.2
    if 16 <= h < 19:
        w["Churrascas"] *= 2.2
        w["Completos"] *= 1.2
    if h >= 19:
        w["Hamburguesas"] *= 1.3

    personas = rng.choices([1, 2, 3, 4, 5], [46, 34, 12, 6, 2])[0]
    lineas = Counter()
    familiar = personas >= 3 and rng.random() < 0.40
    botella = personas >= 3 and rng.random() < 0.30
    if familiar:
        lineas["PLT-016"] += 1
    if botella:
        lineas["PLT-022"] += 1

    def bebida():
        jugo = 22 if verano else 8
        return rng.choices(["PLT-017", "PLT-018", "PLT-019", "PLT-020", "PLT-021", "PLT-023", "PLT-024"],
                           [25, 17, 10, 15, 10, 12, jugo])[0]

    for _ in range(personas):
        cat = rng.choices(list(w), list(w.values()))[0]
        if cat == "papas":
            lineas[rng.choices(["PLT-014", "PLT-015"], [60, 40])[0]] += 1
        elif cat != "bebida":
            ids, pesos = PLATOS[cat]
            lineas[rng.choices(ids, pesos)[0]] += 1
            if cat in ("Completos", "Churrascas") and rng.random() < 0.12:
                lineas[rng.choices(ids, pesos)[0]] += 1
        if not familiar and cat != "papas" and rng.random() < 0.26:
            lineas[rng.choices(["PLT-014", "PLT-015"], [60, 40])[0]] += 1
        if cat == "bebida" or (not botella and rng.random() < (0.68 if verano else 0.58)):
            lineas[bebida()] += 1
    return lineas


def milesimas(q):
    return f"{q // 1000}.{q % 1000:03d}"


class Bodega:
    """Lotes FIFO de un insumo: [fecha de vencimiento, cantidad, costo unitario]."""

    def __init__(self):
        self.lotes = deque()

    @property
    def cantidad(self):
        return sum(l[1] for l in self.lotes)

    @property
    def valor(self):
        return sum(l[1] * l[2] for l in self.lotes) / 1000

    def sacar(self, q):
        costo = 0
        while q > 0:
            lote = self.lotes[0]
            usado = min(q, lote[1])
            lote[1] -= usado
            q -= usado
            costo += usado * lote[2]
            if lote[1] == 0:
                self.lotes.popleft()
        return costo / 1000


def rango(a, b):
    for i in range((b - a).days + 1):
        yield a + timedelta(days=i)


def escribir(nombre, encabezado, filas):
    with open(SALIDA / f"{nombre}.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(encabezado)
        w.writerows(filas)


def main():
    SALIDA.mkdir(exist_ok=True)

    # 1) Demanda: qué querrían comprar los clientes cada día, antes de mirar el stock.
    demanda = {}
    teorico = defaultdict(lambda: defaultdict(int))
    ruido = 0.0
    for d in rango(INICIO, FIN):
        ruido = 0.6 * ruido + rng.gauss(0, 0.07)  # rachas de días buenos y malos
        if d in CERRADO:
            demanda[d] = []
            continue
        lluvia = 0.85 if d.month in (5, 6, 7, 8) and rng.random() < 0.18 else 1.0
        media = TICKETS_BASE * factor_demanda(d) * lluvia * math.exp(ruido)
        n = max(5, round(rng.gauss(media, math.sqrt(media))))
        tickets = sorted((hora_ticket(d) for _ in range(n)))
        demanda[d] = [(t, armar_ticket(d, t)) for t in tickets]
        for _, lineas in demanda[d]:
            for pid, cant in lineas.items():
                for clave, q in RECETAS[pid].items():
                    teorico[clave][d] += q * cant

    dias_abiertos = sum(1 for d in rango(INICIO, FIN) if d not in CERRADO)
    promedio = {k: sum(teorico[k].values()) / dias_abiertos for k in INSUMOS}
    envase = {k: INSUMOS[k][6] for k in INSUMOS}
    stock_minimo = {k: max(envase[k], math.ceil(promedio[k] * INSUMOS[k][8] / envase[k]) * envase[k])
                    for k in INSUMOS}

    def pronostico(clave, dia, hoy):
        """Lo que el dueño estima: promedio del mismo día de semana en las últimas 4 semanas."""
        if dia in CERRADO:
            return 0
        previos, x = [], dia - timedelta(days=7)
        while x >= INICIO and len(previos) < 4:
            if x < hoy and x not in FERIADOS:
                previos.append(teorico[clave][x])
            x -= timedelta(days=7)
        if not previos:
            return promedio[clave] * FACTOR_DIA[dia.weekday()]
        est = sum(previos) / len(previos)
        if dia in FERIADOS:
            est *= 0.85
        elif dia + timedelta(days=1) in FERIADOS:
            est *= 1.10
        return est

    def proximo_reparto(clave, d):
        reparto = INSUMOS[clave][7]
        x = d + timedelta(days=1)
        while True:
            if x.weekday() in reparto and x not in CERRADO and (reparto == TODOS or x not in FERIADOS):
                return x
            x += timedelta(days=1)

    # 2) Operación diaria: vence → llega compra → se vende → se pierde → se cierra stock.
    bodega = {k: Bodega() for k in INSUMOS}
    compras, mermas, stock, ventas, detalle = [], [], [], [], []
    ultimo_costo, venta_id, lineas_perdidas, tickets_perdidos = {}, 0, 0, 0

    for d in rango(INICIO, FIN):
        for k, spec in INSUMOS.items():
            b = bodega[k]
            if spec[4]:
                while b.lotes and b.lotes[0][0] <= d:
                    lote = b.lotes.popleft()
                    mermas.append((d, k, lote[1], "caducidad", round(lote[1] * lote[2] / 1000)))

            hay_reparto = (d.weekday() in spec[7] and d not in CERRADO
                           and (spec[7] == TODOS or d not in FERIADOS)) or d == INICIO
            if hay_reparto:
                hasta = proximo_reparto(k, d)
                dias_cubrir = (hasta - d).days
                if spec[4]:
                    dias_cubrir = min(dias_cubrir, spec[3])
                necesidad = sum(pronostico(k, d + timedelta(days=i), d) for i in range(dias_cubrir))
                objetivo = necesidad * 1.12 + stock_minimo[k]
                falta = objetivo - b.cantidad
                if falta > 0:
                    q = math.ceil(falta / envase[k]) * envase[k]
                    costo = costo_en(k, d)
                    b.lotes.append([d + timedelta(days=spec[3]), q, costo])
                    total = q * costo // 1000
                    compras.append((d, ID_INSUMO[k], milesimas(q), costo, total))
                    ultimo_costo[k] = costo

        for instante, lineas in demanda[d]:
            vendidas = []
            for pid in sorted(lineas):
                cant = 0
                for _ in range(lineas[pid]):
                    receta = RECETAS[pid]
                    if all(bodega[k].cantidad >= q for k, q in receta.items()):
                        for k, q in receta.items():
                            bodega[k].sacar(q)
                        cant += 1
                    else:
                        lineas_perdidas += 1
                if cant:
                    vendidas.append((pid, cant, precio_en(pid, d)))
            if not vendidas:
                tickets_perdidos += 1
                continue
            venta_id += 1
            total = sum(c * p for _, c, p in vendidas)
            avance = (d - INICIO).days / (FIN - INICIO).days
            pago = rng.choices(["efectivo", "debito", "credito", "transferencia"],
                               [24 - 7 * avance, 50, 18, 8 + 7 * avance])[0]
            ventas.append((venta_id, f"T-{venta_id:06d}", d, instante.isoformat(sep=" "), total, pago))
            detalle.extend((venta_id, pid, c, p, c * p) for pid, c, p in vendidas)

        for k, spec in INSUMOS.items():
            b = bodega[k]
            if spec[9] and b.cantidad and rng.random() < spec[9]:
                q = min(b.cantidad, max(50, round(b.cantidad * rng.uniform(0.02, 0.07) / 50) * 50))
                mermas.append((d, k, q, "descomposicion", round(b.sacar(q))))
            if d not in CERRADO and b.cantidad and rng.random() < 0.006:
                bruto = rng.choice((1000, 1000, 2000)) if spec[1] == "u" else rng.choice((50, 100, 200, 300))
                q = min(b.cantidad, bruto)
                mermas.append((d, k, q, "dano_operativo", round(b.sacar(q))))
            stock.append((d, ID_INSUMO[k], milesimas(b.cantidad), round(b.valor)))

    # 3) Archivos.
    filas = []
    for d in rango(INICIO, FIN_CALENDARIO):
        filas.append((d, DIAS[d.weekday()], str(d.weekday() >= 5).lower(), str(d in FERIADOS).lower(),
                      FERIADOS.get(d, ""), str(es_quincena(d)).lower(), d.month, d.year))
    escribir("dim_fecha", ["fecha", "dia_semana", "es_fin_de_semana", "es_feriado", "nombre_feriado",
                           "es_quincena", "mes", "anio"], filas)
    escribir("dim_producto", ["producto_id", "nombre", "categoria", "precio_venta", "activo"],
             [(p[0], p[1], p[2], p[3], "true") for p in PRODUCTOS])
    escribir("dim_insumo", ["insumo_id", "nombre", "unidad_medida", "costo_unitario", "stock_minimo",
                            "vida_util_dias", "es_perecible", "es_critico"],
             [(ID_INSUMO[k], s[0], s[1], ultimo_costo[k], milesimas(stock_minimo[k]), s[3],
               str(s[4]).lower(), str(s[5]).lower()) for k, s in INSUMOS.items()])
    escribir("receta_insumo", ["producto_id", "insumo_id", "cantidad_por_unidad"],
             [(pid, ID_INSUMO[k], milesimas(q)) for pid, r in RECETAS.items() for k, q in r.items()])
    escribir("fact_venta", ["venta_id", "ticket", "fecha", "fecha_hora", "total_venta", "metodo_pago"], ventas)
    escribir("fact_venta_detalle", ["venta_id", "producto_id", "cantidad", "precio_unitario", "subtotal"], detalle)
    escribir("fact_compra", ["fecha", "insumo_id", "cantidad", "costo_unitario", "costo_total"], compras)
    escribir("fact_merma", ["fecha", "insumo_id", "cantidad", "motivo", "costo_total"],
             sorted(((d, ID_INSUMO[k], milesimas(q), m, c) for d, k, q, m, c in mermas),
                    key=lambda r: (r[0], r[1], r[3])))
    escribir("fact_stock_diario", ["fecha", "insumo_id", "cantidad_disponible", "valor_stock"], stock)
    print(f"Tickets: {venta_id:,} | unidades no vendidas por falta de insumo: {lineas_perdidas:,} "
          f"| tickets perdidos: {tickets_perdidos:,}")


if __name__ == "__main__":
    main()
