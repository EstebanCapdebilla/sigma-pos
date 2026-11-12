"""Carga en Odoo 19 el menú del local: insumos, platos, recetas (listas de materiales) y stock inicial.

Sirve para una base de Odoo nueva. Usa los datos de prueba antiguos; para dejar Odoo igual
que "Dataset Nuevo", ejecutar después alinear_odoo_dataset.py.

Toma el menú, los insumos y las recetas definidos en generar_dataset.py, para que Odoo
quede igual que los datos de prueba. También deja la empresa en Chile, la caja y la
precisión de las cantidades. Actualiza lo que ya existe (lo busca por su código interno)
en vez de duplicarlo. Ojo: al correrlo de nuevo, el stock vuelve a los valores iniciales.

Convenciones de nombres (para no confundirse más adelante):
  - Nombres con solo la primera letra en mayúscula: "Pan frica", "Churrasco italiano".
    Las unidades se escriben como siempre: "ml", "L".
  - Código interno: INS-001… para insumos y PLT-001… para platos (mismo número que en los datos de prueba).
  - Categorías de producto: "Insumos" y "Platos". Categorías del POS en plural: "Churrascos", "Bebidas"…
  - Recetas en gramos (g), mililitros (ml) o unidades, aunque el insumo se compre por kg o L.

Uso (desde la raíz del proyecto):
    venv\\Scripts\\python.exe scripts\\cargar_menu_odoo.py
"""
import csv
import os
import sys
import xmlrpc.client

from generar_dataset import INSUMOS, PRODUCTOS, RECETAS

# Credenciales desde el archivo .env de la raíz del proyecto
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from core.entorno import cargar_env, texto  # noqa: E402
from pathlib import Path  # noqa: E402
cargar_env(Path(__file__).resolve().parent.parent / '.env')
URL = texto('ODOO_URL', 'http://127.0.0.1:8019')
DB = texto('ODOO_DB', 'proyectoDB')
USER = texto('ODOO_USER')
PASSWORD = texto('ODOO_PASSWORD')

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATOS = os.path.join(RAIZ, 'datos', 'sinteticos')

IVA = 0.19  # los precios del menú ya incluyen IVA; Odoo guarda el precio neto y suma el impuesto
CATEGORIAS_POS = {'churrasco': 'Churrascos', 'completo': 'Completos', 'hamburguesa': 'Hamburguesas',
                  'churrasca': 'Churrascas', 'papas': 'Papas fritas', 'bebida': 'Bebidas'}


def nombre_estandar(texto):
    """Primera letra en mayúscula y el resto como está: 'pan frica' → 'Pan frica'."""
    texto = ' '.join(texto.split())
    return texto[:1].upper() + texto[1:]


class Odoo:
    def __init__(self):
        comun = xmlrpc.client.ServerProxy(f'{URL}/xmlrpc/2/common')
        self.objetos = xmlrpc.client.ServerProxy(f'{URL}/xmlrpc/2/object', allow_none=True)
        self.uid = comun.authenticate(DB, USER, PASSWORD, {})
        if not self.uid:
            # Una base recién instalada parte con el usuario admin; se deja con el acceso definido arriba
            uid_admin = comun.authenticate(DB, 'admin', 'admin', {})
            if not uid_admin:
                raise RuntimeError('Error de autenticación con Odoo.')
            self.objetos.execute_kw(DB, uid_admin, 'admin', 'res.users', 'write', [[uid_admin], {'login': USER, 'password': PASSWORD}])
            self.uid = comun.authenticate(DB, USER, PASSWORD, {})

    def __call__(self, modelo, metodo, *args, **kwargs):
        return self.objetos.execute_kw(DB, self.uid, PASSWORD, modelo, metodo, list(args), kwargs)

    def sin_respuesta(self, modelo, metodo, *args, **kwargs):
        """Algunos métodos no devuelven nada y XML-RPC lo reporta como error."""
        try:
            return self(modelo, metodo, *args, **kwargs)
        except xmlrpc.client.Fault as e:
            if 'marshal' not in str(e):
                raise

    def ref(self, xml_id):
        modulo, nombre = xml_id.split('.')
        return self('ir.model.data', 'search_read', [['module', '=', modulo], ['name', '=', nombre]], fields=['res_id'])[0]['res_id']

    def obtener_o_crear(self, modelo, dominio, valores):
        ids = self(modelo, 'search', dominio, context={'active_test': False})
        if ids:
            self(modelo, 'write', ids[:1], valores)
            return ids[0]
        return self(modelo, 'create', valores)


def preparar_precision(odoo):
    """Odoo 19 redondea las cantidades a 2 decimales: 1 g da 0,00 kg y la venta falla. Con 3 decimales, 1 g = 0,001 kg."""
    odoo('decimal.precision', 'write', odoo('decimal.precision', 'search', [['name', '=', 'Product Unit']]), {'digits': 3})


