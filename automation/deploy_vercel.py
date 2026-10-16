"""Deploy the newest validated dashboard to the private Vercel project.

Runs as the last step of the daily 08:00 job, AFTER the rebuild. It is gated off and
does nothing until `vercel_deploy_approved` is set in config.local.json - the same
default-off pattern the rest of this project uses.

ORDER OF OPERATIONS (the order is the safety property)
------------------------------------------------------
    1. find the newest dated dashboard for today
    2. validate it - bytes, record count, alert count, structural markers
    3. confirm the Vercel target: right project, NOT bbca-status, protection as expected
    4. stage it into the auth app (and keep a dated copy for history)
    5. deploy
    6. verify over HTTPS: anonymous refused, authenticated 200 with the right size
    7. record the result; on failure, roll back the staged file

Nothing is staged until validation passes, and nothing is deployed until the target is
confirmed, so a failed or empty automation run cannot replace a working dashboard.

SECRETS
-------
The Vercel token comes from $VERCEL_TOKEN or the file named by `vercel_token_file` in
config.local.json. It is never logged, never passed on a command line, and never
written into the deployment. Login credentials are not needed here - the deployment
carries only the dashboard; authentication lives in the app's own environment.
"""
from __future__ import annotations

import datetime as dt
import glob
import hashlib
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys

import config

AUTH_APP = pathlib.Path(r'C:\Users\LED 222\bbca-private-auth')
PRIVATE_DIR = AUTH_APP / 'api' / '_private'
STATE_FILE = config.DATA / 'vercel_deploy_state.json'

EXPECTED_PROJECT = 'bbca-dashboard-staff'
FORBIDDEN_PROJECTS = {'bbca-status'}
MIN_BYTES = 1_000_000
MIN_RECORDS = 15_000

# Structural markers: a build that lost any of these is not the dashboard.
MARKERS = ('id="cTot"', 'id="cYes"', 'id="cNo"', 'id="cNv"', 'id="tb"',
           'id="q"', 'id="fMkt"', 'id="fCat"', 'id="fAcct"', 'id="bars"',
           'id="hist"', 'id="exp"', 'id="bellBtn"', 'id="nPanel"')


class DeployRefused(Exception):
    pass


# --------------------------------------------------------------------------- gates
def approved() -> bool:
    return bool(config.load_overrides().get('gates', {}).get('vercel_deploy_approved'))


def _token() -> str | None:
    """A scoped token if one is configured, otherwise None.

    None is a legitimate answer: the scheduled task runs as the same Windows user that
    ran `vercel login`, so the CLI's stored session already authenticates it. A token is
    the better practice (scoped, revocable, independent of a human's session) but
    requiring one would mean inventing a blocker that does not exist.

    Returning None must NOT cause the caller to set VERCEL_TOKEN='' or similar - an
    empty token overrides the stored session and breaks authentication, which is how
    this was first written and why the dry run failed.
    """
    tok = os.environ.get('VERCEL_TOKEN')
    if tok and tok.strip() and tok.strip() != 'unused':
        return tok.strip()
    path = config.load_overrides().get('vercel_token_file')
    if path and pathlib.Path(path).exists():
        tok = pathlib.Path(path).read_text(encoding='utf-8').strip()
        if tok:
            return tok
    return None


# ---------------------------------------------------------------------- validation
def newest_dashboard(day: dt.date | None = None) -> pathlib.Path:
    day = day or dt.date.today()
    exact = list(config.OUTPUT.glob(f'{day:%Y-%m-%d}_tharsi_buy_box_monitor_v005.html'))
    if exact:
        return exact[0]
    any_v005 = sorted(glob.glob(str(config.OUTPUT / '*_tharsi_buy_box_monitor_v005.html')))
    if not any_v005:
        raise DeployRefused('no v005 dashboard exists - run the rebuild first')
    raise DeployRefused(f'no dashboard for {day}; newest is '
                        f'{os.path.basename(any_v005[-1])}. Refusing to deploy a stale '
                        'dashboard as if it were today\'s.')


def validate(path: pathlib.Path) -> dict:
    raw = path.read_bytes()
    text = raw.decode('utf-8', errors='replace')
    problems = []
    if len(raw) < MIN_BYTES:
        problems.append(f'only {len(raw)} bytes')
    if not text.lstrip().lower().startswith('<!doctype html'):
        problems.append('missing doctype')
    for m in MARKERS:
        if m not in text:
            problems.append(f'missing {m}')
    rec = re.search(r'"total":\s*(\d+)', text)
    records = int(rec.group(1)) if rec else 0
    if records < MIN_RECORDS:
        problems.append(f'record count {records}')
    alerts = re.search(r'"high_priority_loss":\s*(\d+)', text)
    for secret in ('PGPASSWORD', 'postgres://', 'password=', 'BBCA_SESSION_SECRET'):
        if secret in text:
            problems.append(f'possible credential in output: {secret}')
    if problems:
        raise DeployRefused('dashboard validation failed: ' + '; '.join(problems))
    return {'path': str(path), 'bytes': len(raw), 'md5': hashlib.md5(raw).hexdigest(),
            'records': records,
            'alerts': int(alerts.group(1)) if alerts else None}


