# VaultVector

Gold and silver data platform: market data, global macro conditions and a planetary
(ephemeris) layer, used to forecast price, direction and movement range.

> Research tool only, not financial advice. The planetary layer is an experimental
> hypothesis: the ablation framework in `models/baseline.py` tests whether it adds
> out-of-sample value over market and macro features.

## Quick start (Windows, PowerShell)
```powershell
cd G:\checkout\VaultVector
.\scripts\setup.ps1        # creates .venv, installs deps, runs tests
.\.venv\Scripts\Activate.ps1
# put your FRED_API_KEY in .env
python -m vaultvector.flows.daily        # ingest data + planetary features
streamlit run src/vaultvector/dashboard/app.py
uvicorn vaultvector.api.main:app --reload
```

## Layout
| Path | Purpose |
|---|---|
| `src/vaultvector/ingestion` | Price and macro sources behind a `DataSource` abstraction |
| `src/vaultvector/planetary` | Swiss Ephemeris engine (tropical or sidereal) |
| `src/vaultvector/features` | Technical features, table builder, feature groups |
| `src/vaultvector/models` | Walk-forward validation, baselines, ablation runner |
| `src/vaultvector/flows` | Daily pipeline (Prefect optional) |
| `src/vaultvector/api` | FastAPI service |
| `src/vaultvector/dashboard` | Streamlit app |
| `configs/` | `config.yaml`, `astro_rules.yaml` |
| `data/` | raw, interim, processed (git-ignored) |
| `tests/` | pytest suite |

## Design rules
- Walk-forward validation only; no shuffling.
- Market and macro features are lagged to avoid look-ahead leakage.
- Planetary features are deterministic and known in advance.
- pyswisseph is AGPL: obtain a commercial licence before any closed-source or commercial release.

## Roadmap
Phase 1 data foundation, 2 planetary engine, 3 baselines, 4 advanced models and intervals,
5 ablation and backtests, 6 dashboard and API, 7 hardening. See the requirements document.