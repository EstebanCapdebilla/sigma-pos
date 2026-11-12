#!/usr/bin/env bash
# Restaura en Docker las bases de SIGMA desde los respaldos de la Release de GitHub
# (versión Linux de scripts/restaurar_bases.ps1, para el servidor):
#   - odoo_proyectoDB.dump    -> base de Odoo (contenedor db_odoo)
#   - odoo_filestore.tar.gz   -> archivos adjuntos e imágenes de Odoo (contenedor odoo)
#   - django_warehouse.dump   -> base analítica de Django (contenedor db_django)
# Al final aplica las migraciones de Django que falten (los respaldos pueden ser anteriores).
#
# Uso, desde la carpeta del proyecto, con el archivo .env creado:
#     ./despliegue/restaurar_bases.sh             (lee los respaldos de la carpeta bases/)
#     ./despliegue/restaurar_bases.sh otra/carpeta
#     FORZAR=1 ./despliegue/restaurar_bases.sh    BORRA las bases que ya tengan datos y las reemplaza
set -uo pipefail
cd "$(dirname "$0")/.."
# En Windows (Git Bash) evita que rutas como /tmp/... se conviertan en rutas de Windows; en Linux no hace nada
export MSYS_NO_PATHCONV=1

CARPETA="${1:-bases}"
export COMPOSE_FILE="${COMPOSE_FILE:-docker-compose.yml:despliegue/docker-compose.servidor.yml}"
export COMPOSE_PATH_SEPARATOR="${COMPOSE_PATH_SEPARATOR:-:}"

paso()  { echo; echo "=== $1"; }
fallar() { echo; echo "ERROR: $1" >&2; exit 1; }
dc()    { docker compose "$@" || fallar "falló: docker compose $*"; }
consulta() { docker compose exec -T "$1" psql -U "$2" -d "$3" -Atc "$4" 2>/dev/null | tr -d '[:space:]'; }

# --- 1. Revisiones previas ---------------------------------------------------
paso "Revisando archivos"
[ -f .env ] || fallar "no existe el archivo .env. Cópialo desde .env.ejemplo y complétalo."
for a in odoo_proyectoDB.dump odoo_filestore.tar.gz django_warehouse.dump; do
    [ -f "$CARPETA/$a" ] || fallar "falta $CARPETA/$a. Descárgalo con: gh release download v3-rediseno --repo EstebanCapdebilla/sigma-pos -D $CARPETA"
done
if [ -f "$CARPETA/SHA256SUMS.txt" ]; then
    (cd "$CARPETA" && sed 's/ \*/  /' SHA256SUMS.txt | sha256sum -c --quiet) || fallar "algún respaldo está dañado (la suma SHA256 no coincide). Descárgalo de nuevo."
    echo "Respaldos completos y sin daños."
fi

valor() { grep -E "^[[:space:]]*$1=" .env | tail -1 | cut -d= -f2- | sed -e 's/^[[:space:]]*//' -e 's/[[:space:]]*$//' -e "s/^[\"']//" -e "s/[\"']$//"; }
ODOO_USER_DB="$(valor ODOO_DB_USER)"
WH_USER="$(valor WAREHOUSE_USER)"
WH_DB="$(valor WAREHOUSE_DB)";  WH_DB="${WH_DB:-django_warehouse}"
ODOO_DB="$(valor ODOO_DB)";      ODOO_DB="${ODOO_DB:-proyectoDB}"
[ -n "$ODOO_USER_DB" ] && [ -n "$WH_USER" ] || fallar "faltan ODOO_DB_USER o WAREHOUSE_USER en .env."

# --- 2. Levantar las bases ---------------------------------------------------
paso "Levantando las bases de datos en Docker"
dc up -d db_odoo db_django
for par in "db_odoo:$ODOO_USER_DB" "db_django:$WH_USER"; do
    servicio="${par%%:*}"; usuario="${par#*:}"; listo=0
    for _ in $(seq 60); do
        if docker compose exec -T "$servicio" pg_isready -U "$usuario" -d postgres >/dev/null 2>&1; then listo=1; break; fi
        sleep 2
    done
    [ "$listo" = 1 ] || fallar "la base $servicio no respondió a tiempo."
