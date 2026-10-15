"""Derive the dashboard's High-Priority Buy Box Loss alert feed.

THE REQUIREMENT
---------------
Buy_Box_Automation_Tharsi (1).docx asks for one thing:

    "Send an alert when a high-priority ASIN loses the Buy Box."

So this builder emits exactly one kind of notification - `high_priority_loss` - and
nothing else. v004 also emitted Possible Loss, Historical Signal, Recovery, Data
Stale, Check Error and Publication Failed; those are NOT alerts under the
requirement. They are still derived (the evidence is not thrown away) and written to
04_DATA/notification_diagnostics.json for the operator, but they never reach the
notification bell.

THE RULE
--------
An alert is generated only when ALL of these hold:

    1. the ASIN is high-priority under an APPROVED rule   (automation/alerts.py)
    2. previous reliable Buy Box status = YES             (prev reading 100%)
    3. current reliable Buy Box status  = NO              (current reading 0%)
    4. same seller account      - guaranteed by the row grain
    5. same marketplace         - guaranteed by the row grain
    6. evidence is comparable   - both readings dated, previous strictly earlier
    7. evidence is trustworthy  - current reading no older than EVIDENCE_MAX_AGE_DAYS
                                  and not flagged as conflicting

Anything else produces no alert: NO->NO is an ongoing state, NO->YES is a recovery,
a missing previous reading establishes no transition, NOT VERIFIED is not an
ownership verdict, and a stale or unordered pair is not comparable evidence.

WHAT THE EVIDENCE IS - AND IS NOT
---------------------------------
The only ownership source in this project is the Amazon Sales & Traffic report
(`buy_box_percentage`), read per ASIN x seller account x marketplace. It is a
HISTORICAL report. An alert here is evidence of a change between two report dates;
it is NOT a live listing check, and this builder never labels it as one. Every alert
carries its own as-at date and age, and condition 7 refuses evidence that has gone
stale, so a historical signal on its own can never raise an alert.

PRIORITY
--------
`alerts.priority_rule()` is the single definition of high-priority in this project.
While `priority_rule_approved` is unset it returns no ASINs, so the feed is empty by
construction and the panel shows "High-priority alert criteria not configured."
Approving the rule (gate + `priority_asins` in automation/config.local.json) makes
alerts appear on the next daily rebuild with no change to this script or the HTML.

Reads : 04_DATA/dashboard_rows_v003.json, summary_v003.json, extract_meta.json,
        04_DATA/publish_state.json (optional), notification_state.json (optional)
Writes: 04_DATA/notifications.json, notification_diagnostics.json,
        notification_state.json
"""
import datetime
import hashlib
import json
import os
import re
import sys

ROOT = r'C:\Users\LED 222\Buy_Box_Check_Automation_Tharsi'
D = os.path.join(ROOT, '04_DATA')
sys.path.insert(0, os.path.join(ROOT, 'automation'))

# A current reading older than this many days is not trustworthy as a statement of
# present ownership, so it cannot raise a loss alert. The Amazon report lands about a
# day in arrears, so 2 days is the normal freshest state; anything beyond that is the
# feed lagging, and the requirement is explicit that a stale signal is not an alert.
EVIDENCE_MAX_AGE_DAYS = 2

# Diagnostics only - the age at which the dashboard's own data-quality text calls the
# source stale. Kept here so the two thresholds stay visibly related.
STALE_AFTER_DAYS = 2

ALERT_TYPE = 'high_priority_loss'
ALERT_LABEL = 'High-Priority Buy Box Loss'
PANEL_TITLE = 'High-Priority Buy Box Loss Alerts'
NOT_CONFIGURED_NOTE = 'High-priority alert criteria not configured.'
# The rule is approved but its ASIN list has not been staged from the approved source.
# A different sentence from the one above on purpose: this is a data gap, not a
# missing decision, and the operator needs to know which.
NOT_STAGED_NOTE = ('High-priority ASIN list not yet loaded from the approved source.')


def load(name, default=None):
    p = os.path.join(D, name + '.json')
    if not os.path.exists(p):
        return default
    try:
        with open(p, encoding='utf-8') as f:
            return json.load(f)
    except Exception:
        return default