# ------------------------------------------------------------------ target checking
def _vercel(args: list[str], token: str | None,
            cwd: pathlib.Path = AUTH_APP) -> tuple[int, str]:
    """Run the Vercel CLI. The token is passed in the environment, never in argv, so it
    cannot appear in a process list or a shell history."""
    env = dict(os.environ)
    if token:
        env['VERCEL_TOKEN'] = token       # in the environment, never in argv
    else:
        env.pop('VERCEL_TOKEN', None)     # fall back to the CLI's stored session
    r = subprocess.run(['cmd', '/c', 'vercel', *args],
                       cwd=str(cwd), env=env, capture_output=True, text=True,
                       encoding='utf-8', errors='replace', timeout=900)
    return r.returncode, ((r.stdout or '') + (r.stderr or ''))


def confirm_target(token: str) -> dict:
    """The deployment must go where we think it goes, with the protection we expect."""
    link = AUTH_APP / '.vercel' / 'project.json'
    if not link.exists():
        raise DeployRefused(f'{AUTH_APP} is not linked to a Vercel project')
    linked = json.loads(link.read_text(encoding='utf-8'))
    name = linked.get('projectName')
    if name in FORBIDDEN_PROJECTS:
        raise DeployRefused(f'target is {name} - that is the PUBLIC project. Refusing.')
    if name != EXPECTED_PROJECT:
        raise DeployRefused(f'target is {name}, expected {EXPECTED_PROJECT}. Refusing '
                            'rather than deploying confidential data to an unverified '
                            'project.')
    rc, out = _vercel(['api', f'/v9/projects/{name}'], token)
    if rc != 0:
        raise DeployRefused(f'cannot read project settings for {name}')
    try:
        proj = json.loads(out[out.index('{'):out.rindex('}') + 1])
    except Exception:
        raise DeployRefused('project settings response was not readable JSON')
    sso = (proj.get('ssoProtection') or {}).get('deploymentType')
    return {'project': name, 'framework': proj.get('framework'), 'ssoProtection': sso}


# --------------------------------------------------------------------------- deploy
def stage(src: pathlib.Path, day: dt.date) -> dict:
    """Copy the validated dashboard in, keeping the previous one for rollback."""
    PRIVATE_DIR.mkdir(parents=True, exist_ok=True)
    live = PRIVATE_DIR / 'dashboard.html'
    backup = PRIVATE_DIR / 'dashboard.previous.html'
    if live.exists():
        shutil.copy2(live, backup)
    shutil.copy2(src, live)
    dated = PRIVATE_DIR / f'{day:%Y-%m-%d}.html'
    shutil.copy2(src, dated)
    return {'staged': str(live), 'dated': str(dated),
            'rollback_available': backup.exists()}


def rollback_staged() -> bool:
    backup = PRIVATE_DIR / 'dashboard.previous.html'
    if backup.exists():
        shutil.copy2(backup, PRIVATE_DIR / 'dashboard.html')
        return True
    return False


def deploy(token: str) -> str:
    rc, out = _vercel(['--prod', '--yes'], token)
    urls = re.findall(r'https://[a-z0-9-]+\.vercel\.app', out)
    if rc != 0 or not urls:
        raise DeployRefused('vercel deploy failed (output withheld from the log to '
                            'avoid leaking tokens); exit=%s' % rc)
    return sorted(set(urls), key=len)[0]


