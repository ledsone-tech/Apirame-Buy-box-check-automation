"""Derive the dashboard notification feed from the built dataset.

Every notification is computed from evidence already present in
04_DATA/dashboard_rows_v003.json - nothing here is hardcoded, sampled or synthetic.

WHAT THE EVIDENCE IS
--------------------
The only ownership source in this project is the Amazon Sales & Traffic report
(`buy_box_percentage`), read per ASIN x seller account x marketplace. It is a
HISTORICAL report, not a live listing check. So a transition detected here is a real,
evidenced change in Amazon's own measurement between two report dates - it is NOT
proof of ownership at the moment the dashboard is opened. Every notification therefore
carries its own `as_at` report date and the UI states the basis on each card.

CLASSIFICATION
--------------
  Confirmed Loss    previous reading 100%  ->  current reading 0%
                    Both readings exist, both dated, previous strictly earlier.
                    A verified ownership change in the source report.
  Possible Loss     previous reading 0<p<100  ->  current 0%
                    The previous reading was split ownership, which this project
                    never classifies as YES, so the "was YES" leg is not established.
  Historical Signal current reading 0% with no comparable previous reading.
                    A loss state, but no change can be established.
  Recovery          previous reading <100%  ->  current 100%.
  Data Stale        the newest reading in scope is older than STALE_AFTER_DAYS.
  Check Error       rows the engine could not evaluate (from the run record).
  Publication Failed  the last PH Dashboard publish attempt did not write.

A row whose previous and current readings are both 0 produces NOTHING: it is an
ongoing state, not an event. That is what keeps the feed from repeating itself daily.

PRIORITY
--------
The brief asks for high-priority ASIN alerts. `priority_rule_approved` is not set and
no approved priority ASIN list exists, so NO notification is labelled high-priority.
The panel says so rather than inventing a ranking.

Reads : 04_DATA/dashboard_rows_v003.json, summary_v003.json, extract_meta.json,
        04_DATA/publish_state.json (optional), 04_DATA/notification_state.json (optional)
Writes: 04_DATA/notifications.json, 04_DATA/notification_state.json
"""
import datetime
import hashlib
import json
import os
import re
import sys

ROOT = r'C:\Users\LED 222\Buy_Box_Check_Automation_Tharsi'
D = os.path.join(ROOT, '04_DATA')

# A reading older than this many days at build time raises the stale-data warning.
# 2 days = one full report cycle plus a day of slack; the Amazon report itself lands
# ~1 day in arrears, so 1 would fire every single day and mean nothing.
STALE_AFTER_DAYS = 2

SEV = {
    'confirmed_loss':     ('Confirmed Loss',      'red',     0),
    'possible_loss':      ('Possible Loss',       'amber',   1),
    'data_stale':         ('Data Stale',          'amber',   2),
    'check_error':        ('Check Error',         'amber',   3),
    'publication_failed': ('Publication Failed',  'amber',   4),
    'historical_signal':  ('Historical Signal',   'neutral', 5),
    'recovery':           ('Recovery',            'green',   6),
}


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
    """Stable id for one event. Re-deriving the same event yields the same id, so a
    notification the user has already read never comes back as unread."""
    return hashlib.md5('|'.join('' if p is None else str(p)
                                for p in parts).encode('utf-8')).hexdigest()[:16]


def as_date(s):
    try:
        return datetime.date(*map(int, s.split('-')))
    except Exception:
        return None


# The publish blocker is reported to the operator verbatim in the run log, but this
# dashboard is published to a business user, so the server address and database role
# are stripped out of the on-screen text. The full string stays in publish_state.json
# and automation/logs/. Passwords never appear in either.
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


