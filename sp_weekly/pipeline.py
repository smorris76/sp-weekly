import json
import os
import tempfile
import time
from pathlib import Path

from .collection import collect, utc_now
from .editorial import assemble
from .packet import make_packet
from .rendering import render
from .research import run_research
from .sources import SourceError
from .storage import private_path
from .weekly import freeze, write_private_json


def write_text(path, content):
    path = private_path(path)
    fd, name = tempfile.mkstemp(prefix='.preview-', dir=path.parent)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as f:
            f.write(content)
            f.flush()
            os.fsync(f.fileno())
        os.replace(name, path)
    finally:
        if os.path.exists(name):
            os.unlink(name)


def generate(db, args):
    started = time.monotonic()
    directory = private_path(args.output_dir)
    directory.mkdir(mode=0o700, parents=True, exist_ok=False)
    collection = collect(db) if args.refresh else None
    evidence = freeze(db, args.cutoff, utc_now())
    packet = make_packet(evidence, include_retrospective=args.retrospective)
    write_private_json(directory / 'evidence.json', evidence)
    write_private_json(directory / 'packet.json', packet)
    if args.research_file:
        raw_path = private_path(args.research_file)
        meta_path = raw_path.parent / 'run.json'
        meta = json.loads(meta_path.read_text()) if meta_path.exists() else dict(status='failed', error='No research run provenance supplied')
    else:
        meta = run_research(packet, directory / 'research', args.model, args.effort, args.timeout)
        raw_path = directory / 'research' / 'research.raw.json'
    write_private_json(directory / 'research-run.json', meta)
    draft, error = None, ''
    try:
        draft = json.loads(raw_path.read_text())
    except (OSError, ValueError):
        error = 'Research JSON unavailable or invalid; mandatory evidence fallback used'
    if meta['status'] != 'completed':
        error = meta.get('error', 'Research did not complete with verified live search')
    if draft is not None:
        write_private_json(directory / 'research-draft.json', draft)
    edition = assemble(packet, draft, research_error=error)
    edition['research_run'] = meta
    write_private_json(directory / 'edition.json', edition)
    try:
        html, plain, validation, edition = render(edition)
    except SourceError as e:
        write_private_json(directory / 'validation.json', dict(status='failed', error=str(e)))
        raise
    validation.update(generation_runtime_seconds=round(time.monotonic() - started, 3),
                      research=meta, collection=collection,
                      research_status=edition['research_status'],
                      editorial_decisions=edition['editorial_decisions'],
                      mode='private-preview-only')
    edition['generation_runtime_seconds'] = validation['generation_runtime_seconds']
    write_private_json(directory / 'edition.json', edition)
    write_text(directory / 'edition.html', html)
    write_text(directory / 'edition.txt', plain)
    write_private_json(directory / 'validation.json', validation)
    return dict(output_dir=str(directory), visible_words=validation['visible_words'],
                reading_minutes=validation['reading_minutes'],
                mandatory=validation['mandatory_rendered'], research_status=edition['research_status'],
                generation_runtime_seconds=validation['generation_runtime_seconds'], research=meta)


def rerender(edition_path, output_dir):
    started = time.monotonic()
    directory = private_path(output_dir)
    directory.mkdir(mode=0o700, parents=True, exist_ok=False)
    edition = json.loads(private_path(edition_path).read_text())
    html, plain, report, edition = render(edition)
    if 'research_run' in edition:
        report['research'] = edition['research_run']
    report.update(mode='private-preview-only', research_status=edition['research_status'],
                  editorial_decisions=edition['editorial_decisions'],
                  generation_runtime_seconds=edition.get('generation_runtime_seconds'),
                  rerender_runtime_seconds=round(time.monotonic() - started, 3))
    write_text(directory / 'edition.html', html)
    write_text(directory / 'edition.txt', plain)
    write_private_json(directory / 'edition.json', edition)
    write_private_json(directory / 'validation.json', report)
    return dict(output_dir=str(directory), visible_words=report['visible_words'],
                reading_minutes=report['reading_minutes'])
