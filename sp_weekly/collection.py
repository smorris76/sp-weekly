import http.client
import socket
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from datetime import datetime, timezone

from .parsing import parse_article, parse_feed, stamp
from .sources import FEEDS, SourceError, item_url, official_url
from .storage import import_article, import_items

MAX_BYTES = 4 * 1024 * 1024


@dataclass
class Response:
    body: bytes
    url: str
    status: int = 200
    charset: str = 'utf-8'


class FetchError(SourceError):
    def __init__(self, message, status=None):
        super().__init__(message)
        self.status = status


class PublicRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        official_url(newurl)  # Check before following, not just after retrieval.
        return super().redirect_request(req, fp, code, msg, headers, newurl)


class Fetcher:
    def __init__(self, timeout=20, attempts=3, pause=0.25):
        self.timeout, self.attempts, self.pause = timeout, attempts, pause
        self.opener = urllib.request.build_opener(PublicRedirect())
        self.last = 0.0

    def __call__(self, url):
        official_url(url)
        for attempt in range(self.attempts):
            time.sleep(max(0, self.pause - (time.monotonic() - self.last)))
            self.last = time.monotonic()
            try:
                request = urllib.request.Request(url, headers={
                    'User-Agent': 'SP-Weekly-Intelligence/0.1 (public feed collection)',
                    'Accept': 'application/xml,text/xml,text/html;q=0.9',
                })
                with self.opener.open(request, timeout=self.timeout) as r:
                    official_url(r.url)
                    raw = r.read(MAX_BYTES + 1)
                    if len(raw) > MAX_BYTES:
                        raise FetchError('response exceeds 4 MiB limit', r.status)
                    # A bounded read can return short on EOF without raising IncompleteRead.
                    remaining = getattr(r, 'length', None)
                    if isinstance(remaining, int) and remaining > 0:
                        raise http.client.IncompleteRead(raw, remaining)
                    return Response(raw, r.url, r.status, r.headers.get_content_charset() or 'utf-8')
            except urllib.error.HTTPError as e:
                error = FetchError('HTTP ' + str(e.code), e.code)
                e.close()
                if e.code not in (429, 500, 502, 503, 504):
                    raise error from None
            except http.client.HTTPException:
                error = FetchError('incomplete or invalid HTTP response')
            except (urllib.error.URLError, TimeoutError, socket.timeout, OSError):
                error = FetchError('network failure or timeout')
            if attempt + 1 < self.attempts:
                time.sleep(2 ** attempt)  # bounded polite retry; no challenge bypass
        raise error


def utc_now():
    return stamp(datetime.now(timezone.utc))


def collect(db, fetch=None, clock=utc_now):
    fetch = fetch or Fetcher()
    with db:
        run_id = db.execute('INSERT INTO runs(started_at) VALUES (?)', (clock(),)).lastrowid
    summary = []
    for feed in FEEDS:
        now, response = clock(), None
        try:
            response = fetch(feed.url)
            if response.status != 200:
                raise FetchError('unexpected HTTP status', response.status)
            if official_url(response.url) != feed.url:
                raise SourceError('feed redirected away from canonical endpoint')
            items = parse_feed(response.body, feed)
            with db:
                bootstrap = not db.execute("SELECT 1 FROM feed_fetches WHERE feed=? AND status='ok'", (feed.key,)).fetchone()
                fetch_id = db.execute('''INSERT INTO feed_fetches
                    (run_id,feed,attempted_at,status,http_status,final_url,item_count)
                    VALUES (?,?,?,'ok',?,?,?)''',
                    (run_id, feed.key, now, response.status, response.url, len(items))).lastrowid
                imported = import_items(db, fetch_id, feed, items, now, bootstrap)
        except SourceError as e:
            with db:
                db.execute('''INSERT INTO feed_fetches
                    (run_id,feed,attempted_at,status,http_status,final_url,error)
                    VALUES (?,?,?,'gap',?,?,?)''', (run_id, feed.key, now,
                    response.status if response else getattr(e, 'status', None),
                    official_url(response.url) if response and _safe(response.url) else None, str(e)))
            summary.append(dict(feed=feed.key, status='gap', items=None, error=str(e)))
            continue
        failures = 0
        if feed.articles:
            for item_id, item in imported:
                at, article = clock(), None
                try:
                    article = fetch(item['url'])
                    if article.status != 200:
                        raise FetchError('unexpected article HTTP status', article.status)
                    if '/login' in article.url:
                        raise SourceError('sign-in required; public excerpt retained')
                    item_url(article.url, feed)
                    payload = parse_article(article.body, article.charset, article.url)
                    if feed.key == 'security' and not payload['revisions']:
                        raise SourceError('security article revision history missing or unrecognized')
                    with db:
                        observation_id = import_article(db, item_id, payload, at)
                        db.execute('''INSERT INTO article_fetches
                            (run_id,item_id,attempted_at,status,http_status,final_url,observation_id)
                            VALUES (?,?,?,'ok',?,?,?)''',
                            (run_id, item_id, at, article.status, article.url, observation_id))
                except SourceError as e:
                    failures += 1
                    with db:
                        db.execute('''INSERT INTO article_fetches
                            (run_id,item_id,attempted_at,status,http_status,final_url,error)
                            VALUES (?,?,?,'gap',?,?,?)''',
                            (run_id, item_id, at, article.status if article else getattr(e, 'status', None),
                             article.url if article and _safe(article.url) else None, str(e)))
        summary.append(dict(feed=feed.key, status='partial' if failures else 'ok',
                            items=len(items), article_gaps=failures))
    with db:
        db.execute('UPDATE runs SET completed_at=? WHERE id=?', (clock(), run_id))
    return dict(run_id=run_id, feeds=summary,
                items=db.execute('SELECT count(*) FROM items').fetchone()[0],
                revisions=db.execute('SELECT count(*) FROM revisions').fetchone()[0])


def _safe(url):
    try:
        official_url(url)
        return True
    except SourceError:
        return False