def preparar_empresa(odoo):
    """Chile, plan contable chileno e idioma."""
    empresa = odoo('res.company', 'search', [])[0]
    chile = odoo('res.country', 'search', [['code', '=', 'CL']])[0]
    odoo('res.company', 'write', [empresa], {'country_id': chile})
    if odoo('res.company', 'read', [empresa], fields=['chart_template'])[0]['chart_template'] != 'cl':
        odoo.sin_respuesta('account.chart.template', 'try_loading', [], 'cl', empresa)
    odoo('res.users', 'write', [odoo.uid], {'lang': 'es_CL', 'tz': 'America/Santiago'})
    return empresa


def preparar_caja(odoo, empresa):
    # Odoo no deja cambiar la caja ni sus pagos con una sesión abierta; si ya existe, se deja como está
    existente = odoo('pos.config', 'search', [['name', '=', 'Caja']])
    if existente:
        return existente[0]
    # El plan contable puede no traer estos diarios; se crean si faltan
    efectivo = (odoo('account.journal', 'search', [['type', '=', 'cash'], ['company_id', '=', empresa]])[:1]
                or [odoo('account.journal', 'create', {'name': 'Efectivo', 'type': 'cash', 'code': 'EFEC', 'company_id': empresa})])
    banco = (odoo('account.journal', 'search', [['type', '=', 'bank'], ['company_id', '=', empresa]])[:1]
             or [odoo('account.journal', 'create', {'name': 'Banco', 'type': 'bank', 'code': 'BANC', 'company_id': empresa})])
    metodos = [odoo.obtener_o_crear('pos.payment.method', [['name', '=', 'Efectivo']], {'name': 'Efectivo', 'journal_id': efectivo[0]}),
               odoo.obtener_o_crear('pos.payment.method', [['name', '=', 'Tarjeta']], {'name': 'Tarjeta', 'journal_id': banco[0]})]
    return odoo('pos.config', 'create', {'name': 'Caja', 'payment_method_ids': [(6, 0, metodos)]})


def stock_final_prueba():
    """Stock de cada insumo al último día de los datos de prueba, para usarlo como stock inicial."""
    stock = {}
    with open(os.path.join(DATOS, 'stock_diario.csv'), encoding='utf-8') as f:
        filas = list(csv.DictReader(f))
    ultimo = max(r['fecha'] for r in filas)
    for r in filas:
        if r['fecha'] == ultimo:
            stock[int(r['insumo_id'])] = float(r['cantidad_disponible'])
    minimos = {}
    with open(os.path.join(DATOS, 'insumos.csv'), encoding='utf-8') as f:
        for r in csv.DictReader(f):
            minimos[int(r['insumo_id'])] = float(r['stock_minimo'])
    return stock, minimos


