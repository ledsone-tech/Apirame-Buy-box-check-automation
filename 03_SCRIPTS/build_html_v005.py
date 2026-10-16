"""Generate the standalone Buy Box Monitor dashboard.

Layout follows the sample screen in Section 6 of Buy_Box_Automation_Tharsi (1).docx
(extracted to 02_REFERENCE/sample_dashboard.png): dark navy header, filter row with an
orange Run Check button, four accent-bar summary cards, results table with green/red
status pills, and a right-hand "Top Reasons - No Buy Box" bar panel with Export to Excel.

v004 added the in-dashboard notification system. v005 simplifies it to the one thing
the requirement asks for: "Send an alert when a high-priority ASIN loses the Buy Box."
The bell and panel therefore carry High-Priority Buy Box Loss alerts and nothing else -
no type filters, no possible/historical/recovery counts, no stale-data or publication
cards, no alert summary strip. Those categories are still derived by
03_SCRIPTS/build_notifications.py into 04_DATA/notification_diagnostics.json for the
operator; they are not alerts and never reach the bell.

Source freshness and run evidence are unchanged elsewhere on the page (the amber
"Historical data" banner, each row's Last Checked date, and the footer).

The feed itself is derived by 03_SCRIPTS/build_notifications.py - this script only
renders it. There is no external delivery channel and none is required: the dashboard
IS the approved notification surface.

Read/unread lives in the viewer's own browser (localStorage), so it does not sync
between people or devices, and the panel says so.

Regenerate with this script - never hand-edit the HTML.
"""
import json, os, datetime

D = r'C:\Users\LED 222\Buy_Box_Check_Automation_Tharsi\04_DATA'
OUT = r'C:\Users\LED 222\Buy_Box_Check_Automation_Tharsi\05_OUTPUT\2026-10-15_tharsi_buy_box_monitor_v005.html'
# The daily automation sets $BBOX_HTML_OUT so each run writes its own dated file and
# never overwrites a previous day's dashboard.
OUT = os.environ.get('BBOX_HTML_OUT') or OUT

load = lambda n: json.load(open(os.path.join(D, n + '.json'), encoding='utf-8'))
rows, summary, hist = load('dashboard_rows_v003'), load('summary_v003'), load('bb_history_daily')
notif = load('notifications')

# ---- v002: recompute the price-evidence counters from the CORRECTED rows ----
summary = dict(summary)
summary['version'] = 'v005'
summary['px_available'] = sum(1 for r in rows if r.get('px_status') == 'available')
summary['px_unavailable'] = sum(1 for r in rows if r.get('px_status') == 'unavailable')
summary['with_featured_price'] = summary['px_available']
summary['no_with_featured_price'] = sum(
    1 for r in rows if r['status'] == 'NO' and r.get('px_status') == 'available')
summary['no_priced_above'] = sum(
    1 for r in rows if r['status'] == 'NO'
    and 'Our price is above the featured offer' in (r.get('signals') or []))
summary['not_determined'] = sum(
    1 for r in rows if r['status'] == 'NO'
    and r.get('possible_reason') == ['Not Determined'])
summary['built_at'] = __import__('datetime').datetime.now().isoformat(timespec='seconds')

# ---- intern repeated strings so the embedded payload stays small ----
class Pool:
    def __init__(self): self.v, self.i = [], {}
    def __call__(self, s):
        if s is None: s = ''
        if s not in self.i:
            self.i[s] = len(self.v); self.v.append(s)
        return self.i[s]

acct, mkt, cat, stat, lst, dt, sig, chg, phn = (Pool() for _ in range(9))
pxr, pos, conf = Pool(), Pool(), Pool()   # v002: price reason, possible reason, confidence

data = []
for r in rows:
    data.append([
        r['asin'], r['sku'] or '', acct(r['account']), mkt(r['marketplace']),
        cat(r['category']), stat(r['status']), r['stock'],
        lst(r['listing_status']), dt(r['last_checked']),
        r['bb_pct'], [sig(s) for s in r['signals']],
        r['uk_stock'], r['fbm_stock'], r['price'], r['mapped_sku'] or '',
        phn(r['ph_name'] or ''), r['prev_pct'], chg(r['change']), r['currency'] or '',
        r['featured_price'], r['px_compared_price'], dt(r['px_date']),
        # --- v002 additions ---
        r.get('px_status') or '', pxr(r.get('px_reason') or ''),
        r.get('px_sku') or '',
        [pos(p) for p in (r.get('possible_reason') or [])],
        conf(r.get('reason_confidence') or ''),
        r.get('official_reason') or 'Unknown',
    ])

# daily trend aggregated across accounts + marketplaces
trend = {}
for h in hist:
    t = trend.setdefault(h['date'], {'won': 0, 'lost': 0, 'partial': 0, 'total': 0})
    for k in ('won', 'lost', 'partial', 'total'):
        t[k] += h[k]
trend = [dict(date=d, **v) for d, v in sorted(trend.items())]

payload = {
    'rows': data,
    'pools': {'acct': acct.v, 'mkt': mkt.v, 'cat': cat.v, 'stat': stat.v,
              'lst': lst.v, 'dt': dt.v, 'sig': sig.v, 'chg': chg.v, 'phn': phn.v,
              'pxr': pxr.v, 'pos': pos.v, 'conf': conf.v},
    'summary': summary,
    'trend': trend,
    'notif': notif,
}

