# Oyna 2.0

Oyna is an academic sports venue and community platform for Kazakhstan. Players discover facilities, reserve courts and pitches, join open football matches, and find teams. Facility owners manage schedules and pricing, while administrators handle approvals and moderation.

## Features

- **Find and book a venue** with city, sport, price and availability filters, a live calendar, price quotes and reservation history.
- **Join a 5 vs 5 football match** with exclusive slot holds, simulated payments and automatic expiry when the roster stays incomplete.
- **Organize private games** with equal or custom simulated payment shares.
- **Find players and teams** with profiles, invitations, applications and explainable compatibility scores.
- **Manage facilities** with schedules, flexible tariffs, analytics and CSV export.
- **Review completed bookings** and track booking, payment and community activity in the notification center.
- **Use the platform in English, Russian or Kazakh**, with light and dark themes.

## Demo booking mode

Add `OYNA_DEMO_BOOKING=1` to your `.env` to open testing. Any user account can then book any published venue, including directory listings that no operator runs on Oyna. A booking holds the time for ten minutes, takes a simulated payment and is marked as a demo. No money moves and no venue operator confirms anything. A player can review a demo booking once its time has ended; the review is labeled as a demo review.

The demo site also gives every venue published at startup 20 to 30 made-up reviews marked 3 to 5, shown as demo ones next to every rating. `python manage.py seed_demo_reviews` adds them at startup and is safe to repeat; player reviews are never touched. Set `OYNA_DEMO_REVIEWS=0` to remove them at the next start, or run it with `--delete` to remove them until then. Listings without a published price or hours use 10 000 ₸ per hour and 09:00–22:00. An approved owner's new fields and edits go live without a second review.

With demo booking on, setting `OYNA_MANAGER_PASSWORD` creates `manager1@oyna.example`, `manager2@oyna.example` and `manager3@oyna.example` at startup and splits the directory venues between them. The password applies only when an account is first created.

The mode is off by default locally and in CI, and on in `render.yaml`.

## Email codes

With `OYNA_MAIL_URL` and `OYNA_MAIL_KEY` set, a new account is created only after the six digit code sent to its email is entered, and a forgotten password can be reset the same way. Accounts that already exist are not affected. With neither set, registration is immediate and password reset is unavailable.

Free Render services block SMTP, so mail goes through a Google Apps Script that sends from the Gmail account that deploys it.

