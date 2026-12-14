import json
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from http.client import IncompleteRead
from unittest.mock import MagicMock, patch
from xml.sax.saxutils import escape

from sp_weekly.collection import FetchError, Fetcher, PublicRedirect, Response, collect
from sp_weekly.parsing import instant, parse_article, parse_feed
from sp_weekly.sources import FEEDS, SourceError, item_url, official_url
from sp_weekly.storage import connect, exclusive, private_path
from sp_weekly.weekly import build_evidence, freeze, reporting_window, write_private_json

FIXTURES = Path(__file__).parent / 'fixtures'


def url(feed, number):
    if feed.key == 'releases':
        return 'https://www.arista.com/support/releasenotes/Test' + number + '.pdf'
    suffix = {'security': 'security-advisory-', 'field': 'field-notice-'}.get(feed.key, 'notice-')
    return 'https://www.arista.com' + feed.item_path + suffix + number


def item(feed, number, published='Thu, 01 Oct 2026 12:00:00 +0000', excerpt='Public excerpt ...'):
    return dict(title=feed.title + ' ' + number, link=url(feed, number), pubDate=published,
                description=excerpt, guid='urn:fixture:' + number)


def rss(feed, items):
    return ('<?xml version="1.0" encoding="UTF-8"?><rss><channel><title>Arista Networks :: '
            + feed.title + '</title><link>' + feed.url + '</link>'
            + ''.join('<item>' + ''.join('<' + k + '>' + escape(v) + '</' + k + '>'
                                        for k, v in i.items()) + '</item>' for i in items)
            + '</channel></rss>').encode()


def article(rows=None, body='Original substantive article text and supported remediation guidance.'):
    rows = rows or [('1.0', 'October 1, 2026', 'Initial release')]
    return ('''<html><nav>Menu</nav><div class="item-page"><p>Date: October 1, 2026</p>
       <table><tr><th>Revision</th><th>Date</th><th>Changes</th></tr>'''
       + ''.join('<tr><td>' + '</td><td>'.join(r) + '</td></tr>' for r in rows)
       + '</table><p>' + body + '</p></div></html>').encode()


class FakeSources:
    def __init__(self):
        self.items = {f.key: [item(f, '0001')] for f in FEEDS}
        self.articles = {}
        self.fail = set()

    def __call__(self, requested):
        if requested in self.fail:
            raise FetchError('simulated offline failure', 503)
        for feed in FEEDS:
            if requested == feed.url:
                return Response(rss(feed, self.items[feed.key]), requested)
        return Response(self.articles.get(requested, article()), requested)


