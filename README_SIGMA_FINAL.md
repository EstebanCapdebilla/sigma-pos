# SIGMA · versión final (copia en `C:\proyecto_pos_final`)

Copia terminada del proyecto `C:\proyecto_pos`. **El original no se modificó.** Las dos carpetas usan los mismos contenedores de Docker (`sigma-odoo19`), así que comparten Odoo y la base analítica. No corras los dos Django al mismo tiempo en el puerto 8000.

---

## 1. Cómo iniciarla (la primera vez)

Todo se hace en PowerShell, desde `C:\proyecto_pos_final`.

1. **Abre Docker Desktop** y levanta los contenedores (son los mismos de siempre):
   ```powershell
   docker compose up -d
   ```
2. **Respalda la base analítica** antes del primer `migrate` (por las dudas):
   ```powershell
   docker compose exec db_django pg_dump -U django_user -Fc -f /tmp/antes_final.dump django_warehouse
   docker compose cp db_django:/tmp/antes_final.dump .\antes_final.dump
   ```
3. **Crea las tablas nuevas y los roles.** Solo **agrega** la tabla `bitacora_accion` y los grupos *Administrador* y *Encargado*. No cambia ninguna tabla existente, y la versión original sigue funcionando.
   ```powershell
   venv\Scripts\python.exe manage.py migrate
   ```
4. **Crea tu usuario de dueño** (superusuario: ve todo y entra al panel):
   ```powershell
   venv\Scripts\python.exe manage.py createsuperuser
   ```
5. **Inicia Django** como siempre:
   ```powershell
   venv\Scripts\python.exe manage.py runserver
   ```
   Abre http://127.0.0.1:8000. Te va a pedir usuario y contraseña.
6. **Crea a los demás usuarios** en *Usuarios* (arriba a la derecha) → `http://127.0.0.1:8000/admin/auth/user/add/`:
   - Personal de cocina o compras → grupo **Encargado**.
   - Otro dueño o socio → grupo **Administrador** y marca **Es staff** (para que pueda entrar al panel).

Desde la segunda vez, basta con `docker compose up -d` y `runserver`.

---

## 2. Qué se agregó

### Inicio de sesión y roles
| Rol | Ve | Puede |
|---|---|---|
| **Administrador** (o superusuario) | Inicio, Compras, Inventario, Mermas, **Ventas**, **Bitácora** | Ajustar y marcar compras, descargar la lista, crear usuarios y editar insumos en el panel |
| **Encargado** | Inicio (sin la tarjeta de ventas), Compras, Inventario, Mermas | Ajustar y marcar compras, descargar la lista |
| Sin rol | Nada (página «No tienes permiso») | — |

- Todas las páginas piden iniciar sesión. Cada usuario puede cambiar su contraseña en *Contraseña*.
- Cerrar sesión usa POST: un enlace de otro sitio no puede cerrarla.

### Seguridad
- **Credenciales fuera del código.** Están en `.env`; el modelo para crearlo es `.env.ejemplo`. Lo usan Django, `docker-compose.yml`, el ETL y `cargar_menu_odoo.py`. Hay una `SECRET_KEY` nueva y `.gitignore` excluye `.env`.
- **`DEBUG=false`**, y solo se aceptan visitas a `127.0.0.1` y `localhost`. Odoo y PostgreSQL siguen escuchando solo en el propio computador.
- **Bloqueo por intentos fallidos:** 5 intentos fallidos con el mismo usuario o desde la misma IP bloquean el ingreso por 15 minutos. Se configura en `.env`.
- **Contraseñas** de al menos 10 caracteres, que no sean comunes ni solo números.
- **Sesión:** dura 10 horas, se cierra al cerrar el navegador, y sus cookies son `HttpOnly` y `SameSite`.
- **Cabeceras de seguridad:**
  - Content-Security-Policy con *nonce*: solo se ejecutan los scripts de SIGMA y Chart.js.
  - `X-Frame-Options: DENY`, `nosniff`, `Referrer-Policy` y `Permissions-Policy`.
  - `Cache-Control: no-store` en las páginas con datos.
- **CSRF** en todos los formularios y **validación** de las cantidades: se rechazan negativos, `NaN` y números gigantes.
- **CSV sin fórmulas:** la lista descargada neutraliza textos que Excel ejecutaría como fórmula.
- **Bitácora:** guarda quién inició sesión y quién ajustó, marcó o deshizo cada compra. No se puede editar ni borrar. También se escribe en `logs/seguridad.log`.
- **Páginas de error propias** (403, 404 y 500), sin mostrar detalles internos.

