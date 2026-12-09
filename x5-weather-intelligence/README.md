# X-5 WEATHER INTELLIGENCE — experimental
Standalone experimental forecast workbench, isolated from the production weather page.

## Prediction Engine v2
- Uses time-series tendencies over a nominal 3-hour window: pressure, temperature and relative humidity.
- Includes humidity, wind and current precipitation signals.
- Estimates wet-bulb temperature for cautious rain / wet-snow / snow phase guidance.
- Displays feature contributions transparently.
- Archives observations and forecasts in browser local storage; supports JSON/CSV import and JSON export.
- A separate hourly GitHub Actions collector stores the five selected Ústecký-region ČHMÚ stations as daily JSONL files under `data/weather-intelligence/`. It records observation timestamps, temperature, pressure, humidity, wind, precipitation and available quality flags; stale snapshots (>120 minutes) and duplicate station/observation-time pairs are rejected.
- Verifies 3-hour forecasts against later observed precipitation (>=0.1 mm), reporting accuracy, precision, recall, false alarms, misses and a Brier-like diagnostic.

## Data
The page reads the existing read-only ČHMÚ station snapshot at `data/chmi-stations-latest.json`. It filters to selected Ústecký-region sites with temperature, pressure and humidity. Snapshot generation and observation timestamps are shown. Existing CHMI workflow is reused; no duplicate collector is added.

## Important limits
This is an explainable heuristic, not numerical weather prediction, machine learning, or a calibrated probability forecast. The score is a relative signal only. A single latest station snapshot does not provide a pressure tendency: the browser needs multiple time-stamped observations from the same station. Verification metrics need a sufficiently large, representative sample. Local browser storage is device/browser-specific.

## Run
Open `index.html` in a modern browser or publish this directory as a static page after review. The live station JSON is fetched read-only; user-entered records remain in local storage.
