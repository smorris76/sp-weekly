"""Deterministic email HTML and plain text. Source/model strings are always escaped."""
import math
import re
from copy import deepcopy
from datetime import datetime
from html import escape
from html.parser import HTMLParser

from .packet import release_fields
from .parsing import digest, instant
from .sourcecheck import public_url
from .sources import FEEDS, SourceError
from .weekly import CENTRAL

FONT = "'Myriad Pro','Helvetica Neue',Roboto,Arial,sans-serif"
P = 'margin:0 0 12px;'
SMALL = P + 'font-size:14px;color:#556979;line-height:1.45'
CELL = 'padding:9px 8px;border-bottom:1px solid #dae1e6;overflow-wrap:anywhere;word-break:break-word;'
DISCLAIMER = ('Prepared with AI from public sources. Arista Networks did not produce or endorse this briefing. '
              'SE perspectives are editorial analysis. Check official advisories before making operational decisions.')


def h(value):
    return escape(str(value), quote=True)


def link(url, title):
    public_url(url)
    return '<a style="color:#146095;text-decoration:underline;overflow-wrap:anywhere;word-break:break-word" href="' + h(url) + '">' + h(title) + '</a>'


def para(value, style=P):
    return '<p style="' + style + '">' + h(value) + '</p>' if value else ''


def perspective(value):
    value = re.sub(r'(?i)^SE perspective\s*:?\s*', '', value)
    return ('<p style="' + P + 'border-left:3px solid #d47122;padding:2px 0 2px 13px;font-size:15px;color:#485762">'
            '<b style="color:#16325B">SE perspective</b> &nbsp;' + h(value) + '</p>') if value else ''


def table(headers, rows):
    result = '<table width="100%" cellpadding="0" cellspacing="0" style="border-collapse:collapse;table-layout:fixed;font:15px/1.42 ' + FONT + ';margin:10px 0 20px"><thead><tr>'
    widths = [20, 80] if len(headers) == 2 else [30, 17, 17, 36]
    result += ''.join('<th align="left" style="' + CELL + 'width:' + str(widths[n]) + '%;background:#16325B;color:white">' + h(c) + '</th>' for n, c in enumerate(headers))
    result += '</tr></thead><tbody>'
    for index, (item_id, cells) in enumerate(rows):
        attr = ' data-item-id="' + h(item_id) + '"' if item_id else ''
        result += '<tr' + attr + '>'
        result += ''.join('<td align="left" valign="top" style="' + CELL + 'background:' + ('#f3f6f9' if index % 2 == 0 else 'white') + ';color:#414950">' + c + '</td>' for c in cells)
        result += '</tr>'
    return result + '</tbody></table>'


def date_label(value):
    return datetime.fromisoformat(value).astimezone(CENTRAL).strftime('%b %d, %Y').replace(' 0', ' ')


def short_id(item):
    for prefix, label in (('security-advisory-', 'SA-'), ('field-notice-', 'FN-')):
        if item['id'].startswith(prefix):
            return item['id'].replace(prefix, label)
    return item['title']


def change_text(value):
    # Dates, version and retrospective status already have deterministic labels.
    return re.sub(r'(?i)^Retrospective,\s+[A-Za-z]+\s+\d{1,2},\s+version\s+[\d.]+:\s*', '', value)


