# VaultVector Angular UI

Modern Angular 17+ frontend for the VaultVector planetary price forecasting API.

## Features

- **Dashboard**: Real-time price charts, planetary positions, system status
- **Predictions**: Single date and batch date-range predictions with planetary context
- **Planetary**: Interactive planetary calendar with aspects, nakshatras, lunar phases
- **Models**: Train and evaluate LightGBM models with walk-forward validation

## Prerequisites

- Node.js 18+ and npm
- FastAPI backend running on `http://127.0.0.1:8000`

## Quick Start

```bash
cd angular-ui
npm install
npm start
```

The app will be available at `http://localhost:4200`

## Project Structure

```
angular-ui/
├── src/
│   ├── app/
│   │   ├── services/
│   │   │   └── api.service.ts      # API client
│   │   ├── dashboard/              # Overview dashboard
│   │   ├── predict/                # Single & batch predictions
│   │   ├── planetary/              # Planetary calendar & aspects
│   │   ├── models/                 # Model training UI
│   │   ├── app.component.ts        # Root component
│   │   └── app.routes.ts           # Routing config
│   ├── styles.css                  # Global dark theme
│   ├── main.ts                     # Bootstrap
│   └── index.html
├── angular.json
├── package.json
├── tsconfig.json
└── README.md
```

## API Endpoints Used

| Endpoint | Component |
|----------|-----------|
| `GET /health` | All (status check) |
| `GET /planetary/now` | Dashboard, Planetary |
| `GET /planetary/{date}` | Planetary |
| `POST /predict` | Predict |
| `POST /predict/batch` | Predict |
| `POST /train` | Models |
| `GET /forecast/{metal}` | Legacy |

## Configuration

Edit `src/app/services/api.service.ts` to change the API base URL:

```typescript
private baseUrl = 'http://127.0.0.1:8000';  // Change for production
```

## Building for Production

```bash
npm run build
```

Output in `dist/vaultvector-ui/`

## Theme

Dark theme with gold/silver accent colors. Customize CSS variables in `src/styles.css`:

```css
:root {
  --accent-gold: #d4a843;
  --accent-silver: #b8c0cc;
  --accent-blue: #58a6ff;
  --bg-primary: #0d1117;
  /* ... */
}
```

## Dependencies

- Angular 17+
- Chart.js 4 + ng2-charts 5
- RxJS 7
- TypeScript 5.4

## License

Research tool only. Not financial advice.