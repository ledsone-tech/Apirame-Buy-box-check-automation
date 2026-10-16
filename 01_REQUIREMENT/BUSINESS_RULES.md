# BUSINESS RULES — BBOX

Two kinds of rule live here: **approved** rules the code implements, and **undefined**
rules the code deliberately refuses to invent.

---

## 1. APPROVED — implemented

### BR-01 Buy Box classification
| `buy_box_percentage` | Status |
|---|---|
| `= 100` | **YES** |
| `= 0` | **NO** |
| `0 < pct < 100` | **NOT VERIFIED** (156 rows) |
| no report row in the window | **NOT VERIFIED** (12,961 rows) |

Derived from the source's own semantics: the share of page views where our offer was
the featured offer. 100% and 0% are unambiguous; anything between is not.

### BR-02 Never convert absence into a verdict
Missing or unavailable Buy Box data is **never** YES or NO. A technical failure is
`CHECK ERROR`, not `NO`.

### BR-03 Listing status aggregation
An ASIN may carry several of our offers (2,079 groups have mixed statuses):
`any Active or BUYABLE -> Active`, else `DISCOVERABLE -> Discoverable (not buyable)`,
else `Incomplete`, else `Inactive`, else `Not Found`. One buyable offer makes the ASIN
sellable, so the most-available status wins.

### BR-04 Ownership requires a verified token
Live ownership is asserted as ours only when a **verified** seller token is present on
the page. A matching seller *name* alone yields `NOT VERIFIED`.

### BR-05 Price comparison must be like-for-like
A comparison is emitted only when both prices come from the same source row, on the Buy
Box reading date, same currency, both `> 0`, and unambiguous. Otherwise suppressed with
a stated reason. (Fixed 57 contradictions to 0.)

### BR-06 Alert trigger
All five must hold: approved high-priority ASIN · ownership **verified live** as NO ·
a previous reliable check showed we held it · not a duplicate · approved channel and
recipients. **A stale historical 0% is explicitly not a loss event.**

`automation/alerts.py` implements this unchanged and remains dry-run only. No live
ownership source exists, so its "verified live" leg can never be satisfied today.

### BR-12 Notification surface and scope — APPROVED 2026-10-15
The **dashboard notification bell is the only approved alert surface**. No email,
Discord, SMS or other external channel is wanted or built.

The bell carries **one** notification type, `high_priority_loss`, matching the
requirement sentence *"Send an alert when a high-priority ASIN loses the Buy Box."*
Possible Loss, Historical Signal, Recovery, Data Stale, Publication Failed and
Processing Errors are **not alerts**. They are still derived on every run into
`04_DATA/notification_diagnostics.json` for the operator and must not be put back in
the bell; `automation/rebuild.py::validate` fails the build if they reappear.

Source freshness stays visible as ordinary data-quality information (the amber
banner, each row's Last Checked date, the footer), not as an alert.

### BR-13 Alert conditions as implemented in the dashboard — v005
`03_SCRIPTS/build_notifications.py` generates an alert only when **all** hold:

1. the ASIN is high-priority under an approved rule — `alerts.priority_rule()`,
   the project's single definition (BR-10: approved 2026-10-15 as
   `priority IN ('Scale','Fix Now')`, 1,730 ASINs staged)
2. previous reliable reading = **YES** (100%)
3. current reliable reading = **NO** (0%)
4. same seller account   } guaranteed by the row grain, and asserted
5. same marketplace      } (a row with either missing is rejected)
6. both readings dated, previous strictly earlier
7. the current reading is at most `EVIDENCE_MAX_AGE_DAYS` old and not flagged as
   conflicting

Condition 7 is what stops a stale historical signal raising an alert. The threshold
is currently **2 days** — the normal freshest state of a report that lands about a day
in arrears. **The number itself is an assumption, not an approved business rule**, and
is a single constant in `build_notifications.py` awaiting sign-off.

An alert carries a stable id hashed from type, ASIN, account, marketplace and both
report dates, so the same transition is never notified twice.

### BR-14 Historical evidence is not live ownership
Every alert is evidence of a change **between two report dates** in the Amazon Sales &
Traffic report. It is **not** a live listing check and must never be presented as
confirmed live ownership loss. Each card states its own as-at date and age, and the
panel states the basis. This restates BR-04 and BR-06 for the notification surface.

