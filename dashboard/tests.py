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
                                           stock_minimo=Decimal('20'), vida_util_dias=2, es_perecible=True, es_critico=True,
                                           revisado=True)
        cls.tomate = DimInsumo.objects.create(nombre='=Tomate', unidad_medida='kg', costo_unitario=Decimal('1200'),
                                              stock_minimo=Decimal('3'), vida_util_dias=7, es_perecible=True, es_critico=True,
                                              revisado=True)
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


# ---------------------------------------------------------------------------
# Calendario del local y motor prophet-v6 (scripts/proyeccion.py)
# ---------------------------------------------------------------------------

import sys  # noqa: E402
from pathlib import Path  # noqa: E402

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from .models import DiaCerrado, HorarioLocal, dias_cerrados  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / 'scripts'))
import proyeccion  # noqa: E402


class CalendarioLocalTests(TestCase):
    def test_horario_y_dias_cerrados(self):
        horario = HorarioLocal.actual()               # la migración lo crea con todos los días abiertos
        self.assertEqual(dias_cerrados(date(2026, 12, 1), date(2026, 12, 7)), set())
        horario.abre_sabado = horario.abre_domingo = False
        horario.save()
        DiaCerrado.objects.create(fecha=date(2026, 12, 25), motivo='Navidad')
        cerrados = dias_cerrados(date(2026, 12, 21), date(2026, 12, 27))
        self.assertEqual(cerrados, {date(2026, 12, 25), date(2026, 12, 26), date(2026, 12, 27)})  # jueves 25, sáb y dom

    def test_feriado_no_marcado_se_considera_abierto(self):
        self.assertNotIn(date(2026, 12, 8), dias_cerrados(date(2026, 12, 8), date(2026, 12, 8)))  # Inmaculada Concepción

    def test_administrador_edita_el_calendario_en_el_panel(self):
        admin = User.objects.create_user('duena', password=CLAVE, is_staff=True)
        admin.groups.add(Group.objects.get(name='Administrador'))
        self.client.force_login(admin)
        self.assertEqual(self.client.get('/admin/dashboard/horariolocal/1/change/').status_code, 200)
        self.assertEqual(self.client.get('/admin/dashboard/diacerrado/add/').status_code, 200)


class MotorV6Tests(TestCase):
    """Partes del motor que no necesitan entrenar (rápidas) y una proyección real con Prophet."""

    @staticmethod
    def serie(dias, fin=date(2026, 10, 30)):
        fechas = pd.date_range(end=pd.Timestamp(fin), periods=dias, freq='D')
        valores = np.where(fechas.dayofweek >= 4, 30.0, 20.0)  # viernes a domingo se vende más
        return pd.Series(valores, index=fechas)

    def test_nivel_segun_historia(self):
        self.assertEqual(proyeccion.nivel(self.serie(30)), 'estimado')
        self.assertEqual(proyeccion.nivel(self.serie(100)), 'semanal')
        self.assertEqual(proyeccion.nivel(self.serie(400)), 'anual')
        self.assertEqual(proyeccion.nivel(pd.Series(dtype=float)), 'estimado')

    def test_dias_sin_ventas_no_se_usan(self):
        s = self.serie(14)
        abierto = pd.Series(s.index.dayofweek < 5, index=s.index)  # sábado y domingo sin tickets
        marcada = proyeccion.marcar_cerrados(s, abierto)
        self.assertTrue(marcada[s.index.dayofweek >= 5].isna().all())
        self.assertFalse(marcada[s.index.dayofweek < 5].isna().any())

    def test_estimado_se_reparte_en_los_dias_abiertos(self):
        desde = pd.Timestamp('2026-11-02')  # lunes
        cerrados = {date(2026, 11, 7), date(2026, 11, 8)}
        p = proyeccion.proyectar_estimado(Decimal('50'), desde, 7, cerrados, dias_abiertos_semana=5)
        self.assertAlmostEqual(p['yhat'].sum(), 50.0)
        self.assertEqual(p['yhat'].iloc[0], 10.0)
        self.assertEqual(p.loc['2026-11-07', 'yhat'], 0.0)

    def test_validacion_con_poca_historia_queda_sin_evaluar(self):
        self.assertTrue(proyeccion.validar(self.serie(40)).empty)  # antes fallaba con un local nuevo

    def test_proyeccion_pone_cero_en_dias_cerrados(self):
        s = self.serie(120)
        modelo = proyeccion.entrenar(s, muestras_incertidumbre=0)
        desde = s.index.max() + pd.Timedelta(days=1)
        cerrado = (desde + pd.Timedelta(days=2)).date()
        p = proyeccion.proyectar_corregido(modelo, s, desde, 7, {cerrado})
        self.assertEqual(p.loc[pd.Timestamp(cerrado), 'yhat'], 0.0)
        abiertos = p.drop(pd.Timestamp(cerrado))['yhat']
        self.assertTrue(((abiertos > 15) & (abiertos < 35)).all())


