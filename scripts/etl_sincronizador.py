"""ETL de SIGMA (versión final): Odoo -> base analítica.

Incluye el cambio C-04: el motivo de la merma se lee de los "Motivos de desecho" de Odoo
(Vencido, Descompuesto, Daño) además del campo "Documento origen".
Las credenciales se leen del archivo .env (ver .env.ejemplo); ya no están en el código.

Los 3 problemas que impedían ejecutarlo quedaron cubiertos:
  1. Insumos y platos sin odoo_product_id: se enlazan por código (PLT-xxx / INS-xxx) antes de
     crear nada, así no se duplican (vincular_por_codigo).
  2. Unidad del desecho: la cantidad se convierte a la unidad del insumo (500 g -> 0,5 kg).
  3. Foto de stock de las 04:00: se reconstruye desde el stock actual deshaciendo los movimientos
     de cada día, así no importa a qué hora se ejecute (foto_stock).
Aun así, NO se ha ejecutado contra la base real: pruébalo primero con --simular, que solo lee
Odoo e informa lo que cargaría, sin escribir nada.

Cada ejecución:
  1. Sincroniza productos del POS (dim_producto) e insumos (dim_insumo).
  2. Sincroniza recetas desde las listas de materiales de Odoo (receta_insumo).
  3. Carga los tickets nuevos del POS (fact_venta, fact_venta_detalle).
  4. Recalcula el consumo de insumos por receta de los días con ventas nuevas.
  5. Carga mermas (stock.scrap), recepciones de proveedores (fact_compra) y la foto de stock.
Todo queda registrado en etl_ejecucion. Puede correrse varias veces: nada se duplica.

Los productos e insumos de Odoo se enlazan con la base analítica por su código interno
(PLT-001 = producto 1, INS-001 = insumo 1); ver alinear_odoo_dataset.py.

Uso (desde la raíz del proyecto):
    venv\\Scripts\\python.exe scripts\\etl_sincronizador.py --simular   (prueba: lee Odoo y no guarda nada)
    venv\\Scripts\\python.exe scripts\\etl_sincronizador.py              (carga los datos)
"""
import os
import sys
import traceback
import xmlrpc.client
from collections import defaultdict
from datetime import datetime, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

import django

# Este archivo está en scripts/; se agrega la raíz del proyecto para encontrar core/ y dashboard/
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'core.settings')
django.setup()

from django.db import transaction
from django.db.models import Max, Sum
from django.utils import timezone

from calendario import fila_fecha
from dashboard.models import (
    DimFecha,
    DimInsumo,
    DimProducto,
    EtlEjecucion,
    FactCompra,
    FactConsumoInsumo,
    FactMerma,
    FactStockDiario,
    FactVenta,
    FactVentaDetalle,
    RecetaInsumo,
)

# Credenciales de Odoo: vienen del archivo .env (core/settings.py lo carga en django.setup())
from core.entorno import texto

URL = texto('ODOO_URL', 'http://127.0.0.1:8019')
DB = texto('ODOO_DB', 'proyectoDB')
USER = texto('ODOO_USER')
PASSWORD = texto('ODOO_PASSWORD')

ZONA_LOCAL = ZoneInfo('America/Santiago')
ESTADOS_VENTA = ['paid', 'done', 'invoiced']
UNIDADES = {'Units': 'u', 'Unidades': 'u', 'kg': 'kg', 'g': 'g', 'L': 'L', 'Liters': 'L', 'Litros': 'L'}
# Las órdenes anteriores se hicieron con las recetas antiguas, antes de alinear Odoo con el dataset
PRIMERA_ORDEN = int(os.environ.get('ODOO_PRIMERA_ORDEN', 9))
METODOS_PAGO = {'Efectivo': 'efectivo', 'Tarjeta': 'tarjeta'}