class ParsingTests(unittest.TestCase):
    def test_formats_encoding_and_partial_excerpt(self):
        self.assertEqual(instant('2026-12-12 00:26:12 +0000'), '2026-12-12T00:26:12+00:00')
        self.assertEqual(instant('Tue, 08 Dec 2026 12:01:37 +0000'), '2026-12-08T12:01:37+00:00')
        feed = FEEDS[1]
        raw = rss(feed, [item(feed, '0151', excerpt='Affected platforms café ...')])
        raw = raw.decode().replace('UTF-8', 'ISO-8859-1').encode('iso-8859-1')
        parsed = parse_feed(raw, feed)[0]
        self.assertIn('café', parsed['excerpt'])
        self.assertTrue(parsed['excerpt_truncated'])
        with self.assertRaises(SourceError):
            instant('2026-12-12 00:26:12')

    def test_reject_challenge_empty_wrong_channel_and_bad_link(self):
        feed = FEEDS[0]
        for raw in ((FIXTURES / 'challenge.html').read_bytes(), b'<rss><channel/></rss>',
                    rss(FEEDS[1], [item(FEEDS[1], '1')]), rss(feed, []), b'<rss>'):
            with self.subTest(raw=raw[:30]), self.assertRaises(SourceError):
                parse_feed(raw, feed)
        for link in ('https://evil.example/a', 'javascript:alert(1)', 'https://user:pass@www.arista.com/en/a',
                     'http://www.arista.com/en/a', 'https://www.arista.com:444/en/a',
                     'https://www.arista.com/en/%2e%2e/login', 'https://www.arista.com/en/a%0a'):
            with self.assertRaises(SourceError):
                official_url(link)
        item_url('https://www.arista.com/support/releasenotes/release.pdf', FEEDS[4])
        item_url('https://www.arista.com/en/25026-webinar', FEEDS[5])

    def test_article_extract_revision_rows_and_ignore_chrome(self):
        raw = (FIXTURES / 'article.html').read_bytes()
        parsed = parse_article(raw)
        self.assertEqual(len(parsed['revisions']), 3)
        self.assertEqual(parsed['revisions'][2]['date'], '2026-12-09')
        self.assertEqual(parsed['publication_date'], '2026-10-01')
        self.assertNotIn('Unrelated', parsed['text'])
        self.assertNotIn('volatile', parsed['text'])
        self.assertEqual(parsed, parse_article(raw.replace(b'volatile', b'changed')))
        for name in ('challenge.html', 'login.html'):
            with self.assertRaises(SourceError):
                parse_article((FIXTURES / name).read_bytes())

    def test_redirect_rejected_before_fetch(self):
        import urllib.request
        req = urllib.request.Request(FEEDS[0].url)
        with self.assertRaises(SourceError):
            PublicRedirect().redirect_request(req, None, 302, '', {}, 'https://evil.example/login')

    def test_fetcher_retries_and_bounds(self):
        fetcher = Fetcher(attempts=3, pause=0)
        with patch.object(fetcher.opener, 'open', side_effect=TimeoutError), patch('time.sleep'):
            with self.assertRaises(FetchError):
                fetcher(FEEDS[0].url)
            self.assertEqual(fetcher.opener.open.call_count, 3)


class EvidenceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / 'private' / 'evidence.sqlite3'
        self.db = connect(self.path)
        self.sources = FakeSources()
        self.at = '2026-12-05T12:00:00+00:00'

    def tearDown(self):
        self.db.close()
        self.temp.cleanup()

    def collect(self):
        return collect(self.db, self.sources, lambda: self.at)

    def counts(self):
        return tuple(self.db.execute('SELECT count(*) FROM ' + table).fetchone()[0]
                     for table in ('items', 'revisions', 'observations'))

    def evidence(self, cutoff='2026-12-13'):
        start, end = reporting_window(cutoff)
        return build_evidence(self.db, start, end, (end + timedelta(hours=2)).isoformat())

    def test_idempotence_and_retention_after_rollover(self):
        self.collect()
        before = self.counts()
        self.at = '2026-12-06T12:00:00+00:00'
        self.collect()
        self.assertEqual(before, self.counts())
        self.sources.items['security'] = [item(FEEDS[0], '0002')]
        self.collect()
        self.assertEqual(self.db.execute("SELECT count(*) FROM items WHERE feed='security'").fetchone()[0], 2)

    def test_failed_feed_recovery_preserves_success(self):
        self.collect()
        before = self.counts()
        self.sources.fail.add(FEEDS[0].url)
        self.sources.items['field'].append(item(FEEDS[1], '0002'))
        self.at = '2026-12-10T12:00:00+00:00'
        result = self.collect()
        self.assertEqual(result['feeds'][0]['status'], 'gap')
        self.assertEqual(self.counts()[0], before[0] + 1)
        coverage = self.evidence()['feeds'][0]
        self.assertIsNone(coverage['new_count'])
        self.assertEqual(coverage['listed_count'], 1)
        self.sources.fail.clear()
        self.collect()
        self.assertEqual(self.evidence()['feeds'][0]['feed_status'], 'ok')
        self.assertEqual(self.counts()[0], before[0] + 1)

    def test_feed_200_challenge_does_not_erase_items(self):
        self.collect()
        original = self.sources
        def fetch(requested):
            if requested == FEEDS[0].url:
                return Response((FIXTURES / 'challenge.html').read_bytes(), requested)
            return original(requested)
        result = collect(self.db, fetch, lambda: self.at)
        self.assertEqual(result['feeds'][0]['status'], 'gap')
        self.assertEqual(self.db.execute("SELECT count(*) FROM items WHERE feed='security'").fetchone()[0], 1)

    def test_article_failure_retains_prior_content_and_excerpts(self):
        self.collect()
        self.at = '2026-12-10T12:00:00+00:00'
        link = url(FEEDS[0], '0001')
        self.sources.articles[link] = (FIXTURES / 'challenge.html').read_bytes()
        self.collect()
        coverage = self.evidence()['feeds'][0]
        self.assertEqual(coverage['feed_status'], 'ok')
        self.assertEqual(len(coverage['article_gaps']), 1)
        self.assertIsNone(coverage['revised_count'])
        self.assertIn('Public excerpt', coverage['inventory'][0]['excerpt'])
        self.assertEqual(self.db.execute("SELECT count(*) FROM observations WHERE kind='article'").fetchone()[0], 4)

    def test_old_unchanged_publication_two_article_only_revisions(self):
        self.collect()
        self.at = '2026-12-10T12:00:00+00:00'
        self.sources.articles[url(FEEDS[0], '0001')] = (FIXTURES / 'article.html').read_bytes()
        self.collect()
        selected = [i for i in self.evidence()['selected'] if i['feed'] == 'security']
        self.assertEqual(len(selected), 1)
        self.assertEqual(selected[0]['classification'], 'revised')
        self.assertEqual(len(selected[0]['changes']), 2)
        before = self.counts()
        self.collect()
        self.assertEqual(before, self.counts())

    def test_observed_body_change_without_row(self):
        self.collect()
        self.at = '2026-12-10T12:00:00+00:00'
        self.sources.articles[url(FEEDS[0], '0001')] = article(body='A different substantive description with a new remediation caveat for operators.')
        self.collect()
        selected = self.evidence()['selected']
        self.assertEqual(selected[0]['changes'][0]['kind'], 'article_content_change')
        self.assertIsNotNone(selected[0]['changes'][0]['before_hash'])

    def test_recurring_article_versions_have_correct_current_head(self):
        from sp_weekly.storage import latest_observation
        self.collect()
        original = article()
        changed = article(body='Changed substantive public text with an additional remediation caveat for operators.')
        link = url(FEEDS[0], '0001')
        for at, body in [('2026-12-08T12:00:00+00:00', changed),
                         ('2026-12-09T12:00:00+00:00', original),
                         ('2026-12-10T12:00:00+00:00', changed)]:
            self.at, self.sources.articles[link] = at, body
            self.collect()
            current = latest_observation(self.db, 1, 'article')
            self.assertEqual(json.loads(current['payload']), parse_article(body))
        before = self.counts()
        self.collect()
        self.assertEqual(before, self.counts())
        count = self.db.execute("SELECT count(*) FROM revisions WHERE item_id=1 AND kind='article_content_change'").fetchone()[0]
        self.assertEqual(count, 3)

    def test_new_item_revised_same_window_counts_once(self):
        self.sources.items['security'][0]['pubDate'] = 'Tue, 08 Dec 2026 12:00:00 +0000'
        self.sources.articles[url(FEEDS[0], '0001')] = (FIXTURES / 'article.html').read_bytes()
        self.at = '2026-12-10T12:00:00+00:00'
        self.collect()
        coverage = self.evidence()['feeds'][0]
        self.assertEqual((coverage['observed_new'], coverage['observed_revised']), (1, 0))
        selected = self.evidence()['selected'][0]
        self.assertEqual(selected['classification'], 'new')
        self.assertEqual(len(selected['changes']), 2)

    def test_late_publication_after_bootstrap_carries_once(self):
        self.collect()
        prior = freeze(self.db, '2026-12-13', '2026-12-13T10:05:00+00:00')
        self.at = '2026-12-13T12:00:00+00:00'
        self.sources.items['releases'].append(item(FEEDS[4], 'late', '2026-12-08 12:00:00 +0000'))
        self.collect()
        self.assertFalse(prior['selected'])
        self.assertEqual(prior, freeze(self.db, '2026-12-13', self.at))
        selected = self.evidence('2026-12-20')['selected']
        self.assertEqual(len(selected), 1)
        self.assertTrue(selected[0]['late_discovered'])
        self.assertEqual(selected[0]['published_at'], '2026-12-08T12:00:00+00:00')
        self.assertEqual(selected[0]['effective_at'], self.at)
        self.assertFalse(self.evidence('2026-12-27')['selected'])

    def test_friday_refresh_includes_pre_cutoff_publication_exactly_once(self):
        self.collect()
        self.at = '2026-12-11T10:01:00+00:00'
        self.sources.items['releases'].extend([
            item(FEEDS[4], 'early', '2026-12-11 09:45:00 +0000'),
            item(FEEDS[4], 'boundary', '2026-12-11 10:00:00 +0000')])
        self.collect()
        first = freeze(self.db, '2026-12-11', '2026-12-11T10:05:00+00:00')
        self.assertEqual([s['url'] for s in first['selected']], [url(FEEDS[4], 'early')])
        self.assertFalse(first['selected'][0]['late_discovered'])
        following = freeze(self.db, '2026-12-18', '2026-12-18T10:05:00+00:00')
        self.assertEqual([s['url'] for s in following['selected']], [url(FEEDS[4], 'boundary')])

    def test_changed_pubdate_does_not_reannounce_notice(self):
        self.at = '2026-12-09T12:00:00+00:00'
        notice = self.sources.items['security'][0]
        notice['pubDate'] = '2026-12-08 12:00:00 +0000'
        self.collect()
        first = freeze(self.db, '2026-12-11', '2026-12-11T10:05:00+00:00')
        self.assertEqual(first['selected'][0]['classification'], 'new')
        self.at = '2026-12-14T12:00:00+00:00'
        notice['pubDate'] = '2026-12-14 11:00:00 +0000'
        self.collect()
        self.collect()
        entry, = self.evidence('2026-12-18')['selected']
        self.assertEqual(entry['classification'], 'revised')
        self.assertEqual(entry['published_at'], '2026-12-08T12:00:00+00:00')
        self.assertEqual([r['kind'] for r in entry['changes']], ['feed_change'])

    def test_article_and_excerpt_follow_cutoff_even_when_body_recurs(self):
        self.at = '2026-12-08T12:00:00+00:00'
        notice = self.sources.items['security'][0]
        notice['pubDate'] = '2026-12-08 11:00:00 +0000'
        self.collect()
        for day, body in [(9, article(body='Changed guidance for operators who have upgraded their management plane.')),
                          (10, article())]:
            self.at = f'2026-12-{day:02}T12:00:00+00:00'
            self.sources.articles[notice['link']] = body
            self.collect()
        self.at = '2026-12-11T10:01:00+00:00'
        notice['description'] = 'After cutoff'
        self.sources.articles[notice['link']] = article(body='After cutoff guidance that should be held for the next weekly issue.')
        self.collect()
        entry, = self.evidence('2026-12-11')['selected']
        self.assertFalse(entry['article_evidence_after_cutoff'])
        self.assertEqual(entry['article_evidence_at'], '2026-12-10T12:00:00+00:00')
        self.assertEqual(entry['article_evidence'], parse_article(article()))
        self.assertEqual(entry['excerpt'], 'Public excerpt ...')
        self.assertNotIn('After cutoff', json.dumps(entry))
        next_entry, = self.evidence('2026-12-18')['selected']
        self.assertIn('After cutoff', next_entry['article_evidence']['text'])
        self.assertEqual(next_entry['classification'], 'revised')

    def test_first_article_after_cutoff_is_labeled(self):
        self.at = '2026-12-11T10:01:00+00:00'
        self.sources.items['security'][0]['pubDate'] = '2026-12-11 09:45:00 +0000'
        self.collect()
        entry, = self.evidence('2026-12-11')['selected']
        self.assertTrue(entry['article_evidence_after_cutoff'])
        self.assertIn('post-cutoff', entry['article_warning'])
        self.assertEqual(entry['article_evidence_at'], self.at)

    def test_truncated_http_response_does_not_stop_other_feeds(self):
        network = Fetcher(pause=0)
        response = MagicMock()
        response.url = FEEDS[0].url
        response.read.side_effect = IncompleteRead(b'partial', 40)
        def fetch(link):
            return network(link) if link == response.url else self.sources(link)
        with patch.object(network.opener, 'open') as op, patch('time.sleep'):
            op.return_value.__enter__.return_value = response
            result = collect(self.db, fetch, lambda: self.at)
            self.assertEqual(op.call_count, 3)
        self.assertEqual([f['status'] for f in result['feeds']], ['gap'] + ['ok'] * 5)

    def test_truncated_content_length_retries_then_recovers(self):
        network = Fetcher(pause=0)
        response = MagicMock()
        response.url = FEEDS[0].url
        response.status = 200
        raw = rss(FEEDS[0], self.sources.items['security'])
        def read(limit):
            response.length = 40 if response.read.call_count == 1 else 0
            return raw[:-40] if response.length else raw
        response.read.side_effect = read
        with patch.object(network.opener, 'open') as op, patch('time.sleep'):
            op.return_value.__enter__.return_value = response
            self.assertEqual(network(response.url).body, raw)
            self.assertEqual(op.call_count, 2)

    def test_bootstrap_old_article_not_new_and_no_historical_diff(self):
        self.at = '2026-12-10T12:00:00+00:00'
        self.sources.articles[url(FEEDS[0], '0001')] = (FIXTURES / 'article.html').read_bytes()
        self.collect()
        selected = self.evidence()['selected']
        self.assertEqual(len(selected), 1)  # Only the recent dated rows, never the old publication.
        self.assertEqual(selected[0]['classification'], 'revised')
        self.assertTrue(all(r['baseline'] and r['before_hash'] is None for r in selected[0]['changes']))
        self.assertFalse(any(r['kind'] == 'article_content_change' for r in selected[0]['changes']))

    def test_bootstrap_recent_revision_carries_but_old_history_stays_history(self):
        self.at = '2026-12-13T12:00:00+00:00'
        self.sources.articles[url(FEEDS[0], '0001')] = (FIXTURES / 'article.html').read_bytes()
        self.collect()
        prior = self.evidence()
        self.assertFalse(prior['selected'])
        self.assertEqual(prior['feeds'][0]['pending_revision_notices'], 1)
        next_issue = self.evidence('2026-12-20')
        selected = next_issue['selected'][0]
        self.assertTrue(selected['late_discovered'])
        self.assertEqual(len(selected['changes']), 2)
        self.assertTrue(all(r['baseline'] for r in selected['changes']))

    def test_interrupted_collection_retains_commits_and_reports_gap(self):
        original = self.sources
        def fetch(requested):
            if requested == FEEDS[1].url:
                raise RuntimeError('simulated process interruption')
            return original(requested)
        with self.assertRaises(RuntimeError):
            collect(self.db, fetch, lambda: self.at)
        self.assertEqual(self.db.execute('SELECT count(*) FROM items').fetchone()[0], 1)
        e = self.evidence()
        self.assertTrue(any('interrupted' in g['message'] for g in e['gaps']))

    def test_late_revision_carried_once_and_date_boundary_uncertain(self):
        self.collect()
        self.at = '2026-12-13T12:00:00+00:00'
        self.sources.articles[url(FEEDS[0], '0001')] = article([
            ('1.0', 'October 1, 2026', 'Initial release'),
            ('1.1', 'December 8, 2026', 'Late discovered update'),
            ('1.2', 'December 13, 2026', 'Date-only boundary update')])
        self.collect()
        self.assertFalse(self.evidence()['selected'])
        e = self.evidence('2026-12-20')
        # Build after future cutoff for this synthetic test.
        self.assertEqual(len(e['selected']), 1)
        self.assertTrue(e['selected'][0]['changes'][0]['late_discovered'])
        self.assertTrue(e['selected'][0]['changes'][1]['cutoff_uncertain'])
        self.at = '2026-12-21T12:00:00+00:00'
        self.collect()
        s, t = reporting_window('2026-12-27')
        later = build_evidence(self.db, s, t, '2026-12-27T12:00:00+00:00')
        self.assertFalse(later['selected'])

    def test_frozen_cutoff_and_atomic_private_output(self):
        self.collect()
        first = freeze(self.db, '2026-12-13', '2026-12-13T12:00:00+00:00')
        self.at = '2026-12-14T12:00:00+00:00'
        self.sources.items['security'].append(item(FEEDS[0], '0002'))
        self.collect()
        self.assertEqual(first, freeze(self.db, '2026-12-13', self.at))
        path = write_private_json(Path(self.temp.name) / 'issue.json', first)
        self.assertEqual(json.loads(path.read_text()), first)
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        self.assertEqual(self.path.stat().st_mode & 0o777, 0o600)
        with self.assertRaises(SourceError):
            private_path('/tmp/public_html/draft.json')
        with exclusive(self.path.with_suffix('.lock')):
            with self.assertRaises(SourceError), exclusive(self.path.with_suffix('.lock')):
                pass

    def test_historical_reference_counts(self):
        data = json.loads((FIXTURES / 'historical.json').read_text())
        self.sources.items['security'] = [item(FEEDS[0], n) for n in data['revised_security']]
        self.at = data['baseline_observed']
        self.collect()
        self.sources.items['security'] += [item(FEEDS[0], n, 'Tue, 08 Dec 2026 12:00:00 +0000') for n in data['new_security']]
        for n in data['revised_security']:
            rows = [('1.0', 'October 1, 2026', 'Initial release'),
                    ('1.1', 'December 8, 2026', 'Synthetic updated affected versions')]
            if n == data['two_revisions']:
                rows.append(('1.2', 'December 9, 2026', 'Synthetic clarification'))
            self.sources.articles[url(FEEDS[0], n)] = article(rows)
            if n not in data['article_only']:
                for i in self.sources.items['security']:
                    if i['link'] == url(FEEDS[0], n):
                        i['description'] = 'Updated public excerpt ...'
        self.sources.items['field'].append(item(FEEDS[1], '0151', 'Wed, 09 Dec 2026 12:00:00 +0000'))
        self.sources.items['releases'] += [item(FEEDS[4], n, '2026-12-12 00:26:12 +0000') for n in ('1', '2')]
        self.at = data['updated_observed']
        self.collect()
        e = self.evidence(data['cutoff'])
        counts = {f['key']: (f['observed_new'], f['observed_revised']) for f in e['feeds']}
        self.assertEqual(counts['security'], (8, 7))
        self.assertEqual(counts['field'], (1, 0))
        self.assertEqual(counts['releases'], (2, 0))
        for key in ('sale', 'support', 'webinars'):
            self.assertEqual(counts[key][0], 0)
        twice = next(i for i in e['selected'] if i['id'] == 'security-advisory-0231')
        self.assertEqual(len([c for c in twice['changes'] if c['kind'] == 'article_row']), 2)
        for n in data['article_only']:
            entry = next(i for i in e['selected'] if i['id'] == 'security-advisory-' + n)
            self.assertEqual([c['kind'] for c in entry['changes']], ['article_row'])
        before = self.counts()
        self.collect()
        self.assertEqual(before, self.counts())