def nid(*parts):
    """Stable id for one loss transition. Re-deriving the same event tomorrow yields
    the same id, so an alert the user has already read never returns as unread and the
    same transition is never notified twice."""
    return hashlib.md5('|'.join('' if p is None else str(p)
                                for p in parts).encode('utf-8')).hexdigest()[:16]


def as_date(s):
    try:
        return datetime.date(*map(int, str(s).split('-')))
    except Exception:
        return None


# Diagnostics may quote the publish blocker verbatim. Server address and database role
# are stripped before the text is stored anywhere that could be rendered; the full
# string stays in automation/logs/ and 04_DATA/publish_state.json. Passwords appear in
# neither.
_DSN = re.compile(r'\b[\w.-]+@[\d.]+:\d+/[\w.-]+')
_HOST = re.compile(r'\b(?:\d{1,3}\.){3}\d{1,3}(?::\d+)?')


def redact(s: str) -> str:
    s = _DSN.sub('the publish database', str(s))
    s = _HOST.sub('the publish host', s)
    s = re.sub(r'\s+', ' ', s).strip().rstrip(',;')
    if 'password authentication failed' in s.lower():
        return ('database authentication was rejected by the publish database '
                '(the stored publish credential is not accepted)')
    return s[:240]


# ---------------------------------------------------------------------------
# the rule itself - pure, so tests can drive it with synthetic rows
# ---------------------------------------------------------------------------
def qualifies(row, priority_asins, build_date, max_age_days=EVIDENCE_MAX_AGE_DAYS):
    """Evaluate one dataset row against the seven conditions.

    Returns (ok, why_not, facts). `why_not` lists every failed condition, which is
    what the funnel counts and what the tests assert against.
    """
    why = []
    cur, prev = row.get('bb_pct'), row.get('prev_pct')
    cur_d, prev_d = as_date(row.get('last_checked')), as_date(row.get('prev_date'))
    age = (build_date - cur_d).days if cur_d else None

    if row.get('status') != 'NO' or cur != 0:
        why.append('current status is %s, not a reliable NO' % (row.get('status'),))
    if prev is None or not prev_d:
        why.append('no previous reading - no transition can be established')
    elif prev != 100:
        why.append('previous reading was %s%%, not a reliable YES' % (prev,))
    if not (cur_d and prev_d):
        why.append('a reading is undated - evidence is not comparable')
    elif prev_d >= cur_d:
        why.append('readings are not in date order - evidence is not comparable')
    if age is None:
        why.append('current reading is undated')
    elif age < 0:
        why.append('current reading is dated in the future')
    elif age > max_age_days:
        why.append('current reading is %d days old (limit %d) - stale evidence is '
                   'not a confirmed loss' % (age, max_age_days))
    if row.get('conflict'):
        why.append('sources conflict on this row')
    if not (row.get('account') and row.get('marketplace')):
        why.append('seller account or marketplace missing - the pair is not comparable')
    if row.get('asin') not in priority_asins:
        why.append('ASIN is not high-priority under an approved rule')

    return (not why), why, {'age_days': age}


