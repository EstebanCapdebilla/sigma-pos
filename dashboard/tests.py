"""Pruebas automáticas de SIGMA (login, roles, seguridad y páginas).

Correr sin Docker (usa SQLite en memoria):
    venv\\Scripts\\python.exe manage.py test --settings=core.settings_pruebas
"""
from datetime import date, datetime, timedelta
from decimal import Decimal
from zoneinfo import ZoneInfo

from django.contrib.auth.models import Group, User
from django.core.cache import cache
from django.test import Client, TestCase, override_settings
from django.urls import reverse

from .models import (BitacoraAccion, DimFecha, DimInsumo, FactCompra, FactConsumoInsumo, FactMerma, FactStockDiario,
                     FactVenta, MetricaModelo, PrediccionDemanda, SugerenciaCompra)
from .views import sugerida_v2

CLAVE = 'clave-larga-de-prueba-123'
HOY = date(2026, 11, 3)
CL = ZoneInfo('America/Santiago')


def fecha(d):
    return DimFecha.objects.get_or_create(fecha=d, defaults=dict(
        dia_semana=d.isoweekday(), es_fin_de_semana=d.isoweekday() > 5, es_feriado=False,
        es_quincena=d.day in (15, 30), mes=d.month, anio=d.year))[0]


class DatosSigma(TestCase):
    """Un local mínimo: pan (dura 2 días) y tomate, con ventas, proyección, sugerencias y mermas."""

    @classmethod
    def setUpTestData(cls):
        for i in range(60):
            fecha(HOY - timedelta(days=i))
        cls.pan = DimInsumo.objects.create(nombre='Pan frica', unidad_medida='u', costo_unitario=Decimal('150'),
                                           stock_minimo=Decimal('20'), vida_util_dias=2, es_perecible=True, es_critico=True)
        cls.tomate = DimInsumo.objects.create(nombre='=Tomate', unidad_medida='kg', costo_unitario=Decimal('1200'),
                                              stock_minimo=Decimal('3'), vida_util_dias=7, es_perecible=True, es_critico=True)
        for i in range(7):
            d = HOY - timedelta(days=i)
            FactVenta.objects.create(ticket=f'T{i}', fecha_id=d, fecha_hora=datetime(d.year, d.month, d.day, 13, tzinfo=CL),
                                     total_venta=Decimal('50000'), metodo_pago='efectivo')
            FactConsumoInsumo.objects.create(fecha_id=d, insumo=cls.pan, cantidad_consumida=Decimal('19'))
            FactConsumoInsumo.objects.create(fecha_id=d, insumo=cls.tomate, cantidad_consumida=Decimal('2.5'))
            FactStockDiario.objects.create(fecha_id=d, insumo=cls.pan, cantidad_disponible=Decimal('10'), valor_stock=1500)
            FactStockDiario.objects.create(fecha_id=d, insumo=cls.tomate, cantidad_disponible=Decimal('4'), valor_stock=4800)
        FactCompra.objects.create(fecha_id=HOY - timedelta(days=3), insumo=cls.pan, cantidad=Decimal('100'),
                                  costo_unitario=Decimal('150'), costo_total=Decimal('15000'))
        FactMerma.objects.create(fecha_id=HOY - timedelta(days=2), insumo=cls.pan, cantidad=Decimal('8'),
                                 motivo='caducidad', costo_total=Decimal('1200'))
        FactMerma.objects.create(fecha_id=HOY - timedelta(days=40), insumo=cls.tomate, cantidad=Decimal('1.5'),
                                 motivo='descomposicion', costo_total=Decimal('1800'))
        gen = datetime(2026, 11, 3, 19, tzinfo=CL)
        for insumo, diario in ((cls.pan, 19), (cls.tomate, 2.5)):
            for n in range(14):
                PrediccionDemanda.objects.create(insumo=insumo, fecha_objetivo=HOY + timedelta(days=n + 1), fecha_generacion=gen,
                                                 cantidad_predicha=Decimal(str(diario)), limite_inferior=Decimal(str(diario * 0.7)),
                                                 limite_superior=Decimal(str(diario * 1.3)), version_modelo='prueba')
            MetricaModelo.objects.create(insumo=insumo, fecha_evaluacion=HOY, mape=Decimal('11.3'), rmse=Decimal('2'),
                                         mape_referencia=Decimal('14'), rmse_referencia=Decimal('3'), version_modelo='prueba')
        # Pan: demanda de 2 días (38) + mínimo 20 - stock 0  -> la V1 sugería 58
        cls.sug_pan = SugerenciaCompra.objects.create(insumo=cls.pan, fecha_generacion=gen, horizonte_dias=7, demanda_proyectada=Decimal('38'),
                                                      stock_actual=Decimal('0'), stock_minimo=Decimal('20'), cantidad_sugerida=Decimal('58'))
        SugerenciaCompra.objects.create(insumo=cls.pan, fecha_generacion=gen, horizonte_dias=14, demanda_proyectada=Decimal('38'),
                                        stock_actual=Decimal('0'), stock_minimo=Decimal('20'), cantidad_sugerida=Decimal('58'))
        cls.sug_tomate = SugerenciaCompra.objects.create(insumo=cls.tomate, fecha_generacion=gen, horizonte_dias=7,
                                                         demanda_proyectada=Decimal('17.5'), stock_actual=Decimal('4'),
                                                         stock_minimo=Decimal('3'), cantidad_sugerida=Decimal('16.5'))

        cls.admin = User.objects.create_user('duena', password=CLAVE)
        cls.admin.groups.add(Group.objects.get(name='Administrador'))
        cls.encargado = User.objects.create_user('cocina', password=CLAVE)
        cls.encargado.groups.add(Group.objects.get(name='Encargado'))
        cls.sin_rol = User.objects.create_user('visita', password=CLAVE)

    def setUp(self):
        cache.clear()


