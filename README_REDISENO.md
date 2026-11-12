# SIGMA · Rediseño visual (copia de `C:\proyecto_pos_final`)

Esta carpeta es una **copia** de la versión final. Solo cambia el **diseño** de las páginas de Django.
La lógica (`views.py`, modelos, roles, seguridad, ETL) es la misma. Los originales `C:\proyecto_pos` y `C:\proyecto_pos_final` no se tocaron.

## Qué cambió

| Archivo | Cambio |
|---|---|
| `dashboard/static/dashboard/estilos.css` | Estilos nuevos: menú lateral oscuro con íconos, tarjetas con ícono y franja de color, tablas modernas, ventanas emergentes, globos, avisos flotantes y vista para celular. |
| `dashboard/static/dashboard/sigma.js` | **Nuevo.** Globos al pasar el cursor, ventanas emergentes, cifras que cuentan al cargar, buscador, filtros y orden de las tablas, menú en celular y estilo común de los gráficos. |
| `dashboard/templates/dashboard/*.html` | Las 9 plantillas rediseñadas (Inicio, Compras, Inventario, Mermas, Ventas, Bitácora, Ingresar, Cambiar contraseña y Error). |
| `core/settings_demo.py` y `scripts/crear_demo.py` | **Nuevos, solo para ver el diseño sin Docker** (base SQLite con datos inventados). |

## Qué puede hacer ahora el administrador

- **Botón «¿Cómo leer esta página?»** (arriba a la derecha) en todas las páginas.
- **Botón «i» en cada tarjeta**: abre una ventana que explica qué es la cifra, cómo se calcula y **qué hacer con ella**.
- **Datos con subrayado de puntos**: al pasar el cursor muestran el detalle (por ejemplo, la cuenta de cuánto comprar o para cuántos días alcanza el stock).
- **Inicio**: franja con lo más urgente del día, barra de avance en «Insumos por comprar», barra del error del pronóstico con la meta marcada y globos en cada aviso.
- **Compras**: buscador, filtros (Por comprar, Comprados, Para revisar), columnas ordenables, barra de stock contra el mínimo y el detalle del insumo en una ventana emergente con la cuenta paso a paso.
- **Inventario**: barra de stock contra el mínimo, filtros por estado y evolución en ventana emergente.
- **Mermas**: un consejo por cada motivo, ranking con barras y gráfico con el promedio y el mes más alto marcados.
- **Ventas**: hallazgos automáticos (mejor día, hora punta, categoría estrella), gráficos con el promedio y el valor más alto destacados y comparación con el promedio en cada día.
- **Bitácora**: íconos por tipo de acción, buscador y filtros.

Todo respeta la política de seguridad (CSP): no hay `onclick` en el HTML, el JavaScript está en `sigma.js` y los scripts llevan nonce.

## Cómo verlo sin Docker (demo)

```
venv\Scripts\python.exe scripts\crear_demo.py
venv\Scripts\python.exe manage.py runserver 8001 --settings=core.settings_demo
```

Abrir http://127.0.0.1:8001. Los usuarios de prueba están en `scripts/crear_demo.py` (existen solo en esa base de demostración).

## Cómo usarlo con la base real

Igual que la versión final (ver `README_SIGMA_FINAL.md`): `docker compose up -d` y `runserver`. No hay migraciones nuevas.
**No correr esta copia y la versión final a la vez en el puerto 8000.**

## Pruebas

`venv\Scripts\python.exe manage.py test --settings=core.settings_pruebas` → **22 de 22 OK**.