class Odoo:
    def __init__(self):
        comun = xmlrpc.client.ServerProxy(f'{URL}/xmlrpc/2/common')
        self.uid = comun.authenticate(DB, USER, PASSWORD, {})
        if not self.uid:
            raise RuntimeError('Error de autenticación con Odoo.')
        self.objetos = xmlrpc.client.ServerProxy(f'{URL}/xmlrpc/2/object', allow_none=True)

    def leer(self, modelo, dominio, campos):
        return self.objetos.execute_kw(DB, self.uid, PASSWORD, modelo, 'search_read', [dominio], {'fields': campos})


def a_hora_chile(texto_utc):
    """Odoo guarda las fechas en UTC como texto; se convierten a hora de Chile."""
    return datetime.strptime(texto_utc, '%Y-%m-%d %H:%M:%S').replace(tzinfo=ZoneInfo('UTC')).astimezone(ZONA_LOCAL)


def convertir_unidad(cantidad, u_origen, u_destino):
    """Convierte entre unidades. En Odoo 19, factor es cuántas unidades de referencia tiene: 1 kg = 1000 g."""
    return cantidad * u_origen['factor'] / u_destino['factor']


def factores_unidad(odoo):
    return {u['id']: u for u in odoo.leer('uom.uom', [], ['id', 'name', 'factor'])}


def asegurar_fechas(fechas):
    """Crea en dim_fecha los días que todavía no existen."""
    existentes = set(DimFecha.objects.filter(fecha__in=fechas).values_list('fecha', flat=True))
    DimFecha.objects.bulk_create([DimFecha(**fila_fecha(f)) for f in set(fechas) - existentes])


def vincular_por_codigo(productos):
    """Enlaza las filas sin ID de Odoo (las del dataset) con el producto de Odoo que tiene su mismo código."""
    for p in productos:
        codigo = p['default_code'] or ''
        if p['active'] and codigo[:4] in ('PLT-', 'INS-') and codigo[4:].isdigit():
            modelo = DimProducto if codigo.startswith('PLT') else DimInsumo
            if not modelo.objects.filter(odoo_product_id=p['id']).exists():
                modelo.objects.filter(pk=int(codigo[4:]), odoo_product_id=None).update(odoo_product_id=p['id'])


# ---------------------------------------------------------------------------
# 1–2. Productos, insumos y recetas
# ---------------------------------------------------------------------------

