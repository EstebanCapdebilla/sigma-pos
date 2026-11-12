"""Páginas de error simples, sin mostrar detalles internos del sistema."""
from django.contrib.auth.decorators import login_not_required
from django.shortcuts import render


@login_not_required
def sin_permiso(request, exception=None):
    return render(request, 'dashboard/error.html', {
        'codigo': 403, 'titulo': 'No tienes permiso para ver esta página',
        'texto': 'Tu usuario no tiene el rol necesario. Pídele al administrador del local que te lo asigne.'}, status=403)


@login_not_required
def no_encontrada(request, exception=None):
    return render(request, 'dashboard/error.html', {
        'codigo': 404, 'titulo': 'No encontramos esta página', 'texto': 'Revisa la dirección o vuelve al inicio.'}, status=404)


@login_not_required
def error_servidor(request):
    return render(request, 'dashboard/error.html', {
        'codigo': 500, 'titulo': 'Algo salió mal', 'texto': 'Inténtalo de nuevo en unos minutos. Si sigue pasando, revisa que Docker esté encendido.'},
        status=500)
