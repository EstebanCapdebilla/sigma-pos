"""Calendario del local: feriados de Chile.

Lo usan el ETL (dim_fecha), el motor predictivo y el generador de datos de prueba.
"""
import calendar

import holidays

_FERIADOS = holidays.Chile(years=range(2020, 2036))


def nombre_feriado(d):
    return _FERIADOS.get(d) or ""


def fila_fecha(d):
    """Atributos de un día para la dimensión dim_fecha."""
    ultimo = calendar.monthrange(d.year, d.month)[1]
    nombre = nombre_feriado(d)
    return {
        "fecha": d, "dia_semana": d.isoweekday(), "es_fin_de_semana": d.isoweekday() >= 6,
        "es_feriado": bool(nombre), "nombre_feriado": nombre,
        "es_quincena": d.day in (1, 14, 15, 16, ultimo - 1, ultimo),
        "mes": d.month, "anio": d.year,
    }
