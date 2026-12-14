import json
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from sp_weekly.editorial import assemble
from sp_weekly.packet import make_packet, release_fields
from sp_weekly.pipeline import generate, rerender
from sp_weekly.rendering import Document, render, word_count
from sp_weekly.research import isolated_command, run_research, summarize_events
from sp_weekly.schema import research_schema, validate
from sp_weekly.sourcecheck import public_url, verify_source
from sp_weekly.sources import FEEDS, SourceError
from sp_weekly.storage import connect
from sp_weekly.weekly import write_private_json


def packet():
    notice = dict(id='security-advisory-0001', feed='security', basis='new',
                  title='Security Advisory 0001', url='https://www.arista.com/en/support/advisories-notices/security-advisory/0001',
                  published_at='2026-12-08T12:00:00+00:00', excerpt='Public source excerpt ...',
                  excerpt_truncated=True, article_text='Public article evidence.', article_after_cutoff=True,
                  article_evidence_at='2026-12-14T12:00:00+00:00', article_warning='Post-cutoff', changes=[])
    release = dict(notice, id='release-1', feed='releases', title='CloudVision Portal 2026.3.1 is now available for download',
                   url='https://www.arista.com/support/releasenotes/Test.pdf', published_at='2026-12-12T00:26:12+00:00')
    retro = dict(notice, id='security-advisory-0002', basis='retrospective_revision',
                 published_at='2026-10-01T12:00:00+00:00', title='Security Advisory 0002',
                 url='https://www.arista.com/en/support/advisories-notices/security-advisory/0002',
                 changes=[dict(key='change-1', version='1.1', date='2026-12-08', description='Updated mitigation.',
                               retrospective=True, observed_at='2026-12-14T12:00:00+00:00')])
    coverage = [dict(key=f.key, url=f.url, feed_status='ok', listed_count=2,
                     observed_new=1 if f.key=='security' else 0, observed_revised=0,
                     new_count=None, revised_count=None, revision_tracking=f.articles,
                     article_ok=2 if f.articles else 0, pending_revision_notices=0,
                     article_gap_count=0, gaps=[]) for f in FEEDS]
    return dict(start_utc='2026-12-06T10:00:00+00:00', cutoff_utc='2026-12-13T10:00:00+00:00',
                cutoff_local='2026-12-13T04:00:00-06:00', mandatory=[notice,release,retro],
                coverage=coverage, collection_gaps=[dict(feed='security',message='Synthetic cold start gap.')])


def draft():
    p = packet()
    summaries = [dict(id=i['id'], summary='Supported public notice summary.', perspective='Check the affected service before upgrading.',
                      severity='Critical', affected='Test product.', remediation='Review supported fixed versions.',
                      changes=[dict(key=c['key'], summary=c['description'], material=True) for c in i['changes']])
                 for i in p['mandatory'] if i['feed']!='releases']
    return dict(cutoff_utc=p['cutoff_utc'], brief=[dict(text='A significant notice needs review.',reference_ids=['security-advisory-0001'])],
                mandatory=summaries, sources=[dict(id='src',url='https://example.com/news',title='Public announcement',
                published_at='2026-12-08',date_precision='day',source_type='primary',date_note='Original dateline.')],
                stories=[dict(id='story',section='industry',title='Public construction announcement',
                         summary='An operator announced construction.',perspective='Check transport requirements.',source_ids=['src'])],
                reviews=[dict(area=a,status='partial',notes='Selective search with known limits.')
                         for a in ('arista_product','industry','competition','automation')], editorial_decisions=['No completeness claim.'])


def fetch(url):
    return '<html><head><meta property="article:published_time" content="2026-12-08T12:00:00Z"></head><body>Original announcement.</body></html>',url


