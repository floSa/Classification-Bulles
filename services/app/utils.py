# Utilitaires du Dashboard Streamlit
"""
Connecteurs aux bases de données et fonctions de récupération des données.
"""

import os
import io
import logging
import sys
import streamlit as st
from PIL import Image
from pymongo import MongoClient
from minio import Minio

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from common.config import MongoConfig, MinIOConfig

logging.basicConfig(
    level=logging.INFO, 
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)

# =============================================================================
# CONNEXIONS CACHÉES (Singleton Pattern via st.cache_resource)
# =============================================================================

@st.cache_resource
def get_mongo_client():
    """Connecteur persistant MongoDB."""
    try:
        client = MongoClient(MongoConfig.get_uri(), serverSelectionTimeoutMS=2000)
        client.server_info()  # Test de connexion
        return client
    except Exception as e:
        st.sidebar.error(f"❌ MongoDB: {e}")
        return None


@st.cache_resource
def get_minio_client():
    """Connecteur persistant MinIO."""
    try:
        client = Minio(
            MinIOConfig.ENDPOINT,
            access_key=MinIOConfig.ACCESS_KEY,
            secret_key=MinIOConfig.SECRET_KEY,
            secure=MinIOConfig.SECURE
        )
        return client
    except Exception as e:
        st.sidebar.error(f"❌ MinIO: {e}")
        return None

# =============================================================================
# DATA FETCHERS
# =============================================================================

def fetch_spectrogram_image(minio_client, object_key: str):
    """Récupère et convertit une image depuis MinIO."""
    if not minio_client or not object_key:
        return None
    
    try:
        response = minio_client.get_object(MinIOConfig.BUCKET, object_key)
        img_data = response.read()
        response.close()
        response.release_conn()
        return Image.open(io.BytesIO(img_data))
    except Exception:
        return None


def fetch_latest_bubble_complete(mongo_client) -> dict:
    """
    Récupère le dernier document bulle complet avec raw_audio, fft_data et prediction.
    
    Returns:
        dict avec 'raw_audio', 'fft_data', 's3_key', 'prediction', 'label', 'timestamp'
    """
    if not mongo_client:
        return {}
    
    try:
        db = mongo_client[MongoConfig.DATABASE]
        coll = db[MongoConfig.COLLECTION_BUBBLES]
        
        # Chercher le dernier document traité
        query = {"processed": True, "s3_key": {"$exists": True}}
        doc = coll.find_one(query, sort=[("timestamp", -1)])
        
        if doc:
            return {
                "_id": str(doc["_id"]),
                "raw_audio": doc.get("raw_audio", []),
                "fft_data": doc.get("fft_data", {}),
                "s3_key": doc.get("s3_key"),
                "label": doc.get("label"),
                "prediction": doc.get("prediction"),
                "timestamp": doc.get("timestamp"),
                "sample_rate": doc.get("sample_rate", 4009)
            }
    except Exception as e:
        logging.error(f"Erreur fetch_latest_bubble_complete: {e}")
    
    return {}
