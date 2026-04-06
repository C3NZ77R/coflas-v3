# COFLAS PRO v3.0

Script de terminal para analizar partidos de tenis y generar:

- ganador probable
- prediccion `Over/Under 8.5` del primer set
- salida legible en terminal
- exportes a JSON y CSV

Actualmente el proyecto tiene dos motores de datos:

- `odds`: usa The Odds API y trabaja con cuotas reales
- `sofa`: usa SofaScore publico y trabaja con heuristicas sin cuotas

El modo con mayor cobertura real hoy es `sofa`.

## Instalacion

```bash
pip install -r requirements.txt
```

Dependencias actuales:

- `requests>=2.28.0`
- `python-dotenv>=1.0.0`

Para soporte completo de zonas horarias por nombre:

```bash
pip install tzdata
```

## Modo web

Ahora el proyecto tambien puede correrse como app web local.

Levantar servidor:

```bash
python web.py
```

Abrir en navegador:

```text
http://127.0.0.1:5000
```

Endpoints principales:

- `/`: interfaz web
- `/api/health`: estado simple
- `/api/matches`: JSON con partidos y estadisticas

Ejemplo de consulta directa:

```text
/api/matches?provider=sofa&days=1&top=1&q=navone
```

## Modo Telegram

Tambien puedes correr el proyecto como bot de Telegram.

Levantar bot:

```bash
python telegram_bot.py
```

Variable necesaria en `.env`:

- `TELEGRAM_BOT_TOKEN`

Comandos principales del bot:

- `/sofa`
- `/odds`
- `/top`
- `/buscar navone`
- `/live`
- `/future`
- `/run --sofa --top --buscar navone`

Detalles completos en [TELEGRAM_BOT.md](/data/data/com.termux/files/home/coflas-v3/TELEGRAM_BOT.md).

## Despliegue en Netlify

El frontend se publica como carpeta estática (`public`) mientras que las rutas `/api/health` y `/api/matches` se ejecutan como funciones Python en `netlify/functions`.
1. Netlify usa el comando `python -m pip install -r requirements.txt && python scripts/prepare_netlify.py`, publica desde `public` y apunta a `netlify/functions` según `netlify.toml`.
2. `scripts/prepare_netlify.py` copia `templates/index.html` y el contenido de `static/` dentro de `public/`, de modo que el UI se puede servir sin Flask.
3. Antes de desplegar localmente o en CI, vuelve a ejecutar el script para mantener actualizado `public/`.
4. Ajusta las variables de entorno en el panel de Netlify (`ODDS_API_KEY`, `SOFA_KEY`, `COFLAS_TZ`, `COFLAS_REGIONS`, `COFLAS_SOFA_CACHE_*`, etc.) para que las funciones puedan acceder a los proveedores correspondientes.
5. La configuración incluye un redireccionamiento de `/api/*` a `/.netlify/functions/:splat`, por lo que la interfaz sigue llamando a `/api/matches` sin cambios.

## Archivos principales

- [coflas.py](/data/data/com.termux/files/home/coflas-v3/coflas.py): script principal
- [web.py](/data/data/com.termux/files/home/coflas-v3/web.py): servidor Flask para interfaz web y API JSON
- [requirements.txt](/data/data/com.termux/files/home/coflas-v3/requirements.txt): dependencias
- [.env](/data/data/com.termux/files/home/coflas-v3/.env): configuracion local
- [DOCUMENTACION_COFLAS.txt](/data/data/com.termux/files/home/coflas-v3/DOCUMENTACION_COFLAS.txt): documentacion extensa
- [CHULETA_COMANDOS.txt](/data/data/com.termux/files/home/coflas-v3/CHULETA_COMANDOS.txt): referencia rapida
- [.coflas_sofa_cache.json](/data/data/com.termux/files/home/coflas-v3/.coflas_sofa_cache.json): cache local de SofaScore
- [templates/index.html](/data/data/com.termux/files/home/coflas-v3/templates/index.html): vista principal web
- [static/style.css](/data/data/com.termux/files/home/coflas-v3/static/style.css): estilos de la interfaz
- [static/app.js](/data/data/com.termux/files/home/coflas-v3/static/app.js): cliente JS para filtros, refresh y render

## Variables de entorno

Variables mas importantes:

- `ODDS_API_KEY`: necesaria para el modo `odds`
- `COFLAS_MAX_WORKERS`: hilos por defecto
- `COFLAS_TIMEOUT`: timeout por request
- `COFLAS_TZ`: zona horaria por defecto
- `COFLAS_REGIONS`: regiones por defecto en The Odds API
- `COFLAS_SOFA_DAYS`: dias por defecto en SofaScore
- `COFLAS_SOFA_CACHE_TTL_HOURS`: vida del cache local SofaScore
- `COFLAS_SOFA_CACHE_FILE`: ruta del cache local
- `SOFA_KEY`: (opcional) llave RapidAPI para SofaScore; la app la usa cuando la ruta pública devuelve `403 challenge` y necesita caer en la versión autenticada.
- `SOFA_BASE`, `SOFA_HOST`: overrides opcionales de la API de RapidAPI (los valores por defecto ya están configurados en el código).
- `TELEGRAM_BOT_TOKEN`: token del bot de Telegram para `telegram_bot.py`

## Modos de trabajo

### Modo `odds`