def html_body(edition, minutes):
    packet = edition['packet']
    mandatory = {i['id']: i for i in packet['mandatory']}
    summaries = {i['id']: i for i in edition['mandatory']}
    sources = {i['id']: i for i in edition['sources']}
    refs = {key: (i['url'], short_id(i)) for key, i in mandatory.items()}
    for story in edition['stories']:
        refs[story['id']] = (sources[story['source_ids'][0]]['url'], story['title'])
    parts = []
    count = 0

    def section(title, content):
        nonlocal count
        if not content:
            return
        count += 1
        parts.append('<h2 style="margin:34px 0 18px;padding-top:13px;border-top:2px solid #4473a9;color:#16325B;font-size:24px;line-height:1.2;font-weight:500"><span style="color:#4473a9;font-size:17px">' + f'{count:02}' + '</span> &nbsp;' + h(title) + '</h2>' + content)

    def stories(area):
        result = ''
        for story in edition['stories']:
            if story['section'] != area:
                continue
            result += '<h3 style="margin:21px 0 6px;color:#16325B;font-size:18px">' + h(story['title']) + '</h3>'
            result += para(story['summary']) + perspective(story['perspective'])
            citations = [sources[k] for k in story['source_ids']]
            result += '<p style="' + SMALL + '">' + ' · '.join(link(s['url'], s['title']) + ' (' + h(s['published_at']) + ')' for s in citations) + '</p>'
        return result

    brief = '<h2 style="color:#16325B;margin:22px 0 12px;font-size:25px;font-weight:500">This Week in Brief</h2>'
    for bullet in edition['brief']:
        if not bullet['reference_ids'] or any(key not in refs for key in bullet['reference_ids']):
            continue
        brief += '<p style="' + P + '"><span style="color:#d47122">●</span> &nbsp;' + h(bullet['text'])
        brief += ' ' + ' · '.join(link(*refs[k]) for k in bullet['reference_ids']) + '</p>'
    notices, admin, deferred = '', [], ''
    any_later = any(i['article_after_cutoff'] for i in mandatory.values())
    if any_later:
        notices += para('Article snapshots were retrieved after cutoff. Dated history rows are source-reported; no historical body diff or proof of unchanged remediation at cutoff is available.', SMALL)
    retrospective = sum(i['basis'] == 'retrospective_revision' for i in mandatory.values())
    if retrospective:
        notices += para(str(retrospective) + ' older advisories have in-window revision dates reviewed retrospectively. They remain separate from observed weekly revision counts and future carry-forward selection.', SMALL)
    def notice_order(item):
        severity = summaries.get(item['id'], {}).get('severity', '')
        return (0 if item['feed'] == 'security' else 1, 0 if 'critical' in severity.lower() else 1, item['id'])
    for item in sorted(packet['mandatory'], key=notice_order):
        if item['feed'] in ('releases', 'webinars'):
            continue
        summary = summaries[item['id']]
        changes = {c['key']: c for c in summary['changes']}
        if item['basis'] == 'retrospective_revision' and item['changes']:
            desc = '<br>'.join(h((c['date'] or 'Undated') + ' · v' + (c['version'] or '?') + ' · '
                                + ('Material: ' if changes[c['key']]['material'] else 'Administrative: ')
                                + change_text(changes[c['key']]['summary'])
                                + (' [cutoff timing uncertain]' if c.get('cutoff_uncertain') else '')) for c in item['changes'])
            admin.append((item['id'], [link(item['url'], short_id(item)), desc]))
            continue
        attr = ' data-item-id="' + h(item['id']) + '"'
        saved_notices, notices = notices, ''
        notices += '<div' + attr + '><h3 style="margin:21px 0 6px;color:#16325B;font-size:18px">' + link(item['url'], item['title']) + '</h3>'
        label = 'Late discovery' if item.get('late_discovered') else item['basis'].capitalize()
        severity = summary['severity'] if re.search(r'\b(critical|high|medium|low)\b', summary['severity'], re.I) else ''
        notices += para(label + ' · Posted ' + date_label(item['published_at']) + ' Central' + (' · ' + severity if severity else ''), SMALL)
        notices += para(summary['summary'])
        if summary['affected']:
            notices += para('Affected: ' + summary['affected'])
        if summary['remediation']:
            notices += para('Remediation: ' + summary['remediation'])
        for change in item['changes']:
            notices += para('Source revision ' + (change['version'] or '') + ' · ' + (change['date'] or 'Undated') + ': ' + change_text(changes[change['key']]['summary']) + (' [retrospective]' if change['retrospective'] else ''), SMALL)
        notices += perspective(summary['perspective'])
        if item['feed'] == 'field':
            notices += para('Public RSS excerpt only' + ('; truncated' if item['excerpt_truncated'] else '') + '. Full notice requires sign-in; platform and remediation coverage may be incomplete.', SMALL)
        if summary['fallback']:
            notices += para('Editorial research incomplete: source excerpt/history fallback.', SMALL)
        notices += '</div>'
        block, notices = notices, saved_notices
        if item['feed'] == 'security':
            notices += block
        else:
            deferred += block
    if admin:
        notices += '<h3 style="color:#16325B;font-size:18px">Source-reported revisions — retrospective review</h3>'
        notices += table(['Notice', 'Dated material and administrative changes'], admin)
    notices += deferred
    section('Arista advisories & notices', notices)
    product = ''
    releases = [release_fields(i) for i in packet['mandatory'] if i['feed'] == 'releases']
    if releases:
        product += table(['Product', 'Version', 'Posted (Central)', 'Notes'],
                         [(r['id'], [h(r['product']), h(r['version']), h(r['date']), link(r['url'], 'Release notes')]) for r in releases])
    for item in packet['mandatory']:
        if item['feed'] == 'webinars':
            product += '<div data-item-id="' + h(item['id']) + '"><h3>' + link(item['url'], item['title']) + '</h3>'
            product += para(summaries[item['id']]['summary']) + para('Posted ' + date_label(item['published_at']) + ' Central; event date only if confirmed.', SMALL) + '</div>'
    section('Arista product & engineering', product + stories('arista_product'))
    for area, title in (('industry', 'Service provider industry'), ('competition', 'Competitive intelligence'), ('automation', 'Network automation')):
        section(title, stories(area))
    rows = []
    for feed in packet['coverage']:
        def number(total, observed):
            return str(total) if total is not None else 'Unknown; observed ' + str(observed)
        revised = number(feed['revised_count'], feed['observed_revised']) if feed['revision_tracking'] else 'Not tracked'
        review = feed['feed_status'].upper() + ' feed · ' + str(feed['listed_count'] if feed['listed_count'] is not None else 'unknown') + ' listed'
        if feed['revision_tracking']:
            review += ' · ' + str(feed['article_ok']) + ' articles reviewed; ' + str(feed['article_gap_count']) + ' gaps'
        rows.append(('', [link(feed['url'], next(f.title for f in FEEDS if f.key == feed['key'])),
                          h(number(feed['new_count'], feed['observed_new'])), h(revised), h(review)]))
    coverage = para('Coverage is partial. Observed counts are lower bounds; unknown totals do not mean zero.' if packet['collection_gaps'] else 'Deterministic source coverage is shown below.', SMALL)
    coverage += table(['Feed', 'New', 'Revised', 'Review'], rows)
    gap_groups = {}
    for gap in packet['collection_gaps']:
        gap_groups.setdefault(gap['message'], []).append(gap['feed'] or 'collection')
    for message, feeds in gap_groups.items():
        coverage += para(', '.join(feeds) + ': ' + message, SMALL)
    for review in edition['reviews']:
        coverage += para(review['area'].replace('_', ' ').capitalize() + ' research — ' + review['status'] + ': ' + review['notes'], SMALL)
    if edition['validation']['dropped_stories']:
        coverage += para(str(len(edition['validation']['dropped_stories'])) + ' candidate stories omitted because independent source/date validation was incomplete; details in private validation JSON.', SMALL)
    if edition['validation']['errors']:
        coverage += para('Research validation limitations: ' + '; '.join(edition['validation']['errors']), SMALL)
    section('Source coverage', coverage)
    day = datetime.fromisoformat(packet['cutoff_local']).strftime('%B %d, %Y').replace(' 0', ' ')
    interval = 'Coverage from ' + date_label(packet['start_utc']) + ' to ' + date_label(packet['cutoff_utc']) + ', at 4 AM Central'
    return ('<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            '<title>SP Weekly Intelligence | ' + h(day) + '</title><style>@media(max-width:560px){.pad{padding-left:18px!important;padding-right:18px!important}.outer{padding:0!important}h1{font-size:30px!important}td,th{font-size:14px!important;padding-left:5px!important;padding-right:5px!important}.body{font-size:16px!important}h2{font-size:22px!important}}@media print{body,.outer{background:white!important}h2,h3,tr{break-inside:avoid}}</style></head>'
            '<body style="margin:0;background:#edf1f4"><table role="presentation" width="100%" cellpadding="0" cellspacing="0"><tr><td class="outer" align="center" style="padding:24px 0">'
            '<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="max-width:680px;background:white;font-family:' + FONT + '"><tr><td class="pad" style="background:#16325B;padding:26px 34px 24px;color:white;border-bottom:4px solid #d47122">'
            '<div style="font-size:12px;letter-spacing:1.5px;color:#d5e6f5;font-weight:bold">INDEPENDENT BRIEFING / PRIVATE PREVIEW</div>'
            '<h1 style="margin:14px 0 7px;font:300 38px/1.12 ' + FONT + ';letter-spacing:-.65px">SP Weekly Intelligence</h1>'
            '<div style="font-size:15px;line-height:1.45;color:#e2edf8">' + h(day) + ' · ' + str(minutes) + ' min read</div></td></tr>'
            '<tr><td class="pad body" align="left" style="padding:20px 34px 12px;font:16px/1.5 ' + FONT + ';color:#38434c">'
            + para('For service provider SEs · Independent of Arista Networks', SMALL) + para(interval, SMALL)
            + brief + ''.join(parts) + '</td></tr><tr><td class="pad" style="padding:20px 34px;background:#e1e9f0;color:#405366;font:14px/1.5 ' + FONT + '"><b>SP Weekly Intelligence · Independent private preview</b><br>'
            + h(DISCLAIMER) + '</td></tr></table></td></tr></table></body></html>')


