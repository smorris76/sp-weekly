import argparse
import json
import os
import sys
from datetime import datetime, timezone
from .collection import collect, utc_now
from .sources import SourceError
from .storage import connect, exclusive, private_path
from .weekly import freeze, write_private_json


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description='Private SP Weekly collection, research and previews. No mail or publishing.')
    parser.add_argument('--db', default='var/evidence.sqlite3', help='Private SQLite path')
    commands = parser.add_subparsers(dest='command', required=True)
    commands.add_parser('collect', help='Fetch all six feeds and public notice articles')
    dry = commands.add_parser('dry-run', help='Offline selection: freeze/write private JSON from collected evidence')
    dry.add_argument('--cutoff', help='Local date at 04:00 Central; default most recent Friday cutoff. Explicit dates permit manual replay.')
    dry.add_argument('--output', help='Private output path; default var/issues/<cutoff-date>.json beside database')
    commands.add_parser('stats', help='Print item, revision and observation counts')
    gen = commands.add_parser('generate', help='Research and render a private briefing; never deliver or publish')
    gen.add_argument('--cutoff', help='Local reporting date at 04:00 Central')
    gen.add_argument('--output-dir', default='var/previews/' + datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ'))
    gen.add_argument('--refresh', action='store_true', help='Collect fresh public evidence before freezing; use an experimental DB for replays')
    gen.add_argument('--retrospective', action='store_true', help='Add clearly labeled source-reported in-window revision histories discovered after cutoff')
    gen.add_argument('--model', default='gpt-6.1-terra')
    gen.add_argument('--effort', choices=('low','medium','high','xhigh','max'), default='high')
    gen.add_argument('--timeout', type=int, default=1200)
    gen.add_argument('--research-file', help='Reuse a private research JSON with its sibling run.json; source/date verification still runs')
    preview = commands.add_parser('render', help='Offline rerender of an already validated edition JSON')
    preview.add_argument('--edition', required=True)
    preview.add_argument('--output-dir', required=True)
    args = parser.parse_args()
    try:
        if args.command == 'render':
            from .pipeline import rerender
            print(json.dumps(rerender(args.edition, args.output_dir), indent=2))
            return 0
        path = private_path(args.db)
        with exclusive(path.with_suffix('.lock')):
            db = connect(path)
            try:
                if args.command == 'generate':
                    from .pipeline import generate
                    result = generate(db, args)
                    print(json.dumps(result, indent=2))
                    return 2 if result['research_status'] == 'partial' else 0
                if args.command == 'collect':
                    result = collect(db)
                    print(json.dumps(result, indent=2))
                    return 2 if any(f['status'] != 'ok' for f in result['feeds']) else 0
                if args.command == 'stats':
                    print(json.dumps({table: db.execute('SELECT count(*) FROM ' + table).fetchone()[0]
                                      for table in ('items', 'revisions', 'observations', 'runs')}, indent=2))
                    return 0
                # Check output destination before freezing the issue.
                if args.output:
                    private_path(args.output)
                evidence = freeze(db, args.cutoff, utc_now())
                output = args.output or path.parent / 'issues' / (evidence['cutoff_local'][:10] + '.json')
                result = write_private_json(output, evidence)
                print(json.dumps(dict(path=str(result), cutoff=evidence['cutoff_local'],
                                      selected=len(evidence['selected']), gaps=len(evidence['gaps']),
                                      coverage_complete=evidence['coverage_complete']), indent=2))
                return 0
            finally:
                db.close()
    except (SourceError, ValueError, OSError) as e:
        print('sp-weekly: ' + str(e), file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
