"""Independent public URL, retrieval and publication-date checks for research."""
import ipaddress
import json
import re
import socket
import urllib.error
import urllib.request
from datetime import date
from html.parser import HTMLParser
from urllib.parse import unquote, urlsplit

from .parsing import instant, text
from .sources import SourceError


def public_url(value, resolve=False):
    try:
        u = urlsplit(value)
        host = u.hostname or ''
        if (u.scheme != 'https' or not host or u.username or u.password or u.port not in (None, 443)
                or any(ord(c) <= 32 for c in unquote(value)) or '\\' in unquote(value)
                or '%' in u.netloc or host == 'localhost' or '.' not in host
                or host.endswith(('.local', '.localhost', '.internal'))):
            raise ValueError
        try:
            address = ipaddress.ip_address(host)
        except ValueError:
            address = None
        if address and not address.is_global:
            raise ValueError
        if resolve:
            addresses = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
            if not addresses or any(not ipaddress.ip_address(a[4][0]).is_global for a in addresses):
                raise ValueError
    except (ValueError, OSError):
        raise SourceError('URL is not a validated public HTTPS destination') from None
    return value


class PublicRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        public_url(newurl, resolve=True)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def fetch_public(url):
    public_url(url, resolve=True)
    request = urllib.request.Request(url, headers={'User-Agent': 'SP-Weekly-Intelligence/0.2 public-source-verification'})
    try:
        with urllib.request.build_opener(PublicRedirect()).open(request, timeout=20) as r:
            public_url(r.url, resolve=True)
            if r.status != 200:
                raise SourceError('source returned non-200 status')
            raw = r.read(2 * 1024 * 1024 + 1)
            if len(raw) > 2 * 1024 * 1024:
                raise SourceError('source exceeds 2 MiB verification limit')
            if 'html' not in r.headers.get_content_type():
                raise SourceError('source is not publicly verifiable HTML')
            return raw.decode(r.headers.get_content_charset() or 'utf-8', errors='replace'), r.url
    except (urllib.error.URLError, OSError):
        raise SourceError('public source fetch failed or timed out') from None


class Dates(HTMLParser):
    def __init__(self):
        super().__init__()
        self.published = []
        self.times = []
        self.script = None
        self.ld = []

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == 'meta':
            name = attrs.get('property', attrs.get('name', attrs.get('itemprop', ''))).lower()
            if name in ('article:published_time', 'datepublished', 'pubdate', 'publication_date',
                        'publishdate', 'date', 'dc.date.issued', 'parsely-pub-date'):
                self.published.append(attrs.get('content', ''))
        if tag in ('time', 'relative-time') and attrs.get('datetime'):
            self.times.append(attrs['datetime'])
        if tag == 'script' and attrs.get('type') == 'application/ld+json':
            self.script = []

    def handle_data(self, data):
        if self.script is not None:
            self.script.append(data)

    def handle_endtag(self, tag):
        if tag == 'script' and self.script is not None:
            try:
                self.ld.append(json.loads(''.join(self.script)))
            except ValueError:
                pass
            self.script = None


def schema_dates(value):
    if isinstance(value, list):
        return [d for item in value for d in schema_dates(item)]
    if isinstance(value, dict):
        result = []
        if value.get('datePublished') and any(t in str(value.get('@type', '')) for t in ('Article', 'BlogPosting', 'News')):
            result.append(str(value['datePublished']))
        for key in ('@graph', 'mainEntity'):
            if key in value:
                result.extend(schema_dates(value[key]))
        return result
    return []


def verify_source(source, start, cutoff, fetch=fetch_public):
    public_url(source['url'])
    claim = source['published_at']
    if source['date_precision'] == 'day':
        try:
            date.fromisoformat(claim)
        except ValueError:
            raise SourceError('source publication date is not YYYY-MM-DD') from None
        if not start[:10] <= claim < cutoff[:10]:
            raise SourceError('date-only source outside interval or ambiguous cutoff day')
    else:
        claim = instant(claim)
        if not start <= claim < cutoff:
            raise SourceError('source publication instant outside reporting interval')
    html, final_url = fetch(source['url'])
    public_url(final_url)
    if re.search(r'Client Challenge|/_fs-ch-|cf-chl-|Just a moment', html, re.I):
        raise SourceError('public source returned a challenge')
    parser = Dates()
    parser.feed(html)
    found = parser.published + schema_dates(parser.ld)
    basis = 'publication metadata'
    if not found:
        found = parser.times
        basis = 'page time element; editorial review needed'
    matched = []
    for value in found:
        try:
            normalized = instant(value)
        except SourceError:
            try:
                normalized = date.fromisoformat(value).isoformat()
            except ValueError:
                continue
        if source['date_precision'] == 'day' and normalized[:10] == claim:
            matched.append(normalized)
        elif source['date_precision'] == 'instant' and normalized == claim:
            matched.append(normalized)
    # Some official press pages have only a visible dateline. This is weaker than
    # publication metadata and remains an explicit limitation in the report.
    if not found and source['date_precision'] == 'day':
        d = date.fromisoformat(claim)
        forms = (d.strftime('%B ') + str(d.day) + ', ' + str(d.year),
                 d.strftime('%b ') + str(d.day) + ', ' + str(d.year), claim)
        if any(s.lower() in text(html).lower() for s in forms):
            matched = [claim]
            basis = 'visible date only; placement/meaning requires editorial review'
    if not matched:
        raise SourceError('claimed publication date not independently supported by fetched page')
    for value in matched:
        if 'T' in value and not start <= value < cutoff:
            raise SourceError('page publication timestamp is outside the reporting interval')
    return dict(id=source['id'], url=source['url'], final_url=final_url,
                claimed_date=claim, verified_dates=matched, date_basis=basis,
                status='verified', boundary_uncertain=claim[:10] == start[:10] and source['date_precision'] == 'day')
