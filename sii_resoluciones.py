#!/usr/bin/env python3
import argparse
import html
import json
import logging
import os
import platform
import re
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
from datetime import datetime
from html.parser import HTMLParser
from typing import Any, Optional

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

try:
    import pypdf
except ImportError:
    pypdf = None

try:
    import winotify
except ImportError:
    winotify = None

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
    handlers=[
        logging.StreamHandler(sys.stdout),
    ],
)
log = logging.getLogger("sii_resoluciones")

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
CONFIG_DIR = os.path.join(BASE_DIR, "config")
DATA_DIR = os.path.join(BASE_DIR, "data")
RESOL_DIR = os.path.join(DATA_DIR, "resoluciones")
PDFS_DIR = os.path.join(DATA_DIR, "pdfs")
LCE_DIR = os.path.join(DATA_DIR, "lce")
ESTADO_DIR = os.path.join(DATA_DIR, "estado")

CONFIG_FILE = os.path.join(CONFIG_DIR, "config.json")
LCE_TODOS = os.path.join(LCE_DIR, "lce_todos.json")
ESTADO_REPORTE = os.path.join(ESTADO_DIR, "reporte_diario.json")
MONITOR_LOG = os.path.join(ESTADO_DIR, "monitor.log")
MONITOR_PID = os.path.join(ESTADO_DIR, "monitor.pid")

CONFIG_DEFAULT = {
    "url_base": "https://www.sii.cl/normativa_legislacion/resoluciones/2026/res_ind2026.htm",
    "intervalo_minutos": 60,
    "smtp_host": "",
    "smtp_port": 587,
    "smtp_user": "",
    "smtp_password": "",
    "email_from": "",
    "email_to": "",
    "reporte_hora": "17:00",
    "reporte_activo": True,
    "lce_url": "https://www.sii.cl/ayudas/ayudas_por_servicios/2047-inscritos_{anyo}-2381.html",
    "lce_anyo": 2025,
}

MESES = {
    "enero": 1, "febrero": 2, "marzo": 3, "abril": 4, "mayo": 5, "junio": 6,
    "julio": 7, "agosto": 8, "septiembre": 9, "octubre": 10, "noviembre": 11, "diciembre": 12,
}


def load_config() -> dict[str, Any]:
    cfg: dict[str, Any] = {}
    if os.path.exists(CONFIG_FILE):
        with open(CONFIG_FILE, "r", encoding="utf-8") as f:
            cfg = json.load(f)
    merged = dict(CONFIG_DEFAULT)
    merged.update(cfg)
    env_map = {
        "SMTP_HOST": "smtp_host",
        "SMTP_PORT": "smtp_port",
        "SMTP_USER": "smtp_user",
        "SMTP_PASSWORD": "smtp_password",
        "EMAIL_FROM": "email_from",
        "EMAIL_TO": "email_to",
    }
    for env_key, cfg_key in env_map.items():
        val = os.environ.get(env_key)
        if val:
            merged[cfg_key] = int(val) if cfg_key == "smtp_port" else val
    return merged


def save_config(cfg: dict[str, Any]) -> None:
    asegurar_dirs()
    with open(CONFIG_FILE, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)


def asegurar_dirs() -> None:
    for d in (CONFIG_DIR, DATA_DIR, RESOL_DIR, PDFS_DIR, LCE_DIR, ESTADO_DIR):
        os.makedirs(d, exist_ok=True)


def ruta_local(p: Optional[str]) -> Optional[str]:
    if not p:
        return p
    return p if os.path.isabs(p) else os.path.join(BASE_DIR, p)


def get_anyo(cfg: dict[str, Any]) -> str:
    m = re.search(r"/resoluciones/(\d{4})/", cfg["url_base"])
    return m.group(1) if m else ""


def resolve_paths(cfg: dict[str, Any]) -> tuple[str, str]:
    anyo = get_anyo(cfg)
    indice = cfg.get("indice") or (
        os.path.join(RESOL_DIR, f"index_{anyo}.json") if anyo else os.path.join(RESOL_DIR, "index.json")
    )
    carpeta = cfg.get("carpeta_pdfs") or (
        os.path.join(PDFS_DIR, anyo) if anyo else PDFS_DIR
    )
    return indice, carpeta


def fetch_html(url: str) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        data = resp.read()
    return data.decode(resp.headers.get_content_charset() or "utf-8", errors="replace")


class ResolucionesParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.in_h5: bool = False
        self.in_p: bool = False
        self.in_span: bool = False
        self.buf: list[str] = []
        self.current: Optional[dict[str, Any]] = None
        self.resoluciones: list[dict[str, Any]] = []
        self._last_resolucion: Optional[dict[str, Any]] = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, Optional[str]]]) -> None:
        attrs_dict = dict(attrs)
        if tag == "h5":
            self.in_h5 = True
            self.buf = []
            self.current = {"numero": None, "titulo": "", "url_pdf": "", "descripcion": "", "fuente": "", "fecha": ""}
        elif tag == "p" and self.current is not None:
            self.in_p = True
            self.buf = []
        elif tag == "span" and (self.current is not None or self._last_resolucion is not None):
            self.in_span = True
            self.buf = []
        elif tag == "a" and self.current is not None:
            href = attrs_dict.get("href", "")
            if href and re.search(r"reso\d+\.pdf", href, re.IGNORECASE):
                self.current["url_pdf"] = href

    def handle_endtag(self, tag: str) -> None:
        if tag == "h5":
            self.in_h5 = False
            if self.current is not None:
                self.current["titulo"] = self._clean(self.buf)
                self.current["numero"] = self._extract_numero(self.current["titulo"])
                self.current["fecha"] = self._extract_fecha(self.current["titulo"])
                self.resoluciones.append(self.current)
                self._last_resolucion = self.current
                self.current = None
        elif tag == "p":
            self.in_p = False
            if self.current is not None:
                self.current["descripcion"] = self._clean(self.buf)
        elif tag == "span":
            self.in_span = False
            if self.current is not None:
                self.current["fuente"] = self._clean(self.buf)
            elif self._last_resolucion is not None and not self._last_resolucion.get("fuente"):
                self._last_resolucion["fuente"] = self._clean(self.buf)

    def handle_data(self, data: str) -> None:
        if self.in_h5 or self.in_p or self.in_span:
            self.buf.append(data)

    @staticmethod
    def _clean(chunks: list[str]) -> str:
        return " ".join("".join(chunks).split())

    @staticmethod
    def _extract_numero(titulo: str) -> Optional[int]:
        m = re.search(r"N[°º]\s*(\d+)", titulo)
        return int(m.group(1)) if m else None

    @staticmethod
    def _extract_fecha(titulo: str) -> str:
        m = re.search(r"del\s+(\d{1,2})\s+de\s+([a-zñáéíóú]+)\s+del\s+(\d{4})", titulo, re.IGNORECASE)
        if m:
            mes = MESES.get(m.group(2).lower())
            if mes:
                return f"{m.group(3)}-{mes:02d}-{int(m.group(1)):02d}"
        return ""


