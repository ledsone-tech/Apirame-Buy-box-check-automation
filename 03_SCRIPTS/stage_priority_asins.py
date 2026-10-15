"""Stage the approved high-priority ASIN set into 04_DATA/priority_asins.json.

WHY THIS IS A SEPARATE, MANUAL-ISH STEP
---------------------------------------
The approved rule (BR-10) is:

    high-priority  <=>  ph_dashboard.analytics_asinsegmentasin.priority IN (approved values)

`ph_dashboard` has **no DSN on this machine**. It is reachable only through the
read-only Ledsone Database MCP tool, exactly like the PH spine. So the daily
automation cannot query it; it reads the snapshot this script writes, the same
pattern `04_DATA/ph_spine.json` already uses.

HOW TO REFRESH THE LIST
-----------------------
1. Run this query through the read-only ph_dashboard MCP tool and save the result
   (the MCP client auto-saves large results to a file):

       SELECT json_agg(DISTINCT asin)::text AS payload
       FROM public.analytics_asinsegmentasin
       WHERE priority IN ('Scale','Fix Now');

   Use `--print-sql` to get this query with the currently approved values filled in,
   so the staged file can never quote a different rule from the one that was run.

2. Convert the saved result:

       python stage_priority_asins.py <saved_mcp_result.json>

   or pass a plain JSON array of ASINs:

       python stage_priority_asins.py --asins asins.json

The written file records the source, the approved values and the staging time.
`automation/alerts.py::priority_rule()` refuses a staged file whose source or values
do not match the approved rule, so a list staged under a different rule cannot
silently become the alert population.

This script writes ONE local file. It performs no database connection and no write
to any production system.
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

import config                                                    # noqa: E402

ASIN_RE = re.compile(r'^[A-Z0-9]{10}$')


def approved_rule():
    rule = config.load_overrides().get('priority_rule') or {}
    if not config.gate('priority_rule_approved'):
        sys.exit('REFUSING: priority_rule_approved is not set. Staging a list before '
                 'the rule is approved would create an unapproved priority population.')
    src = rule.get('source') or config.PRIORITY_SOURCE_CANDIDATE
    vals = rule.get('values') or []
    if not vals:
        sys.exit('REFUSING: no approved priority values in config.local.json '
                 '("priority_rule": {"values": [...]}).')
    return rule, src, vals


def sql_for(src, vals):
    table, column = src.rsplit('.', 1)
    if '.' not in table:
        table = 'public.' + table
    quoted = ', '.join("'" + v.replace("'", "''") + "'" for v in vals)
    return ('SELECT json_agg(DISTINCT asin)::text AS payload\n'
            'FROM %s\nWHERE %s IN (%s);' % (table, column, quoted))


def asins_from(path):
    """Accept a saved MCP result, a JSON array, or a plain comma/newline-separated
    list (what `string_agg(DISTINCT asin, ',')` returns - the most compact export)."""
    text = open(path, encoding='utf-8').read().strip()
    try:
        obj = json.loads(text)
    except ValueError:
        return [p for p in re.split(r'[,\s]+', text) if p]
    if isinstance(obj, list):
        return obj
    rows = (((obj.get('data') or {}).get('rows'))
            or ((obj.get('data') or {}).get('statements') or [{}])[0].get('rows') or [])
    if not rows:
        sys.exit('no rows in %s - did the MCP query return anything?' % path)
    payload = rows[0].get('payload')
    if payload is None:
        sys.exit('row has no "payload" column - the query must select '
                 'json_agg(DISTINCT asin)::text AS payload')
    return json.loads(payload) if payload else []


def checksum_sql(src, vals):
    """Run this alongside the export to get the source's own count and checksum, then
    pass them to --expect-count / --expect-md5 so the staged file is proved identical
    to what the database returned."""
    table, column = src.rsplit('.', 1)
    if '.' not in table:
        table = 'public.' + table
    quoted = ', '.join("'" + v.replace("'", "''") + "'" for v in vals)
    return ('SELECT count(DISTINCT asin) AS approved_asins,\n'
            "       md5(string_agg(DISTINCT asin, ',')) AS list_md5\n"
            'FROM %s\nWHERE %s IN (%s);' % (table, column, quoted))


def list_md5(asins) -> str:
    """Must match Postgres md5(string_agg(DISTINCT asin, ',')) - which sorts, because
    string_agg(DISTINCT ...) orders by the aggregated value."""
    return hashlib.md5(','.join(sorted(asins)).encode('utf-8')).hexdigest()


def opt(argv, name):
    for a in argv:
        if a.startswith(name + '='):
            return a.split('=', 1)[1]
    return None


def main(argv):
    rule, src, vals = approved_rule()
    if '--print-sql' in argv:
        print(sql_for(src, vals))
        print()
        print(checksum_sql(src, vals))
        return 0
    args = [a for a in argv if not a.startswith('--')]
    if not args:
        print(__doc__.strip())
        print('\nApproved rule: %s IN %s' % (src, vals))
        print('\nQuery to run through the read-only MCP tool:\n')
        print(sql_for(src, vals))
        return 2

    raw = asins_from(args[0])
    asins = sorted({str(a).strip().upper() for a in raw if str(a).strip()})
    bad = [a for a in asins if not ASIN_RE.match(a)]
    if bad:
        sys.exit('REFUSING: %d value(s) are not ASIN-shaped, e.g. %s' % (len(bad), bad[:3]))
    if not asins:
        sys.exit('REFUSING: the staged list is empty. An empty high-priority population '
                 'is indistinguishable from a failed query - fix the source first.')

    # Integrity: the staged snapshot must be exactly what the source returned. A
    # transcribed or truncated export is the realistic failure here, and it would
    # silently shrink the alert population, so it is checked rather than trusted.
    got_md5 = list_md5(asins)
    want_n, want_md5 = opt(argv, '--expect-count'), opt(argv, '--expect-md5')
    if want_n and int(want_n) != len(asins):
        sys.exit('REFUSING: expected %s ASINs, got %d - the export is incomplete.'
                 % (want_n, len(asins)))
    if want_md5 and want_md5.strip().lower() != got_md5:
        sys.exit('REFUSING: list checksum %s does not match the source checksum %s - '
                 'the export does not match the database.' % (got_md5, want_md5.strip()))
    if not (want_n or want_md5):
        print('WARNING: staged without --expect-count/--expect-md5, so the snapshot is '
              'not proved against the source. Its checksum is %s' % got_md5)

    out = {
        'source': src,
        'values': vals,
        'approved_by': rule.get('approved_by'),
        'approved_on': rule.get('approved_on'),
        'staged_at': datetime.datetime.now().astimezone().isoformat(timespec='seconds'),
        'staged_from': os.path.basename(args[0]),
        'count': len(asins),
        'list_md5': got_md5,
        'verified_against_source': bool(want_md5 or want_n),
        'asins': asins,
    }
    with open(config.PRIORITY_FILE, 'w', encoding='utf-8') as f:
        json.dump(out, f, indent=1)
    print('staged %d high-priority ASINs -> %s' % (len(asins), config.PRIORITY_FILE))
    print('rule: %s IN %s' % (src, vals))
    print('run 03_SCRIPTS/build_notifications.py (or the daily rebuild) to apply it')
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
