import asyncio
import json
from datetime import date,timedelta
from pathlib import Path
import pytest
from fastapi.testclient import TestClient
from backend.db import init_db,db,now,DEFAULT_RULES
from backend.auth import hash_password
from backend.scraper import parse_listing,parse_detail
from backend.jobs import save_event
from backend.policy import public,in_region
from backend.classifier import validate_decision,classify
from backend.main import app

@pytest.fixture
def client(tmp_path,monkeypatch):
    monkeypatch.setenv('DATABASE_PATH',str(tmp_path/'test.db'))
    monkeypatch.delenv('OPENROUTER_API_KEY',raising=False)
    init_db()
    with db() as con:
        con.execute('INSERT INTO admins (email,name,password_hash,created_at) VALUES (?,?,?,?)',('admin@test.local','Test Admin',hash_password('test-password-123'),now()))
    with TestClient(app) as client:
        yield client


def sign_in(client):
    response=client.post('/api/auth/login',json={'email':'admin@test.local','password':'test-password-123'})
    assert response.status_code==200
    return response


def listing(**kwargs):
    future=(date.today()+timedelta(days=10)).isoformat()
    return dict(source_url='https://www.knowafest.com/event/test',title='Student Build Challenge',organizer='Test College',
        category='Hackathons',city='Coimbatore',state='Tamil Nadu',mode='Offline',start_date=future,end_date=future,
        date_label='Future event',price='Free entry',description='Students build a prototype.',registration_url='',detail_status='complete',**kwargs)


def test_guest_cannot_access_admin_or_create_accounts(client):
    assert client.get('/api/admin/events').status_code==401
    assert client.get('/api/admin/settings').status_code==401
    assert client.post('/api/admin/scrape').status_code==401
    assert client.post('/api/admin/users',json={'name':'Someone','email':'x@y.in','password':'password-1234'}).status_code==401


def test_login_cookie_and_logout(client):
    response=sign_in(client)
    cookie=response.headers['set-cookie'].lower()
    assert 'httponly' in cookie and 'samesite=strict' in cookie
    assert client.get('/api/auth/me').json()['admin']['name']=='Test Admin'
    assert client.post('/api/auth/logout').status_code==200
    assert client.get('/api/admin/events').status_code==401


def test_cross_origin_writes_rejected(client):
    sign_in(client)
    assert client.post('/api/admin/scrape',headers={'Origin':'https://untrusted.example'}).status_code==403


def test_ai_decision_publish_and_override_survive_rescrape(client):
    event=listing(); eid,_=save_event(event)
    assert client.get('/api/events').json()['total']==0
    with db() as con: con.execute("UPDATE events SET ai_status='approved' WHERE id=?",(eid,))
    assert client.get('/api/events').json()['total']==1
    sign_in(client)
    assert client.patch('/api/admin/events/'+eid,json={'decision':'rejected'}).status_code==200
    event['description']='New event details after next sync.'
    save_event(event)
    assert client.get('/api/events').json()['total']==0
    with db() as con:
        row=con.execute('SELECT * FROM events WHERE id=?',(eid,)).fetchone()
        assert row['override']=='rejected' and row['ai_status']=='pending'
        assert con.execute('SELECT COUNT(*) FROM events').fetchone()[0]==1


def test_online_included_with_coimbatore_filter(client):
    event=listing();event.update(city='Online',state='',mode='Online')
    eid,_=save_event(event)
    with db() as con:con.execute("UPDATE events SET ai_status='approved' WHERE id=?",(eid,))
    result=client.get('/api/events?city=Coimbatore').json()
    assert result['total']==1
    # Public response must never reveal moderation records or secrets.
    assert 'ai_reason' not in result['events'][0] and 'override_by' not in result['events'][0]


def test_past_and_outside_region_hidden_even_if_admin_approved(client):
    event=listing();event.update(start_date='2020-01-01',end_date='2020-01-02',override='approved')
    assert not public(event)
    event.update(start_date='2099-01-01',end_date='2099-01-02',city='Bengaluru',state='Karnataka')
    assert not public(event)
    event.update(city='Chennai',state='Tamil Nadu')
    assert public(event)
    event.update(state='',city='Unknown Town')
    assert not public(event)


def test_multiday_ongoing_events_not_hidden():
    event=listing();event.update(start_date='2020-01-01',end_date='2099-01-01',ai_status='approved')
    assert public(event)


def test_listing_parser_pagination_and_external_url_guard():
    html='''<article class="event-card"><a class="card-title" href="/event/build-day">Build Day</a><a class="college">College</a><span class="event-type-badge">Hackathons</span><span class="event-mode-badge">Offline</span><div class="card-meta"><span class="card-date-pill">06 Dec 2026</span><span>Coimbatore</span></div></article><a data-load-more href="/events/page/2?country=India">More</a>'''
    events,next_url=parse_listing(html)
    assert events[0]['city']=='Coimbatore' and events[0]['start_date']=='2026-12-06'
    assert next_url=='https://www.knowafest.com/events/page/2?country=India'
    assert parse_listing(html.replace('/events/page/2?country=India','https://evil.example/events/page/2'))[1] is None