def parse_resoluciones(html_text: str) -> list[dict[str, Any]]:
    parser = ResolucionesParser()
    parser.feed(html_text)
    return parser.resoluciones


def load_index(path: str) -> dict[str, Any]:
    if os.path.exists(path):
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    return {}


def save_index(path: str, index: dict[str, Any]) -> None:
    asegurar_dirs()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(index, f, ensure_ascii=False, indent=2)


def download_pdf(url: str, path: str) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"})
    with urllib.request.urlopen(req, timeout=60) as resp:
        data = resp.read()
    with open(path, "wb") as f:
        f.write(data)
    return path


def extract_pdf_text(path: str) -> str:
    if pypdf is None:
        return ""
    try:
        reader = pypdf.PdfReader(path)
        return "\n".join((page.extract_text() or "") for page in reader.pages)
    except (pypdf.errors.PdfReadError, OSError) as e:
        log.warning("No se pudo extraer texto de %s: %s", path, e)
        return ""


def notify_toast(titulo: str, mensaje: str, url: str) -> bool:
    if winotify is None:
        return False
    try:
        toast = winotify.Notification(app_id="Monitor Resoluciones SII", title=titulo, msg=mensaje)
        if url:
            toast.add_actions(label="Abrir", launch=url)
        toast.show()
        return True
    except (OSError, RuntimeError) as e:
        log.warning("Toast notification falló: %s", e)
        return False


def _enviar_email(cfg: dict[str, Any], asunto: str, cuerpo_plano: str, cuerpo_html: Optional[str] = None) -> bool:
    import smtplib
    from email.message import EmailMessage

    host = cfg.get("smtp_host", "").strip()
    port = int(cfg.get("smtp_port", 587) or 587)
    user = cfg.get("smtp_user", "").strip()
    password = cfg.get("smtp_password", "").strip()
    email_from = cfg.get("email_from", "").strip() or user
    email_to = cfg.get("email_to", "").strip()
    if not host or not email_to:
        log.warning("Email no configurado (smtp_host o email_to vacío)")
        return False
    if not user or not password:
        log.warning("Credenciales SMTP no configuradas (smtp_user o smtp_password vacío)")
        return False

    msg = EmailMessage()
    msg["Subject"] = asunto
    msg["From"] = email_from
    msg["To"] = email_to
    msg.set_content(cuerpo_plano)
    if cuerpo_html:
        msg.add_alternative(cuerpo_html, subtype="html")

    servidor = None
    try:
        if port == 465:
            servidor = smtplib.SMTP_SSL(host, port, timeout=30)
        else:
            servidor = smtplib.SMTP(host, port, timeout=30)
            servidor.ehlo()
            servidor.starttls()
            servidor.ehlo()
        if user:
            servidor.login(user, password)
        servidor.send_message(msg)
        log.info("Email enviado a %s: %s", email_to, asunto)
        return True
    except smtplib.SMTPAuthenticationError as e:
        log.error("Autenticación SMTP falló (credenciales inválidas): %s", e)
        return False
    except smtplib.SMTPConnectError as e:
        log.error("No se pudo conectar a SMTP %s:%d: %s", host, port, e)
        return False
    except smtplib.SMTPException as e:
        log.error("Error SMTP: %s", e)
        return False
    except (OSError, TimeoutError) as e:
        log.error("Error de red enviando email: %s", e)
        return False
    finally:
        if servidor:
            try:
                servidor.quit()
            except smtplib.SMTPException:
                pass


def notify_email(cfg: dict[str, Any], titulo: str, mensaje: str, url: str) -> bool:
    cuerpo = mensaje
    if url:
        cuerpo += f"\n\nVer resolución: {url}"
    return _enviar_email(cfg, titulo, cuerpo)


def check_once(cfg: dict[str, Any], notificar: bool = True) -> tuple[list[dict[str, Any]], int]:
    html_text = fetch_html(cfg["url_base"])
    resoluciones = parse_resoluciones(html_text)
    base_url = cfg["url_base"].rsplit("/", 1)[0] + "/"

    indice, carpeta = resolve_paths(cfg)
    index = load_index(indice)
    nuevas: list[dict[str, Any]] = []
    for r in sorted(resoluciones, key=lambda x: x["numero"] or 0, reverse=True):
        clave = os.path.basename(r["url_pdf"])
        if clave in index:
            continue
        r["url"] = urllib.parse.urljoin(base_url, r["url_pdf"])
        r["archivo_local"] = ""
        r["texto"] = ""
        r["agregada"] = datetime.now().isoformat(timespec="seconds")
        try:
            os.makedirs(carpeta, exist_ok=True)
            pdf_path = os.path.join(carpeta, clave)
            download_pdf(r["url"], pdf_path)
            r["archivo_local"] = os.path.relpath(pdf_path, BASE_DIR)
            r["texto"] = extract_pdf_text(pdf_path)
        except (OSError, TimeoutError) as e:
            log.error("Error descargando %s: %s", r["url"], e)
        index[clave] = r
        nuevas.append(r)

    if nuevas and notificar:
        for r in nuevas:
            mensaje = f"Nueva {r['titulo']}\n{r['descripcion']}\n{r['url']}"
            log.info("ALERTA: %s", mensaje)
            notify_toast(r["titulo"], r["descripcion"], r["url"])
            if notify_email(cfg, r["titulo"], mensaje, r["url"]):
                log.info("Email enviado para resolución N° %s", r.get("numero"))
    elif nuevas:
        log.info("Índice poblado con %d resolución(es).", len(nuevas))

    save_index(indice, index)
    return nuevas, len(resoluciones)


