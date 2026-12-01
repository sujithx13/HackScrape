"""Knowafest adapter. Public listings only; no authentication or browser challenge bypass."""
import asyncio
import hashlib
import json
import re
from pathlib import Path
from datetime import datetime
from urllib.parse import urljoin, urlparse
from urllib.robotparser import RobotFileParser
import httpx
from bs4 import BeautifulSoup

BASE = 'https://www.knowafest.com'
USER_AGENT = 'HackScrape/0.1 (+local student event discovery; daily refresh)'


def text(node):
    return node.get_text(' ', strip=True) if node else ''


def safe_source(url):
    p = urlparse(url)
    return p.scheme == 'https' and p.hostname in ('www.knowafest.com', 'knowafest.com') and not p.username and not p.password


def safe_link(url):
    return url if urlparse(url or '').scheme in ('http', 'https') else ''


def date_iso(label):
    match = re.search(r'\b(\d{1,2}\s+[A-Za-z]{3}\s+\d{4})\b', label or '')
    if match:
        try:
            return datetime.strptime(match[1], '%d %b %Y').date().isoformat()
        except ValueError:
            pass
    return None


def safe_cover_url(url):
    try:
        parsed = urlparse(url or '')
        return (parsed.scheme == 'https' and parsed.hostname in ('www.knowafest.com', 'knowafest.com')
                and parsed.path.startswith('/storage/') and not parsed.username and not parsed.password)
    except (TypeError, ValueError):
        return False


def is_hackathon(event):
    return bool(re.search(r'hack.?athon|hack-a-thon', ' '.join(str(event.get(k, '')) for k in ('title','category','description')), re.I))


def event_key(source_url):
    return hashlib.sha256(source_url.encode()).hexdigest()[:20]


def parse_listing(html, page_url=BASE + '/events'):
    soup = BeautifulSoup(html, 'html.parser')
    events = []
    for card in soup.select('article.event-card'):
        title = card.select_one('a.card-title')
        if not title:
            continue
        url = urljoin(page_url, title.get('href', ''))
        if not safe_source(url) or not urlparse(url).path.startswith('/event/'):
            continue
        meta = card.select_one('.card-meta')
        spans = meta.find_all('span', recursive=False) if meta else []
        date_label = text(card.select_one('.card-date-pill'))
        city = text(spans[-1]) if len(spans) >= 2 else ''
        mode = text(card.select_one('.event-mode-badge'))
        card_image = card.select_one('img.event-card-image')
        image_url = urljoin(page_url, card_image.get('src', '')) if card_image else ''
        if not safe_cover_url(image_url): image_url = ''
        events.append(dict(source_url=url, title=text(title), organizer=text(card.select_one('.college')),
            category=text(card.select_one('.event-type-badge')), city=city,
            state='', mode=mode, start_date=date_iso(date_label), end_date=None,
            date_label=date_label, price=text(card.select_one('.event-price-badge')),
            description='', registration_url='', image_url=image_url, cover_image='', detail_status='listing'))
    next_a = soup.select_one('a[data-load-more][href], a[rel="next"][href]')
    next_url = urljoin(page_url, next_a['href']) if next_a else None
    if next_url and (not safe_source(next_url) or not urlparse(next_url).path.startswith('/events/page/')):
        next_url = None
    return events, next_url


def parse_detail(html, event):
    soup = BeautifulSoup(html, 'html.parser')
    result = dict(event)
    schema_events = []
    def collect(value):
        if isinstance(value, list):
            for v in value: collect(v)
        elif isinstance(value, dict):
            types = value.get('@type', [])
            types = [types] if isinstance(types, str) else types
            if any(t in ('Event', 'EducationEvent', 'Hackathon') for t in types): schema_events.append(value)
            if '@graph' in value: collect(value['@graph'])
    for script in soup.select('script[type="application/ld+json"]'):
        try: collect(json.loads(script.string or script.get_text()))
        except (ValueError, TypeError): pass
    for data in schema_events[:1]:
        image = data.get('image', '')
        if isinstance(image, list): image = image[0] if image else ''
        if safe_cover_url(image): result['image_url'] = image
        for key, field in [('startDate','start_date'),('endDate','end_date')]:
            value = str(data.get(key, ''))[:10]
            try: result[field] = datetime.strptime(value, '%Y-%m-%d').date().isoformat()
            except ValueError: pass
        loc = data.get('location', {})
        loc = next((v for v in loc if v.get('@type') == 'Place'), {}) if isinstance(loc, list) else loc
        address = loc.get('address', {}) if isinstance(loc, dict) else {}
        if isinstance(address, dict):
            result['state'] = address.get('addressRegion') or result['state']
            result['city'] = address.get('addressLocality') or result['city']
        description = data.get('description')
        if isinstance(description, str): result['description'] = text(BeautifulSoup(description, 'html.parser'))[:16000]
    meta_image = soup.select_one('meta[property="og:image"]') or soup.select_one('meta[name="twitter:image"]')
    if meta_image:
        image = urljoin(event['source_url'], meta_image.get('content', ''))
        if safe_cover_url(image): result['image_url'] = image
    if not result['description']:
        content = soup.select_one('.event-description, .event-description-content, .event-detail-description, #event-description, #event-overview')
        if content: result['description'] = text(content)[:16000]
    # Source-rendered location links provide state even when structured data is missing.
    if not result['state']:
        for a in soup.select('a[href]'):
            if '/states/' in a['href'] and re.search(r'tamil[ -]?nadu', text(a), re.I):
                result['state'] = 'Tamil Nadu'; break
    overview = soup.select_one('#event-overview')
    if overview:
        # Include eligibility and event highlights in the model's evidence.
        for ad in overview.select('.ad-placement'): ad.decompose()
        result['description'] = text(overview)[:16000]
    offers = schema_events[0].get('offers', {}) if schema_events else {}
    if isinstance(offers, list): offers = offers[0] if offers else {}
    if isinstance(offers, dict): result['registration_url'] = safe_link(offers.get('url', ''))
    result['detail_status'] = 'complete'
    return result


