#!/usr/bin/env bash
# Pasa las ventas, el inventario, las mermas y las compras de Odoo a la base analítica
# y recalcula las proyecciones y sugerencias de compra (versión Linux de correr_pipeline.bat).
#
# Uso, desde la carpeta del proyecto en el servidor:
#     ./despliegue/correr_pipeline.sh             datos desde Odoo + proyección rápida (~1 min)
#     ./despliegue/correr_pipeline.sh --completo  además valida el modelo y actualiza la «Confianza» (~5 min)
#
# Para que corra solo todos los días, ver despliegue/MANUAL_AWS.md (cron).
set -euo pipefail
cd "$(dirname "$0")/.."
# En Windows (Git Bash) evita que rutas como /tmp/... se conviertan en rutas de Windows; en Linux no hace nada
export MSYS_NO_PATHCONV=1

export COMPOSE_FILE="${COMPOSE_FILE:-docker-compose.yml:despliegue/docker-compose.servidor.yml}"
export COMPOSE_PATH_SEPARATOR="${COMPOSE_PATH_SEPARATOR:-:}"

PROYECCION="python scripts/proyeccion_bd.py --rapido"
if [ "${1:-}" = "--completo" ]; then
    PROYECCION="python scripts/proyeccion_bd.py"
fi

echo "=== $(date '+%Y-%m-%d %H:%M') · Pipeline de SIGMA ==="
docker compose run --rm -T pipeline sh -c "python scripts/etl_sincronizador.py && $PROYECCION"
echo "=== Pipeline terminado ==="
