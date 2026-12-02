# SIGMA en AWS (servidor de demostración)

Este manual monta SIGMA en **una instancia EC2 con Ubuntu**, tal como funcionaría en producción: Odoo (POS), las dos bases de datos, el dashboard y el pipeline programado, todo con Docker Compose.

Es una **demostración**: va por `http`, sin certificado. Delante va **Nginx**, que deja un solo puerto público (80) y reparte por nombre usando `sslip.io` (un servicio gratis que convierte la IP escrita en el nombre en esa misma IP; no hay que registrar nada). El desarrollo sigue en el computador local como siempre; esta carpeta (`despliegue/`) solo se usa en el servidor.

```
Navegador ──► EC2 Ubuntu (Docker Compose)
               ├─ nginx      única entrada, puerto 80
               │    ├─ http://sigma.IP-CON-GUIONES.sslip.io (o http://IP) ─► web
               │    └─ http://odoo.IP-CON-GUIONES.sslip.io               ─► odoo
               ├─ web        dashboard de SIGMA        (sin puerto público)
               ├─ odoo       POS e inventario           (8069 abierto solo mientras se prueba Nginx)
               ├─ db_odoo    PostgreSQL de Odoo         (sin acceso desde afuera)
               ├─ db_django  PostgreSQL analítico       (sin acceso desde afuera)
               └─ pipeline   ETL + proyección           lo lanza cron cada madrugada
```

Archivos de esta carpeta:

| Archivo | Para qué |
|---|---|
| `Dockerfile` | Imagen con Django, el ETL y Prophet (la usan `web` y `pipeline`) |
| `docker-compose.servidor.yml` | Se suma al `docker-compose.yml` de la raíz: agrega `nginx`, `web` y `pipeline`; publica el puerto 80 (y por ahora el 8069) |
| `nginx.conf` | Reparte las visitas: `odoo.*` va a Odoo y todo lo demás a SIGMA |
| `restaurar_bases.sh` | Carga los respaldos de la Release de GitHub y aplica las migraciones |
| `correr_pipeline.sh` | Datos desde Odoo + proyección (a mano o con cron) |
| `prueba-local.yml` | Solo para probar el modo servidor en el PC (paso 0); en AWS no se usa |

---

## 0. Probar en el PC antes de ir a AWS (opcional)

Levanta el mismo modo servidor en tu computador, en contenedores aparte (`sigma-prueba`), sin tocar los de siempre. Necesita Docker Desktop abierto, tu `.env` local y los respaldos de la Release en `bases/`.

En PowerShell, desde la carpeta del proyecto:
```bash
$env:COMPOSE_PROJECT_NAME="sigma-prueba"; $env:COMPOSE_FILE="docker-compose.yml;despliegue/docker-compose.servidor.yml;despliegue/prueba-local.yml"; $env:COMPOSE_PATH_SEPARATOR=";"
```
```bash
& "C:\Program Files\Git\bin\bash.exe" despliegue/restaurar_bases.sh
```
```bash
docker compose up -d --build
```
```bash
& "C:\Program Files\Git\bin\bash.exe" despliegue/correr_pipeline.sh --completo
```
- Dashboard: http://127.0.0.1:8080 (tus usuarios de siempre)
- Odoo: http://127.0.0.1:18069

Para borrar la prueba (solo los contenedores y datos de `sigma-prueba`):
```bash
docker compose down -v
```
Las variables `$env:` duran hasta cerrar esa ventana de PowerShell; en otra ventana, `docker compose` vuelve a usar tus contenedores de siempre.

## 1. Crear la instancia (AWS Academy · Learner Lab)

