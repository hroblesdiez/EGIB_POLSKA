# -*- coding: utf-8 -*-

import requests, os
from lxml import etree
import logging
import geopandas as gpd
import pandas as pd
from requests import Request
from tqdm import tqdm
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry
from powiaty_url_wfs import powiaty
from dotenv import load_dotenv

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s: %(message)s')

load_dotenv() 

class WMSProcessor:
    def __init__(self, max_workers=3, batch_size=1000, 
                 batch_pause=30, request_delay=(0.5, 1.0), checkpoint_file="checkpoint.pkl"):
        """
        Procesador WMS con control de velocidad y recuperación de errores.
        
        Args:
            max_workers (int): Número máximo de hilos concurrentes (recomendado: 2-5)
            batch_size (int): Número de registros por lote
            batch_pause (int): Pausa en segundos entre lotes
            request_delay (tuple): Rango de pausa entre peticiones (min, max)
            checkpoint_file (str): Archivo para guardar progreso
        """
        self.max_workers = max_workers
        self.batch_size = batch_size
        self.batch_pause = batch_pause
        self.request_delay = request_delay
        self.checkpoint_file = checkpoint_file
        
        # Configurar sesión HTTP con reintentos
        self.session = requests.Session()
        retry_strategy = Retry(
            total=3,
            backoff_factor=2,
            status_forcelist=[429, 500, 502, 503, 504],
        )
        adapter = HTTPAdapter(max_retries=retry_strategy)
        self.session.mount("http://", adapter)
        self.session.mount("https://", adapter)
        
        self.layers = [
            'dzialki',
            'kontury_klasyfikacyjne',
            'opisy_konturow_klasyfikacyjnych',
            'uzytki',
            'opisy_uzytkow'
        ]
        self.data = powiaty 

    def get_wfs_with_centroids(self, wfs_url, layer_name, format, version, crs_centroid=2180, crs_output=4326):
    
        """  Descarga datos desde un WFS, calcula centroides con proyección adecuada y los devuelve en EPSG:4326.
            Args:
                wfs_url (str): URL del endpoint WFS.
                layer_name (str): Nombre de la capa (typeName).
                crs_centroid (int): EPSG a usar para el cálculo del centroide (debe ser proyectado).
                crs_output (int): EPSG de salida para geometría y centroides (normalmente 4326).
            Returns:
                GeoDataFrame: GeoDataFrame con columnas 'geometry' y 'centroid' (ambas en EPSG:4326), o None si falla. """
    
        try:
            # Preparar los parámetros WFS
            params = dict(
                service='WFS',
                version= version,
                request='GetFeature',
                typeNames=layer_name,
                outputFormat=format,
                SRSNAME=f"EPSG:{crs_output}",
            )

            # Construir la URL completa
            wfs_request_url = Request('GET', wfs_url, params=params).prepare().url
            print(wfs_request_url)
            logging.info(f"Solicitando datos WFS desde: {wfs_request_url}")

            # Leer los datos GeoJSON
            gdf = gpd.read_file(wfs_request_url)

            if gdf.empty:
                logging.warning("El GeoDataFrame está vacío. Verifica el nombre de la capa o parámetros.")
                return None

            logging.info(f"{len(gdf)} entidades cargadas correctamente.")

            # Reproyectar para calcular centroides con precisión métrica
            gdf_proj = gdf.to_crs(crs_centroid)
            gdf['centroid'] = gdf_proj.centroid.to_crs(crs_output)

            # Asegurar CRS de salida en geometría
            gdf = gdf.to_crs(crs_output)
            gdf['X'] = gdf["centroid"].x
            gdf['Y'] = gdf["centroid"].y
            logging.info("Cálculo de centroides completado.")
            return gdf

        except Exception as e:
            logging.error(f"Error al procesar datos WFS: {e}")
            return None
    
    def export_gdf_to_postgis(self, gdf, table_name, dbname, host, port,
                              user, password, schema):
        """
        Exporta un GeoDataFrame a una base de datos PostGIS usando SQLAlchemy.
        """
        try:
            # Importaciones al inicio
            from sqlalchemy import create_engine
            
            # Debug: verificar que las librerías están disponibles
            import sqlalchemy
            import psycopg2
            logging.info(f"Usando SQLAlchemy {sqlalchemy.__version__} y psycopg2 {psycopg2.__version__}")
            
            # Preparar GeoDataFrame para exportación (manejar múltiples geometrías)
            gdf_export = gdf.copy()
            
            # Convertir columnas de geometría adicionales a WKT (excepto la geometría activa)
            geometry_columns = [col for col in gdf_export.columns if gdf_export[col].dtype.name == 'geometry']
            active_geometry = gdf_export.geometry.name
            
            for col in geometry_columns:
                if col != active_geometry:
                    logging.info(f"Convirtiendo columna de geometría '{col}' a WKT")
                    gdf_export[f"{col}_wkt"] = gdf_export[col].to_wkt()
                    gdf_export = gdf_export.drop(columns=[col])
            
            # Crear conexión a PostgreSQL
            dbname = os.getenv("DB_NAME")
            host = os.getenv("DB_HOST")
            port = os.getenv("DB_PORT")
            user = os.getenv("DB_USER")
            password = os.getenv("DB_PASSWORD")
            schema = os.getenv("DB_SCHEMA")
            connection_string = f"postgresql://{user}:{password}@{host}:{port}/{dbname}"
            engine = create_engine(connection_string)
            
            logging.info(f"Conectando a PostgreSQL: {host}:{port}/{dbname}")
            
            # Exportar directamente a PostGIS
            gdf_export.to_postgis(
                name=table_name,
                con=engine,
                schema=schema,
                if_exists='replace',  # Reemplazar si existe
                index=True,
                index_label='gdf_index' #Evitar conflicto de nombre con campo id ya existente
            )
            
            logging.info(f"Tabla '{schema}.{table_name}' exportada correctamente a PostGIS.")
            return True
            
        except ImportError as e:
            logging.error(f"Error de importación: {e}")
            logging.error("Instala las dependencias con: pip install sqlalchemy psycopg2-binary")
            return False
        except Exception as ex:
            logging.error(f"Error al exportar a PostGIS: {ex}")
            return False



# Función principal actualizada
def main():
    # Configurar procesador WMS
    processor = WMSProcessor(
        max_workers=3,          # 3 hilos concurrentes (conservador)
        batch_size=1000,        # 1000 registros por lote
        batch_pause=30,         # 30 segundos entre lotes
        request_delay=(0.5, 1.0),  # 0.5-1.0 segundos entre peticiones
        checkpoint_file="wms_checkpoint.pkl"
    )
    
    try:
        for powiat in processor.data:
            gdf_result = processor.get_wfs_with_centroids(powiat['wfs_url'], powiat['layer_name'], powiat['format'], powiat['version'])
            
            if gdf_result is None:
                logging.error(f"No se pudieron cargar los datos WFS de {powiat['powiat']}. Terminando ejecución.")
            # Exportar a PostGIS
            if gdf_result is not None and processor.export_gdf_to_postgis(gdf_result, powiat['powiat'], schema=powiat['woj']):
                    logging.info(f"Datos de {powiat['powiat']} exportados exitosamente a PostGIS")
        
    except KeyboardInterrupt:
        logging.info("Proceso interrumpido por el usuario. El progreso se ha guardado.")
    except Exception as e:
        logging.error(f"Error en el procesamiento principal: {e}")



if __name__ == "__main__":
    main()