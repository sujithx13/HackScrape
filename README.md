# HackScrape

Browse upcoming hackathons, coding contests, and workshops from Knowafest in Tamil Nadu and online. Search and filter by location, event type, mode, and date.

## Run locally

Install Python and Node.js, then run `./start.sh` and open http://127.0.0.1:8000. Use `PORT` to choose a different port.

For a new installation, copy `.env.example` to `.env` and set `OPENROUTER_API_KEY` and `OPENROUTER_MODEL` to enable classification for publication. Keep the key local.

Run the first sync from the project directory:

```bash
.venv/bin/python -m backend.manage scrape
```

After the first sync, the running server schedules subsequent syncs. Listings and publication decisions are stored in the local SQLite database.