1. En el curso, **Start Lab** y espera el punto verde. Abre **AWS** (consola).
2. Revisa que la región sea **N. Virginia (us-east-1)** u **Oregon (us-west-2)**.
3. **EC2 → Launch instance**:
   - **Nombre:** `sigma-demo`
   - **Imagen:** Ubuntu Server 24.04 LTS (x86_64)
   - **Tipo:** `t3.medium` (2 vCPU, 4 GB de RAM)
   - **Key pair:** `vockey` (la llave del laboratorio; se descarga en *AWS Details → Download PEM*)
   - **Network settings → Edit → Security group nuevo** `sigma-demo` con estas reglas de entrada:

     | Tipo | Puerto | Origen |
     |---|---|---|
     | SSH | 22 | My IP |
     | HTTP | 80 | My IP (o Anywhere durante la presentación) |
     | Custom TCP | 8069 | My IP (temporal: se borra cuando Odoo funcione por `odoo.…sslip.io`) |

     Para entrar desde otra red (por ejemplo, la casa y la sede) agrega una regla por cada IP; no reemplaces las existentes.
   - **Storage:** 30 GB, gp3
4. **Launch instance**.
5. **IP fija:** *EC2 → Elastic IPs → Allocate Elastic IP address* y luego *Actions → Associate* con la instancia `sigma-demo`. Así la dirección no cambia cuando el laboratorio se detiene y vuelve a encender. En adelante, `IP` es esa dirección.

> Las bases de datos **no** se abren en el Security Group: solo las usan los contenedores dentro del servidor.

## 2. Conectarse

Desde la consola: *EC2 → Instances → sigma-demo → Connect → EC2 Instance Connect → Connect*.

O desde el computador (PowerShell), con la llave descargada:
```bash
ssh -i labsuser.pem ubuntu@IP
```

## 3. Preparar el servidor (una sola vez)

**Docker** (repositorio oficial de Docker, con Compose actualizado):
```bash
sudo apt-get update && sudo apt-get install -y ca-certificates curl
sudo install -m 0755 -d /etc/apt/keyrings
sudo curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/ubuntu $(. /etc/os-release && echo $VERSION_CODENAME) stable" | sudo tee /etc/apt/sources.list.d/docker.list > /dev/null
sudo apt-get update && sudo apt-get install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
sudo usermod -aG docker ubuntu
```

**GitHub CLI** (para bajar el repositorio privado y los respaldos):
```bash
sudo apt-get install -y gh
```

**Memoria extra (swap de 2 GB).** Con 4 GB de RAM, Odoo, las bases y Prophet caben, pero el swap evita que el servidor se quede sin memoria en el pipeline:
```bash
sudo fallocate -l 2G /swapfile && sudo chmod 600 /swapfile && sudo mkswap /swapfile && sudo swapon /swapfile
echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab
```

Cierra la sesión y vuelve a entrar (para que el grupo `docker` tenga efecto).

## 4. Descargar SIGMA

```bash
gh auth login        # GitHub.com → HTTPS → Login with a web browser: abre el enlace en tu PC e ingresa el código
gh repo clone EstebanCapdebilla/sigma-pos
cd sigma-pos
gh release download v3-rediseno -D bases
```

Para no repetir los nombres de los archivos de Compose en cada comando:
```bash
echo 'export COMPOSE_FILE=docker-compose.yml:despliegue/docker-compose.servidor.yml' >> ~/.bashrc
source ~/.bashrc
```

## 5. Crear el archivo `.env`

```bash
cp .env.ejemplo .env
python3 -c "import secrets; print(secrets.token_urlsafe(50))"     # copia el resultado para DJANGO_SECRET_KEY
nano .env
```

| Variable | Valor en el servidor |
|---|---|
| `DJANGO_SECRET_KEY` | La clave que generaste |
| `DJANGO_DEBUG` | `false` |
| `DJANGO_ALLOWED_HOSTS` | `IP,sigma.IP-CON-GUIONES.sslip.io,localhost` (con la Elastic IP) |
| `DJANGO_HTTPS` | `false` (es una demostración por http) |
| `WAREHOUSE_PASSWORD`, `ODOO_DB_PASSWORD` | Claves nuevas, inventadas por ti |
| `ODOO_USER`, `ODOO_PASSWORD` | El usuario con que entras a Odoo (los respaldos traen los mismos usuarios que tu PC). Los usa el ETL |
| `WAREHOUSE_HOST`, `WAREHOUSE_PORT`, `ODOO_URL` | Déjalos como están: en el servidor los reemplaza el Compose |

