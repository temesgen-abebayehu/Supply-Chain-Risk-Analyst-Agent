# Supply Chain Risk Analyst

A small, clear MVP for spotting supply-chain risks before they become expensive.

## Run locally

Install the backend dependencies, then start the FastAPI service:

```powershell
python -m pip install -r backend/requirements.txt
Copy-Item backend/.env.example .env
# Edit .env and set MONGODB_URI to your MongoDB Atlas connection string
python backend/run.py
```

Then open <http://localhost:8000>.

The backend uses MongoDB Atlas, as defined in the design document. It does not silently fall back to files or in-memory data. The service pings MongoDB during startup and creates indexes for suppliers, products, orders, signals, risks, and actions.

## Current slice

- Dashboard with total exposure and urgent orders
- Risk cards with stockout date, delay, and revenue at risk
- Expandable risk details with the calculation inputs
- Approve, reject, or defer an action
- Responsive layout with no dense setup text
- Persistent supplier, order, settings, decision, and action data
- Setup and operations API for suppliers, orders, rules, and daily runs
- MongoDB Atlas persistence for suppliers, products, orders, signals, risks, and actions
- Gemini option ranking with deterministic calculation fallback
- Gmail supplier email and Google Calendar reminder after approval
- 48-hour follow-up records through the action audit trail

## Backend API

| Method | Endpoint | Purpose |
| --- | --- | --- |
| GET | `/api/overview` | Dashboard summary and calculated risks |
| GET | `/api/suppliers` | List suppliers |
| POST | `/api/suppliers` | Add a supplier |
| GET | `/api/products` | List products |
| POST | `/api/products` | Add a product |
| GET | `/api/orders` | List orders with calculated exposure |
| POST | `/api/orders` | Add an open order |
| PUT | `/api/orders/{id}` | Update order values |
| DELETE | `/api/orders/{id}` | Remove an order |
| GET/PUT | `/api/settings` | Read or update delay rules and threshold |
| POST | `/api/run?live=true` | Run a live daily risk check and log it; protect with `X-Scheduler-Key` when configured |
| POST | `/api/risks/{id}/decision` | Record Approved, Rejected, or Deferred |
| GET | `/api/actions` | Review the action audit trail |

The live run calls Open-Meteo, USGS, Frankfurter, and GDELT. Gemini ranks the computed options when `GEMINI_API_KEY` is configured; otherwise the code's deterministic recommendation is returned. Gmail and Calendar require Google OAuth credentials and are only called after an explicit `Approved` decision. If a signal provider is unavailable, the run completes with a warning identifying the failed provider. Use `/api/run?live=false` for an offline calculation run.

## Calculation model

```text
days of cover = stock on hand / daily sales
gap days = max(0, lead time + delay - days of cover)
revenue at risk = gap days × daily sales × unit price
```

