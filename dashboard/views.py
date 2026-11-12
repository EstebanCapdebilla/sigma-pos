import calendar
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation

from django.contrib import messages
from django.db.models import Avg, Count, Max, Min, Sum
from django.db.models.functions import ExtractHour
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from .models import (
    DimFecha,
    DimInsumo,
    EtlEjecucion,
    FactCompra,
    FactConsumoInsumo,
    FactMerma,
    FactStockDiario,
    FactVenta,
    FactVentaDetalle,
    MetricaModelo,
    PrediccionDemanda,
    SugerenciaCompra,
)

# ---------------------------------------------------------------------------
# Página de Inicio: resumen del local
#
# Una "vista" es la función que recibe la visita a una página, busca los datos
# y se los entrega a una plantilla HTML para que los muestre.
# ---------------------------------------------------------------------------

# Meta de error del pronóstico según el KPI-2 del informe (MAPE menor a 20 %).
META_ERROR = 20

# Error ideal según el mismo KPI-2 (MAPE menor a 15 %). Se usa para la confianza:
# bajo 15 % es Alta, de 15 % a menos de 20 % es Media y desde 20 % es Baja.
ERROR_IDEAL = 15

# Se avisa si un insumo alcanza para esta cantidad de días o menos. Es un valor
# provisional: dim_insumo no guarda cada cuánto se compra cada insumo, así que
# todavía no se puede calcular si se acabará "antes de la próxima compra".
DIAS_ALERTA = 2

# Días que se pide comprar en la tarjeta y en las alertas.
HORIZONTE_INICIO = 7


def pesos(valor):
    """Escribe un monto al estilo chileno, con punto en los miles: 614000 -> 614.000."""
    return f'{valor:,.0f}'.replace(',', '.')


def resumen_ventas(fecha_ref):
    """Tarjeta de ventas: total del último día con datos y el mismo día de la semana anterior."""
    fecha_anterior = fecha_ref - timedelta(days=7)
    total = FactVenta.objects.filter(fecha=fecha_ref).aggregate(t=Sum('total_venta'))['t'] or 0
    anterior = FactVenta.objects.filter(fecha=fecha_anterior).aggregate(t=Sum('total_venta'))['t'] or 0
    cambio = float((total - anterior) / anterior * 100) if anterior else None
    return {
        'total': pesos(total),
        'fecha_anterior': fecha_anterior,
        'cambio': abs(cambio) if cambio is not None else None,
        'sube': cambio is not None and cambio > 0,
        'igual': cambio is not None and round(cambio) == 0,
    }


def resumen_merma(fecha_ref):
    """Tarjeta de merma: pesos perdidos este mes, contra los mismos días del mes anterior."""
    inicio_mes = fecha_ref.replace(day=1)
    fin_mes_anterior = inicio_mes - timedelta(days=1)
    inicio_anterior = fin_mes_anterior.replace(day=1)
    # Si este mes va en el día 31 y el anterior tiene 30, se compara hasta el 30
    ultimo_dia = min(fecha_ref.day, calendar.monthrange(inicio_anterior.year, inicio_anterior.month)[1])
    total = (FactMerma.objects.filter(fecha__gte=inicio_mes, fecha__lte=fecha_ref)
             .aggregate(t=Sum('costo_total'))['t'] or 0)
    anterior = (FactMerma.objects.filter(fecha__gte=inicio_anterior, fecha__lte=inicio_anterior.replace(day=ultimo_dia))
                .aggregate(t=Sum('costo_total'))['t'] or 0)
    return {
        'total': pesos(total),
        'mes_anterior': inicio_anterior,
        'diferencia': pesos(abs(total - anterior)),
        'bajo': total < anterior,  # en la merma, bajar es una buena noticia
        'igual': total == anterior,
    }


def resumen_error():
    """Tarjeta de error: promedio de la última evaluación del modelo, contra repetir la semana anterior."""
    # Se filtra también por versión para no mezclar modelos evaluados con los mismos datos
    ultima = MetricaModelo.objects.order_by('-metrica_id').first()
    if ultima is None:
        return None
    promedios = MetricaModelo.objects.filter(
        fecha_evaluacion=ultima.fecha_evaluacion, version_modelo=ultima.version_modelo,
    ).aggregate(error=Avg('mape'), referencia=Avg('mape_referencia'))
    promedios['meta'] = META_ERROR
    promedios['cumple'] = promedios['error'] < META_ERROR
    return promedios


