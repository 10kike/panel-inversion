# Panel de inversión de KIKE

Panel de swing trading con filosofía **CAN SLIM** (William O'Neil) y **SEPA** (Mark Minervini):

1. **Lectura del mercado**: días de distribución (25 sesiones), intento de rally y FTD, aguja 0–100 y amplitud del S&P 500 y del Nasdaq 100.
2. **Índices principales** en base 100 (1M a 3A) y tabla de rentabilidades.
3. **Sectores e industrias**: rotación de los 11 sectores y ranking de subindustrias.
4. **Escáner de todo el mercado de EE. UU.**: RS Rating 1–99, Trend Template, base, pivot y VCP automáticos, crecimiento del BPA y ventas.
5. **Candidatos**: pivot, zona de compra, stop, objetivos en R, calculadora de tamaño, Trend Template, VCP, línea RS, grupo y convicción 2.0, con velas 3M/6M/1A.
6. **Diario de operaciones** (se guarda en el navegador de cada visitante).

Web: https://10kike.github.io/panel-inversion/

## Cómo se actualiza

El proceso `.github/workflows/actualizar.yml` se ejecuta solo:

- de lunes a viernes a las 22:15 UTC (tras el cierre de EE. UU.),
- de martes a sábado a las 07:30 UTC (para recoger el volumen definitivo),
- y cada vez que se cambia algo en `config/`, `pipeline/` o `site/`.

También se puede lanzar a mano: pestaña **Actions → Actualizar panel → Run workflow**.

## Qué se edita a mano

- `config/candidates.json`: la lista de candidatos (ticker, inicio de la base, máximo de la base para el pivot y fundamentales del último trimestre).
- `config/agenda.json`: eventos macro (Fed, IPC…).

`pipeline/scanner.py` rehace cada día el escáner (el universo de acciones líquidas se renueva cada semana).

Todo lo demás (precios, distribución, amplitud, sectores, industrias, Trend Template, VCP, RS, convicción) se calcula solo con `pipeline/update.py`.

## Fuentes

Precios de Yahoo Finance (librería `yfinance`), miembros del S&P 500 y del Nasdaq 100 de Wikipedia, universo del escáner de Nasdaq Trader, crecimiento trimestral de BPA y ventas de la SEC (EDGAR) o, si no responde, de Yahoo Finance; fundamentales de los candidatos de las notas de resultados de cada empresa.

*Herramienta educativa: no es asesoramiento de inversión.*