def test_detail_preserves_hybrid_location_and_student_eligibility():
    event=listing()
    schema={'@context':'https://schema.org','@type':'Event','startDate':'2026-12-04T09:00:00+05:30','endDate':'2026-12-05T17:00:00+05:30','location':[{'@type':'VirtualLocation'},{'@type':'Place','address':{'addressRegion':'Tamil Nadu','addressLocality':'Coimbatore'}}],'offers':{'url':'https://college.example/event'}}
    html=f'<script type="application/ld+json">{json.dumps(schema)}</script><section id="event-overview"><h2>Who can join</h2><p>Students only</p></section>'
    event=parse_detail(html,event)
    assert event['end_date']=='2026-12-05' and event['state']=='Tamil Nadu'
    assert 'Students only' in event['description']
    assert event['registration_url']=='https://college.example/event'


def test_no_key_never_fakes_approval(monkeypatch):
    monkeypatch.delenv('OPENROUTER_API_KEY',raising=False)
    decision,reason=asyncio.run(classify(listing(),{'model':'some/model','rules':DEFAULT_RULES}))
    assert decision=='pending'


@pytest.mark.parametrize('decision',[{}, {'decision':'sure','reason':'yes'},{'decision':'approved','reason':''}])
def test_invalid_ai_output_rejected(decision):
    with pytest.raises(ValueError):validate_decision(decision)


def test_admin_can_provision_account_and_invalid_override_rejected(client):
    sign_in(client)
    assert client.post('/api/admin/users',json={'name':'New Admin','email':'second@test.local','password':'long-test-password'}).status_code==200
    assert len(client.get('/api/admin/users').json()['admins'])==2
    assert client.patch('/api/admin/events/missing',json={'decision':'anything'}).status_code==422
    assert client.post('/api/admin/classify').status_code==422


def test_default_city_preference_is_used(client):
    sign_in(client)
    body={'model':'','interval_hours':24,'rules':DEFAULT_RULES,'default_city':'Chennai'}
    assert client.put('/api/admin/settings',json=body).status_code==200
    assert client.get('/api/preferences').json()['default_city']=='Chennai'
    event=listing();event['city']='Coimbatore';eid,_=save_event(event)
    with db() as con: con.execute("UPDATE events SET ai_status='approved' WHERE id=?",(eid,))
    assert client.get('/api/events').json()['total']==0
    assert client.get('/api/events?city=').json()['total']==1


def test_openrouter_integration_uses_server_key_and_validates_response(monkeypatch):
    import httpx
    import backend.classifier as module
    actual_client=httpx.AsyncClient
    def handler(request):
        assert str(request.url)=='https://openrouter.ai/api/v1/chat/completions'
        assert request.headers['Authorization']=='Bearer test-only-key'
        payload=json.loads(request.content)
        assert payload['model']=='chosen/model'
        assert 'untrusted' in payload['messages'][0]['content']
        return httpx.Response(200,json={'choices':[{'message':{'content':'{"decision":"approved","reason":"Student hackathon."}'}}]})
    monkeypatch.setenv('OPENROUTER_API_KEY','test-only-key')
    monkeypatch.setattr(module.httpx,'AsyncClient',lambda **kwargs:actual_client(transport=httpx.MockTransport(handler),**kwargs))
    decision,reason=asyncio.run(module.classify(listing(),{'model':'chosen/model','rules':DEFAULT_RULES}))
    assert decision=='approved' and reason=='Student hackathon.'


def test_ai_provider_failure_never_publishes(monkeypatch):
    import httpx
    import backend.classifier as module
    actual_client=httpx.AsyncClient
    monkeypatch.setenv('OPENROUTER_API_KEY','test-only-key')
    monkeypatch.setattr(module.httpx,'AsyncClient',lambda **kwargs:actual_client(transport=httpx.MockTransport(lambda r:httpx.Response(429)),**kwargs))
    with pytest.raises(RuntimeError,match='HTTP 429'):
        asyncio.run(module.classify(listing(),{'model':'chosen/model','rules':DEFAULT_RULES}))


def test_removed_source_listing_is_hidden():
    event=listing();event.update(ai_status='approved',source_active=0)
    assert not public(event)


def test_classification_job_publishes_approved_records(client,monkeypatch):
    import backend.jobs as jobs
    monkeypatch.setenv('OPENROUTER_API_KEY','test-only-key')
    with db() as con:con.execute('UPDATE settings SET value=? WHERE key=?',(json.dumps('chosen/model'),'model'))
    event=listing();eid,_=save_event(event)
    async def classify_event(event,config):
        return 'approved','Student-accessible technical hackathon.'
    monkeypatch.setattr(jobs,'classify',classify_event)
    asyncio.run(jobs.run_pipeline('classify',classify_only=True))
    result=client.get('/api/events').json()
    assert result['total']==1 and result['events'][0]['id']==eid
    with db() as con:
        row=con.execute('SELECT * FROM events WHERE id=?',(eid,)).fetchone()
        assert row['ai_model']=='chosen/model' and row['ai_at']
        run=con.execute('SELECT * FROM runs ORDER BY id DESC LIMIT 1').fetchone()
        assert run['status']=='success' and run['classified']==1