def dias_que_alcanza(stock, consumo_por_dia):
    """Resta el consumo proyectado día a día y cuenta cuántos días completos cubre el stock."""
    restante = float(stock)
    dias = 0
    for consumo in consumo_por_dia:
        if restante < consumo:
            break
        restante -= consumo
        dias += 1
    return dias


def armar_alerta(sugerencia, dias, cubre_todo):
    """Traduce los números de un insumo a un aviso simple; devuelve None si no hay nada que avisar."""
    if sugerencia.stock_actual >= sugerencia.stock_minimo and dias > DIAS_ALERTA:
        return None
    if sugerencia.stock_actual == 0:
        nivel, mensaje = 'urgente', 'Sin stock'
    elif dias == 0:
        nivel, mensaje = 'urgente', 'No alcanza para un día completo'
    elif dias == 1:
        nivel, mensaje = 'urgente', 'Alcanza para 1 día'
    elif dias == 2:
        nivel, mensaje = 'atencion', 'Alcanza para 2 días'
    else:
        duracion = f'más de {dias}' if cubre_todo else dias
        nivel, mensaje = 'atencion', f'Bajo el mínimo · alcanza para {duracion} días'
    return {
        'insumo_id': sugerencia.insumo_id,
        'nombre': sugerencia.insumo.nombre,
        'unidad': sugerencia.insumo.unidad_medida,
        'stock': sugerencia.stock_actual,
        'minimo': sugerencia.stock_minimo,
        'comprar': sugerencia.cantidad_final,
        'nivel': nivel,
        'mensaje': mensaje,
        'dias': dias,
    }


def insumos_y_alertas():
    """Cuenta los insumos por comprar y arma la lista de avisos a partir de la última proyección.

    Se usa stock_actual de la sugerencia (stock al cierre del día) y no fact_stock_diario,
    porque esa foto es de las 04:00 y todavía no incluye lo vendido ese día.
    """
    generacion = SugerenciaCompra.objects.aggregate(g=Max('fecha_generacion'))['g']
    if generacion is None:
        return {'por_comprar': 0, 'total': 0}, [], None

    # Consumo proyectado de cada insumo, ordenado por día
    consumo = defaultdict(list)
    for p in (PrediccionDemanda.objects.filter(fecha_generacion=generacion).order_by('fecha_objetivo')
              .values('insumo_id', 'cantidad_predicha')):
        consumo[p['insumo_id']].append(float(p['cantidad_predicha']))

    sugerencias = list(SugerenciaCompra.objects.filter(fecha_generacion=generacion, horizonte_dias=HORIZONTE_INICIO)
                       .select_related('insumo'))
    alertas = []
    for s in sugerencias:
        dias = dias_que_alcanza(s.stock_actual, consumo[s.insumo_id])
        alerta = armar_alerta(s, dias, dias == len(consumo[s.insumo_id]))
        if alerta:
            alertas.append(alerta)
    # Primero lo que se acaba antes y, dentro de eso, lo que ya no tiene stock
    alertas.sort(key=lambda a: (a['dias'], a['stock'] > 0, a['nombre']))

    compras = {
        'por_comprar': sum(1 for s in sugerencias if s.cantidad_final > 0 and s.estado != 'comprada'),
        'total': len(sugerencias),
    }
    return compras, alertas, generacion


def inicio(request):
    """Página principal: reúne las cuatro tarjetas, los avisos y el estado de los datos.

    La fecha de referencia es el último día con ventas y no la fecha real del computador:
    los datos de prueba están congelados y así la página siempre muestra información.
    """
    fecha_ref = FactVenta.objects.aggregate(f=Max('fecha'))['f']
    if fecha_ref is None:
        return render(request, 'dashboard/inicio.html', {'sin_datos': True})

    compras, alertas, generacion = insumos_y_alertas()
    return render(request, 'dashboard/inicio.html', {
        'fecha_ref': fecha_ref,
        'ventas': resumen_ventas(fecha_ref),
        'merma': resumen_merma(fecha_ref),
        'compras': compras,
        'horizonte': HORIZONTE_INICIO,
        'error': resumen_error(),
        'alertas': alertas,
        'ultima_proyeccion': generacion,
        'ultimo_etl': EtlEjecucion.objects.order_by('-inicio').first(),
    })


# ---------------------------------------------------------------------------
# Página de Compras: tabla de sugerencias y detalle de cada insumo
# ---------------------------------------------------------------------------

