"""Rutas de la app dashboard. core/urls.py las incluye en la raíz del sitio.

Todas piden iniciar sesión (LoginRequiredMiddleware) y cada vista revisa el rol del usuario.
"""
from django.urls import path

from . import views

app_name = 'dashboard'

urlpatterns = [
    path('', views.inicio, name='inicio'),
    path('compras/', views.sugerencias, name='sugerencias'),
    path('compras/descargar/', views.descargar_compras, name='descargar_compras'),
    path('compras/<int:sugerencia_id>/ajustar/', views.ajustar_sugerencia, name='ajustar_sugerencia'),
    path('inventario/', views.inventario, name='inventario'),
    path('mermas/', views.mermas, name='mermas'),
    path('ventas/', views.ventas, name='ventas'),
    path('bitacora/', views.bitacora, name='bitacora'),
    path('actualizar/', views.actualizar_datos, name='actualizar_datos'),
    # Direcciones antiguas del prototipo: llevan a la página final de Compras
    path('compras-v2/', views.compras_v2_antigua),
    path('proyeccion/', views.compras_v2_antigua),
]