class InicioDeSesionTests(DatosSigma):
    PAGINAS = ['dashboard:inicio', 'dashboard:sugerencias', 'dashboard:inventario', 'dashboard:mermas',
               'dashboard:ventas', 'dashboard:bitacora', 'dashboard:descargar_compras']

    def test_todas_las_paginas_piden_iniciar_sesion(self):
        for nombre in self.PAGINAS:
            r = self.client.get(reverse(nombre))
            self.assertEqual(r.status_code, 302, nombre)
            self.assertTrue(r['Location'].startswith(reverse('login')), nombre)

    def test_ingreso_correcto_queda_en_bitacora(self):
        r = self.client.post(reverse('login'), {'username': 'duena', 'password': CLAVE})
        self.assertRedirects(r, reverse('dashboard:inicio'))
        self.assertTrue(BitacoraAccion.objects.filter(nombre_usuario='duena', accion='inicio_sesion').exists())

    def test_clave_incorrecta_muestra_error_generico(self):
        r = self.client.post(reverse('login'), {'username': 'duena', 'password': 'otra'})
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, 'Usuario o contraseña incorrectos')

    @override_settings(LOGIN_MAX_INTENTOS=3)
    def test_bloqueo_tras_intentos_fallidos(self):
        for _ in range(3):
            self.client.post(reverse('login'), {'username': 'duena', 'password': 'mala'})
        # Ni con la clave correcta entra mientras dure el bloqueo
        r = self.client.post(reverse('login'), {'username': 'duena', 'password': CLAVE})
        self.assertEqual(r.status_code, 429)
        self.assertContains(r, 'Demasiados intentos', status_code=429)
        self.assertNotIn('_auth_user_id', self.client.session)

    def test_cerrar_sesion_solo_por_post(self):
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(reverse('logout')).status_code, 405)
        self.client.post(reverse('logout'))
        self.assertEqual(self.client.get(reverse('dashboard:inicio')).status_code, 302)

    def test_csrf_obligatorio_en_formularios(self):
        c = Client(enforce_csrf_checks=True)
        c.force_login(self.admin)
        r = c.post(reverse('dashboard:ajustar_sugerencia', args=[self.sug_pan.pk]), {'accion': 'comprada'})
        self.assertEqual(r.status_code, 403)
        self.sug_pan.refresh_from_db()
        self.assertEqual(self.sug_pan.estado, 'pendiente')

    def test_cambiar_clave(self):
        self.client.force_login(self.encargado)
        r = self.client.post(reverse('cambiar_clave'), {'old_password': CLAVE, 'new_password1': 'otra-clave-segura-456',
                                                        'new_password2': 'otra-clave-segura-456'})
        self.assertRedirects(r, reverse('dashboard:inicio'))
        self.encargado.refresh_from_db()
        self.assertTrue(self.encargado.check_password('otra-clave-segura-456'))


class RolesTests(DatosSigma):
    def test_encargado_ve_operacion_pero_no_ventas_ni_bitacora(self):
        self.client.force_login(self.encargado)
        for nombre in ('dashboard:inicio', 'dashboard:sugerencias', 'dashboard:inventario', 'dashboard:mermas'):
            self.assertEqual(self.client.get(reverse(nombre)).status_code, 200, nombre)
        self.assertEqual(self.client.get(reverse('dashboard:ventas')).status_code, 403)
        self.assertEqual(self.client.get(reverse('dashboard:bitacora')).status_code, 403)
        inicio = self.client.get(reverse('dashboard:inicio'))
        self.assertNotContains(inicio, 'Ventas del')
        self.assertNotContains(inicio, reverse('dashboard:ventas'))

    def test_administrador_ve_todo(self):
        self.client.force_login(self.admin)
        for nombre in ('dashboard:inicio', 'dashboard:sugerencias', 'dashboard:inventario', 'dashboard:mermas',
                       'dashboard:ventas', 'dashboard:bitacora'):
            self.assertEqual(self.client.get(reverse(nombre)).status_code, 200, nombre)

    def test_usuario_sin_rol_no_ve_datos(self):
        self.client.force_login(self.sin_rol)
        r = self.client.get(reverse('dashboard:sugerencias'))
        self.assertEqual(r.status_code, 403)
        self.assertContains(r, 'No tienes permiso', status_code=403)
        r = self.client.post(reverse('dashboard:ajustar_sugerencia', args=[self.sug_pan.pk]), {'accion': 'comprada'})
        self.assertEqual(r.status_code, 403)


