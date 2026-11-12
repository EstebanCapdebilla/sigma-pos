"""Rutas de la app dashboard. core/urls.py las incluye en la raíz del sitio."""
from django.urls import path

from . import views

app_name = 'dashboard'

# Cada línea une una dirección del navegador con la vista que la atiende.
# El "name" permite enlazar la página desde el HTML sin escribir la dirección a mano.
urlpatterns = [
    path('', views.inicio, name='inicio'),  # página principal: http://localhost:8000/
    path('compras/', views.sugerencias, name='sugerencias'),  # sugerencias: http://localhost:8000/compras/
    path('compras/<int:sugerencia_id>/ajustar/', views.ajustar_sugerencia, name='ajustar_sugerencia'),  # guarda los cambios del formulario
    path('compras-v2/', views.sugerencias_v2, name='sugerencias_v2'),  # copia V2 de prueba: http://localhost:8000/compras-v2/
    path('compras-v2/<int:sugerencia_id>/ajustar/', views.ajustar_sugerencia_v2, name='ajustar_sugerencia_v2'),
    path('inventario/', views.inventario, name='inventario'),  # stock: http://localhost:8000/inventario/
    path('ventas/', views.ventas, name='ventas'),  # ventas: http://localhost:8000/ventas/
    path('proyeccion/', views.proyeccion, name='proyeccion'),  # página anterior: http://localhost:8000/proyeccion/
]
