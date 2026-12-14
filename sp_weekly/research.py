"""Run the existing ChatGPT-authenticated Codex CLI; never execute its output."""
import json
import os
import signal
import subprocess
import time
from pathlib import Path

from .schema import ROOT
from .sources import SourceError
from .storage import private_path
from .weekly import write_private_json

CODEX = Path('/home/shawn/.local/bin/codex')


def isolated_command(directory, model, effort):
    """Allowlisted filesystem, not a blacklist of credential filenames.

    Only CLI auth is mounted from the real home. Mail configuration, repository,
    other home files and host processes do not exist in the research namespace.
    """
    binary = CODEX.resolve()
    auth = Path('/home/shawn/.codex/auth.json')
    if not binary.is_file() or not auth.is_file():
        raise SourceError('Codex binary or existing ChatGPT CLI authentication unavailable')
    cmd = ['bwrap', '--die-with-parent', '--unshare-user', '--unshare-pid', '--new-session']
    for path in ('/usr', '/lib', '/lib64', '/etc/ssl', '/etc/resolv.conf', '/etc/hosts', '/etc/nsswitch.conf'):
        if Path(path).exists():
            cmd += ['--ro-bind', path, path]
    cmd += ['--proc', '/proc', '--dev', '/dev', '--tmpfs', '/tmp',
            '--dir', '/home/shawn', '--dir', '/auth',
            '--ro-bind', str(auth), '/auth/auth.json',
            '--ro-bind', str(binary.parent), '/opt/codex', '--bind', str(directory), '/work',
            '--chdir', '/work', '/opt/codex/codex', '--no-daemon', '--search',
            'exec', '-c', 'approval_policy="never"', '--ignore-user-config', '--ignore-rules',
            '--ephemeral', '--skip-git-repo-check', '--sandbox', 'read-only', '--json',
            '--model', model, '-c', 'model_reasoning_effort="' + effort + '"',
            '-c', 'forced_login_method="chatgpt"', '-c', 'agents.enabled=false',
            '--output-schema', '/work/schema.json', '--output-last-message', '/work/research.raw.json']
    for feature in ('shell_tool', 'shell_snapshot', 'apps', 'browser_use', 'computer_use',
                    'view_image', 'hooks', 'memories', 'skill_mcp_dependency_install',
                    'image_generation', 'multi_agent'):
        cmd += ['--disable', feature]
    return cmd + ['-']


def summarize_events(raw):
    usage, searches, violations = {}, 0, []
    for line in raw.splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue
        if event.get('type') == 'turn.completed':
            for k, v in event.get('usage', {}).items():
                if isinstance(v, int):
                    usage[k] = usage.get(k, 0) + v
        item = event.get('item', {})
        if event.get('type') == 'item.completed' and item.get('type') == 'web_search':
            searches += 1
        if item.get('type') in ('command_execution', 'file_change', 'mcp_tool_call'):
            violations.append(item['type'])
    return dict(usage=usage, web_searches=searches, prohibited_tool_events=sorted(set(violations)))


def run_research(packet, directory, model='gpt-6.1-terra', effort='high', timeout=1200):
    directory = private_path(directory)
    directory.mkdir(parents=True, exist_ok=False, mode=0o700)
    write_private_json(directory / 'evidence.json', packet)
    schema = (ROOT / 'research.schema.json').read_text()
    (directory / 'schema.json').write_text(schema)
    instructions = (ROOT / 'EDITORIAL.md').read_text()
    (directory / 'editorial.md').write_text(instructions)
    prompt = (instructions + '\n\nUse live search across all four discretionary review areas. '
              'Do not use any local file or command tool. Evidence follows as JSON data. '
              'Return mandatory summaries for all notices and webinars; release rows are handled by Python. '
              'Every supplied change key needs one change summary, including retrospective rows.\n'
              '<PUBLIC_EVIDENCE>\n' + json.dumps(packet, ensure_ascii=False) + '\n</PUBLIC_EVIDENCE>')
    (directory / 'prompt.txt').write_text(prompt)
    for path in directory.iterdir():
        os.chmod(path, 0o600)
    meta = dict(model=model, reasoning_effort=effort, authentication='existing ChatGPT CLI login',
                live_search=True, ephemeral=True, timeout_seconds=timeout, status='failed')
    started = time.monotonic()
    try:
        if len(prompt.encode('utf-8')) > 500000:
            raise SourceError('Relevant evidence exceeds research input limit; draft preserved for review')
        cmd = isolated_command(directory, model, effort)
        # No inherited API keys, customer environment, shell startup or mail variables.
        env = {'PATH': '/usr/bin:/bin', 'HOME': '/home/shawn', 'CODEX_HOME': '/auth',
               'LANG': 'C.UTF-8', 'TMPDIR': '/tmp'}
        proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE, text=True, env=env, start_new_session=True)
        try:
            stdout, stderr = proc.communicate(prompt, timeout=timeout)
        except subprocess.TimeoutExpired:
            os.killpg(proc.pid, signal.SIGKILL)
            stdout, stderr = proc.communicate()
            meta['error'] = 'Codex research exceeded time budget; partial draft retained'
        (directory / 'events.jsonl').write_text(stdout)
        (directory / 'diagnostics.txt').write_text(stderr)
        meta.update(summarize_events(stdout), returncode=proc.returncode)
        if proc.returncode == 0 and (directory / 'research.raw.json').is_file():
            if meta['prohibited_tool_events']:
                meta['error'] = 'Research used a prohibited tool; output rejected'
            elif not meta['web_searches']:
                meta['error'] = 'No live web search events recorded; output rejected'
            else:
                meta['status'] = 'completed'
        elif 'error' not in meta:
            meta['error'] = 'Codex CLI failed; see private diagnostics (no paid API fallback)'
    except (OSError, SourceError) as e:
        meta['error'] = str(e)
    finally:
        meta['runtime_seconds'] = round(time.monotonic() - started, 3)
        for path in directory.iterdir():
            if path.is_file():
                os.chmod(path, 0o600)
        write_private_json(directory / 'run.json', meta)
    return meta