def datos_grafico(insumo, pred):
    """Prepara el gráfico de un insumo: últimas 4 semanas de consumo real + 2 semanas proyectadas."""
    inicio_grafico = pred[0].fecha_objetivo - timedelta(days=28)
    real = (FactConsumoInsumo.objects.filter(insumo=insumo, fecha__gte=inicio_grafico, fecha__lt=pred[0].fecha_objetivo)
            .values('fecha').annotate(total=Sum('cantidad_consumida')).order_by('fecha'))
    real = {r['fecha']: float(r['total']) for r in real}
    dias_real = [inicio_grafico + timedelta(days=i) for i in range(28)]
    return {
        'etiquetas': [d.strftime('%d-%m') for d in dias_real] + [p.fecha_objetivo.strftime('%d-%m') for p in pred],
        'real': [real.get(d, 0.0) for d in dias_real] + [None] * len(pred),
        'proyeccion': [None] * 28 + [float(p.cantidad_predicha) for p in pred],
        'minimo': [None] * 28 + [float(p.limite_inferior) for p in pred],
        'maximo': [None] * 28 + [float(p.limite_superior) for p in pred],
        'unidad': insumo.unidad_medida,
    }


def nivel_confianza(error):
    """Traduce el error promedio de las pruebas a una palabra, usando las metas del KPI-2 del informe."""
    if error is None:
        return 'sin-evaluar', 'Sin evaluar'
    if error < ERROR_IDEAL:
        return 'alta', 'Alta'
    if error < META_ERROR:
        return 'media', 'Media'
    return 'baja', 'Baja'


def filas_sugerencias(fecha_ref):
    """Arma una fila por insumo con lo que se usó, lo proyectado, la compra sugerida y la confianza.

    Una proyección a futuro todavía no tiene error real: recién se conoce cuando pasan esos días.
    Por eso, para "esta predicción" se muestra su margen, calculado con el rango probable del modelo.
    Es aproximado y tiende a ser amplio, porque suma los rangos de cada día.
    """
    generacion = SugerenciaCompra.objects.aggregate(g=Max('fecha_generacion'))['g']
    if generacion is None:
        return [], None

    predicciones = defaultdict(list)
    for p in PrediccionDemanda.objects.filter(fecha_generacion=generacion).order_by('fecha_objetivo'):
        predicciones[p.insumo_id].append(p)

    # Lo realmente consumido en los últimos 7 días con datos
    usado = dict(FactConsumoInsumo.objects.filter(fecha__gt=fecha_ref - timedelta(days=7), fecha__lte=fecha_ref)
                 .values_list('insumo_id').annotate(total=Sum('cantidad_consumida')))

    # Última evaluación de cada insumo (error promedio de las pruebas con semanas pasadas)
    metricas = {}
    for m in MetricaModelo.objects.order_by('insumo_id', '-metrica_id'):
        metricas.setdefault(m.insumo_id, m)

    filas = []
    for s in (SugerenciaCompra.objects.filter(fecha_generacion=generacion, horizonte_dias=HORIZONTE_INICIO)
              .select_related('insumo')):
        pred = predicciones[s.insumo_id]
        # La sugerencia de un perecible cubre solo los días que dura, no los 7 completos
        dias_cubiertos = min(HORIZONTE_INICIO, s.insumo.vida_util_dias or HORIZONTE_INICIO)
        tramo = pred[:dias_cubiertos]
        proyectado = sum(float(p.cantidad_predicha) for p in tramo)
        rango_bajo = sum(float(p.limite_inferior) for p in tramo)
        rango_alto = sum(float(p.limite_superior) for p in tramo)
        metrica = metricas.get(s.insumo_id)
        clase, confianza = nivel_confianza(metrica.mape if metrica else None)
        filas.append({
            'insumo': s.insumo,
            'usado': usado.get(s.insumo_id, 0),
            'proyectado': s.demanda_proyectada,
            'dias_cubiertos': dias_cubiertos,
            'stock': s.stock_actual,
            'minimo': s.stock_minimo,
            'sugerencia_id': s.sugerencia_id,
            'sugerida': s.cantidad_sugerida,
            'ajustada': s.cantidad_ajustada,
            'estado': s.estado,
            'comprar': s.cantidad_final,
            'clase_confianza': clase,
            'confianza': confianza,
            'error': metrica.mape if metrica else None,
            'referencia': metrica.mape_referencia if metrica else None,
            'rango_bajo': rango_bajo,
            'rango_alto': rango_alto,
            'margen': (rango_alto - rango_bajo) / 2 / proyectado * 100 if proyectado > 0 else None,
            'dias_alcanza': dias_que_alcanza(s.stock_actual, [float(p.cantidad_predicha) for p in pred]),
            'cubre_todo': dias_que_alcanza(s.stock_actual, [float(p.cantidad_predicha) for p in pred]) == len(pred),
        })
    filas.sort(key=lambda f: (f['dias_alcanza'], f['stock'] > 0, f['insumo'].nombre))  # lo más urgente primero
    return filas, generacion


