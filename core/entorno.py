"""Lee la configuración secreta desde el archivo .env de la raíz del proyecto.

Así las contraseñas y la clave secreta no quedan escritas en el código.
El archivo .env tiene una variable por línea:  NOMBRE=valor  (las líneas con # se ignoran).
Si una variable ya existe en el sistema, se respeta la del sistema.
Se usa este lector propio para no agregar librerías nuevas al proyecto.
"""
import os
from pathlib import Path


def cargar_env(ruta: Path) -> None:
    if not ruta.exists():
        return
    for linea in ruta.read_text(encoding='utf-8').splitlines():
        linea = linea.strip()
        if not linea or linea.startswith('#') or '=' not in linea:
            continue
        nombre, valor = linea.split('=', 1)
        valor = valor.strip()
        if len(valor) >= 2 and valor[0] == valor[-1] and valor[0] in '"\'':
            valor = valor[1:-1]
        os.environ.setdefault(nombre.strip(), valor)


def texto(nombre: str, por_defecto: str | None = None) -> str:
    valor = os.environ.get(nombre, por_defecto)
    if valor is None:
        raise RuntimeError(f'Falta la variable {nombre} en el archivo .env (ver .env.ejemplo).')
    return valor


def booleano(nombre: str, por_defecto: bool = False) -> bool:
    return os.environ.get(nombre, str(por_defecto)).strip().lower() in ('1', 'true', 'si', 'sí', 'yes')


def lista(nombre: str, por_defecto: str = '') -> list[str]:
    return [v.strip() for v in os.environ.get(nombre, por_defecto).split(',') if v.strip()]
