# HackScrape

Local React + FastAPI + SQLite event discovery, styled after the supplied KAHE leaderboard dashboard. Sources public Knowafest listings, asks OpenRouter to assess relevance, then publishes qualifying events automatically. Admins can override decisions.

## Start

Requirements: Python 3.11+, Node.js 20.19+ or 22.12+, npm, and an internet connection for fetching listings and AI calls.

```bash
cd ~/Desktop/hackscrape
./start.sh
```

Open http://127.0.0.1:8000 for guests or http://127.0.0.1:8000/admin for administrators. The first start creates a unique admin ID and password in `.local-admin` (owner permissions only). Read that file locally to sign in. The reference site's credentials are not reused or saved in this project.

`start.sh` creates the Python environment, installs dependencies and builds React when those outputs are missing. An initial live scrape has already been saved in `data/hackscrape.db`. To fetch again, use **Sync Knowafest** in the dashboard. To run collection without the server:

```bash
.venv/bin/python -m backend.manage scrape
```

Run the CLI scraper only when the web server is stopped. Run a single Uvicorn worker: scheduling and sync coordination are process-local.

## Enable AI

1. Add your key to the project `.env` file:

   ```dotenv
   OPENROUTER_API_KEY=your-key-here
   ```

2. Restart `./start.sh` so the server loads the key.
3. Sign in, open **AI Settings**, paste the chosen `provider/model-name` ID, and save. Choose a model supporting JSON responses.
4. In **Review Queue**, select **Classify Pending**.

The key stays on the backend. It is never returned by an API or saved in browser storage. OpenRouter receives only public event information and your selection rules. Model choice and usage costs depend on your OpenRouter account; the app does not select a paid model for you.

Without a key/model, collection works and events remain pending. Admins may approve or hide individual events manually. Provider failures and malformed model responses do not cause publication. A provider failure stops the current classification batch for later retry.

## Behavior

- **Coverage:** scrape all pages of Knowafest's current `/events` directory, including detail pages and original source/organizer links. This is not a historical archive scrape.
- **Guest region:** Tamil Nadu plus online events. Coimbatore is the default city; online events remain visible with any city selection. Guests can filter by city, category, mode, free entry and date, and sort by soonest, newest or name.
- **AI policy:** include student-accessible hackathons, coding contests, technical workshops/symposiums and project exhibitions. Exclude cultural, sporting, faculty-only and nontechnical listings. Unclear cases require review. The admin can edit these rules.
- **Visibility:** an approved decision or admin approval is required; the event must be in the region, have a current/upcoming date, and still be listed at the source. Multi-day events remain visible until their end date. Unknown dates/locations remain hidden.
- **Sync:** once every 24 hours, measured from the previous collection start. The application must remain running for scheduled checks. An overdue check runs after restart; the next due time appears in the dashboard. Manual sync is also available.
- **Deduplication:** stable event IDs derive from the original source URL. Changes to source information invalidate the previous AI decision. Admin overrides persist. A fully completed crawl marks disappeared source listings inactive; a failed partial crawl preserves prior listings.
- **Review:** AI decisions, explanations, source failures and sync progress are visible to admins. Past and out-of-region records remain available in Event Library using its checkbox.
- **Event covers:** Available Knowafest cover images are downloaded for every event type into `frontend/public/covers` and served locally. If a listing has no supported cover image on Knowafest, its card uses category artwork instead.
- **Admin accounts:** assigned email IDs and passwords; no public sign-up. All admins have the same full workspace permissions. Use **Admin Access** to provision another administrator, or run `.venv/bin/python -m backend.manage create-admin` in a terminal. Passwords are salted and hashed with scrypt; sessions use HttpOnly cookies and expire after 12 hours.

Registration deadlines and status should be confirmed on the original listing. An upcoming event does not necessarily mean registration is still open. Source descriptions, eligibility and contact details can change; the app links back to Knowafest. Login-gated organizer contact information is not collected.

## Development

```bash
# Backend (terminal 1)
.venv/bin/python -m uvicorn backend.main:app --reload --host 127.0.0.1 --port 8000

# Frontend (terminal 2; Vite proxies /api to FastAPI)
npm --prefix frontend run dev

# Production frontend rebuild after edits
npm --prefix frontend run build

# Tests
.venv/bin/pip install -r requirements-dev.txt
.venv/bin/python -m pytest -q
```

After building, FastAPI serves `frontend/dist`. Database path can be changed with `DATABASE_PATH` in `.env`. The database and local secrets are excluded by `.gitignore`. Back up `data/hackscrape.db` together with its SQLite journal files only while the app is stopped, or use SQLite's backup API.

## Implementation

- `backend/scraper.py`: Knowafest pagination, robots checks, throttling, JSON-LD and detail parsing. Requests are sequential with at least 1.2 seconds between source requests; source-provided crawl delays are respected. Source access failures are recorded without challenge bypass.
- `backend/classifier.py`: OpenRouter chat completions, constrained JSON decision validation, untrusted-source instructions.
- `backend/jobs.py`: collection/classification jobs, stable upserts and daily scheduler.
- `backend/policy.py`: deterministic regional/date/visibility restrictions.
- `backend/main.py`: authenticated admin APIs, guest APIs and static frontend hosting.
- `frontend/src/`: responsive guest discovery and admin workspace.

This version is local only and has not been publicly deployed. Public hosting should use HTTPS, secure cookies (`COOKIE_SECURE=true`), a persistent database, and an always-on single-worker service. Source markup or availability may change; parser failures are surfaced in Sync History.

## Verification

Live source refresh collected 46 listings from 6 pages on 1 December 2026. The source supplied image URLs for 36 events; 35 supported images were saved locally and one unsupported image was skipped. Events without a supported source image use category artwork. Automated checks cover authentication, public data restrictions, region/date rules, pagination, deduplication, admin overrides, OpenRouter request shape and failure behavior. OpenRouter response handling is tested with mocked HTTP responses; real AI classification requires your key and model.
