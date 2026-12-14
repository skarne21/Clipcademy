# ClipCademy web apps

The current account-based teacher/student app is React + Vite at `/app.html`. `src/platform/` contains legacy shared-
password course pages, `src/main.js` is the biology study app, and `index.html` serves that study app.

## Run locally

Start the full API/server in one terminal from the repository root:

```sh
python learning/server.py
```

Then from `web/`:

```sh
npm ci
npm run dev
```

Open `http://localhost:5173/app.html`. The Vite server proxies API requests to `http://localhost:8000`. Local account
verification messages and new-device sign-in codes are file-backed under the server data directory's `emails/` folder.
Set `API_TARGET=https://<host>` before `npm run dev` to use another API.

For a UI-only mock, start `VITE_API_MODE=mock npm run dev`; this stores fake users and passwords in browser localStorage
and is for development only. `VITE_DATA_MODE=samples` is the separate biology-study sample mode.

## Checks

```sh
npm test       # React screen and API-client tests
npm run build  # production static assets
```

The React browser journey runs against the real app with deterministic offline providers and file-backed email:

```sh
# From the repository root, after building web/dist
python learning/e2e_server.py
# In another terminal, from web/
APP=http://localhost:8766 MAIL_DIR=<printed-email-folder> node e2e/react-app.mjs
```

The end-to-end test needs Chrome. CI runs both the React test suite and this browser journey, alongside legacy smoke
checks until the legacy routes are retired. See [the release runbook](../planning/RELEASE_RUNBOOK.md) and the
[pilot privacy gate](../planning/PILOT_PRIVACY_GATE.md) before inviting real students.
