"""Direcciones del sitio. Las páginas de SIGMA están en dashboard/urls.py."""
from django.contrib import admin
from django.contrib.auth.decorators import login_not_required
from django.contrib.staticfiles.views import serve
from django.urls import include, path, re_path

from dashboard.cuentas import CambiarClave, CerrarSesion, IniciarSesion


@login_not_required
def archivos_estaticos(request, path):
    """Estilos, logos y scripts propios. Con DEBUG=false runserver no los entrega solo; en modo local
    (un computador, pocos usuarios) basta con esto. Si algún día se publica, usar Nginx o WhiteNoise."""
    return serve(request, path, insecure=True)

admin.site.site_header = 'SIGMA · Administración'
admin.site.site_title = 'SIGMA'
admin.site.index_title = 'Usuarios, roles e insumos'

urlpatterns = [
    path('ingresar/', IniciarSesion.as_view(), name='login'),
    path('salir/', CerrarSesion.as_view(), name='logout'),
    path('cuenta/clave/', CambiarClave.as_view(), name='cambiar_clave'),
    # El panel de Django usa el mismo inicio de sesión (con bloqueo) que el resto del sitio
    path('admin/login/', IniciarSesion.as_view()),
    path('admin/', admin.site.urls),
    re_path(r'^static/(?P<path>.+)$', archivos_estaticos),
    path('', include('dashboard.urls')),
]

handler403 = 'dashboard.errores.sin_permiso'
handler404 = 'dashboard.errores.no_encontrada'
handler500 = 'dashboard.errores.error_servidor'
