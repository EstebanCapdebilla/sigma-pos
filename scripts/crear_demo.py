"""Crea una base SQLite de DEMOSTRACIÓN para revisar el rediseño sin Docker.

Los datos son inventados (no vienen de Odoo) y quedan en demo_rediseno.sqlite3.
No se conecta a PostgreSQL ni a Odoo.

Uso (desde la carpeta del proyecto):
    venv\\Scripts\\python.exe scripts\\crear_demo.py
    venv\\Scripts\\python.exe manage.py runserver 8001 --settings=core.settings_demo

Usuarios de la demo (solo existen en esta base de prueba):
    demo    / demo-sigma-2026   -> Administrador
    cocina  / demo-sigma-2026   -> Encargado
"""
import os
import random
import sys
from datetime import date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from zoneinfo import ZoneInfo

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE))
os.environ['DJANGO_SETTINGS_MODULE'] = 'core.settings_demo'

import django  # noqa: E402

django.setup()

from django.contrib.auth.models import Group, User  # noqa: E402
from django.core.management import call_command  # noqa: E402

from dashboard.models import (BitacoraAccion, DimFecha, DimInsumo, DimProducto, EtlEjecucion, FactCompra,  # noqa: E402
                              FactConsumoInsumo, FactMerma, FactStockDiario, FactVenta, FactVentaDetalle,
                              MetricaModelo, PrediccionDemanda, SugerenciaCompra)

CLAVE = 'demo-sigma-2026'
HOY = date(2026, 11, 3)          # último día con datos
DIAS_VENTAS = 200
DIAS_MERMAS = 365
CL = ZoneInfo('America/Santiago')
FERIADOS = {date(2026, 9, 18): 'Fiestas Patrias', date(2026, 9, 19): 'Glorias del Ejército',
            date(2026, 10, 12): 'Encuentro de Dos Mundos', date(2026, 10, 31): 'Iglesias Evangélicas',
            date(2026, 8, 15): 'Asunción de la Virgen', date(2026, 6, 21): 'Pueblos Indígenas'}
random.seed(42)

db = BASE / 'demo_rediseno.sqlite3'
if db.exists():
    db.unlink()
call_command('migrate', verbosity=0)

# ---------- Fechas ----------
inicio = HOY - timedelta(days=DIAS_MERMAS + 40)
fechas = []
d = inicio
while d <= HOY:
    ultimo = (d.replace(day=28) + timedelta(days=4)).replace(day=1) - timedelta(days=1)
    fechas.append(DimFecha(fecha=d, dia_semana=d.isoweekday(), es_fin_de_semana=d.isoweekday() > 5,
                           es_feriado=d in FERIADOS, nombre_feriado=FERIADOS.get(d, ''),
                           es_quincena=d.day in (15, ultimo.day), mes=d.month, anio=d.year))
    d += timedelta(days=1)
DimFecha.objects.bulk_create(fechas)

# ---------- Productos ----------
productos = [DimProducto.objects.create(nombre=n, categoria=c, precio_venta=Decimal(p)) for n, c, p in [
    ('Completo italiano', 'completo', 3500), ('Completo dinámico', 'completo', 3800),
    ('Churrasco italiano', 'churrasco', 6500), ('Churrasco luco', 'churrasco', 6200),
    ('Churrasca palta', 'churrasca', 5200), ('Hamburguesa clásica', 'hamburguesa', 5900),
    ('Hamburguesa doble', 'hamburguesa', 7500), ('Papas fritas', 'papas', 2500),
    ('Papas grandes', 'papas', 3500), ('Bebida lata', 'bebida', 1500)]]
pesos_prod = [16, 9, 10, 6, 7, 11, 5, 14, 6, 18]