def sugerencias(request):
    """Página de Compras: tabla de sugerencias. Si la dirección trae ?insumo=ID, agrega su detalle y gráfico."""
    fecha_ref = FactVenta.objects.aggregate(f=Max('fecha'))['f']
    filas, generacion = filas_sugerencias(fecha_ref) if fecha_ref else ([], None)
    if not filas:
        return render(request, 'dashboard/sugerencias.html', {'sin_datos': True})

    # Busca el insumo pedido; si el número no es válido, la página se muestra sin detalle
    detalle, grafico, comprar_14 = None, None, None
    try:
        insumo_id = int(request.GET.get('insumo', ''))
    except ValueError:
        insumo_id = None
    for f in filas:
        if f['insumo'].insumo_id == insumo_id:
            detalle = f
            pred = list(PrediccionDemanda.objects.filter(fecha_generacion=generacion, insumo_id=insumo_id)
                        .order_by('fecha_objetivo'))
            grafico = datos_grafico(f['insumo'], pred)
            comprar_14 = (SugerenciaCompra.objects.filter(fecha_generacion=generacion, insumo_id=insumo_id, horizonte_dias=14)
                          .values_list('cantidad_sugerida', flat=True).first())

    return render(request, 'dashboard/sugerencias.html', {
        'fecha_ref': fecha_ref,
        'generacion': generacion,
        'horizonte': HORIZONTE_INICIO,
        'filas': filas,
        'detalle': detalle,
        'grafico': grafico,
        'comprar_14': comprar_14,
    })


@require_POST
def ajustar_sugerencia(request, sugerencia_id):
    """Guarda lo que decide el administrador. Solo acepta envíos del formulario, nunca una simple visita.

    Marcar como comprada no cambia el stock: este sube cuando la compra se recibe en Odoo.
    Falta guardar quién hizo el cambio, porque todavía no hay inicio de sesión.
    """
    sugerencia = get_object_or_404(SugerenciaCompra, pk=sugerencia_id)
    accion = request.POST.get('accion')
    if accion == 'guardar':
        try:
            cantidad = Decimal(request.POST.get('cantidad', '').strip().replace(',', '.'))
            if not cantidad.is_finite() or cantidad < 0 or cantidad >= Decimal('1000000000'):
                raise InvalidOperation
        except InvalidOperation:
            messages.error(request, 'Escribe una cantidad válida, igual o mayor que 0.')
        else:
            sugerencia.cantidad_ajustada = round(cantidad, 3)
            if sugerencia.estado == 'pendiente':
                sugerencia.estado = 'ajustada'
            sugerencia.save(update_fields=['cantidad_ajustada', 'estado'])
            messages.success(request, 'Cantidad guardada.')
    elif accion == 'comprada':
        sugerencia.estado = 'comprada'
        sugerencia.save(update_fields=['estado'])
        messages.success(request, 'Marcada como comprada. El stock subirá cuando la compra se reciba en Odoo.')
    elif accion == 'deshacer':
        sugerencia.cantidad_ajustada = None
        sugerencia.estado = 'pendiente'
        sugerencia.save(update_fields=['cantidad_ajustada', 'estado'])
        messages.success(request, 'Se volvió a la cantidad sugerida.')
    return redirect(f"{reverse('dashboard:sugerencias')}?insumo={sugerencia.insumo_id}#detalle")


# ---------------------------------------------------------------------------
# Página de Compras V2: copia de prueba con los cambios de la iteración (matriz de cambios C-01 a C-05).
# Usa los mismos datos que /compras/, pero no modifica las sugerencias guardadas ni la página original.
# ---------------------------------------------------------------------------

# C-03: lo que debe hacer el administrador según el nivel de confianza
ACCION_CONFIANZA = {
    'alta': 'Puedes comprar esto',
    'media': 'Revísalo antes de comprar',
    'baja': 'Decide tú',
    'sin-evaluar': 'Decide tú',
}


