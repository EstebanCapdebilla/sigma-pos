"""Extiende el historial simulado ("Dataset Nuevo") hasta una fecha, por defecto hoy.

Continúa la simulación de Dataset Nuevo/generar_dataset.py con sus mismas reglas (demanda por día
de la semana, mes y feriados; precios; compras del dueño; vencimientos y mermas), partiendo del
stock al cierre del último día simulado. No se puede simplemente volver a correr el generador con
otra fecha final: su azar depende de todo el período y cambiaría los dos años ya cargados.

Antes de agregar los días nuevos, borra lo que llegó de Odoo después del último día simulado y que
mezclaría pruebas con el historial (issue #4): las ventas de prueba, su consumo y las fotos de stock
armadas con ellas. No toca la configuración del panel (insumos, horario, días cerrados) ni las
recepciones y desechos que vinieron de Odoo.

Uso (desde la raíz del proyecto; trabaja sobre la base analítica de .env, WAREHOUSE_DB):
    venv\\Scripts\\python.exe scripts\\extender_dataset.py                    (simulación: no guarda nada)
    venv\\Scripts\\python.exe scripts\\extender_dataset.py --aplicar          (guarda los días nuevos)
    venv\\Scripts\\python.exe scripts\\extender_dataset.py --hasta 2026-12-01 (otra fecha final)
    venv\\Scripts\\python.exe scripts\\extender_dataset.py --stock-odoo       (muestra el ajuste de Odoo)
    venv\\Scripts\\python.exe scripts\\extender_dataset.py --stock-odoo --aplicar
        Deja el stock de Odoo igual al cierre simulado del último día de la base, para que las ventas
        reales que se hagan después partan desde ahí. Es un ajuste de inventario por insumo.
"""
import importlib.util
import math
import os
import sys
import xmlrpc.client
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal

import django
import pandas as pd

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RAIZ)
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'core.settings')
django.setup()

from django.conf import settings  # noqa: E402
from django.db import connection, transaction  # noqa: E402
from django.db.models import Max, Sum  # noqa: E402
from django.utils import timezone  # noqa: E402

from calendario import fila_fecha  # noqa: E402
from dashboard.models import (  # noqa: E402
    DimFecha,
    DimInsumo,
    FactCompra,
    FactConsumoInsumo,
    FactMerma,
    FactStockDiario,
    FactVenta,
    FactVentaDetalle,
    RecetaInsumo,
)

DATASET = os.path.join(RAIZ, 'Dataset nuevo')
SEMILLA = 20261201  # otra semilla que la del generador: los días nuevos no repiten los del inicio


def cargar_generador():
    """Importa Dataset Nuevo/generar_dataset.py (sin ejecutarlo) para usar sus reglas."""
    spec = importlib.util.spec_from_file_location('generador_dataset_nuevo', os.path.join(DATASET, 'generar_dataset.py'))
    gen = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(gen)
    gen.rng.seed(SEMILLA)
    return gen


def numero(codigo):
    return int(codigo[4:])  # PLT-001 / INS-001 → 1


def mil(valor):
    """Cantidad en milésimas (1 kg = 1000), como trabaja el generador."""
    return int(round(float(valor) * 1000))


def dec(milesimas):
    return Decimal(milesimas) / 1000


def leer_parametro(nombre):
    if nombre in sys.argv:
        i = sys.argv.index(nombre)
        if i + 1 < len(sys.argv):
            return sys.argv[i + 1]
    return None


# ---------------------------------------------------------------------------
# Simulación de los días nuevos
# ---------------------------------------------------------------------------

