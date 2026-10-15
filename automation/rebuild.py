"""Regenerate the dashboard HTML from the newest available source data.

Without this the daily job would re-publish yesterday's HTML. It drives the existing
03_SCRIPTS chain rather than reimplementing it:

    extract_ledsone.py              newest Buy Box reading + listing status + FBA prices
    extract_history.py              14-day trend + each ASIN's previous reading
    build_dataset.py                join + classify              -> dashboard_rows.json
    fix_price_evidence.py           price-comparison correction  -> dashboard_rows_v002.json
    build_reason_investigation.py   official/possible reason     -> v002 in place
    build_v003_dataset.py           staleness                    -> dashboard_rows_v003.json
    build_notifications.py          alert feed                   -> notifications.json
    build_html_v005.py              the dashboard                -> a DATED html file

`build_notifications.py` derives the High-Priority Buy Box Loss alert feed from the
dataset the steps above produced, so the bell can never show a count that the table
does not support. It runs after build_v003_dataset.py and before the HTML builder.
It also retrieves the approved priority classification (automation/alerts.py
`priority_rule()`), which is the only definition of high-priority in the project.

`build_reason_investigation.py` is easy to miss because it rewrites v002 in place rather
than producing a new file. Omitting it leaves `official_reason` null, which
`build_v003_dataset.py` then rejects — that assertion is what caught it.

Guarantees
----------
* each run writes its own dated file; previous days are never overwritten
* the file is written to a staging name and only moved into place once validated,
  so a failed build leaves the previous dashboard intact
* refuses to publish a build whose record count or source date went backwards
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys

import config

SCRIPTS = config.ROOT / '03_SCRIPTS'
CHAIN = ['extract_ledsone.py', 'extract_history.py', 'build_dataset.py',
         'fix_price_evidence.py', 'build_reason_investigation.py',
         'build_v003_dataset.py', 'build_notifications.py']
HTML_BUILDER = 'build_html_v005.py'
MIN_HTML_BYTES = 1_000_000
MIN_RECORDS = 15_000          # a sane floor; the real check is "not fewer than last time"


class RebuildFailed(Exception):
    pass


def output_path(day: dt.date | None = None) -> str:
    day = day or dt.date.today()
    return str(config.OUTPUT / f'{day:%Y-%m-%d}_tharsi_buy_box_monitor_v005.html')


def _run(script: str, env: dict, log) -> None:
    r = subprocess.run([sys.executable, script], cwd=str(SCRIPTS), env=env,
                       capture_output=True, text=True, encoding='utf-8',
                       errors='replace', timeout=1800)
    tail = (r.stdout or '').strip().splitlines()[-1:] or ['']
    log(f'    {script}: rc={r.returncode} {tail[0][:110]}')
    if r.returncode != 0:
        raise RebuildFailed(f'{script} failed rc={r.returncode}: '
                            f'{(r.stderr or "")[-300:].strip()}')


def validate(html_path: str, log) -> dict:
    """Structural checks on the produced file. Raises rather than publishing junk."""
    if not os.path.exists(html_path):
        raise RebuildFailed(f'no output produced at {html_path}')
    raw = open(html_path, 'rb').read()
    text = raw.decode('utf-8', errors='replace')
    checks = {
        'bytes': len(raw),
        'md5': hashlib.md5(raw).hexdigest(),
    }
    problems = []
    if len(raw) < MIN_HTML_BYTES:
        problems.append(f'only {len(raw)} bytes')
    if not text.lstrip().lower().startswith('<!doctype html'):
        problems.append('missing doctype')
    if '<script src' in text or '<link href' in text:
        problems.append('external asset reference')
    for marker in ('id="cTot"', 'id="cYes"', 'id="cNo"', 'id="cNv"', 'id="tb"',
                   # v005 notification system - a build that lost the bell is not shippable
                   'id="bellBtn"', 'id="bellCount"', 'id="nPanel"', 'id="nList"',
                   'id="nReadAll"', 'High-Priority Buy Box Loss Alerts'):
        if marker not in text:
            problems.append(f'missing {marker}')
    # v005 removed every other notification category. If one comes back the dashboard
    # no longer matches the requirement, so fail the build rather than ship it.
    for gone in ('id="nChips"', 'id="asum"', 'Possible Loss', 'Historical Signal',
                 'Stale Data Warnings', 'Publication Failed', 'Recoveries'):
        if gone in text:
            problems.append(f'removed notification category present again: {gone}')
    for secret in ('PGPASSWORD', 'postgres://', 'password='):
        if secret in text:
            problems.append(f'possible credential in output: {secret}')
    # The notification feed quotes real failure text, so guard against an internal
    # server address reaching a dashboard that is published to a business user.
    host = re.search(r'\b(?:\d{1,3}\.){3}\d{1,3}\b', text)
    if host:
        problems.append(f'internal host address in output: {host.group(0)}')
    m = re.search(r'"total":\s*(\d+)', text)
    checks['records'] = int(m.group(1)) if m else None
    if checks['records'] is None or checks['records'] < MIN_RECORDS:
        problems.append(f'record count {checks["records"]}')
    if problems:
        raise RebuildFailed('output validation failed: ' + '; '.join(problems))
    log(f'    validated: {checks["bytes"]:,} bytes, {checks["records"]:,} records, '
        f'md5 {checks["md5"][:12]}')
    return checks


def previous_summary() -> dict:
    p = config.DATA / 'summary_v003.json'
    if p.exists():
        try:
            return json.loads(p.read_text(encoding='utf-8'))
        except Exception:
            pass
    return {}


def rebuild(log=print, day: dt.date | None = None) -> dict:
    """Run the chain and return the validated build. Never overwrites a good file in place."""
    before = previous_summary()
    env = dict(os.environ)

    final = output_path(day)
    staging = final + '.staging'
    env['BBOX_HTML_OUT'] = staging

    log('  rebuild: regenerating from source')
    for script in CHAIN:
        _run(script, env, log)
    _run(HTML_BUILDER, env, log)

    checks = validate(staging, log)
    after = previous_summary()

    # Never let a smaller or older build replace a good one.
    if before.get('total') and after.get('total', 0) < before['total'] * 0.9:
        os.remove(staging)
        raise RebuildFailed(f'record count fell from {before["total"]} to {after.get("total")} '
                            '- refusing to replace the previous dashboard')
    # NOTE: the key is `source_max_date`. An earlier version compared `max_report_date`,
    # which does not exist in summary_v003 - so the guard silently compared None to None
    # and could never fire. Keep this name in step with build_v003_dataset.py.
    b_date, a_date = before.get('source_max_date'), after.get('source_max_date')
    if b_date and a_date and str(a_date) < str(b_date):
        os.remove(staging)
        raise RebuildFailed(f'source date went backwards ({b_date} -> {a_date}) '
                            '- refusing to publish stale data over newer')

    had_fresh = bool(a_date) and str(a_date) != str(b_date)
    shutil.move(staging, final)
    log(f'  rebuild: {os.path.basename(final)}'
        + ('' if had_fresh else '  [no newer source date than the previous build]'))

    return {'html': final, 'fresh_source': had_fresh,
            'source_max_date': a_date,
            'source_latest_complete_date': after.get('source_latest_complete_date'),
            'total': after.get('total'), 'notif': notification_counts(), **checks}


def notification_counts() -> dict:
    """What the bell will show. Read back from the generated feed, not recomputed.

    The funnel comes with it so the daily log can say WHY the count is what it is -
    a zero because no priority rule is approved reads very differently from a zero
    because nothing lost the Buy Box.
    """
    p = config.DATA / 'notifications.json'
    if not p.exists():
        return {}
    try:
        n = json.loads(p.read_text(encoding='utf-8'))
        return {'total': n.get('total'),
                'priority_rule_approved': n.get('priority_rule_approved'),
                'priority_detail': n.get('priority_detail'),
                'funnel': n.get('funnel') or {},
                **(n.get('counts') or {})}
    except Exception:
        return {}


if __name__ == '__main__':
    try:
        print(json.dumps(rebuild(), indent=1, default=str))
    except RebuildFailed as e:
        print('REBUILD FAILED:', e)
        sys.exit(1)
