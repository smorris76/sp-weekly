# Validation — December 13, 2026

Executed on **web00**, user **shawn**, Python **3.10.12**, in
`/home/shawn/src/sp-weekly` (also reachable as `~/sp-weekly`). No packages installed.
No delivery, timer, crontab, Postfix, podcast or public-site changes were made.

Commands used for final verification:

```sh
cd ~/sp-weekly
python3 -m unittest discover -v
python3 -m sp_weekly stats
python3 -m sp_weekly collect
python3 -m sp_weekly stats
python3 -m sp_weekly collect
python3 -m sp_weekly stats
python3 -m sp_weekly dry-run --cutoff 2026-12-13
python3 -m sp_weekly dry-run
python3 -m sp_weekly dry-run --cutoff 2026-12-13
```

The offline suite passed **23 tests**. It verifies the specified historical
counts using explicitly synthetic fixtures, not live-feed expectations.

All four live runs fetched six valid XML feeds, with 100 listed items each.
Final consecutive runs 3 and 4 used the corrected revision importer:

| Check | Run 3 | Run 4 |
|---|---:|---:|
| Completed UTC | 23:55:46 | 23:57:39 |
| Retained unique items | 100 | 100 |
| Retained revision records, including initial history rows | 84 | 84 |
| Retained normalized content observations | 161 | 161 |
| Feed retrievals in that run | 6 | 6 |
| Public full articles retrieved | 60 | 60 |
| Field notice sign-in gaps | 10 | 10 |

Only retrieval audit rows/timestamps grew between those identical imports.
Early development runs exposed a revision-identity annotation issue, which was
corrected before these checks; prior observed content remains retained.
Both final `collect` commands returned **2**, correctly indicating partial article
coverage despite all six successful feeds.

| Feed | Feed status | Listed | Full articles | Dec 6–13 observed new |
|---|---|---:|---:|---:|
| Security advisories | OK | 40 | 40 | 8 |
| Field notices | OK | 10 | 0; sign-in required | 1 |
| End of sale | OK | 10 | 10 | 0 |
| End of software support | OK | 10 | 10 | 0 |
| Software releases | OK | 20 | Not required | 2 |
| Webinars | OK | 10 | Not required | 0 |

The manual Sunday replay is `var/issues/2026-12-13.json`, covering
`2026-12-06T10:00:00+00:00` inclusive through `2026-12-13T10:00:00+00:00`
exclusive. It contains **11 selected new items**, all official HTTPS links, six
feed inventories/statuses and eight coverage-gap messages. SQLite integrity is
`ok`. State directories are 0700; database and JSON are 0600. JSON size: 292,333 bytes.

The default Friday dry-run separately produced `var/issues/2026-12-11.json` with
10 selected new items (including one earlier CloudVision release). The manual
Sunday replay and production Friday window intentionally differ.

Inspection and frozen-output checks:

```sh
python3 - <<'PY'
import hashlib, json, sqlite3, subprocess
from pathlib import Path
p = Path('var/issues/2026-12-13.json')
before = hashlib.sha256(p.read_bytes()).hexdigest()
subprocess.run(['python3', '-m', 'sp_weekly', 'dry-run', '--cutoff', '2026-12-13'], check=True)
assert hashlib.sha256(p.read_bytes()).hexdigest() == before
e = json.loads(p.read_text())
assert len(e['feeds']) == 6 and len(e['selected']) == 11
assert sum(f['listed_count'] for f in e['feeds']) == 100
assert sum(f['article_ok'] for f in e['feeds']) == 60
assert all(f['feed_status'] == 'ok' for f in e['feeds'])
assert len(e['feeds'][1]['article_gaps']) == 10
for f in e['feeds']:
    print(f['key'], f['observed_new'], f['observed_revised'], f['gaps'])
for i in e['selected']:
    assert i['url'].startswith('https://www.arista.com/')
    print(i['id'], i['published_at'], i['url'])
c = sqlite3.connect('var/evidence.sqlite3')
assert c.execute('pragma integrity_check').fetchone()[0] == 'ok'
print(before)
PY
```

Frozen replay SHA-256:
`a6e66a9d058a7642843945bc1fa171d87efe9fc59e1c1460b1020088455d5e84`.
Inventory inspection also verified SA-0201/0203's article revision dates and both
SA-0231 rows, independently of unchanged feed publication timestamps.

Remaining gaps:

- Collection began after the replay window. Retained feeds cannot prove historical
  completeness or recover entries that rolled off before collection. Totals remain
  `null`; the observed counts above are lower bounds.
- Date-only revisions were first observed after the replay cutoff. Eight security
  notices have recent source-reported revision rows pending the next eligible
  issue: seven older notices plus newly published SA-0236. Their source dates and
  descriptions are retained, but not backdated as observed diffs. This explains
  the replay's zero selected revised notices despite visible historical rows.
- All 10 field notice full articles redirect to sign-in. Original notice URLs,
  public excerpts and truncation flags remain; complete field revision coverage
  is unknown. No login or challenge bypass was attempted.
- Manual collection only. Research, materiality review, rendering, unattended
  refreshes, mail and archive publication remain outside this implementation.
