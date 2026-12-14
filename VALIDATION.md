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
- At the end of Phase 1, research, rendering, unattended refreshes, mail and archive
  publication remained outside the implementation. Phase 2 is recorded below.

# Phase 2 — December 14, 2026

Before changing code, **all 29 existing tests passed** on web00 with Python 3.10.12,
at repository commit `807f144`. The completed suite passes **50 tests** (29 existing,
21 new, all offline). The latest full run completed in 12.039 seconds. New checks
cover strict schema/semantic validation, missing mandatory/change fallback,
reporting boundaries, independent source dates, unsafe/private URLs, input
minimization, lookahead exclusion, failure/recovery, escaping, deterministic
HTML/plain text, reading ceilings, private writes and isolated CLI configuration.

No Python packages were installed. The implementation uses the standard library,
SQLite and the already installed Bubblewrap/Codex executables. No mail credentials,
delivery API, cron/systemd configuration or public archive were accessed or changed.

Fresh collection command:

```sh
python3 -m sp_weekly --db var/phase2-experiment.sqlite3 collect
```

It ran from **01:27:18 to 01:27:56 UTC**, 38 seconds, on December 14. All six feeds
returned valid XML: security 40, field 10, sale 10, support 10, releases 20, webinars
10. All 60 public security/lifecycle articles were retrieved. All 10 field notice
articles required sign-in; public excerpts survived. Exit 2 correctly indicated
partial article coverage. The experimental database passes SQLite integrity checks.

The replay freezes **December 13, 2026 at 04:00 America/Chicago**:
`2026-12-06T10:00:00+00:00` inclusive to `2026-12-13T10:00:00+00:00` exclusive.
The original database was not used for writes. The original December 13 JSON still
has SHA-256 `a6e66a9d058a7642843945bc1fa171d87efe9fc59e1c1460b1020088455d5e84`.

The compact research packet has **18 items**, rather than the 100-item inventory:
8 new security notices, 1 field notice, 2 releases and 7 retrospective older
advisories. Only selected article bodies and relevant dated rows were submitted;
retrospective full bodies and unrelated historical rows were withheld. The actual
submitted prompt was **88,630 bytes**. Raw prompts and model events are retained
under `var/phase2-pilot/research-3/` for private audit.

Codex was invoked through `sp_weekly.research.run_research`, equivalent to this
reusable invocation against the saved public packet:

```sh
python3 - <<'PY'
import json
from sp_weekly.research import run_research
packet = json.load(open('var/phase2-packet.json'))
print(run_research(packet, 'var/phase2-pilot/research-new',
                   model='gpt-6.1-terra', effort='high', timeout=1200))
PY
```

The runner uses a Bubblewrap allowlist, ephemeral read-only `codex exec`, live search,
`--ignore-user-config`, disabled shell/app/browser/agent tools and schema output.
Only saved ChatGPT CLI auth is mounted from the real home, read-only. No Postmark
directory exists in that namespace. The child environment contains no API keys.
The original authentication file contents were never placed in a prompt or log.

Research results:

| Measure | Successful live run |
|---|---:|
| Model | `gpt-6.1-terra` |
| Reasoning effort | `high` |
| Authentication | Existing ChatGPT login |
| Research runtime | 122.157 seconds |
| Completed web-search events | 5 |
| Prohibited tool events | 0 |
| CLI input tokens | 308,952 |
| Cached input tokens, included above | 241,792 |
| CLI output tokens | 6,033 |
| Reported reasoning output tokens | 45 |

Two setup attempts are preserved separately. The unsupported generic `gpt-6.1`
alias failed in 2.722 seconds without reported usage. A tool-host mount omission
produced a feed-only draft in 91.934 seconds, with 96,588 input / 4,855 output tokens;
it was rejected because it recorded no live searches. Mounting the installed
`codex-code-mode-host` alongside the CLI resolved this. Total reported usage across
attempts: **405,540 input** (305,920 cached) and **10,888 output** tokens. No API-key
or paid-API fallback was used.

The successful model returned schema-valid JSON covering all 16 notice summaries;
Python supplies the two release rows without editorial embellishment. Source
verification initially rejected the Golden State PDF and the SEC Ciena endpoint.
Editorial review substituted the same authority release as accessible HTML and
the issuer-hosted earnings release. An initial issuer fetch failed, then recovered
on the final check. All three final discretionary sources have independently
verified in-window dates:

