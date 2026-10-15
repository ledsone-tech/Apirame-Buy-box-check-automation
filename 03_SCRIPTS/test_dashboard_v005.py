"""Phase 8 tests for the v005 High-Priority Buy Box Loss alert system.

Three layers, all real:

  RULE      build_notifications.build_alerts / qualifies driven with synthetic rows,
            in memory. This is where the NO->NO, NO->YES, missing-previous,
            NOT VERIFIED, stale-evidence, normal-priority and duplicate cases are
            proved, because the real dataset cannot contain a qualifying alert while
            the priority rule is unapproved.
  DASHBOARD the real built v005 file in Playwright/Chromium over file://, so the
            offline standalone case is what is actually exercised.
  FIXTURE   a copy of that file in the scratchpad with a SYNTHETIC feed swapped into
            the embedded payload, so bell count, Mark as read, Mark all as read and
            click-through can be driven with alerts present. The real dashboard in
            05_OUTPUT is never touched and never shows a synthetic alert.

Nothing here writes to a production database, publishes, or sends anything; test 20
asserts that.

    python test_dashboard_v005.py                  # newest dated v005 file
    python test_dashboard_v005.py <path.html>

Writes 04_DATA/test_results_v005.json and prints a PASS/FAIL table.
"""
import datetime
import glob
import importlib.util
import json
import os
import re
import sys
import tempfile

ROOT = r'C:\Users\LED 222\Buy_Box_Check_Automation_Tharsi'
D = os.path.join(ROOT, '04_DATA')
OUTDIR = os.path.join(ROOT, '05_OUTPUT')
SCRIPTS = os.path.join(ROOT, '03_SCRIPTS')
sys.path.insert(0, SCRIPTS)
sys.path.insert(0, os.path.join(ROOT, 'automation'))

import build_notifications as BN            # noqa: E402

RESULTS = []
TODAY = datetime.date.today()
# an isolated place for the synthetic fixture - never 05_OUTPUT
FIXDIR = os.path.join(tempfile.gettempdir(), 'bbox_v005_fixture')


def check(name, ok, detail=''):
    RESULTS.append({'test': name, 'status': 'PASS' if ok else 'FAIL', 'detail': str(detail)})
    print('  %-56s %s %s' % (name, 'PASS' if ok else 'FAIL', detail))
    return bool(ok)


def newest_v005():
    f = sorted(glob.glob(os.path.join(OUTDIR, '*_tharsi_buy_box_monitor_v005.html')))
    if not f:
        sys.exit('no v005 dashboard found in 05_OUTPUT')
    return f[-1]


def load(n):
    with open(os.path.join(D, n + '.json'), encoding='utf-8') as f:
        return json.load(f)


# ------------------------------------------------------------------ synthetic rows
def row(**kw):
    """A dataset-shaped row. Defaults describe a qualifying loss two days ago."""
    r = {'asin': 'B0SYNTH001', 'sku': 'SYN-1', 'mapped_sku': 'SYN-1',
         'account': 'LEDSone', 'marketplace': 'UK', 'category': 'Bulbs',
         'status': 'NO', 'bb_pct': 0.0, 'prev_pct': 100.0,
         'last_checked': (TODAY - datetime.timedelta(days=1)).isoformat(),
         'prev_date': (TODAY - datetime.timedelta(days=2)).isoformat(),
         'official_reason': 'Unknown', 'listing_status': 'Active', 'conflict': False}
    r.update(kw)
    return r


