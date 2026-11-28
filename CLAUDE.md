# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

---

## Commands

Commonly used development commands (run from `G:\checkout\VaultVector\VaultVector`):

| Command | Description |
|---|---|
| `.\scripts\setup.ps1` | **Windows quick start**: creates `.venv`, installs all deps, runs tests, initializes git |
| `make install` | Install the package and all dependencies: `pip install -e ".[all]"` |
| `make test` | Run the test suite: `pytest -q` |
| `make lint` | Lint the codebase: `ruff check src tests` |
| `make api` | Start the FastAPI server: `uvicorn vaultvector.api.main:app --reload --port 8000` |
| `make dashboard` | Start the Streamlit dashboard: `streamlit run src/vaultvector/dashboard/app.py` |
| `make ingest` | Run the daily data ingestion pipeline: `python -m vaultvector.flows.daily` |
| `make up` | Start Docker containers: `docker compose up -d` |
| `python -m pytest -q` | Run tests with more detail |
| `python -m pytest tests/test_planetary.py -v` | Run a specific test file |
| `python -m ruff check src tests` | Run linter on source and tests |

**Environment setup:**
- Copy `.env.example` to `.env` and add your `FRED_API_KEY` (required for macro ingestion)
- Optional: `DATABASE_URL`, `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`

---

## High-Level Architecture

### Overview

VaultVector is a research tool for gold/silver price forecasting using market, macro, and planetary features. The architecture follows a **data-in → features → model → evaluation** pipeline.

### Core Layers

1. **Ingestion** (`src/vaultvector/ingestion/`)
   - Abstract `DataSource` base class defining the `fetch(start, end)` interface
   - `YahooSource` — pulls metals/market prices from Yahoo Finance (YF)
   - `FredSource` — pulls macro series from FRED (requires `FRED_API_KEY`)
   - Standardizes all data to UTC DatetimeIndex with source metadata
   - Outputs saved to `data/raw/` as parquet

2. **Planetary** (`src/vaultvector/planetary/`)
   - Swiss Ephemeris (`swisseph`) for astronomical positions
   - Uses built-in Moshier ephemeris by default (no external data files needed)
   - Supports tropical (`sidereal=false`) or sidereal (Lahiri/Raman/Krishnamurti ayanamsa) zodiacs
   - Configurable bodies: Sun, Moon, Mercury, Venus, Mars, Jupiter, Saturn, Rahu (Mean Node), Ketu (derived)
   - Generates daily features: longitudes, speeds, retrograde flags, signs, nakshatras, lunar phase, aspect flags (conjunction, sextile, square, trine, opposition) with configurable orb
   - **AGPL license**: commercial license needed for closed-source/commercial release

3. **Features** (`src/vaultvector/features/`)
   - Technical indicators: RSI, log returns, volatility, SMA gaps (prefix `mkt_`)
   - Gold/Silver ratio feature (`mkt_gsr`)
   - Feature builder assembles tables from three groups:
     - `market` → `mkt_` prefix (price-based technicals)
     - `macro` → `mac_` prefix (lagged FRED series, forward-filled)
     - `planetary` → `pln_` prefix (Swiss Ephemeris features, known in advance)
   - **Critical**: Market/macro features are lagged by 1 day (`lag_days=1`) to prevent look-ahead leakage
   - Target generation: forward log returns and direction labels (`target_ret_{h}d`, `target_dir_{h}d`) with horizon-specific sideways threshold

4. **Models** (`src/vaultvector/models/`)
   - Walk-forward validation only (no shuffling, no random train-test split)
   - Expanding-window splits with configurable embargo gap (`gap_days`)
   - Ablation study configs defined in `ABLATIONS` dict:
     - `market_only`
     - `market_macro`
     - `market_macro_planetary`
     - `planetary_only`
   - Uses LightGBM classifier with walk-forward splits + embargo gap
   - Baseline: majority-class prediction from training window
   - Metrics: directional accuracy (mean ± std across splits)

5. **Flows** (`src/vaultvector/flows/`)
   - Daily pipeline: ingest metals + market context + macro + planetary features (60 days forward)
   - Outputs parquet files to `data/processed/` (planetary) and `data/raw/` (prices, macro)
   - Optional Prefect wrapper (`@flow`) for scheduling — auto-disabled if Prefect not installed

