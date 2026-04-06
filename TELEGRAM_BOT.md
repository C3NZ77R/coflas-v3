# COFLAS PRO en Telegram

## Arranque

```bash
python telegram_bot.py
```

El bot usa `TELEGRAM_BOT_TOKEN` desde `.env` y hace long polling directo contra la API de Telegram.

## Comandos

Rapidos:

- `/sofa`
- `/sofa navone`
- `/odds`
- `/top`
- `/buscar navone`
- `/live`
- `/future`
- `/status`

Modo flags:

```text
/run --sofa --top --buscar navone
/run --provider odds --top --scan-upcoming
/run --sofa --sofa-days 0 --live-only --limit 5
```

## Compatibilidad

`/run` soporta estos flags del proyecto:

- `--provider`
- `--sofa`
- `--top`
- `--buscar` / `--player`
- `--max-workers`
- `--timeout`
- `--api-base`
- `--regions`
- `--scan-upcoming`
- `--sofa-days`
- `--sofa-no-live`
- `--sofa-include-doubles`
- `--sofa-include-finished`
- `--sofa-no-history`
- `--sofa-no-cache`
- `--sofa-cache-ttl-hours`
- `--sofa-cache-file`
- `--sort-by`
- `--live-only`
- `--future-only`
- `--limit`

No aplican en Telegram:

- `--loop`
- `--json-out`
- `--csv-out`
- `--no-color`
- `--width`
- `--debug`
- `--tz`

## Nota

Si mandas texto sin comando, el bot lo interpreta como una busqueda en modo SofaScore.