class ComprasConPocaHistoriaTests(DatosSigma):
    def test_aviso_de_insumo_critico_sin_sugerencia(self):
        DimInsumo.objects.create(nombre='Salsa nueva', unidad_medida='kg', costo_unitario=Decimal('900'), es_critico=True)
        self.client.force_login(self.encargado)
        r = self.client.get(reverse('dashboard:sugerencias'))
        self.assertContains(r, '1 insumo sin sugerencia')
        self.assertContains(r, 'Salsa nueva')
        self.assertContains(r, 'Pídele al administrador')

    def test_insumo_estimado_se_marca_como_estimado(self):
        PrediccionDemanda.objects.filter(insumo=self.tomate).update(version_modelo='estimado-admin')
        self.client.force_login(self.encargado)
        r = self.client.get(reverse('dashboard:sugerencias'))
        self.assertContains(r, '>Estimado<')


class InsumosSinRevisarTests(DatosSigma):
    """Issue #3: los insumos nuevos que crea el ETL quedan sin revisar y SIGMA avisa hasta que alguien los configure."""

    def setUp(self):
        super().setUp()
        self.admin.is_staff = True
        self.admin.save()
        # Así lo crea el ETL: sin marcar como crítico y sin revisar
        self.nuevo = DimInsumo.objects.create(nombre='Salsa de ajo', unidad_medida='kg', costo_unitario=Decimal('900'))

    def test_inicio_avisa_insumo_nuevo_con_enlace_al_panel(self):
        self.client.force_login(self.admin)
        r = self.client.get(reverse('dashboard:inicio'))
        self.assertContains(r, '1 insumo nuevo sin revisar')
        self.assertContains(r, 'Salsa de ajo')
        self.assertContains(r, '?revisado__exact=0')

    def test_encargado_ve_el_aviso_sin_enlace(self):
        self.client.force_login(self.encargado)
        r = self.client.get(reverse('dashboard:inicio'))
        self.assertContains(r, 'Pídele al administrador que los revise')
        self.assertNotContains(r, '?revisado__exact=0')

    def test_panel_avisa_y_explica_las_columnas(self):
        self.client.force_login(self.admin)
        self.assertContains(self.client.get('/admin/'), '1 insumo nuevo sin revisar')
        r = self.client.get('/admin/dashboard/diminsumo/')
        self.assertContains(r, '¿Qué significa cada columna?')
        self.assertContains(r, 'SIGMA proyecta su consumo y lo muestra en Compras')

    def test_guardar_en_el_panel_lo_marca_como_revisado(self):
        self.client.force_login(self.admin)
        r = self.client.post(f'/admin/dashboard/diminsumo/{self.nuevo.pk}/change/', {
            'es_critico': 'on', 'stock_minimo': '2', 'vida_util_dias': '10', 'consumo_semanal_estimado': '3', '_save': 'Guardar'})
        self.assertEqual(r.status_code, 302)
        self.nuevo.refresh_from_db()
        self.assertTrue(self.nuevo.revisado)
        self.assertTrue(self.nuevo.es_critico)
        self.assertNotContains(self.client.get(reverse('dashboard:inicio')), 'sin revisar')

    def test_accion_marca_revisado_sin_cambiar_lo_demas(self):
        self.client.force_login(self.admin)
        self.client.post('/admin/dashboard/diminsumo/', {'action': 'marcar_revisados', '_selected_action': [self.nuevo.pk]})
        self.nuevo.refresh_from_db()
        self.assertTrue(self.nuevo.revisado)
        self.assertFalse(self.nuevo.es_critico)