class Document(HTMLParser):
    def __init__(self, links=False):
        super().__init__(convert_charrefs=True)
        self.hidden = 0
        self.parts = []
        self.ids = []
        self.urls = []
        self.links = links
        self.anchor = None

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag in ('head', 'script', 'style'):
            self.hidden += 1
        if self.hidden:
            return
        if 'data-item-id' in attrs:
            self.ids.append(attrs['data-item-id'])
        if tag == 'a':
            self.anchor = attrs.get('href')
            if self.anchor:
                public_url(self.anchor)
                self.urls.append(self.anchor)
        if tag in ('p', 'div', 'h1', 'h2', 'h3', 'tr', 'br'):
            self.parts.append('\n')
        if tag in ('th', 'td'):
            self.parts.append(' | ')

    def handle_endtag(self, tag):
        if tag in ('head', 'script', 'style'):
            self.hidden -= 1
            return
        if self.hidden:
            return
        if tag == 'a' and self.anchor:
            if self.links:
                self.parts.append(' [' + self.anchor + ']')
            self.anchor = None
        if tag in ('p', 'div', 'h1', 'h2', 'h3', 'tr'):
            self.parts.append('\n')

    def handle_data(self, data):
        if not self.hidden:
            self.parts.append(data)

    def plain(self):
        return '\n\n'.join(' '.join(line.split()).strip(' |') for line in ''.join(self.parts).splitlines() if line.strip(' |\n')) + '\n'


