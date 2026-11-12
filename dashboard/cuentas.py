"""Inicio y cierre de sesión, y cambio de contraseña.

Se apoya en las vistas de Django (que ya protegen contra robo de sesión y envíos falsos)
y agrega el bloqueo por intentos fallidos y el registro en la bitácora.
"""
from django.contrib import messages
from django.contrib.auth import views as auth_views
from django.contrib.auth.decorators import login_not_required
from django.urls import reverse_lazy
from django.utils.decorators import method_decorator
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_protect
from django.views.decorators.debug import sensitive_post_parameters

from django.conf import settings

from .seguridad import anotar, esta_bloqueado, ip_cliente, limpiar_fallos, registrar_fallo


@method_decorator([login_not_required, sensitive_post_parameters('password'), csrf_protect, never_cache], name='dispatch')
class IniciarSesion(auth_views.LoginView):
    template_name = 'dashboard/login.html'
    redirect_authenticated_user = True

    def post(self, request, *args, **kwargs):
        usuario = request.POST.get('username', '')
        if esta_bloqueado(usuario, ip_cliente(request)):
            anotar(request, 'login_bloqueado', f'usuario {usuario[:80]!r}')
            # No se revisa la contraseña mientras dure el bloqueo
            form = self.form_class(request=request, initial={'username': usuario})
            return self.render_to_response(self.get_context_data(
                form=form, bloqueado=f'Demasiados intentos fallidos. Espera {settings.LOGIN_BLOQUEO_MINUTOS} minutos '
                                     'e inténtalo de nuevo.'), status=429)
        return super().post(request, *args, **kwargs)

    def form_valid(self, form):
        respuesta = super().form_valid(form)  # aquí Django cambia el identificador de la sesión
        limpiar_fallos(form.get_user().get_username(), ip_cliente(self.request))
        anotar(self.request, 'inicio_sesion')
        return respuesta

    def form_invalid(self, form):
        registrar_fallo(self.request.POST.get('username', ''), ip_cliente(self.request))
        return super().form_invalid(form)


class CerrarSesion(auth_views.LogoutView):
    """Solo por POST (botón del menú con token CSRF): un enlace externo no puede cerrar la sesión."""

    def post(self, request, *args, **kwargs):
        if request.user.is_authenticated:
            anotar(request, 'cierre_sesion')
        return super().post(request, *args, **kwargs)


class CambiarClave(auth_views.PasswordChangeView):
    template_name = 'dashboard/cambiar_clave.html'
    success_url = reverse_lazy('dashboard:inicio')

    def form_valid(self, form):
        respuesta = super().form_valid(form)  # mantiene la sesión abierta con la nueva clave
        anotar(self.request, 'clave_cambiada')
        messages.success(self.request, 'Contraseña cambiada.')
        return respuesta