def simular(gen, desde, hasta):
    """Devuelve ventas, detalle, compras, mermas y stock al cierre de cada día, como el generador."""
    claves = {numero(gen.ID_INSUMO[k]): k for k in gen.INSUMOS}

    # Estado inicial: stock al cierre del último día simulado (del CSV del generador, exacto)
    cierre = pd.read_csv(os.path.join(DATASET, 'dataset', 'fact_stock_diario.csv'))
    cierre = cierre[cierre['fecha'] == (desde - timedelta(days=1)).isoformat()]
    if cierre.empty:
        raise SystemExit(f'El CSV no tiene el cierre del {desde - timedelta(days=1)}: no se puede continuar.')
    bodega = {k: gen.Bodega() for k in gen.INSUMOS}
    for r in cierre.itertuples():
        k = claves[numero(r.insumo_id)]
        q = mil(r.cantidad_disponible)
        if q > 0:
            spec = gen.INSUMOS[k]
            costo = round(float(r.valor_stock) * 1000 / q) if q else spec[2]
            # Un solo lote, comprado el último día simulado: vence según su vida útil
            bodega[k].lotes.append([desde - timedelta(days=1) + timedelta(days=spec[3]), q, costo])

    # Stock mínimo del generador (no el del panel: así la simulación sigue con las mismas reglas)
    minimos = pd.read_csv(os.path.join(DATASET, 'dataset', 'dim_insumo.csv'))
    stock_minimo = {claves[numero(r.insumo_id)]: mil(r.stock_minimo) for r in minimos.itertuples()}
    envase = {k: gen.INSUMOS[k][6] for k in gen.INSUMOS}

    # Lo que el dueño mira para comprar: consumo de las últimas semanas (base analítica)
    teorico = defaultdict(lambda: defaultdict(int))
    for f in (FactConsumoInsumo.objects.filter(fecha__gte=desde - timedelta(days=35), fecha__lt=desde, origen='receta')
              .values('fecha', 'insumo_id').annotate(total=Sum('cantidad_consumida'))):
        if f['insumo_id'] in claves:
            teorico[claves[f['insumo_id']]][f['fecha']] += mil(f['total'])
    promedio = {k: (sum(teorico[k].values()) / max(1, len(teorico[k]))) for k in gen.INSUMOS}

    # 1) Demanda de cada día nuevo (misma fórmula del generador)
    demanda, ruido = {}, 0.0
    for d in gen.rango(desde, hasta):
        ruido = 0.6 * ruido + gen.rng.gauss(0, 0.07)
        if d in gen.CERRADO:
            demanda[d] = []
            continue
        lluvia = 0.85 if d.month in (5, 6, 7, 8) and gen.rng.random() < 0.18 else 1.0
        media = gen.TICKETS_BASE * gen.factor_demanda(d) * lluvia * math.exp(ruido)
        n = max(5, round(gen.rng.gauss(media, math.sqrt(media))))
        demanda[d] = [(t, gen.armar_ticket(d, t)) for t in sorted(gen.hora_ticket(d) for _ in range(n))]
        for _, lineas in demanda[d]:
            for pid, cant in lineas.items():
                for clave, q in gen.RECETAS[pid].items():
                    teorico[clave][d] += q * cant

    def pronostico(clave, dia, hoy):
        if dia in gen.CERRADO:
            return 0
        previos, x = [], dia - timedelta(days=7)
        while x >= desde - timedelta(days=35) and len(previos) < 4:
            if x < hoy and x not in gen.FERIADOS:
                previos.append(teorico[clave][x])
            x -= timedelta(days=7)
        if not previos:
            return promedio[clave]
        est = sum(previos) / len(previos)
        if dia in gen.FERIADOS:
            est *= 0.85
        elif dia + timedelta(days=1) in gen.FERIADOS:
            est *= 1.10
        return est

    def proximo_reparto(clave, d):
        reparto = gen.INSUMOS[clave][7]
        x = d + timedelta(days=1)
        while not (x.weekday() in reparto and x not in gen.CERRADO and (reparto == gen.TODOS or x not in gen.FERIADOS)):
            x += timedelta(days=1)
        return x

    # 2) Operación diaria: vence → llega compra → se vende → se pierde → se cierra stock
    ventas, compras, mermas, cierres = [], [], [], {}
    for d in gen.rango(desde, hasta):
        for k, spec in gen.INSUMOS.items():
            b = bodega[k]
            if spec[4]:
                while b.lotes and b.lotes[0][0] <= d:
                    lote = b.lotes.popleft()
                    mermas.append((d, k, lote[1], 'caducidad', round(lote[1] * lote[2] / 1000)))
            if d.weekday() in spec[7] and d not in gen.CERRADO and (spec[7] == gen.TODOS or d not in gen.FERIADOS):
                dias_cubrir = (proximo_reparto(k, d) - d).days
                if spec[4]:
                    dias_cubrir = min(dias_cubrir, spec[3])
                necesidad = sum(pronostico(k, d + timedelta(days=i), d) for i in range(dias_cubrir))
                falta = necesidad * 1.12 + stock_minimo[k] - b.cantidad
                if falta > 0:
                    q = math.ceil(falta / envase[k]) * envase[k]
                    costo = gen.costo_en(k, d)
                    b.lotes.append([d + timedelta(days=spec[3]), q, costo])
                    compras.append((d, k, q, costo, q * costo // 1000))

        for instante, lineas in demanda[d]:
            vendidas = []
            for pid in sorted(lineas):
                cant = 0
                for _ in range(lineas[pid]):
                    receta = gen.RECETAS[pid]
                    if all(bodega[k].cantidad >= q for k, q in receta.items()):
                        for k, q in receta.items():
                            bodega[k].sacar(q)
                        cant += 1
                if cant:
                    vendidas.append((pid, cant, gen.precio_en(pid, d)))
            if not vendidas:
                continue
            pago = gen.rng.choices(['efectivo', 'debito', 'credito', 'transferencia'], [17, 50, 18, 15])[0]
            ventas.append((d, instante, pago, vendidas))

        for k, spec in gen.INSUMOS.items():
            b = bodega[k]
            if spec[9] and b.cantidad and gen.rng.random() < spec[9]:
                q = min(b.cantidad, max(50, round(b.cantidad * gen.rng.uniform(0.02, 0.07) / 50) * 50))
                mermas.append((d, k, q, 'descomposicion', round(b.sacar(q))))
            if d not in gen.CERRADO and b.cantidad and gen.rng.random() < 0.006:
                bruto = gen.rng.choice((1000, 1000, 2000)) if spec[1] == 'u' else gen.rng.choice((50, 100, 200, 300))
                q = min(b.cantidad, bruto)
                mermas.append((d, k, q, 'dano_operativo', round(b.sacar(q))))
            cierres[(d, k)] = (b.cantidad, round(b.valor))
    return ventas, compras, mermas, cierres


# ---------------------------------------------------------------------------
# Guardado en la base analítica
# ---------------------------------------------------------------------------

def guardar(gen, desde, hasta, ventas, compras, mermas, cierres):
    claves = {k: numero(gen.ID_INSUMO[k]) for k in gen.INSUMOS}
    insumos = {i.insumo_id: i for i in DimInsumo.objects.all()}

    # Lo que se reemplaza: ventas de Odoo desde el primer día nuevo (pruebas), consumo y fotos de esos días
    pruebas = FactVenta.objects.filter(fecha__gte=desde).exclude(odoo_order_id=None)
    n_pruebas = pruebas.count()
    pruebas.delete()  # el detalle se borra en cascada
    FactConsumoInsumo.objects.filter(fecha__gte=desde).delete()
    FactStockDiario.objects.filter(fecha__gt=desde - timedelta(days=1)).delete()

    existentes = set(DimFecha.objects.filter(fecha__gte=desde, fecha__lte=hasta).values_list('fecha', flat=True))
    DimFecha.objects.bulk_create([DimFecha(**fila_fecha(d)) for d in gen.rango(desde, hasta) if d not in existentes])

    venta_id = (FactVenta.objects.aggregate(m=Max('venta_id'))['m'] or 0)
    filas_venta, filas_detalle = [], []
    for d, instante, pago, vendidas in ventas:
        venta_id += 1
        filas_venta.append(FactVenta(venta_id=venta_id, ticket=f'T-{venta_id:06d}', fecha_id=d,
                                     fecha_hora=timezone.make_aware(instante), metodo_pago=pago,
                                     total_venta=sum(c * p for _, c, p in vendidas)))
        filas_detalle.extend(FactVentaDetalle(venta_id=venta_id, producto_id=numero(pid), cantidad=c,
                                              precio_unitario=p, subtotal=c * p) for pid, c, p in vendidas)
    FactVenta.objects.bulk_create(filas_venta, batch_size=2000)
    FactVentaDetalle.objects.bulk_create(filas_detalle, batch_size=2000)

    # Consumo = unidades vendidas × receta de la base (igual que el ETL)
    receta = defaultdict(list)
    for r in RecetaInsumo.objects.all():
        receta[r.producto_id].append((r.insumo_id, r.cantidad_por_unidad))
    consumo = defaultdict(Decimal)
    for det in filas_detalle:
        fecha = filas_venta[det.venta_id - filas_venta[0].venta_id].fecha_id
        for insumo_id, por_unidad in receta[det.producto_id]:
            consumo[(fecha, insumo_id)] += Decimal(det.cantidad) * por_unidad
    FactConsumoInsumo.objects.bulk_create([FactConsumoInsumo(fecha_id=f, insumo_id=i, cantidad_consumida=round(c, 3), origen='receta')
                                           for (f, i), c in consumo.items()], batch_size=2000)

    FactCompra.objects.bulk_create([FactCompra(fecha_id=d, insumo_id=claves[k], cantidad=dec(q), costo_unitario=costo,
                                               costo_total=total) for d, k, q, costo, total in compras])
    FactMerma.objects.bulk_create([FactMerma(fecha_id=d, insumo_id=claves[k], cantidad=dec(q), motivo=m, costo_total=c)
                                   for d, k, q, m, c in mermas])

    # Foto de las 04:00 = cierre del día anterior (el primer día nuevo parte del cierre del CSV)
    fotos, anterior = [], {}
    cierre_csv = pd.read_csv(os.path.join(DATASET, 'dataset', 'fact_stock_diario.csv'))
    for r in cierre_csv[cierre_csv['fecha'] == (desde - timedelta(days=1)).isoformat()].itertuples():
        anterior[numero(r.insumo_id)] = (mil(r.cantidad_disponible), int(r.valor_stock))
    for d in gen.rango(desde, hasta):
        for k in gen.INSUMOS:
            iid = claves[k]
            if iid in insumos:
                q, valor = anterior.get(iid, (0, 0))
                fotos.append(FactStockDiario(fecha_id=d, insumo_id=iid, cantidad_disponible=dec(q), valor_stock=valor))
        anterior = {claves[k]: cierres[(d, k)] for k in gen.INSUMOS}
    FactStockDiario.objects.bulk_create(fotos, batch_size=2000)

    # Que los autoincrementales sigan desde el máximo cargado (para el ETL)
    with connection.cursor() as c:
        for modelo in (FactVenta, FactVentaDetalle, FactConsumoInsumo, FactCompra, FactMerma, FactStockDiario):
            tabla, col = modelo._meta.db_table, modelo._meta.pk.column
            c.execute(f"SELECT setval(pg_get_serial_sequence('{tabla}', '{col}'), "
                      f"COALESCE((SELECT MAX({col}) FROM {tabla}), 0) + 1, false)")
    return n_pruebas, len(filas_venta), len(filas_detalle), len(consumo)


def resumen(gen, ventas, compras, mermas, cierres, hasta):
    por_dia = defaultdict(int)
    for d, *_ in ventas:
        por_dia[d] += 1
    print('Tickets por día:')
    semana = []
    for d in sorted(por_dia):
        semana.append(f'{d:%d-%m} {gen.DIAS[d.weekday()][:3]} {por_dia[d]:>3}')
        if d.weekday() == 6:
            print('  ' + ' | '.join(semana))
            semana = []
    if semana:
        print('  ' + ' | '.join(semana))
    cerrados = [d for d in gen.rango(min(por_dia), hasta) if d not in por_dia]
    if cerrados:
        print('Días sin ventas (cerrado): ' + ', '.join(f'{d:%d-%m}' for d in cerrados))
    total = sum(sum(c * p for _, c, p in v) for *_, v in ventas)
    print(f'Total: {len(ventas):,} tickets, ${total:,.0f} | compras: {len(compras)} | mermas: {len(mermas)}')
    print(f'Stock al cierre del {hasta:%d-%m} (algunos insumos):')
    for k in ('pan_completo', 'pan_hamb', 'pan_frica', 'churrasca', 'vienesa', 'hamb', 'papa', 'aceite'):
        spec = gen.INSUMOS[k]
        print(f'  {spec[0]:<30} {cierres[(hasta, k)][0] / 1000:>8.3f} {spec[1]}')


# ---------------------------------------------------------------------------
# Stock de Odoo igual al cierre simulado
# ---------------------------------------------------------------------------

def cierre_en_base(fecha):
    """Stock al final del día según la base: foto de las 04:00 + compras − consumo − mermas."""
    stock = {s['insumo_id']: s['cantidad_disponible'] for s in FactStockDiario.objects.filter(fecha=fecha).values()}
    for modelo, campo, signo in ((FactCompra, 'cantidad', 1), (FactConsumoInsumo, 'cantidad_consumida', -1),
                                 (FactMerma, 'cantidad', -1)):
        for f in modelo.objects.filter(fecha=fecha).values('insumo_id').annotate(total=Sum(campo)):
            stock[f['insumo_id']] = stock.get(f['insumo_id'], 0) + signo * f['total']
    return {k: max(Decimal(0), v) for k, v in stock.items()}


def stock_odoo(aplicar):
    fecha = FactStockDiario.objects.aggregate(f=Max('fecha'))['f']
    objetivo = cierre_en_base(fecha)
    url, db = os.environ.get('ODOO_URL', 'http://127.0.0.1:8019'), os.environ.get('ODOO_DB', 'proyectoDB')
    usuario, clave = os.environ['ODOO_USER'], os.environ['ODOO_PASSWORD']
    uid = xmlrpc.client.ServerProxy(f'{url}/xmlrpc/2/common').authenticate(db, usuario, clave, {})
    obj = xmlrpc.client.ServerProxy(f'{url}/xmlrpc/2/object', allow_none=True)

    def odoo(modelo, metodo, *args, **kw):
        return obj.execute_kw(db, uid, clave, modelo, metodo, list(args), kw)

    bodega = odoo('stock.warehouse', 'search_read', [], fields=['lot_stock_id'], limit=1)[0]
    ubicacion = bodega['lot_stock_id'][0]
    actual = defaultdict(float)
    for q in odoo('stock.quant', 'search_read', [['location_id', '=', ubicacion]], fields=['product_id', 'quantity']):
        actual[q['product_id'][0]] += q['quantity']

    print(f'Stock de Odoo → cierre simulado del {fecha:%d-%m-%Y} (base {settings.DATABASES["default"]["NAME"]}):')
    cambios = []
    for insumo in DimInsumo.objects.exclude(odoo_product_id=None).order_by('nombre'):
        nuevo = float(objetivo.get(insumo.insumo_id, 0))
        antes = actual.get(insumo.odoo_product_id, 0.0)
        print(f'  {insumo.nombre:<32} {antes:>9.3f} → {nuevo:>9.3f} {insumo.unidad_medida}')
        if abs(nuevo - antes) > 0.0005:
            cambios.append((insumo.odoo_product_id, nuevo))
    if not aplicar:
        print(f'\nSimulación: {len(cambios)} ajustes pendientes. Vuelve a ejecutar con --stock-odoo --aplicar.')
        return 0
    modo = {'inventory_mode': True}
    for producto, cantidad in cambios:
        quant = odoo('stock.quant', 'search', [['product_id', '=', producto], ['location_id', '=', ubicacion]], limit=1)
        if quant:
            odoo('stock.quant', 'write', quant, {'inventory_quantity': cantidad}, context=modo)
        else:
            quant = [odoo('stock.quant', 'create', {'product_id': producto, 'location_id': ubicacion,
                                                    'inventory_quantity': cantidad}, context=modo)]
        try:
            odoo('stock.quant', 'action_apply_inventory', quant, context=modo)
        except xmlrpc.client.Fault as e:  # el método no devuelve nada y XML-RPC lo reporta como error
            if 'marshal' not in str(e):
                raise
    print(f'\nListo: {len(cambios)} ajustes de inventario aplicados en Odoo.')
    return 0


def main():
    aplicar = '--aplicar' in sys.argv
    if '--stock-odoo' in sys.argv:
        return stock_odoo(aplicar)

    gen = cargar_generador()
    ultimo = FactVenta.objects.filter(odoo_order_id=None).aggregate(f=Max('fecha'))['f']
    desde = ultimo + timedelta(days=1)
    hasta = date.fromisoformat(leer_parametro('--hasta')) if leer_parametro('--hasta') else timezone.localdate()
    if hasta < desde:
        print(f'La base ya tiene historial simulado hasta el {ultimo}. No hay días que agregar.')
        return 0
    print(f'Base analítica: {settings.DATABASES["default"]["NAME"]} | último día simulado: {ultimo} | '
          f'se agregan del {desde} al {hasta} ({(hasta - desde).days + 1} días).')

    ventas, compras, mermas, cierres = simular(gen, desde, hasta)
    resumen(gen, ventas, compras, mermas, cierres, hasta)
    with transaction.atomic():
        n_pruebas, n_ventas, n_lineas, n_consumo = guardar(gen, desde, hasta, ventas, compras, mermas, cierres)
        print(f'Ventas de prueba de Odoo quitadas: {n_pruebas} | tickets nuevos: {n_ventas:,} '
              f'({n_lineas:,} líneas) | filas de consumo: {n_consumo}')
        if not aplicar:
            transaction.set_rollback(True)
            print('\nSimulación: no se guardó nada. Vuelve a ejecutar con --aplicar para guardar.')
            return 0
    print('\nGuardado. Después: --stock-odoo para dejar Odoo con el mismo stock, y luego el pipeline.')
    return 0


if __name__ == '__main__':
    sys.exit(main())
