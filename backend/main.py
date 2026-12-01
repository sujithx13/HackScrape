import asyncio
import json
import os
import secrets
import time
from collections import defaultdict
from contextlib import asynccontextmanager, suppress
from datetime import datetime
from urllib.parse import urlparse
from fastapi import FastAPI, Depends, HTTPException, Request, Response
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from .db import ROOT, db, now, init_db, settings, audit
from .auth import hash_password, verify_password, token_hash, find_admin
from .policy import public, current, in_region
from .jobs import run_pipeline, scheduler, lock, next_run

background_tasks = set()
login_attempts = defaultdict(list)
DUMMY_HASH = hash_password('constant-time-placeholder')


def launch(coro):
    task = asyncio.create_task(coro)
    background_tasks.add(task)
    task.add_done_callback(background_tasks.discard)


@asynccontextmanager
async def lifespan(app):
    init_db()
    with db() as con:
        con.execute("UPDATE runs SET status='interrupted',finished_at=? WHERE status='running'",(now(),))
    schedule_task = asyncio.create_task(scheduler())
    yield
    schedule_task.cancel()
    for task in list(background_tasks): task.cancel()
    for task in [schedule_task,*list(background_tasks)]:
        with suppress(asyncio.CancelledError): await task


app = FastAPI(title='HackScrape',lifespan=lifespan,docs_url=None,redoc_url=None,openapi_url=None)


@app.middleware('http')
async def guards(request, call_next):
    if request.method not in ('GET','HEAD','OPTIONS'):
        origin = request.headers.get('origin')
        if origin and urlparse(origin).netloc != request.headers.get('host'):
            return Response('Cross-origin writes are not allowed',status_code=403)
    response = await call_next(request)
    response.headers['X-Content-Type-Options'] = 'nosniff'
    response.headers['X-Frame-Options'] = 'DENY'
    response.headers['Referrer-Policy'] = 'strict-origin-when-cross-origin'
    if request.url.path.startswith('/api/admin') or request.url.path.startswith('/api/auth'):
        response.headers['Cache-Control'] = 'no-store'
    return response


def admin(request: Request):
    user = find_admin(request.cookies.get('hackscrape_session'))
    if not user: raise HTTPException(401,'Sign in to access the admin workspace.')
    return user


class Login(BaseModel):
    email: str = Field(min_length=3,max_length=150)
    password: str = Field(min_length=1,max_length=256)


@app.post('/api/auth/login')
def login(body: Login, request: Request, response: Response):
    address = request.client.host if request.client else 'local'
    stamp = time.time()
    attempts = [t for t in login_attempts[address] if stamp-t < 600]
    if len(attempts) >= 10: raise HTTPException(429,'Too many sign-in attempts. Try again in 10 minutes.')
    login_attempts[address] = attempts + [stamp]
    with db() as con:
        row = con.execute('SELECT * FROM admins WHERE email=?',(body.email.strip().lower(),)).fetchone()
        valid = verify_password(body.password,row['password_hash'] if row else DUMMY_HASH)
        if not row or not valid: raise HTTPException(401,'Incorrect admin ID or password.')
        token = secrets.token_urlsafe(32)
        con.execute('DELETE FROM sessions WHERE expires<?',(stamp,))
        con.execute('INSERT INTO sessions VALUES (?,?,?)',(token_hash(token),row['id'],stamp+43200))
        audit(con,row['id'],'sign_in')
    login_attempts.pop(address,None)
    response.set_cookie('hackscrape_session',token,max_age=43200,httponly=True,samesite='strict',secure=os.getenv('COOKIE_SECURE','false').lower()=='true',path='/')
    return {'id':row['id'],'name':row['name'],'email':row['email']}


@app.get('/api/auth/me')
def me(request: Request):
    return {'admin':find_admin(request.cookies.get('hackscrape_session'))}


@app.post('/api/auth/logout')
def logout(request: Request,response: Response):
    with db() as con:
        con.execute('DELETE FROM sessions WHERE token_hash=?',(token_hash(request.cookies.get('hackscrape_session','')),))
    response.delete_cookie('hackscrape_session',path='/')
    return {'ok':True}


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


@app.get('/api/admin/dashboard')
def dashboard(user=Depends(admin)):
    all_events = read_events()
    with db() as con:
        runs = [dict(r) for r in con.execute('SELECT * FROM runs ORDER BY id DESC LIMIT 15')]
    for run in runs: run['errors'] = json.loads(run['errors'])
    return {'total':len(all_events),'published':sum(public(r) for r in all_events),
            'pending':sum(r['ai_status'] in ('pending','review','error') and not r['override'] and current(r) and in_region(r) for r in all_events),
            'rejected':sum((r['override'] or r['ai_status'])=='rejected' for r in all_events),
            'auto_approve':bool(settings().get('auto_approve', False)),
            'runs':runs,'running':lock.locked(),'next_run':next_run(),
            'key_configured':bool(os.getenv('OPENROUTER_API_KEY','').strip()),'model':settings()['model']}


