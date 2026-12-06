# SII Resoluciones Monitor (`RevResol`)

[![CI - SII Resoluciones](https://github.com/lfmvcm/RevResol/actions/workflows/python.yml/badge.svg)](https://github.com/lfmvcm/RevResol/actions/workflows/python.yml)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-blue.svg)](https://www.python.org/downloads/)
[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)
[![Code style: ruff](https://img.shields.io/badge/lint-ruff-261230.svg)](https://docs.astral.sh/ruff/)

Herramienta CLI y monitor automatizado en Python para **descargar, indexar, buscar y notificar en tiempo real** las resoluciones normativas publicadas por el **Servicio de Impuestos Internos (SII) de Chile**, incluyendo seguimiento histórico de **Empresas Autorizadas en Libros Contables Electrónicos (LCE)**.

---

## ¿Qué problema resuelve?

En equipos de **integraciones ERP, facturación electrónica (DTE) y cumplimiento tributario**, los cambios normativos del SII impactan directamente validaciones de esquemas, libros contables y procesos productivos. Revisar manualmente el portal es lento y propenso a omisiones.

**RevResol** automatiza todo el ciclo: detecta publicaciones nuevas, descarga los PDFs, extrae su texto completo para búsqueda instantánea multi-año y notifica al equipo por correo electrónico y alertas de escritorio.

---

## Arquitectura y Flujo

```mermaid
flowchart LR
    SII["Portal SII Chile<br/>(Resoluciones + Nómina LCE)"] -->|HTTP / HTMLParser| Scraper["Parser & Indexador<br/>(sii_resoluciones.py)"]
    Scraper -->|Descarga PDF| PDF["Extractor de Texto<br/>(pypdf)"]
    PDF --> Store["Índice Local JSON<br/>(Multi-año 2006–Actual)"]
    Scraper --> LCE["Cache LCE<br/>(RUT / Razón Social)"]
    Store --> CLI["CLI & Menú Interactivo<br/>(Búsqueda local y global)"]
    Store --> Alerts["Motor de Alertas<br/>(Windows Toast + SMTP HTML)"]
```

---

## Características Principales

- **Monitoreo automatizado en segundo plano:** Revisa el portal del SII cada 60 minutos (configurable) con gestión de PID y registro en bitácora.
- **Extracción e indexación de PDFs:** Descarga automáticamente cada resolución y extrae su contenido textual con `pypdf` para búsqueda *full-text*.
- **Búsqueda local y multi-año:** Filtra por número, fecha, título, descripción, fuente o palabras dentro del texto completo (2006–actualidad).
- **Seguimiento de Empresas Autorizadas LCE:** Descarga y consulta la nómina oficial del SII por RUT normalizado, razón social, N° de resolución o año.
- **Notificaciones inmediatas + Reporte diario consolidado:** Alerta por Windows Toast + email individual ante cada nueva resolución, y resumen HTML consolidado diario (17:00 por defecto).
- **Calidad y seguridad:** Credenciales desacopladas mediante `.env`, tipado estático (`mypy`), linting (`ruff`), suite de pruebas (`pytest`) y CI multi-versión en GitHub Actions (Linux + Windows, Python 3.10–3.13).

---

## Instalación

```bash
# 1. Clonar el repositorio
git clone https://github.com/lfmvcm/RevResol.git
cd RevResol

# 2. Crear y activar entorno virtual
python -m venv .venv
# Windows:
.\.venv\Scripts\activate
# Linux / macOS:
source .venv/bin/activate

# 3. Instalar dependencias (incluye herramientas de desarrollo)
pip install -e ".[dev]"

# 4. Configurar variables de entorno (opcional, solo para alertas por correo)
cp .env.example .env
# Completar SMTP_HOST, SMTP_USER, SMTP_PASSWORD, EMAIL_FROM y EMAIL_TO

# 5. Poblar el índice inicial de resoluciones
python sii_resoluciones.py --init
```

---

## Uso

### Menú interactivo
```bash
python sii_resoluciones.py --menu
# o simplemente:
sii-resoluciones
```

### Modo monitor (segundo plano)
```bash
python sii_resoluciones.py --monitor --interval 60
```

### Comandos CLI directos
```bash
python sii_resoluciones.py --once                         # Revisar nuevas publicaciones una vez
python sii_resoluciones.py --init                         # Descargar e indexar el año actual
python sii_resoluciones.py --search "facturación"         # Buscar en el año activo
python sii_resoluciones.py --gsearch "iva" --desde 2024 --hasta 2026
python sii_resoluciones.py --lce-search "76000000-1"      # Consultar empresa en nómina LCE
python sii_resoluciones.py --reporte                      # Enviar reporte diario HTML ahora
python sii_resoluciones.py --test-alert                   # Probar Toast + SMTP
```

<details>
<summary>Ver todos los comandos del menú interactivo</summary>

```text
listar | l                      Muestra resoluciones indexadas
nuevas | once | n               Revisa la página y alerta si hay novedades
buscar <palabras>               Busca en títulos, descripciones y texto de PDFs
bglobal <pal> <desde> <hasta>   Búsqueda global multi-año
descargar <N>                   Descarga PDF de resolución N
mostrar <N>                     Muestra ficha y extracto del texto
abrir <N>                       Abre el PDF en el visor predeterminado
cambiar <año>                   Cambia el año activo (ej: cambiar 2025)
lce                             Lista empresas autorizadas LCE del año activo
lcebuscar <término>             Busca en LCE por RUT, razón social o resolución
lceanyo <año>                   Cambia el año LCE
lceall                          Descarga histórico completo de LCE
lceresumen                      Resumen de empresas LCE por año
lcefind <término>               Busca en histórico completo LCE
reporte                         Envía reporte diario consolidado
email                           Asistente interactivo de configuración SMTP
test                            Envía alerta de prueba
```

</details>

---

## Estructura del Proyecto

```text
RevResol/
├── sii_resoluciones.py          # Módulo principal (parser, indexador, CLI y monitor)
├── pyproject.toml               # Metadatos del paquete, pytest, mypy y ruff
├── requirements.txt             # Dependencias mínimas de ejecución
├── .env.example                 # Plantilla segura de configuración SMTP
├── .github/workflows/python.yml # CI en Linux (Python 3.10–3.13) y Windows
├── tests/
│   ├── conftest.py              # Fixtures compartidos
│   └── test_sii_resoluciones.py # Suite de pruebas unitarias
├── menu.bat / monitor.bat       # Lanzadores rápidos para Windows
├── LICENSE                      # Licencia MIT
└── README.md
```

---

## Desarrollo y Pruebas

```bash
# Ejecutar suite de tests
pytest tests/ -v

# Verificar linting y estilo
ruff check .

# Verificar tipos estáticos
mypy sii_resoluciones.py --ignore-missing-imports
```

---

## Configuración SMTP (Gmail)

Para enviar alertas con Gmail utiliza una **Contraseña de Aplicación (App Password)**:
1. Accede a tu Cuenta de Google → **Seguridad** y habilita la verificación en 2 pasos.
2. Genera una **Contraseña de aplicación** para Correo.
3. Configúrala en `SMTP_PASSWORD` dentro de `.env` *(nunca subas `.env` al repositorio)*.

---

## Autor

**Luis Felipe Muñoz Valenzuela** — Especialista en Integraciones ERP, Backend, Datos & Automatización  
[LinkedIn](https://www.linkedin.com/in/luis-felipe-valenzuela/) · [GitHub](https://github.com/lfmvcm)

## Licencia

Distribuido bajo licencia [MIT](LICENSE).
