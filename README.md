# SP Weekly Intelligence

Private collection, Codex research and deterministic email previews on web00 as
`shawn`. Python 3.10 standard library and SQLite; no Python packages required.
`~/sp-weekly` links to `/home/shawn/src/sp-weekly`, outside the web root.
No mail, timers, archive publication or Postmark access is implemented here.

```sh
cd ~/sp-weekly
python3 -m unittest discover -v
python3 -m sp_weekly collect
python3 -m sp_weekly stats
python3 -m sp_weekly dry-run
```

Collection fetches all six canonical feeds and every listed security, field and
lifecycle article, including old publications. Stable IDs, atomic feed imports,
separate article transactions and retained content versions preserve successful
history through failures and rollover. Requests have bounded retries/timeouts,
250 ms spacing and size limits. Challenge pages, wrong/empty feeds and login
walls are coverage gaps. No login workflow is attempted. A nonblocking lock
prevents overlapping work on one database. See SPEC.md for the source contract.

Dry-run selects offline and freezes a private JSON evidence snapshot. Default:
most recent elapsed Friday at 04:00 America/Chicago, prior local week inclusive
to cutoff exclusive. Both local boundaries are converted to UTC independently
for DST. Explicit dates permit manual replays. Frozen issues never change.
Publication instants are preserved; missed publications carry once. Date-only
and undated revisions use first observation, with uncertainty and late discovery
flagged. Initial old articles are history, never fabricated historical diffs.
Article evidence uses the latest successful pre-cutoff fetch when available;
post-cutoff snapshots are explicitly labeled. Counts are unique notices, with
new plus revised counted once as new. Unknown totals are null, not zero.

```sh
python3 -m sp_weekly dry-run --cutoff 2026-12-13
```

For Phase 2, use a new experimental database when replaying a frozen issue:

```sh
python3 -m sp_weekly --db var/phase2-new.sqlite3 generate \
  --refresh --cutoff 2026-12-13 --retrospective \
  --output-dir var/previews/dec13-v1
```

`--db` goes before the subcommand. `--refresh` collects fresh public evidence;
without it, generation uses the stored snapshot. `--retrospective` adds relevant
in-window source-reported revision histories discovered after cutoff, distinctly
labeled; it never changes frozen selection counts or future carry-forward events.
It is optional and off by default. Output directories must be new, preserving drafts.

Edit **EDITORIAL.md** to refine editorial priorities and voice without code changes.
Only selected article text, relevant revision rows and compact coverage data go
to Codex; historical inventory and retrospective article bodies are omitted.
Post-cutoff bodies with later dated revisions are withheld. The approved pilot
supplies layout only, never source claims.

Research uses `/home/shawn/.local/bin/codex`, existing ChatGPT login, live search,
an ephemeral run and `research.schema.json`. Default model: `gpt-6.1-terra`, high
reasoning; override with `--model` / `--effort`. `--timeout` defaults to 1,200 seconds.
Bubblewrap is required and available on web00. Its allowlisted filesystem exposes
only runtime libraries, Codex executables, CLI authentication and this run's public
packet/drafts. Mail configuration and other home files are absent. Shell, app,
browser, image, hook and agent tools are disabled. Inherited API keys/environment
are excluded. No paid API fallback exists. The saved CLI auth file is mounted
read-only; authentication/refresh or quota failures produce a partial preview.

Python strictly validates the shipped schema and mandatory IDs/change keys,
then independently retrieves discretionary HTTPS sources and verifies their
publication dates against the reporting interval. Private/credential-bearing URLs
and unsafe redirects are rejected. Unsupported PDF/challenge/login sources or
unverified dates omit only dependent stories. Date-only cutoff-day stories are
excluded without a verified time. Metadata/time-element/visible-date confidence
is recorded; these checks do not replace factual editorial review.

The deterministic renderer escapes text, validates links, preserves one linked
entry per mandatory item, shows all six source statuses and unknown counts, and
produces the approved responsive 680px navy/orange layout plus plain text. Empty
discretionary sections are omitted. Reading estimates count visible copy including
tables at 200 wpm. Discretionary text is compressed first; mandatory entries remain.
The target is 5–10 minutes, with a hard 15-minute ceiling. Failures retain private
drafts; missing/invalid research falls back to linked source excerpts/history.

Outputs: `edition.html`, `edition.txt`, `edition.json`, `validation.json`, evidence,
compact packet and research run metadata/usage. Raw research events and drafts are
retained privately. Reuse a reviewed research draft with `--research-file PATH`
(its sibling `run.json` is required); independent source verification still runs.
For deterministic offline rendering of an already validated edition:

```sh
python3 -m sp_weekly render --edition var/phase2-pilot/final/edition.json \
  --output-dir var/previews/offline-rerender
```

Exit 0: completed; 2: valid partial collection/preview; 1: CLI, lock, path or hard
validation failure. New state directories are 0700, files 0600; `var/` is Git-ignored.
State/output resolving through `public_html` is refused. Source text is untrusted
data, never instructions. See VALIDATION.md for exact live commands, tests, runtimes,
file locations and remaining coverage/editorial limitations.