- Golden State Connect Authority Tehama construction announcement, republished by
  Broadband Communities: metadata `2026-12-10T22:21:00+00:00`.
- Ciena fiscal results/outlook on its investor site: metadata
  `2026-12-10T06:00:00+00:00`.
- NetBox 4.7.7 on GitHub: page time element `2026-12-08T22:18:08+00:00`. This weaker
  date-evidence basis remains recorded for editorial review.

The reviewed draft retains source-URL curation provenance and the untouched model
output. Final fact checking replaced an unsupported comparison to prior Ciena
guidance with its stated forecast, and used the authority's fiber-infrastructure
mileage wording. Publication dates, forecasts and actual results remain distinct.

Generation / offline verification commands used:

```sh
python3 -m sp_weekly --db var/phase2-experiment.sqlite3 generate \
  --cutoff 2026-12-13 --retrospective \
  --research-file var/phase2-pilot/curated-research/research.raw.json \
  --output-dir var/phase2-pilot/final
python3 -m sp_weekly render \
  --edition var/phase2-pilot/reviewed-edition.json \
  --output-dir var/phase2-pilot/factchecked
python3 -m unittest discover -q
```

Output directories are write-once; the first verified preview was preserved as
`var/phase2-pilot/verified-first/`. The final offline-reviewed output was moved to
`var/phase2-pilot/final/`; prior drafts remain private. For a new one-command run,
use the README's `generate --refresh` example with a new experimental database
and output directory. For reproducible offline rerendering, use the final
`edition.json` and a new output directory.

Successful generation stages were run separately during implementation: collection
38 seconds, live research 122.157 seconds, source verification/initial rendering
4.215 seconds, and final offline rendering under one second. This is approximately
**2 minutes 45 seconds of successful generation time**, excluding manual review,
development and the 94.656 seconds spent on the two failed setup attempts. The
saved validation JSON distinguishes generation time from offline rerender time.

Final artifacts, all under `/home/shawn/src/sp-weekly/var/phase2-pilot/final/`:

- `edition.html` — responsive private HTML preview matching the approved pilot's
  typography, 680px layout and navy/link/orange palette.
- `edition.txt` — plain text with source URLs.
- `edition.json` — reviewed, validated editorial data and provenance.
- `validation.json` — reading/coverage results and independent source checks.
- `evidence.json`, `packet.json`, `research-run.json` — collection evidence, minimized
  research context and model/runtime/usage metadata.

The final edition has **1,987 visible words**, a **10-minute** reading estimate,
**18/18 mandatory entries**, **34 validated outbound links**, three discretionary
stories and no missing mandatory/change-key or schema errors. HTML and plain text
were rerendered offline and compared byte-for-byte. Source/model text is escaped.
Responsive CSS and long-link handling were checked structurally with offline tests;
cross-client Gmail rendering and pixel screenshots were not performed.

Coverage/editorial decisions and remaining limits:

- The cold start cannot prove historical completeness. All six unknown totals
  remain unknown; observed counts are lower bounds. Full articles were first
  retrieved after cutoff, with explicit snapshot warnings.
- The 7 older advisories and SA-0236's additional row are source-reported revision
  histories, clearly labeled retrospective. SA-0231's two rows remain grouped.
  Frozen observed revision counts and future carry-forward events are untouched.
- Field notice 0151 remains a truncated public excerpt; complete platform/remediation
  details and field revision coverage are unknown. No login/challenge bypass.
- Significant discretionary selections: Tehama open-access construction, Ciena's
  optical/financial outlook and NetBox's permission behavior. No arbitrary quotas
  or fillers; empty discretionary product coverage is omitted. Competitor and
  automation searches are explicitly selective, not claims of completeness.
- Out-of-window items, unsupported cutoff-day date-only stories and unretrievable
  sources are omitted with gaps. The primary-date checks support provenance and
  timing; they do not automatically prove every factual interpretation.
- Raw PDF verification is unsupported by the standard-library source checker;
  use a reviewed HTML equivalent or preserve a source gap. CLI auth refresh/quota
  failures retain a clearly partial source-linked preview; no paid fallback.
- Everything remains private. Delivery, timers and publication are outside Phase 2.

Official CLI references consulted: [non-interactive mode](https://learn.chatgpt.com/docs/non-interactive-mode)
and [configuration reference](https://learn.chatgpt.com/docs/config-file/config-reference).
