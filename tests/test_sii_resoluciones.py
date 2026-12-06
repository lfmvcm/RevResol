"""Tests unitarios para sii_resoluciones.py"""
import json
import os
from unittest.mock import patch

from sii_resoluciones import (
    CONFIG_DEFAULT,
    MESES,
    ResolucionesParser,
    lce_imprimir,
    listar,
    load_config,
    load_index,
    normalizar_rut,
    parse_lce,
    parse_resoluciones,
    resolve_paths,
)


# ─── Tests de parser de resoluciones ───

class TestResolucionesParser:
    def test_parse_resolucion_basica(self):
        html = (
            '<h5>Resolución Exenta SII N° 1 del 1 de enero del 2026 '
            '<a href="reso1.pdf">PDF</a></h5>'
            '<span>Fuente test</span>'
        )
        res = parse_resoluciones(html)
        assert len(res) == 1
        assert res[0]["numero"] == 1
        assert res[0]["fecha"] == "2026-01-01"
        assert res[0]["url_pdf"] == "reso1.pdf"
        assert res[0]["fuente"] == "Fuente test"

    def test_parse_resoluciones_multiples(self):
        html = (
            '<h5>Resolución Exenta SII N° 10 del 15 de marzo del 2026</h5>'
            '<p>Primera</p>'
            '<h5>Resolución Exenta SII N° 5 del 1 de enero del 2026</h5>'
            '<p>Segunda</p>'
        )
        res = parse_resoluciones(html)
        assert len(res) == 2
        assert res[0]["numero"] == 10
        assert res[1]["numero"] == 5

    def test_parse_sin_numero(self):
        html = '<h5>Texto sin número</h5><p>Desc</p>'
        res = parse_resoluciones(html)
        assert len(res) == 1
        assert res[0]["numero"] is None

    def test_parse_html_complejo(self):
        html = """
        <h5>Resolución Exenta SII N° 99 del 27 de Julio del 2026
        <a href="https://www.sii.cl/resoluciones/2026/reso99.pdf">Ver PDF</a>
        </h5>
        <p>MATERIA: AUTORIZA EL USO DE DOCUMENTOS TRIBUTARIOS</p>
        <span>SUBDIRECCIÓN DE ASISTENCIA</span>
        """
        res = parse_resoluciones(html)
        assert len(res) == 1
        assert res[0]["numero"] == 99
        assert res[0]["fecha"] == "2026-07-27"
        assert "reso99.pdf" in res[0]["url_pdf"]

    def test_extract_numero_variantes(self):
        assert ResolucionesParser._extract_numero("N° 42") == 42
        assert ResolucionesParser._extract_numero("N°42") == 42
        assert ResolucionesParser._extract_numero("Nº 100") == 100
        assert ResolucionesParser._extract_numero("Sin número") is None

    def test_extract_fecha_todos_meses(self):
        for mes_nombre, mes_num in MESES.items():
            titulo = f"del 15 de {mes_nombre} del 2026"
            fecha = ResolucionesParser._extract_fecha(titulo)
            assert fecha == f"2026-{mes_num:02d}-15", f"Fallo para mes: {mes_nombre}"

    def test_extract_fecha_formato(self):
        assert ResolucionesParser._extract_fecha("del 1 de enero del 2025") == "2025-01-01"
        assert ResolucionesParser._extract_fecha("del 31 de diciembre del 2024") == "2024-12-31"

    def test_extract_fecha_invalida(self):
        assert ResolucionesParser._extract_fecha("sin fecha") == ""
        assert ResolucionesParser._extract_fecha("") == ""


# ─── Tests de parse_lce ───

class TestParseLce:
    def test_parse_lce_basico(self):
        html = """
        <tbody>
        <tr>
            <td>1</td>
            <td>76000000-1</td>
            <td>EMPRESA TEST SPA</td>
            <td>02</td>
            <td>03-01-2025</td>
        </tr>
        </tbody>
        """
        filas = parse_lce(html)
        assert len(filas) == 1
        assert filas[0]["n"] == 1
        assert filas[0]["rut"] == "76000000-1"
        assert filas[0]["razon"] == "EMPRESA TEST SPA"
        assert filas[0]["nres"] == "02"
        assert filas[0]["fecha"] == "03-01-2025"

    def test_parse_lce_multiples(self):
        html = """
        <tbody>
        <tr><td>1</td><td>76000000-1</td><td>EMP1</td><td>01</td><td>01-01-2025</td></tr>
        <tr><td>2</td><td>77000000-2</td><td>EMP2</td><td>02</td><td>02-01-2025</td></tr>
        </tbody>
        """
        filas = parse_lce(html)
        assert len(filas) == 2
        assert filas[0]["n"] == 1
        assert filas[1]["n"] == 2

    def test_parse_lce_html_entities(self):
        html = """
        <tbody>
        <tr><td>1</td><td>76000000-1</td><td>EMP &amp; CIA</td><td>01</td><td>01-01-2025</td></tr>
        </tbody>
        """
        filas = parse_lce(html)
        assert filas[0]["razon"] == "EMP & CIA"

    def test_parse_lce_sin_tbody(self):
        html = """
        <tr><td>1</td><td>76000000-1</td><td>EMP</td><td>01</td><td>01-01-2025</td></tr>
        """
        filas = parse_lce(html)
        assert len(filas) == 1

    def test_parse_lce_fila_incompleta(self):
        html = """
        <tbody>
        <tr><td>1</td><td>76000000-1</td></tr>
        </tbody>
        """
        filas = parse_lce(html)
        assert len(filas) == 0


