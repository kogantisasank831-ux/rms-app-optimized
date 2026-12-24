# Recruitment Hub — Recruitment Management System

Implementation workspace. See [architecture.md](architecture.md) for the HLA and
`../RMS_LLD.md` for the authoritative design. Build order: `../plan.md`.

Layout: `backend/` (Python 3.11 + FastAPI), `frontend/` (React 19 + Vite + TS),
`docker-compose.yml`, `.env.example`.

## Quick start

```bash
cp .env.example .env            # set ANTHROPIC_API_KEY to turn the AI features on
docker compose up --build -d
docker compose exec backend python -m app.db.seed   # first run only: roles and demo accounts
```

Open http://localhost:3000. The seed command prints the demo accounts and their password.

Anywhere other than your own machine, set these in `.env` first:

- `APP_ENV=production` and a private `JWT_SECRET` (`openssl rand -hex 32`). The API refuses to start with the default.
- `ADMIN_EMAIL` and `ADMIN_PASSWORD`. The seed then creates only that administrator and no demo accounts.
- `MINIO_PUBLIC_ENDPOINT`: the address browsers use to reach MinIO, for CV, photo and letter links.
- `POSTGRES_PASSWORD` and `MINIO_ROOT_PASSWORD`.
- The email settings below.

## Email

The app emails candidates when an interview is scheduled, moved or cancelled, and when an offer is shared or
withdrawn. It also sends "Forgot password" links to staff and candidates. Any provider with an SMTP server works:

1. Set `SMTP_HOST`, `SMTP_USERNAME`, `SMTP_PASSWORD` and `EMAIL_FROM` in `.env` (and `SMTP_PORT` / `SMTP_SECURITY`
   if your provider does not use 587 with STARTTLS).
2. Set `EMAIL_TIMEZONE`, for example `Asia/Kolkata`. Interview times in emails use it.
3. Set `APP_BASE_URL` to the address people open the app at.

Until then nothing is sent. With `APP_ENV=dev` the text, reset links included, goes to the backend log:
`docker compose logs backend`. Each message sent or failed is listed in the audit log.

## Tests

```bash
cd backend && pip install -r requirements-dev.txt && python -m pytest   # needs Postgres and MinIO, seeded
cd frontend && npm ci && npm run typecheck && npm run build
```

GitHub runs both on every pull request (`../.github/workflows/tests.yml`).

Without `ANTHROPIC_API_KEY` the tests use canned AI answers; with it they call Claude.

## Branding

- Product name in the UI: `frontend/src/brand.ts`. API title: `PRODUCT_NAME` in `backend/app/core/config.py`.
- Hiring company on offer letters: `COMPANY_*` and `OFFER_SIGNATORY_*` in `.env`. The letter template is
  stored in MinIO, so after changing `backend/seed_data/offer_template_v1.html` re-run
  `python -m app.db.seed` (or restart the compose stack) to upload it.