def priority_staging_tests():
    """The approved rule is analytics_asinsegmentasin.priority IN (Scale, Fix Now),
    staged to 04_DATA/priority_asins.json. Prove the wiring works - including that a
    list staged under a DIFFERENT rule is refused - without touching the real file."""
    print('\n-- priority rule: staging wiring --')
    import alerts                                               # noqa: E402
    import config                                               # noqa: E402

    rule = config.load_overrides().get('priority_rule') or {}
    src, vals = rule.get('source'), rule.get('values')
    check('P1 approved rule is recorded in config',
          config.gate('priority_rule_approved') and src and vals,
          '%s IN %s' % (src, vals))

    staged = (json.load(open(config.PRIORITY_FILE, encoding='utf-8'))
              if config.PRIORITY_FILE.exists() else None)
    before = json.dumps(staged, sort_keys=True) if staged else None
    ok, why, asins = alerts.priority_rule()
    if staged is None:
        check('P2 no staged list -> the rule yields no ASINs',
              ok is False and 'NOT been staged' in why)
    else:
        check('P2 the staged list activates the rule',
              ok and len(asins) == staged['count'] == len(staged['asins']), why)
        check('P2a the staged snapshot matches the approved rule',
              staged['source'] == src and sorted(staged['values']) == sorted(vals),
              '%s IN %s' % (staged['source'], staged['values']))
        import stage_priority_asins as SP                        # noqa: E402
        check('P2b the staged snapshot was verified against the source, and its '
              'recorded checksum still matches its own contents',
              staged.get('verified_against_source') is True
              and staged.get('list_md5') == SP.list_md5(staged['asins']),
              'md5 %s' % staged.get('list_md5'))

    os.makedirs(FIXDIR, exist_ok=True)
    tmp = os.path.join(FIXDIR, 'priority_asins.json')
    real = config.PRIORITY_FILE
    try:
        config.PRIORITY_FILE = __import__('pathlib').Path(tmp)
        json.dump({'source': src, 'values': vals, 'staged_at': '2026-10-15T12:00:00+05:30',
                   'count': 1, 'asins': ['B0SYNTH001']}, open(tmp, 'w', encoding='utf-8'))
        ok, why, asins = alerts.priority_rule()
        check('P3 a correctly staged list activates the rule',
              ok and asins == {'B0SYNTH001'}, why)
        a, f = BN.build_alerts([row()], asins, TODAY)
        check('P4 end to end: staged list -> a real alert is generated',
              len(a) == 1 and a[0]['priority'] == 'High' and f['high_priority'] == 1)

        json.dump({'source': src, 'values': ['Quick Win'], 'staged_at': 'x',
                   'asins': ['B0SYNTH001']}, open(tmp, 'w', encoding='utf-8'))
        ok, why, asins = alerts.priority_rule()
        check('P5 a list staged under different values is refused',
              not ok and not asins and 'does not match' in why, why)

        json.dump({'source': src, 'values': vals, 'staged_at': 'x', 'asins': []},
                  open(tmp, 'w', encoding='utf-8'))
        ok, why, _ = alerts.priority_rule()
        check('P6 an empty staged list does not silently approve everything',
              not ok and 'empty' in why.lower(), why)
    finally:
        config.PRIORITY_FILE = real
        if os.path.exists(tmp):
            os.remove(tmp)
    after = (json.dumps(json.load(open(real, encoding='utf-8')), sort_keys=True)
             if real.exists() else None)
    check('P7 the tests did not create or alter the real staged list',
          after == before, 'unchanged' if after == before else 'MUTATED')