class WindowTests(unittest.TestCase):
    def test_both_dst_transitions(self):
        spring_start, spring_end = reporting_window('2026-03-13')
        fall_start, fall_end = reporting_window('2026-11-06')
        self.assertEqual(spring_end - spring_start, timedelta(hours=167))
        self.assertEqual(fall_end - fall_start, timedelta(hours=169))
        self.assertEqual(spring_start.hour, 10)
        self.assertEqual(spring_end.hour, 9)
        self.assertEqual(fall_start.hour, 9)
        self.assertEqual(fall_end.hour, 10)

    def test_friday_before_after_and_delayed_run(self):
        for now, expected in [('2026-12-11T09:59:59+00:00', '2026-12-04'),
                              ('2026-12-11T10:00:00+00:00', '2026-12-11'),
                              ('2026-12-13T12:00:00+00:00', '2026-12-11')]:
            self.assertEqual(reporting_window(now=datetime.fromisoformat(now))[1].date().isoformat(), expected)

    def test_inclusive_start_exclusive_end(self):
        from sp_weekly.weekly import contains
        start, end = reporting_window('2026-12-13')
        self.assertTrue(contains(start.isoformat(), start, end))
        self.assertFalse(contains(end.isoformat(), start, end))


if __name__ == '__main__':
    unittest.main()