def buscar(cfg: dict[str, Any], query: str) -> None:
    anyo = get_anyo(cfg)
    indice, _ = resolve_paths(cfg)
    index = load_index(indice)

    combinado: dict[str, Any] = {}
    for clave, r in index.items():
        registro = dict(r)
        registro["anio"] = anyo
        registro["descargada"] = bool(r.get("archivo_local"))
        combinado[clave] = registro

    en_web = False
    try:
        html_text = fetch_html(cfg["url_base"])
        resols = parse_resoluciones(html_text)
        en_web = True
        base = cfg["url_base"].rsplit("/", 1)[0] + "/"
        for r in resols:
            clave = os.path.basename(r["url_pdf"])
            if clave in combinado:
                continue
            registro = dict(r)
            registro["url"] = urllib.parse.urljoin(base, r["url_pdf"])
            registro["archivo_local"] = ""
            registro["texto"] = ""
            registro["anio"] = anyo
            registro["descargada"] = False
            combinado[clave] = registro
    except (OSError, TimeoutError) as e:
        log.warning("No se pudo acceder a la web del SII: %s", e)

    q = query.lower()
    palabras = [p for p in q.split() if p]
    coincidencias: list[dict[str, Any]] = []
    for clave, r in combinado.items():
        campos = " ".join([
            str(r.get("numero", "")),
            r.get("titulo", ""),
            r.get("descripcion", ""),
            r.get("fuente", ""),
            r.get("fecha", ""),
            r.get("texto", ""),
        ]).lower()
        if all(p in campos for p in palabras):
            coincidencias.append(r)

    if not coincidencias:
        if en_web:
            log.info("Sin resultados.")
        else:
            log.info("Sin resultados (sin conexión; solo índices locales).")
        return

    coincidencias.sort(key=lambda r: (r.get("fecha") or "", r.get("numero") or 0), reverse=True)
    log.info("%d resultado(s) en el año %s:\n", len(coincidencias), anyo)
    for r in coincidencias:
        estado = " (no descargada)" if not r.get("descargada") else ""
        log.info("  N° %s | %s%s", r.get("numero") or "-", r.get("fecha") or "-", estado)
        log.info("    %s", r.get("titulo") or "-")
        if r.get("descripcion"):
            log.info("    %s", r["descripcion"])
        if r.get("texto"):
            pos = r["texto"].lower().find(palabras[0])
            if pos != -1:
                inicio = max(0, pos - 60)
                fragmento = " ".join(r["texto"][inicio:pos + 160].split())
                log.info("    …%s…", fragmento)
        if r.get("url"):
            log.info("    %s", r["url"])
        log.info("")


def _anyos_indexados() -> list[int]:
    anios: set[int] = set()
    try:
        for f in os.listdir(RESOL_DIR):
            m = re.fullmatch(r"index_(\d{4})\.json", f)
            if m:
                anios.add(int(m.group(1)))
    except FileNotFoundError:
        pass
    return sorted(anios)


def buscar_global(cfg: dict[str, Any], query: str, desde: Optional[int] = None, hasta: Optional[int] = None) -> None:
    palabras = [p.lower() for p in query.split() if p]
    if not palabras:
        log.warning("Especifica una palabra o palabras a buscar.")
        return
    anios = _anyos_indexados()
    if not anios:
        log.warning("No hay índices indexados. Ejecuta '--init' para cada año.")
        return
    if desde is None:
        desde = min(anios)
    if hasta is None:
        hasta = max(anios)
    desde, hasta = int(desde), int(hasta)
    if desde > hasta:
        desde, hasta = hasta, desde

    coincidencias: list[dict[str, Any]] = []
    for anyo in range(hasta, desde - 1, -1):
        indice = os.path.join(RESOL_DIR, f"index_{anyo}.json")
        if not os.path.exists(indice):
            continue
        for clave, r in load_index(indice).items():
            campos = " ".join([
                str(r.get("numero", "")),
                r.get("titulo", ""),
                r.get("descripcion", ""),
                r.get("fuente", ""),
                r.get("fecha", ""),
                r.get("texto", ""),
            ]).lower()
            if all(p in campos for p in palabras):
                reg = dict(r)
                reg["anio"] = anyo
                reg["clave"] = clave
                coincidencias.append(reg)

    if not coincidencias:
        log.info("Sin resultados para '%s' entre %d y %d.", query, desde, hasta)
        return

    coincidencias.sort(key=lambda r: (r["anio"], r.get("fecha") or "", r.get("numero") or 0), reverse=True)
    log.info("%d resultado(s) para '%s' en los años %d-%d:\n", len(coincidencias), query, desde, hasta)
    for r in coincidencias:
        estado = " (no descargada)" if not r.get("archivo_local") else ""
        log.info("  %d | N° %s | %s%s", r["anio"], r.get("numero") or "-", r.get("fecha") or "-", estado)
        log.info("    %s", r.get("titulo") or "-")
        if r.get("descripcion"):
            log.info("    %s", r["descripcion"])
        if r.get("texto"):
            pos = r["texto"].lower().find(palabras[0])
            if pos != -1:
                inicio = max(0, pos - 60)
                fragmento = " ".join(r["texto"][inicio:pos + 160].split())
                log.info("    …%s…", fragmento)
        if r.get("url"):
            log.info("    %s", r["url"])
        log.info("")


def lce_url_anyo(cfg: dict[str, Any], anyo: int) -> str:
    plantilla = cfg.get("lce_url", "https://www.sii.cl/ayudas/ayudas_por_servicios/2047-inscritos_{anyo}-2381.html")
    return plantilla.replace("{anyo}", str(anyo))


def lce_cargar(cfg: dict[str, Any], anyo: int) -> list[dict[str, Any]]:
    cache = os.path.join(LCE_DIR, f"lce_{anyo}.json")
    asegurar_dirs()
    if os.path.exists(cache):
        with open(cache, "r", encoding="utf-8") as f:
            return json.load(f)
    html_text = fetch_html(lce_url_anyo(cfg, anyo))
    filas = parse_lce(html_text)
    with open(cache, "w", encoding="utf-8") as f:
        json.dump(filas, f, ensure_ascii=False, indent=2)
    return filas


