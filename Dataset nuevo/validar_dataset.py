"""Comprueba, leyendo solo los CSV, las reglas de cada tabla y muestra indicadores de realismo."""
import csv
from collections import Counter, defaultdict
from datetime import date, timedelta
from decimal import Decimal as D
from pathlib import Path

CARPETA = Path(__file__).parent / "dataset"
errores = Counter()


def leer(nombre):
    with open(CARPETA / f"{nombre}.csv", encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def regla(nombre, ok):
    if not ok:
        errores[nombre] += 1


fechas = leer("dim_fecha")
productos = leer("dim_producto")
insumos = leer("dim_insumo")
recetas = leer("receta_insumo")
ventas = leer("fact_venta")
detalle = leer("fact_venta_detalle")
compras = leer("fact_compra")
mermas = leer("fact_merma")
stock = leer("fact_stock_diario")

dias = [date.fromisoformat(f["fecha"]) for f in fechas]
regla("dim_fecha: días seguidos", all(b - a == timedelta(days=1) for a, b in zip(dias, dias[1:])))
for i in insumos:
    regla("dim_insumo: unidad válida", i["unidad_medida"] in ("kg", "L", "u"))

ids_p = {p["producto_id"] for p in productos}
ids_i = {i["insumo_id"] for i in insumos}
receta = defaultdict(dict)
for r in recetas:
    regla("receta: claves válidas", r["producto_id"] in ids_p and r["insumo_id"] in ids_i)
    receta[r["producto_id"]][r["insumo_id"]] = D(r["cantidad_por_unidad"])
regla("receta: todos los productos", set(receta) == ids_p)

suma = Counter()
fecha_venta = {}
for v in ventas:
    fecha_venta[v["venta_id"]] = v["fecha"]
    regla("venta: fecha_hora coincide con fecha", v["fecha_hora"].startswith(v["fecha"]))
consumo = defaultdict(D)
unidades = Counter()
for l in detalle:
    regla("detalle: subtotal", int(l["cantidad"]) * int(l["precio_unitario"]) == int(l["subtotal"]))
    suma[l["venta_id"]] += int(l["subtotal"])
    unidades[l["producto_id"]] += int(l["cantidad"])
    for ins, q in receta[l["producto_id"]].items():
        consumo[(fecha_venta[l["venta_id"]], ins)] += q * int(l["cantidad"])
for v in ventas:
    regla("venta: total = suma de líneas", int(v["total_venta"]) == suma[v["venta_id"]])

entra = defaultdict(D)
for c in compras:
    regla("compra: costo_total", D(c["cantidad"]) * D(c["costo_unitario"]) == D(c["costo_total"]))
    entra[(c["fecha"], c["insumo_id"])] += D(c["cantidad"])
sale = defaultdict(D)
for m in mermas:
    regla("merma: motivo", m["motivo"] in ("caducidad", "descomposicion", "dano_operativo"))
    sale[(m["fecha"], m["insumo_id"])] += D(m["cantidad"])

anterior = defaultdict(D)
for s in sorted(stock, key=lambda r: r["fecha"]):
    k = (s["fecha"], s["insumo_id"])
    hoy = D(s["cantidad_disponible"])
    regla("stock: nunca negativo", hoy >= 0)
    regla("stock: balance diario", hoy == anterior[s["insumo_id"]] + entra[k] - consumo[k] - sale[k])
    regla("merma/consumo: no supera lo disponible", consumo[k] + sale[k] <= anterior[s["insumo_id"]] + entra[k])
    anterior[s["insumo_id"]] = hoy

print("Reglas:", "TODAS CORRECTAS" if not errores else dict(errores))

ingreso = sum(int(v["total_venta"]) for v in ventas)
gasto = sum(D(c["costo_total"]) for c in compras)
perdida = sum(D(m["costo_total"]) for m in mermas)
por_dia = Counter(v["fecha"] for v in ventas)
print(f"Filas: fecha {len(fechas)}, venta {len(ventas)}, detalle {len(detalle)}, compra {len(compras)}, "
      f"merma {len(mermas)}, stock {len(stock)}")
print(f"Días con venta: {len(por_dia)} | tickets/día: {len(ventas) / len(por_dia):.0f} "
      f"(mín {min(por_dia.values())}, máx {max(por_dia.values())})")
print(f"Ticket promedio: ${ingreso / len(ventas):,.0f} | venta mensual media: ${ingreso / 24:,.0f}")
print(f"Compras/ventas: {gasto / ingreso:.1%} | merma/compras: {perdida / gasto:.1%}")

mes = Counter()
for v in ventas:
    mes[v["fecha"][:7]] += int(v["total_venta"])
print("Venta por mes (MM$):", {k: round(x / 1e6, 1) for k, x in sorted(mes.items())})
semana = Counter()
ndia = Counter()
for f, n in por_dia.items():
    wd = date.fromisoformat(f).weekday()
    semana[wd] += n
    ndia[wd] += 1
print("Tickets por día L-D:", [round(semana[i] / ndia[i]) for i in range(7)])
nombres = {p["producto_id"]: p["nombre"] for p in productos}
print("Top 5:", [(nombres[p], n) for p, n in unidades.most_common(5)])
print("Merma por motivo:", Counter(m["motivo"] for m in mermas))
merma_ins = defaultdict(D)
compra_ins = defaultdict(D)
for m in mermas:
    merma_ins[m["insumo_id"]] += D(m["cantidad"])
for c in compras:
    compra_ins[c["insumo_id"]] += D(c["cantidad"])
print("Merma % por insumo:", {i["nombre"]: f"{merma_ins[i['insumo_id']] / compra_ins[i['insumo_id']]:.1%}" for i in insumos})
