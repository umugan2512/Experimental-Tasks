# Parameter progression across the wheel-shaping curriculum

How five training parameters — movement/response threshold, ITI, cue/stimulus duration,
cue-to-go delay, and hold-to-initiate (quiescence) — evolve within a session and carry across
sessions, through Stages 1-4 (`stage1_wheel_shaping` … `stage4_clicks_direction`). The former
Stage 5 (`stage5_resume_staircases`) was merged into Stage 4 on 2026-12-04 (per instruction): its
response-threshold and hold staircases now run in Stage 4.

## Stage numbering (since 2026-12-18)

The former Stage 5 was merged into Stage 4, so every later stage moved down by one. Stage 5 (longer
cue) now also includes easy two-sided clicks, which used to belong to the old Stage 8.

| New | Old | Content | Built? |
|---|---|---|---|
| 1 | 1 | Wheel shaping | yes |
| 2 | 2 | Turn-threshold staircase | yes |
| 3 | 3 | Sound-to-side association, fading aids | yes |
| 4 | 4 + 5 | Unaided trial; turn-threshold and trial-start-hold staircases; 0.5 s cue | yes |
| **5** | 6 (+ easy part of 8) | Cue lengthens from 0.5 s to the final cue, with easy two-sided clicks (gamma 1 / 0.8 / 0.65; at 0.5 s already in Stage 4 since 2026-12-22) | no |
| **6** | 7 | Silent memory delay between cue and dot | no |
| **7** | 8 | Harder gamma levels | no |
| **8** | 9 | Full psychometric set | no |

Task modules, state keys, VAL names and session folders keep their names (old data must parse):
`stage4_clicks_direction` is Stage 4; no `stage5_*` module exists any more.

All cross-session state lives in one JSON file per subject:
`AuditoryEvidenceAccum/subjects/<subject_id>/wheel_shaping_state.json`, read/written by
`session_state.StageState`. A key a later stage declares for the first time is seeded from its
own default; a key already on disk from an earlier stage carries forward untouched until a stage
that actually updates it runs. "Qualifying session" criteria differ by stage (see each section) —
Stage 1/2 count every completed trial, Stages 3/4 count only `main` trials with a genuine L/R
response (excluding warmup, aborts, and no-response trials).

## 1. Movement / response threshold

The wheel-turn amount (in degrees, as a fraction of `VAR_THRESHOLD_FINAL_DEG = 35`) required to
register a response.

| Stage | Within-session | Across-session |
|---|---|---|
| 1 | Fixed for the whole session. | Grows once per qualifying session (≥100 rewarded trials; same-day and Stopped sessions count too): `+0.02` fraction, ceiling `0.20` (Stage 2's own starting point). Starts at `0.10` (3.5°). |
| 2 | Per-trial `ThresholdStaircase`: `+0.10` after 20 consecutive successes, `-0.10` after 5 consecutive failures. Success = a rewarded turn; a debiasing-withheld turn is a failure (since 2026-11-02, so an animal stuck on one side gets an easier threshold). A NoMovement trial is neutral since 2026-11-05 (`record_neutral()`): it resets the success streak but never counts toward a step-down, and leaves a failure streak running. Ceiling `1.0`, floor `0.20` (Stage 2's start, `VAR_THRESHOLD_FLOOR_FRACTION`). | Persists `threshold_fraction` + both streak counters every session, so a streak survives overnight. **Side-biased day → half the threshold next day** (since 2026-11-03): the first Stage 2 session of a day starts at half the saved threshold, with both streaks reset, if ≥ 20% (`VAR_BIAS_DAY_WITHHELD_TRIGGER`) of the previous Stage 2 day's turns were withheld (`session_csv_parser.previous_day_withheld()`). Runs once per day (`bias_day_checked`), saved immediately. VALs: `PREV_DAY_DATE`, `PREV_DAY_WITHHELD_FRACTION`, `THRESHOLD_BIAS_HALVED`, `THRESHOLD_START_BEFORE_HALVING_DEG`. **Day-start minimum 12.5°** (since 2026-11-05, `VAR_DAY_START_MIN_THRESHOLD_DEG`): the same once-a-day check raises a saved threshold below 12.5° up to it (streaks reset, `THRESHOLD_DAY_START_RAISED`), biased day or not, and halving never goes below it. Not applied on a subject's first Stage 2 day (no previous Stage 2 day: Stage 1's 7° hand-off stands). **Both only on a subject's first 3 Stage 2 days** (since 2026-11-06, `VAR_DAY_START_RULE_DAYS`, `session_csv_parser.protocol_days_before()`, VAL `STAGE2_DAY_NUMBER`); **From day 4 on, a day steps up** (since 2026-11-09): never halved, the first session starts at max(saved threshold, the previous day's peak `THRESHOLD_DEG`) + `DAY_START_STEP_FRACTION` (0.10 = 3.5°), ceiling 1.0, streaks reset (`later_day_start_fraction()`, `day_max_threshold_deg()`; VALs `PREV_DAY_MAX_THRESHOLD_DEG`, `THRESHOLD_DAY_START_STEPPED`). The within-session floor stays `0.20` (7°). |
| 3 | Frozen — read once at session start, never updated. Stage 3's reserve asymmetric threshold (see "Stage 3" below) would scale it per side, but is turned off since 2026-12-14. | Passthrough only. If a subject somehow skipped Stage 2, Stages 3/4 fall back to `staircase.THRESHOLD_FRACTION_DEFAULT` = `1.0`. |
| 4 | **Since 2026-12-04** (the former Stage 5 merged into Stage 4, per instruction): the *same* `ThresholdStaircase` as Stage 2, every session, continuing from whatever Stage 2 left: `+0.10` per 20 responses in a row (correct or not), **since 2026-12-18 (D4) it never steps down**: a timeout, a premature turn (cue/jitter abort, `pre_dot`) or `DotTimeout` only breaks the run of 20 (`step_down=False`; until then `-0.10` per 5 in a row without a response, so a session ending on 10 timeouts could never pass the gate). Re-armed between trials (inside `stream.paused()`) when it moves; the dot gain follows it. `RESPONSE_THRESHOLD_DEG` per trial. Until 2026-12-04 it was frozen in Stage 4 and ran in Stage 5 on alternate sessions (Tag B). | Persists `threshold_fraction` + both streak counters. Target **and ceiling** `0.90` (`STAGE4_RESPONSE_THRESHOLD_FINAL_FRACTION`, 31.5°; it can never come back down, so it must not step past it); a start above 0.90 is kept. Floor 0.20 as a guard. **Start check** (2026-12-18): a saved value below 0.50 of final or 20° stops the session before Bpod connects, and so does an active Stage 3 right-turn override (UM002). |

