import asyncio
from contextlib import asynccontextmanager, suppress
from datetime import datetime
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from .db import ROOT, db, now, init_db, settings
from .policy import public
from .jobs import scheduler


@asynccontextmanager
async def lifespan(app):
    init_db()
    with db() as con:
        con.execute("UPDATE runs SET status='interrupted',finished_at=? WHERE status='running'",(now(),))
    schedule_task = asyncio.create_task(scheduler())
    yield
    schedule_task.cancel()
    with suppress(asyncio.CancelledError):
        await schedule_task


app = FastAPI(title='HackScrape',lifespan=lifespan,docs_url=None,redoc_url=None,openapi_url=None)


@app.middleware('http')
async def response_headers(request, call_next):
    response = await call_next(request)
    response.headers['X-Content-Type-Options'] = 'nosniff'
    response.headers['X-Frame-Options'] = 'DENY'
    response.headers['Referrer-Policy'] = 'strict-origin-when-cross-origin'
    return response


def read_events():
    with db() as con:
        return [dict(r) for r in con.execute('SELECT * FROM events ORDER BY start_date,title')]


def public_fields(event):
    return {k:event[k] for k in ('id','source_url','title','organizer','category','city','state','mode','start_date','end_date','date_label','price','description','registration_url','cover_image','last_seen')}


@app.get('/api/preferences')
def preferences():
    return {'default_city':settings()['default_city']}


@app.get('/api/events')
def events(q: str='',city: str|None=None,category: str='',mode: str='',sort: str='soonest',when: str='',free: bool=False):
    if city is None: city = settings()['default_city']
    data = [r for r in read_events() if public(r)]
    available_cities = sorted({r['city'] for r in data if r['mode'].lower()!='online' and r['city']})
    if city:
        data = [r for r in data if r['city'].lower()==city.lower() or r['mode'].lower()=='online']
    if q: data = [r for r in data if q.casefold() in (' '.join(str(r[k]) for k in ('title','organizer','category','description','city'))).casefold()]
    if category: data = [r for r in data if r['category']==category]
    if mode: data = [r for r in data if r['mode'].lower()==mode.lower()]
    if free: data = [r for r in data if 'free' in r['price'].lower() or r['price'].strip() in ('₹0','₹ 0')]
    if when:
        from datetime import timedelta
        from zoneinfo import ZoneInfo
        today = datetime.now(ZoneInfo('Asia/Kolkata')).date()
        days = 7 if when=='week' else 30
        data = [r for r in data if r['start_date'] and r['start_date'] <= (today+timedelta(days=days)).isoformat()]
    if sort=='newest': data.sort(key=lambda r:r['created_at'],reverse=True)
    elif sort=='name': data.sort(key=lambda r:r['title'].casefold())
    with db() as con:
        latest = con.execute("SELECT finished_at FROM runs WHERE status IN ('success','partial') AND finished_at IS NOT NULL ORDER BY id DESC LIMIT 1").fetchone()
    return {'events':[public_fields(r) for r in data], 'cities':available_cities,'total':len(data),
            'last_sync':latest[0] if latest else None,'default_city':settings()['default_city']}


DIST = ROOT / 'frontend/dist'
COVERS = ROOT / 'frontend/public/covers'
if COVERS.exists():
    app.mount('/covers',StaticFiles(directory=COVERS),name='covers')

if DIST.exists():
    app.mount('/assets',StaticFiles(directory=DIST/'assets'),name='assets')


@app.get('/{path:path}')
def frontend(path: str):
    if path.split('/', 1)[0] in {'api', 'admin', 'login'}: raise HTTPException(404,'Endpoint not found.')
    if not (DIST/'index.html').exists(): raise HTTPException(503,'Build the frontend first: cd frontend && npm run build')
    candidate = (DIST / path).resolve()
    if path and DIST.resolve() in candidate.parents and candidate.is_file():
        return FileResponse(candidate)
    return FileResponse(DIST/'index.html')
