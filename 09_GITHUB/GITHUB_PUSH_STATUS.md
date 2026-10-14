# GITHUB PUSH STATUS — BBOX

**Verified by command on 2026-10-14. No push status is claimed without a real commit hash.**

---

## Repository

| Field | Value |
|---|---|
| Remote | `origin` → `https://github.com/technicaldigitweb-dev/BBCA.git` |
| Branch | `main` |
| Upstream tracking | `origin/main` — configured, no divergence |
| Repository root | `C:\Users\LED 222\Buy_Box_Check_Automation_Tharsi` |

## Commits — both pushed

| # | Commit | Message | Author | Pushed |
|---|---|---|---|---|
| 1 | `531cb38930427e92ca3f92eb7d8dd82fa1b977fd` | Initial BBCA project setup - Apirame | Apirame | yes |
| 2 | **`ad640a7`** | **Mini-AIOS structure, evidence registers and repo hygiene - Apirame** | Apirame | **yes** |

**Push confirmation (actual git output):**

```
To https://github.com/technicaldigitweb-dev/BBCA.git
   531cb38..ad640a7  main -> main
```

**Verification after push:**

```
$ git log --oneline -1 origin/main
ad640a7 Mini-AIOS structure, evidence registers and repo hygiene - Apirame

$ git status -sb
## main...origin/main          (no ahead/behind markers - in sync)

$ git status --porcelain
                               (empty - working tree clean)
```

## What `ad640a7` contains

36 paths: **28 added**, **2 modified**, **5 renames**, **1 removal from the index**.

| Change | Detail |
|---|---|
| New documentation folders | `00_PROJECT_CONTROL`, `01_REQUIREMENT`, `02_DISCOVERY`, `07_AUTOMATION`, `08_VALIDATION`, `09_GITHUB`, `10_HANDOVER`, `11_DAILY_STATUS`, `12_PROMPTS`, root `README.md` |
| Tooling | `gen_asset_register.py`, `check_links.py` — both re-runnable so the registers cannot drift |
| Renames (history preserved) | the four `buy_box_*.md` → `02_DISCOVERY/`, with every reference repointed |
| Modified | `.gitignore`, `06_EVIDENCE/live_listing_extraction_validation.md` |
| **Security fix** | `automation/config.local.json` removed from the index; `config.local.example.json` added |

**No Python file, dashboard or evidence file was moved or rewritten.**

## Security fix detail

`automation/config.local.json` was committed in `531cb38` carrying:

```json
{ "gates": { "publish_approved": true }, "publish_audience": [ ... ] }
```

No password, so not a credential leak — but it is an **operator-local override**, and
committing it meant anyone cloning the repository inherited an **open publish gate**. A
clone could have published to `ph_task` without the operator intending it, and
`automation/README.md` already stated the file was "not version controlled".

Fixed in `ad640a7`: removed from the index (kept on disk), added to `.gitignore`, and
`config.local.example.json` committed with **all seven gates `false`**, an empty
audience, and a note that no password belongs in the file.

Verified after commit: `git ls-files automation/config.local.json` → 0 ·
`git check-ignore` → ignored · file still present on disk · live gate still open for the
operator.

## Files excluded from Git

`__pycache__/`, `*.pyc`, `.venv/`, `.env*`, `*.db` / `*.sqlite*`, `*.log`,
`automation/state/`, `*.pem`, `*.key`, `*credentials*.json`, `*secrets*.json`,
`*token*.json`, **`automation/config.local.json`**.

Confirmed excluded: the SQLite history, run logs, the run lock, and the operator config.

## Secret scan

0 credential literals in tracked files (searched for `PGPASSWORD=`, inline
`password=`, `postgres://user:pass@`). Tracked files: 106 before this commit, now
includes the new documentation.

## Remaining repository question

`04_DATA` is **83 MB** and tracked, and grows with each run (`dashboard_rows_v002.json`
alone is 22 MB). The three dashboards add 8.5 MB. Worth deciding whether the large
generated datasets belong in Git or should be ignored and regenerated — they are all
reproducible from `03_SCRIPTS`. **Not changed here**, because excluding them would be a
judgement call about the repository's purpose, not a hygiene fix.
