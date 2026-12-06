# HandOverDesk frontend

Vite, React, and TypeScript client for the existing FastAPI service. The interface includes Chat, incident workflows, tracker analytics, and the FTS5 knowledge catalog. The login screen uses CSS 3D animation and respects reduced-motion settings.

## Run locally

Use Node.js 22 or newer. Start the backend as described in [`backend/README.md`](../backend/README.md), then run:

```powershell
cd frontend
npm ci
npm run dev
```

Open `http://localhost:5173`. Vite proxies `/api` and `/health` to `http://localhost:8000`. Set `APP_ENV=development` and `DEV_ACTOR_ID` to an existing active backend user to use **Continue with local development session**. That button appears only in Vite development mode.

The production login accepts a backend-issued HS256 bearer token for an existing active user. The token is held in browser `sessionStorage` and cleared on sign out or when the tab closes. The frontend does not issue tokens or collect passwords. Set `AUTH_JWT_SECRET` in the backend to verify tokens. Admin access is required by the API for team-wide tracker statistics and adding knowledge documents.

For a separately hosted frontend, set `VITE_API_BASE_URL` to the backend origin at build time and add the frontend origin to the backend's `FRONTEND_ORIGINS` configuration. Do not put secrets in Vite environment variables.

## Checks

```powershell
npm test
npm run build
```

`npm test` runs API client contract checks. `npm run build` type-checks the app and creates `dist/`.
