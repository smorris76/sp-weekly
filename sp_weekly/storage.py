import contextlib
import fcntl
import json
import os
import sqlite3
from pathlib import Path

from .parsing import digest
from .sources import SourceError

SCHEMA = '''
PRAGMA foreign_keys=ON;
CREATE TABLE IF NOT EXISTS runs (
 id INTEGER PRIMARY KEY, started_at TEXT NOT NULL, completed_at TEXT);
CREATE TABLE IF NOT EXISTS feed_fetches (
 id INTEGER PRIMARY KEY, run_id INTEGER NOT NULL REFERENCES runs(id), feed TEXT NOT NULL,
 attempted_at TEXT NOT NULL, status TEXT NOT NULL, http_status INTEGER, final_url TEXT,
 item_count INTEGER, error TEXT);
CREATE TABLE IF NOT EXISTS items (
 id INTEGER PRIMARY KEY, feed TEXT NOT NULL, stable_id TEXT NOT NULL, title TEXT NOT NULL,
 url TEXT NOT NULL, guid TEXT NOT NULL, published_at TEXT NOT NULL,
 first_seen TEXT NOT NULL, last_seen TEXT NOT NULL, bootstrap INTEGER NOT NULL,
 UNIQUE(feed, stable_id));
CREATE TABLE IF NOT EXISTS memberships (
 fetch_id INTEGER NOT NULL REFERENCES feed_fetches(id), item_id INTEGER NOT NULL REFERENCES items(id),
 PRIMARY KEY(fetch_id,item_id));
CREATE TABLE IF NOT EXISTS observations (
 id INTEGER PRIMARY KEY, item_id INTEGER NOT NULL REFERENCES items(id), kind TEXT NOT NULL,
 fingerprint TEXT NOT NULL, payload TEXT NOT NULL, first_seen TEXT NOT NULL, last_seen TEXT NOT NULL,
 UNIQUE(item_id,kind,fingerprint));
CREATE TABLE IF NOT EXISTS item_heads (
 item_id INTEGER NOT NULL REFERENCES items(id), kind TEXT NOT NULL,
 observation_id INTEGER NOT NULL REFERENCES observations(id), PRIMARY KEY(item_id,kind));
CREATE TABLE IF NOT EXISTS article_fetches (
 id INTEGER PRIMARY KEY, run_id INTEGER NOT NULL REFERENCES runs(id),
 item_id INTEGER NOT NULL REFERENCES items(id), attempted_at TEXT NOT NULL,
 status TEXT NOT NULL, http_status INTEGER, final_url TEXT, error TEXT,
 observation_id INTEGER REFERENCES observations(id));
CREATE TABLE IF NOT EXISTS revisions (
 id INTEGER PRIMARY KEY, item_id INTEGER NOT NULL REFERENCES items(id), event_key TEXT NOT NULL,
 kind TEXT NOT NULL, revision_date TEXT, version TEXT, description TEXT NOT NULL,
 initial INTEGER NOT NULL DEFAULT 0, baseline INTEGER NOT NULL, first_seen TEXT NOT NULL,
 before_hash TEXT, after_hash TEXT NOT NULL, UNIQUE(item_id,event_key));
CREATE UNIQUE INDEX IF NOT EXISTS article_row_identity
 ON revisions(item_id,version,revision_date,description) WHERE kind='article_row';
CREATE TABLE IF NOT EXISTS issues (
 cutoff TEXT PRIMARY KEY, created_at TEXT NOT NULL, evidence TEXT NOT NULL);
'''


def private_path(path):
    path = Path(path).expanduser().resolve()
    if 'public_html' in path.parts:
        raise SourceError('private state/output cannot be under public_html')
    return path


def connect(path):
    path = private_path(path)
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    db = sqlite3.connect(path, timeout=10)
    os.chmod(path, 0o600)
    db.row_factory = sqlite3.Row
    db.executescript(SCHEMA)
    return db


@contextlib.contextmanager
def exclusive(path):
    path = private_path(path)
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with path.open('a') as lock:
        os.chmod(path, 0o600)
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise SourceError('another collection/evidence process holds the lock') from None
        try:
            yield
        finally:
            fcntl.flock(lock, fcntl.LOCK_UN)


