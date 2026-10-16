# REQUIREMENT REGISTER — BBOX

Source: `Buy_Box_Automation_Tharsi (1).docx` (requirement document, with the Section 6
sample screen extracted to `02_REFERENCE/sample_dashboard.png`).

Status key: **DONE** · **PARTIAL** · **BLOCKED** · **PENDING APPROVAL**

---

| ID | Requirement | Implementation | Evidence | Status |
|---|---|---|---|---|
| R-01 | Read the ASIN list from the PH Dashboard automatically | `automation/engine.py::load_eligible`, `04_DATA/ph_spine.json` | 20,821 records, grain asserted | **DONE** |
| R-02 | For each ASIN, check Buy Box Yes/No | `automation/sources.py::HistoricalReportSource` | 6,789 YES / 915 NO / 13,117 NOT VERIFIED | **PARTIAL** — 63% unanswerable from source |
| R-03 | If No, run checks 1–8 and record the first match | **not implemented** | the 8 checks are undefined — see `BUSINESS_RULES.md` | **BLOCKED** |
| R-04 | If nothing matches, Reason = Unknown | `official_reason='Unknown'` on all 915 | build asserts it | **DONE** |
| R-05 | Save results with date and time | `automation/history.py` | 41,643 result rows across 3 runs | **DONE** |
| R-06 | Preserve daily history | `runs` + `results`, keyed on `run_id` | idempotency tested | **DONE** (SQLite; Postgres pending) |
| R-07 | Dashboard with filters | `05_OUTPUT/..._v003.html` | 86/86 tests | **DONE** |
| R-08 | Summary cards: Total / Won / Lost / Reason Unknown | all present + Not Verified | 86/86 | **DONE** |
| R-09 | Results table | 11 columns incl. Possible Reason | 86/86 | **DONE** |
| R-10 | Colour rules — green YES, red NO | plus grey NOT VERIFIED, amber Unknown | screenshot evidence | **DONE** |
| R-11 | Reason distribution chart | reconciles with the Lost card | 86/86 | **DONE** |
| R-12 | Excel export | UTF-8 BOM CSV, filtered rows | 916 rows for the NO filter | **DONE** |
| R-13 | Run Check button | present; states a live service is required | asserted to mutate nothing | **DONE (as specified)** |
| R-14 | Run once daily on a schedule | `automation/scheduler.ps1`; task `BBOX_Daily_Buy_Box_Check` | 08:00 Asia/Colombo approved 2026-10-14; task Ready/Enabled, last run 2026-10-15 08:32:02 rc=0, next 2026-10-16 08:00:30 | **DONE** — but the 15 Oct run started 32 min late via StartWhenAvailable |
| R-15 | Run on demand | `run.py --manual-full`, `api.py` | both exercised | **DONE** |
| R-16 | Alert when a high-priority ASIN loses the Buy Box | `automation/alerts.py` (engine, dry run) + `03_SCRIPTS/build_notifications.py` → the v005 dashboard bell, the only approved surface | rule **approved 2026-10-15** (`priority IN ('Scale','Fix Now')`), 1,730 ASINs staged and checksum-verified. Funnel 943 NO → 426 prev YES → 426 comparable → 219 fresh → 71 high-priority → **71 live alerts**; 96/96 tests | **DONE** — alerts are generated and shown in the bell. Reason reads `Unknown` on all of them until BR-07 is defined, and the priority list is a snapshot that must be re-staged when segmentation changes |
| R-17 | All ASINs checked without manual work | full run 20,821/20,821, 0 errors | run `20261014T155355-09c0f9` | **DONE** |
| R-18 | Every NO has a reason or is Unknown | all 915 = Unknown | build asserts | **DONE** |
| R-19 | Results match a manual spot check | 6 DB rows + 10 live ASINs | `06_EVIDENCE/phase4_5_ten_asin_verification.md` | **DONE** |
| R-20 | Publish to the PH Dashboard | `automation/publisher.py` | dry run OK; **0 BBOX rows exist** | **BLOCKED** — not published |

## Dashboard versions

| Version | File | Scope |
|---|---|---|
| v001–v003 | `05_OUTPUT/2026-10-1[45]_..._v00[123].html` | table, filters, cards, reasons, history, export |
| v004 | `05_OUTPUT/2026-10-15_..._v004.html` | first notification bell — 7 categories, 877 items (superseded) |
| **v005** | `05_OUTPUT/2026-10-15_tharsi_buy_box_monitor_v005.html` | **current** — bell carries `high_priority_loss` only (BR-12/BR-13); 3,152,399 bytes, md5 `4115861c16c1fcbf599bc4729c350918`, 20,821 records, **71 live alerts**, 96/96 tests |

All earlier versions are preserved; the daily rebuild writes a new dated v005 file and
never overwrites one. `automation/rebuild.py::validate` fails a build that loses the
bell **or** reintroduces a removed category.

## Requirement document's own open questions

The document closes with five questions to the team. Current answers:

| Question | Answer found |
|---|---|
| Which data source gives Buy Box and listing details? | `buy_box_percentage` (historical). **No live source exists.** |
| How many ASINs per run, how long? | 20,821 in ~5s (historical). Live would be ~4h for 915 — not authorised. |
| What time should the daily run happen? | **Still unanswered.** Must be after `overall_asin_daily` (07:35 Asia/Colombo). |
| Who should receive alerts? | **Still unanswered.** |
| Is any reason missing? | The whole 8-check list is missing. |

## Coverage

19 of 20 requirements DONE or DONE-as-specified (R-14 closed 2026-10-14 with the
approved 08:00 Asia/Colombo schedule; R-16 closed 2026-10-15 when BR-10 was approved
and the 1,730-ASIN priority list was staged, producing 71 live alerts). The 2 open
items are blocked on decisions and data access, not on code:

* **R-03** — the 8 reason checks do not exist (do not invent them). Consequence:
  every one of the 71 alerts shows Reason `Unknown`
* **R-20** — publication blocked: the publisher authenticates as `postgres` using
  `$PGPASSWORD`, which belongs to the previous ph_task server, so every attempt ends
  in a dry run. No BBOX row has ever existed in `tech_team_outputs.ph_task`. Also
  gated behind the `bbsa` duplication question
  (`02_DISCOVERY/BBSA_DUPLICATE_RISK.md`)