def word_count(html):
    doc = Document()
    doc.feed(html)
    return len(re.findall(r"\b[\w]+(?:[’'-][\w]+)*\b", doc.plain()))


def render(edition):
    edition = deepcopy(edition)
    start, cutoff = edition['packet']['start_utc'], edition['packet']['cutoff_utc']
    if instant(start) != start or instant(cutoff) != cutoff or start >= cutoff:
        raise SourceError('invalid deterministic reporting interval')
    for item in edition['packet']['mandatory']:
        if instant(item['published_at']) >= cutoff:
            raise SourceError('mandatory publication falls at/after reporting cutoff')
    budget_omissions = []
    html = html_body(edition, 1)
    if word_count(html) > 2000:
        for story in edition['stories']:
            words = story['summary'].split()
            if len(words) > 60:
                story['summary'] = ' '.join(words[:60]) + '…'
            story['perspective'] = ''
        html = html_body(edition, 1)
    while word_count(html) > 2000 and edition['stories']:
        removed = edition['stories'].pop()
        budget_omissions.append(removed['id'])
        html = html_body(edition, 1)
    words = word_count(html)
    if words > 3000:
        raise SourceError('mandatory edition exceeds 15-minute hard reading ceiling; private draft retained')
    html = html_body(edition, max(1, math.ceil(words / 200)))
    doc = Document(links=True)
    doc.feed(html)
    expected = {i['id'] for i in edition['packet']['mandatory']}
    if set(doc.ids) != expected or len(doc.ids) != len(expected):
        raise SourceError('rendered mandatory item coverage/uniqueness validation failed')
    warnings = []
    if word_count(html) < 1000:
        warnings.append('Below 5-minute target; no filler added.')
    if word_count(html) > 2000:
        warnings.append('Above 10-minute target; mandatory coverage preserved within hard ceiling.')
    report = dict(visible_words=word_count(html), reading_minutes=math.ceil(word_count(html) / 200),
                  mandatory_expected=len(expected), mandatory_rendered=len(doc.ids),
                  outbound_links=len(doc.urls), budget_omissions=budget_omissions, warnings=warnings,
                  cutoff_utc=edition['packet']['cutoff_utc'], html_sha256=digest(html),
                  validation=edition['validation'])
    return html, doc.plain(), report, edition
