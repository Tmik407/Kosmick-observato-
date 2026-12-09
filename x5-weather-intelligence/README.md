# X-5 WEATHER INTELLIGENCE (experimental)

Standalone experimental local-forecast workbench. Isolated under this directory; it does not modify the existing weather page or production workflows.

- Manual observations and JSON/CSV import.
- Explainable baseline using pressure tendency, temperature, humidity and wind.
- Wet-bulb approximation for cautious rain/snow phase guidance.
- Forecast archive and later verification against observed precipitation.
- Browser-local storage; data is not uploaded.

This is not a numerical weather prediction model and does not yet ingest live official feeds or use trained machine learning. A reliable model requires timestamped observations, forecast snapshots and verified outcomes. Pressure tendency alone cannot reliably predict precipitation.

Open index.html in a modern browser. JSON fields: timestamp, temperature_c, pressure_hpa, humidity_pct, optional wind_ms and precipitation_mm. CSV uses the same headers.
