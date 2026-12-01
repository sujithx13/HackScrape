import json
import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / '.env')
DEFAULT_RULES = ('Include student-accessible hackathons, coding/programming contests, technical workshops, '
                 'technical symposiums and project exhibitions. Exclude cultural events, sports, faculty-only '
                 'programs, generic nontechnical events and advertisements. If eligibility or technical relevance '
                 'is unclear, return review. Decide from the supplied evidence; do not invent facts.')
DEFAULTS = {'model': os.getenv('OPENROUTER_MODEL', ''), 'interval_hours': 24,
            'rules': DEFAULT_RULES, 'default_city': 'Coimbatore', 'auto_approve': False}

def now():
    return datetime.now(timezone.utc).isoformat()

@contextmanager
def db():
    path = Path(os.getenv('DATABASE_PATH', str(ROOT / 'data/hackscrape.db')))
    if not path.is_absolute():
        path = ROOT / path
    path.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(path, timeout=20)
    con.row_factory = sqlite3.Row
    con.execute('PRAGMA foreign_keys=ON')
    try:
        yield con
        con.commit()
    finally:
        con.close()

def init_db():
    with db() as con:
        con.executescript('''
        PRAGMA journal_mode=WAL;
        CREATE TABLE IF NOT EXISTS admins (id INTEGER PRIMARY KEY, email TEXT UNIQUE NOT NULL,
            name TEXT NOT NULL, password_hash TEXT NOT NULL, created_at TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS sessions (token_hash TEXT PRIMARY KEY, admin_id INTEGER REFERENCES admins(id), expires REAL NOT NULL);
        CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS events (id TEXT PRIMARY KEY, source_url TEXT UNIQUE NOT NULL,
            title TEXT NOT NULL, organizer TEXT NOT NULL DEFAULT '', category TEXT NOT NULL DEFAULT '',
            city TEXT NOT NULL DEFAULT '', state TEXT NOT NULL DEFAULT '', mode TEXT NOT NULL DEFAULT '',
            start_date TEXT, end_date TEXT, date_label TEXT NOT NULL DEFAULT '', price TEXT NOT NULL DEFAULT '',
            description TEXT NOT NULL DEFAULT '', registration_url TEXT NOT NULL DEFAULT '',
            image_url TEXT NOT NULL DEFAULT '', cover_image TEXT NOT NULL DEFAULT '',
            content_hash TEXT NOT NULL, ai_status TEXT NOT NULL DEFAULT 'pending', ai_reason TEXT NOT NULL DEFAULT '',
            ai_model TEXT NOT NULL DEFAULT '', ai_at TEXT, override TEXT, override_by INTEGER REFERENCES admins(id),
            override_at TEXT, detail_status TEXT NOT NULL DEFAULT 'listing', last_seen TEXT NOT NULL,
            created_at TEXT NOT NULL, updated_at TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS runs (id INTEGER PRIMARY KEY, started_at TEXT NOT NULL,
            finished_at TEXT, status TEXT NOT NULL DEFAULT 'running', trigger TEXT NOT NULL,
            pages INTEGER NOT NULL DEFAULT 0, found INTEGER NOT NULL DEFAULT 0, added INTEGER NOT NULL DEFAULT 0,
            classified INTEGER NOT NULL DEFAULT 0, errors TEXT NOT NULL DEFAULT '[]');
        CREATE TABLE IF NOT EXISTS audit (id INTEGER PRIMARY KEY, admin_id INTEGER REFERENCES admins(id),
            action TEXT NOT NULL, event_id TEXT, at TEXT NOT NULL);
        ''')
        columns = {row['name'] for row in con.execute('PRAGMA table_info(events)')}
        if 'image_url' not in columns:
            con.execute("ALTER TABLE events ADD COLUMN image_url TEXT NOT NULL DEFAULT ''")
        if 'cover_image' not in columns:
            con.execute("ALTER TABLE events ADD COLUMN cover_image TEXT NOT NULL DEFAULT ''")
        if 'source_active' not in columns:
            con.execute('ALTER TABLE events ADD COLUMN source_active INTEGER NOT NULL DEFAULT 1')
        for key, value in DEFAULTS.items():
            con.execute('INSERT OR IGNORE INTO settings VALUES (?, ?)', (key, json.dumps(value)))

def settings():
    with db() as con:
        return {r['key']: json.loads(r['value']) for r in con.execute('SELECT * FROM settings')}

def audit(con, admin_id, action, event_id=None):
    con.execute('INSERT INTO audit (admin_id,action,event_id,at) VALUES (?,?,?,?)', (admin_id,action,event_id,now()))