def parse_lce(html_text: str) -> list[dict[str, Any]]:
    filas: list[dict[str, Any]] = []
    tbody = re.search(r"<tbody>(.*?)</tbody>", html_text, re.S)
    bloq = tbody.group(1) if tbody else html_text
    for tr in re.findall(r"<tr[^>]*>(.*?)</tr>", bloq, re.S):
        tds = re.findall(r"<td[^>]*>(.*?)</td>", tr, re.S)
        if len(tds) >= 5:
            def limp(x: str) -> str:
                x = re.sub(r"<[^>]*>", "", x)
                x = html.unescape(x)
                return " ".join(x.split())
            try:
                n = int(limp(tds[0]) or 0)
            except ValueError:
                n = 0
            filas.append({
                "n": n,
                "rut": limp(tds[1]),
                "razon": limp(tds[2]),
                "nres": limp(tds[3]),
                "fecha": limp(tds[4]),
            })
    return filas


def normalizar_rut(s: str) -> str:
    t = re.sub(r"[^0-9kK]", "", str(s or "")).upper()
    if not t:
        return ""
    cuerpo = t[:-1].lstrip("0") or "0"
    return cuerpo + t[-1]


def lce_imprimir(empresa: dict[str, Any]) -> None:
    log.info("%4d | RUT %-14s | Res. %4d | %s | %s",
             empresa["n"], empresa["rut"], empresa["nres"], empresa["fecha"], empresa["razon"])


def lce_listar(cfg: dict[str, Any]) -> None:
    anyo = int(cfg.get("lce_anyo", 2025))
    try:
        empresas = lce_cargar(cfg, anyo)
    except (OSError, TimeoutError) as e:
        log.error("No se pudo obtener las empresas del año %d: %s", anyo, e)
        return
    log.info("%d empresa(s) inscritas en LCE para el año %d:\n", len(empresas), anyo)
    for e in empresas:
        lce_imprimir(e)


def lce_buscar(cfg: dict[str, Any], query: str) -> None:
    anyo = int(cfg.get("lce_anyo", 2025))
    q = query.strip()
    if not q:
        log.warning("Indica un RUT, razón social, N° de resolución o fecha a buscar.")
        return
    try:
        empresas = lce_cargar(cfg, anyo)
    except (OSError, TimeoutError) as e:
        log.error("No se pudo obtener las empresas del año %d: %s", anyo, e)
        return
    qnorm = normalizar_rut(q)
    qdig = re.sub(r"\D", "", q)
    qlow = q.lower()
    tiene_digito = bool(re.search(r"[0-9]", q))
    coinc: list[dict[str, Any]] = []
    for e in empresas:
        en = normalizar_rut(e["rut"])
        edig = re.sub(r"\D", "", e["rut"])
        texto = " ".join([e["razon"].lower(), e["nres"].lower(), e["fecha"].lower()])
        if tiene_digito and ((qnorm and qnorm == en) or (qdig and len(qdig) >= 3 and qdig in edig)):
            coinc.append(e)
            continue
        if qlow and qlow in texto:
            coinc.append(e)
    if not coinc:
        log.info("Sin resultados para '%s' en el año %d.", q, anyo)
        return
    log.info("%d resultado(s) para '%s' en LCE %d:\n", len(coinc), q, anyo)
    for e in coinc:
        lce_imprimir(e)
    resols = sorted({e["nres"] for e in coinc})
    log.info("\nN° de resolución asociada: %s", " / ".join(resols))


def lce_cambiar_anyo(cfg: dict[str, Any], anyo: str) -> None:
    try:
        anyo_int = int(anyo)
    except ValueError:
        log.warning("Año inválido. Uso: lceanyo <año>  ej: lceanyo 2024")
        return
    if not (2005 <= anyo_int <= 2030):
        log.warning("Año fuera de rango (entre 2005 y 2030).")
        return
    cfg["lce_anyo"] = anyo_int
    save_config(cfg)
    log.info("Año LCE cambiado a %d.", anyo_int)


LCE_TODOS = os.path.join(LCE_DIR, "lce_todos.json")


def lce_todos_cargar() -> Optional[dict[str, list[dict[str, Any]]]]:
    if os.path.exists(LCE_TODOS):
        with open(LCE_TODOS, "r", encoding="utf-8") as f:
            return json.load(f)
    return None


def lce_actualizar_todos(cfg: dict[str, Any]) -> dict[str, list[dict[str, Any]]]:
    asegurar_dirs()
    desde = 2006
    hasta = int(datetime.now().year) + 1
    todos: dict[str, list[dict[str, Any]]] = {}
    errores: list[Any] = []
    for anyo in range(hasta, desde - 1, -1):
        try:
            filas = lce_cargar(cfg, anyo)
            for f in filas:
                f["anio"] = anyo
            todos[str(anyo)] = filas
        except urllib.error.HTTPError:
            errores.append(anyo)
        except (OSError, TimeoutError) as e:
            errores.append(f"{anyo} ({e})")
    with open(LCE_TODOS, "w", encoding="utf-8") as f:
        json.dump(todos, f, ensure_ascii=False, indent=2)
    total = sum(len(v) for v in todos.values())
    log.info("Se guardaron %d años y %d empresas en %s.", len(todos), total, LCE_TODOS)
    if errores:
        log.warning("Años sin datos: %s", ", ".join(str(e) for e in sorted(errores)))
    return todos


def lce_reportar_todos(cfg: dict[str, Any], query: Optional[str], solo_resumen: bool = False) -> None:
    todos = lce_todos_cargar()
    if not todos:
        log.warning("No existe %s. Ejecuta 'lceall' para descargar todos los años primero.", LCE_TODOS)
        return
    if solo_resumen or not query:
        log.info("Empresas LCE por año:\n")
        for anyo_str in sorted(todos.keys(), reverse=True):
            n = len(todos[anyo_str])
            log.info("  %s: %d empresa(s)", anyo_str, n)
        log.info("\nTotal: %d empresa(s) en %d año(s).", sum(len(v) for v in todos.values()), len(todos))
        return


