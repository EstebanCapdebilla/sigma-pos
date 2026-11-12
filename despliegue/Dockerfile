# Imagen de SIGMA para el servidor: el dashboard (Django + Gunicorn) y el pipeline (ETL + Prophet).
# La misma imagen sirve para los dos servicios de despliegue/docker-compose.servidor.yml.
# Se construye desde la raíz del proyecto (el compose ya lo hace):
#     docker compose -f docker-compose.yml -f despliegue/docker-compose.servidor.yml build
FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

# Primero las librerías (se reutilizan mientras requirements.txt no cambie).
# Gunicorn es el servidor web de producción; solo se usa dentro de esta imagen.
COPY requirements.txt .
RUN pip install -r requirements.txt gunicorn==23.0.0

COPY . .

# Usuario sin privilegios; logs/ debe poder escribirse (bitácora de seguridad)
RUN useradd --create-home sigma && mkdir -p logs && chown -R sigma:sigma /app
USER sigma

EXPOSE 8000
# Un solo proceso con varios hilos: el bloqueo por intentos fallidos se cuenta en la memoria del proceso.
CMD ["gunicorn", "core.wsgi:application", "--bind", "0.0.0.0:8000", "--workers", "1", "--threads", "4", "--timeout", "120", "--access-logfile", "-"]
