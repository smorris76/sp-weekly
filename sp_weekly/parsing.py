"""Parse untrusted public source data. Nothing here executes source instructions."""
import hashlib
import json
import re
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser

from .sources import SourceError, item_url, official_url

UTC = timezone.utc


def stamp(dt):
    return dt.astimezone(UTC).isoformat(timespec='seconds')


def instant(value):
    value = value.strip()
    try:
        dt = datetime.fromisoformat(value.replace('Z', '+00:00'))
    except ValueError:
        try:
            dt = datetime.strptime(value, '%Y-%m-%d %H:%M:%S %z')
        except ValueError:
            try:
                dt = parsedate_to_datetime(value)
            except (TypeError, ValueError, OverflowError):
                raise SourceError('invalid publication timestamp') from None
    if dt.tzinfo is None:
        raise SourceError('publication timestamp has no timezone')
    return stamp(dt)


def day(value):
    value = ' '.join(value.strip().replace(',', '').split())
    for fmt in ('%B %d %Y', '%b %d %Y', '%Y-%m-%d', '%d %B %Y', '%d %b %Y',
                '%m/%d/%Y', '%d-%b-%Y'):
        try:
            return datetime.strptime(value, fmt).date().isoformat()
        except ValueError:
            pass
    raise SourceError('unrecognized article revision date')


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


class Text(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []
        self.hidden = 0

    def handle_starttag(self, tag, attrs):
        if tag in ('script', 'style'):
            self.hidden += 1
        if tag in ('p', 'div', 'br', 'tr', 'li', 'td', 'th'):
            self.parts.append(' ')

    def handle_endtag(self, tag):
        if tag in ('script', 'style') and self.hidden:
            self.hidden -= 1
        self.parts.append(' ')

    def handle_data(self, data):
        if not self.hidden:
            self.parts.append(data)


def text(value):
    p = Text()
    p.feed(value)
    return ' '.join(''.join(p.parts).split())


def parse_feed(raw, feed):
    declarations = raw.replace(b'\x00', b'').upper()
    if b'<!DOCTYPE' in declarations or b'<!ENTITY' in declarations:
        raise SourceError('unexpected HTML/DTD in feed')
    try:
        root = ET.fromstring(raw)  # bytes: XML declaration controls encoding
    except ET.ParseError:
        raise SourceError('invalid XML or HTML challenge') from None
    channel = root.find('channel')
    if root.tag != 'rss' or channel is None:
        raise SourceError('not a real RSS channel (possible challenge/login)')
    if channel.findtext('title', '').strip() != 'Arista Networks :: ' + feed.title:
        raise SourceError('unexpected feed channel title')
    official_url(channel.findtext('link', ''))
    nodes = channel.findall('item')
    if not nodes:
        raise SourceError('suspicious empty feed')
    items = []
    seen = set()
    for node in nodes:
        title = text(node.findtext('title', ''))
        url = item_url(node.findtext('link', ''), feed)
        guid = node.findtext('guid', '').strip() or url
        notice = re.search(r'(security-advisory|field-notice)-(\d+)$', url)
        stable_id = notice.group(0) if notice else url.split('?', 1)[0]
        if not title or stable_id in seen:
            raise SourceError('missing title or duplicate item identity')
        seen.add(stable_id)
        excerpt = text(node.findtext('description', ''))
        items.append(dict(stable_id=stable_id, guid=guid, title=title, url=url,
                          published_at=instant(node.findtext('pubDate', '')),
                          excerpt=excerpt, excerpt_truncated=bool(re.search(r'(\.\.\.|…)$', excerpt))))
    return items


class Article(HTMLParser):
    """Extract only Joomla item-page/main article, excluding navigation/metadata."""
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.stack = []
        self.depth = None
        self.parts = []
        self.rows = []
        self.row = None
        self.cell = None
        self.hidden = 0
        self.found = False
        self.password = False
        self.links = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == 'input' and attrs.get('type') == 'password':
            self.password = True
        void = tag in ('br', 'hr', 'img', 'input', 'meta', 'link', 'source', 'wbr', 'area', 'base', 'embed')
        if not void:
            self.stack.append(tag)
        if self.depth is None and ('item-page' in attrs.get('class', '').split() or tag == 'article'):
            self.depth = len(self.stack)
            self.found = True
        if self.depth is None:
            return
        if tag in ('script', 'style', 'nav', 'header', 'footer') or attrs.get('class') in ('page-header', 'article-info'):
            self.hidden = self.hidden or len(self.stack)
        if self.hidden:
            return
        if tag in ('p', 'div', 'br', 'tr', 'li', 'td', 'th', 'h1', 'h2', 'h3', 'h4'):
            self.parts.append('\n')
        if tag == 'a':
            href = attrs.get('href', '')
            # Include meaningful link changes in the fingerprint; drop fragments/tracking.
            if href.startswith(('/', 'https://')):
                self.links.append(href.split('#', 1)[0].split('?', 1)[0])
        if tag == 'tr':
            self.row = []
        if tag in ('td', 'th') and self.row is not None:
            self.cell = []

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)

    def handle_endtag(self, tag):
        if self.depth is not None and not self.hidden:
            self.parts.append('\n' if tag in ('p', 'div', 'tr', 'li', 'h2', 'h3') else ' ')
            if tag in ('td', 'th') and self.cell is not None:
                self.row.append(' '.join(''.join(self.cell).split()))
                self.cell = None
            if tag == 'tr' and self.row is not None:
                self.rows.append(self.row)
                self.row = None
        if tag in self.stack:
            idx = len(self.stack) - 1 - self.stack[::-1].index(tag)
            if self.hidden and idx + 1 <= self.hidden:
                self.hidden = 0
            if self.depth is not None and idx + 1 <= self.depth:
                self.depth = None
            del self.stack[idx:]

    def handle_data(self, data):
        if self.depth is not None and not self.hidden:
            self.parts.append(data)
            if self.cell is not None:
                self.cell.append(data)


def parse_article(raw, charset='utf-8', final_url=''):
    try:
        html = raw.decode(charset, errors='strict')
    except (UnicodeError, LookupError):
        raise SourceError('article encoding could not be decoded') from None
    if re.search(r'Client Challenge|/_fs-ch-|Just a moment|cf-chl-', html, re.I):
        raise SourceError('HTTP 200 JavaScript challenge; full article unavailable')
    p = Article()
    p.feed(html)
    if p.password or '/login' in final_url:
        raise SourceError('sign-in required; public excerpt retained')
    content = '\n'.join(' '.join(line.split()) for line in ''.join(p.parts).splitlines() if line.strip())
    if not p.found or len(content) < 100:
        raise SourceError('no substantive public article; possible login or changed markup')
    rows = []
    in_history = False
    for row in p.rows:
        if len(row) >= 3 and row[0].lower() in ('revision', 'version') and row[1].lower() == 'date':
            in_history = True
            continue
        if in_history and len(row) >= 3 and re.fullmatch(r'\d+(?:\.\d+)*', row[0]):
            revision_date = day(row[1])
            initial = row[0] in ('1', '1.0') or bool(re.search(r'\binitial\b', row[2], re.I))
            rows.append(dict(version=row[0], date=revision_date, changes=row[2], initial=initial))
        elif in_history:
            in_history = False
    publication = re.search(r'\bDate:\s*([A-Za-z]+\s+\d{1,2},?\s+\d{4})', content)
    article_date = day(publication[1]) if publication else None
    payload = dict(text=content, links=sorted(set(p.links)), revisions=rows,
                   publication_date=article_date)
    return payload