def rule_tests():
    print('\n-- rule: synthetic fixtures, in memory --')
    P = {'B0SYNTH001'}                     # pretend this ASIN is approved high-priority

    a, f = BN.build_alerts([row()], P, TODAY)
    check('4  confirmed YES->NO with all conditions met alerts',
          len(a) == 1 and a[0]['type'] == 'high_priority_loss'
          and a[0]['prev_status'] == 'YES' and a[0]['curr_status'] == 'NO'
          and a[0]['priority'] == 'High', f)
    first = a[0] if a else {}
    check('4b alert carries every required field',
          all(first.get(k) for k in ('asin', 'sku', 'account', 'marketplace',
                                     'prev_status', 'curr_status', 'reason',
                                     'as_at', 'priority', 'id')),
          sorted(first))

    a, _ = BN.build_alerts([row(asin='B0NORMAL01')], P, TODAY)
    check('5  normal-priority ASIN does not alert', not a)

    a, _ = BN.build_alerts([row(prev_pct=0.0)], P, TODAY)
    check('6  NO -> NO does not alert', not a)

    a, _ = BN.build_alerts([row(bb_pct=100.0, status='YES', prev_pct=0.0)], P, TODAY)
    check('7  NO -> YES does not alert', not a)

    a, _ = BN.build_alerts([row(prev_pct=None, prev_date=None)], P, TODAY)
    check('8  missing previous reading does not alert', not a)

    a, _ = BN.build_alerts([row(status='NOT VERIFIED', bb_pct=None)], P, TODAY)
    check('9  NOT VERIFIED does not alert', not a)

    old = (TODAY - datetime.timedelta(days=9)).isoformat()
    older = (TODAY - datetime.timedelta(days=10)).isoformat()
    a, f = BN.build_alerts([row(last_checked=old, prev_date=older)], P, TODAY)
    check('10 stale ownership evidence does not alert',
          not a and f['comparable'] == 1 and f['trustworthy'] == 0, f)
    a, _ = BN.build_alerts([row(prev_date=row()['last_checked'])], P, TODAY)
    check('10b unordered / same-date readings do not alert', not a)
    a, _ = BN.build_alerts([row(conflict=True)], P, TODAY)
    check('10c conflicting evidence does not alert', not a)
    a, _ = BN.build_alerts([row(account='', marketplace='')], P, TODAY)
    check('10d missing account / marketplace does not alert', not a)

    r1 = row()
    a1, _ = BN.build_alerts([r1], P, TODAY)
    a2, _ = BN.build_alerts([dict(r1)], P, TODAY)
    dup, _ = BN.build_alerts([r1, dict(r1)], P, TODAY)
    check('11 duplicate transition -> one stable id',
          a1[0]['id'] == a2[0]['id'] and len({n['id'] for n in dup}) == 1,
          a1[0]['id'])
    moved, _ = BN.build_alerts([row(last_checked=TODAY.isoformat())], P, TODAY)
    check('11b a different transition gets a different id',
          moved[0]['id'] != a1[0]['id'])

    a, _ = BN.build_alerts([row()], set(), TODAY)
    check('3  no approved rule -> no alert from a genuine loss', not a)
    priority_staging_tests()
    ok, why, _ = BN.qualifies(row(), set(), TODAY)
    check('3b the stated blocker is the priority rule',
          not ok and any('high-priority' in w for w in why), why)

    # the real dataset, with the real (unapproved) rule
    rows = load('dashboard_rows_v003')
    approved, _, pri = __import__('alerts').priority_rule()
    real, rf = BN.build_alerts(rows, pri, TODAY)
    feed = load('notifications')
    check('3c re-derived from the dataset == the shipped feed',
          len(real) == feed['total'] and rf == feed['funnel']
          and {n['id'] for n in real} == {n['id'] for n in feed['notifications']}, rf)
    check('3d every alert is backed by the approved priority list',
          approved == bool(pri)
          and all(n['asin'] in pri for n in feed['notifications'])
          and (feed['total'] == 0 or approved),
          '%d alerts, %d approved ASINs' % (feed['total'], len(pri)))
    return feed


# ---------------------------------------------------------------- static / markup
def static_tests(html_path, feed):
    print('\n-- data + markup --')
    raw = open(html_path, 'rb').read()
    text = raw.decode('utf-8', errors='replace')

    check('1  only the high-priority category is in the feed',
          set(feed['counts']) == {'high_priority_loss'}
          and all(n['type'] == 'high_priority_loss' for n in feed['notifications']),
          sorted(feed['counts']))
    check('1b panel is titled High-Priority Buy Box Loss Alerts',
          'High-Priority Buy Box Loss Alerts' in text)
    check('2  no unrelated notification category remains in the HTML',
          not any(s in text for s in ('id="nChips"', 'id="asum"', 'Possible Loss',
                                      'Historical Signal', 'Stale Data Warnings',
                                      'Publication Failed', 'Recoveries',
                                      'Confirmed Loss', 'Processing Errors')))
    check('2b category filter chips are gone',
          '.chip' not in text and 'nFilter' not in text)
    # Three legitimate states, and the panel must say which one we are in:
    #   approved + staged list  -> alerts, no note
    #   approved, list unstaged -> 0 alerts, "list not yet loaded"
    #   rule not approved       -> 0 alerts, "criteria not configured"
    live = feed['priority_rule_approved']
    expect_note = ('' if live else
                   BN.NOT_STAGED_NOTE if BN.rule_is_approved()
                   else BN.NOT_CONFIGURED_NOTE)
    check('3e the panel note matches the real state',
          feed['priority_note'] == expect_note,
          'note=%r approved=%s' % (feed['priority_note'], live))
    check('3f an alert exists only under an approved, verified rule',
          (feed['total'] == 0) or (live and feed['priority_asin_count'] > 0),
          '%d alerts from %d approved ASINs'
          % (feed['total'], feed['priority_asin_count']))
    check('15 the no-alert state wording is present for the empty case',
          'No high-priority Buy Box loss alerts.' in text)
    check('17 offline: no external asset reference',
          '<script src' not in text and '<link href' not in text
          and 'src="http' not in text and '@import' not in text)
    check('20a no credential or internal host in the output',
          not any(s in text for s in ('PGPASSWORD', 'postgres://', 'password='))
          and not re.search(r'\b(?:\d{1,3}\.){3}\d{1,3}\b', text))
    check('20b no synthetic record in the shipped feed',
          not any(re.search(r'TEST|SYNTH|DUMMY|SAMPLE', n.get('asin') or '', re.I)
                  for n in feed['notifications']))
    check('16 evidence is stated as historical, not live',
          'historical' in feed['evidence_note'].lower()
          and 'not a live' in feed['evidence_note'].lower())

    print('\n-- preserved dashboard features --')
    for name, marker in [('total ASIN count', 'id="cTot"'),
                         ('YES / NO / NOT VERIFIED counts', 'id="cNv"'),
                         ('ASIN / SKU search', 'id="q"'),
                         ('marketplace filter', 'id="fMkt"'),
                         ('account filter', 'id="fAcct"'),
                         ('category filter', 'id="fCat"'),
                         ('status filter', 'id="fStat"'),
                         ('reason investigation', 'id="bars"'),
                         ('daily history', 'id="hist"'),
                         ('export to Excel', 'id="exp"'),
                         ('source freshness banner', 'id="bStale"'),
                         ('run check', 'id="runCheck"')]:
        check('18 preserved: %s' % name, marker in text)

    print('\n-- diagnostics kept, but not as alerts --')
    diag = load('notification_diagnostics')
    check('18b removed categories still derived to the diagnostics file',
          set(diag['counts']) >= {'possible_loss', 'historical_signal', 'recovery',
                                  'ongoing_no', 'check_error'}, diag['counts'])
    check('18c publication outcome kept out of the bell, in diagnostics',
          'publication' in diag and 'publication_failed' not in feed['counts'])
    check('18d diagnostics are not embedded in the dashboard',
          'notification_diagnostics' not in text)
    return text


