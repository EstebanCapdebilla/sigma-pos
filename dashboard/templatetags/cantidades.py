"""Filtros para mostrar cantidades limpias en las plantillas. Los usa la página de Compras."""
import math

from django import template
from django.template.defaultfilters import floatformat
from django.utils.html import format_html

register = template.Library()


@register.filter
def cantidad(valor, unidad):
    """Muestra una cantidad con su unidad. Lo que se cuenta por unidad (u) se redondea hacia arriba,
    porque no se compra medio pan; al pasar el cursor se ve el valor con decimales.
    Los kilos y litros se dejan con un decimal: 0,2 kg de tocino no debe convertirse en 1 kg."""
    if valor is None or valor == '':
        return '—'
    exacto = f'{floatformat(valor, 1)} {unidad}'
    if unidad != 'u':
        return exacto
    return format_html('<span title="{}">{} {}</span>', exacto, math.ceil(float(valor)), unidad)