class StructuredResearchTests(unittest.TestCase):
    def test_schema_rejects_missing_extra_wrong_enum_and_type(self):
        validate(draft(),research_schema())
        for mutation in ('missing','extra','enum','type'):
            d=draft()
            if mutation=='missing': del d['brief']
            elif mutation=='extra': d['recipient']='untrusted@example.com'
            elif mutation=='enum': d['stories'][0]['section']='cloud'
            else: d['mandatory'][0]['changes']='not an array'
            with self.subTest(mutation=mutation),self.assertRaises(SourceError):
                validate(d,research_schema())

    def test_missing_mandatory_and_changes_fall_back_without_losing_links(self):
        d=draft();d['mandatory']=d['mandatory'][1:];d['mandatory'][0]['changes']=[]
        e=assemble(packet(),d,fetch)
        self.assertEqual(len(e['mandatory']),2)
        self.assertTrue(all(i['fallback'] for i in e['mandatory']))
        self.assertEqual(len(e['validation']['errors']),2)
        self.assertEqual(render(e)[2]['mandatory_rendered'],3)

    def test_wrong_cutoff_and_duplicate_ids_reject_research(self):
        for mutation in ('cutoff','duplicate'):
            d=draft()
            if mutation=='cutoff':d['cutoff_utc']='2026-12-20T10:00:00+00:00'
            else:d['mandatory'].append(d['mandatory'][0])
            e=assemble(packet(),d,fetch)
            self.assertFalse(e['validation']['schema_valid'])
            self.assertFalse(e['stories'])

    def test_failed_source_drops_only_its_story(self):
        d=draft()
        d['sources'].append(dict(d['sources'][0],id='bad',url='https://example.net/unavailable'))
        d['stories'].append(dict(d['stories'][0],id='bad-story',source_ids=['bad']))
        def partial(url):
            if 'example.net' in url:raise SourceError('simulated source failure')
            return fetch(url)
        e=assemble(packet(),d,partial)
        self.assertEqual([s['id'] for s in e['stories']],['story'])
        self.assertEqual(len(e['validation']['dropped_stories']),1)
        self.assertEqual(len(e['mandatory']),2)

    def test_bad_brief_reference_is_removed(self):
        d=draft();d['brief'].append(dict(text='Unsupported claim',reference_ids=['nonexistent']))
        e=assemble(packet(),d,fetch)
        self.assertEqual(len(e['brief']),1)

    def test_invalid_json_or_research_failure_still_renders_mandatory(self):
        e=assemble(packet(),None,fetch,research_error='simulated quota failure')
        html,plain,report,_=render(e)
        self.assertEqual(report['mandatory_rendered'],3)
        self.assertIn('quota failure',plain)
        self.assertIn('Unknown; observed',plain)
        self.assertNotIn('Service provider industry</h2>',html)


class PacketTests(unittest.TestCase):
    def evidence(self):
        p=packet();selected=deepcopy(p['mandatory'][0])
        selected.update(classification='new',changes=[],first_seen='2026-12-14T12:00:00+00:00',
                        article_evidence_after_cutoff=True,article_evidence=dict(text='Current public article.',revisions=[]))
        row=dict(kind='article_row',version='1.1',revision_date='2026-12-08',description='Updated mitigation.',
                 first_seen='2026-12-14T12:00:00+00:00',initial=False)
        inventory=[dict(selected,revision_history=[]),dict(p['mandatory'][2],revision_history=[row]),
                   dict(p['mandatory'][2],id='irrelevant-old-item',revision_history=[dict(row,revision_date='2026-10-01',description='OLD INVENTORY SENTINEL')])]
        coverage=deepcopy(p['coverage'])
        for f in coverage:
            f.update(inventory=inventory if f['key']=='security' else [],article_gaps=[])
        return dict(p,feeds=coverage,selected=[selected],gaps=p['collection_gaps'])

    def test_packet_omits_inventory_and_optional_retrospective_bodies(self):
        evidence=self.evidence()
        ordinary=make_packet(evidence)
        retrospective=make_packet(evidence,include_retrospective=True)
        self.assertEqual(len(ordinary['mandatory']),1)
        self.assertEqual(len(retrospective['mandatory']),2)
        self.assertEqual(retrospective['mandatory'][1]['article_text'],'')
        self.assertNotIn('OLD INVENTORY SENTINEL',json.dumps(retrospective))
        self.assertNotIn('inventory',retrospective)

    def test_post_cutoff_later_revision_body_not_sent_to_model(self):
        evidence=self.evidence()
        evidence['selected'][0]['article_evidence']=dict(text='LATER BODY SENTINEL',revisions=[dict(date='2026-12-14')])
        p=make_packet(evidence)
        self.assertNotIn('LATER BODY SENTINEL',json.dumps(p))
        self.assertTrue(p['mandatory'][0]['article_after_cutoff'])


class SourceValidationTests(unittest.TestCase):
    def test_public_url_rejects_local_credentials_controls_and_non_https(self):
        for url in ('http://example.com','https://localhost/a','https://127.0.0.1/a',
                    'https://169.254.169.254/a','https://[::1]/a','https://private.internal/a',
                    'https://user:pass@example.com/a','https://example.com/a%0a',
                    'https://example.com:444/a'):
            with self.subTest(url=url),self.assertRaises(SourceError):public_url(url)
        public_url('https://example.com/news?a=1&b=2')
        with patch('socket.getaddrinfo',return_value=[(None,None,None,None,('10.0.0.1',443))]):
            with self.assertRaises(SourceError):public_url('https://example.com',resolve=True)

    def test_metadata_dates_verified_independently(self):
        s=draft()['sources'][0];p=packet()
        result=verify_source(s,p['start_utc'],p['cutoff_utc'],fetch)
        self.assertEqual(result['verified_dates'],['2026-12-08T12:00:00+00:00'])
        s['published_at']='2026-12-09'
        with self.assertRaises(SourceError):verify_source(s,p['start_utc'],p['cutoff_utc'],fetch)

    def test_end_date_only_ambiguous_and_exact_cutoff_excluded(self):
        p=packet();s=draft()['sources'][0]
        for claim,precision in [('2026-12-13','day'),('2026-12-13T10:00:00+00:00','instant')]:
            s.update(published_at=claim,date_precision=precision)
            with self.assertRaises(SourceError):verify_source(s,p['start_utc'],p['cutoff_utc'],fetch)

    def test_visible_date_fallback_is_labeled_weaker(self):
        s=draft()['sources'][0];p=packet()
        result=verify_source(s,p['start_utc'],p['cutoff_utc'],lambda u:('<article>December 8, 2026 — an official announcement.</article>',u))
        self.assertIn('editorial review',result['date_basis'])