6. **API** (`src/vaultvector/api/`)
   - FastAPI service with endpoints:
     - `/health` — service status and version
     - `/planetary/now` — current planetary positions (tropical/sidereal per config)
     - `/forecast/{metal}` — placeholder returning `model_not_trained` until models are trained
   - Disclaimer on all forecast responses

7. **Dashboard** (`src/vaultvector/dashboard/`)
   - Streamlit app with tabs: Overview (price charts), Planetary (current positions table)
   - Reads from `data/raw/metals.parquet`

### Data Flow

```
Ingestion (Yahoo/FRED) → save parquet (data/raw/) 
  → Features (technical + planetary) 
  → Build table (with 1-day lag on market/macro) 
  → Add targets (forward returns, direction labels)
  → Walk-forward validation (expanding window + embargo)
  → Model ablation results (accuracy per config)
```

### Key Directories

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
| `data/raw` | Raw parquet from ingestion (git-ignored) |
| `data/processed` | Planetary features parquet (git-ignored) |
| `models_store` | Trained model artifacts (git-ignored) |
| `notebooks` | Exploratory notebooks (git-ignored) |
| `scripts` | Setup and utility scripts |
| `tests/` | pytest suite (features, planetary, validation) |
| `.github/workflows/ci.yml` | CI pipeline |

---

## Design Rules (from README)

- Walk-forward validation only; no shuffling
- Market and macro features are lagged to avoid look-ahead leakage
- Planetary features are deterministic and known in advance
- `pyswisseph` is AGPL: obtain a commercial licence before any closed-source or commercial release
- Research tool only, not financial advice

---

## Important Notes

### Configuration
- All settings live in `configs/config.yaml`. The `load_config()` function reads this file.
- Environment variables (e.g., `FRED_API_KEY`) are also supported via `config.env()`.
- Planetary rules (for future ablation features) live in `configs/astro_rules.yaml`.

### Data Requirements
- Run `make ingest` (or `python -m vaultvector.flows.daily`) to download and process data
- Requires `FRED_API_KEY` in `.env` for macro series
- Yahoo Finance works without API key but may have rate limits

### Model Training
- The API forecast endpoints and ablation runner require the `ml` extra:
  ```bash
  pip install -e ".[ml,dev]"
  ```
- Or install all: `pip install -e ".[all]"`

### License
- The planetary engine uses `pyswisseph` (AGPL). A commercial license is required for any closed-source or commercial distribution.

### Time Series Integrity
- Never shuffle time series data. All splits are expanding-window with embargo gaps.
- Test blocks are strictly after train + gap.
- Targets use future data (`shift(-h)`) but features are lagged — this is by design for supervised learning.

### Key Technical Details
- **Lag logic** (in `features/builder.py:build_table`): Market/macro features shifted by `lag_days=1`; planetary features NOT lagged (known in advance)
- **Targets** (in `features/builder.py:add_targets`): Forward log returns over horizons [1, 5, 21] days; direction labels with horizon-scaled sideways threshold
- **Walk-forward splits** (in `models/validation.py`): Expanding window, `n_splits=8`, `min_train_days=1260` (~5 years), `gap_days=21` (embargo)
- **Ablation groups** (in `models/baseline.py:ABLATIONS`): Four configs testing incremental feature group value
- **Planetary aspects** (in `planetary/ephemeris.py`): Orb default 6°, aspects: conjunction(0°), sextile(60°), square(90°), trine(120°), opposition(180°)

---

## Running Tests

```bash
# All tests
pytest -q

# Specific test file
pytest tests/test_planetary.py -v
pytest tests/test_features.py -v
pytest tests/test_validation.py -v

# With coverage
pytest --cov=vaultvector --cov-report=term-missing
```

---

## Windows Development Notes

- Use PowerShell (`.\scripts\setup.ps1` for initial setup)
- Activate venv: `.\.venv\Scripts\Activate.ps1`
- Path separators: use `\` or `/` consistently
- The project root is `G:\checkout\VaultVector\VaultVector`