TPL = r'''<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Buy Box Monitor</title>
<style>
  :root{
    --navy:#1c2b45; --bg:#f3f5f9; --card:#ffffff; --line:#dfe4ec;
    --ink:#1f2937; --muted:#6b7280;
    --green:#27a35a; --red:#d9453d; --amber:#e0a800; --grey:#8a94a6; --orange:#f0952a;
    --purple:#7b52ab; --blue:#3a7cc4;
  }
  *{box-sizing:border-box}
  body{margin:0;background:var(--bg);color:var(--ink);
       font:14px/1.45 -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,Helvetica,Arial,sans-serif}

  /* header */
  header{background:var(--navy);color:#fff;padding:18px 24px;
         display:flex;justify-content:space-between;align-items:center;gap:16px;flex-wrap:wrap}
  header h1{margin:0;font-size:21px;font-weight:700;letter-spacing:.2px}
  header h1 span{font-weight:400;opacity:.55;margin:0 8px}
  .refreshed{font-size:13px;opacity:.85}
  /* Three stamps that used to be one ambiguous "Last verified check". They answer
     three different questions and must never be read as one: which day the Amazon
     numbers describe, when the warehouse last received data, and when this build ran. */
  .stamps{display:flex;gap:22px;flex-wrap:wrap;font-size:12px;line-height:1.35}
  .stamps>div{display:flex;flex-direction:column}
  .stamps span{opacity:.7;font-size:11px;text-transform:uppercase;letter-spacing:.4px}
  .stamps b{font-size:13px;font-weight:600}
  .stamps .late b{color:#ffd0cc}

  /* ---------- notification bell + panel (v004) ---------- */
  .hdrRight{display:flex;align-items:center;gap:18px;flex-wrap:wrap}
  #bellBtn{position:relative;background:rgba(255,255,255,.1);border:1px solid rgba(255,255,255,.22);
           color:#fff;border-radius:8px;width:44px;height:40px;cursor:pointer;flex:0 0 auto;
           display:flex;align-items:center;justify-content:center;padding:0}
  #bellBtn:hover{background:rgba(255,255,255,.18)}
  #bellBtn:focus-visible{outline:2px solid #ffd9a0;outline-offset:2px}
  #bellBtn svg{width:19px;height:19px;fill:none;stroke:#fff;stroke-width:1.9;
               stroke-linecap:round;stroke-linejoin:round}
  #bellCount{position:absolute;top:-7px;right:-7px;min-width:19px;height:19px;padding:0 5px;
             border-radius:10px;background:var(--red);color:#fff;font-size:11px;font-weight:700;
             line-height:19px;text-align:center;box-shadow:0 0 0 2px var(--navy)}
  #bellCount.zero{display:none}

  .nOvl{position:fixed;inset:0;background:rgba(17,24,39,.42);opacity:0;pointer-events:none;
        transition:opacity .18s;z-index:60}
  .nOvl.on{opacity:1;pointer-events:auto}
  .nPanel{position:fixed;top:0;right:0;height:100%;width:min(460px,100%);background:var(--card);
          box-shadow:-10px 0 34px rgba(17,24,39,.22);transform:translateX(102%);
          transition:transform .2s ease;z-index:61;display:flex;flex-direction:column}
  .nPanel.on{transform:translateX(0)}
  .nHead{padding:16px 18px 12px;border-bottom:1px solid var(--line);flex:0 0 auto}
  .nHead h3{margin:0 0 2px;font-size:17px;display:flex;align-items:center;gap:10px}
  .nHead .x{margin-left:auto;background:none;border:0;font-size:26px;line-height:1;
            color:var(--muted);cursor:pointer;padding:0 2px}
  .nBasis{font-size:12px;color:var(--muted);margin:6px 0 0}
  .nTools{display:flex;gap:14px;align-items:center;padding:9px 18px;border-bottom:1px solid var(--line);
          font-size:12px;flex:0 0 auto}
  .nTools button{background:none;border:0;color:var(--blue);cursor:pointer;font-size:12px;padding:0}
  .nTools button:hover{text-decoration:underline}
  .nTools button:disabled{color:var(--muted);cursor:default;text-decoration:none}
  .nTools .sp{margin-left:auto;color:var(--muted)}
  .nList{overflow-y:auto;flex:1 1 auto;-webkit-overflow-scrolling:touch}
  .nItem{display:block;width:100%;text-align:left;background:#fff;border:0;
         border-bottom:1px solid var(--line);border-left:4px solid var(--red);
         padding:12px 18px 13px;cursor:pointer;font:inherit;color:inherit}
  .nItem:hover{background:#f7f9fc}
  .nItem:focus-visible{outline:2px solid #c3d4ec;outline-offset:-2px}
  .nItem.read{background:#fbfcfe}
  .nItem.read .nTop b{font-weight:600;color:var(--muted)}
  .nTop{display:flex;align-items:center;gap:8px;margin-bottom:3px}
  .nTop b{font-size:13px}
  .nTag{font-size:10.5px;font-weight:700;letter-spacing:.3px;text-transform:uppercase;
        border-radius:4px;padding:2px 6px;white-space:nowrap}
  .nTag.red{background:#fdecea;color:#a32a24}
  .nPri{font-size:10.5px;font-weight:700;letter-spacing:.3px;text-transform:uppercase;
        border-radius:4px;padding:2px 6px;background:#efe6f7;color:#59397d;white-space:nowrap}
  .nDot{width:8px;height:8px;border-radius:50%;background:var(--blue);flex:0 0 auto;margin-left:auto}
  .nItem.read .nDot{visibility:hidden}
  .nBody{font-size:12.5px;color:#374151;line-height:1.55}
  .nBody .t{color:var(--muted)}
  .nBody .arrow{font-weight:700}
  .nMeta{font-size:11.5px;color:var(--muted);margin-top:5px;
         display:flex;gap:10px;align-items:center;flex-wrap:wrap}
  .nMark{background:none;border:0;color:var(--blue);cursor:pointer;font:inherit;
         font-size:11.5px;padding:0;margin-left:auto}
  .nMark:hover{text-decoration:underline}
  .nMark[hidden]{display:none}
  .nEmpty{padding:34px 20px;text-align:center;color:var(--muted);font-size:13.5px}
  .nNote{margin:10px auto 0;max-width:330px;background:#f4f6fa;border:1px solid var(--line);
         border-radius:6px;padding:10px 12px;font-size:12px;color:var(--muted);line-height:1.5}
  /* state summary: losses and data problems side by side but never added together */
  .nStats{display:flex;gap:6px;flex-wrap:wrap;padding:11px 18px;
          border-bottom:1px solid var(--line);background:#fbfcfe}
  .nStat{font-size:11.5px;color:var(--muted);background:#fff;border:1px solid var(--line);
         border-radius:999px;padding:3px 10px;white-space:nowrap}
  .nStat b{font-weight:700;color:var(--ink)}
  .nStat.red b{color:var(--red)} .nStat.amber b{color:#8a6d00}
  .nStat.green b{color:var(--green)} .nStat.grey b{color:var(--muted)}
  .nSect{padding:12px 18px 6px;font-size:11.5px;text-transform:uppercase;
         letter-spacing:.4px;color:var(--muted);border-top:1px solid var(--line)}
  .nItem.sSTALE{border-left-color:var(--amber)}
  .nItem.sRECOVERED{border-left-color:var(--green)}
  .nFoot{padding:11px 18px;border-top:1px solid var(--line);font-size:11.5px;color:var(--muted);
         flex:0 0 auto}
  .nMore{display:block;width:100%;background:#f3f5f9;border:0;border-top:1px solid var(--line);
         padding:11px;font:inherit;font-size:12.5px;color:var(--blue);cursor:pointer}

  @media (max-width:700px){
    .nPanel{width:100%}
    .nHead,.nTools,.nItem,.nFoot{padding-left:14px;padding-right:14px}
  }

  .wrap{padding:20px 24px 40px;max-width:1800px;margin:0 auto}

  /* filter row */
  .filters{display:flex;gap:14px;flex-wrap:wrap;margin-bottom:20px}
  .filters input,.filters select{
    flex:1 1 190px;min-width:150px;background:#fff;border:1px solid var(--line);
    border-radius:6px;padding:12px 14px;font-size:14px;color:var(--ink)}
  .filters input::placeholder{color:#9aa3b2}
  .filters input:focus,.filters select:focus{outline:2px solid #c3d4ec;outline-offset:-1px}
  #runCheck{flex:0 0 auto;background:var(--orange);color:#fff;border:0;border-radius:6px;
            padding:12px 30px;font-size:15px;font-weight:700;cursor:pointer}
  #runCheck:disabled{opacity:.6;cursor:progress}
  /* Run Check status: one line under the filter row, never a modal */
  .rcStatus{flex:1 1 100%;margin:-6px 0 2px;padding:10px 14px;border-radius:6px;
            font-size:13.5px;border:1px solid var(--line);background:#fff;
            display:flex;gap:10px;align-items:baseline;flex-wrap:wrap}
  .rcStatus .d{color:var(--muted);font-size:12.5px}
  .rcStatus.wait{background:#eef3fb;border-color:#c3d4ec;color:#24456f}
  .rcStatus.ok{background:#e7f6ed;border-color:#b6e0c6;color:#1b6e3d}
  .rcStatus.warn{background:#fff8e6;border-color:#f0dca0;color:#6b5300}
  .rcStatus.err{background:#fdecea;border-color:#f0b6b2;color:#8d2f2a}
  #runCheck:hover{filter:brightness(.95)}

  /* summary cards */
  .cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(230px,1fr));gap:18px;margin-bottom:20px}
  .card{background:var(--card);border:1px solid var(--line);border-radius:6px;
        padding:18px 20px 20px 22px;position:relative;overflow:hidden}
  .card::before{content:"";position:absolute;left:0;top:0;bottom:0;width:7px;background:var(--navy)}
  .card.g::before{background:var(--green)} .card.r::before{background:var(--red)}
  .card.a::before{background:var(--amber)} .card.n::before{background:var(--grey)}
  .banner{background:#fff;border:1px solid var(--line);border-left:5px solid var(--green);
          border-radius:6px;padding:12px 18px;margin-bottom:14px;font-size:13px}
  .banner.warn{border-left-color:var(--amber);background:#fffdf5}
  /* Feed alert: the source loader is behind. Red, because unlike the permanent
     "historical data" banner this is a fault that needs somebody to act. */
  .banner.alert{border-left-color:var(--red);background:#fdf2f1}
  .banner.alert ul{margin:6px 0 0;padding-left:20px}
  .banner.alert li{margin:2px 0}
  .card .lbl{color:var(--muted);font-size:14px;margin-bottom:12px}
  .card .val{font-size:30px;font-weight:700;letter-spacing:-.5px}
  .card.g .val{color:var(--green)} .card.r .val{color:var(--red)}
  .card.a .val{color:var(--amber)} .card.n .val{color:var(--grey)}
  .card .val small{font-size:19px;font-weight:700;margin-left:4px}

  /* notice */
  .notice{background:#fff;border:1px solid var(--line);border-left:5px solid var(--grey);
          border-radius:6px;padding:14px 18px;margin-bottom:20px;font-size:13.5px;color:#374151}
  .notice b{color:var(--ink)}

  /* main split: table left, chart right (as per sample screen) */
  .main{display:grid;grid-template-columns:minmax(0,1fr) 380px;gap:20px;align-items:start}
  .panel{background:var(--card);border:1px solid var(--line);border-radius:6px;overflow:hidden}
  .panel h2{margin:0;padding:18px 20px 14px;font-size:16px;font-weight:700}

  /* table */
  .tscroll{overflow-x:auto}
  table{border-collapse:collapse;width:100%;font-size:13.5px}
  thead th{background:#e8edf5;text-align:left;padding:14px 14px;font-weight:700;
           white-space:nowrap;cursor:pointer;user-select:none;border-bottom:1px solid var(--line)}
  thead th:hover{background:#dde5f0}
  thead th .ar{opacity:.45;font-size:11px;margin-left:4px}
  tbody td{padding:13px 14px;border-bottom:1px solid #eef1f6;vertical-align:middle}
  tbody tr{cursor:pointer}
  tbody tr:hover{background:#f7f9fc}
  .asin{font-family:ui-monospace,Menlo,Consolas,monospace;font-weight:600}
  .na{color:#aeb6c2}
  .num{text-align:right;font-variant-numeric:tabular-nums}

  .pill{display:inline-block;min-width:54px;text-align:center;padding:7px 16px;border-radius:999px;
        color:#fff;font-weight:700;font-size:12.5px;white-space:nowrap}
  .pill.yes{background:var(--green)} .pill.no{background:var(--red)} .pill.nv{background:var(--grey)}
  .rsn-unknown{color:var(--amber);font-weight:600}

  .tfoot{display:flex;justify-content:space-between;align-items:center;gap:14px;
         padding:14px 20px;flex-wrap:wrap;border-top:1px solid var(--line)}
  .hint{color:var(--muted);font-style:italic;font-size:13px}
  .pager{display:flex;gap:8px;align-items:center}
  .pager button{background:#fff;border:1px solid var(--line);border-radius:5px;
                padding:7px 13px;cursor:pointer;font-size:13px}
  .pager button:disabled{opacity:.4;cursor:default}

  /* reasons chart */
  .bars{padding:4px 20px 18px}
  .bar{margin-bottom:14px}
  .bar .t{display:flex;justify-content:space-between;font-size:13px;margin-bottom:5px}
  .bar .track{background:#eef1f6;border-radius:3px;overflow:hidden}
  .bar .fill{height:19px;border-radius:3px}
  .exp{border-top:1px solid var(--line);padding:16px 20px}
  .exp button{background:none;border:0;padding:0;font-size:14px;font-weight:700;
              color:var(--ink);cursor:pointer}
  .exp button:hover{color:var(--orange)}
  .exp .sub{color:var(--muted);font-size:12px;margin-top:6px}

  .sect{padding:4px 20px 20px;font-size:13px}
  .sect table{font-size:12.5px}
  .sect thead th{background:#f4f6fa;padding:9px 10px;cursor:default}
  .sect tbody td{padding:9px 10px}

  /* detail drawer */
  .ovl{position:fixed;inset:0;background:rgba(17,24,39,.5);display:none;z-index:50}
  .ovl.on{display:block}
  .drw{position:fixed;top:0;right:0;bottom:0;width:min(460px,100%);background:#fff;
       box-shadow:-4px 0 20px rgba(0,0,0,.2);padding:24px;overflow:auto;z-index:51;display:none}
  .drw.on{display:block}
  .drw h3{margin:0 0 4px;font-size:18px}
  .drw .cls{position:absolute;top:16px;right:20px;border:0;background:none;font-size:26px;
            cursor:pointer;color:var(--muted);line-height:1}
  .kv{display:grid;grid-template-columns:140px 1fr;gap:9px 12px;margin-top:18px}
  .kv dt{color:var(--muted)} .kv dd{margin:0;font-weight:600;word-break:break-word}
  .evid{margin-top:20px;background:#f7f9fc;border:1px solid var(--line);border-radius:6px;padding:14px}
  .evid h4{margin:0 0 8px;font-size:13px;text-transform:uppercase;letter-spacing:.4px;color:var(--muted)}
  .evid ul{margin:8px 0 0;padding-left:18px} .evid li{margin-bottom:4px}
  .warnbox{margin-top:14px;background:#fff8e6;border:1px solid #f0dca0;border-radius:6px;
           padding:12px;font-size:12.5px;color:#6b5300}
  .lnk{display:inline-block;margin-top:16px;color:var(--blue);font-weight:600}

  .empty{padding:50px 20px;text-align:center;color:var(--muted)}
  footer{margin-top:22px;color:var(--muted);font-size:12.5px;line-height:1.7}

  @media (max-width:1100px){ .main{grid-template-columns:1fr} }
  @media (max-width:640px){
    .wrap{padding:16px 14px 30px} header{padding:16px 14px}
    .filters input,.filters select,#runCheck{flex:1 1 100%}
  }
</style>
</head>
<body>

<header>
  <h1>PH Dashboard <span>|</span> Buy Box Monitor</h1>
  <div class="hdrRight">
    <div class="stamps">
      <div id="sReport" title="The day Amazon's Buy Box numbers describe. Source column: business_reports.amz_sales_and_traffic_by_asin.date - the newest date whose load passed the completeness test.">
        <span>Latest Complete Buy Box Report</span><b id="hdrReport"></b></div>
      <div id="sFeed" title="When the newest in-scope row was written into the warehouse. Source column: max(business_reports.amz_sales_and_traffic_by_asin.created_at), stored in UTC, shown in Asia/Colombo. This is ingestion time, NOT the day the data describes.">
        <span>Last Warehouse Data Update</span><b id="hdrFeed"></b></div>
      <div id="sRun" title="When this dashboard was actually built by the automation (Asia/Colombo).">
        <span>Last Automation Check</span><b id="hdrRun"></b></div>
    </div>
    <button id="bellBtn" aria-label="High-priority Buy Box loss alerts" aria-expanded="false"
            aria-controls="nPanel" title="High-priority Buy Box loss alerts">
      <svg viewBox="0 0 24 24" aria-hidden="true">
        <path d="M18 8A6 6 0 1 0 6 8c0 7-3 9-3 9h18s-3-2-3-9"></path>
        <path d="M13.7 21a2 2 0 0 1-3.4 0"></path>
      </svg>
      <span id="bellCount" class="zero" aria-hidden="true">0</span>
    </button>
  </div>
</header>

<div class="wrap">

  <div class="filters">
    <input id="q" type="search" placeholder="Search ASIN / SKU...">
    <select id="fMkt"></select>
    <select id="fCat"></select>
    <select id="fStat"></select>
    <select id="fAcct"></select>
    <button id="runCheck">Run Check</button>
  </div>

  <div class="cards">
    <div class="card"><div class="lbl">Total ASINs</div><div class="val" id="cTot">0</div></div>
    <div class="card g"><div class="lbl">Buy Box Won</div><div class="val" id="cYes">0</div></div>
    <div class="card r"><div class="lbl">Buy Box Lost</div><div class="val" id="cNo">0</div></div>
    <div class="card a"><div class="lbl">Reason Unknown</div><div class="val" id="cUnk">0</div></div>
    <div class="card n"><div class="lbl">Not Verified</div><div class="val" id="cNv">0</div></div>
  </div>

  <div class="banner alert" id="bFeed" style="display:none"></div>
  <div class="banner warn" id="bStale"></div>
  <div class="notice" id="notice"></div>

  <div class="main">

    <div class="panel">
      <div class="tscroll">
        <table>
          <thead><tr id="hdr"></tr></thead>
          <tbody id="tb"></tbody>
        </table>
      </div>
      <div class="empty" id="empty" style="display:none">No records match the current filters.</div>
      <div class="tfoot">
        <span class="hint">Click any row &rarr; opens ASIN detail with full check evidence</span>
        <div class="pager">
          <span id="pinfo"></span>
          <button id="prev">Prev</button>
          <button id="next">Next</button>
        </div>
      </div>
    </div>

    <div>
      <div class="panel">
        <h2>Top Reasons &ndash; No Buy Box</h2>
        <div class="bars" id="bars"></div>
        <div class="exp">
          <button id="exp">[ Export to Excel ]</button>
          <div class="sub">Exports the <b id="expN">0</b> currently filtered rows as CSV (UTF-8, opens in Excel).</div>
        </div>
      </div>

      <div class="panel" style="margin-top:20px">
        <h2>Daily History</h2>
        <div class="sect" id="hist"></div>
      </div>
    </div>

  </div>

  <footer id="foot"></footer>
</div>

<div class="ovl" id="ovl"></div>
<aside class="drw" id="drw" aria-label="ASIN detail"></aside>

<div class="nOvl" id="nOvl"></div>
<aside class="nPanel" id="nPanel" aria-label="High-priority Buy Box loss alerts" aria-hidden="true">
  <div class="nHead">
    <h3>High-Priority Buy Box Loss Alerts
        <button class="x" id="nClose" aria-label="Close notifications">&times;</button></h3>
    <div id="nSub" style="font-size:12.5px;color:var(--muted)"></div>
    <p class="nBasis" id="nBasis"></p>
  </div>
  <div class="nTools">
    <button id="nReadAll">Mark all as read</button>
    <span class="sp" id="nShown"></span>
  </div>
  <div class="nList" id="nList"></div>
  <div class="nFoot" id="nFoot"></div>
</aside>

<script>
const PAY = __DATA__;
const P = PAY.pools, S = PAY.summary;
const R = PAY.rows;

// row field indexes
const A=0,SK=1,AC=2,MK=3,CT=4,ST=5,STK=6,LS=7,DT=8,PCT=9,SG=10,UKS=11,FBM=12,PR=13,MSK=14,PH=15,PPCT=16,CHG=17,CUR=18,FP=19,PXY=20,PXD=21;
/* v002 additions */
const PXS=22,PXRSN=23,PXSKU=24,POSS=25,CONF=26,OFFR=27;

const DOM = {UK:'amazon.co.uk', DE:'amazon.de', FR:'amazon.fr', IT:'amazon.it'};
const esc = s => String(s==null?'':s).replace(/[&<>"]/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
const NA = '<span class="na">Not Available</span>';
const el = id => document.getElementById(id);

/* ---------- filters ---------- */
function fill(sel, label, vals){
  sel.innerHTML = '<option value="">' + label + ': All</option>' +
    vals.filter(v=>v!=='').sort().map(v=>'<option>'+esc(v)+'</option>').join('');
}
fill(el('fMkt'), 'Marketplace', P.mkt);
fill(el('fCat'), 'Category',    P.cat);
fill(el('fAcct'),'Account',     P.acct);
el('fStat').innerHTML = '<option value="">Buy Box: All</option>' +
  ['YES','NO','NOT VERIFIED'].map(v=>'<option>'+v+'</option>').join('');

/* ---------- table definition ---------- */
const COLS = [
  {k:'asin', t:'ASIN',           g:r=>r[A]},
  {k:'sku',  t:'SKU',            g:r=>r[SK]},
  {k:'bb',   t:'Buy Box',        g:r=>P.stat[r[ST]]},
  {k:'rsn',  t:'Reason',         g:r=>P.stat[r[ST]]==='NO'?(r[OFFR]||'Unknown'):''},
  {k:'poss', t:'Possible Reason',g:r=>P.stat[r[ST]]==='NO'
                                      ? (r[POSS]||[]).map(j=>P.pos[j]).join('; ') : ''},
  {k:'acct', t:'Seller / Account',g:r=>P.acct[r[AC]]},
  {k:'mkt',  t:'Marketplace',    g:r=>P.mkt[r[MK]]},
  {k:'cat',  t:'Category',       g:r=>P.cat[r[CT]]},
  {k:'stk',  t:'Stock',          g:r=>r[STK], n:true},
  {k:'ls',   t:'Listing Status', g:r=>P.lst[r[LS]]},
  {k:'dt',   t:'Last Checked',   g:r=>P.dt[r[DT]]}
];

let sortK = 'bb', sortD = 1, page = 0, view = [];
const PER = 50;

el('hdr').innerHTML = COLS.map(c=>'<th data-k="'+c.k+'">'+c.t+'<span class="ar"></span></th>').join('');

function filtered(){
  const q = el('q').value.trim().toUpperCase(),
        m = el('fMkt').value, c = el('fCat').value,
        s = el('fStat').value, a = el('fAcct').value;
  return R.filter(r =>
    (!m || P.mkt[r[MK]]   === m) &&
    (!c || P.cat[r[CT]]   === c) &&
    (!s || P.stat[r[ST]]  === s) &&
    (!a || P.acct[r[AC]]  === a) &&
    (!q || r[A].toUpperCase().indexOf(q) >= 0
        || (r[SK] && r[SK].toUpperCase().indexOf(q) >= 0)
        || (r[MSK] && r[MSK].toUpperCase().indexOf(q) >= 0))
  );
}

const RANK = {'YES':0,'NO':1,'NOT VERIFIED':2};
function sortRows(rows){
  const col = COLS.find(c=>c.k===sortK);
  return rows.slice().sort((x,y)=>{
    let a, b;
    if (sortK==='bb'){ a = RANK[P.stat[x[ST]]]; b = RANK[P.stat[y[ST]]]; }
    else { a = col.g(x); b = col.g(y); }
    if (a==null) a = col.n ? -Infinity : '';
    if (b==null) b = col.n ? -Infinity : '';
    if (typeof a === 'number' && typeof b === 'number') return (a-b)*sortD;
    return String(a).localeCompare(String(b))*sortD;
  });
}

function pillOf(st){
  const cls = st==='YES' ? 'yes' : st==='NO' ? 'no' : 'nv';
  return '<span class="pill '+cls+'">'+st+'</span>';
}

function render(){
  view = sortRows(filtered());
  const maxP = Math.max(0, Math.ceil(view.length/PER)-1);
  if (page > maxP) page = maxP;
  const slice = view.slice(page*PER, page*PER+PER);

  el('tb').innerHTML = slice.map((r,i)=>{
    const st = P.stat[r[ST]];
    const idx = page*PER+i;
    return '<tr data-i="'+idx+'">'
      + '<td class="asin">'+esc(r[A])+'</td>'
      + '<td>'+(r[SK]?esc(r[SK]):NA)+'</td>'
      + '<td>'+pillOf(st)+'</td>'
      + '<td>'+(st==='NO' ? '<span class="rsn-unknown">Unknown</span>'
                          : '<span class="na">&ndash;</span>')+'</td>'
      /* v003 fix: v002 declared a Possible Reason header but never rendered its cell,
         so every column after it displayed under the wrong heading. */
      + '<td>'+(st==='NO' && (r[POSS]||[]).length
                  ? esc((r[POSS]||[]).map(j=>P.pos[j]).join('; '))
                  : '<span class="na">&ndash;</span>')+'</td>'
      + '<td>'+esc(P.acct[r[AC]])+'</td>'
      + '<td>'+esc(P.mkt[r[MK]])+'</td>'
      + '<td>'+(P.cat[r[CT]]?esc(P.cat[r[CT]]):NA)+'</td>'
      + '<td class="num">'+(r[STK]==null?NA:r[STK])+'</td>'
      + '<td>'+esc(P.lst[r[LS]])+'</td>'
      + '<td>'+(P.dt[r[DT]]?esc(P.dt[r[DT]]):NA)+'</td>'
      + '</tr>';
  }).join('');

  el('empty').style.display = view.length ? 'none' : 'block';
  el('pinfo').textContent = view.length
    ? ((page*PER+1) + '-' + Math.min(view.length,(page+1)*PER) + ' of ' + view.length.toLocaleString())
    : '0 of 0';
  el('prev').disabled = page<=0;
  el('next').disabled = page>=maxP;

  document.querySelectorAll('#hdr th').forEach(th=>{
    th.querySelector('.ar').textContent = th.dataset.k===sortK ? (sortD>0?'\u25b2':'\u25bc') : '';
  });

  cards(view);
  bars(view);
  el('expN').textContent = view.length.toLocaleString();
}

/* ---------- summary cards (recompute from the filtered set) ---------- */
function cards(rows){
  let y=0,n=0,nv=0;
  rows.forEach(r=>{ const s=P.stat[r[ST]]; if(s==='YES')y++; else if(s==='NO')n++; else nv++; });
  const ver = y+n;
  const pc = v => ver ? ' <small>(' + Math.round(v/ver*100) + '%)</small>' : '';
  el('cTot').textContent = rows.length.toLocaleString();
  el('cYes').innerHTML = y.toLocaleString() + pc(y);
  el('cNo').innerHTML  = n.toLocaleString() + pc(n);
  el('cUnk').textContent = n.toLocaleString();   // every verified NO carries Reason = Unknown
  el('cNv').textContent  = nv.toLocaleString();
  el('notice').innerHTML =
    '<b>' + ver.toLocaleString() + '</b> of <b>' + rows.length.toLocaleString() +
    '</b> records have verified Buy Box ownership. The remaining <b>' + nv.toLocaleString() +
    '</b> are <b>NOT VERIFIED</b> and are excluded from the Won / Lost percentages above &mdash; ' +
    'they are never counted as YES or NO. Won / Lost percentages are shown against the ' +
    'verified base of ' + ver.toLocaleString() + '.';
}

/* ---------- reasons chart ---------- */
const PALETTE = ['#d9453d','#f0952a','#e0b400','#7b52ab','#3a7cc4'];
function bars(rows){
  const nos = rows.filter(r=>P.stat[r[ST]]==='NO');
  if (!nos.length){ el('bars').innerHTML = '<p class="hint" style="padding:8px 0">No verified Buy Box losses in the current filter.</p>'; return; }
  // Only one approved reason category exists: Unknown.
  const counts = [['Unknown', nos.length]];
  const max = counts[0][1];
  let h = counts.map((c,i)=>
      '<div class="bar"><div class="t"><span>'+esc(c[0])+'</span><b>'+c[1].toLocaleString()+'</b></div>'
    + '<div class="track"><div class="fill" style="width:'+(c[1]/max*100)+'%;background:'+PALETTE[i%5]+'"></div></div></div>'
  ).join('');
  h += '<p class="hint" style="margin:14px 0 0">Total verified losses: <b>'+nos.length.toLocaleString()+'</b>'
     + ' &mdash; reconciles with the Buy Box Lost card.</p>';

  // observed signals shown separately - these are NOT approved reasons
  const sc = {};
  nos.forEach(r=>r[SG].forEach(s=>{ const k=P.sig[s]; sc[k]=(sc[k]||0)+1; }));
  const sl = Object.entries(sc).sort((a,b)=>b[1]-a[1]);
  const none = nos.filter(r=>!r[SG].length).length;
  h += '<div style="margin-top:20px;padding-top:16px;border-top:1px solid var(--line)">'
     + '<div style="font-weight:700;margin-bottom:4px">Observed signals on lost rows</div>'
     + '<p class="hint" style="margin:0 0 12px">Supporting evidence only &mdash; not approved reason rules.</p>';
  if (sl.length){
    const mx = sl[0][1];
    h += sl.map((c,i)=>
        '<div class="bar"><div class="t"><span>'+esc(c[0])+'</span><b>'+c[1].toLocaleString()+'</b></div>'
      + '<div class="track"><div class="fill" style="width:'+(c[1]/mx*100)+'%;background:'+PALETTE[(i+1)%5]+';opacity:.75"></div></div></div>'
    ).join('');
  }
  h += '<p class="hint" style="margin:10px 0 0">No signal found on <b>'+none.toLocaleString()+'</b> lost rows '
     + '(listing active and in stock) &mdash; cause is outside the available data.</p></div>';
  el('bars').innerHTML = h;
}

/* ---------- daily history ---------- */
(function(){
  const t = PAY.trend;
  if (!t || !t.length){ el('hist').innerHTML = '<p class="hint">History data has not yet been established.</p>'; return; }
  el('hist').innerHTML =
      '<p class="hint" style="margin:0 0 12px">No automation run history exists yet &mdash; this is the first build. '
    + 'The trend below is the real daily Buy Box reading from the Amazon Sales &amp; Traffic report '
    + '(all PH Amazon accounts and marketplaces).</p>'
    + '<table><thead><tr><th>Check date</th><th class="num">Won</th><th class="num">Lost</th>'
    + '<th class="num">Partial</th><th class="num">Measured</th></tr></thead><tbody>'
    + t.slice().reverse().map(d=>'<tr><td>'+esc(d.date)+'</td>'
        + '<td class="num" style="color:var(--green);font-weight:600">'+d.won.toLocaleString()+'</td>'
        + '<td class="num" style="color:var(--red);font-weight:600">'+d.lost.toLocaleString()+'</td>'
        + '<td class="num">'+d.partial.toLocaleString()+'</td>'
        + '<td class="num">'+d.total.toLocaleString()+'</td></tr>').join('')
    + '</tbody></table>';
})();

/* ---------- detail drawer ---------- */
function openRow(i){
  const r = view[i]; if (!r) return;
  const st = P.stat[r[ST]], pct = r[PCT], dte = P.dt[r[DT]];
  let basis;
  if (st==='YES')      basis = 'Buy Box held for 100% of page views on ' + dte + '.';
  else if (st==='NO')  basis = 'Buy Box held for 0% of page views on ' + dte + '.';
  else if (pct!=null)  basis = 'Split ownership &mdash; ' + pct + '% of page views on ' + dte
                             + '. No approved threshold exists to call this YES or NO.';
  else                 basis = 'No Buy Box report row within ' + S.window_days + ' days of '
                             + S.max_report_date + '. Ownership is unknown.';

  const row = (k,v) => '<dt>'+k+'</dt><dd>'+(v==null||v===''?NA:v)+'</dd>';
  let h = '<button class="cls" id="x">&times;</button>'
    + '<h3>'+esc(r[A])+'</h3><div style="color:var(--muted)">'+esc(P.acct[r[AC]])+' &middot; '+esc(P.mkt[r[MK]])+'</div>'
    + '<div style="margin-top:14px">'+pillOf(st)+'</div>'
    + '<dl class="kv">'
    + row('SKU', esc(r[SK])) + row('Mapped SKU', esc(r[MSK])) + row('Category', esc(P.cat[r[CT]]))
    + row('PH owner', esc(P.phn[r[PH]]))
    + row('Buy Box %', pct==null ? null : pct + '%')
    + row('Reason', st==='NO' ? '<span class="rsn-unknown">Unknown</span>' : '&ndash;')
    + row('Stock (listing qty)', r[STK])
    + row('Warehouse UK / FBM', (r[UKS]==null?'-':r[UKS]) + ' / ' + (r[FBM]==null?'-':r[FBM]))
    + row('Listing status', esc(P.lst[r[LS]]))
    + row('Price', r[PR]==null ? null : esc(r[CUR])+' '+r[PR])
    + row('Last checked', esc(dte))
    + '</dl>'
    + '<div class="evid"><h4>Ownership evidence</h4>' + basis;

  if (r[PPCT]!=null)
    h += '<p style="margin:10px 0 0">Previous reading: <b>'+r[PPCT]+'%</b>'
       + (P.chg[r[CHG]] ? ' &mdash; ' + esc(P.chg[r[CHG]]) : '') + '</p>';

  h += '</div>';

  /* ---- v002: price comparison, only when defensible ---- */
  if (r[PXS]==='available' && r[FP]!=null && r[PXY]!=null){
    var above = r[PXY] > r[FP];
    var diff  = Math.round((r[PXY] - r[FP]) * 100) / 100;
    h += '<div class="evid"><h4>Featured-offer price comparison</h4>'
       + '<dl class="kv">'
       + row('Our offer price', esc(r[CUR]) + ' ' + r[PXY].toFixed(2)
             + ' <span class="hint">(SKU ' + esc(r[PXSKU]) + ')</span>')
       + row('Featured offer price', esc(r[CUR]) + ' ' + r[FP].toFixed(2))
       + row('Price difference', (diff>0?'+':'') + diff.toFixed(2) + ' ' + esc(r[CUR]))
       + row('Featured offer seller', NA + ' <span class="hint">&mdash; no authorized '
             + 'source supplies the featured seller</span>')
       + row('Our seller account', esc(P.acct[r[AC]])
             + ' <span class="hint">(display name; no verified seller ID)</span>')
       + '</dl>'
       + '<div style="margin-top:8px"><b style="color:'
       + (above ? 'var(--red)' : 'var(--green)') + '">'
       + (above ? 'We are priced ABOVE the featured offer'
                : 'We are priced at or BELOW the featured offer') + '</b>.</div>'
       + '<p class="hint" style="margin:8px 0 0">Source: '
       + '<code>ledsone.amazon_fba.excess_inventory_data</code>, snapshot '
       + esc(P.dt[r[PXD]]) + ' &mdash; the same date as the Buy Box reading. Both figures '
       + 'come from the same source row. Evidence only, not a classified reason.</p></div>';
  } else if (r[PXS]==='unavailable'){
    h += '<div class="evid"><h4>Featured-offer price comparison</h4>'
       + '<div><b>Price comparison unavailable.</b></div>'
       + '<p class="hint" style="margin:8px 0 0">' + esc(P.pxr[r[PXRSN]]) + '</p>'
       + '<p class="hint" style="margin:6px 0 0">The Price column above is the PH listing '
       + 'price, which is a different figure from the offer price used in a comparison. '
       + 'No comparison is shown rather than an unsupported one.</p></div>';
  } else {
    h += '<div class="evid"><h4>Featured-offer price comparison</h4>'
       + '<div><b>Price comparison unavailable.</b></div>'
       + '<p class="hint" style="margin:8px 0 0">This ASIN is not covered by the FBA Excess '
       + 'Inventory report, which is the only featured-offer price source available '
       + '(3.8% of the estate).</p></div>';
  }

  if (st==='NO'){
    var poss = (r[POSS]||[]).map(j=>P.pos[j]);
    h += '<div class="evid"><h4>Reason investigation</h4><dl class="kv">'
       + row('Official reason', '<span class="rsn-unknown">' + esc(r[OFFR]||'Unknown') + '</span>')
       + row('Possible reason', poss.length
             ? '<ul style="margin:0;padding-left:18px">'
               + poss.map(p=>'<li>'+esc(p)+'</li>').join('') + '</ul>' : null)
       + row('Confidence / limitations', esc(P.conf[r[CONF]]))
       + row('Evidence source',
             '<code>amz_sales_and_traffic_by_asin.buy_box_percentage</code>'
             + (r[PXS]==='available' ? ', <code>amazon_fba.excess_inventory_data</code>' : '')
             + ', <code>listings.amazon_listings</code>')
       + row('Extraction status', 'Snapshot &mdash; no live listing check')
       + row('Checked at', esc(dte) + ' <span class="hint">(Buy Box report date)</span>')
       + '</dl></div>';
    h += '<div class="warnbox"><b>Official reason is Unknown.</b> The requirement refers to '
       + '"checks 1 to 8" but that checklist is not defined anywhere in the specification, so no '
       + 'approved reason rule exists to apply. Possible reasons above are evidence-backed '
       + 'hypotheses, not Amazon\'s decision &mdash; a public product page does not reveal why '
       + 'Amazon awarded the Featured Offer.';
    if (r[SG].length)
      h += '<div style="margin-top:8px">Observed signals (evidence only):'
         + '<ul>' + r[SG].map(s=>'<li>'+esc(P.sig[s])+'</li>').join('') + '</ul></div>';
    h += '<div style="margin-top:8px"><b>Evidence gaps</b> &mdash; no source exists for: '
       + 'seller account matching (no merchant token anywhere), Prime / fulfilment eligibility, '
       + 'competing seller offers (needs a live read; Amazon automated access is blocked), '
       + 'and account or listing eligibility.</div>';
    h += '</div>';
  }

  h += '<a class="lnk" target="_blank" rel="noopener" href="https://www.'
     + DOM[P.mkt[r[MK]]] + '/gp/product/' + encodeURIComponent(r[A]) + '">Open on Amazon &rarr;</a>';

  el('drw').innerHTML = h;
  el('drw').classList.add('on'); el('ovl').classList.add('on');
  el('x').onclick = close;
}
function close(){ el('drw').classList.remove('on'); el('ovl').classList.remove('on'); }
el('ovl').onclick = close;
document.addEventListener('keydown', e=>{ if(e.key==='Escape') close(); });

/* ---------- CSV export (UTF-8 BOM so Excel reads it correctly) ---------- */
el('exp').onclick = function(){
  const head = COLS.map(c=>c.t).concat(['Buy Box %','Observed signals','Evidence basis']);
  const q = v => { v = (v==null?'':String(v)); return '"' + v.split('"').join('""') + '"'; };
  const lines = [head.map(q).join(',')];
  view.forEach(r=>{
    const st = P.stat[r[ST]], dte = P.dt[r[DT]];
    let basis;
    if (st==='YES')     basis = 'Buy Box held for 100% of page views on ' + dte;
    else if (st==='NO') basis = 'Buy Box held for 0% of page views on ' + dte;
    else if (r[PCT]!=null) basis = 'Split ownership ' + r[PCT] + '% on ' + dte + ' - no approved threshold';
    else                basis = 'No Buy Box report row within ' + S.window_days + ' days of ' + S.max_report_date;
    lines.push(COLS.map(c=>q(c.g(r))).concat([
      q(r[PCT]), q(r[SG].map(s=>P.sig[s]).join(' | ')), q(basis)
    ]).join(','));
  });
  const blob = new Blob(['\ufeff' + lines.join('\r\n')], {type:'text/csv;charset=utf-8;'});
  const a = document.createElement('a');
  a.href = URL.createObjectURL(blob);
  a.download = 'buy_box_monitor_' + S.max_report_date + '_filtered.csv';
  document.body.appendChild(a); a.click(); document.body.removeChild(a);
  URL.revokeObjectURL(a.href);
};

/* ---------- Run Check ---------- */
/* ================= Run Check =================
   Served from Vercel, this posts a job to /api/jobs; a worker on the Windows machine
   claims it and re-runs the approved warehouse check. Opened as a local file:// copy
   there is no backend, so it says so instead of pretending.

   What it is NOT: a live Amazon Buy Box lookup. The check re-reads the historical
   Sales & Traffic report, and every message here says which. */
(function(){
  const btn = el('runCheck');
  const online = location.protocol === 'http:' || location.protocol === 'https:';
  let polling = null, busy = false;

  const bar = document.createElement('div');
  bar.id = 'rcStatus';
  bar.className = 'rcStatus';
  bar.hidden = true;
  btn.parentNode.insertBefore(bar, btn.nextSibling);

  function show(kind, text, detail){
    bar.hidden = false;
    bar.className = 'rcStatus ' + kind;
    bar.innerHTML = '<b>' + esc(text) + '</b>'
      + (detail ? '<span class="d">' + esc(detail) + '</span>' : '');
  }

  function setBusy(on){
    busy = on;
    btn.disabled = on;                      /* a second click cannot create a second job */
    btn.textContent = on ? 'Checking…' : 'Run Check';
  }

  const STATE_TEXT = {
    queued:  ['wait',  'Queued'],
    claimed: ['wait',  'Starting'],
    running: ['wait',  'Running'],
    done:    ['ok',    'Check complete'],
    no_new_data: ['warn', 'No new source data'],
    skipped: ['warn',  'Not started'],
    failed:  ['err',   'Check failed'],
    cancelled: ['warn','Cancelled']
  };

  function render(job){
    const [kind, label] = STATE_TEXT[job.status] || ['wait', job.status];
    const r = job.result || {};
    let detail = job.message || '';
    if (r.source_latest_complete_date && job.status === 'done')
      detail += ' Latest complete source: ' + r.source_latest_complete_date + '.';
    if (r.finished_at) detail += ' Checked ' + String(r.finished_at).slice(0,16).replace('T',' ') + '.';
    show(kind, label, detail);

    if (job.status === 'done' && r.changed){
      show('ok', label, detail + ' Reloading with the new data…');
      setTimeout(function(){ location.reload(); }, 2500);
      return true;
    }
    return ['done','no_new_data','failed','skipped','cancelled'].indexOf(job.status) >= 0;
  }

  function poll(id){
    clearInterval(polling);
    let tries = 0;
    polling = setInterval(function(){
      tries++;
      if (tries > 240){            /* 20 minutes, then stop asking */
        clearInterval(polling); setBusy(false);
        show('err', 'Timed out waiting for the result',
             'The job may still be running on the automation machine.');
        return;
      }
      fetch('/api/jobs?action=status&id=' + encodeURIComponent(id), {headers:{Accept:'application/json'}})
        .then(function(r){ return r.ok ? r.json() : Promise.reject(new Error('HTTP ' + r.status)); })
        .then(function(d){
          if (!d.job) return;
          if (render(d.job)){ clearInterval(polling); setBusy(false); }
        })
        .catch(function(e){
          clearInterval(polling); setBusy(false);
          show('err', 'Lost contact with the service', String(e.message || e));
        });
    }, 5000);
  }

  btn.onclick = function(){
    if (!online){
      show('warn', 'Run Check needs the hosted dashboard',
           'This is a local copy of the file, so there is no backend to run a check. '
           + 'Open the dashboard from its URL and sign in.');
      return;
    }
    if (busy) return;
    setBusy(true);
    show('wait', 'Requesting a check…', '');
    fetch('/api/jobs', {
      method: 'POST',
      headers: {'X-BBCA-Request': 'run-check', Accept: 'application/json'}
    })
      .then(function(r){
        if (r.status === 401){ throw new Error('Your session has expired. Sign in again.'); }
        if (r.status === 403){ throw new Error('Request blocked by the server.'); }
        return r.json().then(function(d){ return {status: r.status, d: d}; });
      })
      .then(function(res){
        const job = res.d.job;
        if (!job) throw new Error(res.d.message || 'No job was created.');
        if (res.d.duplicate)
          show('wait', 'A check is already running', 'Following the existing job instead of starting a second one.');
        else
          show('wait', 'Queued', 'Waiting for the automation machine to pick it up…');
        poll(job.id);
      })
      .catch(function(e){
        setBusy(false);
        show('err', 'Could not start the check', String(e.message || e));
      });
  };

  /* If a check is already in flight when the page loads, follow it. */
  if (online){
    fetch('/api/jobs', {headers:{Accept:'application/json'}})
      .then(function(r){ return r.ok ? r.json() : null; })
      .then(function(d){
        const j = d && d.latest;
        if (j && ['queued','claimed','running'].indexOf(j.status) >= 0){
          setBusy(true); render(j); poll(j.id);
        }
      })
      .catch(function(){ /* not signed in, or no backend: leave the button idle */ });
  }
})();

/* ---------- events ---------- */
['q','fMkt','fCat','fStat','fAcct'].forEach(id=>{
  el(id).addEventListener(id==='q'?'input':'change', ()=>{ page=0; render(); });
});
el('prev').onclick = ()=>{ if(page>0){ page--; render(); window.scrollTo({top:0,behavior:'smooth'}); } };
el('next').onclick = ()=>{ page++; render(); window.scrollTo({top:0,behavior:'smooth'}); };
el('hdr').addEventListener('click', e=>{
  const th = e.target.closest('th'); if(!th) return;
  if (sortK === th.dataset.k) sortD = -sortD; else { sortK = th.dataset.k; sortD = 1; }
  page = 0; render();
});
el('tb').addEventListener('click', e=>{
  const tr = e.target.closest('tr'); if(tr) openRow(+tr.dataset.i);
});

/* ================= notifications (v005) =================
   One category only: High-Priority Buy Box Loss. The feed is built by
   03_SCRIPTS/build_notifications.py and embedded above; this code renders it and
   tracks read/unread. Nothing here invents a notification: if PAY.notif is absent
   the bell reports an empty feed rather than a count, and if no approved
   high-priority rule exists the feed is empty by construction. */
const NF   = PAY.notif || {notifications:[], counts:{}, total:0};
const ALL  = (NF.notifications || []).filter(n => n.type === 'high_priority_loss');

/* The bell counts CONFIRMED OPEN losses only - NEW and ACTIVE. STALE and RECOVERED
   are shown in the panel but never added to the loss count, and checking issues are a
   separate figure entirely. Mixing a data-freshness problem into a Buy Box loss count
   is how 71 false alerts reached this dashboard on 2026-10-15. */
const CONFIRMED = ALL.filter(n => n.state === 'NEW' || n.state === 'ACTIVE');
const OTHER     = ALL.filter(n => n.state === 'STALE' || n.state === 'RECOVERED');
const NOTE = CONFIRMED;
const ISSUES = NF.checking_issues || [];
const STC = NF.states || {};

/* ---- read/unread state: this browser only ---- */
const LSKEY = 'bbox_notif_read_v1';
let readSet = new Set(), lsOK = true;
try {
  const raw = window.localStorage.getItem(LSKEY);
  if (raw) JSON.parse(raw).forEach(id=>readSet.add(id));
} catch(e){ lsOK = false; readSet = new Set(); }
function saveRead(){
  if (!lsOK) return;
  try { window.localStorage.setItem(LSKEY, JSON.stringify([...readSet])); }
  catch(e){ lsOK = false; }   /* private mode / blocked storage: stay in memory */
}
/* Ids no longer in the feed are dropped so the key cannot grow without bound. */
(function(){
  const live = new Set(NOTE.map(n=>n.id));
  let changed = false;
  [...readSet].forEach(id=>{ if(!live.has(id)){ readSet.delete(id); changed = true; } });
  if (changed) saveRead();
})();

let nLimit = 40;
const NPER = 40;

const isRead = n => readSet.has(n.id);
const unreadCount = () => NOTE.filter(n=>!isRead(n)).length;

/* ---- bell badge: the true unread count, never a decorative number ---- */
function bell(){
  const u = unreadCount();
  const b = el('bellCount');
  b.textContent = u > 999 ? '999+' : String(u);
  b.className = u ? '' : 'zero';
  el('bellBtn').setAttribute('aria-label',
    u ? u + ' unread high-priority Buy Box loss alert' + (u===1?'':'s')
      : 'High-priority Buy Box loss alerts (none unread)');
}

/* ---- one alert card: exactly the fields the requirement names ---- */
const STATE_CLASS = {NEW:'red', ACTIVE:'red', STALE:'amber', RECOVERED:'green'};

function nCardBody(n){
  const age = n.evidence_age_days;
  return '<div class="nBody">'
    + '<span class="t">SKU</span> ' + esc(n.sku || 'not available')
    + '<br><span class="t">Account</span> ' + esc(n.account)
    + ' &middot; <span class="t">Marketplace</span> ' + esc(n.marketplace)
    + ' &middot; <span class="t">Priority</span> ' + esc(n.priority_category || 'High')
    + '<br><span class="t">Buy Box</span> Previous <b>' + esc(n.prev_status || '?') + '</b>'
    + (n.prev_pct!=null ? ' ('+n.prev_pct+'%)' : '')
    + ' <span class="arrow">&rarr;</span> Latest <b>' + esc(n.curr_status || '?') + '</b>'
    + (n.curr_pct!=null ? ' ('+n.curr_pct+'%)' : '')
    + '<br><span class="t">Reason</span> ' + esc(n.reason || 'Unknown')
    + '<br><span class="t">Why this state</span> ' + esc(n.state_reason || '')
    + '</div>'
    + '<div class="nMeta"><span>Observed <b>' + esc(n.prev_observed||'?') + '</b>'
    + ' &rarr; <b>' + esc(n.latest_observed||'?') + '</b>'
    + (age!=null ? ' &middot; ' + age + ' day' + (age===1?'':'s') + ' old' : '')
    + (n.detected_at ? ' &middot; detected ' + esc(String(n.detected_at).slice(0,16).replace('T',' ')) : '')
    + '</span><button class="nMark" data-m="'+esc(n.id)+'"'
    + (isRead(n) ? ' hidden' : '') + '>Mark as read</button></div>';
}

/* Losses and data problems, counted apart and labelled apart. */
function nStateSummary(){
  const row = (label, n, cls) =>
    '<span class="nStat ' + cls + '"><b>' + (n||0).toLocaleString() + '</b> ' + label + '</span>';
  return '<div class="nStats">'
    + row('new', STC.new, 'red') + row('active', STC.active, 'red')
    + row('stale', STC.stale, 'amber') + row('recovered', STC.recovered, 'green')
    + row('checking issues', STC.checking_issues, 'grey')
    + '</div>';
}

function nRender(){
  const slice = NOTE.slice(0, nLimit);

  const card = (n,i) =>
      '<div class="nItem s'+esc(n.state)+(isRead(n)?' read':'')
    + '" data-i="'+i+'" role="button" tabindex="0">'
    + '<div class="nTop"><span class="nTag '+(STATE_CLASS[n.state]||'amber')+'">'
    + esc(n.state)+'</span>'
    + '<span class="nPri">'+esc(n.priority_category||'High')+'</span>'
    + '<b>'+esc(n.asin)+'</b>'
    + '<span class="nDot" title="unread"></span></div>'
    + nCardBody(n) + '</div>';

  if (!NOTE.length){
    el('nList').innerHTML = nStateSummary()
      + '<div class="nEmpty">No confirmed high-priority Buy Box loss alerts.'
      + (NF.priority_rule_approved ? ''
          : '<div class="nNote">' + esc(NF.priority_note
              || 'High-priority alert criteria not configured.')
            + ' No ASIN can be treated as high-priority until that is resolved, '
            + 'so no alert is generated.</div>')
      + (STC.stale ? '<div class="nNote"><b>' + STC.stale + '</b> signal(s) are open but '
          + 'unverified: the evidence is older than the freshness limit, so they are '
          + 'neither confirmed nor closed. This is not a count of Buy Box losses.</div>' : '')
      + (STC.checking_issues ? '<div class="nNote"><b>' + STC.checking_issues + '</b> '
          + 'high-priority row(s) have no reliable current reading (NOT VERIFIED or '
          + 'absent). A checking issue, not a loss.</div>' : '')
      + '</div>'
      + (OTHER.length ? '<div class="nSect">Unverified and recovered signals</div>'
          + OTHER.slice(0,40).map((n,i)=>card(n,i)).join('') : '');
  } else {
    el('nList').innerHTML = nStateSummary() + slice.map(card).join('')
      + (NOTE.length > slice.length
          ? '<button class="nMore" id="nMore">Show '
            + Math.min(NPER, NOTE.length-slice.length) + ' more ('
            + (NOTE.length-slice.length).toLocaleString() + ' remaining)</button>'
          : '');
  }

  const u = unreadCount();
  el('nSub').innerHTML = '<b>'+u.toLocaleString()+'</b> unread of <b>'
    + NOTE.length.toLocaleString() + '</b> &middot; built '
    + esc((NF.built_at||'').slice(0,16).replace('T',' '));
  el('nShown').textContent = NOTE.length
    ? 'Showing ' + slice.length.toLocaleString() + ' of ' + NOTE.length.toLocaleString()
    : '';
  el('nReadAll').disabled = !u;
  bell();

  /* card: mark read, then take the user to the row. The Mark as read button
     marks without navigating. */
  const open = i => {
    const n = slice[i];
    if (!isRead(n)){ readSet.add(n.id); saveRead(); }
    nRender(); nClose(); locate(n);
  };
  el('nList').querySelectorAll('.nItem').forEach(b=>{
    b.onclick = e => { if (!e.target.closest('.nMark')) open(+b.dataset.i); };
    b.onkeydown = e => {
      if (e.key === 'Enter' || e.key === ' '){ e.preventDefault(); open(+b.dataset.i); }
    };
  });
  el('nList').querySelectorAll('.nMark').forEach(b=>{
    b.onclick = e => {
      e.stopPropagation();
      readSet.add(b.dataset.m); saveRead(); nRender();
    };
  });
  const more = el('nMore');
  if (more) more.onclick = ()=>{ nLimit += NPER; nRender(); };
}

/* ---- click-through: filter the table to the ASIN and open its detail ---- */
function locate(n){
  el('q').value = n.asin;
  el('fMkt').value = n.marketplace;
  el('fAcct').value = n.account;
  el('fCat').value = ''; el('fStat').value = '';
  page = 0; render();
  let i = view.findIndex(r => r[A] === n.asin
        && P.acct[r[AC]] === n.account && P.mkt[r[MK]] === n.marketplace);
  if (i < 0) i = view.findIndex(r => r[A] === n.asin);
  if (i < 0) return;                       /* row genuinely absent: leave the filter set */
  page = Math.floor(i / PER); render();
  window.scrollTo({top:0, behavior:'smooth'});
  openRow(i);
}

/* ---- open / close ---- */
function nOpen(){
  nLimit = NPER;
  nRender();
  el('nPanel').classList.add('on'); el('nOvl').classList.add('on');
  el('nPanel').setAttribute('aria-hidden','false');
  el('bellBtn').setAttribute('aria-expanded','true');
  el('nClose').focus();
}
function nClose(){
  el('nPanel').classList.remove('on'); el('nOvl').classList.remove('on');
  el('nPanel').setAttribute('aria-hidden','true');
  el('bellBtn').setAttribute('aria-expanded','false');
}
el('bellBtn').onclick = ()=>{
  el('nPanel').classList.contains('on') ? nClose() : nOpen();
};
el('nClose').onclick = nClose;
el('nOvl').onclick = nClose;
el('nReadAll').onclick = ()=>{
  NOTE.forEach(n=>readSet.add(n.id));
  saveRead(); nRender();
};
document.addEventListener('keydown', e=>{
  if (e.key === 'Escape' && el('nPanel').classList.contains('on')) nClose();
});

el('nBasis').innerHTML = esc(NF.rule || '') + ' ' + esc(NF.evidence_note || '')
  + (NF.priority_rule_approved ? '' : ' <b>' + esc(NF.priority_note
      || 'High-priority alert criteria not configured.') + '</b>');
el('nFoot').innerHTML =
    'Read/unread is stored in <b>this browser only</b>'
  + (lsOK ? '' : ' <b>(storage unavailable &mdash; held in memory for this visit only)</b>')
  + '. It does not sync between people, devices or browsers, and it is not sent anywhere. '
  + 'The dashboard is a file: it shows the alerts present when it was built ('
  + esc((NF.build_date||'')) + ') and does not receive new ones while open or closed.';

bell();

/* ---------- boot ---------- */
/* Three stamps, three different questions. The old single "Last verified check" showed
   S.latest_checked - a REPORT DATE - under a label that reads like an execution time,
   which is why a 2026-10-15 warehouse write looked inconsistent with a 2026-10-13
   "check". Nothing checks anything on the report date; it is the day Amazon's numbers
   describe. */
function stampDT(v){                       /* 'YYYY-MM-DDTHH:MM:SS+05:30' -> readable */
  if (!v) return 'not available';
  var s = String(v).replace('T', ' ');
  return s.slice(0, 16);
}
el('hdrReport').textContent = S.latest_complete_report_date || S.latest_checked || 'not available';
el('hdrFeed').textContent   = stampDT(S.source_last_write_colombo);
el('hdrRun').textContent    = stampDT(S.built_at);
/* Mark the report date as late only when the extract said so - same single source of
   truth as the banner, so the two can never disagree. */
if (S.feed_alert) el('sReport').className = 'late';

/* Feed alert. Shown only when the extract flagged the source loader as behind, so an
   ordinary build carries no red banner and this one means something when it appears. */
if (S.feed_alert && (S.feed_alert_reasons||[]).length){
  el('bFeed').style.display = '';
  el('bFeed').innerHTML =
      '<b>Source feed is behind &mdash; this dashboard is older than it should be.</b> '
    + 'The Amazon Sales &amp; Traffic loader has not delivered what it owed, so the '
    + 'newest readings below are from <b>' + esc(S.source_latest_complete_date||'')
    + '</b> instead of about ' + (S.expected_lag_days!=null ? S.expected_lag_days : 2)
    + ' days back. Nothing here is wrong &mdash; it is just not current, and no Buy Box '
    + 'loss has been invented.<ul>'
    + (S.feed_alert_reasons||[]).map(function(r){ return '<li>' + esc(r) + '</li>'; }).join('')
    + '</ul>'
    + (S.source_last_write_colombo
        ? 'Newest row written into the warehouse: <b>'
          + esc(String(S.source_last_write_colombo).slice(0,16).replace('T',' '))
          + '</b> Asia/Colombo'
          + (S.feed_age_hours!=null ? ' (' + S.feed_age_hours + ' hours before this build)' : '')
          + ' &mdash; that is an ingestion time, not a report date. '
        : '')
    + 'Fix the loader that writes <code>business_reports.amz_sales_and_traffic_by_asin</code>; '
    + 'the dashboard will catch up by itself on the next build.';
}

el('bStale').innerHTML =
    '<b>Historical data.</b> Buy Box Won / Lost / Not Verified come from the Amazon '
  + 'Sales &amp; Traffic report &mdash; the newest reading per ASIN, up to <b>'
  + (S.max_stale_days||'?') + ' days old</b> at build time (latest complete source date <b>'
  + esc(S.source_latest_complete_date||'') + '</b>; <b>' + esc(S.source_max_date||'')
  + '</b> is only a partial load). Each row shows its own <b>Last Checked</b> date. '
  + 'Treat the Buy Box column as <i>as-at</i> that date, not as current ownership.';
el('foot').innerHTML =
    '<b>Data sources</b> &mdash; Buy Box: <code>ledsone.business_reports.amz_sales_and_traffic_by_asin</code> '
  + '(Amazon Sales &amp; Traffic, buy_box_percentage). ASIN list, SKU, stock, category: '
  + '<code>ph_dashboard.public.analytics_overallasinlisting</code> + <code>ph_allocation_*</code>. '
  + 'Listing status: <code>ledsone.listings.amazon_listings</code>.<br>'
  + '<b>The three dates in the header</b> &mdash; they are not interchangeable.<br>'
  + '&nbsp;&nbsp;1. <b>Latest Complete Buy Box Report</b> = the day Amazon&rsquo;s numbers describe, '
  + 'from <code>business_reports.amz_sales_and_traffic_by_asin.date</code> &mdash; the newest date '
  + 'whose load passed the completeness test (&ge; ' + (S.completeness_threshold_rows||'?')
  + ' in-scope rows). Nothing is &ldquo;checked&rdquo; on this date; it is a reporting period.<br>'
  + '&nbsp;&nbsp;2. <b>Last Warehouse Data Update</b> = when the newest in-scope row arrived, from '
  + '<code>max(business_reports.amz_sales_and_traffic_by_asin.created_at)</code>, stored in UTC '
  + '(' + esc(stampDT(S.source_last_write_utc)) + ') and shown in Asia/Colombo. An ingestion '
  + 'timestamp always runs ahead of the report date it carries, so the two differing is normal.<br>'
  + '&nbsp;&nbsp;3. <b>Last Automation Check</b> = when this build ran (Asia/Colombo), '
  + 'extract at ' + esc(stampDT(S.extract_ran_at)) + '.<br>'
  + '<b>Snapshot</b> &mdash; PH listing snapshot ' + esc(S.snapshot_at ? S.snapshot_at.slice(0,16).replace('T',' ') : '')
  + '; latest complete Buy Box report date ' + esc(S.max_report_date)
  + '; readings taken from the most recent report row within ' + S.window_days + ' days; built ' + esc(S.built_at.replace('T',' ')) + '.<br>'
  + '<b>Grain</b> &mdash; one row per ASIN &times; seller account &times; marketplace ('
  + S.total.toLocaleString() + ' rows, uniqueness asserted at build time).<br>'
  + '<b>Scope</b> &mdash; Amazon only (UK, DE, FR, IT) for accounts LEDSone and DCVoltage, per the requirement input table.<br>'
  + '<b>Result type</b> &mdash; every row is a <b>historical snapshot</b> from the Amazon Sales &amp; Traffic report. '
  + 'No row is a verified live listing check: there is no SP-API integration, and browser-based checking is currently '
  + 'blocked by an Amazon automated-access control.<br>'
  + '<b>v002 price correction</b> &mdash; the featured-offer comparison is drawn from a single source row '
  + '(same SKU, same snapshot date as the Buy Box reading, non-zero, unambiguous, currency-matched). '
  + 'Where those conditions fail the comparison is suppressed and shown as <i>Price comparison unavailable</i> with its reason. '
  + S.px_available.toLocaleString() + ' comparisons are shown; ' + S.px_unavailable.toLocaleString() + ' are suppressed. '
  + 'The Price column is the PH listing price and is a different figure from the offer price used in a comparison.';

render();
</script>
</body>
</html>
'''

html = TPL.replace('__DATA__', json.dumps(payload, separators=(',', ':')))
os.makedirs(os.path.dirname(OUT), exist_ok=True)
with open(OUT, 'w', encoding='utf-8') as f:
    f.write(html)
print('wrote', OUT)
print('size: %.2f MB' % (len(html.encode('utf-8')) / 1048576))
print('rows embedded:', len(data))