def sincronizar_maestros(odoo):
    productos = odoo.leer('product.product', [['active', 'in', [True, False]]],
                          ['id', 'name', 'default_code', 'product_tmpl_id', 'is_storable', 'available_in_pos', 'pos_categ_ids',
                           'lst_price', 'standard_price', 'uom_id', 'active', 'taxes_id'])
    vincular_por_codigo(productos)
    tasas = {t['id']: t['amount'] for t in odoo.leer('account.tax', [['amount_type', '=', 'percent']], ['id', 'amount'])}
    categorias_pos = {c['id']: c['name'] for c in odoo.leer('pos.category', [], ['id', 'name'])}
    boms = odoo.leer('mrp.bom', [['active', '=', True]], ['id', 'product_tmpl_id', 'product_id', 'product_qty', 'product_uom_id'])
    lineas_bom = odoo.leer('mrp.bom.line', [['bom_id', 'in', [b['id'] for b in boms]]],
                           ['id', 'bom_id', 'product_id', 'product_qty', 'product_uom_id'])
    minimos = odoo.leer('stock.warehouse.orderpoint', [], ['product_id', 'product_min_qty'])
    uoms = factores_unidad(odoo)

    por_id = {p['id']: p for p in productos}
    plantillas_con_bom = {b['product_tmpl_id'][0] for b in boms}
    componentes = {l['product_id'][0] for l in lineas_bom}
    minimo = {m['product_id'][0]: m['product_min_qty'] for m in minimos}

    # Productos del POS → dim_producto
    for p in productos:
        if p['available_in_pos']:
            # Odoo guarda el precio sin IVA y la base analítica, el precio del menú
            precio = round(p['lst_price'] * (1 + sum(tasas.get(t, 0) for t in p['taxes_id']) / 100))
            DimProducto.objects.update_or_create(odoo_product_id=p['id'], defaults={
                # En Odoo 19 un producto puede tener varias categorías; se usa la primera
                'nombre': p['name'], 'categoria': categorias_pos[p['pos_categ_ids'][0]] if p['pos_categ_ids'] else 'Sin categoría',
                'precio_venta': Decimal(precio), 'activo': p['active']})

    # Componentes de recetas y productos almacenables sin receta → dim_insumo.
    # es_perecible, es_critico y vida_util_dias los define el administrador en la base analítica.
    for p in productos:
        es_insumo = p['active'] and (p['id'] in componentes or (p['is_storable'] and not p['available_in_pos']
                                                                and p['product_tmpl_id'][0] not in plantillas_con_bom))
        if not es_insumo:
            continue
        datos = {'nombre': p['name'], 'unidad_medida': UNIDADES.get(p['uom_id'][1], p['uom_id'][1])[:10],
                 'costo_unitario': Decimal(str(p['standard_price']))}
        if p['id'] in minimo:
            datos['stock_minimo'] = Decimal(str(minimo[p['id']]))
        DimInsumo.objects.update_or_create(odoo_product_id=p['id'], defaults=datos)

    # Recetas: cantidad de insumo (en su unidad) por 1 unidad del plato
    insumos = {i.odoo_product_id: i for i in DimInsumo.objects.exclude(odoo_product_id=None)}
    platos = {p.odoo_product_id: p for p in DimProducto.objects.exclude(odoo_product_id=None)}
    variantes = defaultdict(list)
    for p in productos:
        variantes[p['product_tmpl_id'][0]].append(p['id'])
    lineas_por_bom = defaultdict(list)
    for l in lineas_bom:
        lineas_por_bom[l['bom_id'][0]].append(l)

    recetas = 0
    for b in boms:
        destinos = [b['product_id'][0]] if b['product_id'] else variantes[b['product_tmpl_id'][0]]
        for odoo_plato in destinos:
            plato = platos.get(odoo_plato)
            if plato is None:
                continue
            cantidades, linea_origen = defaultdict(Decimal), {}
            for l in lineas_por_bom[b['id']]:
                insumo = insumos.get(l['product_id'][0])
                if insumo is None:
                    continue
                # Convierte de la unidad de la línea a la unidad del insumo
                u_linea = uoms[l['product_uom_id'][0]]
                u_insumo = uoms[por_id[l['product_id'][0]]['uom_id'][0]]
                cant = convertir_unidad(l['product_qty'], u_linea, u_insumo) / b['product_qty']
                cantidades[insumo.insumo_id] += Decimal(str(round(cant, 4)))
                linea_origen.setdefault(insumo.insumo_id, l['id'])
            with transaction.atomic():
                for insumo_id, cant in cantidades.items():
                    RecetaInsumo.objects.update_or_create(producto=plato, insumo_id=insumo_id, defaults={
                        'cantidad_por_unidad': cant, 'odoo_bom_line_id': linea_origen[insumo_id]})
                # Ingredientes que ya no están en la receta de Odoo
                RecetaInsumo.objects.filter(producto=plato).exclude(insumo_id__in=cantidades.keys()).delete()
            recetas += len(cantidades)
    return recetas


# ---------------------------------------------------------------------------
# 3–4. Ventas y consumo por receta
# ---------------------------------------------------------------------------