### Funcionalidades
- **Compras = la V2 final.** Lenguaje de cocina, perecibles limitados a su vida útil con un mínimo de un día de gasto, acción según la confianza y sin botones de día inactivos.
  - **Nuevo (pedido del Ciclo 2):** total de la semana en los insumos de compra frecuente. Por ejemplo: «Semana: 133 u en 4 compras».
  - Muestra **quién hizo el último cambio** en cada insumo.
  - **Descargar lista (Excel):** un CSV con lo que hay que comprar.
  - Las direcciones antiguas `/compras-v2/` y `/proyeccion/` llevan a `/compras/`.
- **Mermas (nueva, KPI-1):**
  - Pesos perdidos en el periodo y comparación con el periodo anterior.
  - Porcentaje de merma sobre lo comprado en perecibles.
  - Motivos (Caducidad, Descomposición y Daño).
  - Los 5 insumos con más pérdida y un gráfico de los últimos 12 meses.
- **Inicio:** las alertas y el conteo de «por comprar» usan el cálculo final (V2).
- **Panel de administración:**
  - Crear usuarios y asignarles un rol.
  - Editar el **stock mínimo, la vida útil, si es perecible y si es crítico** de cada insumo. Esos datos no vienen de Odoo.
  - Ver la bitácora.

### ETL (`scripts/etl_sincronizador.py`) — **NO se ejecutó**
- Ahora es la versión con el cambio C-04 (motivos de desecho). El `_v2` se integró a este archivo.
- Los 3 problemas pendientes están cubiertos en el código:
  1. Enlaza por código `PLT-`/`INS-` antes de crear nada, así no duplica.
  2. Convierte la unidad del desecho.
  3. Reconstruye la foto de stock de las 04:00 sin importar la hora en que corra.
- **Nuevo `--simular`:** hace todo dentro de una transacción y al final la deshace, así que la base queda igual. Úsalo antes de la primera carga real:
  ```powershell
  venv\Scripts\python.exe scripts\etl_sincronizador.py --simular
  ```
- La carga real ahora es atómica: si falla a mitad de camino, no queda una carga a medias.

---

## 3. Pruebas

22 pruebas automáticas que cubren login, bloqueo, roles, CSRF, cerrar sesión, cambiar contraseña, cálculo C-02, total semanal, bitácora, CSV, mermas, cabeceras, panel y archivos estáticos. Corren sobre SQLite en memoria, **sin Docker y sin tocar tu base**:
```powershell
venv\Scripts\python.exe manage.py test --settings=core.settings_pruebas
```
Resultado al entregar: **22 de 22 OK**. Además se revisaron en el navegador las páginas Ingresar, Compras (con gráfico), Mermas, Bitácora y el panel, usando una base de demostración. No hubo errores en la consola ni bloqueos de la política de seguridad.

## 4. Lo que NO se probó o queda pendiente

- **No se probó contra tu PostgreSQL real:** Docker estaba apagado. Las pruebas usan SQLite. El paso 3 (`migrate`) es el primer contacto con la base real; por eso conviene el respaldo del paso 2.
- **El ETL no se ejecutó.**
- **Chart.js sigue cargándose desde internet** (cdn.jsdelivr.net): sin internet, los gráficos no aparecen, pero el resto funciona. Para que funcione sin conexión habría que descargar `chart.umd.min.js` a `dashboard/static/` y cambiar la ruta en las plantillas.
- **HTTPS no aplica en modo local.** Si algún día se publica, pon `DJANGO_HTTPS=true` en `.env` y usa Nginx o Gunicorn.
- Las contraseñas de las bases y de Odoo **siguen siendo las mismas** (`django_password`, `odoo`, `odoo123`). Solo cambiaron de lugar: PostgreSQL solo usa la contraseña al crear la base. Para cambiarlas hay que hacerlo dentro de PostgreSQL y de Odoo, y luego actualizar `.env`.
- `cargar_menu_odoo.py` todavía intenta la clave inicial `admin` de Odoo cuando prepara una base nueva (solo en la instalación inicial).
- Un usuario **Administrador con «Es staff»** puede editar usuarios en el panel, incluido convertirse en superusuario. Es intencional, porque es el dueño.
