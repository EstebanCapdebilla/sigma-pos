"""Deja Odoo igual que "Dataset Nuevo": insumos, recetas, costos, mínimos y stock.

El dataset tiene 30 insumos y Odoo tenía 33, con otros nombres y otras recetas. Para que una
venta real descuente lo mismo que el historial, este script:
  - Renombra los insumos equivalentes y les asigna el código del dataset (INS-001…).
  - Crea los que faltan y archiva los que el dataset no usa (harina, manteca, etc.).
  - Reemplaza las recetas y deja el stock igual al cierre del último día del dataset.
Con esos códigos el ETL enlaza cada producto de Odoo con su fila de la base analítica.

Ojo: al correrlo de nuevo, el stock vuelve al cierre del dataset. Exige confirmar con --aplicar.

Uso (desde la raíz del proyecto):
    venv\\Scripts\\python.exe scripts\\alinear_odoo_dataset.py --aplicar
"""
import csv
import os
import sys

from cargar_menu_odoo import IVA, Odoo

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATOS = os.path.join(RAIZ, 'Dataset Nuevo', 'dataset')

# Código en el dataset → nombre actual en Odoo, cuando el insumo ya existe con otro nombre
ANTES = {
    'INS-001': 'Pan frica', 'INS-005': 'Carne de vacuno en lámina', 'INS-008': 'Palta hass',
    'INS-014': 'Porotos verdes', 'INS-016': 'Queso laminado', 'INS-017': 'Tocino', 'INS-022': 'Frutilla',
    'INS-024': 'Lata cola 350 ml', 'INS-025': 'Lata cola zero 350 ml', 'INS-026': 'Lata naranja 350 ml',
    'INS-027': 'Botella cola 591 ml', 'INS-028': 'Botella cola zero 591 ml', 'INS-029': 'Botella cola 1,5 L',
}
RETIRADOS = ['Carne molida', 'Harina', 'Manteca', 'Polvos de hornear', 'Sal']


def leer(nombre):
    with open(os.path.join(DATOS, nombre + '.csv'), encoding='utf-8', newline='') as f:
        return list(csv.DictReader(f))


def ajustar_stock(odoo, producto, ubicacion, cantidad):
    """Ajuste de inventario: igual que contar el stock en Inventario > Operaciones > Ajustes físicos."""
    modo = {'inventory_mode': True}
    quant = odoo('stock.quant', 'search', [['product_id', '=', producto], ['location_id', '=', ubicacion]])
    if quant:
        odoo('stock.quant', 'write', quant[:1], {'inventory_quantity': cantidad}, context=modo)
    else:
        quant = [odoo('stock.quant', 'create', {'product_id': producto, 'location_id': ubicacion,
                                                'inventory_quantity': cantidad}, context=modo)]
    odoo.sin_respuesta('stock.quant', 'action_apply_inventory', quant[:1], context=modo)