# ---------------------------------------------------------------------------
# Proyección desde la última foto de stock, datos atrasados y botón «Actualizar datos»
# ---------------------------------------------------------------------------

from unittest import mock  # noqa: E402

from django.utils import timezone  # noqa: E402

import proyeccion_bd  # noqa: E402

from .models import EjecucionPipeline, EtlEjecucion  # noqa: E402


class InicioProyeccionTests(DatosSigma):
    def test_parte_el_dia_siguiente_a_la_ultima_venta_si_la_foto_es_de_ese_dia(self):
        desde, fecha_stock = proyeccion_bd.inicio_y_fecha_stock(pd.Timestamp(HOY))
        self.assertEqual(desde, pd.Timestamp(HOY + timedelta(days=1)))
        self.assertEqual(fecha_stock, HOY)

    def test_con_una_foto_mas_nueva_parte_ese_dia_y_usa_su_stock(self):
        # El ETL corrió dos días después de la última venta: no se sugiere para días que ya pasaron
        nueva = HOY + timedelta(days=2)
        fecha(nueva)
        FactStockDiario.objects.create(fecha_id=nueva, insumo=self.pan, cantidad_disponible=Decimal('5'), valor_stock=750)
        FactCompra.objects.create(fecha_id=nueva, insumo=self.pan, cantidad=Decimal('30'), costo_unitario=Decimal('150'),
                                  costo_total=Decimal('4500'))
        desde, fecha_stock = proyeccion_bd.inicio_y_fecha_stock(pd.Timestamp(HOY))
        self.assertEqual(desde, pd.Timestamp(nueva))
        self.assertEqual(fecha_stock, nueva)
        # La recepción de ese día ya cuenta en el stock que se resta a la compra
        self.assertEqual(proyeccion_bd.stock_al_cierre(fecha_stock)[self.pan.insumo_id], 35.0)


class DatosAtrasadosTests(DatosSigma):
    def etl(self, dias_atras):
        fin = timezone.now() - timedelta(days=dias_atras)
        EtlEjecucion.objects.create(inicio=fin - timedelta(minutes=1), fin=fin, estado='OK')

    def test_avisa_si_el_etl_no_corre_hace_mas_de_un_dia(self):
        self.etl(3)
        self.client.force_login(self.admin)
        self.assertContains(self.client.get(reverse('dashboard:inicio')), 'Los datos podrían estar atrasados')
        self.client.force_login(self.encargado)
        r = self.client.get(reverse('dashboard:sugerencias'))
        self.assertContains(r, 'Los datos podrían estar atrasados')
        self.assertContains(r, 'Avísale al administrador')

    def test_no_avisa_si_el_etl_corrio_hoy(self):
        self.etl(0)
        self.client.force_login(self.admin)
        self.assertNotContains(self.client.get(reverse('dashboard:inicio')), 'Los datos podrían estar atrasados')

    def test_compras_muestra_los_dias_que_cubre(self):
        self.client.force_login(self.admin)
        r = self.client.get(reverse('dashboard:sugerencias'))
        self.assertEqual(r.context['cubre'], (HOY + timedelta(days=1), HOY + timedelta(days=7)))