# ─── Tests de normalizar_rut ───

class TestNormalizarRut:
    def test_rut_con_puntos_guion(self):
        assert normalizar_rut("76.000.000-1") == "760000001"

    def test_rut_solo_guion(self):
        assert normalizar_rut("76000000-1") == "760000001"

    def test_rut_limpio(self):
        assert normalizar_rut("760000001") == "760000001"

    def test_rut_con_k(self):
        assert normalizar_rut("76000000-K") == "76000000K"

    def test_rut_vacio(self):
        assert normalizar_rut("") == ""
        assert normalizar_rut(None) == ""

    def test_rut_ceros_iniciales(self):
        assert normalizar_rut("0076000000-1") == "760000001"

    def test_rut_minuscula_k(self):
        assert normalizar_rut("76000000-k") == "76000000K"


# ─── Tests de config ───

class TestConfig:
    def test_config_default_keys(self):
        required_keys = [
            "url_base", "intervalo_minutos", "smtp_host", "smtp_port",
            "smtp_user", "smtp_password", "email_from", "email_to",
            "reporte_hora", "reporte_activo", "lce_url", "lce_anyo"
        ]
        for key in required_keys:
            assert key in CONFIG_DEFAULT, f"Falta key: {key}"

    def test_load_config_falls_back_to_defaults(self):
        with patch("sii_resoluciones.CONFIG_FILE", "/nonexistent/config.json"):
            cfg = load_config()
            assert cfg["intervalo_minutos"] == 60
            assert cfg["reporte_activo"] is True
            assert cfg["smtp_port"] == 587

    def test_load_config_reads_existing(self, tmp_path):
        config_file = tmp_path / "config.json"
        config_data = {"intervalo_minutos": 30, "smtp_host": "test.com"}
        config_file.write_text(json.dumps(config_data))
        with patch("sii_resoluciones.CONFIG_FILE", str(config_file)), \
             patch.dict(os.environ, {"SMTP_HOST": ""}, clear=False):
            cfg = load_config()
            assert cfg["intervalo_minutos"] == 30
            assert cfg["smtp_host"] == "test.com"
            assert cfg["reporte_activo"] is True  # default preserved


# ─── Tests de resolve_paths ───

class TestResolvePaths:
    def test_resolve_paths_con_url(self):
        cfg = {"url_base": "https://www.sii.cl/normativa_legislacion/resoluciones/2026/res_ind2026.htm"}
        indice, carpeta = resolve_paths(cfg)
        assert "index_2026.json" in indice
        assert "2026" in carpeta

    def test_resolve_paths_sin_year(self):
        cfg = {"url_base": "https://www.sii.cl/normativa_legislacion/resoluciones/res_ind.htm"}
        indice, carpeta = resolve_paths(cfg)
        assert "index.json" in indice


# ─── Tests de load_index / save_index ───

class TestIndex:
    def test_load_index_inexistente(self):
        assert load_index("/nonexistent/index.json") == {}

    def test_load_index_existente(self, tmp_path):
        index_file = tmp_path / "index.json"
        data = {"reso1.pdf": {"numero": 1}}
        index_file.write_text(json.dumps(data))
        idx = load_index(str(index_file))
        assert idx["reso1.pdf"]["numero"] == 1


class TestFormatoSalida:
    def test_lce_imprimir_nres_string(self, caplog):
        empresa = {
            "n": 1,
            "rut": "76000000-1",
            "razon": "EMPRESA TEST SPA",
            "nres": "02",
            "fecha": "03-01-2025",
        }
        with caplog.at_level("INFO"):
            lce_imprimir(empresa)
        assert "Res.   02" in caplog.text
        assert "EMPRESA TEST SPA" in caplog.text

    def test_listar_acepta_numero_none(self, tmp_path, caplog):
        index_file = tmp_path / "index_2026.json"
        data = {
            "reso_sin_num.pdf": {
                "numero": None,
                "fecha": "",
                "titulo": "Resolución sin número",
                "texto": "",
            }
        }
        index_file.write_text(json.dumps(data), encoding="utf-8")
        cfg = {
            "url_base": "https://www.sii.cl/normativa_legislacion/resoluciones/2026/res_ind2026.htm",
            "indice": str(index_file),
            "carpeta_pdfs": str(tmp_path),
        }
        with caplog.at_level("INFO"):
            listar(cfg)
        assert "Resolución sin número" in caplog.text
