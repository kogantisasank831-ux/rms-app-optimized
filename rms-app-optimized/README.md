# Recruitment Hub — Recruitment Management System

Implementation workspace. See [architecture.md](architecture.md) for the HLA and
`../RMS_LLD.md` for the authoritative design. Build order: `../plan.md`.

Layout: `backend/` (Python 3.11 + FastAPI), `frontend/` (React 19 + Vite + TS),
`docker-compose.yml`, `.env.example`.

## Branding

- Product name in the UI: `frontend/src/brand.ts`. API title: `PRODUCT_NAME` in `backend/app/core/config.py`.
- Hiring company on offer letters: `COMPANY_*` and `OFFER_SIGNATORY_*` in `.env`. The letter template is
  stored in MinIO, so after changing `backend/seed_data/offer_template_v1.html` re-run
  `python -m app.db.seed` (or restart the compose stack) to upload it.