def sugerida_v2(sugerencia):
    """C-02: compra sugerida con stock mínimo limitado para insumos que duran menos que el horizonte.

    La V1 ya calcula la demanda solo para los días que dura el insumo, pero suma el stock mínimo completo.
    En un pan que dura 2 días eso sobrecompra, así que aquí el mínimo no supera lo que se gasta en un día.
    Devuelve el stock mínimo usado y la cantidad sugerida.
    """
    minimo = sugerencia.stock_minimo
    vida_util = sugerencia.insumo.vida_util_dias
    if vida_util and vida_util < sugerencia.horizonte_dias:
        gasto_diario = sugerencia.demanda_proyectada / vida_util  # la demanda guardada cubre vida_util días
        minimo = min(minimo, gasto_diario)
    return minimo, max(Decimal('0'), sugerencia.demanda_proyectada + minimo - sugerencia.stock_actual)


def sugerencias_v2(request):
    """Página de Compras V2 en /compras-v2/. Reutiliza las filas de la V1 y les aplica los cambios C-02 y C-03."""
    fecha_ref = FactVenta.objects.aggregate(f=Max('fecha'))['f']
    filas, generacion = filas_sugerencias(fecha_ref) if fecha_ref else ([], None)
    if not filas:
        return render(request, 'dashboard/sugerencias_v2.html', {'sin_datos': True})

    sugerencias_7 = {s.sugerencia_id: s for s in SugerenciaCompra.objects.filter(
        sugerencia_id__in=[f['sugerencia_id'] for f in filas]).select_related('insumo')}
    for f in filas:
        minimo, sugerida = sugerida_v2(sugerencias_7[f['sugerencia_id']])
        f['minimo'] = minimo
        f['sugerida'] = sugerida
        f['comprar'] = sugerida if f['ajustada'] is None else f['ajustada']
        f['compra_frecuente'] = bool(f['insumo'].vida_util_dias and f['insumo'].vida_util_dias < HORIZONTE_INICIO)
        f['accion_confianza'] = ACCION_CONFIANZA[f['clase_confianza']]

    detalle, grafico, comprar_14 = None, None, None
    try:
        insumo_id = int(request.GET.get('insumo', ''))
    except ValueError:
        insumo_id = None
    for f in filas:
        if f['insumo'].insumo_id == insumo_id:
            detalle = f
            pred = list(PrediccionDemanda.objects.filter(fecha_generacion=generacion, insumo_id=insumo_id)
                        .order_by('fecha_objetivo'))
            grafico = datos_grafico(f['insumo'], pred)
            sugerencia_14 = (SugerenciaCompra.objects.filter(fecha_generacion=generacion, insumo_id=insumo_id, horizonte_dias=14)
                             .select_related('insumo').first())
            comprar_14 = sugerida_v2(sugerencia_14)[1] if sugerencia_14 else None

    return render(request, 'dashboard/sugerencias_v2.html', {
        'fecha_ref': fecha_ref,
        'generacion': generacion,
        'horizonte': HORIZONTE_INICIO,
        'filas': filas,
        'detalle': detalle,
        'grafico': grafico,
        'comprar_14': comprar_14,
    })


@require_POST
def ajustar_sugerencia_v2(request, sugerencia_id):
    """Guarda el formulario con la misma lógica de la V1 y vuelve a la página V2."""
    ajustar_sugerencia(request, sugerencia_id)
    sugerencia = get_object_or_404(SugerenciaCompra, pk=sugerencia_id)
    return redirect(f"{reverse('dashboard:sugerencias_v2')}?insumo={sugerencia.insumo_id}#detalle")


# ---------------------------------------------------------------------------
# Página de Inventario: stock, cobertura y quiebres
# ---------------------------------------------------------------------------

DIAS_QUIEBRES = 30  # periodo que se revisa para contar los días sin stock
DIAS_EVOLUCION = 56  # el gráfico muestra las últimas 8 semanas
CASI_CERO = Decimal('0.0005')  # evita contar como stock un resto mínimo por decimales


def stock_cierre_por_dia(desde, hasta):
    """Stock al final de cada día: foto de las 04:00 + compras − consumo − mermas.

    Es el dato que usa el KPI-3. No detecta si un insumo se agotó durante el día
    y después se compró más, porque solo mira cómo terminó cada jornada.
    """
    rango = {'fecha__gte': desde, 'fecha__lte': hasta}
    cierre = {(s['fecha'], s['insumo_id']): s['cantidad_disponible']
              for s in FactStockDiario.objects.filter(**rango).values('fecha', 'insumo_id', 'cantidad_disponible')}
    for modelo, campo, signo in ((FactCompra, 'cantidad', 1), (FactConsumoInsumo, 'cantidad_consumida', -1), (FactMerma, 'cantidad', -1)):
        for f in modelo.objects.filter(**rango).values('fecha', 'insumo_id').annotate(total=Sum(campo)):
            clave = (f['fecha'], f['insumo_id'])
            if clave in cierre:
                cierre[clave] += signo * f['total']
    return {clave: max(valor, Decimal(0)) for clave, valor in cierre.items()}


