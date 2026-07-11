# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project overview

FX Pulse is a forex signal aggregation SaaS: Django MVT app that aggregates trading signals from source
traders, gates them behind free/VIP tiers, posts them to Telegram, and takes M-Pesa payments for VIP
subscriptions. Stack: Django 4.2, PostgreSQL, Celery + Redis, Django templates + Bootstrap 5, Docker Compose,
Telegram Bot API.

**There is no `requirements.txt` in the repo**, even though `Dockerfile` (`COPY requirements.txt .`) and
`docker-compose.yml` depend on it — the Docker build will fail until one is added. Known runtime deps to
include: `django`, `psycopg2` (or `psycopg2-binary`), `celery`, `redis`, `whitenoise`, `gunicorn`, `requests`.

## Commands

There's no local venv/requirements setup documented — this project is developed and run through Docker Compose.

```bash
# First-time setup
cp .env.example .env            # edit values as needed

# Start the full stack (db, redis, web, celery worker)
docker-compose up -d

# Django management commands (run inside the web container)
docker-compose exec web python manage.py migrate
docker-compose exec web python manage.py makemigrations
docker-compose exec web python manage.py createsuperuser
docker-compose exec web python manage.py seed_demo   # populate demo traders/signals (signals/management/commands/seed_demo.py)
docker-compose exec web python manage.py collectstatic --noinput

# Logs
docker-compose logs -f web
docker-compose logs -f celery
```

- Site: http://localhost:8000, Admin: http://localhost:8000/admin
- No test suite currently exists in the repo.

## Architecture

Four Django apps under one project (`fxpulse/`), each with a narrow responsibility:

- **`core`** — public-facing pages: landing page, logged-in dashboard, leaderboard. `core/views.py` has a
  `_stats()` helper (win rate, total/monthly pips, traders tracked) shared by landing and dashboard views. No
  models of real substance (`SiteStats` is just a placeholder).
- **`signals`** — the domain model: `SourcePlatform` → `SourceTrader` → `Signal`. A `Signal` has entry/SL/TP1-3
  prices, `status` (open/closed/cancelled), `result` (win/loss/breakeven/pending), and a `tier`
  (free/vip) that gates visibility. `risk_reward` is computed from entry/SL/TP1 as a model property.
- **`subscriptions`** — `Subscription` (one-to-one with `User`, has `plan`/`is_active`/`expires_at`) and
  `PaymentRecord` (M-Pesa payment submissions). Plan pricing/features are defined as a plain `PLANS` dict in
  `subscriptions/views.py`, not in the DB. VIP activation is **manual**: an admin verifies the M-Pesa code on
  a `PaymentRecord`, then runs the `activate_vip` admin action on the matching `Subscription`
  (`subscriptions/admin.py`), which sets `plan='vip'` and `expires_at = now + 30 days`. There is no automatic
  payment verification or expiry job.
- **`telegram_bot`** — `send_signal_to_telegram()` (`telegram_bot/bot.py`) posts a formatted signal to the
  free or VIP Telegram channel via the Bot API; VIP messages include TP2/TP3, free messages don't.
  `TelegramLog` records send attempts. **This function is not currently wired up anywhere** — it's not called
  from `signals/admin.py` on save, and there's no Celery task invoking it, despite the README describing
  auto-posting on save. If asked to implement that flow, it needs to be added (e.g. `save_model` override in
  `SignalAdmin`, or a Celery task triggered from a signal/post_save).

### Access control pattern

Free vs. VIP gating is done ad hoc per view by checking for an active `Subscription` with `plan == 'vip'`
(see `core/views.py:dashboard`, `signals/views.py:signal_list`) and filtering querysets by `tier='free'` when
the user isn't VIP. There's no shared decorator/mixin for this — each view re-implements the same
try/except `Subscription.DoesNotExist` lookup. Note `signals/views.py:signal_detail` currently has no
tier check at all — any logged-in user can view any signal by ID regardless of VIP status.

### Templates

Project-level `templates/` dir (not per-app), matching `TEMPLATES[0]['DIRS']` in `fxpulse/settings.py`.
Structure mirrors the apps: `templates/core/`, `templates/signals/`, `templates/subscriptions/`,
`templates/registration/` (Django auth views), plus a shared `templates/base.html`. `templates/partials/`
exists but is currently empty.

### Settings

`fxpulse/settings.py` reads all config from environment variables (see `.env.example`) with insecure
defaults as fallbacks — DB creds, `TELEGRAM_*` tokens, `SECRET_KEY`. `TIME_ZONE` is `Africa/Nairobi`
(the target market is Kenya — hence M-Pesa/KES pricing throughout `subscriptions`). Static files are served
via WhiteNoise (`CompressedManifestStaticFilesStorage`); Celery broker/backend both point at `REDIS_URL`.
