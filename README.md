# SII Resoluciones Monitor

Monitor de resoluciones del SII (Servicio de Impuestos Internos) de Chile.

Descarga, indexa y notifica en tiempo real las resoluciones normativas publicadas por el SII. Incluye busqueda global multi-anio y seguimiento de Empresas Autorizadas (LCE).

## Caracteristicas

- **Monitoreo automatico** — Revisa la pagina del SII cada 60 minutos (configurable)
- **Notificaciones** — Toast de Windows + Email por cada resolucion nueva detectada
- **Reporte diario** — Email consolidado a las 17:00 con todas las resoluciones nuevas del dia
- **Busqueda** — Busca por palabra clave en titulos, descripciones y texto de PDFs
- **Busqueda global** — Multi-anio (2006-actualidad)
- **LCE** — Seguimiento de Empresas Autorizadas del SII
- **Menu interactivo** — CLI amigable o modo monitor en segundo plano

## Instalacion

```bash
# Clonar el repositorio
git clone https://github.com/lfmvcm/RevResol.git
cd RevResol

# Crear entorno virtual
python -m venv .venv
source .venv/bin/activate  # Linux/Mac
# .\.venv\Scripts\activate  # Windows

# Instalar dependencias
pip install -e ".[dev]"

# Configurar credenciales (NUNCA commits el .env)
cp .env.example .env
# Editar .env con tus credenciales SMTP

# Crear estructura de datos y descargar resoluciones
python sii_resoluciones.py --init
```

## Uso

### Menu interactivo
```bash
python sii_resoluciones.py --menu
# o simplemente
python sii_resoluciones.py
```

### Modo monitor (segundo plano)
```bash
python sii_resoluciones.py --monitor --interval 60
```

### Comandos CLI
```bash
python sii_resoluciones.py --once          # Revisar una vez
python sii_resoluciones.py --init          # Descargar todas las resoluciones
python sii_resoluciones.py --search "iva"  # Buscar en indice local
python sii_resoluciones.py --reporte       # Enviar reporte diario ahora
python sii_resoluciones.py --test-alert    # Probar notificaciones
```

### Comandos del menu interactivo
```
listar | l            Muestra resoluciones indexadas
nuevas | once | n     Revisa la pagina
buscar <palabras>     Busca en titulos/descripciones/texto
bglobal <pal> <desde> <hasta>  Busqueda multi-anio
descargar <N>         Descarga PDF de resolucion N
mostrar <N>           Muestra ficha y texto
abrir <N>             Abre el PDF en el visor
cambiar <anio>        Cambia anio (ej: cambiar 2025)
lce                   Lista empresas LCE
lcebuscar <termino>   Busca en LCE
lceanyo <anio>        Cambia anio LCE
lceall                Descarga todos los anios LCE
reporte               Envia reporte diario
email                 Configura SMTP
test                  Prueba notificaciones
```

## Flujo de notificaciones

El monitor automatico ejecuta este ciclo:

1. **Cada 60 minutos**: Revisa la pagina del SII
   - Si hay resoluciones nuevas: envia Toast Windows + Email individual por cada una
   - Descarga el PDF y extrae el texto para busqueda

2. **A las 17:00 (una vez al dia)**: Envia reporte consolidado
   - Email HTML con tabla de todas las resoluciones nuevas del dia
   - Toast de confirmacion en Windows

## Estructura del proyecto

```
RevResol/
├── sii_resoluciones.py      # Script principal
├── pyproject.toml           # Dependencias y configuracion
├── requirements.txt         # Dependencias
├── .env                     # Credenciales SMTP (NO COMMIT)
├── .env.example             # Template de configuracion
├── .gitignore               # Archivos ignorados
├── config/
│   └── config.json          # Configuracion de la app
├── data/
│   ├── resoluciones/        # Indices JSON por anio
│   ├── pdfs/                # PDFs descargados
│   ├── lce/                 # Datos de Empresas Autorizadas
│   └── estado/              # Logs, PID, reportes
├── tests/
│   ├── test_sii_resoluciones.py  # Tests unitarios (27 tests)
│   └── conftest.py               # Fixtures
├── menu.bat                 # Lanzador menu (Windows)
├── monitor.bat              # Lanzador monitor (Windows)
└── README.md
```

## Desarrollo

```bash
# Ejecutar tests
pytest tests/ -v

# Type check
mypy sii_resoluciones.py

# Lint
ruff check .
```

## Configuracion SMTP

Para Gmail, necesitas una **App Password**:
1. Ve a Google Account > Security
2. Activa "Verificacion en 2 pasos"
3. Ve a "Contrasenas de app"
4. Genera una para "Correo"
5. Usa esa contrasena en `SMTP_PASSWORD` dentro de `.env`

## Licencia

MIT
