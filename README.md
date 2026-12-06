# Order & Webhook Relay API

A production-oriented backend service built with **FastAPI**, **SQLAlchemy 2.0**, **PostgreSQL 16**, **Alembic**, and **Docker Compose** to receive e-commerce / `n8n` order webhooks reliably, reject forged requests, prevent duplicate order processing on network retries, and enforce strict per-owner isolation.

---

## Live Demo

- **Interactive Playground (Arabic Walkthrough):** https://webhooks.3lmagary.com/
- **API Docs (Swagger UI):** https://webhooks.3lmagary.com/docs
- **Health Check:** https://webhooks.3lmagary.com/health
- **Deployment:** AWS EC2 (Ubuntu Linux) + Docker Compose + Caddy Automatic HTTPS

---

## Problem Solved

Direct webhook connections (e.g., Shopify / WooCommerce / Salla -> `n8n`) commonly fail in three ways:
1. **Duplicate Orders on Retries:** Network timeouts cause providers to retry the same webhook, creating duplicate orders and customer notifications.
2. **Forged Payloads:** Unauthenticated webhook endpoints allow anyone who discovers the URL to inject fake orders.
3. **Zero Audit & Tenant Isolation:** Without persistent storage and ownership enforcement, failed webhooks vanish and multi-store dashboards risk cross-user data leaks (OWASP API1 / IDOR).

---

## Architecture Flow

```text
[1] Ingestion Path (External Store / n8n)
    Store / n8n ──(X-API-Key + Idempotency-Key + JSON)──> FastAPI
                                                             │
                                              Verify SHA-256 api_key_hash
                                              INSERT webhook_orders (raw_payload preserved)
                                                             │
                                  ┌──────────────────────────┴──────────────────────────┐
                                  ▼                                                     ▼
                        New (store_id, key)                               Duplicate (IntegrityError)
                        201 Created                                       db.rollback() -> SELECT existing
                        duplicate: false                                  200 OK (duplicate: true)

[2] Owner Dashboard Path (Human Store Owner)
    Owner ──(Bearer JWT)──> FastAPI (get_current_user)
                                 │
                    JOIN stores ON webhook_orders.store_id = stores.id
                    WHERE stores.owner_id = current_user.id
                                 │
                                 ▼
                    Owner Orders Only (404 on cross-user IDOR attempt)
```

---

## Key Engineering & Security Controls

- **Database-Enforced Idempotency:** Composite `UniqueConstraint("store_id", "idempotency_key", name="uq_store_idempotency")` in PostgreSQL allows different stores to use the same key while guaranteeing zero duplicate rows per store. Retries catch `IntegrityError`, call `db.rollback()`, and return the original record with `200 OK` (`duplicate: true`) to stop retry storms.
- **JWT & Password Security:** Passwords are salted and hashed with `bcrypt`. Tokens are signed with `PyJWT` (`HS256`), and `get_current_user` verifies the user still exists in PostgreSQL. `/login` returns an identical `401` status and message for unknown usernames and wrong passwords to prevent **Username Enumeration**.
- **One-Time Store API Keys (`SHA-256`):** `POST /stores` generates a high-entropy `whk_` key (`secrets.token_urlsafe(32)`), reveals it once to the owner, and stores only its `SHA-256` digest in PostgreSQL for fast indexed lookup via `X-API-Key`.
- **OWASP API1 (`IDOR`) & API3 Protection:** `GET /orders` and `PATCH /orders/{order_id}/status` join `WebhookOrder` with `Store` to verify `Store.owner_id == current_user.id` and return `404` on cross-user access attempts. Output schemas (`UserPublic`, `OrderPublic`) strip `password_hash` and `api_key_hash`, while `OrderStatusUpdate` enforces `Literal["received", "processed", "failed"]` (`422` on invalid values).
- **Migrations & Hardened Container Setup:** Schema changes are tracked via `Alembic` (`alembic upgrade head` on container start). `.dockerignore` excludes `.env`, `.venv/`, `.git/`, and `tests/`. `compose.yaml` keeps PostgreSQL internal (`db:5432`, no published host port), waits for `pg_isready` healthchecks, persists state in a Named Volume (`pg_data`), and fails fast if secrets are unset.
- **Interactive Guided Demo (`GET /`):** Single-file RTL Arabic walkthrough (`app/playground.html`) connected to the live API endpoints using XSS-safe DOM rendering (`textContent` only).

---

## Project Structure

```text
webhook-relay/
├── .dockerignore
├── .env.example
├── .gitignore
├── Dockerfile
├── README.md
├── alembic.ini
├── alembic/
│   ├── README
│   ├── env.py
│   ├── script.py.mako
│   └── versions/
│       └── 976b61099b17_create_initial_tables.py
├── app/
│   ├── __init__.py
│   ├── auth.py
│   ├── database.py
│   ├── main.py
│   ├── models.py
│   ├── playground.html
│   └── schemas.py
├── compose.yaml
├── requirements.txt
└── tests/
    ├── __init__.py
    ├── test_milestone1.py
    ├── test_milestone2.py
    ├── test_milestone3.py
    ├── test_milestone4.py
    └── test_milestone5.py
```

---

## API Endpoints

| Method | Path | Auth | Purpose | Key Status Codes |
| :--- | :--- | :--- | :--- | :--- |
| `GET` | `/` | Public | Guided interactive Arabic demo UI | `200` |
| `GET` | `/health` | Public | API + live PostgreSQL health check | `200` |
| `POST` | `/register` | Public | Create user (`bcrypt` hashed password) | `201`, `409`, `422` |
| `POST` | `/login` | Public | Issue signed `HS256` JWT | `200`, `401`, `422` |
| `GET` | `/me` | `Bearer JWT` | Return authenticated user profile | `200`, `401` |
| `POST` | `/stores` | `Bearer JWT` | Create store & reveal one-time `whk_` API key | `201`, `401`, `422` |
| `POST` | `/webhooks/orders` | `X-API-Key` | Ingest order webhook with `Idempotency-Key` | `201`, `200`, `400`, `401`, `422` |
| `GET` | `/orders` | `Bearer JWT` | List orders belonging to the current user's stores | `200`, `401` |
| `PATCH` | `/orders/{order_id}/status` | `Bearer JWT` | Update owned order status (`received`/`processed`/`failed`) | `200`, `401`, `404`, `422` |

---

## Quickstart

### Option 1: Docker Compose (Recommended)

```bash
cp .env.example .env
# Edit .env and set strong values for POSTGRES_PASSWORD and JWT_SECRET

docker compose up -d --build
```

Then open `http://127.0.0.1:8000/` for the interactive demo or `http://127.0.0.1:8000/docs` for Swagger UI.

### Option 2: Local Development (`uv` + PostgreSQL)

```bash
uv venv --python 3.12
uv pip install -r requirements.txt

cp .env.example .env
# Set DATABASE_URL and JWT_SECRET in .env pointing to a running PostgreSQL database

.venv/bin/alembic upgrade head
.venv/bin/uvicorn app.main:app --reload
```

---

## Automated Testing

Run the full 15-test suite covering database uniqueness constraints, JWT auth, Username Enumeration defense, one-time API key auth, webhook idempotency/retry deduplication, cross-user IDOR attack blocking, input validation, and the demo UI:

```bash
.venv/bin/pytest -v
```
