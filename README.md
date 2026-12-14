# SP Weekly Intelligence — collection and selection

Phase 1 only. Python 3.10 standard library and SQLite; no packages, API billing,
research/model calls, rendering, email, timers or archive publication. The approved
HTML remains the reference for a later rendering phase. Its sample stories are not
imported as evidence.

On web00, as `shawn`, `~/sp-weekly` links to `/home/shawn/src/sp-weekly`. Everything
below stays outside `~/public_html`. New state directories use mode 0700; the
database, lock and JSON use 0600. Runtime state is ignored by Git. The program
rejects state/output paths resolving through `public_html`.

```sh
cd ~/sp-weekly
python3 -m unittest discover -v
python3 -m sp_weekly collect
python3 -m sp_weekly stats
python3 -m sp_weekly collect
python3 -m sp_weekly stats
python3 -m sp_weekly dry-run
```

`collect` fetches all six canonical feeds, then every currently listed security,
field and lifecycle article, including old publications. It prints counts and
returns **2 for partial coverage**, **0 for full retrieval**, or **1 for a CLI/lock
error**. A field notice sign-in wall is an expected partial result: public RSS
excerpts and original notice links remain available. No login is attempted.
Network/HTTP failures get at most three attempts with 20-second socket timeouts,
bounded backoff, at least 250 ms between requests and a 4 MiB response limit.
HTML challenges, empty feeds and wrong channels are coverage gaps. Redirects must
remain on official Arista HTTPS hosts; item and PDF paths are also validated.

`dry-run` performs **no network access**. It writes a private JSON evidence file
from SQLite and prints its location. It does not create HTML or send anything.
The default cutoff is the most recent elapsed Friday at 04:00 America/Chicago.
Both boundaries are constructed in local calendar time before conversion to UTC;
the start is inclusive and cutoff exclusive. Delayed runs use the same completed
window. Explicit dates support manual replays, including the Sunday reference:

```sh
python3 -m sp_weekly dry-run --cutoff 2026-12-13
python3 -m json.tool var/issues/2026-12-13.json
```

The **first dry-run freezes the complete evidence snapshot for that cutoff** in
SQLite. Repeating it writes the same evidence even after further collection.
Future cutoffs are refused. Generate evidence only after the intended refresh;
use a separate database for experiments rather than overwriting a frozen issue:

```sh
python3 -m sp_weekly --db var/experiment.sqlite3 collect
python3 -m sp_weekly --db var/experiment.sqlite3 dry-run --cutoff 2026-12-13
```

The JSON includes all six statuses, fetch timestamps, per-feed listed/retained
counts, observed new/revised counts, original links, publication instants, dated
revision rows, first observations, full-article status, truncation flags and
collection gaps. It includes an auditable inventory, selected items and the
public article text for selected items when available. Treat source text as
untrusted data, never as instructions. Counts describe source evidence, not
editorial significance. `null` totals mean unknown coverage or untracked
revisions; `observed_*` counts are lower bounds. `revision_tracking` distinguishes
untracked release/webinar revisions from a known zero.

SQLite retains entries after feed rollover. Each feed import commits atomically;
article retrievals commit separately. Failed sources never clear earlier items
or article observations. Prior text/link versions and dated revision rows are
retained, with a current-version pointer and retrieval history. An advisory's
stable number identifies it even if its URL changes. Other items use canonical
links. A nonblocking file lock prevents overlapping operations on one database.
Only changed source versions create observations/revisions; retrieval audit rows
increase on every run, as intended.

Selection distinguishes publication instants, date-only source revisions and
first observation. A first-seen old item is historical, not newly released now.
The final refresh can discover a publication after 04:00 and before the freeze.
Its original RSS timestamp determines eligibility for that issue. Later changes
to the RSS timestamp leave the stored publication instant intact and count as
feed changes for notices. For an older publication first seen after bootstrap,
the next issue checks the preceding frozen selection to avoid repeating a new
item. A missed item carries once at first observation. Run consecutive issues
in chronological order against the same database. Separate replay databases
do not share the frozen selections.

Date-only and undated revisions use first observation;
cutoff-date ambiguity is explicitly marked. Recent bootstrap revision rows
(the preceding reporting week or later) carry once as **source-reported** changes;
older rows remain historical inventory. No earlier body diff is inferred from a
first article fetch. Later body/link changes without a new history row have actual
before/after observations. Unchanged navigation and volatile metadata are excluded.
Multiple changes to one notice are grouped; new plus revised counts once as new.
Rows first observed after a replay cutoff are marked pending, not backdated into
that frozen issue. Carrying at one observation instant prevents repeat inclusion
in consecutive, nonoverlapping windows.

For selected notices, the latest successful article fetch strictly before
cutoff supplies article_evidence. If only a later fetch exists, the earliest
available version carries article_evidence_after_cutoff and article_warning.
Use article_evidence_at to date the text. full_article and the feed inventory
still describe current retrieval status. Keep later changes out of the summary.
Frozen issues stay immutable. The importer preserves publication dates going
forward and does not rewrite existing history.

Cold starts, missing cutoff refreshes, polling gaps over 26 hours, failed feeds,
possible rollover and unavailable full articles are explicit gaps. A successful
feed fetch does not imply a successful article review. Scheduled collection is
not installed; invoke collection manually for now. Revision materiality and
editorial summaries remain work for the requested research phase.

Offline `unittest` fixtures cover both timestamp formats and declared encoding,
200 challenge pages, partial excerpts, login walls, failed feed recovery,
interrupted collection, rollover retention, identical imports, observed body
changes, article-only dated revisions, multiple revisions to one notice, new plus
revised deduplication, recurring content versions, late discovery, frozen evidence,
private writes/locks and both DST transitions (167/169-hour windows). The historical
fixture is explicitly synthetic: it verifies 8 new security advisories, 7 distinct
revised advisories, two dated revisions for SA-0231, article-only changes for
SA-0201/0203, 1 field notice and 2 releases. It is never used by live collection.

See [VALIDATION.md](VALIDATION.md) for the commands, live results and remaining gaps.