# ---------------------------------------------------------------- browser
def swap_feed(html_path, feed, name):
    """Write a copy of the real page with `feed` swapped into the embedded payload,
    OUTSIDE 05_OUTPUT. Used to exercise a state the live data does not currently
    show - today that is the no-alert state."""
    text = open(html_path, encoding='utf-8').read()
    i = text.rindex('"notif":')
    j = text.index(';', i)                       # end of `const PAY = {...};`
    out = text[:i] + '"notif":' + json.dumps(feed, separators=(',', ':')) + '}' + text[j:]
    os.makedirs(FIXDIR, exist_ok=True)
    p = os.path.join(FIXDIR, name)
    open(p, 'w', encoding='utf-8').write(out)
    return p


def empty_fixture(html_path, feed):
    """The no-alert state: rule unapproved, zero alerts, neutral note."""
    f = dict(feed)
    f.update({'priority_rule_approved': False,
              'priority_note': BN.NOT_CONFIGURED_NOTE,
              'priority_asin_count': 0,
              'counts': {'high_priority_loss': 0}, 'total': 0, 'notifications': []})
    return swap_feed(html_path, f, 'v005_no_alerts.html')


def browser_tests(html_path, feed):
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        check('browser tests', False, 'playwright not installed')
        return
    url = 'file:///' + html_path.replace('\\', '/')
    alerts_live = feed['notifications']
    eurl = 'file:///' + empty_fixture(html_path, feed).replace('\\', '/')

    with sync_playwright() as pw:
        b = pw.chromium.launch()
        pg = b.new_page(viewport={'width': 1600, 'height': 1000})
        errs = []
        pg.on('pageerror', lambda e: errs.append(str(e)))
        pg.on('console', lambda m: errs.append(m.text) if m.type == 'error' else None)

        print('\n-- browser: the real dashboard (%d live alerts) --' % len(alerts_live))
        pg.goto(url, wait_until='load')
        pg.wait_for_selector('#tb tr', timeout=60000)
        panel_open = lambda p=pg: p.evaluate(
            "() => document.getElementById('nPanel').classList.contains('on')")
        check('17b offline standalone file loads with no JS error', not errs,
              '; '.join(errs[:2]))
        check('12 bell badge is the true unread count',
              pg.inner_text('#bellCount') == str(len(alerts_live))
              and (pg.get_attribute('#bellCount', 'class') or '')
              == ('' if alerts_live else 'zero'))
        pg.click('#bellBtn')
        pg.wait_for_timeout(350)
        check('12a panel opens with one card per alert (first page)',
              panel_open() and pg.locator('.nItem').count() == min(40, len(alerts_live)),
              '%d cards' % pg.locator('.nItem').count())
        check('2c no filter chips rendered',
              pg.locator('.chip').count() == 0 and pg.locator('#nChips').count() == 0)
        check('12b Mark all as read is enabled while something is unread',
              not pg.is_disabled('#nReadAll'))
        pg.keyboard.press('Escape')
        pg.wait_for_timeout(250)
        check('12c panel closes on Escape', not panel_open())

        print('\n-- browser: the no-alert state (zero-alert fixture) --')
        ep = b.new_page(viewport={'width': 1500, 'height': 950})
        eerrs = []
        ep.on('pageerror', lambda e: eerrs.append(str(e)))
        ep.goto(eurl, wait_until='load')
        ep.wait_for_selector('#tb tr', timeout=60000)
        check('15a badge hidden and zero when there are no alerts',
              ep.get_attribute('#bellCount', 'class') == 'zero'
              and ep.inner_text('#bellCount') == '0' and not eerrs)
        ep.click('#bellBtn')
        ep.wait_for_timeout(350)
        check('15b empty state shows the required wording',
              panel_open(ep) and 'No high-priority Buy Box loss alerts.'
              in ep.inner_text('#nList'))
        check('15c the zero-state note is shown, neutral',
              BN.NOT_CONFIGURED_NOTE in ep.inner_text('#nList'))
        check('15d Mark all as read is disabled with nothing unread',
              ep.is_disabled('#nReadAll'))
        ep.close()

        print('\n-- browser: regression on existing dashboard features --')
        check('18e summary cards still populate',
              pg.inner_text('#cTot').replace(',', '') == str(len(load('dashboard_rows_v003'))),
              pg.inner_text('#cTot'))
        check('18f results table still renders 50 rows',
              pg.locator('#tb tr').count() == 50)
        pg.fill('#q', 'B072R5FSMB')
        pg.wait_for_timeout(400)
        check('18g search filter still works',
              pg.locator('#tb tr').count() >= 1 and 'B072R5FSMB' in pg.inner_text('#tb'))
        pg.fill('#q', '')
        pg.wait_for_timeout(300)
        pg.locator('#tb tr').first.click()
        pg.wait_for_timeout(400)
        check('18h row drawer still opens', pg.is_visible('#drw'))
        pg.keyboard.press('Escape')
        pg.wait_for_timeout(250)
        check('18i reason investigation still renders', 'Unknown' in pg.inner_text('#bars'))
        check('18j daily history still renders', 'Check date' in pg.inner_text('#hist'))
        check('18k source freshness information still shown',
              'Historical data' in pg.inner_text('#bStale'))

        print('\n-- browser: alert cards (real alerts, real page) --')
        fp = b.new_page(viewport={'width': 1500, 'height': 950})
        ferrs = []
        fp.on('pageerror', lambda e: ferrs.append(str(e)))
        fp.goto(url, wait_until='load')
        fp.wait_for_selector('#tb tr', timeout=60000)
        fix_alerts = alerts_live
        check('12d bell count equals the number of alerts',
              fp.inner_text('#bellCount') == str(len(fix_alerts)) and not ferrs,
              '; '.join(ferrs[:2]))
        fp.click('#bellBtn')
        fp.wait_for_selector('.nItem')
        # inner_text is the RENDERED text, so CSS text-transform applies - compare upper
        card = fp.locator('.nItem').first.inner_text().upper()
        a0 = fix_alerts[0]
        missing = [s for s in (a0['asin'], a0['sku'], a0['account'], a0['marketplace'],
                               'YES', 'NO', a0['reason'], a0['as_at'], 'PRIORITY: HIGH')
                   if s.upper() not in card]
        check('4c card shows ASIN, SKU, account, marketplace, YES->NO, reason, date',
              not missing, 'missing %s' % missing if missing else '')
        check('1c every card is a high-priority loss card',
              fp.locator('.nItem .nTag').count() == min(40, len(fix_alerts))
              and set(t.strip().upper() for t in fp.locator('.nItem .nTag')
                      .all_inner_texts()) == {'HIGH-PRIORITY BUY BOX LOSS'})
        check('1d every card carries Priority: High',
              fp.locator('.nItem .nPri').count() == min(40, len(fix_alerts)))

        print('\n-- browser: mark as read --')
        fp.locator('.nMark').first.click()
        fp.wait_for_timeout(300)
        check('13 Mark as read decrements the count without navigating',
              fp.inner_text('#bellCount') == str(len(fix_alerts) - 1)
              and fp.locator('.nItem.read').count() == 1
              and panel_open(fp))
        fp.reload(wait_until='load')
        fp.wait_for_selector('#tb tr')
        check('13b read state survives a reload (this browser)',
              fp.inner_text('#bellCount') == str(len(fix_alerts) - 1))
        fp.click('#bellBtn')
        fp.wait_for_selector('.nItem')
        fp.click('#nReadAll')
        fp.wait_for_timeout(300)
        check('13c Mark all as read clears the badge',
              fp.inner_text('#bellCount') == '0'
              and fp.get_attribute('#bellCount', 'class') == 'zero'
              and fp.is_disabled('#nReadAll'))

        print('\n-- browser: click-through --')
        fp.evaluate("() => { try{ localStorage.removeItem('bbox_notif_read_v1'); }catch(e){} }")
        fp.reload(wait_until='load')
        fp.wait_for_selector('#tb tr')
        fp.click('#bellBtn')
        fp.wait_for_selector('.nItem')
        fp.locator('.nItem').first.click()
        fp.wait_for_timeout(600)
        check('14 click opens the ASIN detail for that row',
              fp.is_visible('#drw') and a0['asin'] in fp.inner_text('#drw')
              and fp.input_value('#q') == a0['asin'] and not panel_open(fp))
        check('14b the clicked alert is now read',
              fp.inner_text('#bellCount') == str(len(fix_alerts) - 1))

        print('\n-- browser: mobile --')
        fp.keyboard.press('Escape')
        fp.set_viewport_size({'width': 390, 'height': 844})
        fp.wait_for_timeout(300)
        check('16a bell visible at phone width', fp.is_visible('#bellBtn'))
        fp.click('#bellBtn')
        fp.wait_for_selector('.nItem')
        w = fp.evaluate("() => document.getElementById('nPanel').getBoundingClientRect().width")
        check('16b panel is full width on mobile', abs(w - 390) < 2, '%.0fpx' % w)
        check('16c no horizontal page overflow',
              fp.evaluate("() => document.documentElement.scrollWidth <= window.innerWidth + 1"),
              fp.evaluate("() => document.documentElement.scrollWidth"))

        print('\n-- screenshots --')
        pg.set_viewport_size({'width': 1500, 'height': 950})
        pg.reload(wait_until='load')
        pg.wait_for_selector('#tb tr')
        shots = []
        s = os.path.join(ROOT, '06_EVIDENCE', 'v005_01_header_bell.png')
        pg.screenshot(path=s, clip={'x': 0, 'y': 0, 'width': 1500, 'height': 430})
        shots.append(s)
        pg.click('#bellBtn')
        pg.wait_for_timeout(700)
        s = os.path.join(ROOT, '06_EVIDENCE', 'v005_02_panel_alerts.png')
        pg.screenshot(path=s)
        shots.append(s)
        ez = b.new_page(viewport={'width': 1500, 'height': 950})
        ez.goto(eurl, wait_until='load')
        ez.wait_for_selector('#tb tr')
        ez.click('#bellBtn')
        ez.wait_for_timeout(700)
        s = os.path.join(ROOT, '06_EVIDENCE', 'v005_03_panel_no_alerts.png')
        ez.screenshot(path=s)
        shots.append(s)
        ez.close()
        fp.set_viewport_size({'width': 390, 'height': 844})
        fp.wait_for_timeout(700)
        s = os.path.join(ROOT, '06_EVIDENCE', 'v005_04_mobile_panel.png')
        fp.screenshot(path=s)
        shots.append(s)
        for s in shots:
            check('screenshot %s' % os.path.basename(s), os.path.exists(s))
        b.close()