def main():
    if '--aplicar' not in sys.argv:
        print('Esto cambia insumos, recetas y stock de Odoo. Vuelve a ejecutar con --aplicar para confirmar.')
        return 1

    odoo = Odoo()
    u = {'u': odoo.ref('uom.product_uom_unit'), 'kg': odoo.ref('uom.product_uom_kgm'), 'g': odoo.ref('uom.product_uom_gram'),
         'L': odoo.ref('uom.product_uom_litre'), 'ml': odoo.ref('uom.product_uom_milliliter')}
    categoria = odoo('product.category', 'search', [['name', '=', 'Insumos']])[0]
    bodega = odoo('stock.warehouse', 'search', [])[0]
    ubicacion = odoo('stock.warehouse', 'read', [bodega], fields=['lot_stock_id'])[0]['lot_stock_id'][0]

    filas = leer('fact_stock_diario')
    ultimo = max(f['fecha'] for f in filas)
    cierre = {f['insumo_id']: float(f['cantidad_disponible']) for f in filas if f['fecha'] == ultimo}
    insumos = leer('dim_insumo')
    existentes = {p['name']: p for p in odoo('product.product', 'search_read', [['sale_ok', '=', False]],
                                             fields=['name', 'product_tmpl_id'])}

    # 1. Insumos: se renombran los equivalentes y se crean los que faltan
    print('Actualizando insumos...')
    producto, unidad_de = {}, {}
    for i in insumos:
        codigo, unidad = i['insumo_id'], i['unidad_medida']
        valores = {'name': i['nombre'], 'default_code': codigo, 'standard_price': float(i['costo_unitario'])}
        actual = existentes.get(ANTES.get(codigo, i['nombre']))
        if actual:
            odoo('product.template', 'write', [actual['product_tmpl_id'][0]], valores)
            producto[codigo] = actual['id']
        else:
            tmpl = odoo('product.template', 'create', {**valores, 'type': 'consu', 'is_storable': True, 'categ_id': categoria,
                                                       'uom_id': u[unidad], 'list_price': 0, 'sale_ok': False,
                                                       'purchase_ok': True, 'available_in_pos': False})
            producto[codigo] = odoo('product.product', 'search', [['product_tmpl_id', '=', tmpl]])[0]
        unidad_de[codigo] = unidad

    # 2. Recetas: tipo "Kit", en gramos, mililitros o unidades, igual que cargar_menu_odoo.py
    print('Reemplazando recetas...')
    recetas = {}
    for r in leer('receta_insumo'):
        recetas.setdefault(r['producto_id'], []).append(r)
    for plato in leer('dim_producto'):
        tmpl = odoo('product.template', 'search', [['default_code', '=', plato['producto_id']]])[0]
        odoo('product.template', 'write', [tmpl], {'list_price': round(float(plato['precio_venta']) / (1 + IVA), 2)})
        lineas = []
        for r in recetas[plato['producto_id']]:
            cant, unidad = float(r['cantidad_por_unidad']), unidad_de[r['insumo_id']]
            en_receta, cant = {'kg': ('g', cant * 1000), 'L': ('ml', cant * 1000)}.get(unidad, ('u', cant))
            lineas.append((0, 0, {'product_id': producto[r['insumo_id']], 'product_qty': round(cant, 3), 'product_uom_id': u[en_receta]}))
        bom = odoo('mrp.bom', 'search', [['product_tmpl_id', '=', tmpl]])
        odoo('mrp.bom', 'write', bom[:1], {'bom_line_ids': [(5, 0, 0)] + lineas})

    # 3. Stock y mínimos del dataset
    print(f'Dejando el stock al cierre del {ultimo}...')
    for i in insumos:
        codigo = i['insumo_id']
        ajustar_stock(odoo, producto[codigo], ubicacion, cierre[codigo])
        minimo = float(i['stock_minimo'])
        odoo.obtener_o_crear('stock.warehouse.orderpoint', [['product_id', '=', producto[codigo]]], {
            'product_id': producto[codigo], 'warehouse_id': bodega, 'location_id': ubicacion, 'trigger': 'manual',
            'product_min_qty': minimo, 'product_max_qty': minimo * 2})

    # 4. Insumos que el dataset no usa: sin stock ni regla de reabastecimiento, y archivados
    print('Archivando insumos que el dataset no usa...')
    for nombre in RETIRADOS:
        actual = existentes.get(nombre)
        if actual:
            ajustar_stock(odoo, actual['id'], ubicacion, 0)
            odoo('stock.warehouse.orderpoint', 'unlink', odoo('stock.warehouse.orderpoint', 'search', [['product_id', '=', actual['id']]]))
            odoo('product.template', 'write', [actual['product_tmpl_id'][0]], {'active': False})

    print(f'Listo: {len(insumos)} insumos activos y {len(recetas)} recetas iguales al dataset.')
    return 0


if __name__ == '__main__':
    sys.exit(main())