def cargar_ventas(odoo):
    cargados = set(FactVenta.objects.exclude(odoo_order_id=None).values_list('odoo_order_id', flat=True))
    ordenes = [o for o in odoo.leer('pos.order', [['state', 'in', ESTADOS_VENTA], ['id', '>=', PRIMERA_ORDEN]],
                                    ['id', 'name', 'date_order', 'amount_total', 'lines', 'payment_ids'])
               if o['id'] not in cargados]
    if not ordenes:
        return 0, set()

    lineas = {l['id']: l for l in odoo.leer('pos.order.line', [['order_id', 'in', [o['id'] for o in ordenes]]],
                                           ['id', 'product_id', 'qty', 'price_unit', 'price_subtotal_incl'])}
    pagos = {p['id']: p for p in odoo.leer('pos.payment', [['pos_order_id', 'in', [o['id'] for o in ordenes]]],
                                          ['id', 'amount', 'payment_method_id'])}
    platos = {p.odoo_product_id: p for p in DimProducto.objects.exclude(odoo_product_id=None)}
    fechas_locales = {o['id']: a_hora_chile(o['date_order']) for o in ordenes}
    asegurar_fechas([f.date() for f in fechas_locales.values()])

    filas = 0
    for o in ordenes:
        detalle = [lineas[i] for i in o['lines'] if i in lineas]
        sin_producto = [l for l in detalle if not l['product_id'] or l['product_id'][0] not in platos]
        for l in sin_producto:  # línea sin producto o con un producto que no es del POS (propina, descuento)
            print(f"  Aviso: {o['name']} tiene una línea sin producto del POS ({l['product_id']}); se omite.")
        pagos_orden = [pagos[i] for i in o['payment_ids'] if i in pagos]
        metodo = max(pagos_orden, key=lambda p: p['amount'])['payment_method_id'][1] if pagos_orden else ''
        fecha_hora = fechas_locales[o['id']]
        with transaction.atomic():  # el ticket se guarda completo o no se guarda
            venta = FactVenta.objects.create(
                odoo_order_id=o['id'], ticket=o['name'], fecha_id=fecha_hora.date(), fecha_hora=fecha_hora,
                total_venta=Decimal(str(o['amount_total'])), metodo_pago=METODOS_PAGO.get(metodo, metodo)[:20])
            FactVentaDetalle.objects.bulk_create([
                # Precio con IVA, igual que el historial: price_unit de Odoo viene sin IVA
                FactVentaDetalle(venta=venta, producto=platos[l['product_id'][0]], cantidad=Decimal(str(l['qty'])),
                                 precio_unitario=round(Decimal(str(l['price_subtotal_incl'])) / Decimal(str(l['qty'] or 1)), 2),
                                 subtotal=Decimal(str(l['price_subtotal_incl'])))
                for l in detalle if l not in sin_producto])
        filas += 1 + len(detalle) - len(sin_producto)
    return filas, {f.date() for f in fechas_locales.values()}


def recalcular_consumo(fechas):
    """Consumo diario por insumo = Σ cantidad vendida × cantidad por receta (origen 'receta')."""
    if not fechas:
        return 0
    receta = defaultdict(list)
    for r in RecetaInsumo.objects.all():
        receta[r.producto_id].append((r.insumo_id, r.cantidad_por_unidad))
    consumo = defaultdict(Decimal)
    for d in FactVentaDetalle.objects.filter(venta__fecha__in=fechas).values('venta__fecha', 'producto_id', 'cantidad'):
        for insumo_id, cant in receta[d['producto_id']]:
            consumo[(d['venta__fecha'], insumo_id)] += d['cantidad'] * cant
    with transaction.atomic():
        FactConsumoInsumo.objects.filter(fecha__in=fechas, origen='receta').delete()
        FactConsumoInsumo.objects.bulk_create([
            FactConsumoInsumo(fecha_id=f, insumo_id=i, cantidad_consumida=round(c, 3), origen='receta')
            for (f, i), c in consumo.items()])
    return len(consumo)


# ---------------------------------------------------------------------------
# 5. Mermas, compras y stock
# ---------------------------------------------------------------------------

def motivo_merma(texto):
    """Clasifica el motivo a partir del texto: nombres de los motivos de desecho + 'Documento origen'."""
    t = (texto or '').lower()
    if 'caduc' in t or 'venc' in t:
        return 'caducidad'
    if 'descomp' in t or 'podr' in t:
        return 'descomposicion'
    return 'dano_operativo'


