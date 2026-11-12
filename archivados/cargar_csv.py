import os
import django
import pandas as pd

# 1. Conectar el script al entorno de tu proyecto Django
os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'core.settings')
django.setup()

# 2. Importar el modelo (reemplaza 'nombre_app' por el nombre de tu aplicación)
from dashboard.models import VentaPrueba


def poblar_bd():
    print("Cargando train.csv en memoria...")
    df = pd.read_csv('train.csv')
    
    print("Generando objetos de Django...")
    # itertuples() es significativamente más rápido para procesar cientos de miles de filas
    registros = [
        VentaPrueba(
            fecha=row.date,
            tienda_id=row.store,
            item_id=row.item,
            cantidad_vendida=row.sales
        )
        for row in df.itertuples(index=False)
    ]
    
    print("Insertando registros en PostgreSQL...")
    # bulk_create ejecuta una sola instrucción SQL por cada bloque de 10.000 registros
    VentaPrueba.objects.bulk_create(registros, batch_size=10000)
    print(f"Proceso finalizado. {len(registros)} registros insertados correctamente.")

if __name__ == '__main__':
    poblar_bd()