def dias_de_cobertura(insumo, stock, proyeccion, promedio_reciente):
    """Días que alcanza el stock. Los insumos sin proyección usan su consumo de los últimos 14 días."""
    if proyeccion:
        dias = dias_que_alcanza(stock, proyeccion)
        return {'dias': dias, 'mas_de': dias == len(proyeccion), 'estimado': False}
    if promedio_reciente:
        return {'dias': int(float(stock) / promedio_reciente), 'mas_de': False, 'estimado': True}
    return {'dias': None, 'mas_de': False, 'estimado': True}


def inventario(request):
    """Tabla de insumos con estado y cobertura. Si la dirección trae ?insumo=ID, agrega su gráfico."""
    fecha_ref = FactStockDiario.objects.aggregate(f=Max('fecha'))['f']
    if fecha_ref is None:
        return render(request, 'dashboard/inventario.html', {'sin_datos': True})

    inicio_quiebres = fecha_ref - timedelta(days=DIAS_QUIEBRES - 1)
    cierre = stock_cierre_por_dia(inicio_quiebres, fecha_ref)
    dias_clave = set(DimFecha.objects.filter(fecha__gte=inicio_quiebres, fecha__lte=fecha_ref)
                     .exclude(dia_semana__in=[1, 2, 3, 4, 7], es_quincena=False).values_list('fecha', flat=True))

    generacion = PrediccionDemanda.objects.aggregate(g=Max('fecha_generacion'))['g']
    proyeccion = defaultdict(list)
    for p in PrediccionDemanda.objects.filter(fecha_generacion=generacion).order_by('fecha_objetivo').values('insumo_id', 'cantidad_predicha'):
        proyeccion[p['insumo_id']].append(float(p['cantidad_predicha']))
    consumo_14 = dict(FactConsumoInsumo.objects.filter(fecha__gt=fecha_ref - timedelta(days=14), fecha__lte=fecha_ref)
                      .values_list('insumo_id').annotate(total=Sum('cantidad_consumida')))

    filas = []
    for i in DimInsumo.objects.all():
        stock = cierre.get((fecha_ref, i.insumo_id), Decimal(0))
        if stock < CASI_CERO:
            clase, estado, orden = 'urgente', 'Agotado', 0
        elif stock < i.stock_minimo:
            clase, estado, orden = 'atencion', 'Bajo', 1
        else:
            clase, estado, orden = 'alta', 'Suficiente', 2
        sin_stock = [d for d in cierre if d[1] == i.insumo_id and cierre[d] < CASI_CERO]
        cobertura = dias_de_cobertura(i, stock, proyeccion.get(i.insumo_id), float(consumo_14.get(i.insumo_id, 0)) / 14)
        filas.append({
            'insumo': i, 'stock': stock, 'clase': clase, 'estado': estado, 'orden': orden, 'cobertura': cobertura,
            'sin_stock': len(sin_stock), 'sin_stock_clave': sum(1 for d in sin_stock if d[0] in dias_clave),
        })
    filas.sort(key=lambda f: (f['orden'], f['cobertura']['dias'] if f['cobertura']['dias'] is not None else 9999, f['insumo'].nombre))

    # Detalle: stock de cierre de las últimas 8 semanas, junto a su mínimo
    detalle, grafico = None, None
    try:
        insumo_id = int(request.GET.get('insumo', ''))
    except ValueError:
        insumo_id = None
    detalle = next((f for f in filas if f['insumo'].insumo_id == insumo_id), None)
    if detalle:
        desde = fecha_ref - timedelta(days=DIAS_EVOLUCION - 1)
        historia = stock_cierre_por_dia(desde, fecha_ref)
        dias = [desde + timedelta(days=n) for n in range(DIAS_EVOLUCION)]
        grafico = {
            'etiquetas': [d.strftime('%d-%m') for d in dias],
            'stock': [float(historia.get((d, insumo_id), 0)) for d in dias],
            'minimo': [float(detalle['insumo'].stock_minimo)] * len(dias),
            'unidad': detalle['insumo'].unidad_medida,
        }

    return render(request, 'dashboard/inventario.html', {
        'fecha_ref': fecha_ref,
        'filas': filas,
        'agotados': sum(1 for f in filas if f['orden'] == 0),
        'bajos': sum(1 for f in filas if f['orden'] == 1),
        'total': len(filas),
        'dias_quiebres': DIAS_QUIEBRES,
        'quiebres_clave': sum(f['sin_stock_clave'] for f in filas if f['insumo'].es_critico),
        'criticos': sum(1 for f in filas if f['insumo'].es_critico),
        'detalle': detalle,
        'grafico': grafico,
    })