class RenderingTests(unittest.TestCase):
    def test_render_escapes_text_is_deterministic_and_covers_all_ids(self):
        d=draft();d['mandatory'][0]['summary']='<script>alert("x")</script> & <img src=x>'
        e=assemble(packet(),d,fetch)
        a=render(e);b=render(e)
        self.assertEqual(a,b)
        self.assertNotIn('<script>alert',a[0]);self.assertIn('&lt;script&gt;',a[0])
        self.assertIn('<script>',a[1])  # literal data in plain text, never markup execution
        self.assertEqual(a[2]['mandatory_rendered'],3)
        self.assertIn('max-width:680px',a[0]);self.assertIn('max-width:560px',a[0])
        self.assertIn('overflow-wrap:anywhere',a[0]);self.assertIn('#16325B',a[0])
        self.assertIn('#146095',a[0]);self.assertIn('#d47122',a[0])
        self.assertIn('Arista Networks did not produce or endorse',a[1])
        self.assertIn('https://example.com/news',a[1])

    def test_styles_and_urls_not_counted_as_visible_prose(self):
        self.assertEqual(word_count('<html><head><style>lots of style words</style><title>Hidden title</title></head><body><p>One two</p></body></html>'),2)

    def test_release_date_is_central_posting_date(self):
        r=release_fields(packet()['mandatory'][1])
        self.assertEqual((r['product'],r['version'],r['date']),('CloudVision Portal','2026.3.1','2026-12-11'))

    def test_mandatory_future_date_rejected(self):
        e=assemble(packet(),draft(),fetch)
        e['packet']['mandatory'][0]['published_at']=e['packet']['cutoff_utc']
        with self.assertRaises(SourceError):render(e)

    def test_hard_reading_ceiling_and_mandatory_preservation(self):
        e=assemble(packet(),draft(),fetch)
        e['mandatory'][0]['summary']='word '*3100
        with self.assertRaises(SourceError):render(e)

    def test_offline_rerender_private_and_identical(self):
        with tempfile.TemporaryDirectory() as t:
            e=assemble(packet(),draft(),fetch)
            p=Path(t)/'edition.json';write_private_json(p,e)
            output=Path(t)/'rendered';rerender(p,output)
            self.assertEqual((output/'edition.html').read_text(),render(e)[0])
            self.assertEqual((output/'edition.html').stat().st_mode&0o777,0o600)


class ResearchIsolationTests(unittest.TestCase):
    def test_isolation_allowlist_and_no_shell_tools(self):
        with patch.object(Path,'is_file',return_value=True):
            cmd=isolated_command(Path('/tmp/public-research'),'gpt-6.1-terra','high')
        self.assertIn('--ignore-user-config',cmd);self.assertIn('--ephemeral',cmd)
        self.assertIn('--search',cmd);self.assertIn('shell_tool',cmd)
        self.assertIn('read-only',cmd);self.assertIn('agents.enabled=false',cmd)
        self.assertNotIn('/home/shawn/.config',cmd)
        self.assertNotIn('/home/shawn/src/sp-weekly',cmd)

    def test_event_usage_searches_and_prohibited_tools(self):
        events=[dict(type='item.completed',item=dict(type='web_search')),
                dict(type='turn.completed',usage=dict(input_tokens=10,output_tokens=3)),
                dict(type='item.started',item=dict(type='command_execution'))]
        r=summarize_events('\n'.join(json.dumps(e) for e in events))
        self.assertEqual(r['web_searches'],1);self.assertEqual(r['usage']['input_tokens'],10)
        self.assertEqual(r['prohibited_tool_events'],['command_execution'])

    def test_pipeline_cli_failure_still_produces_private_preview(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t);db=connect(p/'db.sqlite3')
            args=SimpleNamespace(output_dir=p/'preview',refresh=False,cutoff='2026-12-13',
                                 retrospective=False,research_file=None,model='test',effort='high',timeout=1)
            meta=dict(status='failed',error='simulated auth/quota failure')
            with patch('sp_weekly.pipeline.freeze',return_value={}),patch('sp_weekly.pipeline.make_packet',return_value=packet()),patch('sp_weekly.pipeline.run_research',return_value=meta):
                result=generate(db,args)
            db.close()
            self.assertEqual(result['research_status'],'partial')
            self.assertTrue((p/'preview/edition.html').exists())
            self.assertIn('auth/quota failure',(p/'preview/edition.txt').read_text())


if __name__=='__main__':unittest.main()
