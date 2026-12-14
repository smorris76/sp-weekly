# SP Weekly Intelligence

## Objective

Give Shawn and regional service provider SEs a Friday briefing they can finish during weekly planning. Prioritize awareness, useful account-team discussion and technical currency. Use an internal technical voice and public information. Write an independent briefing that colleagues can use to prepare their own communications. Avoid corporate branding and customer-specific claims.

## Delivery and clock

Deliver the full HTML briefing with a plain-text alternative to personal Gmail by 5 AM every Friday in America/Chicago. Target 5–10 minutes, with a hard ceiling of 15 minutes. Use 200 words per minute as a planning estimate, counting visible copy including tables. Compress discretionary coverage first. Preserve a linked entry for every mandatory item, even on busy weeks.

The proposed reporting cutoff is Friday 4 AM Central. Select from the prior Friday 4 AM inclusive to this Friday 4 AM exclusive. Compute both boundaries in local calendar time with zoneinfo, then convert to UTC. The server uses UTC. Account for daylight saving changes, delayed runs and manual replays. Freeze each issue's cutoff so reruns are consistent. The Sunday pilot is an example, not the production schedule.

## Phase 1 • Collection

Use the following canonical URLs directly. All six returned valid XML with Python urllib on web00. Paths without /en/ sometimes returned HTTP 200 with a JavaScript challenge.

- Security advisories — https://www.arista.com/en/support/advisories-notices/security-advisory-rss
- Field notices — https://www.arista.com/en/support/advisories-notices/field-notice-rss
- End of sale — https://www.arista.com/en/support/advisories-notices/end-of-sale-rss
- End of software support — https://www.arista.com/en/support/advisories-notices/end-of-support-rss
- Software releases — https://www.arista.com/en/support/release-notes
- Webinars — https://www.arista.com/en/company/news/webinars-rss

Collect daily and refresh for the Friday issue. Some feeds retain only ten entries. Store normalized items, dated changes, source links, retrieval status and timestamps in SQLite. Retain entries after they leave the feed. Use stable identifiers, bounded timeouts, polite retries, overlap protection and atomic writes. Parse XML from bytes respecting declared encoding. Support RFC-style dates and release timestamps such as 2026-12-12 00:26:12 +0000. Accept official release PDF and webinar paths outside the notices tree. Validate final URLs and real channel contents. Treat unexpected HTML, login walls, invalid XML and suspicious empty results as coverage gaps.

Read public full security and lifecycle articles for every currently listed item, including old publication dates. Inspect revision tables even when the RSS excerpt is unchanged. Compare substantive article content, excluding navigation and volatile metadata. Keep dated revision rows and prior observations. A newly seen old article on first collection is not automatically a new release. Distinguish the publication instant, a date-only revision and first observation. For date-only changes, use first observation when available and flag uncertain cutoff cases. Carry late-discovered changes forward once with a clear label. Never fabricate a historical diff from a current article alone.

Count unique notices per category. Group multiple in-window revisions for one notice, describe each material change and count the notice once. For a new item revised in the same window, list it once as new with its changes. Include public field notice RSS excerpts, indicate truncation and link to the sign-in page through the original notice URL. No login workflow. Report an unavailable full article separately from a successful feed fetch.

### Acceptance checks

- Two identical imports give identical item and revision counts. Verify boundaries across both DST transitions and a failed feed followed by recovery.
- Test a challenge page with status 200, a partial excerpt, both timestamp formats, an old unchanged publication date with a new revision, and two revisions to one notice.
- Historical reference for Dec 6–13, 2026 at 4 AM Central: 8 new security advisories, 7 distinct revised advisories, 1 field notice, 2 releases and no other new entries. SA-0231 had two revisions. SA-0201 and SA-0203 required full articles to identify changes. Use fixtures for historical tests. Live feeds roll over.

## Phase 2 • Research and rendering

Use /home/shawn/.local/bin/codex with existing ChatGPT login. Noninteractive read-only execution and live search worked on web00. Use an ephemeral run with live search and structured output via a JSON schema. Keep research in an isolated working directory with no access to mail credentials. Validate source links, dates, required item IDs and coverage independently in Python. Do not substitute paid API calls when access or quota fails. Preserve private drafts and identify any failed research stage.