# ---------------------------------------------------------------- integration
def integration_tests(html_path):
    print('\n-- daily rebuild integration --')
    import rebuild                                              # noqa: E402
    check('19 pipeline builds v005',
          rebuild.HTML_BUILDER == 'build_html_v005.py'
          and rebuild.output_path(datetime.date(2026, 10, 15)).endswith(
              '2026-10-15_tharsi_buy_box_monitor_v005.html'))
    check('19b notification build is a step in the daily chain',
          'build_notifications.py' in rebuild.CHAIN
          and rebuild.CHAIN.index('build_notifications.py')
          > rebuild.CHAIN.index('build_v003_dataset.py'))
    try:
        checks = rebuild.validate(html_path, lambda *a: None)
        ok = True
    except Exception as e:
        checks, ok = {'error': str(e)}, False
    check('19c the built dashboard passes the pipeline validator', ok, checks)
    check('19d validator fails a build that loses the bell',
          _validator_rejects(html_path, 'id="bellBtn"', 'id="bellXXX"'))
    check('19e validator fails a build that brings a category back',
          _validator_rejects(html_path, '<div class="nTools">',
                             '<div class="nChips" id="nChips"></div><div class="nTools">'))
    check('19f publisher resolves the current dashboard version',
          _publisher_path_is_v005())

    print('\n-- no production side effects --')
    import config                                               # noqa: E402
    import alerts                                               # noqa: E402
    check('20c alert delivery stays off (no email / Discord / external send)',
          config.gate('alert_delivery_approved') is False
          and config.ALERT_CHANNEL is None and not config.ALERT_RECIPIENTS
          and config.ALERT_DRY_RUN_DEFAULT is True)
    ok, _, pri = alerts.priority_rule()
    total = json.load(open(os.path.join(D, 'notifications.json'),
                           encoding='utf-8'))['total']
    check('20d alerts exist only with an approved and staged ASIN list',
          (total == 0) or (ok and pri), '%d alerts, %d approved ASINs' % (total, len(pri)))
    check('20g tests did not change any approval gate',
          config.gate('priority_rule_approved')
          == bool((config.load_overrides().get('gates') or {})
                  .get('priority_rule_approved')))
    check('20e preserved dashboards untouched',
          all(os.path.exists(os.path.join(OUTDIR, f)) for f in (
              '2026-10-14_tharsi_buy_box_monitor_v001.html',
              '2026-10-14_tharsi_buy_box_monitor_v002.html',
              '2026-10-14_tharsi_buy_box_monitor_v003.html',
              '2026-10-15_tharsi_buy_box_monitor_v003.html',
              '2026-10-15_tharsi_buy_box_monitor_v004.html')))
    check('20f the synthetic fixture lives outside 05_OUTPUT',
          not glob.glob(os.path.join(OUTDIR, '*fixture*')) and FIXDIR.lower().find(
              OUTDIR.lower()) < 0, FIXDIR)