@app.get('/api/admin/events')
def admin_events(user=Depends(admin)):
    rows = read_events()
    for r in rows:
        r['is_public'] = public(r); r['in_region']=in_region(r); r['is_current']=current(r)
    return {'events':rows}


class AutoApprove(BaseModel):
    enabled: bool


@app.patch('/api/admin/auto-approve')
def set_auto_approve(body: AutoApprove,user=Depends(admin)):
    approved_existing = 0
    with db() as con:
        con.execute('INSERT OR REPLACE INTO settings VALUES (?,?)',('auto_approve',json.dumps(body.enabled)))
        if body.enabled:
            stamp = now()
            result = con.execute("""UPDATE events SET ai_status='approved',
                ai_reason='Approved by the admin auto-approval setting.',
                ai_model='admin:auto-approve',ai_at=?
                WHERE override IS NULL AND ai_status!='approved'""", (stamp,))
            approved_existing = result.rowcount
        audit(con,user['id'],'auto_approve:'+str(body.enabled).lower()+':existing='+str(approved_existing))
    return {'auto_approve':body.enabled,'approved_existing':approved_existing}


class Override(BaseModel):
    decision: str


@app.patch('/api/admin/events/{event_id}')
def override(event_id: str,body: Override,user=Depends(admin)):
    if body.decision not in ('approved','rejected','reset'): raise HTTPException(422,'Invalid decision.')
    with db() as con:
        if not con.execute('SELECT id FROM events WHERE id=?',(event_id,)).fetchone(): raise HTTPException(404,'Event not found.')
        value = None if body.decision=='reset' else body.decision
        con.execute('UPDATE events SET override=?,override_by=?,override_at=? WHERE id=?',(value,user['id'],now(),event_id))
        audit(con,user['id'],'override:'+body.decision,event_id)
    return {'ok':True}


@app.post('/api/admin/scrape')
async def scrape(user=Depends(admin)):
    if lock.locked(): raise HTTPException(409,'A sync is already running.')
    launch(run_pipeline('manual'))
    return {'started':True}


@app.post('/api/admin/classify')
async def classify_pending(user=Depends(admin)):
    if lock.locked(): raise HTTPException(409,'A sync is already running.')
    if not os.getenv('OPENROUTER_API_KEY','').strip() or not settings()['model']:
        raise HTTPException(422,'Set OPENROUTER_API_KEY in .env and choose an OpenRouter model first.')
    launch(run_pipeline('classify',classify_only=True))
    return {'started':True}


@app.get('/api/admin/settings')
def get_settings(user=Depends(admin)):
    return {**settings(),'key_configured':bool(os.getenv('OPENROUTER_API_KEY','').strip())}


class Settings(BaseModel):
    model: str = Field(max_length=200)
    interval_hours: int = Field(ge=24,le=168)
    rules: str = Field(min_length=40,max_length=6000)
    default_city: str = Field(min_length=1,max_length=100)
    auto_approve: bool = False


@app.put('/api/admin/settings')
def put_settings(body: Settings,user=Depends(admin)):
    with db() as con:
        for key,value in body.model_dump().items():
            con.execute('INSERT OR REPLACE INTO settings VALUES (?,?)',(key,json.dumps(value.strip() if isinstance(value,str) else value)))
        audit(con,user['id'],'settings_updated')
    return {'ok':True}


class NewAdmin(BaseModel):
    email: str = Field(min_length=3,max_length=150)
    name: str = Field(min_length=1,max_length=100)
    password: str = Field(min_length=12,max_length=256)


@app.get('/api/admin/users')
def users(user=Depends(admin)):
    with db() as con:
        return {'admins':[dict(r) for r in con.execute('SELECT id,email,name,created_at FROM admins ORDER BY id')]}


@app.post('/api/admin/users')
def add_admin(body: NewAdmin,user=Depends(admin)):
    import sqlite3
    email = body.email.strip().lower()
    if '@' not in email: raise HTTPException(422,'Enter a valid email address for the admin ID.')
    try:
        with db() as con:
            con.execute('INSERT INTO admins (email,name,password_hash,created_at) VALUES (?,?,?,?)',
                        (email,body.name.strip(),hash_password(body.password),now()))
            audit(con,user['id'],'admin_created:'+email)
    except sqlite3.IntegrityError: raise HTTPException(409,'An admin with that ID already exists.')
    return {'ok':True}


DIST = ROOT / 'frontend/dist'
COVERS = ROOT / 'frontend/public/covers'
if COVERS.exists():
    app.mount('/covers',StaticFiles(directory=COVERS),name='covers')

if DIST.exists():
    app.mount('/assets',StaticFiles(directory=DIST/'assets'),name='assets')


@app.get('/{path:path}')
def frontend(path: str):
    if path.startswith('api/'): raise HTTPException(404,'Endpoint not found.')
    if not (DIST/'index.html').exists(): raise HTTPException(503,'Build the frontend first: cd frontend && npm run build')
    # Vite public assets such as the reference institution logo live at the dist root.
    candidate = (DIST / path).resolve()
    if path and DIST.resolve() in candidate.parents and candidate.is_file():
        return FileResponse(candidate)
    return FileResponse(DIST/'index.html')