### Editorial order

Start with This Week in Brief, up to five consequential bullets for a 30-second read. Give each item a concise factual summary and original link. Add a labeled SE perspective only when it provides a specific useful implication. Preserve uncertainty, distinguish announcement dates from transaction dates and prefer primary evidence. Do not repeat old stories without a new development.

1. Arista advisories and notices. Complete coverage of all new and revised notices. Highlight material revisions, affected products, severity and remediation caveats when supported. Compress administrative revisions into a table.
2. Arista product and engineering. Every release gets product, version, date and release notes link only. Every webinar gets a title, link and one sentence. Distinguish posting dates from confirmed event dates. Select significant public product and engineering news.
3. Service provider industry. Prioritize North America for business and industry coverage and global technical developments relevant to regional operators. Cover regional and national ISPs, fiber and cable, wholesale transport and wavelengths, IX and interconnection, mobile operators and transport. Include M&A, financing, grants and regulation when likely to affect spending. Include outages only with credible technical causes or architectural lessons. Exclude routine corporate news, CDN, edge, cloud and neocloud coverage.
4. Competitive intelligence. Track Cisco, Juniper/HPE, Nokia, Ciena, DriveNets, Calix, IP Infusion, Adtran, Smartoptics and Ribbon. Select consequential products, deployments, lifecycle decisions, pricing, licensing and strategy. Competitor advisories qualify only for exceptional operational consequences.
5. Network automation. Significant developments in AVD, ANTA, NetBox, Nautobot and OpsMill Infrahub. Containerlab only for major functionality. Skip routine patches unless behavior changes materially. Exclude routine Nornir, Ansible, netlab, OpenConfig and gNMI coverage. No standalone standards or professional development section.

No filler, arbitrary quotas or unverified statements of completeness. Omit empty discretionary sections. End with all six feed statuses, new and revised counts where applicable, partial reviews and failures. Distinguish zero from unknown. Include an independent AI-assisted editorial disclaimer.

Use the adjacent pilot for typography, spacing and hierarchy. Render a responsive 680px email with inline styles, a navy #16325B header, #146095 links and #d47122 accents. No logos or suggestion of Arista endorsement. Replace pilot labels, dates and sample stories for production. Check narrow screens, long links and visible word count. Generate a private HTML and plain-text preview before enabling delivery.

## Phase 3 • Delivery and scheduling

One real test from web00 reached Gmail. No further test send is needed for initial development.

- Postmark server SP Weekly Intelligence, Default Broadcast Stream. Verify the stream ID against the working test configuration. The requested ID was broadcast.
- From SP Weekly Intelligence <sp-weekly@smorris.net>
- To shawn@smorris.com only
- Token at ~/.config/sp-weekly/postmark.token on web00. Keep owner-only access. Backup in 1Password.
- Use the Postmark HTTPS email API with HTML and plain text, preserving the required unsubscribe mechanism. No Postfix changes. Record the issue ID and returned MessageID. Distinguish acceptance from delivery. Prevent duplicate sends on retries and concurrent runs. Reconcile ambiguous sends before retrying.
- Propose systemd timers with an explicit America/Chicago timezone and verify next trigger times on web00. Run collection daily and start Friday generation at 4 AM Central. Check noninteractive PATH, HOME, Codex authentication and time budget. Surface partial coverage in the issue. On total failure record a visible error and provide a failure alert path independent of successful newsletter delivery. Test using simulated failures before enabling unattended runs.

## Later • Web archive

On web00 use ~/public_html/sp-weekly, equivalent to /home/shawn/public_html/sp-weekly for this account. Keep a stable index.html showing the latest edition with chronological links to dated HTML editions. No search infrastructure. Publish static content atomically after successful delivery when archive publication is enabled. Exclude personal address, recipient-specific unsubscribe or tracking links, secrets, logs, raw inputs and drafts. Do not use the former advisories path, launchd or rsync workflow.