def a_unidad_del_insumo(odoo, ids_productos):
    """Devuelve una función que pasa una cantidad a la unidad del insumo: 250 g de tomate → 0,25 kg."""
    uoms = factores_unidad(odoo)
    unidad = {p['id']: p['uom_id'][0] for p in odoo.leer('product.product', [['id', 'in', list(ids_productos)], ['active', 'in', [True, False]]], ['id', 'uom_id'])}
    return lambda cantidad, id_uom, id_producto: Decimal(str(round(convertir_unidad(cantidad, uoms[id_uom], uoms[unidad[id_producto]]), 3)))


def cargar_mermas(odoo):
    insumos = {i.odoo_product_id: i for i in DimInsumo.objects.exclude(odoo_product_id=None)}
    cargadas = set(FactMerma.objects.exclude(odoo_scrap_id=None).values_list('odoo_scrap_id', flat=True))
    bajas = [s for s in odoo.leer('stock.scrap', [['state', '=', 'done']],
                                  ['id', 'product_id', 'scrap_qty', 'product_uom_id', 'date_done', 'origin',
                                   'scrap_reason_tag_ids'])
             if s['id'] not in cargadas and s['product_id'][0] in insumos]
    # C-04: nombres de los motivos de desecho elegidos en Odoo (Vencido, Descompuesto, Daño)
    motivos = {m['id']: m['name'] for m in odoo.leer('stock.scrap.reason.tag', [], ['id', 'name'])}
    asegurar_fechas([a_hora_chile(s['date_done']).date() for s in bajas])
    convertir = a_unidad_del_insumo(odoo, insumos)
    filas = []
    for s in bajas:
        insumo = insumos[s['product_id'][0]]
        cant = convertir(s['scrap_qty'], s['product_uom_id'][0], s['product_id'][0])
        filas.append(FactMerma(odoo_scrap_id=s['id'], fecha_id=a_hora_chile(s['date_done']).date(), insumo=insumo, cantidad=cant,
                               motivo=motivo_merma(' '.join([motivos.get(i, '') for i in s['scrap_reason_tag_ids']] + [s['origin'] or ''])),
                               costo_total=round(cant * insumo.costo_unitario, 2)))
    FactMerma.objects.bulk_create(filas)
    return len(bajas)


def cargar_compras(odoo):
    """Recepciones de proveedor: movimientos terminados desde una ubicación de proveedor a bodega."""
    insumos = {i.odoo_product_id: i for i in DimInsumo.objects.exclude(odoo_product_id=None)}
    cargadas = set(FactCompra.objects.exclude(odoo_move_id=None).values_list('odoo_move_id', flat=True))
    movimientos = [m for m in odoo.leer('stock.move', [['state', '=', 'done'], ['location_id.usage', '=', 'supplier'],
                                                       ['location_dest_id.usage', '=', 'internal']],
                                        ['id', 'product_id', 'quantity', 'product_uom', 'price_unit', 'date'])
                   if m['id'] not in cargadas and m['product_id'][0] in insumos]
    asegurar_fechas([a_hora_chile(m['date']).date() for m in movimientos])
    convertir = a_unidad_del_insumo(odoo, insumos)
    filas = []
    for m in movimientos:
        insumo = insumos[m['product_id'][0]]
        precio = Decimal(str(m['price_unit'])) or insumo.costo_unitario
        cant = convertir(m['quantity'], m['product_uom'][0], m['product_id'][0])
        filas.append(FactCompra(odoo_move_id=m['id'], fecha_id=a_hora_chile(m['date']).date(), insumo=insumo,
                                cantidad=cant, costo_unitario=round(precio, 2), costo_total=round(cant * precio, 2)))
    FactCompra.objects.bulk_create(filas)
    return len(filas)


def movimientos_del_dia(modelo, campo, fecha):
    return {f['insumo_id']: f['total'] for f in modelo.objects.filter(fecha=fecha).values('insumo_id').annotate(total=Sum(campo))}


