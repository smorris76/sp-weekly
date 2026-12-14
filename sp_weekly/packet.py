"""Minimize model context without changing Phase 1 selection or frozen issues."""
import re
from datetime import datetime
from .parsing import digest
from .weekly import CENTRAL


def change_key(row):
    return digest([row.get('kind'), row.get('version'), row.get('revision_date'),
                   row.get('description')])[:16]


def relevant_changes(rows, start, end):
    # Date-only boundary rows remain explicitly uncertain, not assigned instants.
    return [r for r in rows if not r.get('initial') and r.get('revision_date')
            and start[:10] <= r['revision_date'] <= end[:10]]


def compact_item(item, basis, rows):
    article = item.get('article_evidence', {})
    body = article.get('text', '')
    # Retrospective coverage is grounded in the supplied dated rows, not a
    # reconstructed old body. Contact/subscription boilerplate is irrelevant.
    if basis == 'retrospective_revision':
        body = ''
    elif item.get('article_evidence_after_cutoff') and any(
            r['date'] > item['_cutoff'][:10] for r in article.get('revisions', [])):
        body = ''  # Later dated revisions invalidate any assumption of a cutoff body.
    else:
        body = re.split(r'(?i)(?:How to Contact Arista|For more information.*contact|Receive notification for new)', body)[0]
    changes = [dict(key=change_key(r), date=r.get('revision_date'),
                    version=r.get('version'), description=r['description'],
                    cutoff_uncertain=bool(r.get('cutoff_uncertain') or r.get('revision_date') in
                                          (item.get('_start', '')[:10], item.get('_cutoff', '')[:10])),
                    observed_at=r.get('first_seen'), retrospective=r.get('first_seen', '') >= item.get('_cutoff', ''))
               for r in rows]
    return dict(id=item['id'], feed=item['feed'], basis=basis, title=item['title'],
                url=item['url'], published_at=item['published_at'], late_discovered=item.get('late_discovered', False),
                excerpt=item['excerpt'], excerpt_truncated=item['excerpt_truncated'],
                article_text=body,
                article_evidence_at=item.get('article_evidence_at'),
                article_after_cutoff=item.get('article_evidence_after_cutoff', False),
                article_warning=item.get('article_warning', ''), changes=changes)


def make_packet(evidence, include_retrospective=False):
    cutoff, start = evidence['cutoff_utc'], evidence['start_utc']
    selected = {(i['feed'], i['id']): i for i in evidence['selected']}
    mandatory = []
    # Relevant history rows are explicitly labeled supplementary retrospective
    # evidence. They never modify the frozen selection or deterministic counts.
    histories = {(f['key'], i['id']): relevant_changes(i['revision_history'], start, cutoff)
                 for f in evidence['feeds'] for i in f['inventory']}
    for key, item in selected.items():
        rows = {change_key(r): r for r in item.get('changes', [])}
        if include_retrospective:
            rows.update({change_key(r): r for r in histories.get(key, [])})
        mandatory.append(compact_item(dict(item, _cutoff=cutoff, _start=start), item['classification'], list(rows.values())))
    for feed in evidence['feeds']:
        for item in feed['inventory']:
            key = (feed['key'], item['id'])
            if not include_retrospective or key in selected or not histories[key]:
                continue
            extra = dict(item, feed=feed['key'], _cutoff=cutoff, _start=start,
                         article_evidence={},
                         article_evidence_after_cutoff=True,
                         article_warning='Retrospective source history first retrieved after cutoff; no historical body diff is available.')
            mandatory.append(compact_item(extra, 'retrospective_revision', histories[key]))
    coverage = [{k: f[k] for k in ('key', 'url', 'feed_status', 'listed_count', 'observed_new',
                'observed_revised', 'new_count', 'revised_count', 'revision_tracking', 'article_ok',
                'pending_revision_notices', 'gaps')} | {'article_gap_count': len(f['article_gaps'])}
                for f in evidence['feeds']]
    return dict(start_utc=start, cutoff_utc=cutoff, cutoff_local=evidence['cutoff_local'],
                mandatory=sorted(mandatory, key=lambda i: (i['feed'], i['id'])),
                coverage=coverage, collection_gaps=evidence['gaps'])


def release_fields(item):
    title = re.sub(r'\s+is now available.*', '', item['title'], flags=re.I).rstrip('. ')
    match = re.search(r'(?<!\d)(\d+(?:\.\d+)+(?:[A-Za-z]\w*)?)', title)
    return dict(product=title[:match.start()].strip(' -') if match else title,
                version=match.group(1) if match else 'Not specified in feed',
                date=datetime.fromisoformat(item['published_at']).astimezone(CENTRAL).date().isoformat(),
                url=item['url'], id=item['id'])