## 2. ITI (inter-trial interval)

The correct/no-response-path wait before the next trial. (Error and abort trials get their own
fixed windows — see "Punishment and error/abort ITIs" below.)

| Stage | Within-session | Across-session |
|---|---|---|
| 1 | Fixed `0.5s`. | Never changes. |
| 2 | Fixed for the whole session. | Grows once per qualifying session (≥100 rewarded trials; same-day and Stopped sessions count too): `+0.3s` since 2026-12-04 (per instruction; `+0.1s` before), ceiling `1.5s`. |
| 3 / 4 | **Fixed `VAR_ITI_S = 1.5s`** (Stage 2's final value), error ITI fixed `7.0s` -- and since 2026-12-18 a response timeout gets the error ITI too (`NoResponse` → `IncorrectITI`, VAL `NO_RESPONSE_ITI_S`; it was the 1.5s `ITI`), per instruction, so waiting out the response window is as costly as a wrong turn (since 2026-11-19 in Stage 3, 2026-12-04 in Stage 4; `4.0s` from 2026-11-11, spec A2). The Stage 3/4 staircase (1.5 → 3.0s on correct streaks) is gone: it cut the reward rate for good performance and shrank the error/correct contrast from 2.7× toward 1.33× while direction was being learned. | Read only: a saved `iti_s` above 1.5s (from that ramp) is registered as `ITI_RESET_FROM_S`. Stages 3-4 never write `iti_s` or its streak counters (Stage 1/2 own them). |

The correct-trial ITI starts at the first lick: `Consumption` ends on the first `Port1In` or after
3.0s. Harmless for training, but ITI-locked analyses must use the logged state times.

## 3. Cue / stimulus duration

The auditory click-train duration.

| Stage | Within-session | Across-session |
|---|---|---|
| 1 / 2 | No auditory stimulus. | — |
| 4 | **Fixed `0.50s`** since 2026-12-18 (D8, `VAR_STIM_DURATION_S` = `staircase.STAGE4_CUE_S`, Stage 4 only; 0.35s before). Two-sided clicks once the hold is reliable, since 2026-12-22 (see "Stage 4: two-sided clicks" below); before that one-sided, clicks only during the cue (at least one on its side inside 0.5s); `N_CLICKS_CUE_L/R`, `CLICK_STOP_S` (≤ 0.5), `N_CLICKS_PLAYED` and the psychometric use the 0.5s window. The dot comes 0.55–0.75s after sound onset. | `stim_duration_s` is saved as 0.50; arriving from Stage 3 at 0.35 is logged once as `STIM_DURATION_CHANGED_FROM_S` (not a reset). |
| 3 | **Fixed `0.35s`** (`staircase.CUE_DURATION_S`, since 2026-11-11, spec A6/B3): Ott et al. 2024's stimulus duration, ~7 clicks at 20Hz instead of 5. The Stage 3/4 cue staircase (0.25 → 2.0s) is gone: it added a second change while direction was being learned, and with one-sided clicks only added same-side clicks. Every trial's train has at least one click on its side inside the window (`click_train_v2.draw_trial_clicks_with_cue()`, `STIM_RESAMPLES` when it redrew). Stage 3's train keeps playing after the window (the click tail, see "Stage 3" below). | Read only: a saved `stim_duration_s` other than 0.35s is registered as `STIM_DURATION_RESET_FROM_S`; never written. Cue extension is its own stage (Stage 5, not built). |

## 4. Cue-to-go delay ("Tag A", `DelayPeriod`)

The gap between the cue ending and the response window opening.

| Stage | Within-session | Across-session |
|---|---|---|
| 1 / 2 | N/A — no cue, no delay period. | — |
| 3 | **None since 2026-12-16** (`STAGE3_RULES`): the delay was not intended at this stage. The only wait between cue and dot is the dot jitter (§5). Until then: a fresh uniform draw every trial, `[0.1s, 0.2s]`. | — |
| 4 | **None since 2026-12-18** (D1, `STAGE4_RULES`): `DelayPeriod` and `VAR_DELAY_DURATION_*` are gone; the only wait between cue and dot is the dot jitter (§5). Until then: a fresh uniform draw every trial, `[0.1s, 0.2s]`. | — |
| 5 | None. | — |
| 6 | The silent memory delay: 0 → `FINAL_DELAY_S` (0.5s) in 0.1s steps (see "Stages 5-8" below). Not built. | — |

No stage before Stage 6 may wait between the cue and the dot other than the 0.05–0.25s jitter (Dr. Mugan's decision, 2026-12-18). There is no
delay-staircase class anywhere in this codebase yet.

## 5. Hold-to-initiate (quiescence)

How long the wheel must sit still before a trial can start. `current_s` (q) is the **scale of
a truncated exponential draw**, not a fixed duration (since 2026-11-11, spec A1): the per-trial
hold is Exponential(scale `0.636·q`) truncated to `[0.727·q, 1.273·q]`
(`staircase.draw_quiescence_hold()`, inverse-CDF), mean ≈ `0.96·q`. At q = 0.55 that is IBL's own
hold (iblrig: `0.2 + truncated_exponential(0.35, 0.2, 0.5)`, i.e. 0.4–0.7s, mean 0.53s); at
q = 0.1 it is ~0.073–0.127s. The old `clip(Exponential(q), 0.1, 0.25)` put ~70% of trials exactly
on a bound. VALs: `QUIESCENCE_DUR_S` (the drawn hold), `QUIESCENCE_SCALE_S` (q).

| Stage | Within-session | Across-session |
|---|---|---|
| 1 | Fixed `0.1s` (100ms). | Never changes. |
| 2 | Fixed `0.1s` **until** a one-way latch unlocks it: the first time, within any Stage 2 session, the movement-threshold staircase (§1) steps *up* at least once (checked every trial, not just start-vs-end of session — a session that steps up and later back down still counts). Once unlocked, that same session still runs on the fixed 0.1s; staircasing begins the **next** session. | Persists `quiescence_unlocked` (one-way, never reset), and once unlocked, persists `quiescence_s` + both streak counters. |
| 2 (post-unlock) / 3 | Per-trial `QuiescenceStaircase`: `+0.025s` after 20 consecutive clean holds (zero resets), `-0.025s` after 5 consecutive holds with at least one reset. Floor `0.1s`, **ceiling `0.25s` in Stages 2-3** (`STAGE234_QUIESCENCE_CEILING_S`, spec B10: one new demand per stage, so q can't climb while the click → side rule is learned). | Continuous across Stage 2 → 3 → 4 once unlocked — one ramp, not three. A subject that somehow skips Stage 2 entirely falls back to the fixed `0.1s` in Stage 3/4 rather than crashing. |
| 4 | **Since 2026-12-04** (per instruction, the former Stage 5 merged in): the *same* persisted staircase, every session, up to the IBL ceiling **`0.55s`** (`STAGE4_QUIESCENCE_CEILING_S`): **`+0.05s`** (since 2026-12-18, D2, `STAGE4_QUIESCENCE_STEP_UP_S`; `+0.025s` before) per **10** consecutive clean holds (`STAGE4_QUIESCENCE_SUCCESSES_TO_STEP_UP`), and it **never steps down** — a broken hold only restarts the count (`step_down=False`). 0.25 → 0.55s is 6 steps, at least 60 clean holds (drawn holds 0.40–0.70s at the end). A subject whose hold staircase Stage 2 never unlocked starts it in Stage 4 at 0.25s (`QUIESCENCE_STARTED_IN_STAGE4`). (Until 2026-12-04: 0.25s cap in Stage 4; Stage 5 ran 20-up/5-down to 0.55s on alternate sessions.) | At final values the enforced stillness is ≈ 0.55 (quiescence) + 2.0 (`FINAL_CUE_S` 1.5 + `FINAL_DELAY_S` 0.5, from Stage 6) + 0.15 (mean jitter) ≈ 2.7s. |

**The dot-onset jitter J1 (0.1-0.2s) is added on top of this, and is part of the hold
requirement, not a separate delay after it** (since 2026-10-22). The dot may only appear after
quiescence, and the wheel is zeroed the moment it does:
- Stage 1/2: the actual per-trial hold is `quiescence + J1` (`QUIESCENCE_HOLD_S`). The dot appears
  the instant the trial's first state starts.
- Stage 4 (since 2026-12-18): the same dot jitter as Stage 3 below, U(0.05, 0.25)s minus the paint
  lag, guarded by the cue's wheel-abort thresholds, the stillness check and the `DotOn` abort
  events (premature turns as Stage 3). Until then J1 U(0.1, 0.2)s after a 0.1–0.2s delay.
- Stage 3 (since 2026-12-16, per `stage3_dot_jitter` spec): the **dot jitter** U(0.05, 0.25)s
  (`VAR_DOT_ONSET_JITTER_MIN/MAX_S`, fixed for every mouse and session, never staircased) follows
  the cue directly, with no delay. `DotOnsetDelay`'s timer is the drawn jitter minus
  `VAR_DOT_PAINT_LAG_S` = 0.043s (measured median, end of the cue machine → dot on screen), so the
  cue end → dot time is the drawn jitter: the dot appears 0.40–0.60s after cue onset (median 0.50;
  0.61–0.81 before). `DOT_ONSET_JITTER_S` (drawn, every trial) and `DOT_ONSET_JITTER_ACTUAL_S`
  (dot onset − `DotOnsetDelay` start, host clock). The 10° abort limit ends with the cue machine;
  the ~43ms after it are covered by `DotOn` (both 10° abort events and both response crossings →
  `MovedBeforeDot`) and by the PC's **stillness check**: when `DotOn` asks for the dot, a wheel
  that moved > 2.0° over the last 100ms (`VAR_PRE_DOT_STILL_DEG`/`_WINDOW_S`, USB zeros removed,
  each sample step folded into ±180°) gets no dot and `PC_NotStill` → `MovedBeforeDot`
  (`PRE_DOT_MOVEMENT_DEG`). The dot is the go cue: any crossing from its onset is the choice
  (`WheelDotPeriod`, the whole 5s window). A 150ms early-turn guard (`EarlyTurn`/`WheelResponse`)
  ran briefly on 2026-12-16 and was removed the same day (per instruction: a turn after the dot is
  never punished). Response time = crossing − `WheelDotPeriod` start.

The staircased value above, and the `n_breaks == 0` clean-hold criterion, are unchanged: in Stage
1/2 a break during the J1 part counts as a break like any other. J1 is the jitter between the end of
the delay and dot onset; the dot is the go cue (the LED is a punishment signal only).

**J2, threshold crossing → dot offset, is `0.3–0.6s` in every stage** (since 2026-11-11, spec A5;
was 0.4–0.9s), one window for both outcomes, from one constant
(`staircase.DOT_DISAPPEAR_MIN_S/MAX_S`). The 0.3s floor keeps the offset transient out of the
first few hundred ms after the crossing. Logged: `DOT_DISAPPEAR_JITTER_S` (drawn) and
`DOT_CLEAR_TIME` (painted); the audit checks the painted offset lands within 50ms of the draw.

**Tag B is gone** (2026-12-04): the former Stage 5 allowed only one of {response threshold,
quiescence} to tighten per session. With it merged into Stage 4, both staircases run in every Stage 4
session (per instruction).

## Side-bias withholding (Stage 2 only)

`DirectionRatioTracker` (`direction_tracker.py`): the right-turn fraction over the last 40
movement directions (rewarded or withheld turns; no-movement trials don't count), recency-weighted
(half-Gaussian, `DIRECTION_RATIO_SIGMA = 8`, so ~10 effective trials, plus 2 neutral
pseudo-trials). Outside 30-70%, reward is withheld on the over-used side. From a balanced history
a same-side run is withheld after ~6 turns. Stage 1 and Stages 3-4 don't use it.

| Within-session | Across-session |
|---|---|
| Recomputed every trial. No withholding until 10 directions are known (`DIRECTION_RATIO_MIN_TRIALS`), counting the carried-over ones. `DIRECTION_RATIO` logs the weighted value, `DIRECTION_RATIO_FLAT` the unweighted one. | The last 40 directions persist as `recent_directions`, so withholding is live from trial 1 for an animal with Stage 2 history. `DIRECTION_HISTORY_SEEDED` logs how many were carried over. **Sigma grows +2 per day from Stage 2 day 4, ceiling 20** (since 2026-11-09, state `direction_sigma`, VAL `DIRECTION_SIGMA`, `grow_direction_sigma()`). Withholding then starts later in a run (6 same-side turns at sigma 8, 12 at sigma 20), and recovering from a long run takes more opposite turns (after 30: 3 at sigma 8, 7 at sigma 20). |

Before 2026-11-02 the window started empty every session and withholding waited for 40 trials of
that session, so UM001 (`20261102-160353`) got 22/22 left turns rewarded. The flat (unweighted)
ratio then let UM001 (`20261102-161142`) oscillate between long runs (R×31, L×29, …), each
rewarded for ~16 trials before the ratio left the band.

## Side debiasing (Stages 3-4)

Hu et al. (2009), `debiasing.HuDebiaser` (since 2026-11-11, spec B2; replaced "after an error,
re-present the same side with p = 0.80", which paid a lose-shift animal 62% without listening):
- e_R, e_L: half-Gaussian (sigma 20) error rates over the last 40 right / left trials.
- p_R = clip(√e_R) / (clip(√e_R) + clip(√e_L)), √ clipped to 0.15–0.85.
- f_R: the empirical right fraction (sigma 60, last 60 trials). Draw right with 0.5·p_R if
  f_R > p_R, else 0.5·(1 + p_R); 50/50 on an exact tie.
- Simulated: an always-right agent earns ~16%, win-stay/lose-shift ~49%.

| Within-session | Across-session |
|---|---|
| Recomputed before every fresh draw; records every responded trial except Stage 3's correction trials. **Stage 3 also records a response timeout as an error on its side** (since 2026-12-17, per instruction, `stage3_scaffold.debiaser_entry()`, `STAGE3_RULES='2026-12-17'`): an animal that freezes on one side's trials counts in that side's error rate and in the side fraction, instead of vanishing from both (which kept offering the frozen side: ~91% of trials for a mouse that always freezes on R and is perfect on L, now ~84%; ~79% → ~61% at 75% correct on L). A timeout is still not a choice: not in accuracy, the regression or the warm-up, and no correction trial follows it. Aborts and `DotTimeout` stay out. **Stage 4 does the same since 2026-12-18** (D6, `STAGE4_RULES`). There is no abort re-offer any more (since 2026-12-22, per instruction, Stages 3 and 4): after an abort the next trial is an ordinary draw; until then the same side came again (`TRIAL_TYPE='repeat'`). VALs `P_RIGHT_TARGET` (p_R), `P_RIGHT_DRAW`, `E_RIGHT`, `E_LEFT`, `F_RIGHT_EMPIRICAL`. | The last 200 responded trials persist as `hu_debias_history`, shared by Stages 3-4. Stage 2's `DirectionRatioTracker` is a separate mechanism. |

## Stage 3: fading scaffolds (since 2026-11-11, spec A7)

Random sides from the Hu debiaser from trial 1, no side blocks: within a block the last rewarded
side predicts the next as well as the clicks (win-stay/lose-shift scored 93–98% without
listening). Two aids fade one step per **qualifying session**: ≥ 100 responded main trials,
**premature rate** < 30% (every premature trial — cue/jitter abort, `pre_dot` — over
**main-trial attempts only**, no warm-up or correction trials, `PREMATURE_RATE_MAIN`, since
2026-12-22 per instruction; over all attempts, `PREMATURE_RATE`, still logged and still the
abort-flash rule's figure, from 2026-12-16; the wheel-abort rate before that),
click-weight criterion met (`stage3_scaffold.py`).

| Step | `P_CORR` (correction trials) | Click tail until |
|---|---|---|
| 0 | 0.8 | the crossing / timeout / abort |
| 1 | 0.4 | same |
| 2 | 0.2 | **the end of the 0.35s cue** (`'cue_end'`, since 2026-12-16: the train is only the cue, silent through the jitter and the response; it played until dot onset as `'dot_onset'` before) |

Shortened on 2026-12-04 (per instruction) from 0.8/0.6/0.4/0.2/0/0 (tail until the crossing through
step 4, 2 qualifying sessions at step 5). A saved step keeps its number, so UM001's step 1 went
from 0.6 to 0.4; a saved step past 2 is clamped to 2.

| Within-session | Across-session |
|---|---|
| After an error the next trial repeats the side with p = `P_CORR`, fresh clicks (`TRIAL_TYPE='correction'`); correction trials are left out of accuracy, the regression, the sub-chance stop and the debiaser. Steps 0–1 (`'crossing'`): the click train (generated for cue + longest jitter + response window + 0.1s, 5.7s) keeps playing until the state that ends the trial sends the one HiFi STOP (`Reward`, `ErrorConsumption`, `NoResponse`, `DotTimeout`, `MovedBeforeDot`; `CueComplete` never does). Step 2 (`'cue_end'`): the train is the 0.35s cue, no STOP in the choice machine, `CLICK_STOP_S` = min(actual stop, 0.35). `WheelAbort` always stops it. `CLICK_STOP_S`, `N_CLICKS_PLAYED`, `N_CLICKS_CUE_L/R` (0.35s window). VALs `FADE_STEP`, `P_CORR`, `CLICK_TAIL_MODE`, `ASYM_STEP`. | `stage3_progress`: +1 step per qualifying session; 2 consecutive sessions with click z < 1 step back one, **except at step 2, which never steps back** (since 2026-12-16: a printed warning and `STAGE3_LOW_Z_WARNING` instead); advance to Stage 4 after **2 consecutive** qualifying sessions at step 2 (since 2026-12-16; 1 from 2026-12-04) (`STAGE3_QUALIFYING`, `FADE_STEP_NEXT`, `STAGE3_ADVANCE_READY`). **Reserve, asymmetric threshold**: never met the criterion by the end of session 4 at step 0 → the correct turn needs 40% of the threshold and the wrong turn 130%, fading to symmetric over 4 qualifying sessions (0.40/0.55/0.70/0.85, 1.30/1.225/1.15/1.075) before step 1; once only. **Turned off since 2026-12-14** (`stage3_scaffold.RESERVE_ASYM_ENABLED = False`, per instruction): UM002's first session with it (`20261214-140928`) had the correct turn at 14° while the dot gain stays sized to the nominal 35°, so the dot stopped ~40% of the way to the screen edge. A saved `asym_step` is ignored and cleared at session end. Still never met by session 8: `STAGE3_FLAG_CHECK_SPEAKERS` (check speaker lateralisation and level at head position). |

## Stage 4: two-sided clicks (since 2026-12-22, per instruction)

"Clicks from both sides ... relatively simple high gamma values ... after hold to initiate has been
reached with good fidelity." `STAGE4_RULES='2026-12-22'`. Since 2026-12-23 (`STAGE4_RULES='2026-12-23'`,
the user's `stage4_gamma_mix_for_claude_code.md`) the mix is graded and the gate uses gamma 1 (below).
The gamma mix planned for Stage 5 now starts here, in Stage 4.

| Within-session | Across-session |
|---|---|
| Off: every trial gamma 1, built exactly as before. On: **main trials draw gamma 1 / 0.8 / 0.65 from the session's mix step** (`staircase.STAGE4_GAMMA_MIX_STEPS`, `draw_stage4_gamma()`: 0.60/0.25/0.15, then 0.50/0.30/0.20, then one third each); warm-up trials stay gamma 1. Gamma = (rR − rL)/(rR + rL) at 20 Hz total (gamma 0.8: 18 vs 2 Hz, level `G80`, added to `click_train_v2` outside `DIFFICULTY_ORDER`; gamma 0.65: `G65`). **Honest trains**: a two-sided train is redrawn until its correct side has at least 2 more clicks inside the 0.5s cue (`STAGE4_HONEST_MARGIN`; ~1% of draws at 0.8, ~5% at 0.65), `N_REDRAWS`. The next main trial's gamma is drawn before its clicks are built in the ITI (trap D1); a prepared train with the wrong gamma (the warm-up's end) is rebuilt in `WaitQuiescence` (`AUDIO_GAMMA_MISMATCH`). VALs `GAMMA` per trial (signed, + = right, since 2026-12-23); `TWO_SIDED_ON`, `STAGE4_GAMMA_LEVELS`, `STAGE4_GAMMA_MIX`, `GAMMA_MIX_STEP` per session; at the end, per level g = 100/80/65: `MAIN_TRIALS_GAMMA_g`, `ACCURACY_GAMMA_g`, `PREMATURE_RATE_GAMMA_g`, `MEDIAN_RT_GAMMA_g`, plus `ACC_GAMMA1`. **The gate's accuracy (> 70%) and the sub-chance stop use gamma-1 main trials only** (since 2026-12-23, B1/B3; all main trials 12-22). The Hu debiaser records every error (no level is below 0.65). In soak runs (`SOAK_ASSERTS=1`) the task asserts the played train's rates are the logged gamma's. The training log's "Gamma levels tested" column lists the |gamma| each session played (1 for every session before two-sided clicks). | Saved per animal as `two_sided_clicks_on`. Switched on for the NEXT session after a session with >= 100 attempts drawn at the 0.55s hold and >= 80% of them held without a break (`staircase.next_two_sided()`; `HOLD_TRIALS_AT_FINAL`, `HOLD_CLEAN_FRACTION_AT_FINAL`, `TWO_SIDED_NEXT`, `TWO_SIDED_REASON`). Never switched off. **Mix step** (since 2026-12-23, per instruction: easier gammas weighted higher, uniform as the criterion is met): saved per animal as `gamma_mix_step` (0 when two-sided clicks start); +1 for the next session after a session with >= 100 responded main trials and >= 20 responded gamma-0.65 main trials, >= 70% of them correct (`staircase.next_gamma_mix_step()`; `GAMMA_MIX_STEP_NEXT`, `GAMMA_MIX_STEP_REASON`). Never back. **Stage 4 is done only after a qualifying session with two-sided clicks at the uniform step.** |

## Stage 4: in-trial abort limit (since 2026-12-22, per instruction)

| Within-session | Across-session |
|---|---|
| Fixed for the session: `in_trial_threshold_deg`, **at least 12.5° in Stage 4** (since 2026-12-22, per instruction; `VAR_CUE_ABORT_THRESHOLD_MIN_DEG`, a saved 10° placeholder is raised at start and logged as `CUE_ABORT_THRESHOLD_RAISED_FROM_DEG`), the cue/jitter abort thresholds and `DotOn`'s abort events. The PC stillness check (2° within 100ms before the dot, `pre_dot`) is unchanged, so a turn just before the dot still aborts. Each early turn that crossed an abort threshold gets `ABORT_DIRECTION_CORRECT` (toward the correct side: the negative crossing for R clicks, positive for L). | Raised +2.5° for the next session when the early turns were controlled: >= 20 of known direction, >= 80% toward the correct side (`staircase.next_cue_abort_threshold()`), up to min(20°, response threshold − 5°). Never lowered automatically. VALs `ABORTS_DIR_KNOWN`, `ABORTS_CORRECT_DIR`, `CUE_ABORT_THRESHOLD_NEXT_DEG`, `CUE_ABORT_THRESHOLD_REASON`. |

## Stage 4: deliberate early turns count for the response threshold (since 2026-12-22, per instruction)

"The response threshold should rise even in cases where aborts happen deliberately." For the response-threshold staircase (+10% of final per 20 responses in a row, never down), a premature trial whose turn crossed an abort threshold **toward the correct side counts as a response** (the trial still aborts: 7s, fresh draw next). One toward the wrong side breaks the run. A movement of unknown direction (the PC stillness check just before the dot, 2° in 100ms) neither counts nor breaks it. Timeouts and `DotTimeout` still break it. VAL `STAIRCASE_COUNT` = response / break / skip per trial. Why: UM001's first Stage 4 session (`20261222-142931`) was 70% premature, 132 of 166 cue/jitter aborts toward the correct side; its longest run of real responses was 7, so the threshold never left 28°.

## Click-weight criterion (Stages 3 and 4)

`choice_regression.py`: logit P(R) = b0 + b_click·S + b_prev·C₋₁ + b_win·C₋₁·Rw₋₁, fitted at
session end on main responded trials (history from every responded trial), ridge-penalised so a
never-wrong animal gets a finite weight. Met if b_click > 0, z ≥ 3 and b_click > max(|b_prev|,
|b_win|). VALs `CLICK_WEIGHT`, `CLICK_WEIGHT_Z`, `PREV_CHOICE_WEIGHT`, `WIN_STAY_WEIGHT`,
`CLICK_WEIGHT_N`, `CLICK_CRITERION_MET`. S = the click side (±1) in Stage 3; in Stage 4 since
2026-12-23 (B4) the cue's right-minus-left click count scaled to unit SD over the fitted trials
(`fit_choice_regression(..., stim_key='click_diff')`), so harder gammas count as weaker evidence.
Stage 4 advances on > 70% correct at gamma 1, premature rate on main trials
< 20% (`PREMATURE_RATE_MAIN`, since 2026-12-18; all-attempts `PREMATURE_RATE` is logged separately)
**and** the criterion, plus both staircases at their finals, in one session.

## Warm-up (Stages 3-4)

At least 20 trials, then until the last 10 are ≥ 85% correct with ≤ 10 points between left and
right accuracy (over the last 20), at most 60 (`staircase.WarmupGate`, since 2026-11-11, spec B7,
after Pinto et al. 2018). `WARMUP_EXIT_REASON` ('criterion'/'cap') and `WARMUP_TRIALS`.

## Click attenuation (Stages 3/4)

−6dB for the first `VAR_CLICK_ATTENUATION_SESSIONS` (2) full sessions. Since 2026-11-11 a
session only counts down when it had ≥ 100 responded main trials, so a crashed or stopped-early
session doesn't use one up (spec B9).

## Session caps (Stage 1/2)

| Cap | Scope | Value |
|---|---|---|
| Trials attempted | per session | `VAR_TRIAL_CAP`: Stage 1 250, Stage 2 300 (since 2026-11-05) |
| Time | per session | 30 min |

Whichever comes first ends the session. The 1.5 mL daily water cap was removed on 2026-11-06
(per explicit instruction). Consumed water is still logged (`SESSION_WATER_CONSUMED_UL`,
`DAY_WATER_CONSUMED_UL`, `WATER_CONSUMED_EARLIER_TODAY_UL`); older sessions may show
`SESSION_END_REASON=water_cap`.

## Session stops (Stages 3-4)

Whichever comes first ends the session (`SESSION_END_REASON` in brackets):

| Stop | Value |
|---|---|
| Time (`cap_90min`, a label from before the cap was cut) | 45 min, shortened by an interrupted bout earlier the same hour |
| No trial started (`no_initiation_5min`; `no_initiation_3min` until 2026-12-18) | 5 min (3 min until 2026-12-18, per instruction). VAL `NO_INIT_TIMEOUT_S`. |
| Aborts in a row (`consecutive_aborts`) | 20. Every premature trial counts (cue/jitter abort, `pre_dot`; Stage 3 since 2026-12-16, Stage 4 since 2026-12-18); anything else resets it. |
| No choice (`no_choice_5min`, since 2026-12-18) | 5 min since the last correct or wrong choice; timeouts and aborts don't reset it. VAL `NO_CHOICE_TIMEOUT_S`. From 2026-11-18 to 12-17 this was `consecutive_no_responses`: 10 timeouts with no choice between them (aborts neither counted nor reset). Changed per instruction together with the timeout ITI below: at 12 s per timeout, 10 of them were only ~2 min. |
| Sub-chance accuracy (`subchance_accuracy`) | 3 consecutive 20-trial main blocks below 50% |
| Trials (`max_trials`) | 1000 |

The response-timeout stop came from UM001's first Stage 3 session (`20261118-161324`, stopped by
hand at 34 min): from minute 25 it mostly let the dot time out, mixed with the odd abort, and no
other stop could fire. With aborts neutral it would have ended at minute 26; had an abort reset
the count, it would never have fired.

## Punishment and error/abort ITIs (not staircased, any stage)

The LED + full-white-screen flash on errors and aborts (`VAR_ERROR_FLASH_S` = 0.5s since
2026-11-16, per instruction; 0.35s before; VAL `ERROR_FLASH_S`) is **deliberate**: bright light is
aversive and doesn't interfere with the auditory cues; there is no auditory error cue. On choice
trials it follows errors only, so it is confounded with the error outcome and must be its own
event regressor in any neural model.

**Stage 3 has no flash since 2026-11-19** (`VAR_PUNISH_FLASH = False`, per instruction: it
didn't help and hindered), and its error ITI is **7.0s** (was 4.0s); aborts still cost the error
ITI, so 7.0s too. `AbortPunish`/`ErrorPunish` stay in the machine as 0s states that send
SoftCode 3, the outcome marker the next trial's ITI audio upload waits for. `ERROR_FLASH_S`
is registered as 0 and `INCORRECT_ITI_S` as 7.0 (training-log columns `Error flash (s)`,
`Error ITI (s)`). **Stage 4 has the same since 2026-12-04** (per instruction): no flash, 7.0s error
and abort ITI. No built stage flashes any more. The bullets below describe Stage 4 before
2026-12-04 and Stage 3 before 2026-11-19; the flash code is still there behind `VAR_PUNISH_FLASH`.

- **Wrong-direction wheel turn** (Stages 3/4 only — Stages 1/2 have no correct-side concept at
  all): `ErrorConsumption` → `ErrorPunish` (0.5s flash) → `IncorrectITI` (fixed
  `VAR_INCORRECT_ITI_S = 4.0s`). Since 2026-11-11 (spec B8) `ErrorConsumption` lasts a per-trial
  U(0.7, 1.0)s (`ERROR_FLASH_DELAY_S`) and a lick no longer ends it: the flash used to come at the
  first lick or 0.5s, locked to lick onset and overlapping J2. 0.7s is 100ms after the latest dot
  offset.
- **Mid-cue wheel-movement abort** (Stages 3/4 only): `WheelAbort` → `AbortPunish` (0.5s
  flash) → `AbortITI` = `VAR_INCORRECT_ITI_S` (4.0s, since 2026-11-11, spec A4; was 1–2s, which
  made aborting the cheaper exit from a hard trial). `ABORT_ITI_S` per abort. Since 2026-12-22 the next trial is an ordinary draw (until then the
  same side was re-offered with fresh clicks, `TRIAL_TYPE='repeat'`).
- **Premature trials in the choice machine** (Stage 3 since 2026-12-16, Stage 4 since 2026-12-18): `MovedBeforeDot`
  (0s; the wheel wasn't still at dot onset, or crossed a 10° or response threshold in `DotOn`) →
  `PrematurePunish` → `PrematureITI`. Same cost as a wheel abort (a fresh side next since
  2026-12-22; the same side again, `TRIAL_TYPE='repeat'`, until then), counted toward aborts in a row, not in the debiaser, the regression or
  accuracy. `PREMATURE_TYPE` = `cue` / `jitter` (wheel aborts, also `ABORT_EPOCH`) / `pre_dot`.
- **Abort flash: off by default, switched on per animal** (Stages 3 and 4, since 2026-12-21, Dr.
  Mugan's decision; replaces "every Stage 3 abort flashes", 2026-12-16 to 12-21). Saved per animal as
  `abort_flash_on` (default off). At the end of every Stage 3/4 session with the flash off it is
  switched on for the next session if this session met the click-weight criterion
  (`CLICK_CRITERION_MET`: the animal listens) **and** `PREMATURE_RATE` ≥ 0.30 (it aborts a lot).
  Once on it stays on; only Dr. Mugan turns it off, by hand. `subject_overrides.py` may force it
  either way (`'abort_flash'`), beating the saved state: UM002 is forced off. Starting values:
  UM001 on (listening, ~30% premature, already had it), every other animal off
  (`ABORT_FLASH_INITIAL`, applied the first time a stage runs without a saved value). VALs
  `ABORT_FLASH_ON`, `ABORT_FLASH_S` (0 when off), `ABORT_FLASH_NEXT`, `ABORT_FLASH_REASON`.
  The premature trial itself is the same either way. When on: white monitor only, no LED, on
  every turn before the dot (`WheelAbort` in the cue/jitter,
  `MovedBeforeDot`). `AbortPunish`/`PrematurePunish` last `VAR_ABORT_FLASH_S` = 0.1s (0.5s until 2026-12-17, per instruction) and send
  SoftCode 4 (`SOFTCODE_ABORT_FLASH`; the render loop's `flash_white()` and the next trial's audio
  marker), then `AbortITI`/`PrematureITI` run the remaining 6.9s, so an abort still costs 7.0s
  (`ABORT_ITI_S` = 7.0, session VAL `ABORT_FLASH_S`). Wrong choices stay dark (`ErrorPunish` 0s,
  SoftCode 3). A turn after the dot is never punished as premature: the dot is the go cue. Until then `MovedBeforeDot` cost the 1.5s ITI and
  wasn't repeated, and a turn that started before the dot could be rewarded (38% of UM001's
  rewards on 12-14/12-15). `DotTimeout` (the PC didn't confirm the dot) is not premature.
- A plain timeout (`NoResponse`, no choice made at all) gets neither the punishment flash nor
  either of these — it proceeds straight to the normal ITI (§2).
- None of these durations are staircased or persisted — they're fixed per-stage constants.

## Per-animal overrides (`subject_overrides.py`)

One place for deviations that apply to a single animal; every other animal gets the normal
values, and the stage scripts take their normal code path for it.

**UM002 (since 2026-12-16, per instruction).** In Stage 3 it was 94–98% correct on L-click trials
(4 kHz) but 50–70% on R-click trials (10 kHz), with most of its response timeouts there, and only
~37% of its choices were right turns. Its Stage 2 turns already favoured the left turn (~65%).

| Change | Within-session | Across-session |
|---|---|---|
| Right-side clicks at **8 kHz** (was 10 kHz; one octave from the 4 kHz left clicks), Stages 3 and 4 | Fixed. `RIGHT_FREQ_HZ`, `CLICK_FREQ_OVERRIDE='R=8000'`. Needs an R / 8 kHz fit in `Calibration/calibrate_sound.py` on the rig; without one the stage refuses to start for UM002. | — |
| **No white-screen flash on aborts** (turns before the dot), since 2026-12-17; forced off in Stages 3 and 4 since 2026-12-21, so the per-animal switch-on rule never turns it on | The abort itself is unchanged: the trial ends, 7s (then an ordinary draw since 2026-12-22), SoftCode 4 still marks the outcome. `ABORT_FLASH_S=0`, `ABORT_FLASH_OVERRIDE='off'`. | Remove the override by hand to let the rule apply. |
| A smaller threshold for **every right turn** (raw negative rotary: the turn that moves the dot right, correct on R-click trials), Stage 3 only | Fixed per session: `RIGHT_TURN_THRESHOLD_DEG` (rotary slot 2 = −that; `LEFT_THRESHOLD_DEG` raw-sign VAL follows). The dot gets a separate gain per direction, so it reaches the screen edge at −`RIGHT_TURN_THRESHOLD_DEG` and at +35° alike (the full span both ways). | Starts at **15°**; **+5°** after a session with ≥ 100 responded trials and ≥ 40% of them right turns, correct or not (`RIGHT_TURN_FRACTION`, `RIGHT_TURN_GOOD_SESSION`, `RIGHT_TURN_THRESHOLD_NEXT_DEG`), capped at the normal threshold (35°), where the override stops applying. Persisted as `right_turn_threshold_deg`. |

UM002's saved `hu_debias_history` was cleared once on 2026-12-17 (per instruction: it held
hand-helped trials); its first session after that starts the debiaser from an empty history.

## Timing in every stage (Dr. Mugan's plan, 2026-12-18)

- **Trial-start hold:** the wheel must be still before the sound starts; breaking it only restarts
  the timer, no penalty. Each trial's hold is drawn between 0.727x and 1.273x a scale value, so a
  0.55s scale gives 0.40–0.70s (IBL).
- **Cue hold:** the wheel must stay within the in-trial abort limit from sound onset until the dot:
  at least 12.5° in Stages 3 and 4 (Stage 4 since 2026-12-22, Stage 3 since 2026-12-23, per
  instruction; 10° before; Stage 4: the limit
  rises when the early turns are controlled, see "Stage 4: in-trial abort limit" below). Breaking it
  is premature: the trial ends, 7s, then an ordinary draw (no same-side repeat since 2026-12-22).

| Stage | Trial-start hold (drawn) | Sound | Clicks | Silent delay | Dot jitter | Dot after sound onset |
|---|---|---|---|---|---|---|
| 3 | scale 0.25s (0.18–0.32s) | 0.35s | one-sided (gamma 1); click tail per fade step | none | 0.05–0.25s | 0.40–0.60s |
| 4 | scale 0.25 → 0.55s, +0.05s per 10 clean holds (to 0.40–0.70s) | **0.5s** | one-sided, cue only; gamma 1 / 0.8 / 0.65 once the hold is reliable | none | 0.05–0.25s | 0.55–0.75s |
| 5 | 0.40–0.70s | 0.5s rising to the final cue | gamma mix tied to cue length | none | 0.05–0.25s | up to final cue + 0.05–0.25s |
| 6 | 0.40–0.70s | final cue (1.5s) | Stage 5's final mix | 0 rising to 0.5s | 0.05–0.25s | 2.05–2.25s at the end |
| 7-8 | 0.40–0.70s | final cue (1.5s) | harder gamma levels | 0.5s | 0.05–0.25s | as Stage 6 |

Rules for every stage from 3 on:
- Clicks never play during the jitter or the delay, once a stage plays clicks only during the cue.
- **No delay anywhere before Stage 6** (Dr. Mugan's decision): no wait between cue and dot other
  than the 0.05–0.25s jitter. (Checked 2026-12-21: Stages 1 and 2 have no `DelayPeriod` or delay
  constant; Stage 3 has none since 12-16, Stage 4 none since 12-18.)
- Every premature trial costs 7s and is not used for accuracy, the regression or the debiaser.
  The next trial is an ordinary draw (since 2026-12-22; it re-offered the same side until then).
- **Final cue `FINAL_CUE_S = 1.5s`** (Dr. Mugan's decision, 2026-12-18: the practical minimum for
  fitting an accumulation model, to be revisited once mice reach it). One constant in
  `staircase.py`.
- **Final delay `FINAL_DELAY_S = 0.5s`** for now, one constant in `staircase.py`. It may later rise
  to 0.75s, which would keep the proposal's 2:1 ratio of cue region to delay region.

## Stages 5-8: the plan (not built)

### Stage 5: longer cue with easy two-sided clicks
- **Gamma** = (rR − rL) / (rR + rL), total rate 20 Hz. Gamma 1 = one-sided.
- **Cue steps:** 0.5, 0.75, 1.0, 1.25, 1.5s (up to `FINAL_CUE_S`). Up one step per qualifying
  session: ≥ 100 main trials, premature rate < 0.30, accuracy > 80% on main trials with
  gamma ≤ 0.8, and the click weight met using the **signed click difference** (right minus left
  clicks), not the side.
- **No automatic step back** (don't regress a mouse). After 2 sessions in a row with premature
  > 0.50, print and register a warning.
- **Gamma mix per session**, tied to the current cue length:

  | Cue | Gamma mix |
  |---|---|
  | 0.5 to < 0.75s | 50% gamma 1, 50% gamma 0.8 |
  | 0.75 to < 1.0s | one third each of 1, 0.8, 0.65 |
  | 1.0s to the final cue | 20% gamma 1, 40% gamma 0.8, 40% gamma 0.65 |

  Warm-up uses gamma 1 only. The cue and the mix never change in the same session; the cue drives
  the mix.
- **Honest trains:** redraw a train until the clicks played in the cue favour the correct side by
  at least 2 (under 2% of trials at these gammas). Log `N_REDRAWS`.
- **After an abort** the next trial is an ordinary draw (no re-offer since 2026-12-22).
- Stage 4 already plays two-sided clicks at 0.5s (gamma 1 / 0.8 / 0.65, graded from easy-weighted
  to one third each, honest trains, the gamma fixed before the clicks are built), so Stage 5 starts
  from the uniform mix.
- **Per trial:** `GAMMA`, `STIM_DURATION_S`, `N_CLICKS_CUE_L/R`, `N_REDRAWS`.
- **Prerequisite (trap D1 in `stage4_and_later_bugs.md`):** the next trial's clicks are built
  during the previous ITI from the side alone (`next_trial_audio`). Each trial's cue length and
  gamma must be fixed before its clicks are built.
- **Why the mix.** Ideal accuracy if listening stops at 0.15s vs at the full cue: gamma 1, 98% vs
  100%; gamma 0.8, 93% vs 100%; gamma 0.65, 87% vs 100% (cue ≥ 1s). With one-sided clicks a longer
  cue adds no information, so two-sided clicks make the longer cue worth listening to.

### Stage 6: silent memory delay
- The delay between cue end and the dot jitter rises from 0 to `FINAL_DELAY_S` (0.5s) in 0.1s
  steps, one step per qualifying session. Same gate as Stage 5.
- No clicks during the delay; the jitter stays 0.05–0.25s after it.
- **Later option (not part of the build):** once at the final delay, draw each trial's delay from
  a range (e.g. 0.3–0.7s), so that accuracy against delay length measures forgetting directly.

### Stage 7: harder sounds
- Add gamma 0.38, then 0.22, interleaved with the easy levels.
- **Open decision for Dr. Mugan** — which side is correct:
  1. the side with more clicks played (spec B5), or
  2. the generating side, with the honest-train redraw rule.

### Stage 8: full psychometric set
- Gamma ±0.05, 0.12, 0.22, 0.38, 0.65.
- First solve traps D2–D5 in `stage4_and_later_bugs.md`: the warm-up, the sub-chance stop, the
  regression and the debiaser all assume easy trials.

## Known quirks (not fixed here)

These are real, confirmed behaviors of the current code — documented so they're not mistaken for
bugs during a future change, and flagged in case they're worth revisiting on their own:

Resolved on 2026-11-11 and removed from this list: the former Stage 5 discarding the Stage 3/4 ITI
and cue ramps (both ramps are gone), the inconsistent `threshold_fraction` fallback, the attenuation
countdown on every session run, and the former Stage 5's quiescence gate already met on its first session
(Stages 2-4 now stop at 0.25s).

- **Qualifying-session criteria are not uniform**: Stage 1/2 count every completed trial; Stage
  3/4 count only `main` trials with a genuine L/R response. The number of qualifying sessions
  required to advance also differs: 2 (Stage 1), human-judgment-call (Stage 2 — no automatic
  "advance-ready" check exists), 1 at the last fade step (Stage 3), 1 (Stage 4, the last built
  stage; `STAGE4_ADVANCE_READY`). Stage 4's qualifying session also needs the response threshold
  at 90% and the hold at 0.55s.
- **Stage 3's click tail is a ≈5.75s stereo buffer at 192kHz (~4.4MB per trial)**, loaded between
  machines. Not yet measured on the rig: check it fits `hifi.max_samples_per_waveform` and time
  the load before the first animal runs Stage 3.