def main():
    odoo = Odoo()
    print('Conectado a Odoo.')
    preparar_precision(odoo)
    empresa = preparar_empresa(odoo)
    preparar_caja(odoo, empresa)

    u = {'u': odoo.ref('uom.product_uom_unit'), 'kg': odoo.ref('uom.product_uom_kgm'), 'g': odoo.ref('uom.product_uom_gram'),
         'L': odoo.ref('uom.product_uom_litre'), 'ml': odoo.ref('uom.product_uom_milliliter')}
    # En Odoo 19 no existe la categoría "All": las categorías propias quedan sin categoría superior
    categ_insumos = odoo.obtener_o_crear('product.category', [['name', '=', 'Insumos']], {'name': 'Insumos'})
    categ_platos = odoo.obtener_o_crear('product.category', [['name', '=', 'Platos']], {'name': 'Platos'})
    categ_pos = {clave: odoo.obtener_o_crear('pos.category', [['name', '=', nombre]], {'name': nombre})
                 for clave, nombre in CATEGORIAS_POS.items()}
    impuestos = odoo('account.tax', 'search_read', [['type_tax_use', '=', 'sale'], ['amount', '=', 19.0]], fields=['price_include'])
    iva_venta = [t['id'] for t in impuestos if not t['price_include']][:1]

    # 1. Insumos: en Odoo 19 "almacenable" es una casilla (is_storable), no un tipo de producto
    print('Cargando insumos...')
    insumo_odoo = {}  # nombre en generar_dataset → id de product.product
    for n, (nombre, unidad, costo, *_resto) in enumerate(INSUMOS, start=1):
        tmpl = odoo.obtener_o_crear('product.template', [['default_code', '=', f'INS-{n:03d}']], {
            'name': nombre_estandar(nombre), 'default_code': f'INS-{n:03d}', 'type': 'consu', 'is_storable': True,
            'categ_id': categ_insumos, 'uom_id': u[unidad], 'standard_price': costo, 'list_price': 0,
            'sale_ok': False, 'purchase_ok': True, 'available_in_pos': False, 'active': True})
        insumo_odoo[nombre] = odoo('product.product', 'search', [['product_tmpl_id', '=', tmpl]])[0]

    # 2. Platos: en Odoo 19 un producto puede tener varias categorías del POS (pos_categ_ids);
    #    el precio neto + IVA da el precio del menú
    print('Cargando platos...')
    plato_tmpl = {}
    for pid, nombre, categoria, precio, _media in PRODUCTOS:
        plato_tmpl[pid] = odoo.obtener_o_crear('product.template', [['default_code', '=', f'PLT-{pid:03d}']], {
            'name': nombre_estandar(nombre), 'default_code': f'PLT-{pid:03d}', 'type': 'consu', 'categ_id': categ_platos,
            'uom_id': u['u'], 'list_price': round(precio / (1 + IVA), 2), 'taxes_id': [(6, 0, iva_venta)],
            'sale_ok': True, 'purchase_ok': False, 'available_in_pos': True,
            'pos_categ_ids': [(6, 0, [categ_pos[categoria]])], 'active': True})

    # 3. Recetas: listas de materiales tipo "Kit": al vender el plato se descuentan sus ingredientes
    print('Cargando recetas...')
    unidad_insumo = {nombre: unidad for nombre, unidad, *_resto in INSUMOS}
    for pid, *_resto in PRODUCTOS:
        lineas = []
        for nombre, cantidad in RECETAS[pid]:
            unidad = unidad_insumo[nombre]
            en_receta, cant = {'kg': ('g', cantidad * 1000), 'L': ('ml', cantidad * 1000)}.get(unidad, ('u', cantidad))
            lineas.append((0, 0, {'product_id': insumo_odoo[nombre], 'product_qty': round(cant, 3), 'product_uom_id': u[en_receta]}))
        bom = odoo('mrp.bom', 'search', [['product_tmpl_id', '=', plato_tmpl[pid]]])
        if bom:
            odoo('mrp.bom', 'write', bom[:1], {'type': 'phantom', 'product_qty': 1, 'bom_line_ids': [(5, 0, 0)] + lineas})
        else:
            odoo('mrp.bom', 'create', {'product_tmpl_id': plato_tmpl[pid], 'type': 'phantom', 'product_qty': 1,
                                       'product_uom_id': u['u'], 'bom_line_ids': lineas})

    # 4. Stock inicial (último día de los datos de prueba) y stock mínimo (regla de reabastecimiento)
    print('Cargando stock inicial y stock mínimo...')
    stock, minimos = stock_final_prueba()
    bodega = odoo('stock.warehouse', 'search', [])[0]
    ubicacion = odoo('stock.warehouse', 'read', [bodega], fields=['lot_stock_id'])[0]['lot_stock_id'][0]
    for n, (nombre, unidad, *_resto) in enumerate(INSUMOS, start=1):
        cantidad = stock.get(n, 0.0)
        cantidad = round(cantidad) if unidad == 'u' else round(cantidad, 3)
        # Ajuste de inventario: igual que contar el stock en Inventario > Operaciones > Ajustes físicos
        modo_inventario = {'inventory_mode': True}
        quant = odoo('stock.quant', 'search', [['product_id', '=', insumo_odoo[nombre]], ['location_id', '=', ubicacion]])
        if quant:
            odoo('stock.quant', 'write', quant[:1], {'inventory_quantity': cantidad}, context=modo_inventario)
        else:
            quant = [odoo('stock.quant', 'create', {'product_id': insumo_odoo[nombre], 'location_id': ubicacion,
                                                    'inventory_quantity': cantidad}, context=modo_inventario)]
        odoo.sin_respuesta('stock.quant', 'action_apply_inventory', quant[:1], context=modo_inventario)
        # Regla de reabastecimiento en modo manual: solo informa el mínimo, no genera pedidos sola
        minimo = round(minimos.get(n, 0.0), 3)
        odoo.obtener_o_crear('stock.warehouse.orderpoint', [['product_id', '=', insumo_odoo[nombre]]], {
            'product_id': insumo_odoo[nombre], 'warehouse_id': bodega, 'location_id': ubicacion, 'trigger': 'manual',
            'product_min_qty': minimo, 'product_max_qty': round(minimo * 2, 3)})

    print(f'Listo: {len(INSUMOS)} insumos, {len(PRODUCTOS)} platos y {len(PRODUCTOS)} recetas en Odoo.')
    return 0


if __name__ == '__main__':
    sys.exit(main())