class ComprasTests(DatosSigma):
    def test_c02_pan_no_se_sobrecompra(self):
        minimo, sugerida = sugerida_v2(self.sug_pan)
        self.assertEqual(minimo, Decimal('19'))      # un día de gasto, no los 20 del mínimo
        self.assertEqual(sugerida, Decimal('57'))    # 38 + 19 - 0 (la V1 decía 58)

    def test_pagina_muestra_lenguaje_de_cocina_y_total_semanal(self):
        self.client.force_login(self.encargado)
        r = self.client.get(reverse('dashboard:sugerencias') + f'?insumo={self.pan.pk}')
        self.assertContains(r, 'Te sugerimos comprar')
        self.assertContains(r, 'Puedes comprar esto')
        self.assertContains(r, 'Compra frecuente: dura 2 días')
        self.assertContains(r, 'en 4 compras')         # 7 días / 2 de vida útil
        self.assertContains(r, 'nonce=')               # los scripts llevan nonce de la CSP

    def test_ajustar_guarda_usuario_en_bitacora(self):
        self.client.force_login(self.encargado)
        url = reverse('dashboard:ajustar_sugerencia', args=[self.sug_pan.pk])
        self.assertEqual(self.client.get(url).status_code, 405)
        self.client.post(url, {'accion': 'guardar', 'cantidad': '50,5'})
        self.sug_pan.refresh_from_db()
        self.assertEqual(self.sug_pan.cantidad_ajustada, Decimal('50.5'))
        self.assertEqual(self.sug_pan.estado, 'ajustada')
        b = BitacoraAccion.objects.get(accion='compra_ajustada')
        self.assertEqual(b.usuario, self.encargado)
        r = self.client.get(reverse('dashboard:sugerencias') + f'?insumo={self.pan.pk}')
        self.assertContains(r, 'Último cambio: cocina')

    def test_cantidad_invalida_no_se_guarda(self):
        self.client.force_login(self.encargado)
        url = reverse('dashboard:ajustar_sugerencia', args=[self.sug_pan.pk])
        for valor in ('-3', 'abc', 'NaN', '1e20'):
            self.client.post(url, {'accion': 'guardar', 'cantidad': valor})
            self.sug_pan.refresh_from_db()
            self.assertIsNone(self.sug_pan.cantidad_ajustada, valor)

    def test_descarga_csv_evita_formulas(self):
        self.client.force_login(self.encargado)
        r = self.client.get(reverse('dashboard:descargar_compras'))
        self.assertEqual(r['Content-Type'], 'text/csv; charset=utf-8')
        texto = r.content.decode('utf-8-sig')
        self.assertIn("'=Tomate", texto)            # no se interpreta como fórmula en Excel
        self.assertIn('Pan frica;57;u', texto)

    def test_direcciones_antiguas_redirigen(self):
        self.client.force_login(self.encargado)
        self.assertRedirects(self.client.get('/compras-v2/'), reverse('dashboard:sugerencias'), status_code=301)


class PaginasTests(DatosSigma):
    def test_mermas_por_motivo(self):
        self.client.force_login(self.encargado)
        r = self.client.get(reverse('dashboard:mermas') + '?dias=90')
        self.assertContains(r, 'Caducidad')
        self.assertContains(r, 'Descomposición')
        self.assertContains(r, '$3.000')            # 1.200 + 1.800

    def test_cabeceras_de_seguridad(self):
        self.client.force_login(self.admin)
        r = self.client.get(reverse('dashboard:inicio'))
        self.assertEqual(r['X-Frame-Options'], 'DENY')
        self.assertIn("frame-ancestors 'none'", r['Content-Security-Policy'])
        self.assertIn('no-store', r['Cache-Control'])
        self.assertEqual(r['X-Content-Type-Options'], 'nosniff')

    def test_pagina_404_amigable(self):
        self.client.force_login(self.admin)
        r = self.client.get('/no-existe/')
        self.assertContains(r, 'No encontramos esta página', status_code=404)


class PanelAdministracionTests(DatosSigma):
    def test_administrador_staff_entra_a_usuarios_e_insumos(self):
        self.admin.is_staff = True
        self.admin.save()
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get('/admin/auth/user/').status_code, 200)
        self.assertEqual(self.client.get('/admin/dashboard/diminsumo/').status_code, 200)
        self.assertEqual(self.client.get('/admin/dashboard/bitacoraaccion/').status_code, 200)

    def test_encargado_no_entra_al_panel(self):
        self.client.force_login(self.encargado)
        self.assertEqual(self.client.get('/admin/auth/user/').status_code, 302)  # no es staff: vuelve al ingreso


class ArchivosEstaticosTests(TestCase):
    def test_estilos_disponibles_sin_sesion_y_sin_debug(self):
        r = self.client.get('/static/dashboard/estilos.css')
        self.assertEqual(r.status_code, 200)
        # Intentar salir de la carpeta static se rechaza (400 o 404), nunca entrega el archivo
        self.assertIn(self.client.get('/static/../core/settings.py').status_code, (400, 404))
