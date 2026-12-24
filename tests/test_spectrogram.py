# Tests de génération de spectrogrammes
"""
Tests unitaires pour les fonctions de transformation audio -> image.
"""

import sys
import os
import io
import numpy as np
import pytest
from PIL import Image

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..', 'services'))

from common.config import IMG_SIZE
from transformation.utils import create_spectrogram_image


def test_spectrogram_creation():
    """Test la création d'un spectrogramme."""
    # Signal de test simple (sinusoïde)
    fs = 4000
    duration = 0.2
    t = np.linspace(0, duration, int(fs * duration))
    test_signal = (np.sin(2 * np.pi * 440 * t) * 0.5).tolist()
    
    # Création du spectrogramme
    img_buffer, db_min, db_max = create_spectrogram_image(test_signal, fs)
    
    # Vérifications
    assert isinstance(img_buffer, io.BytesIO), "Devrait retourner un BytesIO"
    assert img_buffer.getbuffer().nbytes > 0, "Le buffer ne devrait pas être vide"
    assert db_min < db_max, "db_min devrait être inférieur à db_max"


def test_spectrogram_image_size():
    """Test que l'image a la bonne taille."""
    fs = 4000
    test_signal = np.random.randn(800).tolist()
    
    img_buffer, _, _ = create_spectrogram_image(test_signal, fs)
    
    # Vérifier les dimensions
    image = Image.open(img_buffer)
    assert image.size == IMG_SIZE, f"Image devrait être {IMG_SIZE}, obtenu {image.size}"
    assert image.mode == 'L', "Image devrait être en niveaux de gris (mode 'L')"


def test_spectrogram_rejects_too_short_signal():
    """Un signal trop court lève une erreur (le service marque alors la bulle en erreur)."""
    with pytest.raises(ValueError):
        create_spectrogram_image([0.0, 0.1, -0.1], 4000)
