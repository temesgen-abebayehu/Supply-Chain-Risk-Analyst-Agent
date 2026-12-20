# Supply Chain Risk Analyst Agent

An AI-assisted supply-chain risk analyst for importers. It monitors open orders, identifies stock and disruption risk, prepares recovery plans, and performs approved follow-up actions.

## User flow

The application has two main pages:

1. **Setup** — configure the importer, suppliers, products, and open orders once.
2. **Agent** — review order risk, evidence, recovery plans, approvals, follow-ups, and arrival confirmations.

The Agent calculates stock cover, supply gaps, revenue exposure, route timing, supplier capacity, and currency exposure. It can use weather, earthquake, news, and exchange-rate providers for live signals.

Approval is always explicit. Only an approved plan can send the supplier email and create the Google Calendar follow-up.

## Run locally

### Backend

From the project root:

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r backend/requirements.txt
Copy-Item backend/.env.example .env
python backend/run.py
```

If PowerShell blocks activation, use Git Bash:

```bash
source .venv/Scripts/activate
python -m pip install -r backend/requirements.txt
python backend/run.py
```

The backend runs at <http://127.0.0.1:8000>.

### Frontend

In a second terminal:

```bash
cd frontend
npm install
npm run dev
```

Open <http://localhost:3000>.

## Environment

Copy `backend/.env.example` to `.env` and set at least:

```env
MONGODB_URI=your-mongodb-atlas-connection-string
MONGODB_DATABASE=supply_chain_agent
AUTH_SECRET=your-long-random-secret
```

Optional integrations:

- `GEMINI_API_KEY` — Agent chat, plan explanations, and news classification.
- `GOOGLE_CREDENTIALS_FILE` — Google OAuth client credentials.
- `GOOGLE_TOKEN_FILE` — created after the first Google OAuth login.
- `SCHEDULER_KEY` — protects scheduled risk-check requests.
- `COMTRADE_API_KEY`, `WITS_API_URL`, and `WITS_API_KEY` — sourcing analysis providers.

The live signal providers are Open-Meteo, USGS, Frankfurter, and GDELT. Cached results are reused during the configured signal-cache window.

## Scheduled checks

The backend exposes protected endpoints for an external scheduler:

```text
POST /api/run?live=true
POST /api/followups/run
```

Send `X-Scheduler-Key` when `SCHEDULER_KEY` is configured. Locally, the risk check can also be run with:

```text
POST /api/run?live=false
```

## Calculation model

```text
days of stock = stock on hand / average daily sales
action gap = max(0, transit time + disruption delay - days of stock)
revenue at risk = action gap × average daily sales × unit price
```

The optimizer considers supplier capacity, minimum order quantity, shipping mode, cost, budget, and normal/delayed/severe scenarios.

## Validation scenarios

The `test-scenarios/` directory contains ordered manual scenarios for:

1. Normal order covered
2. Recovery for an existing order
3. Delayed order
4. Insufficient supplier capacity
5. Approval, email, calendar, and arrival confirmation
6. User data isolation
7. Currency exposure

The full video walkthrough is in [VIDEO_PRESENTATION_SCRIPT.md](VIDEO_PRESENTATION_SCRIPT.md).

## Project structure

```text
backend/app/       FastAPI routes, risk logic, integrations, and MongoDB repository
backend/tests/     Backend tests
frontend/app/      Next.js pages and Agent UI
frontend/lib/      Frontend API client
test-scenarios/    Manual end-to-end validation scenarios
```

The system uses MongoDB Atlas for persistence and does not silently fall back to files or in-memory storage.