def foto_stock(odoo):
    """Guarda la foto de las 04:00 de cada día que falte, hasta hoy (se recalcula si se corre dos veces el mismo día).

    Odoo solo informa el stock de este momento, y la base guarda el del inicio del día. Por eso, se parte
    del stock actual y se deshacen los movimientos de cada día, desde hoy hacia atrás.
    """
    insumos = {i.odoo_product_id: i for i in DimInsumo.objects.exclude(odoo_product_id=None)}
    total = defaultdict(float)
    for q in odoo.leer('stock.quant', [['location_id.usage', '=', 'internal']], ['product_id', 'quantity']):
        total[q['product_id'][0]] += q['quantity']
    hoy = timezone.now().astimezone(ZONA_LOCAL).date()
    ultima = FactStockDiario.objects.aggregate(f=Max('fecha'))['f'] or hoy
    fechas = [hoy - timedelta(days=n) for n in range(max((hoy - ultima).days, 1))]  # de hoy hacia atrás
    asegurar_fechas(fechas)
    stock = {i.insumo_id: Decimal(str(round(total.get(odoo_id, 0.0), 3))) for odoo_id, i in insumos.items()}
    for fecha in fechas:
        compras = movimientos_del_dia(FactCompra, 'cantidad', fecha)
        consumo = movimientos_del_dia(FactConsumoInsumo, 'cantidad_consumida', fecha)
        mermas = movimientos_del_dia(FactMerma, 'cantidad', fecha)
        for insumo in insumos.values():
            iid = insumo.insumo_id
            stock[iid] += consumo.get(iid, 0) + mermas.get(iid, 0) - compras.get(iid, 0)
            FactStockDiario.objects.update_or_create(fecha_id=fecha, insumo=insumo, defaults={
                'cantidad_disponible': stock[iid], 'valor_stock': round(stock[iid] * insumo.costo_unitario, 2)})
    return len(insumos)


def sincronizar(odoo):
    recetas = sincronizar_maestros(odoo)
    ventas, fechas = cargar_ventas(odoo)
    consumo = recalcular_consumo(fechas)
    mermas = cargar_mermas(odoo)
    compras = cargar_compras(odoo)
    stock = foto_stock(odoo)
    print(f'Productos: {DimProducto.objects.count()} | insumos: {DimInsumo.objects.count()} | líneas de receta: {recetas}')
    print(f'Ventas nuevas (tickets + líneas): {ventas} | consumo recalculado: {consumo} filas | '
          f'mermas: {mermas} | compras: {compras} | stock: {stock} insumos')
    return ventas + consumo + mermas + compras + stock


def simular():
    """Hace todo el proceso dentro de una transacción y al final la deshace: la base queda igual."""
    odoo = Odoo()
    print('Conectado a Odoo. MODO SIMULACIÓN: no se guardará nada.')
    with transaction.atomic():
        sincronizar(odoo)
        transaction.set_rollback(True)
    print('Simulación terminada. La base analítica no cambió.')
    return 0


def main():
    if '--simular' in sys.argv:
        return simular()
    ejecucion = EtlEjecucion.objects.create(inicio=timezone.now())
    try:
        odoo = Odoo()
        print('Conectado a Odoo. Iniciando sincronización...')
        with transaction.atomic():  # si algo falla a mitad de camino, no queda una carga a medias
            ejecucion.registros_cargados = sincronizar(odoo)
        ejecucion.estado = 'OK'
    except Exception:
        ejecucion.estado = 'ERROR'
        ejecucion.mensaje_error = traceback.format_exc()
        print('Error en el ETL; la operación del POS no se ve afectada.\n' + ejecucion.mensaje_error, file=sys.stderr)
    finally:
        ejecucion.fin = timezone.now()
        ejecucion.save()
    print(f'Ejecución {ejecucion.ejecucion_id}: {ejecucion.estado}')
    return 0 if ejecucion.estado == 'OK' else 1


if __name__ == '__main__':
    sys.exit(main())