def lce_buscar_todos(cfg: dict[str, Any], query: str) -> None:
    q = query.strip()
    if not q:
        log.warning("Indica un RUT, razón social, N° de resolución o fecha a buscar.")
        return
    todos = lce_todos_cargar()
    if not todos:
        log.warning("No existe %s. Ejecuta 'lceall' para descargar todos los años primero.", LCE_TODOS)
        return
    qnorm = normalizar_rut(q)
    qdig = re.sub(r"\D", "", q)
    qlow = q.lower()
    tiene_digito = bool(re.search(r"[0-9]", q))
    coinc: list[tuple[str, dict[str, Any]]] = []
    for anyo_str, empresas in todos.items():
        for e in empresas:
            en = normalizar_rut(e["rut"])
            edig = re.sub(r"\D", "", e["rut"])
            texto = " ".join([e["razon"].lower(), e["nres"].lower(), e["fecha"].lower()])
            if tiene_digito and ((qnorm and qnorm == en) or (qdig and len(qdig) >= 3 and qdig in edig)):
                coinc.append((anyo_str, e))
                continue
            if qlow and qlow in texto:
                coinc.append((anyo_str, e))
    if not coinc:
        log.info("Sin resultados para '%s' en todos los años.", q)
        return
    coinc.sort(key=lambda x: (-int(x[0]), -(x[1].get("n") or 0)))
    log.info("%d resultado(s) para '%s' en todos los años:\n", len(coinc), q)
    for anyo_str, e in coinc:
        log.info("Año %s | N° %4d | RUT %-14s | Res. %4d | %s | %s",
                 anyo_str, e["n"], e["rut"], e["nres"], e["fecha"], e["razon"])
    resols = sorted({e["nres"] for _, e in coinc})
    log.info("\nN° de resolución asociada: %s", " / ".join(resols))


def listar(cfg: dict[str, Any]) -> None:
    indice, _ = resolve_paths(cfg)
    index = load_index(indice)
    if not index:
        log.warning("Índice vacío. Ejecuta primero: python sii_resoluciones.py --init")
        return
    for clave, r in sorted(index.items(), key=lambda kv: kv[1].get("numero") or 0, reverse=True):
        texto = " [con texto]" if r.get("texto") else " [sin texto]"
        log.info("N° %4d | %s | %s%s", r.get("numero"), r.get("fecha"), r.get("titulo"), texto)


def test_alert(cfg: dict[str, Any]) -> None:
    mensaje = "Prueba de alerta del Monitor de Resoluciones SII."
    titulo = "Monitor Resoluciones SII"
    url = "https://www.sii.cl"
    indice, _ = resolve_paths(cfg)
    index = load_index(indice)
    if index:
        ultima = max(index.values(), key=lambda r: r.get("numero") or 0)
        url = ultima.get("url") or url
    log.info(mensaje)
    log.info("Link de prueba: %s", url)
    toast_ok = notify_toast(titulo, "Prueba de notificación de Windows", url)
    email_ok = notify_email(cfg, titulo, mensaje, url)
    log.info("Toast Windows: %s", "OK" if toast_ok else "no disponible")
    log.info("Email: %s", "OK" if email_ok else "no configurado o falló (revisa smtp_*/email_to)")


def configurar_email(cfg: dict[str, Any]) -> None:
    campos = [
        ("email_to", "Correo de destino de las alertas/reporte", "email"),
        ("smtp_host", "Servidor SMTP (ej: smtp.gmail.com)", "texto"),
        ("smtp_port", "Puerto SMTP (587 o 465)", "int"),
        ("smtp_user", "Usuario SMTP (correo remitente)", "email"),
        ("smtp_password", "Contraseña/aplicación SMTP", "texto"),
        ("email_from", "Correo remitente ('From') — vacío usa smtp_user", "email"),
    ]
    log.info("Configuración de correo (deja vacío y Enter para no cambiar cada campo):")
    while True:
        log.info("")
        log.info("  email_to     = %s", cfg.get("email_to") or "(vacío)")
        log.info("  smtp_host    = %s", cfg.get("smtp_host") or "(vacío)")
        log.info("  smtp_port    = %s", cfg.get("smtp_port", 587))
        log.info("  smtp_user    = %s", cfg.get("smtp_user") or "(vacío)")
        log.info("  smtp_password= %s", "***" if cfg.get("smtp_password") else "(vacío)")
        log.info("  email_from   = %s", cfg.get("email_from") or "(vacío = usa smtp_user)")
        log.info("")
        log.info("Opciones:")
        log.info("  1-6  editar cada campo")
        log.info("  t     enviar una alerta de prueba a este correo")
        log.info("  g     guardar y salir")
        log.info("  s     salir sin guardar")
        op = input("  opción> ").strip().lower()
        if op in ("s", "salir", "q", "quit"):
            log.info("Sin cambios.")
            return
        if op in ("g", "guardar", ""):
            save_config(cfg)
            log.info("Configuración de correo guardada.")
            return
        if op in ("t", "test"):
            test_alert(cfg)
            continue
        try:
            idx = int(op) - 1
        except ValueError:
            log.warning("Opción inválida.")
            continue
        if idx < 0 or idx >= len(campos):
            log.warning("Opción inválida.")
            continue
        clave, etiqueta, tipo = campos[idx]
        nuevo = input(f"  {etiqueta} [{cfg.get(clave) or ''}] (Enter para conservar): ").strip()
        if nuevo == "":
            log.info("  Sin cambio.")
            continue
        if tipo == "int":
            try:
                cfg[clave] = int(nuevo)
            except ValueError:
                log.warning("  Valor inválido; debe ser un número.")
                continue
        elif tipo == "email" and not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", nuevo):
            log.warning("  Correo con formato inválido.")
            continue
        else:
            cfg[clave] = nuevo
        log.info("  Actualizado.")


def _leer_estado_reporte() -> dict[str, Any]:
    if os.path.exists(ESTADO_REPORTE):
        try:
            with open(ESTADO_REPORTE, "r", encoding="utf-8") as f:
                return json.load(f)
        except (json.JSONDecodeError, OSError) as e:
            log.warning("Error leyendo estado del reporte: %s", e)
    return {}


def _guardar_estado_reporte(estado: dict[str, Any]) -> None:
    asegurar_dirs()
    with open(ESTADO_REPORTE, "w", encoding="utf-8") as f:
        json.dump(estado, f, ensure_ascii=False, indent=2)