---

## 2. UNDEFINED — deliberately not implemented

### BR-07 The eight reason checks — PENDING
The requirement says *"Run checks 1 to 8 from Section 5 in order."*
**Section 5 contains that instruction, not the checks.** Exhaustive search found no such
list in the requirement document, either skill pack, or either database.

Consequence: `Official Reason = Unknown` on all 915 losses.
Proposal awaiting sign-off: `06_EVIDENCE/reason_rule_approval_request.md`.

**Do not invent these.** Live evidence shows the five sample labels would be wrong:
on `B083TNFR73` our offer was **£4.06 cheaper** and we still lost; internal stock and
listing status were wrong on 3 of 10 sampled ASINs.

### BR-08 Partial Buy Box threshold — PENDING
156 rows sit at `0 < pct < 100`. Collapsing them needs an approved cut-off
(8 are ≥ 90%, 148 below). Held at NOT VERIFIED.

### BR-09 "Suppressed" — PENDING
The requirement expects Active / Inactive / **Suppressed**. **No `Suppressed` value
exists in the source.** `DISCOVERABLE` is the nearest concept and is shown under its own
derived label rather than renamed.

### BR-10 High-priority ASIN — **APPROVED 2026-10-15**, list not yet staged
Source: `ph_dashboard.analytics_asinsegmentasin.priority`
(values: Scale, Fix Now, Quick Win, Growth Play, Maintain Selectively, Kill / Review).

**An ASIN is high-priority when `priority` is `Scale` or `Fix Now`.** Approved by the
project owner on 2026-10-15 and recorded in `automation/config.local.json`
(`priority_rule_approved` gate + `priority_rule` block with `approved_by` /
`approved_on`). No other segment value counts.

**ASIN list: STAGED 2026-10-15, 1,730 ASINs.** `ph_dashboard` has no DSN on this
machine — it is reachable only through the read-only Ledsone Database MCP tool — so the
list is a staged snapshot in `04_DATA/priority_asins.json`, written by
`03_SCRIPTS/stage_priority_asins.py`, the same pattern `ph_spine.json` already uses.
The snapshot was verified against the source: 1,730 ASINs,
`md5(string_agg(DISTINCT asin, ',')) = dba4b2602bb4440458e351dcfb9a0dd6`, matching the
database exactly (checked by `--expect-count` / `--expect-md5`).

**It is a snapshot, not a live read.** The daily automation reads the file; it cannot
query ph_dashboard itself. Re-stage it whenever the segmentation changes, or the alert
population silently drifts from the business's current view of priority.

Before it was staged, `priority_rule()` returned no ASINs and the dashboard said
*"High-priority ASIN list not yet loaded from the approved source"* — deliberately
different wording from the unapproved state, because one is a data gap and the other is
a missing decision.

A staged file whose `source` or `values` disagree with the approved rule is **refused**,
so a list built under a different rule cannot quietly become the alert population. An
empty staged list is also refused: it is indistinguishable from a failed query.

Wiring (2026-10-15): `automation/alerts.py::priority_rule()` is the single definition.
Both the alert engine and the dashboard notification builder call it, so approving the
rule — set the `priority_rule_approved` gate **and** supply `priority_asins` in
`automation/config.local.json` — makes alerts appear on the next daily rebuild with no
code or dashboard change. While it is unapproved the function returns no ASINs, the
bell count is **0** by construction, and the panel shows the neutral note
"High-priority alert criteria not configured."

On 2026-10-15, with the rule approved and the list staged, the dashboard-side funnel
measured: 20,821 rows → 943 current NO → 426 previous YES → 426 comparable → 219 within
the freshness limit → 71 high-priority → **71 alerts** (LEDSone 43 / DCVoltage 28;
UK 62 / DE 9; all as at 2026-10-13; all Reason `Unknown` because BR-07 is undefined).

### BR-11 Report window — ASSUMPTION
Newest report row within **7 days**. A reporting-lag allowance, not a business rule.
Measured: 7d covers 37.8%, 30d 57.5%, 90d 73.1%. Widening would make `Last Checked`
badly stale without fixing coverage.
