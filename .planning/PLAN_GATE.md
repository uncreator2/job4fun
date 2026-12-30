# Plan Verification Gate

- **Task**: Repair Auto-Appliers (`DEF-002` VietnamWorks, `DEF-003` CareerViet, `DEF-004` TopCV/Vieclam24h) & Clean False-Positive History Ledgers *(CareerLink Phase 2 remains BLOCKED pending CareerLink credentials/cookies)*
- **Certainty Tier**:
  - `vietnamworks/vnw_applier.py` modal `.vnw-popup-content`, inner `div[tabindex="0"]` privacy toggle, & verified `SUBMITTED`: `T2-WEB-GROUNDED` (`PROVEN`)
  - `careerviet/cv_applier.py` `#submit_login` auth, `CAREERVIET_ENV`/`env.txt` fallback, guest CAPTCHA guard, & verified `APPLIED_OK`: `T2-WEB-GROUNDED` (`PROVEN`)
  - `topcv/topcv_applier.py` & `vieclam24h/v24h_applier.py` post-submit confirmation tightening: `T1-VERIFIED-STANDARD` (`PROVEN`)
- **Spike / Evidence Status**: `PROVEN` (all reproduction spikes executed 2026-12-29 against live portals; see `.planning/ATTEMPTS.md` `ATT-045`)
  - **VNW**: Captured `.planning/spikes/vnw_debug_1.png` & `vnw_debug_2.png`; confirmed modal root `.vnw-popup-content` lacks `role="dialog"`, confirmed `chk[1]` (`Tôi đồng ý với Quy định bảo mật`) toggles `data-check-state` `"none" -> "checked"` only via inner `div[tabindex="0"]`.
  - **CareerViet**: Confirmed `POST /api/auth/jobseekers/login` -> `200 {"success":true}` via `#submit_login` (`task-11248`), captured `.planning/spikes/cv_apply_debug.png` showing authenticated `CVProfile` form, and extracted `22759-0844f596450f1bda.js` `applyJob` handler.
- **Host Profile Status**: `PROVEN` (`.planning/HOST_PROFILE.md`, `SAME-CONTEXT REVIEW`)
- **Ledger Status**: `.planning/DEFECTS.md`, `.planning/ATTEMPTS.md`

## Evaluation Criteria
1. `vietnamworks/vnw_applier.py`: Opens `.vnw-popup-content` deterministically, toggles `[data-check-state]` inner `div[tabindex]` and asserts `data-check-state == "checked"`, verifies submit button enabled + API/modal-close/applied-badge confirmation before returning `"SUBMITTED"`.
2. `careerviet/cv_applier.py`: Verifies authentication on `mykiemviec/jobapplied` and logs in cleanly via `CAREERVIET_ENV`/`env.txt` + `#submit_login` when expired; rejects guest CAPTCHA form; requires HTTP 200/201 / non-login redirect + no error dialog / `"đã"` button before returning `"APPLIED_OK"`.
3. `topcv/topcv_applier.py` & `vieclam24h/v24h_applier.py`: Eliminates unconditional false-positive fallback when modal fails or shows errors while keeping existing working submit flows intact.
4. `vietnamworks/applied_jobs_history.*` and `careerviet/applied_jobs_history.*`: Reconciled cleanly against live portal histories (`viec-lam-cua-toi` and `mykiemviec/jobapplied`) so unsubmitted false positives are removed and re-queued.
5. Dry-run live end-to-end validation (`--dry-run`) passes cleanly across all repaired appliers with zero crashes or regressions.

## Decision
**Decision: GO** (Applier Repair `DEF-002`, `DEF-003`, `DEF-004` + ledger reconciliation; CareerLink Phase 2 remains **HOLD/BLOCKED** pending user credentials/cookies)