def observe(db, item_id, kind, payload, now):
    fingerprint = digest(payload)
    db.execute('''INSERT INTO observations(item_id,kind,fingerprint,payload,first_seen,last_seen)
                  VALUES (?,?,?,?,?,?) ON CONFLICT(item_id,kind,fingerprint)
                  DO UPDATE SET last_seen=excluded.last_seen''',
               (item_id, kind, fingerprint, json.dumps(payload, ensure_ascii=False), now, now))
    current = db.execute('SELECT * FROM observations WHERE item_id=? AND kind=? AND fingerprint=?',
                         (item_id, kind, fingerprint)).fetchone()
    db.execute('''INSERT INTO item_heads VALUES (?,?,?) ON CONFLICT(item_id,kind)
                  DO UPDATE SET observation_id=excluded.observation_id''', (item_id, kind, current['id']))
    return current


def latest_observation(db, item_id, kind):
    current = db.execute('''SELECT o.* FROM item_heads h JOIN observations o ON o.id=h.observation_id
                            WHERE h.item_id=? AND h.kind=?''', (item_id, kind)).fetchone()
    if current:
        return current
    # Compatibility with evidence collected before explicit current-version heads.
    return db.execute('''SELECT * FROM observations WHERE item_id=? AND kind=?
                         ORDER BY last_seen DESC,id DESC LIMIT 1''', (item_id, kind)).fetchone()


def revision(db, item_id, kind, payload, now, baseline, before_hash, after_hash):
    key = digest([kind, payload])
    db.execute('''INSERT OR IGNORE INTO revisions
      (item_id,event_key,kind,revision_date,version,description,initial,baseline,first_seen,before_hash,after_hash)
      VALUES (?,?,?,?,?,?,?,?,?,?,?)''',
      (item_id, key, kind, payload.get('date'), payload.get('version'), payload['changes'],
       payload.get('initial', False), baseline, now, before_hash, after_hash))


def import_items(db, fetch_id, feed, items, now, bootstrap):
    result = []
    for item in items:
        old = db.execute('SELECT id FROM items WHERE feed=? AND stable_id=?',
                         (feed.key, item['stable_id'])).fetchone()
        previous = latest_observation(db, old['id'], 'feed') if old else None
        db.execute('''INSERT INTO items
            (feed,stable_id,title,url,guid,published_at,first_seen,last_seen,bootstrap)
            VALUES (?,?,?,?,?,?,?,?,?) ON CONFLICT(feed,stable_id) DO UPDATE SET
            title=excluded.title,url=excluded.url,guid=excluded.guid,
            published_at=excluded.published_at,last_seen=excluded.last_seen''',
            (feed.key, item['stable_id'], item['title'], item['url'], item['guid'],
             item['published_at'], now, now, bootstrap))
        item_id = db.execute('SELECT id FROM items WHERE feed=? AND stable_id=?',
                             (feed.key, item['stable_id'])).fetchone()['id']
        db.execute('INSERT INTO memberships VALUES (?,?)', (fetch_id, item_id))
        current = observe(db, item_id, 'feed', item, now)
        if previous and feed.articles:
            before = json.loads(previous['payload'])
            if any(before[k] != item[k] for k in ('excerpt', 'title', 'published_at')):
                revision(db, item_id, 'feed_change', dict(changes='Public feed text or publication timestamp changed; review article evidence.',
                         observed_at=now,
                         before={k: before[k] for k in ('excerpt', 'title', 'published_at')},
                         after={k: item[k] for k in ('excerpt', 'title', 'published_at')}),
                         now, False, previous['fingerprint'], current['fingerprint'])
        result.append((item_id, item))
    return result


def import_article(db, item_id, payload, now):
    previous = latest_observation(db, item_id, 'article')
    current = observe(db, item_id, 'article', payload, now)
    new_rows = False
    for row in payload['revisions']:
        if not db.execute('''SELECT 1 FROM revisions WHERE item_id=? AND kind='article_row'
                              AND version=? AND revision_date=? AND description=?''',
                          (item_id, row['version'], row['date'], row['changes'])).fetchone():
            new_rows = True
        revision(db, item_id, 'article_row', row, now, previous is None,
                 previous['fingerprint'] if previous else None, current['fingerprint'])
    before = json.loads(previous['payload']) if previous else None
    changed = before and any(before[k] != payload[k] for k in ('text', 'links'))
    if changed and not new_rows:
        # The observed before/after texts are available; never invent a historic diff.
        revision(db, item_id, 'article_content_change',
                 dict(changes='Substantive public article text/links changed between observations; no new dated revision row.',
                      before=previous['fingerprint'], after=current['fingerprint'], observed_at=now),
                 now, False, previous['fingerprint'], current['fingerprint'])
    return current['id']