def build_alerts(rows, priority_asins, build_date, max_age_days=EVIDENCE_MAX_AGE_DAYS):
    """Alerts + a funnel showing how many rows each condition removed."""
    alerts = []
    f = {'rows': len(rows), 'current_no': 0, 'previous_yes': 0, 'comparable': 0,
         'trustworthy': 0, 'high_priority': 0, 'alerts': 0}

    for r in rows:
        cur, prev = r.get('bb_pct'), r.get('prev_pct')
        cur_d, prev_d = as_date(r.get('last_checked')), as_date(r.get('prev_date'))
        if not (r.get('status') == 'NO' and cur == 0):
            continue
        f['current_no'] += 1
        if prev != 100:
            continue
        f['previous_yes'] += 1
        if not (cur_d and prev_d and prev_d < cur_d):
            continue
        f['comparable'] += 1
        age = (build_date - cur_d).days
        if age < 0 or age > max_age_days or r.get('conflict'):
            continue
        # the pair must belong to one seller account on one marketplace
        if not (r.get('account') and r.get('marketplace')):
            continue
        f['trustworthy'] += 1
        if r.get('asin') not in priority_asins:
            continue
        f['high_priority'] += 1

        ok, why, _ = qualifies(r, priority_asins, build_date, max_age_days)
        assert ok, 'funnel and rule disagree on %s: %s' % (r.get('asin'), why)
        alerts.append({
            'id': nid(ALERT_TYPE, r['asin'], r['account'], r['marketplace'],
                      r.get('prev_date'), r.get('last_checked')),
            'type': ALERT_TYPE, 'label': ALERT_LABEL, 'colour': 'red',
            'priority': 'High',
            'asin': r['asin'], 'sku': r.get('sku') or r.get('mapped_sku') or '',
            'account': r['account'], 'marketplace': r['marketplace'],
            'prev_status': 'YES', 'prev_pct': prev, 'prev_date': r.get('prev_date'),
            'curr_status': 'NO', 'curr_pct': cur, 'as_at': r.get('last_checked'),
            'age_days': age,
            'reason': r.get('official_reason') or 'Unknown',
            'listing_status': r.get('listing_status'),
        })

    f['alerts'] = len(alerts)
    return alerts, f


# ---------------------------------------------------------------------------
# diagnostics - derived and kept, never shown as alerts
# ---------------------------------------------------------------------------
def diagnostics(rows, build_date):
    """Everything v004 used to put in the bell. Written to its own file so the
    evidence survives, with no path from here into the notification feed."""
    d = {'built_at': None, 'note': ('Operator diagnostics. These are NOT alerts and '
                                    'are not shown in the notification bell - the '
                                    'requirement covers high-priority Buy Box loss '
                                    'only. Kept so the evidence is not lost.'),
         'counts': {}}
    possible = historical = recovery = ongoing = 0
    for r in rows:
        cur, prev = r.get('bb_pct'), r.get('prev_pct')
        cd, pd = as_date(r.get('last_checked')), as_date(r.get('prev_date'))
        ordered = bool(cd and pd and pd < cd)
        if cur == 0 and prev is not None and ordered:
            if prev == 100:
                pass                       # the alert case, counted in the funnel
            elif prev > 0:
                possible += 1
            else:
                ongoing += 1
        elif cur == 0 and (prev is None or not ordered):
            historical += 1
        elif cur == 100 and prev is not None and prev < 100 and ordered:
            recovery += 1

    dates = [x for x in (as_date(r.get('last_checked')) for r in rows) if x]
    newest, oldest = (max(dates), min(dates)) if dates else (None, None)
    d['source_newest_reading'] = newest.isoformat() if newest else None
    d['source_oldest_reading'] = oldest.isoformat() if oldest else None
    d['source_age_days'] = (build_date - newest).days if newest else None
    d['source_stale'] = bool(newest and (build_date - newest).days >= STALE_AFTER_DAYS)

    errs, run_id = 0, None
    try:
        from history import History                                   # noqa: E402
        h = History()
        last = h.last_successful_run() or {}
        errs, run_id = int(last.get('check_error') or 0), last.get('run_id')
        h.close()
    except Exception as e:
        d['history_error'] = '%s: %s' % (type(e).__name__, e)

    pub = load('publish_state') or {}
    d['publication'] = {
        'published': bool(pub.get('published')),
        'attempted_at': pub.get('attempted_at'),
        'run_id': pub.get('run_id'),
        'problems': [redact(p) for p in (pub.get('problems') or [])],
        'where': 'automation/logs/ and 04_DATA/publish_state.json hold the full text',
    }
    d['counts'] = {'possible_loss': possible, 'historical_signal': historical,
                   'recovery': recovery, 'ongoing_no': ongoing,
                   'check_error': errs, 'last_run_id': run_id}
    return d


