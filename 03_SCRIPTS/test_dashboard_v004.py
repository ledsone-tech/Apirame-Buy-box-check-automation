"""Phase 8 tests for the v004 in-dashboard notification system.

Drives the real built HTML in a real browser (Playwright/Chromium) over file:// so the
offline standalone case is what is actually exercised. Also re-derives the feed from
the dataset independently of build_notifications.py, so a classification bug in the
generator cannot pass by agreeing with itself.

    python test_dashboard_v004.py                  # tests the newest dated v004 file
    python test_dashboard_v004.py <path.html>

Writes 04_DATA/test_results_v004.json and prints a PASS/FAIL table.
"""
import datetime
import glob
import json
import os
import re
import sys

ROOT = r'C:\Users\LED 222\Buy_Box_Check_Automation_Tharsi'
D = os.path.join(ROOT, '04_DATA')
OUTDIR = os.path.join(ROOT, '05_OUTPUT')

RESULTS = []


def check(name, ok, detail=''):
    RESULTS.append({'test': name, 'status': 'PASS' if ok else 'FAIL', 'detail': str(detail)})
    print('  %-52s %s %s' % (name, 'PASS' if ok else 'FAIL', detail))
    return ok


def newest_v004():
    f = sorted(glob.glob(os.path.join(OUTDIR, '*_tharsi_buy_box_monitor_v004.html')))
    if not f:
        sys.exit('no v004 dashboard found in 05_OUTPUT')
    return f[-1]


def load(n):
    with open(os.path.join(D, n + '.json'), encoding='utf-8') as f:
        return json.load(f)


# ---------------------------------------------------------------- static / data tests
def static_tests(html_path):
    print('\n-- data + markup --')
    raw = open(html_path, 'rb').read()
    text = raw.decode('utf-8', errors='replace')
    feed = load('notifications')
    rows = load('dashboard_rows_v003')

    check('1  bell markup present',
          all(m in text for m in ('id="bellBtn"', 'id="bellCount"', '<svg viewBox="0 0 24 24"')))
    check('2  panel markup present',
          all(m in text for m in ('id="nPanel"', 'id="nList"', 'id="nChips"',
                                  'id="nReadAll"', 'id="nUnreadOnly"', 'id="nClose"')))
    check('3  alert summary strip present', 'id="asum"' in text)
    check('4  feed embedded in the HTML', '"notif":{' in text or '"notif": {' in text)
    check('5  no external asset reference',
          '<script src' not in text and '<link href' not in text)
    check('6  no credential leaked into output',
          not any(s in text for s in ('PGPASSWORD', 'postgres://', 'password=')))

    # --- independent re-derivation of the feed from the dataset ---
    def d(s):
        try:
            return datetime.date(*map(int, s.split('-')))
        except Exception:
            return None
    exp = {'confirmed_loss': 0, 'possible_loss': 0, 'historical_signal': 0, 'recovery': 0}
    for r in rows:
        c, p, cd, pd = r.get('bb_pct'), r.get('prev_pct'), r.get('last_checked'), r.get('prev_date')
        ordered = bool(cd and pd and d(cd) and d(pd) and d(pd) < d(cd))
        if c == 0 and p is None:
            exp['historical_signal'] += 1
        elif c == 0 and p is not None and not ordered:
            exp['historical_signal'] += 1
        elif c == 0 and p == 100:
            exp['confirmed_loss'] += 1
        elif c == 0 and p is not None and p > 0:
            exp['possible_loss'] += 1
        elif c == 100 and p is not None and p < 100 and ordered:
            exp['recovery'] += 1
    got = feed['counts']
    for k, v in exp.items():
        check('7  re-derived %s == feed' % k, got.get(k, 0) == v,
              'expected %d, feed %d' % (v, got.get(k, 0)))

    check('8  verified YES->NO classification',
          all(n['prev_pct'] == 100 and n['curr_pct'] == 0 and n['prev_date'] < n['as_at']
              for n in feed['notifications'] if n['type'] == 'confirmed_loss'))
    check('9  historical signals assert no transition',
          all(n.get('prev_status') is None or n.get('prev_date') is None
              or not (n['prev_pct'] == 100)
              for n in feed['notifications'] if n['type'] == 'historical_signal'))
    ongoing = sum(1 for r in rows if r.get('bb_pct') == 0 and r.get('prev_pct') == 0)
    n_no = sum(1 for r in rows if r.get('status') == 'NO')
    loss = sum(got.get(k, 0) for k in ('confirmed_loss', 'possible_loss', 'historical_signal'))
    check('10 ongoing losses raise no notification', loss + ongoing == n_no,
          '%d loss + %d ongoing == %d NO' % (loss, ongoing, n_no))
    check('11 duplicate prevention: ids unique',
          len({n['id'] for n in feed['notifications']}) == len(feed['notifications']))

    ids_now = {n['id'] for n in feed['notifications']}
    st = load('notification_state')['first_seen']
    check('12 first-seen state covers every live id',
          ids_now <= set(st) and set(st) <= ids_now,
          '%d feed / %d state' % (len(ids_now), len(st)))

    stale = [n for n in feed['notifications'] if n['type'] == 'data_stale']
    newest = max(r['last_checked'] for r in rows if r.get('last_checked'))
    age = (datetime.date.today() - d(newest)).days
    check('13 stale warning matches the real newest reading',
          (age >= feed['stale_after_days']) == bool(stale)
          and (not stale or stale[0]['as_at'] == newest),
          'newest %s, %d days old' % (newest, age))

    check('14 no ASIN is labelled high-priority',
          feed['priority_rule_approved'] is False
          and not any('priorit' in json.dumps(n).lower() for n in feed['notifications']))
    check('15 every ownership notification carries an as-at date',
          all(n.get('as_at') for n in feed['notifications'] if n.get('scope') == 'asin'))
    check('16 evidence basis stated as historical, not live',
          'historical' in feed['evidence_note'].lower()
          and 'not a live' in feed['evidence_note'].lower())
    check('17 no synthetic record in the feed',
          not any(re.search(r'TEST|SYNTH|DUMMY|SAMPLE', n.get('asin') or '', re.I)
                  for n in feed['notifications']))
    return feed