done
# La primera vez PostgreSQL crea la base y se reinicia: se espera a que la base analítica exista
for _ in $(seq 30); do
    [ "$(consulta db_django "$WH_USER" postgres "select count(*) from pg_database where datname='$WH_DB'")" = "1" ] && break
    sleep 2
done
sleep 3

# --- 3. Revisar si ya hay datos ----------------------------------------------
EXISTE_ODOO="$(consulta db_odoo "$ODOO_USER_DB" postgres "select count(*) from pg_database where datname='$ODOO_DB'")"
TABLAS_WH="$(consulta db_django "$WH_USER" "$WH_DB" "select count(*) from information_schema.tables where table_schema='public'")"
if { [ "$EXISTE_ODOO" = "1" ] || [ "${TABLAS_WH:-0}" != "0" ]; } && [ "${FORZAR:-0}" != "1" ]; then
    fallar "ya hay datos (Odoo: $ODOO_DB existe=$EXISTE_ODOO; analítica: $TABLAS_WH tablas). No se tocó nada. Usa FORZAR=1 para BORRARLOS y reemplazarlos."
fi

# --- 4. Base de Odoo ---------------------------------------------------------
paso "Restaurando la base de Odoo ($ODOO_DB)"
docker compose stop odoo >/dev/null 2>&1 || true
dc cp "$CARPETA/odoo_proyectoDB.dump" db_odoo:/tmp/odoo.dump
dc exec -T db_odoo dropdb -U "$ODOO_USER_DB" --if-exists --force "$ODOO_DB"
dc exec -T db_odoo createdb -U "$ODOO_USER_DB" -O "$ODOO_USER_DB" "$ODOO_DB"
docker compose exec -T db_odoo pg_restore -U "$ODOO_USER_DB" -d "$ODOO_DB" --no-owner --role="$ODOO_USER_DB" /tmp/odoo.dump \
    || echo "Aviso: pg_restore informó advertencias en Odoo (revisa arriba)."
dc exec -T db_odoo rm -f /tmp/odoo.dump

# --- 5. Archivos de Odoo (filestore) -----------------------------------------
paso "Restaurando los archivos de Odoo"
dc up -d odoo
dc cp "$CARPETA/odoo_filestore.tar.gz" odoo:/tmp/filestore.tar.gz
dc exec -T odoo sh -c "mkdir -p /var/lib/odoo/filestore && rm -rf /var/lib/odoo/filestore/$ODOO_DB && tar -xzf /tmp/filestore.tar.gz -C /var/lib/odoo/filestore"
dc exec -T -u root odoo sh -c "chown -R odoo:odoo /var/lib/odoo/filestore && rm -f /tmp/filestore.tar.gz"
dc restart odoo

# --- 6. Base analítica -------------------------------------------------------
paso "Restaurando la base analítica ($WH_DB)"
dc cp "$CARPETA/django_warehouse.dump" db_django:/tmp/warehouse.dump
dc exec -T db_django dropdb -U "$WH_USER" --if-exists --force "$WH_DB"
dc exec -T db_django createdb -U "$WH_USER" -O "$WH_USER" "$WH_DB"
docker compose exec -T db_django pg_restore -U "$WH_USER" -d "$WH_DB" --no-owner --role="$WH_USER" /tmp/warehouse.dump \
    || echo "Aviso: pg_restore informó advertencias en la base analítica (revisa arriba)."
dc exec -T db_django rm -f /tmp/warehouse.dump

# --- 7. Migraciones de Django ------------------------------------------------
paso "Aplicando las migraciones de Django que falten"
dc run --rm -T web python manage.py migrate --noinput

# --- 8. Resumen --------------------------------------------------------------
paso "Listo"
echo "Base analítica: $(consulta db_django "$WH_USER" "$WH_DB" "select count(*) from fact_venta") ventas. Odoo: $(consulta db_odoo "$ODOO_USER_DB" "$ODOO_DB" "select count(*) from pos_order") pedidos del POS."
echo "Para levantar la web:  docker compose up -d   (con COMPOSE_FILE como en despliegue/MANUAL_AWS.md)"