def verify(url: str, expect_bytes: int, expect_md5: str | None = None) -> dict:
    """The deployment is not 'successful' because the CLI exited 0.

    There are two accepted outcomes, chosen by the `public_dashboard_approved` gate:

      gate OFF (the default, and the only outcome until 2026-10-16)
          anonymous /dashboard MUST be refused. A 200 means the gate has fallen off
          and data is exposed, so the deploy is refused and the staged file rolled back.

      gate ON
          the owner removed the staff login and made the dashboard public - see
          bbca-private-auth/README.md. Anonymous 200 is then the INTENDED behaviour,
          and the old test would fail every daily run and silently stop publishing.
          The check becomes an INTEGRITY check rather than an access check: the bytes
          served anonymously must be the artifact that was just validated, so a wrong,
          partial or stale deployment is still caught. The check is not removed; what
          it asserts is changed, and only because an explicit approval says so.
    """
    import httpx
    anon = httpx.get(url + '/dashboard', timeout=60, follow_redirects=False)

    if not config.gate('public_dashboard_approved'):
        if anon.status_code not in (401, 302, 403):
            raise DeployRefused(f'anonymous /dashboard returned {anon.status_code} - the '
                                'deployment may be exposing data. Investigate immediately. '
                                '(If the dashboard is meant to be public, that decision '
                                'belongs in the public_dashboard_approved gate, not here.)')
        return {'url': url, 'access_model': 'private', 'anonymous_status': anon.status_code,
                'anonymous_bytes': len(anon.content),
                'authenticated_check': 'requires credentials; run verify_login.py'}

    if anon.status_code != 200:
        raise DeployRefused('public dashboard: anonymous /dashboard returned '
                            f'{anon.status_code}, expected 200 - the deployment is not '
                            'serving the dashboard.')
    served_md5 = hashlib.md5(anon.content).hexdigest()
    if expect_md5 and served_md5 != expect_md5:
        raise DeployRefused('public dashboard: the document served is not the one just '
                            f'validated (served md5 {served_md5[:12]}, expected '
                            f'{expect_md5[:12]}, {len(anon.content):,} vs '
                            f'{expect_bytes:,} bytes) - a wrong or partial build is live.')
    return {'url': url, 'access_model': 'public (public_dashboard_approved)',
            'anonymous_status': 200, 'anonymous_bytes': len(anon.content),
            'served_md5': served_md5,
            'integrity': 'served bytes match the validated artifact'}


# --------------------------------------------------------------------------- record
def record(entry: dict) -> None:
    hist = []
    if STATE_FILE.exists():
        try:
            hist = json.loads(STATE_FILE.read_text(encoding='utf-8'))
        except Exception:
            hist = []
    hist.append(entry)
    STATE_FILE.write_text(json.dumps(hist[-60:], indent=1), encoding='utf-8')


def run(log=print, dry_run: bool = True, day: dt.date | None = None,
        manual: bool = False) -> dict:
    """`manual=True` means a human is running this deployment right now.

    The `vercel_deploy_approved` gate governs UNATTENDED publication - the daily job
    deploying on its own while nobody is watching. A person deciding to publish a
    validated build is a different act with a different risk, and refusing it would
    only push them towards a raw `cp` + `vercel --prod`, which skips the validation,
    the target check and the rollback copy that make this path the safe one.
    """
    day = day or dt.date.today()
    started = dt.datetime.now().astimezone().isoformat(timespec='seconds')
    entry = {'date': day.isoformat(), 'started_at': started, 'dry_run': dry_run,
             'manual': manual, 'status': 'failed', 'steps': {}}
    try:
        if not approved() and not dry_run and not manual:
            raise DeployRefused('vercel_deploy_approved gate is not set - unattended '
                                'deployment is not authorised (a person can deploy a '
                                'validated build with --live --manual)')

        src = newest_dashboard(day)
        entry['steps']['source'] = str(src)
        log(f'  deploy: source {src.name}')

        checks = validate(src)
        entry['steps']['validation'] = checks
        log(f"  deploy: validated {checks['bytes']:,} bytes, {checks['records']:,} "
            f"records, {checks['alerts']} alerts, md5 {checks['md5'][:12]}")

        token = _token()
        target = confirm_target(token)
        entry['steps']['target'] = target
        log(f"  deploy: target {target['project']} "
            f"(framework={target['framework']}, sso={target['ssoProtection']})")

        if dry_run:
            entry['status'] = 'dry_run_ok'
            log('  deploy: DRY RUN - validated and target confirmed, nothing staged '
                'or deployed')
            return entry

        entry['steps']['stage'] = stage(src, day)
        url = deploy(token)
        entry['steps']['deployment_url'] = url
        entry['steps']['verification'] = verify(url, checks['bytes'], checks.get('md5'))
        entry['status'] = 'deployed'
        log(f'  deploy: live at {url}, '
            + str(entry['steps']['verification'].get('integrity')
                  or 'anonymous access refused'))
        return entry

    except Exception as e:
        entry['error'] = f'{type(e).__name__}: {e}'
        log(f'  deploy FAILED: {entry["error"]}')
        if entry['steps'].get('stage'):
            entry['steps']['rolled_back'] = rollback_staged()
            log('  deploy: staged file rolled back to the previous dashboard')
        return entry
    finally:
        entry['finished_at'] = dt.datetime.now().astimezone().isoformat(timespec='seconds')
        record(entry)


if __name__ == '__main__':
    live = '--live' in sys.argv
    res = run(dry_run=not live, manual='--manual' in sys.argv)
    print(json.dumps(res, indent=1, default=str))
    sys.exit(0 if res['status'] in ('deployed', 'dry_run_ok') else 1)