Usa The Odds API.

Flujo:

1. Descarga torneos de tenis.
2. Descarga cuotas H2H por torneo.
3. Toma la mejor cuota por jugador.
4. Elimina vig.
5. Calcula ganador del set 1 y `Over/Under 8.5`.

Ventaja:
- trabaja con cuotas reales

Limitacion:
- la cobertura depende por completo de tu plan y de lo que devuelva la API

### Modo `sofa`

Usa SofaScore publico.

Flujo:

1. Descarga partidos live y programados por fecha.
2. Filtra por estados utiles.
3. Excluye dobles por defecto.
4. Carga historial reciente por jugador/equipo.
5. Estima ganador y `Over/Under 8.5` con heuristicas.

Ventaja:
- muchisima mas cobertura de tenis live y futuro

Limitacion:
- no usa cuotas reales
- las predicciones son heuristicas

## Comandos principales

### Basicos

Analisis normal:

```bash
python coflas.py
```

Modo SofaScore:

```bash
python coflas.py --sofa
```

Solo picks fuertes:

```bash
python coflas.py --top
```

Buscar un jugador:

```bash
python coflas.py --buscar navone
```

Ejecutar en loop:

```bash
python coflas.py --loop 30
```

### Modo `odds`

```bash
python coflas.py --provider odds
python coflas.py --provider odds --top
python coflas.py --provider odds --include-inactive --force-all-tennis
python coflas.py --provider odds --scan-upcoming
python coflas.py --provider odds --buscar kalinskaya
```

### Modo `sofa`

```bash
python coflas.py --sofa
python coflas.py --sofa --sofa-days 1
python coflas.py --sofa --sofa-days 1 --top
python coflas.py --sofa --sofa-days 0 --top --sofa-no-history
python coflas.py --sofa --sofa-days 1 --buscar navone
```

### Exportes

```bash
python coflas.py --sofa --json-out salida.json
python coflas.py --sofa --csv-out salida.csv
python coflas.py --sofa --json-out salida.json --csv-out salida.csv
```

## Referencia de flags

### Generales

- `--provider {odds,sofa}`: selecciona fuente de datos
- `--sofa`: atajo para `--provider sofa`
- `--loop N`: repite cada `N` minutos
- `--top`: deja solo `TOP` y `BUENA`
- `--buscar TEXTO` / `--player TEXTO`: filtra por jugador
- `--max-workers N`: paralelismo
- `--timeout N`: timeout por request
- `--api-base URL`: override de API base
- `--tz ZONA`: zona horaria de salida
- `--json-out RUTA`: exporta JSON
- `--csv-out RUTA`: exporta CSV
- `--no-color`: desactiva ANSI
- `--width N`: ancho de salida
- `--debug`: logs debug

### Flags del modo `odds`

- `--include-inactive`: incluye torneos futuros/inactivos
- `--force-all-tennis`: fuerza inclusion de cualquier item con "tennis"
- `--regions LISTA`: define regiones de cuotas
- `--scan-upcoming`: usa endpoint `upcoming`

### Flags del modo `sofa`

- `--sofa-days N`: dias hacia adelante, incluyendo hoy
- `--sofa-no-live`: excluye live
- `--sofa-include-doubles`: incluye dobles
- `--sofa-include-finished`: incluye partidos finalizados
- `--sofa-no-history`: modo rapido sin historial
- `--sofa-no-cache`: no usa cache local
- `--sofa-cache-ttl-hours N`: TTL del cache
- `--sofa-cache-file RUTA`: ruta del cache

## Busqueda por jugador

La busqueda:

- funciona en ambos modos
- no distingue mayusculas y minusculas
- tolera nombres sin tildes

Ejemplos:

```bash
python coflas.py --sofa --buscar molcan
python coflas.py --sofa --buscar navone
python coflas.py --provider odds --buscar kalinskaya
```

## Cache de SofaScore

El modo `sofa` guarda un cache local del historial reciente para acelerar corridas repetidas.

Archivo por defecto:

- [.coflas_sofa_cache.json](/data/data/com.termux/files/home/coflas-v3/.coflas_sofa_cache.json)

Ejemplos:

```bash
python coflas.py --sofa --sofa-cache-ttl-hours 6
python coflas.py --sofa --sofa-cache-file otro_cache.json
python coflas.py --sofa --sofa-no-cache
```

## Uso recomendado

Para uso diario:

```bash
python coflas.py --sofa --sofa-days 1 --top
```

Para live rapido:

```bash
python coflas.py --sofa --sofa-days 0 --top --sofa-no-history
```

Para seguir un jugador:

```bash
python coflas.py --sofa --sofa-days 1 --buscar apellido
```

Para automatizar y exportar:

```bash
python coflas.py --sofa --sofa-days 1 --top --json-out salida.json --csv-out salida.csv
```

## Limitaciones

- el modo `odds` depende totalmente de la cobertura de tu proveedor
- el modo `sofa` no calcula EV real de apuesta
- SofaScore publico no es una API oficial documentada
- la confianza del modo `sofa` es heuristica, no garantizada

## Documentacion adicional

Si quieres el detalle completo del proyecto y de todos los comandos:

- [DOCUMENTACION_COFLAS.txt](/data/data/com.termux/files/home/coflas-v3/DOCUMENTACION_COFLAS.txt)