def fingerprint(event):
    content = {k:v for k,v in event.items() if k not in ('detail_status','image_url','cover_image')}
    return hashlib.sha256(json.dumps(content, sort_keys=True).encode()).hexdigest()


class KnowafestClient:
    def __init__(self):
        self.client = httpx.AsyncClient(headers={'User-Agent': USER_AGENT}, timeout=35, follow_redirects=False)
        self.robots = RobotFileParser()
        self.last_request = 0
        self.delay = 1.2

    async def __aenter__(self):
        try:
            response = await self.client.get(BASE + '/robots.txt')
            if response.status_code in (401, 403): raise RuntimeError('Knowafest robots.txt forbids access.')
            if response.status_code == 404: self.robots.parse([])
            else:
                response.raise_for_status()
                self.robots.parse(response.text.splitlines())
            self.delay = max(1.2, self.robots.crawl_delay(USER_AGENT) or self.robots.crawl_delay('*') or 0)
            return self
        except Exception:
            await self.client.aclose(); raise

    async def __aexit__(self, *args):
        await self.client.aclose()

    async def get(self, url):
        if not safe_source(url) or not self.robots.can_fetch(USER_AGENT, url):
            raise RuntimeError('Source URL not allowed by the Knowafest adapter or robots.txt.')
        loop = asyncio.get_running_loop()
        await asyncio.sleep(max(0, self.delay - (loop.time() - self.last_request)))
        self.last_request = loop.time()
        response = await self.client.get(url)
        # Follow only redirects within the same permitted source.
        if response.status_code in (301,302,303,307,308):
            target = urljoin(url, response.headers.get('location', ''))
            if target == url: raise RuntimeError('Source redirect loop.')
            return await self.get_redirect(target)
        response.raise_for_status()
        return response.text

    async def download_cover(self, url, event_id):
        if not safe_cover_url(url) or not self.robots.can_fetch(USER_AGENT, url):
            raise RuntimeError('Cover image is outside Knowafest storage or disallowed by robots.txt.')
        dest_dir = Path(__file__).resolve().parent.parent / 'frontend' / 'public' / 'covers'
        dest_dir.mkdir(parents=True, exist_ok=True)
        # Request the image only when the source asset is not already present.
        for ext in ('jpg','png','webp','gif'):
            existing = dest_dir / f'{event_id}.{ext}'
            if existing.is_file() and existing.stat().st_size:
                return f'/covers/{existing.name}'
        loop = asyncio.get_running_loop()
        await asyncio.sleep(max(0, self.delay - (loop.time() - self.last_request)))
        self.last_request = loop.time()
        async with self.client.stream('GET', url) as response:
            response.raise_for_status()
            mime = response.headers.get('content-type','').split(';',1)[0].lower()
            ext = {'image/jpeg':'jpg','image/png':'png','image/webp':'webp','image/gif':'gif'}.get(mime)
            if not ext: raise ValueError('Knowafest cover did not return a supported image.')
            limit = 8 * 1024 * 1024
            content_length = response.headers.get('content-length')
            if content_length and int(content_length) > limit: raise ValueError('Knowafest cover image is larger than 8 MB.')
            chunks = bytearray()
            async for chunk in response.aiter_bytes():
                chunks.extend(chunk)
                if len(chunks) > limit: raise ValueError('Knowafest cover image is larger than 8 MB.')
        data = bytes(chunks)
        signatures = {'jpg': data.startswith(b'\xff\xd8\xff'), 'png': data.startswith(b'\x89PNG\r\n\x1a\n'),
                      'webp': len(data) >= 12 and data[:4] == b'RIFF' and data[8:12] == b'WEBP',
                      'gif': data.startswith((b'GIF87a',b'GIF89a'))}
        if not signatures[ext]: raise ValueError('Knowafest cover bytes did not match its image type.')
        path = dest_dir / f'{event_id}.{ext}'
        path.write_bytes(data)
        return f'/covers/{path.name}'

    async def get_redirect(self, url):
        if not safe_source(url) or not self.robots.can_fetch(USER_AGENT, url):
            raise RuntimeError('Source redirect is not allowed.')
        await asyncio.sleep(self.delay)
        self.last_request = asyncio.get_running_loop().time()
        response = await self.client.get(url)
        response.raise_for_status()
        if response.is_redirect: raise RuntimeError('Too many source redirects.')
        return response.text