def main():
    rows = load('dashboard_rows_v003')
    if rows is None:
        print('FATAL: 04_DATA/dashboard_rows_v003.json is missing', file=sys.stderr)
        return 1
    summary = load('summary_v003', {}) or {}
    meta = load('extract_meta', {}) or {}
    build_date = datetime.date.today()

    notes = []
    skipped_unordered = 0

    # ---------------- per-ASIN ownership events ----------------
    for r in rows:
        cur, prev = r.get('bb_pct'), r.get('prev_pct')
        cur_d, prev_d = r.get('last_checked'), r.get('prev_date')
        kind = None

        if cur == 0 and prev is not None and cur_d and prev_d:
            # Comparable evidence requires a real chronological sequence. Without it
            # we cannot say which reading came first, so no change is asserted.
            cd, pd = as_date(cur_d), as_date(prev_d)
            if not (cd and pd and pd < cd):
                skipped_unordered += 1
                kind = 'historical_signal'
            elif prev == 100:
                kind = 'confirmed_loss'
            elif prev > 0:
                kind = 'possible_loss'
            else:
                kind = None                      # 0 -> 0 : ongoing state, not an event
        elif cur == 0 and prev is None:
            kind = 'historical_signal'
        elif cur == 100 and prev is not None and prev < 100 and cur_d and prev_d:
            cd, pd = as_date(cur_d), as_date(prev_d)
            kind = 'recovery' if (cd and pd and pd < cd) else None

        if not kind:
            continue

        label, colour, rank = SEV[kind]
        age = (build_date - as_date(cur_d)).days if as_date(cur_d) else None
        notes.append({
            'id': nid(kind, r['asin'], r['account'], r['marketplace'], prev_d, cur_d),
            'type': kind, 'label': label, 'colour': colour, 'rank': rank,
            'scope': 'asin',
            'asin': r['asin'], 'sku': r.get('sku') or '',
            'account': r['account'], 'marketplace': r['marketplace'],
            'prev_status': None if prev is None else ('YES' if prev == 100
                                                      else 'NO' if prev == 0 else 'PARTIAL'),
            'prev_pct': prev, 'prev_date': prev_d,
            'curr_status': r.get('status'), 'curr_pct': cur, 'as_at': cur_d,
            'age_days': age,
            'official_reason': r.get('official_reason') or 'Unknown',
            'possible_reason': r.get('possible_reason') or [],
            'signals': r.get('signals') or [],
            'listing_status': r.get('listing_status'),
        })

    # ---------------- stale source data ----------------
    dates = [as_date(r['last_checked']) for r in rows if r.get('last_checked')]
    dates = [d for d in dates if d]
    newest = max(dates) if dates else None
    oldest = min(dates) if dates else None
    if newest:
        age = (build_date - newest).days
        if age >= STALE_AFTER_DAYS:
            notes.append({
                'id': nid('data_stale', newest.isoformat(), build_date.isoformat()),
                'type': 'data_stale', 'label': 'Data Stale', 'colour': 'amber', 'rank': 2,
                'scope': 'system',
                'headline': 'Buy Box source data is %d days old' % age,
                'detail': ('The newest Buy Box reading anywhere in scope is %s, %d days '
                           'before this build (%s). The oldest reading still in scope is '
                           '%s. Every row shows its own as-at date; none of them is '
                           'current ownership.'
                           % (newest.isoformat(), age, build_date.isoformat(),
                              oldest.isoformat() if oldest else 'unknown')),
                'as_at': newest.isoformat(), 'age_days': age,
            })

    # ---------------- processing errors from the run record ----------------
    errs = 0
    try:
        sys.path.insert(0, os.path.join(ROOT, 'automation'))
        from history import History                       # noqa: E402
        h = History()
        last = h.last_successful_run() or {}
        errs = int(last.get('check_error') or 0)
        if errs:
            notes.append({
                'id': nid('check_error', last.get('run_id'), errs),
                'type': 'check_error', 'label': 'Check Error', 'colour': 'amber', 'rank': 3,
                'scope': 'system',
                'headline': '%d record(s) could not be evaluated' % errs,
                'detail': ('Run %s finished with %d check error(s). Those records carry no '
                           'ownership verdict and are excluded from the Won/Lost counts.'
                           % (last.get('run_id'), errs)),
                'as_at': (last.get('finished_at') or '')[:10], 'age_days': None,
            })
        h.close()
    except Exception as e:
        print('  note: run history unavailable for check-error notice (%s: %s)'
              % (type(e).__name__, e))

    # ---------------- last PH Dashboard publish outcome ----------------
    # Written by automation/publisher.py on every attempt. The dashboard is built
    # BEFORE it is published, so this always describes the PREVIOUS attempt - the card
    # says so and carries that attempt's own timestamp.
    pub = load('publish_state')
    if pub and not pub.get('published'):
        probs = [redact(p) for p in (pub.get('problems') or [])] or ['none recorded']
        notes.append({
            'id': nid('publication_failed', pub.get('attempted_at'), pub.get('run_id')),
            'type': 'publication_failed', 'label': 'Publication Failed',
            'colour': 'amber', 'rank': 4, 'scope': 'system',
            'headline': 'The last PH Dashboard publish did not write',
            'detail': ('The attempt at %s (run %s) wrote 0 rows to the PH Dashboard. '
                       'Reported blocker: %s. This describes the previous run - the '
                       'dashboard is always built before it is published, so this card '
                       'reports the last attempt, not this one.'
                       % ((pub.get('attempted_at') or '')[:16].replace('T', ' '),
                          pub.get('run_id'), '; '.join(probs))),
            'as_at': (pub.get('attempted_at') or '')[:10], 'age_days': None,
        })

    # ---------------- first-seen tracking (duplicate prevention) ----------------
    state = load('notification_state', {}) or {}
    seen = state.get('first_seen', {})
    now_iso = datetime.datetime.now().astimezone().isoformat(timespec='seconds')
    live_ids = set()
    for n in notes:
        live_ids.add(n['id'])
        if n['id'] not in seen:
            seen[n['id']] = now_iso
        n['first_seen'] = seen[n['id']]
        n['is_new'] = seen[n['id']][:10] == datetime.date.today().isoformat()
    # drop ids that no longer correspond to a live event so the file cannot grow forever
    seen = {k: v for k, v in seen.items() if k in live_ids}

    notes.sort(key=lambda n: (n['rank'],
                              -(n.get('age_days') if n.get('age_days') is not None else 0),
                              n.get('asin') or ''))

    counts = {}
    for n in notes:
        counts[n['type']] = counts.get(n['type'], 0) + 1

    out = {
        'built_at': now_iso,
        'build_date': build_date.isoformat(),
        'source': 'amz_sales_and_traffic_by_asin.buy_box_percentage (historical report)',
        'source_newest_reading': newest.isoformat() if newest else None,
        'source_oldest_reading': oldest.isoformat() if oldest else None,
        'max_report_date': meta.get('max_report_date'),
        'stale_after_days': STALE_AFTER_DAYS,
        'priority_rule_approved': False,
        'priority_note': ('No approved high-priority ASIN rule exists, so no notification '
                          'is labelled high-priority. Candidate source '
                          'analytics_asinsegmentasin.priority is proposed but NOT approved.'),
        'evidence_note': ('Every ownership notification comes from the Amazon Sales & '
                          'Traffic report, which is historical. A notification is evidence '
                          'of a change between two report dates, not a live listing check.'),
        'counts': counts,
        'total': len(notes),
        'notifications': notes,
    }
    with open(os.path.join(D, 'notifications.json'), 'w', encoding='utf-8') as f:
        json.dump(out, f, separators=(',', ':'))
    with open(os.path.join(D, 'notification_state.json'), 'w', encoding='utf-8') as f:
        json.dump({'first_seen': seen, 'updated_at': now_iso}, f, indent=1)

    # ---- invariants: the feed must reconcile with the dataset it came from ----
    n_no = sum(1 for r in rows if r.get('status') == 'NO')
    loss_like = (counts.get('confirmed_loss', 0) + counts.get('possible_loss', 0)
                 + counts.get('historical_signal', 0))
    ongoing = sum(1 for r in rows if r.get('bb_pct') == 0 and r.get('prev_pct') == 0)
    assert loss_like + ongoing == n_no, \
        'loss notifications (%d) + ongoing (%d) != verified NO rows (%d)' % (
            loss_like, ongoing, n_no)
    assert len({n['id'] for n in notes}) == len(notes), 'duplicate notification ids'
    for n in notes:
        if n['type'] == 'confirmed_loss':
            assert n['prev_pct'] == 100 and n['curr_pct'] == 0, 'bad confirmed_loss'

    for k in sorted(counts):
        print('%-22s %s' % (k, counts[k]))
    print('%-22s %s' % ('TOTAL', len(notes)))
    print('%-22s %s' % ('ongoing NO (no event)', ongoing))
    print('%-22s %s' % ('unordered dates', skipped_unordered))
    print('written -> notifications.json')
    return 0


if __name__ == '__main__':
    sys.exit(main())