# ---------------------------------------------------------------------------
# Página de Ventas: cifras, gráficos y filtro de fechas
# ---------------------------------------------------------------------------

PERIODOS_VENTAS = [(7, 'Últimos 7 días'), (30, 'Últimos 30 días'), (90, 'Últimos 90 días'), (365, 'Último año')]
DIAS_SEMANA = ['Lun', 'Mar', 'Mié', 'Jue', 'Vie', 'Sáb', 'Dom']
CATEGORIAS = {'bebida': 'Bebidas', 'churrasca': 'Churrascas', 'churrasco': 'Churrascos', 'completo': 'Completos',
              'hamburguesa': 'Hamburguesas', 'papas': 'Papas fritas'}
METODOS_PAGO = {'debito': 'Débito', 'efectivo': 'Efectivo', 'transferencia': 'Transferencia', 'credito': 'Crédito', 'tarjeta': 'Tarjeta'}


def rango_ventas(request, primera, ultima):
    """Lee el filtro de la dirección: un periodo fijo o un rango propio. Sin filtro, usa los últimos 30 días."""
    def leer_fecha(nombre):
        try:
            return date.fromisoformat(request.GET.get(nombre, ''))
        except ValueError:
            return None

    desde, hasta = leer_fecha('desde'), leer_fecha('hasta')
    if desde or hasta:
        desde, hasta = max(desde or primera, primera), min(hasta or ultima, ultima)
        if desde > hasta:
            desde, hasta = hasta, desde
        return desde, hasta, None
    try:
        dias = int(request.GET.get('dias', ''))
    except ValueError:
        dias = 0
    dias = dias if dias in dict(PERIODOS_VENTAS) else 30
    return max(ultima - timedelta(days=dias - 1), primera), ultima, dias


