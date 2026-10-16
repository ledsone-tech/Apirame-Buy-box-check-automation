"""Read-only extraction from ledsone: Buy Box evidence + Amazon listing status.
Scope: PH Dashboard Amazon accounts (sub_source 6=DCVoltage, 8=LEDSone)
       and marketplaces UK=23, DE=10, FR=9, IT=14.
"""
import os, json, decimal, datetime, psycopg
from zoneinfo import ZoneInfo

# Execution timestamps are Asia/Colombo, stated rather than inherited. The build machine
# happens to be set to Sri Lanka Standard Time, so datetime.now() gave the right answer
# by accident; naming the zone keeps it right if the machine is ever re-regioned, and
# matches the approved 08:00 Asia/Colombo schedule in automation/config.local.json.
COLOMBO = ZoneInfo('Asia/Colombo')

OUT = r'C:\Users\LED 222\Buy_Box_Check_Automation_Tharsi\04_DATA'
MP = {23: 'UK', 10: 'DE', 9: 'FR', 14: 'IT'}
SITE = {'UK': 'UK', 'Germany': 'DE', 'France': 'FR', 'Italy': 'IT'}
WINDOW_DAYS = 7          # ASSUMPTION - documented in mapping file, pending approval

def jdefault(o):
    if isinstance(o, decimal.Decimal): return float(o)
    if isinstance(o, (datetime.date, datetime.datetime)): return o.isoformat()
    raise TypeError(type(o))

