import asyncio
import hashlib
import json
import logging
import os
from datetime import datetime, timedelta, timezone
import httpx
from .db import db, now, settings
from .scraper import KnowafestClient, parse_listing, parse_detail, fingerprint, event_key
from .classifier import classify
from .policy import current, in_region

log = logging.getLogger(__name__)
lock = asyncio.Lock()


def save_event(event, auto_approve=False):
    stamp = now()
    digest = fingerprint(event)
    event_id = hashlib.sha256(event['source_url'].encode()).hexdigest()[:20]
    with db() as con:
        old = con.execute('SELECT * FROM events WHERE id=?', (event_id,)).fetchone()
        source_changed = old is None
        # A failed detail refresh must not erase previously collected evidence.
        if old and event['detail_status'] != 'complete':
            for field in ('description','state','end_date','registration_url','image_url','cover_image'):
                event[field] = old[field] or event[field]
            digest = fingerprint(event)
        fields = list(event)
        if old:
            changed = old['content_hash'] != digest
            source_changed = changed
            assignments = ','.join(f'{field}=?' for field in fields)
            con.execute(f'UPDATE events SET {assignments}, content_hash=?,last_seen=?,updated_at=? WHERE id=?',
                        [event[f] for f in fields] + [digest,stamp,stamp,event_id])
            con.execute('UPDATE events SET source_active=1 WHERE id=?', (event_id,))
            if changed:
                con.execute("UPDATE events SET ai_status='pending',ai_reason='',ai_at=NULL WHERE id=?", (event_id,))
        else:
            columns = fields + ['id','content_hash','last_seen','created_at','updated_at']
            values = [event[f] for f in fields] + [event_id,digest,stamp,stamp,stamp]
            con.execute(f"INSERT INTO events ({','.join(columns)}) VALUES ({','.join('?' for _ in values)})", values)
        if auto_approve and source_changed and (old is None or not old['override']):
            con.execute("UPDATE events SET ai_status='approved', ai_reason='Automatically approved by the admin setting.', ai_model='admin:auto-approve', ai_at=? WHERE id=? AND override IS NULL", (stamp,event_id))
        return event_id, old is None


def update_run(run_id, **values):
    with db() as con:
        con.execute('UPDATE runs SET ' + ','.join(k+'=?' for k in values) + ' WHERE id=?', [*values.values(),run_id])


def safe_error(exc):
    if isinstance(exc, httpx.HTTPStatusError):
        return f'Source returned HTTP {exc.response.status_code} at {exc.request.url.path}.'
    if isinstance(exc, httpx.RequestError):
        return 'Network error fetching source; retry later.'
    if isinstance(exc, (RuntimeError, ValueError)):
        return str(exc)[:400]
    log.exception('Pipeline error')
    return 'Unexpected pipeline error. See server log.'


async def run_pipeline(trigger='manual', classify_only=False):
    if lock.locked(): return
    async with lock:
        config = settings()
        config["model"] = os.getenv("OPENROUTER_MODEL", "").strip() or config["model"]
        errors = []
        counts = {'pages':0,'found':0,'added':0,'classified':0}
        with db() as con:
            run_id = con.execute('INSERT INTO runs (started_at,trigger) VALUES (?,?)',(now(),trigger)).lastrowid
        status = 'success'
        try:
            if not classify_only:
                async with KnowafestClient() as source:
                    url = 'https://www.knowafest.com/events'
                    visited = set()
                    seen_events = set()
                    while url:
                        if url in visited: raise RuntimeError('Pagination repeated a page; crawl stopped.')
                        if len(visited) >= 250: raise RuntimeError('Safety page limit reached; crawl is incomplete.')
                        visited.add(url)
                        html = await source.get(url)
                        listings, next_url = parse_listing(html,url)
                        if not listings: raise RuntimeError('No event cards found. Source markup may have changed; crawl is incomplete.')
                        counts['pages'] += 1
                        for event in listings:
                            if event['source_url'] in seen_events: continue
                            seen_events.add(event['source_url'])
                            try:
                                event = parse_detail(await source.get(event['source_url']),event)
                                if event.get('image_url') and not event.get('cover_image'):
                                    try:
                                        event['cover_image'] = await source.download_cover(event['image_url'],event_key(event['source_url']))
                                    except Exception as image_exc:
                                        errors.append(safe_error(image_exc))
                            except Exception as exc:
                                event['detail_status'] = 'failed'
                                errors.append(safe_error(exc))
                            _, added = save_event(event, auto_approve=bool(config.get('auto_approve', False)))
                            counts['found'] += 1
                            counts['added'] += int(added)
                            update_run(run_id,**counts,errors=json.dumps(errors[-60:]))
                        url = next_url
                    # Hide removed source listings only after a complete crawl. Partial crawls retain prior visibility.
                    with db() as con:
                        con.execute('UPDATE events SET source_active=0 WHERE last_seen < (SELECT started_at FROM runs WHERE id=?)', (run_id,))
            key_ready = bool(os.getenv('OPENROUTER_API_KEY','').strip() and config.get('model','').strip())
            if key_ready:
                with db() as con:
                    pending = [dict(r) for r in con.execute("SELECT * FROM events WHERE ai_status IN ('pending','error') AND override IS NULL")]
                for event in pending:
                    # Avoid paying to classify expired or out-of-region records.
                    if not current(event) or not in_region(event): continue
                    try:
                        decision, reason = await classify(event,config)
                        with db() as con:
                            con.execute('UPDATE events SET ai_status=?,ai_reason=?,ai_model=?,ai_at=? WHERE id=?',
                                (decision,reason,config['model'],now(),event['id']))
                        counts['classified'] += 1
                    except Exception as exc:
                        message = safe_error(exc)
                        with db() as con:
                            con.execute("UPDATE events SET ai_status='error',ai_reason=? WHERE id=?",(message,event['id']))
                        errors.append(message)
                        # Stop the batch on a provider error rather than repeatedly charging/retrying.
                        break
                    update_run(run_id,**counts,errors=json.dumps(errors[-60:]))
            elif classify_only:
                errors.append('OpenRouter is not configured. Set the key and model in .env.')
            if errors: status = 'partial'
        except asyncio.CancelledError:
            update_run(run_id,status='interrupted',finished_at=now(),errors=json.dumps(['Server stopped during run.']))
            raise
        except Exception as exc:
            errors.append(safe_error(exc)); status = 'failed'
        finally:
            with db() as con:
                row = con.execute('SELECT status FROM runs WHERE id=?',(run_id,)).fetchone()
            if row and row['status'] == 'running':
                update_run(run_id,**counts,status=status,finished_at=now(),errors=json.dumps(errors[-60:]))


def next_run():
    with db() as con:
        row = con.execute('SELECT started_at FROM runs WHERE trigger IN (\'manual\',\'scheduled\',\'initial\') ORDER BY id DESC LIMIT 1').fetchone()
    base = datetime.fromisoformat(row[0]) if row else datetime.now(timezone.utc)
    return (base + timedelta(hours=settings()['interval_hours'])).isoformat()


async def scheduler():
    while True:
        await asyncio.sleep(30)
        if lock.locked(): continue
        with db() as con:
            latest = con.execute("SELECT started_at FROM runs WHERE trigger IN ('manual','scheduled','initial') ORDER BY id DESC LIMIT 1").fetchone()
        if latest and datetime.now(timezone.utc) >= datetime.fromisoformat(next_run()):
            await run_pipeline('scheduled')