# ---------- Insumos: (nombre, unidad, costo, mínimo, vida, perecible, crítico, consumo diario base) ----------
DATOS_INSUMOS = [
    ('Pan de completo', 'u', 180, 25, 2, True, True, 38),
    ('Pan frica', 'u', 200, 20, 2, True, True, 30),
    ('Palta', 'kg', 4800, 3, 4, True, True, 3.2),
    ('Tomate', 'kg', 1400, 3, 5, True, True, 2.6),
    ('Vienesa', 'u', 250, 30, 10, True, True, 34),
    ('Carne churrasco', 'kg', 9500, 3, 4, True, True, 2.4),
    ('Carne hamburguesa', 'u', 900, 15, 5, True, True, 18),
    ('Queso laminado', 'kg', 8200, 1, 14, True, False, 0.9),
    ('Mayonesa', 'kg', 3500, 2, 30, False, False, 1.4),
    ('Papas prefritas', 'kg', 2100, 8, 20, False, True, 7.5),
    ('Aceite', 'L', 2300, 6, 90, False, False, 2.2),
    ('Bebida lata', 'u', 650, 48, 180, False, False, 26),
]
insumos = [DimInsumo.objects.create(nombre=n, unidad_medida=u, costo_unitario=Decimal(c), stock_minimo=Decimal(str(m)),
                                    vida_util_dias=v, es_perecible=p, es_critico=cr, revisado=True)
           for n, u, c, m, v, p, cr, _ in DATOS_INSUMOS]
base_consumo = {i.insumo_id: b for i, (*_, b) in zip(insumos, DATOS_INSUMOS)}
FACTOR_DIA = {1: 0.75, 2: 0.8, 3: 0.9, 4: 1.0, 5: 1.45, 6: 1.6, 7: 1.15}


def factor(dia):
    f = FACTOR_DIA[dia.isoweekday()]
    if dia.day in (15, 30, 31, 1):
        f *= 1.15
    if dia in FERIADOS:
        f *= 1.3
    return f


# ---------- Ventas (tickets y detalle) ----------
ventas, detalles = [], []
HORAS = [12, 13, 13, 14, 14, 15, 18, 19, 20, 20, 21, 21, 22]
METODOS = ['debito'] * 5 + ['efectivo'] * 3 + ['credito'] * 2 + ['transferencia']
n_ticket = 0
for k in range(DIAS_VENTAS, -1, -1):
    dia = HOY - timedelta(days=k)
    for _ in range(int(48 * factor(dia) * random.uniform(0.85, 1.15))):
        n_ticket += 1
        hora = random.choice(HORAS)
        lineas = random.choices(productos, weights=pesos_prod, k=random.choice([1, 2, 2, 3, 3, 4]))
        total = sum(p.precio_venta for p in lineas)
        v = FactVenta(ticket=f'POS-{n_ticket:06d}', fecha_id=dia, total_venta=total, metodo_pago=random.choice(METODOS),
                      fecha_hora=datetime(dia.year, dia.month, dia.day, hora, random.randint(0, 59), tzinfo=CL))
        ventas.append((v, lineas))
FactVenta.objects.bulk_create([v for v, _ in ventas], batch_size=2000)
for v, lineas in ventas:
    for p in lineas:
        detalles.append(FactVentaDetalle(venta=v, producto=p, cantidad=1, precio_unitario=p.precio_venta, subtotal=p.precio_venta))
FactVentaDetalle.objects.bulk_create(detalles, batch_size=5000)

# ---------- Stock, consumo, compras y mermas (simulación día a día) ----------
consumos, stocks, compras, mermas = [], [], [], []
MOTIVOS = ['caducidad'] * 5 + ['descomposicion'] * 3 + ['dano_operativo'] * 2
final = {}
for ins in insumos:
    base = base_consumo[ins.insumo_id]
    s = float(ins.stock_minimo) * 3
    for k in range(DIAS_MERMAS, -1, -1):
        dia = HOY - timedelta(days=k)
        stocks.append(FactStockDiario(fecha_id=dia, insumo=ins, cantidad_disponible=Decimal(f'{s:.3f}'),
                                      valor_stock=Decimal(f'{s * float(ins.costo_unitario):.2f}')))
        compra = 0.0
        if s < float(ins.stock_minimo) * random.uniform(0.6, 1.6):
            dias = min(ins.vida_util_dias or 7, 7)
            compra = base * dias * random.uniform(0.9, 1.35)
            compras.append(FactCompra(fecha_id=dia, insumo=ins, cantidad=Decimal(f'{compra:.3f}'), costo_unitario=ins.costo_unitario,
                                      costo_total=Decimal(f'{compra * float(ins.costo_unitario):.2f}')))
        uso = min(s + compra, base * factor(dia) * random.uniform(0.8, 1.2))
        if k <= DIAS_VENTAS:
            consumos.append(FactConsumoInsumo(fecha_id=dia, insumo=ins, cantidad_consumida=Decimal(f'{uso:.3f}')))
        merma = 0.0
        # Los perecibles se botan más; con los meses la merma baja (el efecto que busca SIGMA)
        prob = (0.16 if ins.es_perecible else 0.03) * (1.0 if k > 120 else 0.7)
        if random.random() < prob and s + compra - uso > 0:
            merma = min(s + compra - uso, base * random.uniform(0.15, 0.6))
            mermas.append(FactMerma(fecha_id=dia, insumo=ins, cantidad=Decimal(f'{merma:.3f}'), motivo=random.choice(MOTIVOS),
                                    costo_total=Decimal(f'{merma * float(ins.costo_unitario):.2f}')))
        s = max(0.0, s + compra - uso - merma)
        # Algunos insumos terminan "al límite" para que aparezcan avisos
        if k == 0 and ins.nombre in ('Pan de completo', 'Palta'):
            s = 0.0 if ins.nombre == 'Palta' else 8.0
    final[ins.insumo_id] = s
