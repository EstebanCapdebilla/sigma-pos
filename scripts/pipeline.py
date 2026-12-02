"""Actualiza los datos de SIGMA: ETL desde Odoo y proyección rápida, uno después del otro.

Lo lanza el botón «Actualizar datos» de la web (en segundo plano) con --registro, el número de la fila de
ejecucion_pipeline donde se anota cuánto demoró cada parte y si terminó bien. También se puede correr a mano:
    venv\\Scripts\\python.exe scripts\\pipeline.py
"""
import os
import subprocess
import sys

import django

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RAIZ)
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'core.settings')
django.setup()

from django.utils import timezone  # noqa: E402

from dashboard.models import EjecucionPipeline  # noqa: E402

PASOS = [
    ('Datos desde Odoo', [os.path.join(RAIZ, 'scripts', 'etl_sincronizador.py')]),
    ('Proyección', [os.path.join(RAIZ, 'scripts', 'proyeccion_bd.py'), '--rapido']),
]


def ejecutar(registro, pasos=PASOS):
    """Corre cada paso en su propio proceso. Si uno falla, se detiene y guarda el final de su salida."""
    for i, (nombre, comando) in enumerate(pasos):
        print(f'=== {nombre} ===', flush=True)
        r = subprocess.run([sys.executable, *comando], cwd=RAIZ, capture_output=True, text=True,
                           encoding='utf-8', errors='replace', env={**os.environ, 'PYTHONIOENCODING': 'utf-8'})
        print(r.stdout, end='', flush=True)
        if r.returncode != 0:
            salida = (r.stdout + r.stderr).strip().splitlines()
            registro.estado, registro.fin = 'ERROR', timezone.now()
            registro.mensaje = f'Falló «{nombre}»:\n' + '\n'.join(salida[-15:])
            registro.save(update_fields=['estado', 'fin', 'mensaje'])
            print(registro.mensaje, file=sys.stderr)
            return 1
        if i == 0:
            registro.fin_etl = timezone.now()
            registro.save(update_fields=['fin_etl'])
    registro.estado, registro.fin = 'OK', timezone.now()
    registro.save(update_fields=['estado', 'fin'])
    print(f'Listo en {registro.duracion} s (Odoo {registro.duracion_etl} s, proyección {registro.duracion_proyeccion} s).')
    return 0


def main():
    if '--registro' in sys.argv:
        registro = EjecucionPipeline.objects.get(pk=int(sys.argv[sys.argv.index('--registro') + 1]))
    else:
        registro = EjecucionPipeline.objects.create(inicio=timezone.now())
    try:
        return ejecutar(registro)
    except Exception as e:  # noqa: BLE001 - que la web no quede mostrando «actualizando» para siempre
        registro.estado, registro.fin, registro.mensaje = 'ERROR', timezone.now(), f'Error inesperado: {e}'
        registro.save(update_fields=['estado', 'fin', 'mensaje'])
        raise


if __name__ == '__main__':
    sys.exit(main())
