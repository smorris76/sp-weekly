"""Validate model data and preserve mandatory coverage even on research failure."""
from copy import deepcopy

from .schema import research_schema, validate
from .sourcecheck import fetch_public, verify_source
from .sources import SourceError

AREAS = ('arista_product', 'industry', 'competition', 'automation')


def fallback(item):
    excerpt = ' '.join(item['excerpt'].split()[:90])
    return dict(id=item['id'], summary=excerpt or 'Summary unavailable. Review the original public source.',
                perspective='', severity='', affected='', remediation='',
                changes=[dict(key=c['key'], summary=c['description'], material=True) for c in item['changes']],
                fallback=True)


def assemble(packet, draft, fetch=fetch_public, research_error=''):
    packet = deepcopy(packet)
    errors, checks, dropped = [], [], []
    expected = {i['id']: i for i in packet['mandatory'] if i['feed'] != 'releases'}
    summaries = {key: fallback(item) for key, item in expected.items()}
    usable = True
    try:
        validate(draft, research_schema())
        if draft['cutoff_utc'] != packet['cutoff_utc']:
            raise SourceError('research cutoff differs from deterministic evidence')
        for field in ('mandatory', 'stories', 'sources'):
            ids = [i['id'] for i in draft[field]]
            if len(ids) != len(set(ids)):
                raise SourceError('duplicate IDs in research ' + field)
        if {i['area'] for i in draft['reviews']} != set(AREAS) or len(draft['reviews']) != 4:
            raise SourceError('research must report all four review areas')
        if any(s['id'] in {i['id'] for i in packet['mandatory']} for s in draft['stories']):
            raise SourceError('story ID collides with mandatory evidence ID')
    except SourceError as e:
        usable = False
        errors.append(str(e))
    if research_error:
        usable = False
        errors.append(research_error)
    stories, sources, brief = [], {}, []
    reviews = [dict(area=a, status='unavailable', notes='Research unavailable; source-linked mandatory evidence retained.') for a in AREAS]
    decisions = []
    if usable:
        for summary in draft['mandatory']:
            key = summary['id']
            if key not in expected:
                errors.append('Unknown mandatory summary ID: ' + key)
                continue
            change_ids = [c['key'] for c in summary['changes']]
            if (set(change_ids) != {c['key'] for c in expected[key]['changes']}
                    or len(change_ids) != len(set(change_ids)) or not summary['summary'].strip()):
                errors.append('Incomplete summary/change coverage; fallback used for ' + key)
                continue
            summaries[key] = dict(summary, fallback=False)
        for key in expected.keys() - {i['id'] for i in draft['mandatory']}:
            errors.append('Missing mandatory summary; fallback used for ' + key)
        used_sources = {key for story in draft['stories'] for key in story['source_ids']}
        for source in draft['sources']:
            if source['id'] not in used_sources:
                continue
            try:
                result = verify_source(source, packet['start_utc'], packet['cutoff_utc'], fetch)
                sources[source['id']] = source
            except SourceError as e:
                result = dict(id=source['id'], url=source['url'], status='gap', error=str(e))
            checks.append(result)
        for story in draft['stories']:
            if not story['source_ids'] or any(key not in sources for key in story['source_ids']):
                dropped.append(dict(id=story['id'], title=story['title'], section=story['section'], reason='Supporting URL/publication date could not be independently verified'))
                continue
            if not story['summary'].strip():
                dropped.append(dict(id=story['id'], title=story['title'], section=story['section'], reason='Empty factual summary'))
                continue
            stories.append(story)
        valid_refs = set(expected) | {i['id'] for i in packet['mandatory']} | {s['id'] for s in stories}
        for bullet in draft['brief']:
            if bullet['reference_ids'] and all(key in valid_refs for key in bullet['reference_ids']):
                brief.append(bullet)
        reviews, decisions = draft['reviews'], draft['editorial_decisions']
    if not brief:
        brief = [dict(text='Review the linked notices and release postings below; research or historical coverage is partial.',
                      reference_ids=[i['id'] for i in packet['mandatory'][:1]])] if packet['mandatory'] else []
    partial = (bool(errors or dropped or packet['collection_gaps']) or
               any(s['fallback'] for s in summaries.values()) or
               any(r['status'] != 'searched' for r in reviews))
    return dict(schema_version=1, packet=packet, mandatory=list(summaries.values()),
                brief=brief, stories=stories, sources=list(sources.values()), reviews=reviews,
                editorial_decisions=decisions, research_status='partial' if partial else 'completed',
                validation=dict(schema_valid=usable, errors=errors, sources=checks,
                                dropped_stories=dropped, expected_mandatory=sorted(expected),
                                covered_mandatory=sorted(summaries)))
