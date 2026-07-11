# FX Pulse — Signal Aggregation SaaS

Professional forex signal aggregation platform built with Django MVT, Docker, PostgreSQL, and Telegram integration.

## Stack
- **Backend:** Django 4.2, PostgreSQL, Celery + Redis
- **Frontend:** Django templates, Bootstrap 5, custom dark theme
- **Infrastructure:** Docker Compose
- **Integrations:** Telegram Bot API, M-Pesa (placeholder)

## Quick Start

```bash
# Clone and setup
cp .env.example .env
# Edit .env with your values

# Run with Docker
docker-compose up -d

# Seed demo data
docker-compose exec web python manage.py seed_demo

# Create admin user
docker-compose exec web python manage.py createsuperuser
```

## Access
- **Site:** http://localhost:8000
- **Admin:** http://localhost:8000/admin

## Telegram Setup
1. Create bot via @BotFather — get token
2. Create two channels: free + VIP
3. Add bot as admin to both channels
4. Set `TELEGRAM_BOT_TOKEN`, `TELEGRAM_FREE_CHANNEL`, `TELEGRAM_VIP_CHANNEL` in `.env`

## Workflow
1. Add signals via Django admin
2. Signals auto-post to Telegram on save (after bot is configured)
3. Subscribers pay via M-Pesa → submit code → admin confirms → VIP activated
4. VIP admin action: select user subscription → "Activate VIP (30 days)"

## Revenue Model
- Free: 2 signals/day, free Telegram channel
- VIP: KES 1,000/month — all signals, VIP Telegram, multi-TP, analysis

## Adding Signals
Go to `/admin/signals/signal/add/` and fill in:
- Source trader, pair, direction, entry, SL, TP1/2/3
- Set tier (free/vip)
- Add analysis text
- Save → signal appears on platform

## Activating VIP Subscribers
1. Go to `/admin/subscriptions/paymentrecord/` — verify M-Pesa code
2. Go to `/admin/subscriptions/subscription/` — select user → "Activate VIP (30 days)"
3. Manually add to Telegram VIP channel