Guarda con `Ctrl+O`, `Enter` y sal con `Ctrl+X`.

## 6. Restaurar las bases y levantar todo

```bash
chmod +x despliegue/*.sh
./despliegue/restaurar_bases.sh
docker compose up -d --build
./despliegue/correr_pipeline.sh --completo
```

- `restaurar_bases.sh` construye la imagen la primera vez (unos minutos), carga Odoo, sus archivos y la base analítica, y aplica las migraciones.
- `correr_pipeline.sh --completo` trae lo nuevo de Odoo y calcula las sugerencias con la validación del modelo.

Listo:
- **Dashboard:** `http://sigma.IP-CON-GUIONES.sslip.io` o `http://IP` (mismos usuarios y contraseñas que en tu PC)
- **Odoo (POS):** `http://odoo.IP-CON-GUIONES.sslip.io` (por ejemplo, para la IP `184.198.241.116`: `http://odoo.184-198-241-116.sslip.io`)

En `.env`, `DJANGO_ALLOWED_HOSTS` debe incluir la IP y el nombre de SIGMA: `IP,sigma.IP-CON-GUIONES.sslip.io,localhost`.

## 7. Programar el pipeline (cron)

```bash
crontab -e
```
Agrega estas dos líneas (todos los días a las 04:30; los domingos, además, valida el modelo):
```
30 4 * * 1-6 /home/ubuntu/sigma-pos/despliegue/correr_pipeline.sh >> /home/ubuntu/sigma-pipeline.log 2>&1
30 4 * * 0   /home/ubuntu/sigma-pos/despliegue/correr_pipeline.sh --completo >> /home/ubuntu/sigma-pipeline.log 2>&1
```
El servidor usa la hora UTC: 04:30 UTC son la 01:30 o 00:30 en Chile, según el horario de verano. Para revisar la última ejecución: `tail -50 ~/sigma-pipeline.log`.

## 8. Uso diario

| Para | Comando (dentro de `~/sigma-pos`) |
|---|---|
| Ver qué está corriendo | `docker compose ps` |
| Ver errores de la web | `docker compose logs --tail 100 web` |
| Correr el pipeline ahora | `./despliegue/correr_pipeline.sh` |
| Traer los últimos cambios de GitHub | `git pull && docker compose up -d --build && docker compose run --rm web python manage.py migrate` |
| Detener todo (sin perder datos) | `docker compose stop` |
| Volver a encender | `docker compose up -d` |

**Learner Lab:** cuando termina la sesión del laboratorio, la instancia se detiene. Al volver: *Start Lab* y, si la instancia quedó detenida, *Instance state → Start*. Los contenedores arrancan solos y la Elastic IP mantiene la dirección. Mientras la instancia esté detenida, el cron no corre. El día de la presentación, enciende el laboratorio con tiempo.

## 9. Problemas comunes

| Síntoma | Solución |
|---|---|
| La web muestra «Bad Request (400)» | Falta la IP en `DJANGO_ALLOWED_HOSTS` del `.env`. Corrígela y ejecuta `docker compose up -d web` |
| La página no carga | Revisa que el Security Group permita el puerto 80 desde tu IP (cada red tiene su IP: casa y sede son distintas) |
| El nombre `….sslip.io` no abre, pero la IP sí | Esa red bloquea `sslip.io`. Entra por `http://IP` (SIGMA) y vuelve a abrir el 8069 para Odoo |
| `restaurar_bases.sh` dice «ya hay datos» | Ya estaba restaurado. Para empezar de cero: `FORZAR=1 ./despliegue/restaurar_bases.sh` (**borra** los datos actuales) |
| El pipeline falla al conectar con Odoo | Revisa `ODOO_USER` y `ODOO_PASSWORD` en `.env`, y que `docker compose ps` muestre `odoo` corriendo |
| `permission denied` al usar `docker` | Cierra la sesión y vuelve a entrar (paso 3) |
