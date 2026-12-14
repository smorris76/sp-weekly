import argparse
import json
import os
import sys
from .collection import collect, utc_now
from .sources import SourceError
from .storage import connect, exclusive, private_path
from .weekly import freeze, write_private_json


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description='Private SP Weekly collection and evidence. No mail or publishing.')
    parser.add_argument('--db', default='var/evidence.sqlite3', help='Private SQLite path')
    commands = parser.add_subparsers(dest='command', required=True)
    commands.add_parser('collect', help='Fetch all six feeds and public notice articles')
    dry = commands.add_parser('dry-run', help='Offline selection: freeze/write private JSON from collected evidence')
    dry.add_argument('--cutoff', help='Local date at 04:00 Central; default most recent Friday cutoff. Explicit dates permit manual replay.')
    dry.add_argument('--output', help='Private output path; default var/issues/<cutoff-date>.json beside database')
    commands.add_parser('stats', help='Print item, revision and observation counts')
    args = parser.parse_args()
    try:
        path = private_path(args.db)
        with exclusive(path.with_suffix('.lock')):
            db = connect(path)
            try:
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
    except (SourceError, ValueError) as e:
        print('sp-weekly: ' + str(e), file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