def main():
    rows = load('dashboard_rows_v003')
    if rows is None:
        print('FATAL: 04_DATA/dashboard_rows_v003.json is missing', file=sys.stderr)
        return 1
    meta = load('extract_meta', {}) or {}
    build_date = datetime.date.today()

    # the project's single definition of high-priority
    try:
        from alerts import priority_rule                              # noqa: E402
        approved, why, priority_asins = priority_rule()
    except Exception as e:
        approved, why, priority_asins = False, (
            'priority rule unavailable (%s: %s) - treated as NOT approved'
            % (type(e).__name__, e)), set()

    alerts, funnel = build_alerts(rows, priority_asins, build_date)

    # ---------------- first-seen tracking (duplicate prevention) ----------------
    state = load('notification_state', {}) or {}
    seen = state.get('first_seen', {})
    now_iso = datetime.datetime.now().astimezone().isoformat(timespec='seconds')
    live = set()
    for n in alerts:
        live.add(n['id'])
        seen.setdefault(n['id'], now_iso)
        n['first_seen'] = seen[n['id']]
        n['is_new'] = seen[n['id']][:10] == build_date.isoformat()
    seen = {k: v for k, v in seen.items() if k in live}

    alerts.sort(key=lambda n: (-(n['age_days'] or 0), n['asin']))

    out = {
        'built_at': now_iso,
        'build_date': build_date.isoformat(),
        'title': PANEL_TITLE,
        'type': ALERT_TYPE,
        'source': 'amz_sales_and_traffic_by_asin.buy_box_percentage (historical report)',
        'max_report_date': meta.get('max_report_date'),
        'evidence_max_age_days': EVIDENCE_MAX_AGE_DAYS,
        'evidence_note': ('Ownership comes from the Amazon Sales & Traffic report, '
                          'which is historical. An alert is evidence of a change '
                          'between two report dates, not a live listing check.'),
        'rule': ('An alert requires an approved high-priority ASIN, a previous '
                 'reliable reading of YES, a current reliable reading of NO on the '
                 'same seller account and marketplace, both readings dated and in '
                 'order, and the current reading no more than %d days old.'
                 % EVIDENCE_MAX_AGE_DAYS),
        'priority_rule_approved': approved,
        'priority_rule': rule_config(),
        'priority_source': rule_config().get('source'),
        'priority_detail': why,
        'priority_note': ('' if approved else
                          NOT_STAGED_NOTE if rule_is_approved() else NOT_CONFIGURED_NOTE),
        'priority_asin_count': len(priority_asins),
        'funnel': funnel,
        'counts': {ALERT_TYPE: len(alerts)},
        'total': len(alerts),
        'notifications': alerts,
    }
    with open(os.path.join(D, 'notifications.json'), 'w', encoding='utf-8') as f:
        json.dump(out, f, separators=(',', ':'))
    with open(os.path.join(D, 'notification_state.json'), 'w', encoding='utf-8') as f:
        json.dump({'first_seen': seen, 'updated_at': now_iso}, f, indent=1)

    diag = diagnostics(rows, build_date)
    diag['built_at'] = now_iso
    diag['alert_funnel'] = funnel
    with open(os.path.join(D, 'notification_diagnostics.json'), 'w', encoding='utf-8') as f:
        json.dump(diag, f, indent=1)

    # ---- invariants ----
    assert len({n['id'] for n in alerts}) == len(alerts), 'duplicate alert ids'
    for n in alerts:
        assert n['prev_pct'] == 100 and n['curr_pct'] == 0 and n['priority'] == 'High'
        assert n['age_days'] <= EVIDENCE_MAX_AGE_DAYS
    assert approved or not alerts, 'alerts produced without an approved priority rule'
    assert funnel['alerts'] == len(alerts)

    for k in ('rows', 'current_no', 'previous_yes', 'comparable', 'trustworthy',
              'high_priority', 'alerts'):
        print('%-16s %s' % (k, funnel[k]))
    print('priority rule approved:', approved)
    if not approved:
        print(' ', NOT_CONFIGURED_NOTE, '-', why)
    print('written -> notifications.json, notification_diagnostics.json')
    return 0


def rule_config() -> dict:
    """The approved rule as configured - source and values, never ASINs."""
    try:
        import config
        return dict(config.load_overrides().get('priority_rule') or {})
    except Exception:
        return {}


def rule_is_approved() -> bool:
    """Has the business rule been approved, regardless of whether its ASIN list has
    been staged? This is what separates "no decision" from "no data"."""
    try:
        import config
        return bool(config.gate('priority_rule_approved'))
    except Exception:
        return False


if __name__ == '__main__':
    sys.exit(main())