def enviar_reporte_diario(cfg: dict[str, Any]) -> bool:
    anyo = get_anyo(cfg)
    indice, _ = resolve_paths(cfg)
    check_once(cfg, notificar=False)
    index = load_index(indice)
    estado = _leer_estado_reporte()
    ultimo_envio = estado.get("ultimo_envio", "2000-01-01T00:00:00")

    nuevas = [r for r in index.values() if r.get("agregada") and r["agregada"] >= ultimo_envio]
    nuevas.sort(key=lambda r: r.get("numero") or 0, reverse=True)

    if not nuevas:
        log.info("Reporte diario: sin resoluciones nuevas, no se envía.")
        return False

    def escapar(t: Optional[str]) -> str:
        return (t or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")

    filas_plano: list[str] = []
    filas_html: list[str] = []
    for r in nuevas:
        num = r.get("numero") or "?"
        fecha = r.get("fecha") or ""
        titulo = escapar(r.get("titulo"))
        url = r.get("url") or ""
        filas_plano.append(f"N° {num} | {fecha} | {titulo} | {url}")
        filas_html.append(
            f"<tr><td>{num}</td><td>{fecha}</td><td>{titulo}</td>"
            f"<td><a href='{url}'>Abrir PDF</a></td></tr>"
        )

    n = len(nuevas)
    hoy = datetime.now().strftime("%d-%m-%Y")
    asunto = f"Resoluciones SII nuevas – {hoy} ({n})"
    cuerpo_plano = f"Resoluciones SII nuevas desde el último envío ({n}):\n\n" + "\n".join(filas_plano)
    cuerpo_html = (
        "<html><body>"
        f"<p><b>Resoluciones SII nuevas desde el último envío ({n}):</b></p>"
        "<table border='1' cellpadding='4' cellspacing='0' style='border-collapse:collapse'>"
        "<tr style='background:#eee'><th>N°</th><th>Fecha</th><th>Título</th><th>PDF</th></tr>"
        + "".join(filas_html)
        + "</table>"
        f"<p><small>Resoluciones del año {anyo} publicadas por el SII. Enlaces directos al PDF.</small></p>"
        "</body></html>"
    )

    ok = _enviar_email(cfg, asunto, cuerpo_plano, cuerpo_html)
    if ok:
        estado["ultimo_envio"] = datetime.now().isoformat(timespec="seconds")
        estado["fecha"] = datetime.now().strftime("%Y-%m-%d")
        _guardar_estado_reporte(estado)
        log.info("Reporte diario enviado: %d resolución(es).", n)
    else:
        log.error("Reporte diario: falló el envío del correo.")
    return ok


def _reporte_si_procede(cfg: dict[str, Any], registrar: Any) -> None:
    if not cfg.get("reporte_activo", True):
        return
    hora_str = str(cfg.get("reporte_hora", "17:00")).strip()
    ahora = datetime.now()
    if ahora.strftime("%H:%M") < hora_str:
        return
    estado = _leer_estado_reporte()
    if estado.get("fecha") == ahora.strftime("%Y-%m-%d"):
        return
    try:
        ok = enviar_reporte_diario(cfg)
        if ok:
            registrar("Reporte diario enviado.")
            notify_toast("Reporte Diario SII", "Reporte diario enviado correctamente.", "")
        else:
            registrar("Reporte diario no enviado (sin resoluciones nuevas).")
    except (OSError, TimeoutError) as e:
        registrar(f"Error en reporte diario: {e}")


def descargar_resolucion(cfg: dict[str, Any], n: str) -> None:
    n_int = int(n)
    html_text = fetch_html(cfg["url_base"])
    resols = parse_resoluciones(html_text)
    r = next((x for x in resols if x.get("numero") == n_int), None)
    if not r:
        log.warning("No se encontró la resolución N° %d en la página.", n_int)
        return
    indice, carpeta = resolve_paths(cfg)
    os.makedirs(carpeta, exist_ok=True)
    base = cfg["url_base"].rsplit("/", 1)[0] + "/"
    clave = os.path.basename(r["url_pdf"])
    url = urllib.parse.urljoin(base, r["url_pdf"])
    path = os.path.join(carpeta, clave)
    download_pdf(url, path)
    r["url"] = url
    r["archivo_local"] = os.path.relpath(path, BASE_DIR)
    r["texto"] = extract_pdf_text(path)
    r["agregada"] = datetime.now().isoformat(timespec="seconds")
    idx = load_index(indice)
    idx[clave] = r
    save_index(indice, idx)
    estado = "OK" if r["texto"] else "sin texto"
    log.info("Descargada: %s\n  %s\n  Texto: %s", r["titulo"], path, estado)


def mostrar_resolucion(cfg: dict[str, Any], n: str) -> None:
    indice, _ = resolve_paths(cfg)
    idx = load_index(indice)
    r = next((v for v in idx.values() if v.get("numero") == int(n)), None)
    if not r:
        log.warning("La resolución N° %s no está indexada. Prueba: descargar %s", n, n)
        return
    log.info("")
    log.info("N° %s — %s", r.get("numero"), r.get("titulo"))
    log.info("  Fecha:       %s", r.get("fecha") or "-")
    if r.get("descripcion"):
        log.info("  Descripción: %s", r["descripcion"])
    if r.get("fuente"):
        log.info("  Fuente:      %s", r["fuente"])
    log.info("  URL:         %s", r.get("url"))
    if r.get("archivo_local"):
        log.info("  Archivo:     %s", r.get("archivo_local"))
    if r.get("texto"):
        log.info("  --- Texto (primeros 600 caracteres) ---")
        log.info("  %s", " ".join(r["texto"][:600].split()))


def abrir_pdf(cfg: dict[str, Any], n: str) -> None:
    indice, _ = resolve_paths(cfg)
    idx = load_index(indice)
    r = next((v for v in idx.values() if v.get("numero") == int(n)), None)
    if not r:
        log.info("La resolución N° %s no está indexada. Descargando...", n)
        descargar_resolucion(cfg, n)
        idx = load_index(indice)
        r = next((v for v in idx.values() if v.get("numero") == int(n)), None)
    ruta = ruta_local(r.get("archivo_local")) if r else None
    if ruta and os.path.exists(ruta):
        if platform.system() == "Windows":
            os.startfile(ruta)
        elif platform.system() == "Darwin":
            subprocess.Popen(["open", ruta])
        else:
            subprocess.Popen(["xdg-open", ruta])
        log.info("Abriendo %s", ruta)
    else:
        log.warning("No se pudo abrir el PDF.")


def cambiar_anyo(cfg: dict[str, Any], nuevo: str) -> None:
    if not re.fullmatch(r"\d{4}", nuevo):
        log.warning("Año inválido. Uso: cambiar <año>  ej: cambiar 2025")
        return
    url = cfg["url_base"]
    url = re.sub(r"/resoluciones/\d{4}/", f"/resoluciones/{nuevo}/", url)
    url = re.sub(r"res_ind\d{4}\.htm", f"res_ind{nuevo}.htm", url)
    cfg["url_base"] = url
    save_config(cfg)
    log.info("URL actualizada: %s", url)
    indice, _ = resolve_paths(cfg)
    if not os.path.exists(indice):
        log.info("Construyendo índice del año %s...", nuevo)
        check_once(cfg, notificar=False)
        log.info("Listo.")
    else:
        log.info("El año %s ya estaba indexado.", nuevo)


def mostrar_ayuda() -> None:
    log.info("""
Comandos:
  listar | l            Muestra las resoluciones indexadas del año actual
  nuevas | once | n     Revisa la página y alerta si hay resoluciones nuevas
  buscar <palabras>     Busca en títulos, descripciones y texto de los PDF
  bglobal <pal> <desde> <hasta>  Busca la palabra en todos los años (ej: bglobal iva 2024 2026)
  descargar <N>         Descarga el PDF de la resolución N° (si no existe)
  mostrar <N>           Muestra la ficha y texto de la resolución N°
  abrir <N>             Abre el PDF de la resolución N° en el visor
  cambiar <año>         Cambia el año a revisar (ej: cambiar 2025)
  lce                   Lista las empresas autorizadas LCE del año actual
  lcebuscar <término>   Busca en LCE por RUT, razón social, N° res o fecha
  lceanyo <año>         Cambia el año de las empresas LCE (ej: lceanyo 2024)
  lceall                Descarga todos los años de LCE y los guarda en lce_todos.json
  lceresumen            Muestra cuántas empresas hay por año (archivo local)
  lcefind <término>     Busca en LCE en todos los años a la vez (archivo local)
  reporte               Envía el correo diario con las resoluciones nuevas ahora
  email                 Configura el correo de destino y SMTP de las alertas
  test                  Envía una alerta de prueba (toast Windows + email)
  ayuda | ?             Muestra este menú
  salir | exit | q      Termina el menú
""")





def menu(cfg: dict[str, Any]) -> None:
    while True:
        try:
            linea = input("SII> ").strip()
        except (EOFError, KeyboardInterrupt):
            break
        if not linea:
            continue
        comando, _, resto = linea.partition(" ")
        resto = resto.strip()
        c = comando.lower()
        if c in ("salir", "exit", "q", "quit", "0"):
            log.info("Hasta luego.")
            break
        try:
            if c in ("ayuda", "help", "?", "menu", "m"):
                mostrar_ayuda() if c in ("ayuda", "help", "?") else _mostrar_menu(cfg)
            elif c in ("l", "listar", "lista"):
                listar(cfg)
            elif c in ("n", "nuevas", "once", "revisar"):
                nuevas, total = check_once(cfg, notificar=True)
                log.info("%d nueva(s), %d resolución(es) en la página.", len(nuevas), total)
            elif c in ("b", "buscar", "s"):
                if resto:
                    buscar(cfg, resto)
                else:
                    log.warning("Uso: buscar <palabras>")
            elif c in ("bg", "bglobal", "global", "buscar2"):
                if resto:
                    partes = resto.split()
                    try:
                        hasta = int(partes[-1])
                        desde = int(partes[-2])
                        query = " ".join(partes[:-2])
                        if not query:
                            raise ValueError
                        buscar_global(cfg, query, desde, hasta)
                    except ValueError:
                        log.warning("Uso: bg <palabra> <año_desde> <año_hasta>  ej: bg iva 2024 2026")
                else:
                    log.warning("Uso: bg <palabra> <año_desde> <año_hasta>  ej: bg iva 2024 2026")
            elif c in ("d", "descargar"):
                if resto:
                    descargar_resolucion(cfg, resto)
                else:
                    log.warning("Uso: descargar <N>")
            elif c in ("mostrar", "show"):
                if resto:
                    mostrar_resolucion(cfg, resto)
                else:
                    log.warning("Uso: mostrar <N>")
            elif c in ("a", "abrir"):
                if resto:
                    abrir_pdf(cfg, resto)
                else:
                    log.warning("Uso: abrir <N>")
            elif c in ("c", "cambiar", "año", "anio", "fecha"):
                if resto:
                    cambiar_anyo(cfg, resto)
                else:
                    log.warning("Uso: cambiar <año>  ej: cambiar 2025")
            elif c == "lce":
                lce_listar(cfg)
            elif c in ("lcbuscar", "lcebuscar", "lceb"):
                if resto:
                    lce_buscar(cfg, resto)
                else:
                    log.warning("Uso: lcbuscar <RUT | razón social | N° res | fecha>")
            elif c == "lceanyo":
                if resto:
                    lce_cambiar_anyo(cfg, resto)
                else:
                    log.warning("Uso: lceanyo <año>  ej: lceanyo 2024")
            elif c in ("lceall", "lcedescargar"):
                lce_actualizar_todos(cfg)
            elif c in ("lceresumen", "lcesum"):
                lce_reportar_todos(cfg, None, solo_resumen=True)
            elif c in ("lcefind", "lcef", "lcebuscartodos"):
                if resto:
                    lce_buscar_todos(cfg, resto)
                else:
                    log.warning("Uso: lcefind <RUT | razón social | N° res | fecha>")
            elif c in ("reporte", "r"):
                enviar_reporte_diario(cfg)
            elif c in ("email", "correo", "mail"):
                configurar_email(cfg)
            elif c in ("test", "t"):
                test_alert(cfg)
            else:
                log.warning("Comando no reconocido. Escribe 'ayuda'.")
        except ValueError:
            log.warning("'%s' no es un número válido.", resto)
        except (OSError, TimeoutError) as e:
            log.error("Error: %s", e)



def monitor(cfg: dict[str, Any], intervalo: float, logfile: Optional[str] = None) -> None:
    if logfile is None:
        logfile = MONITOR_LOG
    asegurar_dirs()

    file_handler: Optional[logging.FileHandler] = None
    if logfile:
        file_handler = logging.FileHandler(logfile, encoding="utf-8")
        file_handler.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(message)s", "%Y-%m-%d %H:%M:%S"))
        log.addHandler(file_handler)

    def registrar(msg: str) -> None:
        log.info(msg)

    registrar(f"Monitor iniciado. Revisando cada {intervalo} minutos.")
    while True:
        inicio = time.time()
        try:
            cfg_actual = load_config()
            nuevas, total = check_once(cfg_actual, notificar=True)
            registrar(f"Revisión OK. {len(nuevas)} nueva(s), {total} en total. Año: {get_anyo(cfg_actual)}")
            _reporte_si_procede(cfg_actual, registrar)
        except (OSError, TimeoutError) as e:
            registrar(f"Error en revisión: {e}")
        tiempo = intervalo * 60 - (time.time() - inicio)
        if tiempo > 0:
            time.sleep(tiempo)


def _monitor_activo(pid_file: str) -> bool:
    if not os.path.exists(pid_file):
        return False
    try:
        with open(pid_file, "r", encoding="utf-8") as f:
            pid = int(f.read().strip())
    except (ValueError, OSError):
        return False
    if pid <= 0:
        return False
    if platform.system() != "Windows":
        try:
            os.kill(pid, 0)
            return True
        except (OSError, ProcessLookupError):
            return False
    try:
        import ctypes
        kernel32 = ctypes.windll.kernel32
        h = kernel32.OpenProcess(0x1000, False, pid)
        if not h:
            return False
        try:
            exit_code = ctypes.c_ulong()
            kernel32.GetExitCodeProcess(h, ctypes.byref(exit_code))
            return exit_code.value == 259
        finally:
            kernel32.CloseHandle(h)
    except (OSError, ValueError, AttributeError):
        return False


def lanzar_app(cfg: dict[str, Any], intervalo: float) -> None:
    pid_file = MONITOR_PID
    asegurar_dirs()
    if not _monitor_activo(pid_file):
        try:
            script = os.path.abspath(__file__)
            args = [sys.executable, script, "--background-monitor", "--interval", str(intervalo)]
            flags = getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "DETACHED_PROCESS", 0)
            proc = subprocess.Popen(
                args,
                creationflags=flags,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            with open(pid_file, "w", encoding="utf-8") as f:
                f.write(str(proc.pid))
            log.info("Monitor en segundo plano iniciado (PID %d). Log: %s", proc.pid, MONITOR_LOG)
        except (OSError, subprocess.SubprocessError) as e:
            log.error("No se pudo iniciar el monitor en segundo plano: %s", e)
    else:
        log.info("El monitor en segundo plano ya está activo.")
    menu(cfg)


def main() -> None:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, OSError):
            pass
    ap = argparse.ArgumentParser(description="Monitor de resoluciones del SII de Chile")
    ap.add_argument("--interval", type=float, default=None, help="Minutos entre revisiones (modo monitor)")
    ap.add_argument("--monitor", action="store_true", help="Lanza el monitor en segundo plano y abre el menú")
    ap.add_argument("--background-monitor", action="store_true", help=argparse.SUPPRESS)
    ap.add_argument("--once", action="store_true", help="Revisa una vez y termina")
    ap.add_argument("--init", action="store_true", help="Descarga todas las resoluciones y construye el índice")
    ap.add_argument("--search", metavar="QUERY", help="Busca palabras clave en el índice local")
    ap.add_argument("--gsearch", metavar="QUERY", help="Busca la palabra en todos los años (usa --desde/--hasta para el rango)")
    ap.add_argument("--desde", type=int, nargs="?", const=None, default=None, help="Año inicial para --gsearch")
    ap.add_argument("--hasta", type=int, nargs="?", const=None, default=None, help="Año final para --gsearch")
    ap.add_argument("--list", action="store_true", help="Lista las resoluciones indexadas")
    ap.add_argument("--menu", action="store_true", help="Inicia el menú interactivo de comandos")
    ap.add_argument("--test-alert", action="store_true", help="Envía una alerta de prueba (toast + Email)")
    ap.add_argument("--reporte", action="store_true", help="Envía el correo diario ahora (manual/para probar)")
    ap.add_argument("--email", action="store_true", help="Configura el correo de destino y SMTP de las alertas (interactivo)")
    ap.add_argument("--lce-list", action="store_true", help="Lista las empresas autorizadas LCE del año actual")
    ap.add_argument("--lce-search", metavar="TERMINO", help="Busca en LCE por RUT, razón social, N° res o fecha")
    ap.add_argument("--lce-year", type=int, metavar="AÑO", help="Cambia el año de las empresas LCE")
    ap.add_argument("--lce-all", action="store_true", help="Descarga todos los años de LCE y los guarda en lce_todos.json")
    ap.add_argument("--lce-search-all", metavar="TERMINO", help="Busca en LCE en todos los años a la vez (archivo local)")
    ap.add_argument("--lce-resumen", action="store_true", help="Muestra cuántas empresas hay por año (archivo local)")
    args = ap.parse_args()

    cfg = load_config()
    asegurar_dirs()

    if args.background_monitor:
        intervalo = args.interval if args.interval is not None else cfg.get("intervalo_minutos", 60)
        monitor(cfg, intervalo, logfile=MONITOR_LOG)
    elif args.lce_search_all:
        lce_buscar_todos(cfg, args.lce_search_all)
    elif args.lce_resumen:
        lce_reportar_todos(cfg, None, solo_resumen=True)
    elif args.lce_all:
        lce_actualizar_todos(cfg)
    elif args.lce_year:
        lce_cambiar_anyo(cfg, str(args.lce_year))
    elif args.lce_search:
        lce_buscar(cfg, args.lce_search)
    elif args.lce_list:
        lce_listar(cfg)
    elif args.reporte:
        enviar_reporte_diario(cfg)
    elif args.email:
        configurar_email(cfg)
    elif args.test_alert:
        test_alert(cfg)
    elif args.search:
        buscar(cfg, args.search)
    elif args.gsearch:
        buscar_global(cfg, args.gsearch, args.desde, args.hasta)
    elif args.list:
        listar(cfg)
    elif args.menu:
        menu(cfg)
    elif args.init:
        check_once(cfg, notificar=False)
        indice, carpeta = resolve_paths(cfg)
        log.info("Archivos PDF en: %s", os.path.abspath(carpeta))
        log.info("Índice en: %s", os.path.abspath(indice))
    elif args.once:
        nuevas, total = check_once(cfg, notificar=True)
        log.info("%d nueva(s), %d resolución(es) en la página.", len(nuevas), total)
    elif args.monitor:
        intervalo = args.interval if args.interval is not None else cfg.get("intervalo_minutos", 60)
        lanzar_app(cfg, intervalo)
    elif args.interval is not None:
        intervalo = args.interval
        monitor(cfg, intervalo)
    else:
        menu(cfg)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        log.info("\nDetenido.")
        sys.exit(0)