FactStockDiario.objects.bulk_create(stocks, batch_size=5000)
FactConsumoInsumo.objects.bulk_create(consumos, batch_size=5000)
FactCompra.objects.bulk_create(compras, batch_size=5000)
FactMerma.objects.bulk_create(mermas, batch_size=5000)

# ---------- Proyección, sugerencias y métricas ----------
gen = datetime(HOY.year, HOY.month, HOY.day, 19, 0, tzinfo=CL)
for ins in insumos:
    base = base_consumo[ins.insumo_id]
    pred = []
    for n in range(14):
        dia = HOY + timedelta(days=n + 1)
        c = base * factor(dia) * random.uniform(0.95, 1.05)
        ancho = random.uniform(0.12, 0.3)
        pred.append(PrediccionDemanda(insumo=ins, fecha_objetivo=dia, fecha_generacion=gen, cantidad_predicha=Decimal(f'{c:.3f}'),
                                      limite_inferior=Decimal(f'{c * (1 - ancho):.3f}'), limite_superior=Decimal(f'{c * (1 + ancho):.3f}'),
                                      version_modelo='demo'))
    PrediccionDemanda.objects.bulk_create(pred)
    stock = Decimal(f"{final[ins.insumo_id]:.3f}")
    for h in (7, 14):
        dias = min(h, ins.vida_util_dias or h)
        dem = sum(p.cantidad_predicha for p in pred[:dias])
        SugerenciaCompra.objects.create(insumo=ins, fecha_generacion=gen, horizonte_dias=h, demanda_proyectada=dem,
                                        stock_actual=stock, stock_minimo=ins.stock_minimo,
                                        cantidad_sugerida=max(Decimal(0), dem + ins.stock_minimo - stock))
    mape = random.choice([8.5, 10.2, 11.8, 13.4, 16.1, 18.7, 23.5]) if ins.es_critico else None
    if mape is not None:
        MetricaModelo.objects.create(insumo=ins, fecha_evaluacion=HOY, mape=Decimal(str(mape)), rmse=Decimal('1.2'),
                                     mape_referencia=Decimal(str(round(mape + random.uniform(3, 9), 2))),
                                     rmse_referencia=Decimal('2.0'), version_modelo='demo')

# Un par de decisiones del administrador para que se vean los estados
bebida = SugerenciaCompra.objects.get(insumo__nombre='Bebida lata', horizonte_dias=7)
bebida.estado = 'comprada'
bebida.save()

EtlEjecucion.objects.create(inicio=datetime(2026, 11, 4, 3, 0, tzinfo=CL), fin=datetime(2026, 11, 4, 3, 4, tzinfo=CL),
                            estado='OK', registros_cargados=1830)

# ---------- Usuarios de la demo ----------
admin = User.objects.create_user('demo', password=CLAVE, first_name='Esteban', is_staff=True)
admin.groups.add(Group.objects.get(name='Administrador'))
cocina = User.objects.create_user('cocina', password=CLAVE, first_name='Cocina')
cocina.groups.add(Group.objects.get(name='Encargado'))
for usuario, accion, detalle in [(cocina, 'inicio_sesion', ''), (cocina, 'compra_marcada', f'#{bebida.pk} Bebida lata'),
                                 (admin, 'inicio_sesion', ''), (admin, 'lista_descargada', '12 insumos')]:
    BitacoraAccion.objects.create(usuario=usuario, nombre_usuario=usuario.username, accion=accion, detalle=detalle, ip='127.0.0.1')

print(f'Demo creada en {db.name}: {len(ventas)} tickets, {len(insumos)} insumos, {len(mermas)} mermas.')