1. Create a project at [script.google.com](https://script.google.com) and paste [deployment/mail_script.gs](deployment/mail_script.gs).
2. In Project Settings, add the script property `OYNA_MAIL_KEY` with a random string of at least 32 characters.
3. Run `authorize` once, then deploy as a Web app: execute as **Me**, access **Anyone**.
4. On Render, set `OYNA_MAIL_URL` to the web app URL (ending in `/exec`) and `OYNA_MAIL_KEY` to the same string.

To try it locally, set `OYNA_DEV_MODE=1` and `OYNA_MAIL_CONSOLE=1`, then read the code in `docker compose logs backend`.

## Architecture

React, TypeScript, Vite and Tailwind CSS power the frontend. Nginx serves it and proxies the Django REST Framework API on the same origin. Django uses session authentication and CSRF protection. PostgreSQL stores bookings, exclusive slot claims and payment events. Redis caches public catalog and lookup responses. Celery Worker and Beat process match expiry and upcoming reservation reminders. The API uses Asia/Almaty as its business timezone.

See the [architecture](docs/architecture/ARCHITECTURE.md) and [API contract](docs/api/API_CONTRACT.md) for module boundaries, concurrency rules and endpoints.

| Path | Contents |
| --- | --- |
| `frontend/` | React application, local assets and Chromium scenarios |
| `backend/` | Django apps, migrations, management commands and PostgreSQL tests |
| `deployment/`, `compose*.yaml` | Proxy, runtime and deployment configuration |
| `scripts/` | Local environment initialization and sanitized source packaging |
| `docs/architecture/`, `docs/api/` | Technical reference |
| `docs/design/` | OYNA 3.0 design system and the historical v1 prototype |
| `docs/qa/`, `docs/reports/` | QA plans, sprint reports and audit records |
| `docs/releases/` | Deployment runbook and Release 2 scope |
| `docs/academic/`, `docs/management/` | Revised TSIS submissions and project planning records |
| `docs/sprint-*/`, `docs/final-audit/`, `docs/security-release/` | Original implementation and verification evidence |

## Local installation

Install Docker Engine with the Compose plugin, plus Python 3 for environment initialization. For host-side frontend checks, use Node.js 24 or 26 and npm.

```bash
python scripts/init-local-env.py
docker compose up --build -d --wait
docker compose ps
```

Open [Oyna at localhost:8080](http://localhost:8080). The initializer generates credentials from [the template](.env.example) and preserves an existing `.env`. Keep `POSTGRES_PASSWORD`, `DJANGO_SECRET_KEY` and `OYNA_DEMO_PASSWORD` private. Use `OYNA_MOCK_PAYMENTS=1` only in an isolated demonstration environment. Production settings and required secrets are documented in the [deployment runbook](docs/releases/DEPLOYMENT.md).

For the free hosted directory, follow the [Render and Neon setup](docs/releases/RENDER_NEON.md). Standard startup loads the verified Almaty directory. Its independent listings link to operators. Online reservations become available when an approved venue owner publishes slots in Oyna.

The backend applies migrations on startup. PostgreSQL data persists in the Compose project's named volume. Check the current migration state with these commands.

```bash
docker compose exec -T backend python manage.py migrate --check
docker compose exec -T backend python manage.py makemigrations --check --dry-run
```

## Private QA fixtures

The isolated QA stack below creates labeled fixture venues and the `player@demo.example.test`, `owner@demo.example.test` and `admin@demo.example.test` accounts. Their local password is stored under `OYNA_DEMO_PASSWORD` in your ignored `.env`. Use separate browser profiles when comparing player, owner and administrator views.

The expanded fixtures are available through `qa exec -T backend python manage.py seed_sprint6`. They provide test venues, reviews, notifications and analytics data.

### Demonstrate a private booking

Search for Arena 01, choose an available date and slot, then sign in as the demo player. Confirm the displayed quote and open **My bookings**. The owner can inspect the same reservation under **Business → Bookings**. Cancel from the player account before the deadline and verify that the history remains and the slot becomes available.

### Demonstrate an open match

Run `qa exec -T backend python manage.py demo_matches --run`. The command prints links for a ten-player confirmation and an incomplete expired match. Sign in using any of the printed synthetic player accounts to inspect group bookings, participation and mock refunds. Use `demo_matches --short-cutoff` to observe the local expiry worker in real time.

### Demonstrate Sprint 5

Run `qa exec -T backend python manage.py seed_sprint5`. Open **Community → Teams → Demo City Rovers** and sign in as the synthetic captain to inspect compatibility recommendations. Use the links printed by the seed command to inspect the split-payment workflow as an invited payer and the effective tariff preview as an owner. The [Sprint 5 report](docs/reports/SPRINT_5_REPORT.md) documents the fixture.

## Final release verification

Run the suites against an isolated QA stack. It uses temporary PostgreSQL storage and port 8081. Stop it between browser batches to start the second batch with a clean fixture.

```bash
qa_env_dir=$(mktemp -d)
cp .env.example "$qa_env_dir"
python scripts/init-local-env.py --directory "$qa_env_dir"
qa() { docker compose --env-file "$qa_env_dir/.env" -p oyna-qa -f compose.yaml -f compose.qa.yaml "$@"; }
qa config --quiet
qa up --build -d --wait
qa exec -T backend python manage.py test --verbosity 2
qa exec -T backend python manage.py makemigrations --check --dry-run
qa exec -T backend python manage.py migrate --check

(cd frontend && npm ci && npx playwright install chromium)
(cd frontend && npm run lint && npx tsc --noEmit && node scripts/check-translations.mjs && npm run build)
export OYNA_DEMO_PASSWORD="$(sed -n 's/^OYNA_DEMO_PASSWORD=//p' "$qa_env_dir/.env")"
export OYNA_QA_URL=http://localhost:8081
qa exec -T backend python manage.py demo_matches --run
qa exec -T backend python manage.py seed_sprint5
(cd frontend && npm test -- tests/sprint-[1-5].spec.ts)

qa stop
qa up -d --wait
qa exec -T backend python manage.py seed_sprint6
qa exec -T backend python manage.py demo_matches
(cd frontend && npm test -- tests/sprint-6.spec.ts tests/final-audit.spec.ts)
qa stop
```

See the [QA plan](docs/qa/QA_PLAN.md), [acceptance checklist](docs/qa/ACCEPTANCE_CHECKLIST.md) and [usability protocol](docs/qa/USABILITY_TEST_PLAN.md). See the [final audit](docs/reports/FINAL_AUDIT_REPORT.md), [security release report](docs/reports/SECURITY_RELEASE_REPORT.md) and [deployment runbook](docs/releases/DEPLOYMENT.md) for readiness evidence, operational safeguards and backup procedures.

Use `python scripts/package-source.py /tmp/oyna-source.tar.gz` to create a sanitized source archive at a new path outside the repository. The archive includes the environment templates and academic evidence. It excludes local credentials and installed dependencies.

## Known limitations

- Payment and refund records are simulations. Oyna sample facilities and demonstration accounts are fictional.
- Open matches use the ten-player football pilot rules. The other sports support private reservations.
- Verified reviews attest to eligible completed reservations. Historical occupancy uses the limitations documented in the [Release 2 summary](docs/releases/RELEASE_2_SUMMARY.md).
- Automated checks and screenshots are distinct from formal acceptance, operator feedback and native-speaker review.

## Project team

The [revised charter](docs/academic/Oyna_TSIS_5_Revised.pdf) and [assignment plan](docs/management/ASSIGNMENTS.csv) record these responsibilities.

| Team member | Planned responsibility |
| --- | --- |
| Kazybek Abylaikhan | Project management and product coordination |
| Kylyshbekov Madiyar | UX/UI and design system |
| Nurgali Rinat | Frontend engineering |
| Serik Ersultan | Backend engineering |
| Duisenali Temirlan | QA and analysis |

The revised [charter](docs/academic/Oyna_TSIS_5_Revised.pdf) and [planning submission](docs/academic/Oyna_TSIS_6_7_Revised.pdf) contain the original academic AI disclosures.
