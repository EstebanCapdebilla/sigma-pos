# SIGMA · Sistema de compras e inventario para el POS

SIGMA toma las ventas del POS de **Odoo 19**, las pasa a una **base analítica** (PostgreSQL, esquema estrella), proyecta el consumo de insumos con **Prophet** y muestra en un dashboard **Django** qué comprar, el inventario, las mermas y las ventas.

## Versiones

Cada versión es una etiqueta (tag) del repositorio. Corresponden a las carpetas que había en el computador original:

| Etiqueta | Carpeta original | Qué es | Guía detallada |
|---|---|---|---|
| `v1-original` | `C:\proyecto_pos` | Primer prototipo. Las contraseñas locales están escritas en el código. | — |
| `v2-final` | `C:\proyecto_pos_final` | Inicio de sesión, roles, seguridad, bitácora, Mermas y Compras V2. | `README_SIGMA_FINAL.md` (dentro de esa etiqueta) |
| `v3-rediseno` | `C:\proyecto_pos_rediseno` | Igual que la v2, con el diseño nuevo de las páginas y una demo sin Docker. **Es la más reciente** (rama `main`). | Este archivo |

Para cambiar de versión dentro de una copia descargada:
```powershell
git checkout v2-final      # o v1-original, v3-rediseno; para volver: git checkout main
```
También se puede bajar cada una como ZIP desde la pestaña *Tags* de GitHub.

**No incluido en el repositorio** (a propósito): `venv/`, el archivo `.env` con las contraseñas, `logs/`, la carpeta `respaldos/` de la v1 y la base de la demo (`demo_rediseno.sqlite3`, se regenera con un script).
Los **respaldos de las bases** (Odoo y analítica) están como archivos de la [Release `v3-rediseno`](../../releases/tag/v3-rediseno), no dentro del código.

---

## Instalar en un computador nuevo (Windows)

### Requisitos
- **Python 3.13**
- **Docker Desktop**
- **Git**
- **GitHub CLI** (`gh`), solo para descargar los respaldos de las bases. El repositorio es privado: hay que iniciar sesión con `gh auth login`. También se pueden bajar a mano desde la página de la Release.

### Pasos (PowerShell)

1. **Descargar el código**
   ```powershell
   git clone https://github.com/EstebanCapdebilla/sigma-pos.git
   cd sigma-pos
   ```
2. **Crear el entorno de Python e instalar las librerías**
   ```powershell
   py -3.13 -m venv venv
   venv\Scripts\python.exe -m pip install -r requirements.txt
   ```
3. **Crear el archivo `.env`** a partir del modelo y completarlo:
   ```powershell
   copy .env.ejemplo .env
   notepad .env
   ```
   - `DJANGO_SECRET_KEY`: genera una con `venv\Scripts\python.exe -c "import secrets;print(secrets.token_urlsafe(50))"`.
   - `WAREHOUSE_PASSWORD` y `ODOO_DB_PASSWORD`: en un computador nuevo puedes inventarlas. PostgreSQL las fija la primera vez que se crean las bases.
   - `ODOO_USER` y `ODOO_PASSWORD`: el usuario con el que entras a Odoo (los respaldos traen los mismos usuarios que el computador original). Solo los usa el ETL.
4. **Descargar los respaldos de las bases**
   ```powershell
   gh release download v3-rediseno --repo EstebanCapdebilla/sigma-pos -D bases
   ```
5. **Levantar Docker y restaurar las bases** (Docker Desktop debe estar abierto):
   ```powershell
   powershell -ExecutionPolicy Bypass -File scripts\restaurar_bases.ps1
   ```
   Crea los contenedores (`sigma-odoo19`), restaura Odoo con sus archivos y la base analítica, y revisa que los respaldos no estén dañados. Si las bases ya tienen datos, se detiene sin tocar nada.
6. **Iniciar Django**
   ```powershell
   venv\Scripts\python.exe manage.py migrate
   venv\Scripts\python.exe manage.py runserver
   ```
   - Dashboard: http://127.0.0.1:8000. Los usuarios y contraseñas son los mismos del computador original, porque vienen en el respaldo.
   - Odoo: http://localhost:8019

Desde la segunda vez basta con `docker compose up -d` y `runserver`.

### Actualizar los datos desde Odoo
```powershell
.\correr_pipeline.bat
```
Corre el ETL y luego recalcula las proyecciones. La primera vez conviene probar antes con `venv\Scripts\python.exe scripts\etl_sincronizador.py --simular`.

---

## Ver solo el diseño, sin Docker (demo)
```powershell
venv\Scripts\python.exe scripts\crear_demo.py
venv\Scripts\python.exe manage.py runserver 8001 --settings=core.settings_demo
```
Abrir http://127.0.0.1:8001. Usa una base SQLite con datos inventados; los usuarios de prueba están en `scripts/crear_demo.py`.

## Pruebas automáticas
```powershell
venv\Scripts\python.exe manage.py test --settings=core.settings_pruebas
```

## Correr la versión `v1-original`
No usa `.env`: las contraseñas de las bases están en el código (`odoo`/`odoo` y `django_user`/`django_password`). Para restaurar las bases con ella, crea un `.env` con esos valores (`ODOO_DB_USER=odoo`, `ODOO_DB_PASSWORD=odoo`, `WAREHOUSE_USER=django_user`, `WAREHOUSE_PASSWORD=django_password`, `WAREHOUSE_DB=django_warehouse`). Corre `scripts\restaurar_bases.ps1` desde `main` y después cambia con `git checkout v1-original`. La v1 no usa las tablas de usuarios y bitácora que trae el respaldo, pero no le molestan.
