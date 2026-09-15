# SII Resoluciones Monitor

**Monitor de resoluciones del SII (Servicio de Impuestos Internos) de Chile.**

Descarga, indexa y notifica en tiempo real las resoluciones normativas publicadas por el SII. Incluye búsqueda global multi-año y seguimiento de Empresas Autorizadas (LCE).

## Caracteristicas

- **Monitoreo automatico** — Revisa la pagina del SII cada X minutos
- **Notificaciones** — Toast de Windows + Email cuando hay resoluciones nuevas
- **Busqueda** — Busca por palabra clave en titulos, descripciones y texto de PDFs
- **Busqueda global** — Multi-anio (2006-actualidad)
- **LCE** — Seguimiento de Empresas Autorizadas del SII
- **Reporte diario** — Envia email automatico con resoluciones nuevas
- **Menu interactivo** — CLI amigable o modo monitor en segundo plano

## Instalación

```bash
# Clonar el repositorio
git clone https://github.com/TU_USUARIO/RevResol.git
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

# Copiar config y crear estructura de datos
python sii_resoluciones.py --init
```

## Uso

### Menú interactivo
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
python sii_resoluciones.py --search "iva"  # Buscar en índice local
python sii_resoluciones.py --reporte       # Enviar reporte diario ahora
python sii_resoluciones.py --test-alert    # Probar notificaciones
```

### Comandos del menú interactivo
```
listar | l            Muestra resoluciones indexadas
nuevas | once | n     Revisa la página
buscar <palabras>     Busca en títulos/descripciones/texto
bglobal <pal> <desde> <hasta>  Búsqueda multi-año
descargar <N>         Descarga PDF de resolución N°
mostrar <N>           Muestra ficha y texto
abrir <N>             Abre el PDF en el visor
cambiar <año>         Cambia año (ej: cambiar 2025)
lce                   Lista empresas LCE
lcebuscar <término>  Busca en LCE
lceanyo <año>         Cambia año LCE
lceall                Descarga todos los años LCE
reporte               Envía reporte diario
email                 Configura SMTP
test                  Prueba notificaciones
```

## Estructura del proyecto

```
RevResol/
├── sii_resoluciones.py   # Script principal
├── pyproject.toml         # Dependencias y configuración
├── requirements.txt       # Dependencias
├── .env                   # Credenciales SMTP (NO COMMIT)
├── .env.example           # Template de configuración
├── .gitignore             # Archivos ignorados
├── config/
│   └── config.json        # Configuración de la app
├── data/
│   ├── resoluciones/      # Índices JSON por año
│   ├── pdfs/              # PDFs descargados
│   ├── lce/               # Datos de Empresas Autorizadas
│   └── estado/            # Logs, PID, reportes
├── tests/
│   ├── test_sii_resoluciones.py  # Tests unitarios
│   └── conftest.py             # Fixtures
├── menu.bat               # Lanzador menú (Windows)
├── monitor.bat            # Lanzador monitor (Windows)
└── README.md
```

## Desarrollo

```bash
# Ejecutar tests
pytest tests/ -v

# Ver cobertura
pytest --cov=sii_resoluciones

# Type check
mypy sii_resoluciones.py

# Lint
ruff check .
```

## Configuración SMTP

Para Gmail, necesitas una **App Password**:
1. Ve a [Google Account → Security](https://myaccount.google.com/security)
2. Activa "Verificación en 2 pasos"
3. Ve a "Contraseñas de app"
4. Genera una para "Correo"
5. Usa esa contraseña en `SMTP_PASSWORD`

## Licencia

MIT