def _validator_rejects(html_path, find, replace):
    """Break the built file in a temp copy and confirm validate() refuses it."""
    import rebuild                                              # noqa: E402
    text = open(html_path, encoding='utf-8').read().replace(find, replace, 1)
    os.makedirs(FIXDIR, exist_ok=True)
    p = os.path.join(FIXDIR, 'broken.html')
    open(p, 'w', encoding='utf-8').write(text)
    try:
        rebuild.validate(p, lambda *a: None)
        return False
    except rebuild.RebuildFailed:
        return True
    finally:
        os.remove(p)


def _publisher_path_is_v005():
    """The publisher must take the dashboard path from rebuild.output_path(), not a
    hardcoded version - that is what stopped it publishing a stale v003 at the v004
    bump. Checked on the source so no publish code is executed."""
    src = open(os.path.join(ROOT, 'automation', 'publisher.py'), encoding='utf-8').read()
    block = src[src.index('if html_path is None'):src.index('html_path = pathlib.Path(html_path)')]
    code = '\n'.join(l for l in block.splitlines() if not l.strip().startswith('#'))
    return '_rb.output_path()' in code and 'v004' not in code and 'v003' not in code


def main():
    html = sys.argv[1] if len(sys.argv) > 1 else newest_v005()
    print('testing: %s' % html)
    feed = rule_tests()
    static_tests(html, feed)
    browser_tests(html, feed)
    integration_tests(html)

    n_pass = sum(1 for r in RESULTS if r['status'] == 'PASS')
    n_fail = len(RESULTS) - n_pass
    out = {'html': html, 'version': 'v005',
           'ran_at': datetime.datetime.now().astimezone().isoformat(timespec='seconds'),
           'passed': n_pass, 'failed': n_fail, 'results': RESULTS}
    with open(os.path.join(D, 'test_results_v005.json'), 'w', encoding='utf-8') as f:
        json.dump(out, f, indent=1)
    print('\n%d passed, %d failed' % (n_pass, n_fail))
    return 1 if n_fail else 0


if __name__ == '__main__':
    sys.exit(main())