# ---------------------------------------------------------------- browser tests
def browser_tests(html_path, feed):
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        check('18 browser tests', False, 'playwright not installed')
        return
    url = 'file:///' + html_path.replace('\\', '/')
    total = feed['total']
    unread_red = sum(1 for n in feed['notifications'] if n['colour'] == 'red')

    with sync_playwright() as pw:
        b = pw.chromium.launch()
        pg = b.new_page(viewport={'width': 1600, 'height': 1000})
        errs = []
        pg.on('pageerror', lambda e: errs.append(str(e)))
        pg.on('console', lambda m: errs.append(m.text) if m.type == 'error' else None)
        pg.goto(url, wait_until='load')
        pg.wait_for_selector('#tb tr', timeout=60000)

        print('\n-- browser: render --')
        check('18 no JS error on load', not errs, '; '.join(errs[:2]))
        check('19 bell icon renders', pg.is_visible('#bellBtn'))
        badge = pg.inner_text('#bellCount')
        check('20 unread count is the true total', badge == str(total),
              'badge %r, feed total %d' % (badge, total))
        check('21 badge is red when a red alert is unread',
              (pg.get_attribute('#bellCount', 'class') or '') == '' if unread_red else True)
        # The panel is always in the DOM and slides in via transform, so "closed" is
        # the aria/class state, not element visibility.
        panel_open = lambda: pg.evaluate(
            "() => document.getElementById('nPanel').classList.contains('on')")
        check('22 panel starts closed',
              not panel_open() and pg.get_attribute('#nPanel', 'aria-hidden') == 'true'
              and pg.get_attribute('#bellBtn', 'aria-expanded') == 'false')

        print('\n-- browser: open / close --')
        pg.click('#bellBtn')
        pg.wait_for_selector('.nItem', timeout=15000)
        check('23 panel opens on bell click', panel_open()
              and pg.get_attribute('#nPanel', 'aria-hidden') == 'false'
              and pg.get_attribute('#bellBtn', 'aria-expanded') == 'true')
        n_items = pg.locator('.nItem').count()
        check('24 panel paginates instead of dumping every item',
              n_items == 40 and pg.is_visible('#nMore'), '%d items shown' % n_items)
        shown = pg.inner_text('#nShown')
        check('25 "showing x of y" reports real totals', str(total) in shown.replace(',', ''),
              shown)
        pg.click('#nClose')
        pg.wait_for_timeout(350)
        check('26 panel closes', not panel_open()
              and pg.get_attribute('#nPanel', 'aria-hidden') == 'true')

        print('\n-- browser: filters --')
        pg.click('#bellBtn')
        pg.wait_for_selector('.nItem')
        chips = pg.locator('.nChips .chip').count()
        check('27 one chip per populated type + All',
              chips == 1 + len([k for k, v in feed['counts'].items() if v]),
              '%d chips' % chips)
        pg.click('.chip[data-f="confirmed_loss"]')
        pg.wait_for_timeout(250)
        tags = pg.locator('.nItem .nTag').all_inner_texts()
        check('28 type filter shows only that type',
              tags and all(t.strip() == 'CONFIRMED LOSS' for t in tags))
        pg.click('.chip[data-f="recovery"]')
        pg.wait_for_timeout(250)
        tags = pg.locator('.nItem .nTag').all_inner_texts()
        check('29 switching filter re-renders', tags and all(t.strip() == 'RECOVERY' for t in tags))
        pg.click('.chip[data-f=""]')
        pg.wait_for_timeout(250)

        print('\n-- browser: read state --')
        first_unread = pg.locator('.nItem:not(.read)').count()
        pg.locator('.nItem').first.click()          # marks read + navigates + opens drawer
        pg.wait_for_timeout(600)
        pg.keyboard.press('Escape')                 # dismiss the ASIN drawer it opened
        pg.wait_for_timeout(300)
        pg.click('#bellBtn')
        pg.wait_for_selector('.nItem')
        check('30 mark-as-read drops the unread count',
              pg.inner_text('#bellCount') == str(total - 1),
              'badge now %s' % pg.inner_text('#bellCount'))
        check('31 read item is styled read',
              pg.locator('.nItem.read').count() >= 1 and first_unread > 0)
        pg.click('#nUnreadOnly')
        pg.wait_for_timeout(250)
        check('32 unread-only hides read items', pg.locator('.nItem.read').count() == 0)
        pg.click('#nUnreadOnly')
        pg.wait_for_timeout(200)
        pg.click('#nReadAll')
        pg.wait_for_timeout(400)
        check('33 mark all as read zeroes the badge',
              pg.get_attribute('#bellCount', 'class') == 'zero'
              and pg.inner_text('#bellCount') == '0')
        pg.click('#nUnreadOnly')                    # unread-only with nothing unread
        pg.wait_for_timeout(300)
        check('34 "no new alerts" wording when nothing is unread',
              'No new Buy Box alerts.' in pg.inner_text('#nList')
              or 'No notifications match this filter.' in pg.inner_text('#nList'),
              pg.inner_text('#nList')[:60])
        pg.click('#nUnreadOnly')
        pg.wait_for_timeout(200)
        pg.reload(wait_until='load')
        pg.wait_for_selector('#tb tr')
        check('35 read state persists across reload (localStorage)',
              pg.get_attribute('#bellCount', 'class') == 'zero',
              'badge class %r' % pg.get_attribute('#bellCount', 'class'))

        print('\n-- browser: click-through --')
        pg.evaluate("window.localStorage.removeItem('bbox_notif_read_v1')")
        pg.reload(wait_until='load')
        pg.wait_for_selector('#tb tr')
        pg.click('#bellBtn')
        pg.wait_for_selector('.nItem')
        pg.click('.chip[data-f="confirmed_loss"]')   # an ASIN-scoped type, never a system card
        pg.wait_for_timeout(300)
        target = pg.locator('.nItem').first
        asin = target.locator('.nTop b').inner_text()
        target.click()
        pg.wait_for_timeout(800)
        check('36 click navigates to the ASIN', pg.input_value('#q') == asin,
              'search box = %r, expected %r' % (pg.input_value('#q'), asin))
        check('37 detail drawer opens on the right row',
              pg.is_visible('#drw') and asin in pg.inner_text('#drw'))
        check('38 table is filtered to that ASIN',
              asin in pg.inner_text('#tb'))
        pg.keyboard.press('Escape')
        pg.wait_for_timeout(300)

        print('\n-- browser: empty-feed case --')
        # Rebuild the panel against an empty feed, the way a day with no events would
        # render it. This replaces the live feed in the page only - no file is touched.
        pg.evaluate("""() => { NOTE.length = 0; NF.counts = {}; nFilter=''; nRender(); }""")
        pg.wait_for_timeout(250)
        check('39 empty state reads "No new Buy Box alerts."',
              'No new Buy Box alerts.' in pg.inner_text('#nList'))
        check('40 badge hidden when the feed is empty',
              pg.get_attribute('#bellCount', 'class') == 'zero'
              and pg.inner_text('#bellCount') == '0')

        print('\n-- browser: regression on existing dashboard --')
        pg.reload(wait_until='load')
        pg.wait_for_selector('#tb tr')
        check('41 summary cards still populate',
              pg.inner_text('#cTot').replace(',', '') == str(feed_total_rows()),
              pg.inner_text('#cTot'))
        check('42 results table still renders 50 rows',
              pg.locator('#tb tr').count() == 50)
        pg.fill('#q', 'B072R5FSMB')
        pg.wait_for_timeout(400)
        check('43 existing search filter still works',
              pg.locator('#tb tr').count() >= 1 and 'B072R5FSMB' in pg.inner_text('#tb'))
        pg.fill('#q', '')
        pg.wait_for_timeout(300)
        pg.locator('#tb tr').first.click()
        pg.wait_for_timeout(400)
        check('44 existing row drawer still opens', pg.is_visible('#drw'))
        pg.keyboard.press('Escape')
        pg.wait_for_timeout(250)
        check('45 reasons panel still renders', 'Unknown' in pg.inner_text('#bars'))
        check('46 daily history still renders', 'Check date' in pg.inner_text('#hist'))

        print('\n-- browser: mobile --')
        pg.set_viewport_size({'width': 390, 'height': 844})
        pg.wait_for_timeout(300)
        check('47 bell visible at phone width', pg.is_visible('#bellBtn'))
        pg.click('#bellBtn')
        pg.wait_for_selector('.nItem')
        w = pg.evaluate("() => document.getElementById('nPanel').getBoundingClientRect().width")
        check('48 panel is full width on mobile', abs(w - 390) < 2, 'panel %.0fpx' % w)
        check('49 no horizontal page overflow',
              pg.evaluate("() => document.documentElement.scrollWidth <= window.innerWidth + 1"),
              pg.evaluate("() => document.documentElement.scrollWidth"))

        print('\n-- browser: embedded in an iframe (PH Dashboard case) --')
        pg.set_viewport_size({'width': 1400, 'height': 900})
        shell = ('<!doctype html><meta charset="utf-8"><title>host</title>'
                 '<body style="margin:0"><iframe id="f" src="%s" '
                 'style="width:100%%;height:900px;border:0"></iframe>' % url)
        host = os.path.join(os.path.dirname(html_path), '_iframe_host.html')
        open(host, 'w', encoding='utf-8').write(shell)
        p2 = b.new_page(viewport={'width': 1400, 'height': 900})
        ferrs = []
        p2.on('pageerror', lambda e: ferrs.append(str(e)))
        p2.goto('file:///' + host.replace('\\', '/'), wait_until='load')
        fr = p2.frame_locator('#f')
        fr.locator('#tb tr').first.wait_for(timeout=60000)
        check('50 dashboard renders inside an iframe', not ferrs, '; '.join(ferrs[:2]))
        fr.locator('#bellBtn').click()
        fr.locator('.nItem').first.wait_for(timeout=15000)
        check('51 bell + panel work inside an iframe',
              fr.locator('.nItem').count() > 0)
        check('52 storage fallback does not break the panel inside an iframe',
              fr.locator('#nFoot').inner_text().find('this browser only') >= 0)
        p2.close()
        os.remove(host)

        print('\n-- screenshots --')
        pg.set_viewport_size({'width': 1500, 'height': 950})
        pg.reload(wait_until='load')
        pg.wait_for_selector('#tb tr')
        s1 = os.path.join(ROOT, '06_EVIDENCE', 'v004_01_header_bell.png')
        pg.screenshot(path=s1, clip={'x': 0, 'y': 0, 'width': 1500, 'height': 430})
        pg.click('#bellBtn')
        pg.wait_for_selector('.nItem')
        # the panel slides in over .2s - capturing before it settles clips it
        pg.wait_for_timeout(700)
        s2 = os.path.join(ROOT, '06_EVIDENCE', 'v004_02_panel_open.png')
        pg.screenshot(path=s2)
        pg.click('.chip[data-f="confirmed_loss"]')
        pg.wait_for_timeout(500)
        s3 = os.path.join(ROOT, '06_EVIDENCE', 'v004_03_filter_confirmed.png')
        pg.screenshot(path=s3)
        pg.set_viewport_size({'width': 390, 'height': 844})
        pg.wait_for_timeout(700)
        s4 = os.path.join(ROOT, '06_EVIDENCE', 'v004_04_mobile_panel.png')
        pg.screenshot(path=s4)
        for s in (s1, s2, s3, s4):
            check('screenshot %s' % os.path.basename(s), os.path.exists(s))
        b.close()


def feed_total_rows():
    return len(load('dashboard_rows_v003'))


def main():
    html = sys.argv[1] if len(sys.argv) > 1 else newest_v004()
    print('testing: %s' % html)
    feed = static_tests(html)
    browser_tests(html, feed)

    n_pass = sum(1 for r in RESULTS if r['status'] == 'PASS')
    n_fail = len(RESULTS) - n_pass
    out = {'html': html, 'ran_at': datetime.datetime.now().astimezone().isoformat(timespec='seconds'),
           'passed': n_pass, 'failed': n_fail, 'results': RESULTS}
    with open(os.path.join(D, 'test_results_v004.json'), 'w', encoding='utf-8') as f:
        json.dump(out, f, indent=1)
    print('\n%d passed, %d failed' % (n_pass, n_fail))
    return 1 if n_fail else 0


if __name__ == '__main__':
    sys.exit(main())
