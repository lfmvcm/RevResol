"""Fixtures compartidos para tests."""
import os
import sys
from unittest.mock import patch

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


@pytest.fixture
def sample_config():
    """Config de ejemplo para tests."""
    return {
        "url_base": "https://www.sii.cl/normativa_legislacion/resoluciones/2026/res_ind2026.htm",
        "intervalo_minutos": 60,
        "smtp_host": "smtp.gmail.com",
        "smtp_port": 587,
        "smtp_user": "test@example.com",
        "smtp_password": "fakepassword",
        "email_from": "test@example.com",
        "email_to": "destino@example.com",
        "reporte_hora": "09:00",
        "reporte_activo": True,
        "lce_url": "https://www.sii.cl/ayudas/ayudas_por_servicios/2047-inscritos_{anyo}-2381.html",
        "lce_anyo": 2025,
    }


@pytest.fixture
def tmp_config(tmp_path, sample_config):
    """Config temporal para tests de archivo."""
    import json

    config_file = tmp_path / "config.json"
    config_file.write_text(json.dumps(sample_config))
    return config_file