@mock.patch('dashboard.views.subprocess.Popen')
class ActualizarDatosTests(DatosSigma):
    url = reverse('dashboard:actualizar_datos')

    def test_administrador_lanza_la_actualizacion_en_segundo_plano(self, popen):
        self.client.force_login(self.admin)
        r = self.client.post(self.url)
        self.assertRedirects(r, reverse('dashboard:inicio'))
        registro = EjecucionPipeline.objects.get()
        self.assertEqual((registro.estado, registro.usuario), ('EN_CURSO', self.admin))
        comando = popen.call_args.args[0]
        self.assertTrue(comando[1].endswith('pipeline.py'))
        self.assertEqual(comando[2:], ['--registro', str(registro.pk)])
        self.assertTrue(BitacoraAccion.objects.filter(accion='datos_actualizados').exists())
        # Mientras corre: Inicio lo dice, se recarga sola y el botón queda desactivado
        r = self.client.get(reverse('dashboard:inicio'))
        self.assertContains(r, 'Actualizando los datos…')
        self.assertContains(r, 'http-equiv="refresh"')
        self.assertContains(r, 'Actualizando…</button>')

    def test_no_lanza_dos_a_la_vez(self, popen):
        EjecucionPipeline.objects.create(inicio=timezone.now())
        self.client.force_login(self.admin)
        self.client.post(self.url)
        self.assertEqual(EjecucionPipeline.objects.count(), 1)
        popen.assert_not_called()

    def test_una_actualizacion_colgada_no_bloquea(self, popen):
        EjecucionPipeline.objects.create(inicio=timezone.now() - timedelta(hours=2))
        self.client.force_login(self.admin)
        self.client.post(self.url)
        self.assertEqual(EjecucionPipeline.objects.count(), 2)
        popen.assert_called_once()

    def test_solo_administrador_y_solo_post(self, popen):
        self.client.force_login(self.encargado)
        self.assertEqual(self.client.post(self.url).status_code, 403)
        self.assertNotContains(self.client.get(reverse('dashboard:inicio')), 'Actualizar datos')
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(self.url).status_code, 405)
        popen.assert_not_called()

    def test_inicio_muestra_cuanto_demoro(self, popen):
        ahora = timezone.now()
        EjecucionPipeline.objects.create(inicio=ahora - timedelta(seconds=50), fin_etl=ahora - timedelta(seconds=44),
                                         fin=ahora, estado='OK')
        self.client.force_login(self.admin)
        r = self.client.get(reverse('dashboard:inicio'))
        self.assertContains(r, 'Datos actualizados en 50 segundos')
        self.assertContains(r, '6 s copiando desde Odoo y 44 s calculando la proyección')
        self.assertNotContains(r, 'http-equiv="refresh"')


class PipelineTests(TestCase):
    """scripts/pipeline.py: anota cuánto demora cada paso y se detiene si uno falla."""

    def setUp(self):
        import pipeline
        self.pipeline = pipeline
        self.registro = EjecucionPipeline.objects.create(inicio=timezone.now())

    def test_termina_bien(self):
        pasos = [('uno', ['-c', 'print(1)']), ('dos', ['-c', 'print(2)'])]
        self.assertEqual(self.pipeline.ejecutar(self.registro, pasos), 0)
        self.registro.refresh_from_db()
        self.assertEqual(self.registro.estado, 'OK')
        self.assertIsNotNone(self.registro.fin_etl)
        self.assertIsNotNone(self.registro.duracion)

    def test_se_detiene_si_falla_un_paso(self):
        pasos = [('Datos desde Odoo', ['-c', 'import sys; print("sin conexión"); sys.exit(1)']), ('dos', ['-c', 'print(2)'])]
        self.assertEqual(self.pipeline.ejecutar(self.registro, pasos), 1)
        self.registro.refresh_from_db()
        self.assertEqual(self.registro.estado, 'ERROR')
        self.assertIn('Falló «Datos desde Odoo»', self.registro.mensaje)
        self.assertIn('sin conexión', self.registro.mensaje)
        self.assertIsNone(self.registro.fin_etl)