with psycopg.connect(os.environ['WLP_SOURCE_DB_URL'], connect_timeout=30) as conn, conn.cursor() as cur:
    cur.execute("SET TRANSACTION READ ONLY")

    cur.execute("""SELECT max(date) FROM business_reports.amz_sales_and_traffic_by_asin
                   WHERE sub_source IN (6,8) AND market_place IN (23,10,9,14)""")
    max_date = cur.fetchone()[0]
    print('max report date:', max_date)

    # --- latest COMPLETE report date -----------------------------------------
    # The newest date in the warehouse is often a partial import. On 2026-10-13 it
    # held 336 in-scope rows, every one at buy_box_percentage = 0, against a normal
    # ~5,000 rows with ~4,500 at 100%. Anchoring the window on max(date) therefore
    # takes those zeros as each ASIN's latest reading and reports a mass Buy Box
    # loss that did not happen.
    #
    # A date counts as complete when its in-scope row count is at least
    # COMPLETE_FRACTION of the median of the surrounding days. The median is used
    # rather than the maximum so one unusually large day cannot disqualify normal
    # ones, and a fraction rather than an absolute floor so the test survives the
    # estate growing or shrinking.
    COMPLETE_FRACTION = 0.6
    CENSUS_DAYS = 21
    cur.execute("""
      SELECT date, count(*) AS rows_in_scope,
             count(*) FILTER (WHERE buy_box_percentage = 100) AS won,
             count(*) FILTER (WHERE buy_box_percentage = 0)   AS lost
      FROM business_reports.amz_sales_and_traffic_by_asin
      WHERE sub_source IN (6,8) AND market_place IN (23,10,9,14)
        AND date > %s::date - %s
      GROUP BY date ORDER BY date DESC
    """, (max_date, CENSUS_DAYS))
    census = [{'date': r[0], 'rows': r[1], 'won': r[2], 'lost': r[3]}
              for r in cur.fetchall()]

    counts = sorted(c['rows'] for c in census)
    median = counts[len(counts) // 2] if counts else 0
    threshold = int(median * COMPLETE_FRACTION)
    latest_complete = None
    for c in census:                       # census is newest-first
        c['complete'] = c['rows'] >= threshold
        if c['complete'] and latest_complete is None:
            latest_complete = c['date']
    if latest_complete is None:
        raise SystemExit('REFUSING: no complete report date in the last %d days '
                         '(median %d rows, threshold %d). The source feed is broken; '
                         'publishing this would invent Buy Box losses.'
                         % (CENSUS_DAYS, median, threshold))

    skipped = [str(c['date']) for c in census if not c['complete'] and c['date'] > latest_complete]
    print('median in-scope rows/day: %d, completeness threshold: %d' % (median, threshold))
    print('latest COMPLETE report date:', latest_complete,
          ('(skipped partial: %s)' % ', '.join(skipped)) if skipped else '')

    # --- feed freshness: did the loader deliver what it owed us? -------------
    # Wall-clock age alone is a poor trigger. The loader writes each date in TWO passes
    # - a ~300-row partial on D+1, then the ~5,000-row bulk on D+2 - so a healthy feed's
    # newest write is already ~24h old just before the next run starts. A 24h test would
    # flap every morning, and it would also have MISSED the real incident: on 2026-10-16
    # the run did not execute, yet the newest write was only ~27h old, under any 24h or
    # 36h bar. What a missed run actually breaks is COVERAGE - by build time we are owed
    # yesterday's partial and the day-before's complete load. That is the primary test
    # here; write-age is kept as a second trigger so a total outage is still caught if
    # the two-pass timing ever changes.
    EXPECTED_LAG_DAYS = int(os.environ.get('BBOX_EXPECTED_LAG_DAYS') or 2)
    FEED_AGE_ALERT_HOURS = float(os.environ.get('BBOX_FEED_AGE_ALERT_HOURS') or 36)

    # created_at is a NAIVE timestamp holding UTC. Established, not assumed: in-scope
    # loads cluster at 04:07-06:57 here, while the same loads appear at 09:37-12:40 in
    # the order_management_copy mirror whose created_at is local - a clean +05:30 - and
    # converting this table's max to Asia/Colombo gives 12:03:31, matching the mirror to
    # the second. Note also that the DB session TimeZone is Europe/Berlin, so a bare
    # now() would be wrong by an hour or two; every comparison here is anchored to UTC.
    cur.execute("""
      SELECT max(created_at),                                      -- naive UTC
             (max(created_at) AT TIME ZONE 'UTC'
                              AT TIME ZONE 'Asia/Colombo'),        -- same instant, local
             extract(epoch FROM (now() AT TIME ZONE 'UTC') - max(created_at)) / 3600.0
      FROM business_reports.amz_sales_and_traffic_by_asin
      WHERE sub_source IN (6,8) AND market_place IN (23,10,9,14)
    """)
    last_write_utc, last_write_colombo, age_hours = cur.fetchone()
    age_hours = round(float(age_hours), 1) if age_hours is not None else None

    today = datetime.datetime.now(COLOMBO).date()
    yesterday = today - datetime.timedelta(days=1)
    lag_days = (today - latest_complete).days
    feed_reasons = []
    if lag_days > EXPECTED_LAG_DAYS:
        feed_reasons.append(
            'latest COMPLETE source date is %s - %d days behind %s, expected at most %d'
            % (latest_complete, lag_days, today, EXPECTED_LAG_DAYS))
    if yesterday not in {c['date'] for c in census}:
        feed_reasons.append(
            'no rows at all for %s - the D+1 pass for yesterday did not run' % yesterday)
    if age_hours is not None and age_hours > FEED_AGE_ALERT_HOURS:
        feed_reasons.append('newest row was written %.1f hours ago (over %gh)'
                            % (age_hours, FEED_AGE_ALERT_HOURS))

    feed_alert = bool(feed_reasons)
    if feed_alert:
        print('*** FEED ALERT - the source loader is behind ***')
        for r in feed_reasons:
            print('      - ' + r)
        print('      The dashboard still publishes, anchored on the latest COMPLETE '
              'date, so no Buy Box loss is invented. Fix the loader that writes '
              'business_reports.amz_sales_and_traffic_by_asin.')
    else:
        print('feed freshness OK: complete through %s (%d days behind), newest write %sh ago'
              % (latest_complete, lag_days, age_hours))

    # Everything downstream reads from the latest complete day, never from max(date).
    max_date = latest_complete

    # --- Buy Box evidence: latest report row per ASIN x account x marketplace ---
    cur.execute("""
      SELECT DISTINCT ON (child_asin, sub_source, market_place)
             child_asin, sub_source, market_place, date,
             buy_box_percentage, sessions, page_views, units_ordered
      FROM business_reports.amz_sales_and_traffic_by_asin
      WHERE sub_source IN (6,8) AND market_place IN (23,10,9,14)
        AND date > %s::date - %s AND date <= %s::date
      ORDER BY child_asin, sub_source, market_place, date DESC
    """, (max_date, WINDOW_DAYS, max_date))
    bb = [{'asin': r[0], 'sub_source': r[1], 'marketplace': MP[r[2]], 'report_date': r[3],
           'buy_box_pct': r[4], 'sessions': r[5], 'page_views': r[6], 'units_ordered': r[7]}
          for r in cur.fetchall()]
    print('buy box rows:', len(bb))

    # --- Listing status: all our offers per ASIN x account x marketplace ---
    cur.execute("""
      SELECT asin, sub_source, site,
             array_agg(DISTINCT coalesce(status,'(null)')) AS statuses,
             sum(quantity) AS total_qty,
             array_agg(DISTINCT coalesce(fulfilment,'(null)')) AS fulfilments,
             count(*) AS offer_rows,
             count(*) FILTER (WHERE wrong_sku = 1) AS wrong_sku_rows,
             max(updated_at) AS last_upd
      FROM listings.amazon_listings
      WHERE sub_source IN (6,8) AND site IN ('UK','Germany','France','Italy')
      GROUP BY 1,2,3
    """)
    ls = [{'asin': r[0], 'sub_source': r[1], 'marketplace': SITE[r[2]], 'statuses': r[3],
           'total_qty': r[4], 'fulfilments': r[5], 'offer_rows': r[6],
           'wrong_sku_rows': r[7], 'last_upd': r[8]} for r in cur.fetchall()]
    print('listing groups:', len(ls))

    # --- Featured-offer price comparison (FBA Excess Inventory report) ---
    # NOTE: this report only covers ASINs flagged as excess FBA stock, so coverage of the
    # PH universe is low (~4%). Used as EVIDENCE only, never as a classified reason.
    cur.execute("""
      SELECT DISTINCT ON (asin, sub_source, market_place)
             asin, sub_source, market_place, snapshot_date, your_price, featuredoffer_price
      FROM amazon_fba.excess_inventory_data
      WHERE sub_source IN (6,8) AND market_place IN ('23','10','9','14')
        AND your_price IS NOT NULL AND featuredoffer_price IS NOT NULL
      ORDER BY asin, sub_source, market_place, snapshot_date DESC
    """)
    px = [{'asin': r[0], 'sub_source': r[1], 'marketplace': MP[int(r[2])],
           'price_date': r[3], 'your_price': r[4], 'featured_price': r[5]}
          for r in cur.fetchall()]
    print('featured-offer price rows:', len(px))

meta = {'max_report_date': max_date,            # == latest COMPLETE date; see above
        'source_max_date_raw': census[0]['date'] if census else None,
        'source_latest_complete_date': latest_complete,
        'completeness_threshold_rows': threshold,
        'median_rows_per_day': median,
        'skipped_incomplete_dates': skipped,
        'feed_alert': feed_alert,
        'feed_alert_reasons': feed_reasons,
        # Warehouse INGESTION timestamp - when the row was written here, not what day
        # it describes. Both spellings are kept so nothing has to re-derive the offset.
        'source_last_write_utc': last_write_utc,
        'source_last_write_colombo': last_write_colombo,
        'feed_age_hours': age_hours,
        'feed_lag_days': lag_days,
        'expected_lag_days': EXPECTED_LAG_DAYS,
        'feed_age_alert_hours': FEED_AGE_ALERT_HOURS,
        'census': census,
        'window_days': WINDOW_DAYS,
        # AUTOMATION EXECUTION timestamp - when this extract ran, Asia/Colombo.
        'extracted_at': datetime.datetime.now(COLOMBO).isoformat(timespec='seconds'),
        'execution_timezone': 'Asia/Colombo'}
for name, obj in (('bb_evidence', bb), ('listing_status', ls), ('price_evidence', px), ('extract_meta', meta)):
    with open(os.path.join(OUT, name + '.json'), 'w', encoding='utf-8') as f:
        json.dump(obj, f, default=jdefault)
    print('wrote', name)