def ventas(request):
    """Reúne las cifras del periodo elegido y las prepara para los gráficos."""
    limites = FactVenta.objects.aggregate(primera=Min('fecha'), ultima=Max('fecha'))
    if limites['ultima'] is None:
        return render(request, 'dashboard/ventas.html', {'sin_datos': True})

    desde, hasta, dias_elegidos = rango_ventas(request, limites['primera'], limites['ultima'])
    tickets = FactVenta.objects.filter(fecha__gte=desde, fecha__lte=hasta)
    detalle = FactVentaDetalle.objects.filter(venta__fecha__gte=desde, venta__fecha__lte=hasta)
    resumen = tickets.aggregate(total=Sum('total_venta'), cantidad=Count('pk'))
    total, cantidad = resumen['total'] or 0, resumen['cantidad']

    # Comparación con el periodo anterior de la misma duración
    largo = (hasta - desde).days + 1
    anterior = (FactVenta.objects.filter(fecha__gte=desde - timedelta(days=largo), fecha__lt=desde)
                .aggregate(t=Sum('total_venta'))['t'] or 0)
    cambio = float((total - anterior) / anterior * 100) if anterior else None

    # Venta de cada día, incluidos los días sin ventas, con sus feriados
    por_dia = dict(tickets.values_list('fecha').annotate(t=Sum('total_venta')))
    calendario = list(DimFecha.objects.filter(fecha__gte=desde, fecha__lte=hasta).order_by('fecha'))
    # Promedio por día de la semana: cada día cuenta aunque no haya tenido ventas
    suma_semana, dias_semana = [0.0] * 7, [0] * 7
    for d in calendario:
        suma_semana[d.dia_semana - 1] += float(por_dia.get(d.fecha, 0))
        dias_semana[d.dia_semana - 1] += 1

    por_hora = dict(tickets.annotate(hora=ExtractHour('fecha_hora')).values_list('hora').annotate(n=Count('pk')))
    horas = sorted(por_hora) or []
    productos = list(detalle.values('producto__nombre').annotate(unidades=Sum('cantidad'), total=Sum('subtotal')).order_by('-total')[:10])
    categorias = list(detalle.values('producto__categoria').annotate(total=Sum('subtotal')).order_by('-total'))
    metodos = list(tickets.values('metodo_pago').annotate(n=Count('pk'), total=Sum('total_venta')).order_by('-total'))

    grafico = {
        'dia': {
            'etiquetas': [d.fecha.strftime('%d-%m') for d in calendario],
            'valores': [float(por_dia.get(d.fecha, 0)) for d in calendario],
            'feriados': [d.nombre_feriado if d.es_feriado else '' for d in calendario],
        },
        'hora': {'etiquetas': [f'{h}:00' for h in horas], 'valores': [por_hora[h] for h in horas]},
        'semana': {'etiquetas': DIAS_SEMANA, 'valores': [round(s / n) if n else 0 for s, n in zip(suma_semana, dias_semana)]},
        'categorias': {'etiquetas': [CATEGORIAS.get(c['producto__categoria'], c['producto__categoria']) for c in categorias],
                       'valores': [float(c['total']) for c in categorias]},
    }
    return render(request, 'dashboard/ventas.html', {
        'desde': desde, 'hasta': hasta, 'primera': limites['primera'], 'ultima': limites['ultima'],
        'periodos': PERIODOS_VENTAS, 'dias_elegidos': dias_elegidos,
        'total': pesos(total), 'tickets': pesos(cantidad),
        'ticket_promedio': pesos(total / cantidad) if cantidad else '0',
        'promedio_diario': pesos(total / largo),
        'cambio': abs(cambio) if cambio is not None else None, 'sube': cambio is not None and cambio > 0,
        'igual': cambio is not None and round(cambio) == 0, 'largo': largo,
        'productos': [{**p, 'unidades': pesos(p['unidades']), 'total': pesos(p['total'])} for p in productos],
        'metodos': [{'nombre': METODOS_PAGO.get(m['metodo_pago'], m['metodo_pago'] or 'Sin dato'), 'tickets': pesos(m['n']),
                     'total': pesos(m['total']), 'porcentaje': float(m['total'] / total * 100) if total else 0} for m in metodos],
        'grafico': grafico,
    })


# ---------------------------------------------------------------------------
# Página anterior de proyección (ya no aparece en el menú)
# ---------------------------------------------------------------------------

def proyeccion(request):
    """Última proyección de proyeccion_bd.py: gráfico por insumo y sugerencias de compra."""
    generacion = PrediccionDemanda.objects.aggregate(ultima=Max('fecha_generacion'))['ultima']
    if generacion is None:
        return render(request, 'dashboard/proyeccion.html', {'sin_datos': True})

    predicciones = PrediccionDemanda.objects.filter(fecha_generacion=generacion)
    insumos = DimInsumo.objects.filter(insumo_id__in=predicciones.values('insumo_id')).order_by('nombre')
    try:
        elegido = insumos.get(insumo_id=int(request.GET.get('insumo', '')))
    except (ValueError, DimInsumo.DoesNotExist):
        elegido = insumos.first()

    # Gráfico: últimas 4 semanas de consumo real + 2 semanas proyectadas
    pred = list(predicciones.filter(insumo=elegido).order_by('fecha_objetivo'))
    grafico = datos_grafico(elegido, pred)

    # Tabla de sugerencias: una fila por insumo con los horizontes de 7 y 14 días
    filas = {}
    for s in SugerenciaCompra.objects.filter(fecha_generacion=generacion).select_related('insumo').order_by('insumo__nombre'):
        fila = filas.setdefault(s.insumo_id, {'insumo': s.insumo, 'stock_actual': s.stock_actual, 'stock_minimo': s.stock_minimo})
        fila[f'demanda_{s.horizonte_dias}'] = s.demanda_proyectada
        fila[f'sugerida_{s.horizonte_dias}'] = s.cantidad_sugerida
    metricas = (MetricaModelo.objects.filter(version_modelo=predicciones.first().version_modelo)
                .order_by('insumo_id', '-metrica_id'))
    for m in metricas:
        if m.insumo_id in filas and 'mape' not in filas[m.insumo_id]:
            filas[m.insumo_id]['mape'] = m.mape

    return render(request, 'dashboard/proyeccion.html', {
        'generacion': generacion,
        'desde': pred[0].fecha_objetivo,
        'hasta': pred[-1].fecha_objetivo,
        'insumos': insumos,
        'elegido': elegido,
        'grafico': grafico,
        'sugerencias': list(filas.values()),
    })
