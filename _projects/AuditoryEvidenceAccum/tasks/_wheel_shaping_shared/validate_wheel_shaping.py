# !/usr/bin/python3
# -*- coding: utf-8 -*-
"""
Offline validation of _wheel_shaping_shared's pure-Python pieces -- no Bpod/hardware involved, same
discipline as poisson_clicks_test/validate_trial_scheduler.py. Tests:
  1. ThresholdStaircase: step-up/step-down thresholds, ceiling/floor, counter-reset-on-opposite-outcome
  2. grow_iti()/decay_gain(): rates and ceilings/floors
  3. DirectionRatioTracker: rolling window, band detection, withhold logic
  4. StageState: save/load round-tripping, defaults on first run, merge-over-defaults
  5. stage2_simple_gates_met(): the three simple Stage 2 advancement gates
  6. Session merging: classify_trial()'s consumed-reward classification, group_sessions()'s
     merge-eligible-ending/same-protocol/gap-threshold rule, combine_group()'s field combination,
     and the stage-ordering helpers
  7. QuiescenceStaircase (unlocked as early as Stage 2): step-up/step-down, floor/ceiling, same
     shape as Section 1
  8. stage4_gates_met() (with the former Stage 5 staircase targets)
  9. debiasing.HuDebiaser: always-right and win-stay/lose-shift agents earn ~16% / ~50%
  10. session_csv_parser.STREAM_KEYS fix: repeated VAL rows (e.g. WHEEL_POS) are retained as a
      list, not collapsed to the last value -- the additions.txt T3 regression this guards against
  11. derive_intrial_threshold.py: sliding-window excursion percentile against a synthetic trace
      with a known injected value
  12. session_csv_parser._chain_already_used(): the live-session quota-reduction chaining logic
      (same merge-eligibility shape as group_sessions() above, but keyed on actual absence of a
      SESSION_END_REASON rather than the literal string 'completed')
  13. BoundedStaircase (Stage 3/4's shared stimulus-duration/ITI ramps) + next_alternating_value()
      (Stage 3's own same-day-unchanged/across-day-alternating tone-side rule)
  14. classify_trial()'s side = the crossing that TRIGGERED the outcome state (not the first one
      in the trial), plus TRIAL-BPOD-TIME parsing, fit_host_to_bpod(), wheel_samples_bpod_time()
      and trial_host_anchor() against a synthetic clock pair with known drift/offset
  15. TrialRunner/RotaryStream (no hardware): injected-stdin ordering, the non-blocking quiescence
      tracker, WHEEL_POS keepalive filling (no gaps across still periods / late flushes), the
      module->PC clock map's lower envelope, and exact Bpod-clock placement of 3-field WHEEL_POS rows
  16. pybpodapi's real Session under a concurrent VAL writer with install_session_lock() (the race
      that crashed session 20261023-120425 at trial 5), and struct export of 3-field WHEEL_POS rows
  17. IncrementalSessionParser (the live dashboard's parser) == parse_session_csv() on a file
      written in odd-sized chunks that split lines and a UTF-8 character across reads

Run with the pybpod-environment interpreter:
    /c/Users/2P-Behav/.conda/envs/pybpod-environment/python.exe validate_wheel_shaping.py
"""
import csv
import datetime
import os
import shutil
import sys
import tempfile

import numpy as np

import staircase
import session_state
import session_csv_parser
import debiasing
import derive_intrial_threshold
from direction_tracker import DirectionRatioTracker

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'records'))
import build_training_log   # noqa: E402 -- same-project import (_wheel_shaping_shared/ -> records/)

# ==================================================================================================
# Section 1: ThresholdStaircase
# ==================================================================================================

print("=" * 100)
print("Section 1: ThresholdStaircase")
print("=" * 100)

sc = staircase.ThresholdStaircase(current_fraction=0.20)
for _ in range(staircase.STAIRCASE_SUCCESSES_TO_STEP_UP - 1):
    sc.record_outcome(success=True)
below_step = abs(sc.current_fraction - 0.20) < 1e-9
sc.record_outcome(success=True)
stepped_up = abs(sc.current_fraction - 0.30) < 1e-9
print("  {0} consecutive successes: fraction unchanged (0.20): {1}".format(
    staircase.STAIRCASE_SUCCESSES_TO_STEP_UP - 1, below_step))
print("  {0}th consecutive success: fraction stepped up to 0.30: {1}".format(
    staircase.STAIRCASE_SUCCESSES_TO_STEP_UP, stepped_up))
reset_after_step = sc.consecutive_successes == 0
print("  consecutive_successes reset to 0 after stepping: {0}".format(reset_after_step))

sc2 = staircase.ThresholdStaircase(current_fraction=0.30)
for _ in range(staircase.STAIRCASE_FAILURES_TO_STEP_DOWN - 1):
    sc2.record_outcome(success=False)
below_step_down = abs(sc2.current_fraction - 0.30) < 1e-9
sc2.record_outcome(success=False)
stepped_down = abs(sc2.current_fraction - 0.20) < 1e-9
print("  {0} consecutive failures: fraction unchanged (0.30): {1}".format(
    staircase.STAIRCASE_FAILURES_TO_STEP_DOWN - 1, below_step_down))
print("  {0}th consecutive failure: fraction stepped down to 0.20: {1}".format(
    staircase.STAIRCASE_FAILURES_TO_STEP_DOWN, stepped_down))

sc3 = staircase.ThresholdStaircase(current_fraction=0.95)
for _ in range(staircase.STAIRCASE_SUCCESSES_TO_STEP_UP * 3):
    sc3.record_outcome(success=True)
ceiling_check = sc3.current_fraction <= 1.0 + 1e-9
print("  ceiling never exceeds 1.0 after many successes (final={0:.2f}): {1}".format(
    sc3.current_fraction, ceiling_check))

sc4 = staircase.ThresholdStaircase(current_fraction=0.5, consecutive_successes=10)
sc4.record_outcome(success=False)
reset_on_opposite = sc4.consecutive_successes == 0 and sc4.consecutive_failures == 1
print("  a single failure resets the success streak to 0 (not just decrements): {0}".format(
    reset_on_opposite))

# floor (Stage 2 passes 0.20 since withheld turns count as failures): step-downs stop there, and
# a value already below it is not raised
sc_floor = staircase.ThresholdStaircase(current_fraction=0.30, floor=0.20)
for _ in range(15):
    sc_floor.record_outcome(success=False)
sc_low = staircase.ThresholdStaircase(current_fraction=0.10, floor=0.20)
for _ in range(5):
    sc_low.record_outcome(success=False)
floor_ok = abs(sc_floor.current_fraction - 0.20) < 1e-9 and abs(sc_low.current_fraction - 0.10) < 1e-9
print("  floor=0.20: 15 failures from 0.30 stop at 0.20; a value below the floor stays: {0}".format(floor_ok))
# record_neutral() (Stage 2's NoMovement since 2026-11-05): blocks a step-up, never steps down,
# and leaves a running failure streak alone
sc_n1 = staircase.ThresholdStaircase(current_fraction=0.20)
for _ in range(staircase.STAIRCASE_SUCCESSES_TO_STEP_UP - 1):
    sc_n1.record_outcome(success=True)
sc_n1.record_neutral()
sc_n1.record_outcome(success=True)
sc_n2 = staircase.ThresholdStaircase(current_fraction=0.30)
for _ in range(staircase.STAIRCASE_FAILURES_TO_STEP_DOWN - 1):
    sc_n2.record_outcome(success=False)
sc_n2.record_neutral()
sc_n2.record_outcome(success=False)
sc_n3 = staircase.ThresholdStaircase(current_fraction=0.30, floor=0.20)
for _ in range(10):
    sc_n3.record_neutral()
neutral_ok = (sc_n1.current_fraction == 0.20 and sc_n1.consecutive_successes == 1
              and sc_n2.current_fraction == 0.20 and sc_n3.current_fraction == 0.30
              and sc_n3.consecutive_failures == 0)
print("  record_neutral: no step-up across it, failure streak survives it, x10 changes nothing: {0}".format(
    neutral_ok))
# steps are rounded, so the fraction (and the logged degrees) carry no float noise
sc_r = staircase.ThresholdStaircase(current_fraction=0.20)
for _ in range(staircase.STAIRCASE_SUCCESSES_TO_STEP_UP):
    sc_r.record_outcome(success=True)
for _ in range(staircase.STAIRCASE_FAILURES_TO_STEP_DOWN):
    sc_r.record_outcome(success=False)
rounded_ok = sc_r.current_fraction == 0.2 and repr(round(sc_r.current_fraction * 35, 3)) == '7.0'
print("  0.20 -> 0.30 -> 0.20 lands on exactly 0.2 (7.0deg logged): {0} ({1!r})".format(
    rounded_ok, sc_r.current_fraction))
section1_pass = (floor_ok and below_step and stepped_up and reset_after_step and below_step_down and
                  stepped_down and ceiling_check and reset_on_opposite and neutral_ok and rounded_ok)
print("Section 1 result: {0}".format("PASS" if section1_pass else "FAIL -- see checks above"))

# ==================================================================================================
# Section 2: grow_iti() / decay_gain() / grow_stage1_threshold()
# ==================================================================================================

print()
print("=" * 100)
print("Section 2: grow_iti() / decay_gain() / grow_stage1_threshold()")
print("=" * 100)

# +0.3s per qualifying session since 2026-12-04 (was +0.1s): 0.5 -> 0.8 -> 1.1 -> 1.4 -> 1.5
iti_after_9 = 0.5
for _ in range(3):
    iti_after_9 = staircase.grow_iti(iti_after_9)
iti_before_ceiling = abs(iti_after_9 - 1.4) < 1e-9
iti_after_10 = staircase.grow_iti(iti_after_9)
iti_at_ceiling = abs(iti_after_10 - 1.5) < 1e-9
iti_past_ceiling = staircase.grow_iti(iti_after_10)
iti_stays_at_ceiling = abs(iti_past_ceiling - 1.5) < 1e-9
print("  ITI after 3 sessions from 0.5s (expect 1.4s): {0:.2f} -- {1}".format(
    iti_after_9, iti_before_ceiling))
print("  ITI after the 4th session (expect ceiling 1.5s): {0:.2f} -- {1}".format(
    iti_after_10, iti_at_ceiling))
print("  ITI never exceeds the 1.5s ceiling on further growth: {0}".format(
    iti_stays_at_ceiling))

gain_after_9 = 3.0
for _ in range(9):
    gain_after_9 = staircase.decay_gain(gain_after_9)
gain_before_floor = abs(gain_after_9 - 2.1) < 1e-9
gain_after_10 = staircase.decay_gain(gain_after_9)
gain_at_floor = abs(gain_after_10 - staircase.GAIN_FLOOR_MULT) < 1e-9
gain_past_floor = staircase.decay_gain(gain_after_10)
gain_stays_at_floor = abs(gain_past_floor - staircase.GAIN_FLOOR_MULT) < 1e-9
print("  Gain after 9 sessions from 3.0x (expect 2.1x): {0:.2f} -- {1}".format(
    gain_after_9, gain_before_floor))
print("  Gain after 10th session (expect floor {0:.1f}x): {1:.2f} -- {2}".format(
    staircase.GAIN_FLOOR_MULT, gain_after_10, gain_at_floor))
print("  Gain never decays below the {0:.1f}x floor on further sessions: {1}".format(
    staircase.GAIN_FLOOR_MULT, gain_stays_at_floor))

# Stage 1's threshold growth -- session-level steps (NOT ThresholdStaircase's within-session,
# per-trial mechanism), same shape as ITI growth above.
threshold_after_7 = 0.05
for _ in range(7):
    threshold_after_7 = staircase.grow_stage1_threshold(threshold_after_7)
threshold_before_ceiling = abs(threshold_after_7 - 0.19) < 1e-9
threshold_after_8 = staircase.grow_stage1_threshold(threshold_after_7)
threshold_at_ceiling = abs(threshold_after_8 - 0.20) < 1e-9
threshold_past_ceiling = staircase.grow_stage1_threshold(threshold_after_8)
threshold_stays_at_ceiling = abs(threshold_past_ceiling - 0.20) < 1e-9
print("  Stage 1 threshold after 7 sessions from 0.05 (expect 0.19): {0:.2f} -- {1}".format(
    threshold_after_7, threshold_before_ceiling))
print("  Stage 1 threshold after 8th session (expect ceiling 0.20, Stage 2's own start): "
      "{0:.2f} -- {1}".format(threshold_after_8, threshold_at_ceiling))
print("  Stage 1 threshold never exceeds the 0.20 ceiling on further growth: {0}".format(
    threshold_stays_at_ceiling))

# session-level steps are rounded: no 0.9999999999999999 / 2.3999999999999995 in the state file
steps_rounded = (staircase.grow_iti(0.9) == 1.2 and staircase.decay_gain(2.5) == 2.4
                 and staircase.grow_stage1_threshold(0.16) == 0.18)
print("  grow_iti(0.9) == 1.2, decay_gain(2.5) == 2.4, grow_stage1_threshold(0.16) == 0.18 exactly: {0}".format(
    steps_rounded))
section2_pass = steps_rounded and (iti_before_ceiling and iti_at_ceiling and iti_stays_at_ceiling and
                  gain_before_floor and gain_at_floor and gain_stays_at_floor and
                  threshold_before_ceiling and threshold_at_ceiling and threshold_stays_at_ceiling)
print("Section 2 result: {0}".format("PASS" if section2_pass else "FAIL -- see checks above"))

# ==================================================================================================
# Section 3: DirectionRatioTracker
# ==================================================================================================

print()
print("=" * 100)
print("Section 3: DirectionRatioTracker")
print("=" * 100)

dt = DirectionRatioTracker()
neutral_start = dt.in_band() and abs(dt.right_fraction() - 0.5) < 1e-9
print("  neutral before any trials (0.5, in-band): {0}".format(neutral_start))

for _ in range(35):
    dt.record('R')
for _ in range(5):
    dt.record('L')
# weighted: the 5 most recent L turns outweigh the 35 older R turns, so R is no longer withheld
# (the flat ratio, 0.88, would still withhold R)
recent_l_counts = (dt.in_band() and not dt.should_withhold('R')
                   and dt.right_fraction() < 0.6 and dt.plain_right_fraction() > 0.85)
print("  35R then 5L: weighted ratio {0:.2f} follows the recent L turns, flat ratio {1:.2f}, R not "
      "withheld: {2}".format(dt.right_fraction(), dt.plain_right_fraction(), recent_l_counts))
n_more_l = 0
while not dt.should_withhold('L') and n_more_l < 40:
    dt.record('L'); n_more_l += 1
over_used_left = n_more_l <= 6 and dt.over_used_side() == 'L' and not dt.should_withhold('R')
print("  ...L over-used after {0} more L turns (<= 6), withhold L only: {1}".format(
    n_more_l, over_used_left))

dt2 = DirectionRatioTracker()
for i in range(40):
    dt2.record('R' if i % 2 == 0 else 'L')
balanced_in_band = dt2.in_band() and dt2.over_used_side() is None
print("  perfectly alternating 40 trials: in_band=True, over_used_side=None: {0}".format(
    balanced_in_band))

dt3 = DirectionRatioTracker(window=40)
for _ in range(50):
    dt3.record('R')
window_check = len(dt3._sides) == 40 and dt3.should_withhold('R')
print("  rolling window caps at 40 entries after 50 records: {0}".format(window_check))

# A run from a balanced history is withheld within a few turns, and a few opposite turns end it
# (20261102-161142: the flat 40-trial ratio let runs of ~16 through, and needed ~11 to recover).
dt_run = DirectionRatioTracker(history=['R', 'L'] * 20)
n_run = 0
while not dt_run.should_withhold('R'):
    dt_run.record('R'); n_run += 1
n_back = 0
while dt_run.should_withhold('R'):
    dt_run.record('L'); n_back += 1
run_ok = n_run <= 6 and n_back <= 3
print("  balanced history: R withheld after {0} R turns, back in band after {1} L turns "
      "(<= 6 / <= 3): {2}".format(n_run, n_back, run_ok))

# Before DIRECTION_RATIO_MIN_TRIALS directions are known, even an extreme ratio must NOT trigger
# withholding -- OUTCOME=Withheld fired as early as trial 2 when there was no gate at all.
dt4 = DirectionRatioTracker()
dt4.record('L')
one_trial_not_enough = not dt4.has_enough_trials() and not dt4.has_full_window()
one_trial_in_band = dt4.in_band() and not dt4.should_withhold('L') and not dt4.should_withhold('R')
print("  1 trial recorded: has_enough_trials()=False: {0}".format(one_trial_not_enough))
print("  1 trial, all-'L': in_band=True, no withholding on either side: {0}".format(one_trial_in_band))

# Fresh window (no earlier sessions): withholding starts after DIRECTION_RATIO_MIN_TRIALS (10).
dt5 = DirectionRatioTracker()
for _ in range(9):
    dt5.record('L')
still_no_withhold_at_9 = not dt5.has_enough_trials() and not dt5.should_withhold('L')
print("  fresh window, 9 trials all-'L': still no withholding: {0}".format(still_no_withhold_at_9))
dt5.record('L')
withholds_at_10 = dt5.has_enough_trials() and dt5.should_withhold('L')
print("  10th trial: has_enough_trials()=True, NOW withholds 'L': {0}".format(withholds_at_10))

# Seeded from earlier sessions: withholding is live from this session's first trial.
seed = ['R'] * 5 + ['L'] * 40          # 45 entries, oldest first; only the last 40 are kept
dt6 = DirectionRatioTracker(history=seed)
seeded_truncated = dt6.seeded_trials == 40 and dt6.history() == ['L'] * 40
seeded_withholds_first_trial = dt6.should_withhold('L') and not dt6.should_withhold('R')
print("  seeded with 45 earlier directions: keeps the last 40: {0}".format(seeded_truncated))
print("  seeded all-'L' window: withholds 'L' on trial 1: {0}".format(seeded_withholds_first_trial))
dt8 = DirectionRatioTracker(history=['L', 'None', None, 'R', 'x'])
seed_filters_junk = dt8.history() == ['L', 'R'] and DirectionRatioTracker(history=None).seeded_trials == 0
print("  seeding ignores anything but 'L'/'R' (and None history): {0}".format(seed_filters_junk))
import json as _json
dt9 = DirectionRatioTracker(history=_json.loads(_json.dumps(dt_run.history())))
seed_round_trip = dt9.history() == dt_run.history() and dt9.right_fraction() == dt_run.right_fraction()
print("  history() survives a JSON round trip: {0}".format(seed_round_trip))

section3_pass = (neutral_start and recent_l_counts and over_used_left and balanced_in_band and
                  window_check and run_ok and one_trial_not_enough and one_trial_in_band and
                  still_no_withhold_at_9 and withholds_at_10 and seeded_truncated and
                  seeded_withholds_first_trial and seed_filters_junk and seed_round_trip)
print("Section 3 result: {0}".format("PASS" if section3_pass else "FAIL -- see checks above"))

# ==================================================================================================
# Section 4: StageState
# ==================================================================================================

print()
print("=" * 100)
print("Section 4: StageState (save/load round-trip)")
print("=" * 100)

tmp_dir = tempfile.mkdtemp(prefix='wheel_shaping_state_test_')
try:
    defaults = {'gain_mult': 2.0, 'sessions_trial_count_history': []}

    s1 = session_state.StageState(tmp_dir, 'test_subject', defaults)
    first_run_defaults = s1.get('gain_mult') == 2.0 and s1.get('sessions_trial_count_history') == []
    print("  first-ever run gets defaults (no file on disk yet): {0}".format(first_run_defaults))

    s1.set('gain_mult', 1.62)
    s1.set('sessions_trial_count_history', [True, True])
    s1.save()
    file_created = os.path.exists(session_state._state_path(tmp_dir, 'test_subject'))
    print("  save() creates the state file: {0}".format(file_created))

    s2 = session_state.StageState(tmp_dir, 'test_subject', defaults)
    round_trip_ok = (s2.get('gain_mult') == 1.62 and
                      s2.get('sessions_trial_count_history') == [True, True])
    print("  a fresh StageState loads the saved values back: {0}".format(round_trip_ok))

    # A future code change adding a new default key shouldn't break loading an older, smaller file.
    defaults_with_new_key = dict(defaults)
    defaults_with_new_key['spout_position_mm'] = 0.0
    s3 = session_state.StageState(tmp_dir, 'test_subject', defaults_with_new_key)
    new_key_defaulted = s3.get('spout_position_mm') == 0.0
    old_keys_preserved = s3.get('gain_mult') == 1.62
    print("  loading an older file with a new default key added: new key defaults ({0}), old "
          "keys preserved ({1})".format(new_key_defaulted, old_keys_preserved))

    section4_pass = (first_run_defaults and file_created and round_trip_ok and
                      new_key_defaulted and old_keys_preserved)
finally:
    shutil.rmtree(tmp_dir, ignore_errors=True)

print("Section 4 result: {0}".format("PASS" if section4_pass else "FAIL -- see checks above"))

# ==================================================================================================
# Section 5: stage2_simple_gates_met()
# ==================================================================================================

print()
print("=" * 100)
print("Section 5: stage2_simple_gates_met()")
print("=" * 100)

all_met = staircase.stage2_simple_gates_met(trial_count=201, iti_s=1.5, direction_ratio_in_band=True)
print("  201 trials, ITI=1.5s, in-band: expect True: {0}".format(all_met))

exactly_at_cap = staircase.stage2_simple_gates_met(
    trial_count=200, iti_s=1.5, direction_ratio_in_band=True)
print("  exactly 200 trials (needs >=, since a session is now capped AT 200): expect True: "
      "{0}".format(exactly_at_cap))

trial_count_fails = staircase.stage2_simple_gates_met(
    trial_count=199, iti_s=1.5, direction_ratio_in_band=True)
print("  199 trials: expect False: {0}".format(trial_count_fails is False))

iti_fails = staircase.stage2_simple_gates_met(
    trial_count=250, iti_s=1.4, direction_ratio_in_band=True)
print("  ITI not yet at ceiling (1.4s): expect False: {0}".format(iti_fails is False))

ratio_fails = staircase.stage2_simple_gates_met(
    trial_count=250, iti_s=1.5, direction_ratio_in_band=False)
print("  direction ratio out of band: expect False: {0}".format(ratio_fails is False))

section5_pass = (all_met and exactly_at_cap and trial_count_fails is False and
                  iti_fails is False and ratio_fails is False)
print("Section 5 result: {0}".format("PASS" if section5_pass else "FAIL -- see checks above"))

# ==================================================================================================
# Section 6: Session merging -- classify_trial() consumed, group_sessions(), combine_group(),
# stage-ordering helpers
# ==================================================================================================

print()
print("=" * 100)
print("Section 6: Session merging")
print("=" * 100)


def _trial(states, events, vals=None):
    return {'states': states, 'events': events, 'vals': vals or {}}


config1 = session_csv_parser.PROTOCOL_CONFIG['stage1_wheel_shaping']

consumed_trial = _trial({'Reward': (1.0, 1.1, 0.1)}, {'Port1In': [1.05]})
outcome, _side, _dur, consumed = session_csv_parser.classify_trial(consumed_trial, config1)
consumed_true = outcome == 'rewarded' and consumed is True
print("  lick AFTER reward delivery -> consumed=True: {0}".format(consumed_true))

not_consumed_trial = _trial({'Reward': (1.0, 1.1, 0.1)}, {'Port1In': [0.5]})
_o, _s, _d, consumed2 = session_csv_parser.classify_trial(not_consumed_trial, config1)
consumed_false = consumed2 is False
print("  lick only BEFORE reward delivery -> consumed=False: {0}".format(consumed_false))

no_lick_trial = _trial({'Reward': (1.0, 1.1, 0.1)}, {})
_o, _s, _d, consumed3 = session_csv_parser.classify_trial(no_lick_trial, config1)
consumed_no_lick = consumed3 is False
print("  no lick at all -> consumed=False: {0}".format(consumed_no_lick))

not_rewarded_trial = _trial({'NoMovement': (1.0, 1.1, 0.1)}, {'Port1In': [1.05]})
_o, _s, _d, consumed4 = session_csv_parser.classify_trial(not_rewarded_trial, config1)
consumed_none_when_not_rewarded = consumed4 is None
print("  non-rewarded trial -> consumed=None: {0}".format(consumed_none_when_not_rewarded))

section6a_pass = (consumed_true and consumed_false and consumed_no_lick and
                   consumed_none_when_not_rewarded)


def _fake_session(started, protocol, session_end_reason, trial_count=10, duration_s=10.0,
                   reward_ul=4.0, consumed_volume_ul=8.0, csv_path=None):
    started_dt = datetime.datetime.strptime(started, '%Y-%m-%d %H:%M:%S')
    ended_dt = started_dt + datetime.timedelta(seconds=duration_s)
    return {
        'session_started': started, 'started_dt': started_dt, 'ended_dt': ended_dt,
        'session_end_reason': session_end_reason, 'subject': 'FixtureMouse', 'date': started[:10],
        'time_of_day': started_dt.strftime('%H:%M'),
        'protocol': protocol, 'trial_count': trial_count, 'session_duration_s': duration_s,
        'reward_count': 2, 'consumed_reward_count': 2, 'withheld_count': 0,
        'no_movement_count': 0, 'incorrect_count': 0, 'wheel_abort_count': 0,
        'l_count': 3, 'r_count': 4, 'lick_count': 5, 'aborts': 1,
        'reward_ul': reward_ul, 'consumed_volume_ul': consumed_volume_ul,
        'threshold_start_deg': 7.0, 'threshold_end_deg': 7.0, 'threshold_final_deg': 35.0,
        'iti_end_s': 0.5, 'gain_mult_end': 2.0, 'direction_ratio_end': None,
        'simple_gates_met': None,
        # Stage 4/5 fields -- None here since this fixture models a Stage 1/2 session (matches
        # what a real summarize_session() call returns for those protocols: the keys always
        # exist, populated only when the protocol's own PROTOCOL_CONFIG/VAL registrations apply).
        'response_threshold_start_deg': None, 'response_threshold_end_deg': None,
        'quiescence_start_s': None, 'quiescence_end_s': None, 'cue_abort_threshold_deg': None,
        'click_level_attenuated': None, 'accuracy_aos': None, 'abort_rate': None,
        'aborts_quiescence': 0, 'aborts_cue': 0, 'aborts_delay': 0, 'aborts_response': 0,
        'warmup_trial_count': 0, 'repeat_trial_count': 0, 'session_water_ul': None,
        'staircase_advanced_this_session': None, 'git_commit': None,
        'target_spl_db': None, 'left_freq_hz': None, 'right_freq_hz': None,
        'session_csv_path': csv_path or (started.replace(' ', '_').replace(':', '') + '.csv'),
        'session_struct_path': None,
    }


# (a) two same-protocol sessions 5 minutes apart, first NOT completed -> merge
sA1 = _fake_session('2026-01-01 10:00:00', 'stage1_wheel_shaping', None, duration_s=300)
sA2 = _fake_session('2026-01-01 10:05:00', 'stage1_wheel_shaping', None, duration_s=300)
groups_a = build_training_log.group_sessions([sA1, sA2])
merge_when_not_completed = len(groups_a) == 1 and len(groups_a[0]) == 2
print("  (a) 5min gap, first NOT completed -> merges into 1 group: {0}".format(
    merge_when_not_completed))

# (b) same gap, but first session completed fully -> must NOT merge
sB1 = _fake_session('2026-01-01 10:00:00', 'stage1_wheel_shaping', 'completed', duration_s=300)
sB2 = _fake_session('2026-01-01 10:05:00', 'stage1_wheel_shaping', None, duration_s=300)
groups_b = build_training_log.group_sessions([sB1, sB2])
no_merge_when_completed = len(groups_b) == 2
print("  (b) 5min gap, first completed fully -> stays 2 separate groups: {0}".format(
    no_merge_when_completed))

# (c) 90 minutes apart, first not completed -> gap too large, must NOT merge
sC1 = _fake_session('2026-01-01 10:00:00', 'stage1_wheel_shaping', None, duration_s=300)
sC2 = _fake_session('2026-01-01 11:35:00', 'stage1_wheel_shaping', None, duration_s=300)
groups_c = build_training_log.group_sessions([sC1, sC2])
no_merge_when_gap_too_large = len(groups_c) == 2
print("  (c) 90min gap, first not completed -> gap too large, stays 2 separate groups: {0}".format(
    no_merge_when_gap_too_large))

# different protocol, otherwise mergeable -> must NOT merge
sD1 = _fake_session('2026-01-01 10:00:00', 'stage1_wheel_shaping', None, duration_s=300)
sD2 = _fake_session('2026-01-01 10:05:00', 'stage2_threshold_staircase', None, duration_s=300)
groups_d = build_training_log.group_sessions([sD1, sD2])
no_merge_across_protocols = len(groups_d) == 2
print("  different protocol, 5min gap, first not completed -> stays 2 separate groups: {0}".format(
    no_merge_across_protocols))

# merging applies uniformly regardless of subject name -- confirmed via _fake_session's own
# 'FixtureMouse' subject above; there's no more per-subject exclusion to special-case (removed
# per explicit instruction: bench-test sessions merge exactly like a real animal's would now).
section6b_pass = (merge_when_not_completed and no_merge_when_completed and
                   no_merge_when_gap_too_large and no_merge_across_protocols)

# combine_group() field combination on the (a) merge
combined = build_training_log.combine_group(groups_a[0])
combined_trials = combined['trial_count'] == sA1['trial_count'] + sA2['trial_count']
combined_duration = abs(combined['session_duration_s'] - (sA1['session_duration_s'] +
                                                            sA2['session_duration_s'])) < 1e-9
combined_volume = abs(combined['consumed_volume_ul'] - (sA1['consumed_volume_ul'] +
                                                          sA2['consumed_volume_ul'])) < 1e-9
combined_num_sessions = combined['num_sessions'] == 2
combined_key = combined['session_started'] == '{0}; {1}'.format(sA1['session_started'],
                                                                  sA2['session_started'])
print("  combine_group(): trial_count summed: {0}".format(combined_trials))
print("  combine_group(): session_duration_s summed (NOT wall-clock span, no gap double-counted): "
      "{0}".format(combined_duration))
print("  combine_group(): consumed_volume_ul summed: {0}".format(combined_volume))
print("  combine_group(): num_sessions=2: {0}".format(combined_num_sessions))
print("  combine_group(): session_started is '; '-joined member keys: {0}".format(combined_key))

# a singleton group's Duration must be UNCHANGED from that one session's own value (regression
# check -- combine_group() must not silently switch to a wall-clock-span calculation that would
# include Bpod connection/setup overhead for the common unmerged case)
singleton = build_training_log.combine_group([sA1])
singleton_duration_unchanged = abs(singleton['session_duration_s'] -
                                    sA1['session_duration_s']) < 1e-9
print("  combine_group() on a singleton group: Duration unchanged from that session's own value: "
      "{0}".format(singleton_duration_unchanged))

section6c_pass = (combined_trials and combined_duration and combined_volume and
                   combined_num_sessions and combined_key and singleton_duration_unchanged)

# stage-ordering helpers
stage_order = sorted(['stage2_threshold_staircase', 'stage1_wheel_shaping', 'stage10_future'],
                      key=build_training_log._stage_sort_key)
stage_order_correct = stage_order == ['stage1_wheel_shaping', 'stage2_threshold_staircase',
                                       'stage10_future']
stage_labels_correct = (build_training_log._stage_label('stage2_threshold_staircase') == 'Stage 2'
                         and build_training_log._stage_label('some_other_protocol') ==
                         'some_other_protocol')
print("  stage ordering is numeric (1, 2, 10), not alphabetical (1, 10, 2): {0}".format(
    stage_order_correct))
print("  stage labels: 'Stage N' for numbered protocols, passthrough otherwise: {0}".format(
    stage_labels_correct))

section6d_pass = stage_order_correct and stage_labels_correct

# merge_session_structs(): every combined trial names its member session; members stay untouched
import json as _json6
import session_struct_export
tmp_merge_dir = tempfile.mkdtemp(prefix='merge_struct_test_')
try:
    merge_csvs = []
    for name, n in (('20261104-162439', 3), ('20261104-165242', 2)):
        folder = os.path.join(tmp_merge_dir, name)
        os.makedirs(folder)
        with open(os.path.join(folder, name + '_struct.json'), 'w') as f:
            _json6.dump({'info': {}, 'task_params': {},
                         'trials': [{'bpod_start': float(k)} for k in range(n)]}, f)
        merge_csvs.append(os.path.join(folder, name + '.csv'))
    _mat, merge_json = session_struct_export.merge_session_structs(
        merge_csvs, os.path.join(tmp_merge_dir, 'combined'))
    with open(merge_json) as f:
        merged = _json6.load(f)
finally:
    shutil.rmtree(tmp_merge_dir, ignore_errors=True)
merge_labels_ok = ([(t['session_member'], t['session_name']) for t in merged['trials']] ==
                   [(1, '20261104-162439')] * 3 + [(2, '20261104-165242')] * 2
                   and all('session_member' not in t for m in merged['members'] for t in m['trials']))
print("  merged struct: each trial labelled with its member (1-based) + session, members unlabelled: "
      "{0}".format(merge_labels_ok))

section6_pass = (section6a_pass and section6b_pass and section6c_pass and section6d_pass
                 and merge_labels_ok)
print("Section 6 result: {0}".format("PASS" if section6_pass else "FAIL -- see checks above"))

# ==================================================================================================
# Section 7: QuiescenceStaircase (unlocked as early as Stage 2, continuous through Stage 4) --
# same step-up/step-down/floor/ceiling shape as Section 1's ThresholdStaircase
# ==================================================================================================

print()
print("=" * 100)
print("Section 7: QuiescenceStaircase")
print("=" * 100)

qs = staircase.QuiescenceStaircase(current_s=0.1)
for _ in range(staircase.QUIESCENCE_SUCCESSES_TO_STEP_UP - 1):
    qs.record_outcome(success=True)
qs_below_step = abs(qs.current_s - 0.1) < 1e-9
qs.record_outcome(success=True)
qs_stepped_up = abs(qs.current_s - (0.1 + staircase.QUIESCENCE_STEP_UP_S)) < 1e-9
print("  {0} consecutive successful initiations: scale unchanged (0.1s): {1}".format(
    staircase.QUIESCENCE_SUCCESSES_TO_STEP_UP - 1, qs_below_step))
print("  {0}th consecutive success: scale stepped up by {1}s: {2}".format(
    staircase.QUIESCENCE_SUCCESSES_TO_STEP_UP, staircase.QUIESCENCE_STEP_UP_S, qs_stepped_up))

qs2 = staircase.QuiescenceStaircase(current_s=staircase.QUIESCENCE_CEILING_S)
for _ in range(staircase.QUIESCENCE_SUCCESSES_TO_STEP_UP * 3):
    qs2.record_outcome(success=True)
qs_ceiling_check = qs2.current_s <= staircase.QUIESCENCE_CEILING_S + 1e-9
print("  scale never exceeds the {0}s ceiling after many successes (final={1:.3f}s): {2}".format(
    staircase.QUIESCENCE_CEILING_S, qs2.current_s, qs_ceiling_check))

qs3 = staircase.QuiescenceStaircase(current_s=staircase.QUIESCENCE_FLOOR_S)
for _ in range(staircase.QUIESCENCE_FAILURES_TO_STEP_DOWN * 3):
    qs3.record_outcome(success=False)
qs_floor_check = qs3.current_s >= staircase.QUIESCENCE_FLOOR_S - 1e-9
print("  scale never drops below the {0}s floor after many resets (final={1:.3f}s): {2}".format(
    staircase.QUIESCENCE_FLOOR_S, qs3.current_s, qs_floor_check))

# Stage 4 (since 2026-12-04): +25ms per 10 clean holds up to 0.55s, never down.
qs4 = staircase.QuiescenceStaircase(
    current_s=0.25, ceiling_s=staircase.STAGE4_QUIESCENCE_CEILING_S,
    successes_to_step_up=staircase.STAGE4_QUIESCENCE_SUCCESSES_TO_STEP_UP, step_down=False)
for _ in range(9):
    qs4.record_outcome(success=True)
qs4_nine = abs(qs4.current_s - 0.25) < 1e-9
qs4.record_outcome(success=True)
qs4_ten = abs(qs4.current_s - 0.275) < 1e-9
for _ in range(staircase.QUIESCENCE_FAILURES_TO_STEP_DOWN * 4):
    qs4.record_outcome(success=False)
qs4_never_down = abs(qs4.current_s - 0.275) < 1e-9 and qs4.consecutive_failures == 0
for _ in range(9):
    qs4.record_outcome(success=True)
qs4.record_outcome(success=False)   # a break restarts the clean-hold count
for _ in range(9):
    qs4.record_outcome(success=True)
qs4_streak_reset = abs(qs4.current_s - 0.275) < 1e-9
for _ in range(500):
    qs4.record_outcome(success=True)
qs4_cap = abs(qs4.current_s - 0.55) < 1e-9
qs4_clamped = staircase.QuiescenceStaircase(current_s=0.25).current_s == 0.25   # default unchanged
print("  Stage 4 hold: 9 clean -> 0.25s, 10th -> 0.275s: {0} {1}".format(qs4_nine, qs4_ten))
print("  Stage 4 hold: 20 broken holds never lower it: {0}".format(qs4_never_down))
print("  Stage 4 hold: a broken hold restarts the count of 10: {0}".format(qs4_streak_reset))
print("  Stage 4 hold: stops at 0.55s: {0} (final {1:.3f}s)".format(qs4_cap, qs4.current_s))
section7_pass = (qs_below_step and qs_stepped_up and qs_ceiling_check and qs_floor_check
                 and qs4_nine and qs4_ten and qs4_never_down and qs4_streak_reset and qs4_cap
                 and qs4_clamped)
print("Section 7 result: {0}".format("PASS" if section7_pass else "FAIL -- see checks above"))

# ==================================================================================================
# Section 8: stage4_gates_met(), with the staircase targets the former Stage 5 had until it was merged into
# Stage 4 (2026-12-04)
# ==================================================================================================

print()
print("=" * 100)
print("Section 8: Stage 4 gates (incl. the former Stage 5 staircase targets)")
print("=" * 100)

_s4_at_final = dict(response_threshold_fraction=0.90, quiescence_s=staircase.STAGE4_QUIESCENCE_CEILING_S)
s3_pass = staircase.stage4_gates_met(accuracy_aos=0.75, abort_rate=0.10, trial_count=250,
                                     click_criterion_met=True, **_s4_at_final)
s3_fail_click = staircase.stage4_gates_met(accuracy_aos=0.75, abort_rate=0.10, trial_count=250,
                                           **_s4_at_final)
s3_fail_acc = staircase.stage4_gates_met(accuracy_aos=0.60, abort_rate=0.10, trial_count=250,
                                         click_criterion_met=True, **_s4_at_final)
s3_fail_abort = staircase.stage4_gates_met(accuracy_aos=0.75, abort_rate=0.25, trial_count=250,
                                           click_criterion_met=True, **_s4_at_final)
s3_fail_trials = staircase.stage4_gates_met(accuracy_aos=0.75, abort_rate=0.10, trial_count=150,
                                            click_criterion_met=True, **_s4_at_final)
print("  Stage 4 gates: all met (75% acc, 10% abort, 250 trials) -> True: {0}".format(s3_pass))
print("  Stage 4 gates: accuracy below 70% -> False: {0}".format(s3_fail_acc is False))
print("  Stage 4 gates: abort rate above 20% -> False: {0}".format(s3_fail_abort is False))
print("  Stage 4 gates: trial count below 200 -> False: {0}".format(s3_fail_trials is False))
print("  Stage 4 gates: click-weight criterion not met -> False: {0}".format(s3_fail_click is False))
section8a_pass = s3_pass and s3_fail_click is False and s3_fail_acc is False and s3_fail_abort is False and s3_fail_trials is False

# The former Stage 5 merged into Stage 4 (2026-12-04): its two staircases are now part of Stage 4's gate.
s4_pass = staircase.stage4_gates_met(
    accuracy_aos=0.75, abort_rate=0.10, trial_count=250, click_criterion_met=True,
    response_threshold_fraction=0.90, quiescence_s=staircase.STAGE4_QUIESCENCE_CEILING_S)
s4_fail_resp = staircase.stage4_gates_met(
    accuracy_aos=0.75, abort_rate=0.10, trial_count=250, click_criterion_met=True,
    response_threshold_fraction=0.80, quiescence_s=staircase.STAGE4_QUIESCENCE_CEILING_S)
s4_fail_quiescence = staircase.stage4_gates_met(
    accuracy_aos=0.75, abort_rate=0.10, trial_count=250, click_criterion_met=True,
    response_threshold_fraction=0.90, quiescence_s=0.525)
s4_fail_missing = staircase.stage4_gates_met(
    accuracy_aos=0.75, abort_rate=0.10, trial_count=250, click_criterion_met=True)
print("  Stage 4 gates: both staircases at target -> True: {0}".format(s4_pass))
print("  Stage 4 gates: response threshold 80% (< 90%) -> False: {0}".format(s4_fail_resp is False))
print("  Stage 4 gates: hold 0.525s (< 0.55s) -> False: {0}".format(s4_fail_quiescence is False))
print("  Stage 4 gates: staircase values not passed -> False: {0}".format(s4_fail_missing is False))
section8b_pass = (s4_pass and s4_fail_resp is False and s4_fail_quiescence is False
                  and s4_fail_missing is False)
section8c_pass = not hasattr(staircase, 'stage5_gates_met')
print("  The former Stage 5's gate and Tag B selection are gone: {0}".format(section8c_pass))
section8_pass = section8a_pass and section8b_pass and section8c_pass
print("Section 8 result: {0}".format("PASS" if section8_pass else "FAIL -- see checks above"))

# ==================================================================================================
# Section 9: debiasing.HuDebiaser (Hu et al. 2009, spec B2) against the reference strategies
# ==================================================================================================

print()
print("=" * 100)
print("Section 9: debiasing.HuDebiaser vs side-biased and history-driven agents")
print("=" * 100)


def _hu_run(agent, n=20000, seed=9):
    rng9 = np.random.RandomState(seed)
    d9 = debiasing.HuDebiaser()
    prev, rewarded, post_err, post_err_ok, p_rs = None, 0, 0, 0, []
    for _ in range(n):
        side = d9.next_side(rng9)
        p_rs.append(d9.last['p_right'])
        choice = agent(side, prev, rng9)
        ok = choice == side
        rewarded += ok
        if prev is not None and not prev[1]:
            post_err += 1
            post_err_ok += ok
        d9.record(side, ok)
        prev = (choice, ok)
    return rewarded / float(n), post_err_ok / float(max(post_err, 1)), min(p_rs), max(p_rs)


def _always_right(side, prev, rng9):
    return 'R'


def _wsls(side, prev, rng9):   # win-stay / lose-shift, never listens
    if prev is None:
        return 'R'
    return prev[0] if prev[1] else ('L' if prev[0] == 'R' else 'R')


_ar = _hu_run(_always_right)
_ws = _hu_run(_wsls)
always_right_ok = abs(_ar[0] - 0.16) < 0.02
wsls_ok = abs(_ws[0] - 0.50) < 0.02
caps_ok = all(0.15 - 1e-9 <= x <= 0.85 + 1e-9 for x in (_ar[2], _ar[3], _ws[2], _ws[3]))
print("  always-right agent earns {0:.1%} (expect ~16%; 29% under the old repeat-after-error rule): {1}".format(
    _ar[0], always_right_ok))
print("  win-stay/lose-shift agent earns {0:.1%} overall, {1:.1%} after errors (expect ~50%; old rule "
      "62% / 80%): {2}".format(_ws[0], _ws[1], wsls_ok))
print("  p_R stays within the 0.15-0.85 caps: {0} (always-right {1:.3f}-{2:.3f}, WSLS {3:.3f}-{4:.3f})".format(
    caps_ok, _ar[2], _ar[3], _ws[2], _ws[3]))
_d9 = debiasing.HuDebiaser()
_first = _d9.next_side(np.random.RandomState(1))
first_ok = _d9.last['prob_right'] == 0.5
_d9b = debiasing.HuDebiaser(history=[['R', True]] * 250)
persist_ok = len(_d9b.history()) == debiasing.HU_HISTORY_KEEP and _d9b.history()[-1] == ['R', True]
print("  an empty history draws 50/50: {0}; history round-trips, capped at {1}: {2}".format(
    first_ok, debiasing.HU_HISTORY_KEEP, persist_ok))
no_old_rule = not hasattr(debiasing, 'next_side_after_error') and not hasattr(debiasing, 'VAR_DEBIAS_REPEAT_PROB')
print("  the repeat-after-error rule is gone: {0}".format(no_old_rule))

section9_pass = always_right_ok and wsls_ok and caps_ok and first_ok and persist_ok and no_old_rule
print("Section 9 result: {0}".format("PASS" if section9_pass else "FAIL -- see checks above"))

# ==================================================================================================
# Section 10: session_csv_parser.STREAM_KEYS fix -- repeated VAL rows retained as a list
# ==================================================================================================

print()
print("=" * 100)
print("Section 10: session_csv_parser STREAM_KEYS fix")
print("=" * 100)

tmp_csv_dir = tempfile.mkdtemp(prefix='stream_keys_test_')
try:
    csv_path = os.path.join(tmp_csv_dir, 'synth_session.csv')
    rows = [
        ['INFO', '2026-01-01 00:00:00.000000', '', '', 'SUBJECT-NAME', "['t', 'x']"],
        ['TRIAL', '', '', '', ''],
        ['STATE', '', '0.0', '0.5', 'WheelPeriod', '0.5'],
        ['VAL', '', '', '', 'WHEEL_POS', '0.100,1.20'],
        ['VAL', '', '', '', 'WHEEL_POS', '0.200,1.40'],
        ['VAL', '', '', '', 'WHEEL_POS', '0.300,1.60'],
        ['VAL', '', '', '', 'QUIESCENCE_RESET_TIME', '0.150'],
        ['VAL', '', '', '', 'QUIESCENCE_RESET_TIME', '0.280'],
        ['VAL', '', '', '', 'TRIAL_START', '0.05'],   # NOT a stream key -- scalar, last-value-wins
        ['VAL', '', '', '', 'TRIAL_START', '0.06'],   # (shouldn't normally repeat, but confirms
                                                        # non-stream keys still collapse correctly)
    ]
    with open(csv_path, 'w', newline='') as f:
        csv.writer(f, delimiter=';').writerows(rows)

    _info, _session_vals, trials = session_csv_parser.parse_session_csv(csv_path)
    wheel_pos_all_retained = len(trials[0]['vals']['WHEEL_POS']) == 3
    quiescence_all_retained = len(trials[0]['vals']['QUIESCENCE_RESET_TIME']) == 2
    scalar_still_collapses = trials[0]['vals']['TRIAL_START'] == '0.06'
    print("  3x repeated WHEEL_POS rows all retained (not collapsed to the last): {0}".format(
        wheel_pos_all_retained))
    print("  2x repeated QUIESCENCE_RESET_TIME rows all retained: {0}".format(
        quiescence_all_retained))
    print("  a NON-stream-key repeated VAL still collapses to its last value: {0}".format(
        scalar_still_collapses))

    section10_pass = (wheel_pos_all_retained and quiescence_all_retained and
                       scalar_still_collapses)
finally:
    shutil.rmtree(tmp_csv_dir, ignore_errors=True)

print("Section 10 result: {0}".format("PASS" if section10_pass else "FAIL -- see checks above"))

# ==================================================================================================
# Section 11: derive_intrial_threshold.py -- sliding-window excursion percentile against a
# synthetic trace with a KNOWN injected excursion
# ==================================================================================================

print()
print("=" * 100)
print("Section 11: derive_intrial_threshold.py")
print("=" * 100)

tmp_thresh_dir = tempfile.mkdtemp(prefix='intrial_threshold_test_')
try:
    csv_path = os.path.join(tmp_thresh_dir, 'synth_stage4_session.csv')
    rows = [
        ['INFO', '2026-01-01 00:00:00.000000', '', '', 'SUBJECT-NAME', "['t', 'x']"],
        ['TRIAL', '', '', '', ''],
        ['STATE', '', '0.0', '60.0', 'WheelPeriod', '60.0'],
    ]
    # A sine wave, amplitude 5deg (peak-to-peak 10deg), sampled at 100Hz for 60s -- every FULL
    # 2.75s window should see ~10deg excursion, so the 80th percentile should land close to 10.0.
    amp, period, dt_step = 5.0, 0.5, 0.01
    t = 0.0
    while t < 60.0:
        pos = amp * np.sin(2 * np.pi * t / period)
        rows.append(['VAL', '', '', '', 'WHEEL_POS', '{0:.3f},{1:.3f}'.format(t, pos)])
        t += dt_step
    with open(csv_path, 'w', newline='') as f:
        csv.writer(f, delimiter=';').writerows(rows)

    threshold_deg, n_samples, n_windows = derive_intrial_threshold.derive_intrial_threshold(
        csv_path, window_s=2.75, percentile=80)
    threshold_near_expected = abs(threshold_deg - 2 * amp) < 0.5
    samples_correct = n_samples == n_windows and n_samples > 5000
    print("  derived threshold from a known 10deg-peak-to-peak trace (expect ~10.0): {0:.2f}deg "
          "-- within tolerance: {1}".format(threshold_deg, threshold_near_expected))
    print("  sample/window counts sane ({0} samples): {1}".format(n_samples, samples_correct))

    section11_pass = threshold_near_expected and samples_correct
finally:
    shutil.rmtree(tmp_thresh_dir, ignore_errors=True)

print("Section 11 result: {0}".format("PASS" if section11_pass else "FAIL -- see checks above"))

# ==================================================================================================
# Section 12: session_csv_parser._chain_already_used() -- live-session quota-reduction chaining
# ==================================================================================================

print()
print("=" * 100)
print("Section 12: _chain_already_used() quota-reduction chaining")
print("=" * 100)


def _lite(started, ended, trial_count, duration_s, session_end_reason):
    return {'started_dt': started, 'ended_dt': ended, 'trial_count': trial_count,
            'duration_s': duration_s, 'session_end_reason': session_end_reason}


_t0 = datetime.datetime(2026, 1, 1, 12, 0, 0)

# No prior sessions at all -> nothing to resume.
used12a = session_csv_parser._chain_already_used([], _t0, 3600.0)
print("  no prior sessions -> (0, 0.0): {0}".format(used12a == (0, 0.0)))

# One prior session that ended DELIBERATELY (a real SESSION_END_REASON) -> never resumed,
# regardless of how recently it ended.
deliberate = [_lite(_t0 - datetime.timedelta(minutes=30), _t0 - datetime.timedelta(minutes=20),
                     150, 1800.0, 'cap_90min')]
used12b = session_csv_parser._chain_already_used(deliberate, _t0, 3600.0)
print("  one deliberately-ended prior session -> (0, 0.0): {0}".format(used12b == (0, 0.0)))

# One prior session with NO reason (Stop/Kill/crash), ended 10 minutes ago, well within the
# 1-hour merge gap -> its own trial_count/duration_s are "already used".
killed = [_lite(_t0 - datetime.timedelta(minutes=40), _t0 - datetime.timedelta(minutes=10),
                80, 1200.0, None)]
used12c = session_csv_parser._chain_already_used(killed, _t0, 3600.0)
print("  one killed prior session, 10min ago (within gap) -> (80, 1200.0): {0}".format(
    used12c == (80, 1200.0)))

# Same killed session, but it ended 2 HOURS ago -- gap expired, treat as a fresh session.
killed_stale = [_lite(_t0 - datetime.timedelta(hours=3), _t0 - datetime.timedelta(hours=2),
                       80, 1200.0, None)]
used12d = session_csv_parser._chain_already_used(killed_stale, _t0, 3600.0)
print("  one killed prior session, 2h ago (gap expired) -> (0, 0.0): {0}".format(
    used12d == (0, 0.0)))

# A deliberate session followed (soon after) by a killed one -- only the killed one's own amount
# counts; the deliberate one's ending closes its own bout even though the killed one starts
# promptly after it.
mixed = [
    _lite(_t0 - datetime.timedelta(hours=2), _t0 - datetime.timedelta(minutes=70), 200, 2400.0,
          'max_trials'),
    _lite(_t0 - datetime.timedelta(minutes=65), _t0 - datetime.timedelta(minutes=20), 50, 600.0,
          None),
]
used12e = session_csv_parser._chain_already_used(mixed, _t0, 3600.0)
print("  deliberate session then a killed restart -> only the restart's own (50, 600.0): {0}".format(
    used12e == (50, 600.0)))

# Two chained killed sessions (each restarted soon after the previous one's own end) -> sums both.
chained = [
    _lite(_t0 - datetime.timedelta(minutes=90), _t0 - datetime.timedelta(minutes=50), 60, 900.0,
          None),
    _lite(_t0 - datetime.timedelta(minutes=45), _t0 - datetime.timedelta(minutes=10), 40, 600.0,
          None),
]
used12f = session_csv_parser._chain_already_used(chained, _t0, 3600.0)
print("  two chained killed restarts -> summed (100, 1500.0): {0}".format(
    used12f == (100, 1500.0)))

# compute_remaining_quota()'s own floor -- a long-interrupted bout never leaves literally nothing
# to run.
remaining_trials = max(1, 200 - 199)
remaining_cap = max(60.0, 5400.0 - 5399.0)
print("  floor: 1 trial min / 60s min: {0}".format(remaining_trials == 1 and remaining_cap == 60.0))

section12_pass = (used12a == (0, 0.0) and used12b == (0, 0.0) and used12c == (80, 1200.0) and
                   used12d == (0, 0.0) and used12e == (50, 600.0) and used12f == (100, 1500.0))
print("Section 12 result: {0}".format("PASS" if section12_pass else "FAIL -- see checks above"))

# ==================================================================================================
# Section 13: BoundedStaircase (Stage 3/4's shared stim-duration/ITI ramps) +
# next_alternating_value() (Stage 3's own tone-side rule)
# ==================================================================================================

print()
print("=" * 100)
print("Section 13: BoundedStaircase + next_alternating_value()")
print("=" * 100)

# The former Stage 3/4 cue ramp's numbers (removed 2026-11-11, spec B3) as a generic test case.
_SD13_STARTING_S, _SD13_FINAL_S, _SD13_STEP_S = 0.35, 2.0, 0.25
_SD13_SUCCESSES_TO_STEP_UP, _SD13_FAILURES_TO_STEP_DOWN = 20, 5


def _bounded13(current_s):
    return staircase.BoundedStaircase(current_s, _SD13_STEP_S, _SD13_STEP_S, _SD13_SUCCESSES_TO_STEP_UP,
                                      _SD13_FAILURES_TO_STEP_DOWN, _SD13_STARTING_S, _SD13_FINAL_S)

sd = _bounded13(_SD13_STARTING_S)
for _ in range(_SD13_SUCCESSES_TO_STEP_UP - 1):
    sd.record_outcome(True)
print("  19 consecutive correct: duration unchanged (0.35s): {0}".format(
    sd.current_value == _SD13_STARTING_S))
sd.record_outcome(True)
print("  20th consecutive correct: duration steps UP by {0}s: {1}".format(
    _SD13_STEP_S,
    sd.current_value == (_SD13_STARTING_S
                          + _SD13_STEP_S)))

sd2 = _bounded13(_SD13_FINAL_S)
for _ in range(500):
    sd2.record_outcome(True)
print("  duration never exceeds the final ceiling after many correct: {0}".format(
    sd2.current_value == _SD13_FINAL_S))

sd3 = _bounded13(_SD13_STARTING_S)
for _ in range(500):
    sd3.record_outcome(False)
print("  duration never drops below the starting floor after many incorrect: {0}".format(
    sd3.current_value == _SD13_STARTING_S))

sd4 = _bounded13(
    _SD13_STARTING_S + _SD13_STEP_S)
for _ in range(_SD13_FAILURES_TO_STEP_DOWN - 1):
    sd4.record_outcome(False)
print("  4 consecutive incorrect: duration unchanged: {0}".format(
    sd4.current_value == (_SD13_STARTING_S
                           + _SD13_STEP_S)))
sd4.record_outcome(False)
print("  5th consecutive incorrect: duration steps back DOWN: {0}".format(
    sd4.current_value == _SD13_STARTING_S))

# A single incorrect after a long correct streak resets the success counter (no step), same
# "streak resets on the opposite outcome" convention as ThresholdStaircase.
sd5 = _bounded13(_SD13_STARTING_S)
for _ in range(19):
    sd5.record_outcome(True)
sd5.record_outcome(False)
print("  a single incorrect after 19 correct resets the streak (no step, consecutive_successes="
      "0): {0}".format(sd5.current_value == _SD13_STARTING_S
                        and sd5.consecutive_successes == 0))

# next_alternating_value(): same-day unchanged, new-day alternates.
same_day = staircase.next_alternating_value('R', '2026-01-01', '2026-01-01', ('L', 'R'))
new_day_from_r = staircase.next_alternating_value('R', '2026-01-01', '2026-01-02', ('L', 'R'))
new_day_from_l = staircase.next_alternating_value('L', '2026-01-01', '2026-01-02', ('L', 'R'))
print("  same-day restart keeps the side unchanged ('R' -> 'R'): {0}".format(same_day == 'R'))
print("  new day alternates 'R' -> 'L': {0}".format(new_day_from_r == 'L'))
print("  new day alternates 'L' -> 'R': {0}".format(new_day_from_l == 'R'))
# A multi-day GAP (subject skipped days) still just alternates from whatever was last used, not
# based on elapsed day count.
gap_day = staircase.next_alternating_value('R', '2026-01-01', '2026-01-10', ('L', 'R'))
print("  a multi-day gap still just alternates once, from the last-used side: {0}".format(
    gap_day == 'L'))

section13_pass = (
    sd.current_value == (_SD13_STARTING_S
                          + _SD13_STEP_S)
    and sd2.current_value == _SD13_FINAL_S
    and sd3.current_value == _SD13_STARTING_S
    and sd4.current_value == _SD13_STARTING_S
    and sd5.current_value == _SD13_STARTING_S
    and sd5.consecutive_successes == 0
    and same_day == 'R' and new_day_from_r == 'L' and new_day_from_l == 'R' and gap_day == 'L')
print("Section 13 result: {0}".format("PASS" if section13_pass else "FAIL -- see checks above"))

# ==================================================================================================
# Section 14: side = the TRIGGERING crossing; Bpod-clock parsing/alignment
# ==================================================================================================

print()
print("=" * 100)
print("Section 14: triggering-crossing side + TrialStartTimestamp / host->Bpod clock alignment")
print("=" * 100)

# The real 2026-10-22 bug shape: R threshold crossed (ignored) at 0.056s, the rewarded crossing is
# the L one at 2.7435s -- both the old first-crossing and last-vs-first rules got this wrong.
swallowed = _trial({'WheelPeriod': (0.1814, 2.7435, 2.5621), 'Reward': (2.7435, 2.8245, 0.081)},
                   {'RotaryEncoder1_2': [0.056], 'RotaryEncoder1_1': [2.7435]})
_o, side_swallowed, _d, _c = session_csv_parser.classify_trial(swallowed, config1)
side_ok = side_swallowed == 'L'
print("  ignored R crossing then rewarded L crossing -> side 'L': {0} (got {1})".format(
    side_ok, side_swallowed))

no_move = _trial({'NoMovement': (10.0, 10.0, 0.0)}, {'RotaryEncoder1_2': [0.05]})
_o, side_nm, _d, _c = session_csv_parser.classify_trial(no_move, config1)
nm_ok = side_nm is None
print("  NoMovement trial with an ignored crossing has no side: {0} (got {1})".format(nm_ok, side_nm))

tmp_clock_dir = tempfile.mkdtemp(prefix='clock_test_')
try:
    csv_path = os.path.join(tmp_clock_dir, 'synth_session.csv')
    # bpod_t = host_t * (1 - 10e-6) + 4.43 (a 10ppm, 4.43s-offset clock pair), 5 trials
    rows = []
    for i in range(5):
        host_run = 10.0 + 5.0 * i
        bpod_start = host_run * (1 - 10e-6) + 4.43
        rows += [
            ['TRIAL', '', '', '', 'New trial'],
            ['EVENT', '', '0.5', '', '1', 'RotaryEncoder1_2'],
            ['INFO', '', '{0:.6f}'.format(bpod_start), '{0:.6f}'.format(bpod_start + 1.0),
             'TRIAL-BPOD-TIME', '1.0'],
            ['STATE', '', '0', '0.5', 'WheelPeriod', '0.5'],
            ['STATE', '', '0.5', '0.6', 'Reward', '0.1'],
            ['VAL', '', '', '', 'SM_RUN_TIME', '{0:.6f}'.format(host_run)],
            # stream-mode wheel rows: marker at module 100.0 + i*5 == WheelPeriod start
            ['VAL', '', '', '', 'ROTARY_MARKER', '{0:.6f},{1:.4f}'.format(100.0 + 5 * i, host_run)],
            ['VAL', '', '', '', 'WHEEL_POS', '{0:.4f},1.00'.format(host_run + 0.25)],
            ['VAL', '', '', '', 'WHEEL_CLOCK_OFFSET', '{0:.6f}'.format(host_run - (100.0 + 5 * i))],
        ]
    with open(csv_path, 'w', newline='') as f:
        csv.writer(f, delimiter=';').writerows(rows)
    _info, _sv, trials = session_csv_parser.parse_session_csv(csv_path)
    starts_ok = all(abs(t['bpod_start'] - (10.0 + 5.0 * i) * (1 - 10e-6) - 4.43) < 1e-6
                    for i, t in enumerate(trials))
    print("  TRIAL-BPOD-TIME parsed into each trial's bpod_start: {0}".format(starts_ok))
    fit = session_csv_parser.fit_host_to_bpod(trials)
    fit_ok = (fit is not None and abs(fit['slope'] - (1 - 10e-6)) < 1e-9
              and abs(fit['intercept'] - 4.43) < 1e-6 and fit['max_abs_residual_s'] < 1e-6)
    print("  fit_host_to_bpod() recovers the 10ppm/4.43s clock pair: {0}".format(fit_ok))
    # one trial whose RUN left 8ms after its anchor: dropped as an outlier, fit unaffected
    _out_trials = [dict(t, vals=dict(t['vals'])) for t in trials]
    _out_trials[2]['vals']['SM_RUN_TIME'] = '{0:.6f}'.format(
        float(_out_trials[2]['vals']['SM_RUN_TIME']) - 0.008)
    fit_o = session_csv_parser.fit_host_to_bpod(_out_trials)
    robust_ok = (fit_o is not None and fit_o['n_outliers'] == 1 and fit_o['outliers'][0][0] == 2
                 and abs(fit_o['slope'] - (1 - 10e-6)) < 1e-9 and fit_o['residual_sd_s'] < 1e-6)
    print("  an 8ms delayed-RUN anchor is flagged as the one outlier and doesn't bend the fit: "
          "{0}".format(robust_ok))
    fit_ok = fit_ok and robust_ok
    exact = session_csv_parser.wheel_samples_bpod_time(trials[2], 'WheelPeriod')
    # sample 0.25s after the marker -> bpod_start + 0 + 0.25
    exact_ok = exact is not None and abs(exact[0][0] - (trials[2]['bpod_start'] + 0.25)) < 1e-4
    print("  wheel_samples_bpod_time() places a sample 0.25s after the marker at "
          "bpod_start+0.25: {0}".format(exact_ok))
    anchor_ok = session_csv_parser.trial_host_anchor(trials[3]) == 25.0
    print("  trial_host_anchor() reads the trial's own SM_RUN_TIME: {0}".format(anchor_ok))
    # legacy session: no SM_RUN_TIME -- anchor recovered from THRESHOLD_CROSSING_TIME
    legacy = _trial({'Reward': (2.7435, 2.8245, 0.081)}, {},
                    {'THRESHOLD_CROSSING_TIME': '10.4986'})
    legacy_ok = abs(session_csv_parser.trial_host_anchor(legacy) - (10.4986 - 2.7435)) < 1e-9
    print("  legacy anchor recovered from THRESHOLD_CROSSING_TIME - Reward start: {0}".format(
        legacy_ok))
finally:
    shutil.rmtree(tmp_clock_dir, ignore_errors=True)

section14_pass = (side_ok and nm_ok and starts_ok and fit_ok and exact_ok and anchor_ok
                  and legacy_ok)
print("Section 14 result: {0}".format("PASS" if section14_pass else "FAIL -- see checks above"))

# ==================================================================================================
# Section 15: trial handshake + continuous wheel logging (TrialRunner/RotaryStream, no hardware)
# ==================================================================================================

print()
print("=" * 100)
print("Section 15: injected SoftCodes, quiescence tracker, wheel-log keepalive, clock map, 3-field rows")
print("=" * 100)

import threading as _threading
import time as _time
import subprocess as _subprocess
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..', '_shared'))
import bpod_trial_helpers as _bth
import rotary_stream as _rs


class _Inner(object):
    def __init__(self):
        self.lines = ['kill']
    def readline(self, timeout=None):
        return self.lines.pop(0) if self.lines else None
    def close(self):
        pass


inj = _bth._InjectableStdin(_Inner())
inj.put('SoftCode1')
order = [inj.readline(), inj.readline(), inj.readline()]
inject_ok = order == ['SoftCode1', 'kill', None]
print("  injected line is read before the real stdin (GUI Stop/Kill still delivered): {0} {1}".format(
    inject_ok, order))


class _FakeBpod(object):
    def __init__(self):
        self.rows = []
        self.stdin = None
    def register_value(self, k, v, flush=True):
        self.rows.append((k, v))


class _FakeStream(object):
    """ Just enough of RotaryStream for TrialRunner's logging/quiescence paths. """
    def __init__(self):
        self.samples = []      # (module_t, host_t, pos)
        self.queue = []
        self.off = 0.25
    def module_to_host(self, m):
        return m + self.off
    def samples_since_host(self, t):
        return [s for s in self.samples if s[1] >= t]
    def drain_for_logging(self):
        q, self.queue = self.queue, []
        return q
    def latest(self):
        return self.samples[-1] if self.samples else None
    def add(self, host_t, pos):
        s_ = (host_t - self.off, host_t, pos)
        self.samples.append(s_)
        self.queue.append(s_)


fb = _FakeBpod()
runner = _bth.TrialRunner(fb, None, _time.time(), use_stream=False)
runner.stream = _FakeStream()
t0 = runner._now()
runner.stream.add(t0, 3.0)
runner.flush_wheel_log()
# 0.6s of stillness, then a late flush, then movement resumes
fake_now = [t0 + 0.6]
runner._now = lambda: fake_now[0]
runner.flush_wheel_log()
runner.stream.add(t0 + 0.65, 3.5)
fake_now[0] = t0 + 0.9
runner.stream.add(t0 + 0.9, 9.0)
runner.flush_wheel_log()
rows = [tuple(map(float, v.split(','))) for k, v in fb.rows if k == 'WHEEL_POS']
ts = [r[0] for r in rows]
max_gap = max(b - a for a, b in zip(ts, ts[1:]))
keepalive_ok = max_gap <= _bth.WHEEL_LOG_MIN_INTERVAL_S + 1e-6 and ts == sorted(ts)
three_field_ok = all(len(r) == 3 and abs(r[0] - r[2] - 0.25) < 1e-3 for r in rows)
held_ok = all(r[1] == 3.0 for r in rows if t0 < r[0] < t0 + 0.65 - 1e-3)   # rows are 4-decimal
print("  still wheel + late flush -> no WHEEL_POS gap > {0:.0f}ms, rows in order: {1} (max gap "
      "{2:.0f}ms, {3} rows)".format(_bth.WHEEL_LOG_MIN_INTERVAL_S * 1e3, keepalive_ok,
                                     max_gap * 1e3, len(rows)))
print("  filled rows hold the last real position: {0}".format(held_ok))
print("  every row carries t,pos,t_module with t_module = t - offset: {0}".format(three_field_ok))

# Keepalive vs. a reader that is behind (20261102-161142, t=763.5s): rows written at "now" landed
# ahead of samples still in flight, and the never-backward clamp pinned 6 of them to one time.
# Keepalive rows must stop at the reader's caught-up time.
class _LaggingStream(_FakeStream):
    def __init__(self):
        _FakeStream.__init__(self)
        self.caught = None
    def caught_up_t(self):
        return self.caught
fb3 = _FakeBpod()
runner3 = _bth.TrialRunner(fb3, None, _time.time(), use_stream=False)
runner3.stream = _LaggingStream()
lag_now = [10.0]
runner3._now = lambda: lag_now[0]
runner3.stream.add(10.0, 1.0)
runner3.stream.caught = 10.0
runner3.flush_wheel_log()
lag_now[0] = 10.6                  # 0.6s later, but the reader last saw an empty port at 10.30
runner3.stream.caught = 10.30
runner3.flush_wheel_log()
ahead_rows = [float(v.split(',')[0]) for k, v in fb3.rows if k == 'WHEEL_POS']
no_row_ahead = max(ahead_rows) <= 10.30
for k in range(20):                # the buffered movement arrives: 10.31 .. 10.50, 10ms apart
    runner3.stream.add(10.31 + 0.01 * k, 1.0 + 0.4 * (k + 1))
runner3.stream.caught = 10.6
runner3.flush_wheel_log()
lag_rows = [tuple(map(float, v.split(','))) for k, v in fb3.rows if k == 'WHEEL_POS']
lag_mods = [r[2] for r in lag_rows]
lag_run = max(len(list(g)) for _, g in __import__('itertools').groupby(lag_mods))
lag_real = [r for r in lag_rows if r[1] != 1.0]
lag_ok = (no_row_ahead and lag_run < 3 and lag_mods == sorted(lag_mods)
          and all(abs(r[0] - (10.31 + 0.01 * i)) < 1e-3 for i, r in enumerate(lag_real)))
print("  keepalive stops at the reader's caught-up time; late samples keep their own times "
      "(last keepalive {0:.3f}s, longest same-time run {1}): {2}".format(max(ahead_rows), lag_run, lag_ok))
keepalive_ok = keepalive_ok and lag_ok

# quiescence tracker: moving for 0.3s, then still -> met only after a full still hold window
runner2 = _bth.TrialRunner(_FakeBpod(), None, _time.time(), use_stream=False)
runner2.stream = _FakeStream()
clock = [0.0]
runner2._now = lambda: clock[0]
runner2.start_quiescence(0.25, 4.0)
met_at = None
for k in range(120):
    clock[0] = k * 0.01
    if clock[0] < 0.3 and k % 3 == 0:
        runner2.stream.add(clock[0], 10.0 * ((k // 3) % 2))
    if runner2.poll_quiescence() and met_at is None:
        met_at = clock[0]
quiescence_ok = met_at is not None and 0.5 <= met_at <= 0.6 and runner2.quiescence_breaks >= 1
print("  quiescence met only after 0.25s of stillness following movement (met at {0}, breaks {1}): "
      "{2}".format(met_at, runner2.quiescence_breaks, quiescence_ok))

# RotaryStream clock map: lower envelope, no reset during a long data-free stretch, bounded rise
st = _rs.RotaryStream.__new__(_rs.RotaryStream)
st._lock = _threading.Lock(); st._carry = b''; st._raw_last = 0; st._rollover_ticks = 0
st._scale = 1e-6; st._scale_probe = []; st._samples = _rs.deque(); st._events = _rs.deque()
st._log_queue = []; st._offset_est = None; st._offset_t = None; st._latest = None
st.n_resyncs = 0; st.max_buffer_s = 60.0; st._max_read_gap_s = 0.0
st._epoch_base = 0.0; st._new_epoch = False; st._last_module_t = 0.0
def _msg(module_s, ticks=0):
    return b'P' + int(ticks).to_bytes(2, 'little', signed=True) + int(module_s * 1e6).to_bytes(4, 'little')
st._ingest(_msg(1.0), 11.010)      # latency 10ms
st._ingest(_msg(1.1), 11.102)      # latency 2ms -> adopted
est_after_low = st._offset_est
st._ingest(_msg(31.1), 41.130)     # after 30s of silence, latency 30ms -> may rise only ~1.5ms
est_after_gap = st._offset_est
offset_ok = (abs(est_after_low - 10.002) < 1e-6
             and est_after_gap - est_after_low <= (41.130 - 11.102) * 50e-6 + 1e-9)
print("  clock map keeps its lower envelope across a 30s still period (rise {0:.2f}ms, limit "
      "{1:.2f}ms): {2}".format((est_after_gap - est_after_low) * 1e3, 30 * 50e-3, offset_ok))
# A stream pause restarts the firmware clock at 0 (20261030-142131: every Stage 2 threshold step).
# The new epoch must continue on the old offset: module times keep increasing, host mapping right.
st._begin_epoch()
st._log_queue = []
st._ingest(_msg(0.010, 5) + _msg(0.020, 9), 41.333)    # restarted clock; newest latency 2ms
st._ingest(_msg(0.030, 12), 41.341)                    # latency 1ms -> offset lowered at once
drained = st.drain_for_logging()
mod_ts = [m for m, _, _ in drained]
host_ts = [h for _, h, _ in drained]
epoch_ok = (mod_ts == sorted(set(mod_ts)) and mod_ts[0] > 31.1
            and all(abs(h - want) < 0.0015 for h, want in zip(host_ts, (41.320, 41.330, 41.340))))
print("  stream restart (module clock back to 0) continues the module time and host map "
      "(module {0}, host {1}): {2}".format(['%.4f' % m for m in mod_ts],
                                           ['%.4f' % h for h in host_ts], epoch_ok))
offset_ok = offset_ok and epoch_ok

# host_clock: wall-anchored perf_counter, unaffected by a wall-clock step
import host_clock as _hc
_real_time = _rs.time.time
_t1 = _hc.now()
_hc.time.time = lambda: _real_time() + 3600.0     # the wall clock jumps an hour
try:
    _t2 = _hc.now()
finally:
    _hc.time.time = _real_time
hc_ok = 0.0 <= _t2 - _t1 < 0.5
print("  host_clock.now() ignores a wall-clock step: {0}".format(hc_ok))
offset_ok = offset_ok and hc_ok
tail_ok = [s[1] for s in _rs._tail_since(_rs.deque([(0, 1.0), (0, 2.0), (0, 3.0)]), 2.0)] == [2.0, 3.0]
print("  tail scan returns exactly the items at/after the cutoff: {0}".format(tail_ok))

# 3-field WHEEL_POS rows place samples on the Bpod clock exactly (per-row module time)
tr = {'vals': {'ROTARY_MARKER': '100.000000,10.0000', 'WHEEL_CLOCK_OFFSET': ['-90.0', '-89.98'],
               'WHEEL_POS': ['10.2500,1.00,100.250000', '10.5000,2.00,100.500000']},
      'states': {'WheelPeriod': (0.5, 1.0, 0.5)}, 'bpod_start': 20.0}
exact = session_csv_parser.wheel_samples_bpod_time(tr, 'WheelPeriod')
exact3_ok = exact is not None and abs(exact[0][0] - 20.75) < 1e-6 and abs(exact[1][0] - 21.0) < 1e-6
print("  3-field rows map to the Bpod clock via their own module time: {0}".format(exact3_ok))

section15_pass = (inject_ok and keepalive_ok and held_ok and three_field_ok and quiescence_ok
                  and offset_ok and tail_ok and exact3_ok)
print("Section 15 result: {0}".format("PASS" if section15_pass else "FAIL -- see checks above"))

# ==================================================================================================
# Section 16: pybpod Session thread-safety (the trial-5 crash) + struct export of stream-mode rows
# ==================================================================================================

print()
print("=" * 100)
print("Section 16: real pybpodapi Session under concurrent writers; struct export of 3-field rows")
print("=" * 100)

_saved_out, _saved_err = sys.stdout, sys.stderr
try:
    from pybpodapi import session as _pyb_session
    from pybpodapi.com.messaging.trial import Trial as _Trial
    from pybpodapi.com.messaging.event_occurrence import EventOccurrence as _Ev
    from pybpodapi.com.messaging.value import ValueMessage as _Val
    _have_pybpod = True
except ImportError:
    _have_pybpod = False


def _race(n_trials):
    """ Bpod-thread pattern (new Trial + events) vs main-thread pattern (VALs), concurrently.
    Returns how many trials ended up with events missing / replaced in session.trials. """
    sess = _pyb_session.Session()
    sys.stdout, sys.stderr = _saved_out, _saved_err   # Session() redirects them
    stop, bad = _threading.Event(), [0]

    def bpod_side():
        for _ in range(n_trials):
            t = _Trial(None)
            sess.add_message(t)
            for k in range(3):
                sess.add_message(_Ev(1, 'Port1In', 0.1 * k))
            if len(t.events_occurrences) != 3 or sess.trials[-1] is not t:
                bad[0] += 1
        stop.set()

    def main_side():
        while not stop.is_set():
            sess.add_message(_Val('X', 1))

    a, b = _threading.Thread(target=bpod_side), _threading.Thread(target=main_side)
    b.start(); a.start(); a.join(); b.join()
    _race.keep = getattr(_race, 'keep', []) + [sess]   # don't let Session.__del__ close stdout
    return bad[0]


if _have_pybpod:
    _old_switch = sys.getswitchinterval()
    sys.setswitchinterval(1e-6)
    _bth.install_session_lock()
    bad_locked = _race(3000)
    sys.setswitchinterval(_old_switch)
    race_ok = bad_locked == 0
    print("  with install_session_lock(): 0 of 3000 trials lose/misattribute events under a concurrent "
          "VAL writer: {0} ({1} bad)".format(race_ok, bad_locked))
    # A slow disk must not block the writing threads (session 20261102-122138: one 240 ms flush
    # inside the render loop); rows still land in call order once drained.
    class _SlowStream(object):
        def write(self, data):
            pass
        def flush(self):
            _time.sleep(0.2)
        def close(self):
            pass
    tmp_slow = tempfile.mkdtemp(prefix='slowcsv_')
    try:
        slow_path = os.path.join(tmp_slow, 's.csv')
        sess = _pyb_session.Session(slow_path)
        sys.stdout, sys.stderr = _saved_out, _saved_err
        sess.csvstream.streams.append(_SlowStream())
        worst = [0.0]

        def _writer(tag):
            for k in range(40):
                t_a = _time.perf_counter()
                sess.add_message(_Val(tag, k))
                worst[0] = max(worst[0], _time.perf_counter() - t_a)
                _time.sleep(0.003)
        ths = [_threading.Thread(target=_writer, args=(tag,)) for tag in ('A', 'B')]
        for th in ths:
            th.start()
        for th in ths:
            th.join()
        sess._lab_drain()
        with open(slow_path) as f:
            got = [l.split(';')[4:6] for l in f.read().splitlines() if l.startswith('VAL;')]
        order_ok = ([v for k, v in got if k == 'A'] == [str(i) for i in range(40)] and
                    [v for k, v in got if k == 'B'] == [str(i) for i in range(40)])
        slow_ok = worst[0] < 0.005 and order_ok and len(got) == 80
        print("  200 ms disk flushes: add_message() never blocks ({0:.2f} ms worst), all 80 rows "
              "written in order after drain: {1}".format(worst[0] * 1e3, slow_ok))
        _race.keep.append(sess)

        # Kill path: exit(0) with rows still queued -> the atexit drain completes the file
        exit_path = os.path.join(tmp_slow, 'exit.csv')
        script = ("import sys, time; sys.path.insert(0, {0!r}); import bpod_trial_helpers as b; "
                  "b.install_session_lock(); from pybpodapi import session as s; "
                  "from pybpodapi.com.messaging.value import ValueMessage as V; "
                  "x = s.Session({1!r}); "
                  "[x.add_message(V('K', i)) for i in range(500)]; sys.exit(0)").format(
                      os.path.dirname(_bth.__file__), exit_path)
        _subprocess.run([sys.executable, '-c', script], timeout=60,
                        stdout=_subprocess.DEVNULL, stderr=_subprocess.DEVNULL)
        with open(exit_path) as f:
            n_exit = sum(1 for l in f if l.startswith('VAL;'))
        exit_ok = n_exit == 500
        print("  exit(0) with rows queued: all 500 rows reach the file ({0}): {1}".format(
            n_exit, exit_ok))
        race_ok = race_ok and slow_ok and exit_ok
    finally:
        sys.stdout, sys.stderr = _saved_out, _saved_err
        shutil.rmtree(tmp_slow, ignore_errors=True)
else:
    race_ok = True
    print("  pybpodapi not importable in this interpreter -- race check skipped (run with the "
          "pybpod-environment interpreter)")

# struct export of a stream-mode (3-field WHEEL_POS) CSV
tmp16 = tempfile.mkdtemp(prefix='struct3_')
try:
    path16 = os.path.join(tmp16, 'synth.csv')
    with open(path16, 'w', newline='') as f:
        w = csv.writer(f, delimiter=';')
        w.writerows([
            ['TRIAL', '', '', '', 'New trial'],
            ['INFO', '', '10.000000', '11.000000', 'TRIAL-BPOD-TIME', '1.0'],
            ['STATE', '', '0', '0.5', 'WheelPeriod', '0.5'],
            ['VAL', '', '', '', 'SM_RUN_TIME', '5.0'],
            ['VAL', '', '', '', 'WHEEL_POS', '5.1000,1.00,105.100000'],
            ['VAL', '', '', '', 'WHEEL_POS', '5.2000,2.00,105.200000'],
        ])
    import session_struct_export as _sse
    _m, _j = _sse.export_session_struct(path16, {'VAR_X': 1})
    import json as _json
    _d = _json.load(open(_j))
    export_ok = _d['trials'][0]['vals']['WHEEL_POS']['t_module'] == [105.1, 105.2]
except Exception as _err:
    export_ok = False
    print("  struct export raised: {0}".format(_err))
finally:
    shutil.rmtree(tmp16, ignore_errors=True)
print("  struct export handles 3-field WHEEL_POS rows (keeps t_module): {0}".format(export_ok))

# Camera: a slow video write must not delay frame capture (20261102-161142: one 229ms frame gap
# while the wheel and CSV logged normally -- read and write shared one thread).
import camera_recorder as _cr
import queue as _queue
# A real session runs at a 1ms Windows timer (TrialRunner.start()); at the default 15.6ms the stub
# camera's own sleeps overshoot and the 60ms bound below failed by chance on training05.
_cam_timer = _bth._set_windows_timer_resolution(True)
class _StubCap(object):
    def __init__(self): self.next_t = _time.perf_counter()
    def read(self):                    # a 30 fps camera: blocks until its next frame is due
        self.next_t += 1 / 30.0
        d = self.next_t - _time.perf_counter()
        if d > 0: _time.sleep(d)
        return True, np.zeros((4, 4, 3), dtype=np.uint8)
    def release(self): pass
class _SlowOnceWriter(object):
    def __init__(self): self.n = 0
    def write(self, frame):
        self.n += 1
        if self.n == 5: _time.sleep(0.2)
    def release(self): pass
_cam_dir = tempfile.mkdtemp(prefix='camtest_')
cam = _cr.CameraRecorder.__new__(_cr.CameraRecorder)
cam._log_python_t0 = _time.time(); cam.fps = 30.0; cam._cap = _StubCap(); cam._writer = _SlowOnceWriter()
cam.output_path = os.path.join(_cam_dir, 'v.avi'); cam._live_frame_path = os.path.join(_cam_dir, 'l.jpg')
cam._live_frame_write_interval = 10 ** 6; cam._cap_lock = _threading.Lock(); cam._latest_frame = None
cam._timestamps = []; cam._stop_event = None; cam._thread = None; cam._writer_thread = None
cam._write_queue = _queue.Queue(maxsize=60); cam.max_read_ms = 0.0; cam.max_write_ms = 0.0
cam._preview_widget = None; cam._app = None
cam.start()
_time.sleep(1.0)
cam.close()
cam_ts = [t for _, t in cam._timestamps]
cam_gap = max(b2 - a2 for a2, b2 in zip(cam_ts, cam_ts[1:]))
camera_ok = (cam_gap < 0.06 and cam._writer.n == len(cam_ts) and cam.max_write_ms >= 190
             and os.path.exists(os.path.join(_cam_dir, 'v_timestamps.csv')))
print("  camera: a 200ms video write leaves no frame gap > 60ms (max {0:.0f}ms), every frame "
      "written ({1}/{2}), CAMERA_MAX_WRITE_MS {3:.0f}: {4}".format(
          cam_gap * 1e3, cam._writer.n, len(cam_ts), cam.max_write_ms, camera_ok))
shutil.rmtree(_cam_dir, ignore_errors=True)

# Camera: a backlog of frames already in the driver must drain (2026-11-03). With the old
# whole-frame-interval throttle the loop read at most one frame per 1/fps, so a backlog never
# drained: every later frame was read ~5 frames late (and real sessions dropped to 28.5fps).
class _BackloggedCap(object):
    def __init__(self, backlog=5, fps=30.0):
        now = _time.perf_counter()
        self.iv = 1 / fps
        self.k = 0
        self.t_first = now - backlog * self.iv   # frames 0..backlog-1 are already waiting
        self.latency = []                        # read return - frame available, per frame
    def read(self):
        due = self.t_first + self.k * self.iv
        d = due - _time.perf_counter()
        if d > 0: _time.sleep(d)
        self.latency.append(_time.perf_counter() - due)
        self.k += 1
        return True, np.zeros((4, 4, 3), dtype=np.uint8)
    def release(self): pass
class _NullWriter(object):
    def write(self, frame): pass
    def release(self): pass
_cam_dir = tempfile.mkdtemp(prefix='camtest_')
cam = _cr.CameraRecorder.__new__(_cr.CameraRecorder)
cam._log_python_t0 = _time.time(); cam.fps = 30.0; cam._cap = _BackloggedCap(); cam._writer = _NullWriter()
cam.output_path = os.path.join(_cam_dir, 'v.avi'); cam._live_frame_path = os.path.join(_cam_dir, 'l.jpg')
cam._live_frame_write_interval = 10 ** 6; cam._cap_lock = _threading.Lock(); cam._latest_frame = None
cam._timestamps = []; cam._stop_event = None; cam._thread = None; cam._writer_thread = None
cam._write_queue = _queue.Queue(maxsize=60); cam.max_read_ms = 0.0; cam.max_write_ms = 0.0
cam._preview_widget = None; cam._app = None
cam.start()
_time.sleep(1.0)
cam.close()
_late = cam._cap.latency[len(cam._cap.latency) // 2:]   # second half of the run
backlog_ok = len(_late) > 0 and max(_late) < 0.02 and cam.compute_realized_fps() > 29.0
print("  camera: a 5-frame driver backlog drains -- 2nd-half read latency max {0:.1f}ms (< 20ms), "
      "{1:.1f}fps realized (> 29): {2}".format(max(_late) * 1e3 if _late else float('nan'),
                                               cam.compute_realized_fps() or 0.0, backlog_ok))
shutil.rmtree(_cam_dir, ignore_errors=True)
if _cam_timer:
    _bth._set_windows_timer_resolution(False)

# Full garbage collections are held off for a session and every collection is timed (2026-11-03:
# full collections stalled every thread for 46-87ms, growing with session length).
import gc as _gc
_gc_before = _gc.get_threshold()
_bth._hold_full_gc(True)
_gc_held = _gc.get_threshold()
_gc.collect()
_gc_ms = _bth.pop_gc_max_ms()
_gc_popped_again = _bth.pop_gc_max_ms()
_bth._hold_full_gc(False)
gc_ok = (_gc_held == (_gc_before[0], _gc_before[1], _bth.GC_FULL_THRESHOLD_HOLD)
         and _gc_ms > 0 and _gc_popped_again == 0.0
         and _gc.get_threshold() == _gc_before and _bth._gc_timer not in _gc.callbacks)
print("  gc: full collections held during a session (thresholds {0} -> {1}), a collection timed "
      "({2:.2f}ms), restored afterwards: {3}".format(_gc_before, _gc_held, _gc_ms, gc_ok))

section16_pass = race_ok and export_ok and camera_ok and backlog_ok and gc_ok
print("Section 16 result: {0}".format("PASS" if section16_pass else "FAIL -- see checks above"))

# ==================================================================================================
# Section 17: IncrementalSessionParser == parse_session_csv() on a file written in pieces
# ==================================================================================================

print()
print("=" * 100)
print("Section 17: incremental CSV parsing (live dashboard) vs full parse")
print("=" * 100)

import json as _json17


def _norm17(parsed):
    return _json17.dumps(parsed, sort_keys=True, default=str).replace('NaN', 'null')


tmp17 = tempfile.mkdtemp(prefix='incparse_')
try:
    path17 = os.path.join(tmp17, 'growing.csv')
    rows17 = [['INFO', 'pc', '', '', 'PROTOCOL-NAME', 'stage1_wheel_shaping'],
              ['VAL', 'pc', '', '', 'THRESHOLD_DEG', '3.5']]
    for i in range(30):
        rows17 += [['TRIAL', 'pc', '', '', 'New trial', ''],
                   ['EVENT', 'pc', '0.0{0}'.format(i % 10), '', '75', 'PC_QuiescenceMet'],
                   ['VAL', 'pc', '', '', 'WHEEL_POS', '{0}.1000,1.50,{0}.050000'.format(i)],
                   ['VAL', 'pc', '', '', 'WHEEL_POS', '{0}.1500,-2.00,{0}.100000'.format(i)],
                   ['END-TRIAL', 'pc', '', '', 'The trial ended', ''],
                   ['INFO', 'pc', '{0}.0'.format(i), '{0}.9'.format(i), 'TRIAL-BPOD-TIME', '0.9'],
                   ['STATE', 'pc', '0', '0.5', 'WheelPeriod', '0.5'],
                   ['STATE', 'pc', 'nan', 'nan', 'NoMovement', 'nan'],
                   ['VAL', 'pc', '', '', 'OUTCOME', 'Rewarded °'],   # non-ASCII on purpose
                   ['VAL', 'pc', '', '', 'LICK_TIMES_OUT', '']]
    import io as _io17
    buf = _io17.StringIO()
    csv.writer(buf, delimiter=';', lineterminator='\n').writerows(rows17)
    data17 = buf.getvalue().encode('utf-8')
    inc17 = session_csv_parser.IncrementalSessionParser(path17)
    open(path17, 'wb').close()
    pos, step, k = 0, 7, 0
    mid_states_ok = True
    with open(path17, 'ab') as f:
        while pos < len(data17):
            chunk = data17[pos:pos + step]          # chunks cut lines (and the UTF-8 char) apart
            f.write(chunk); f.flush()
            pos += len(chunk)
            step = 7 + (k * 13) % 61; k += 1
            _info, _sv, _tr = inc17.update()
            # a partially written trial must never look complete (the dashboard relies on this)
            for i_, tr_ in enumerate(_tr[:-1]):
                if not tr_['states']:
                    mid_states_ok = False
    same17 = _norm17(inc17.update()) == _norm17(session_csv_parser.parse_session_csv(path17))
    n_tr = len(inc17.result()[2])
finally:
    shutil.rmtree(tmp17, ignore_errors=True)
print("  file written in {0} odd-sized chunks (lines and a UTF-8 char split across reads) parses "
      "identically to a full parse: {1} ({2} trials)".format(k, same17, n_tr))
print("  every trial before the last is complete at every poll: {0}".format(mid_states_ok))

section17_pass = same17 and mid_states_ok and n_tr == 30
print("Section 17 result: {0}".format("PASS" if section17_pass else "FAIL -- see checks above"))

# ==================================================================================================
# Section 18: consumed-water accounting (Stage 1/2 logging + training log)
# ==================================================================================================

print()
print("=" * 100)
print("Section 18: ConsumedWaterTracker -- a drop counts once licked after delivery")
print("=" * 100)

from water_tracker import ConsumedWaterTracker

w18 = ConsumedWaterTracker(4.0)
w18.record_trial([], 1.0)                      # delivered, not licked yet
c1 = (w18.delivered_ul, w18.consumed_ul, w18.pending_ul) == (4.0, 0.0, 4.0)
w18.record_trial([0.2], None)                  # licked in the next (unrewarded) trial
c2 = (w18.consumed_ul, w18.pending_ul) == (4.0, 0.0)
w18.record_trial([0.5], 1.0)                   # lick only BEFORE this reward -> not consumed
c3 = (w18.consumed_ul, w18.pending_ul) == (4.0, 4.0)
w18.record_trial([], 1.0)
w18.record_trial([2.0], 1.0)                   # one lick consumes all three pooled drops
c4 = (w18.delivered_ul, w18.consumed_ul, w18.pending_ul) == (16.0, 16.0, 0.0)
for label, ok in (("unlicked drop stays pending", c1), ("a later trial's lick consumes it", c2),
                  ("a lick before delivery doesn't count", c3), ("pooled drops consumed at once", c4)):
    print("  {0}: {1}".format(label, ok))
section18_pass = c1 and c2 and c3 and c4
print("Section 18 result: {0}".format("PASS" if section18_pass else "FAIL -- see checks above"))

# ==================================================================================================
# Section 19: QC follow-ups -- monotonic keepalive module times, pre-trial VALs, lick chatter
# ==================================================================================================

print()
print("=" * 100)
print("Section 19: keepalive module times, TRIAL_INIT_START / pre-trial wheel rows, lick chatter")
print("=" * 100)

# (a) a fill row's module time is an estimate (host - offset); with the offset estimate moving
# DOWN between flushes it used to land after the next real sample's module time
fb19 = _FakeBpod()
r19 = _bth.TrialRunner(fb19, None, _time.time(), use_stream=False)
r19.stream = _FakeStream()
t19 = r19._now()
r19.stream.add(t19, 1.0)
r19.flush_wheel_log()
r19.stream.off = 0.2475                       # map tightened by 2.5 ms
r19.stream.add(t19 + 0.251, 2.0)              # real sample 1 ms after a fill row
r19.stream.samples[-1] = r19.stream.queue[-1] = (t19 + 0.251 - 0.2500, t19 + 0.251, 2.0)
r19.flush_wheel_log()
mods19 = [float(v.split(',')[2]) for k, v in fb19.rows if k == 'WHEEL_POS']
mono19 = all(b >= a for a, b in zip(mods19, mods19[1:]))
print("  module times never step backward across keepalive fill rows: {0} ({1} rows)".format(
    mono19, len(mods19)))

# (b) parser: TRIAL_INIT_START registered between END-TRIAL and the next TRIAL belongs to the next
# trial; WHEEL_POS rows before trial 1 are kept (filed under trial 1)
tmp19 = tempfile.mkdtemp(prefix='pretrial_')
try:
    p19 = os.path.join(tmp19, 's.csv')
    rows19 = [['INFO', 'pc', '', '', 'PROTOCOL-NAME', 'stage1_wheel_shaping'],
              ['VAL', 'pc', '', '', 'WHEEL_POS', '0.1,0.0,0.05'],
              ['VAL', 'pc', '', '', 'WHEEL_POS', '0.15,0.0,0.10'],
              ['VAL', 'pc', '', '', 'TRIAL_INIT_START', '1.0'],
              ['TRIAL', 'pc', '', '', 'New trial', ''],
              ['VAL', 'pc', '', '', 'WHEEL_POS', '1.1,0.5,1.05'],
              ['END-TRIAL', 'pc', '', '', 'The trial ended', ''],
              ['VAL', 'pc', '', '', 'OUTCOME', 'Rewarded'],
              ['VAL', 'pc', '', '', 'TRIAL_INIT_START', '2.0'],
              ['TRIAL', 'pc', '', '', 'New trial', ''],
              ['VAL', 'pc', '', '', 'TRIAL_INIT_START', '9.0'],    # older sessions: inside the trial
              ['END-TRIAL', 'pc', '', '', 'The trial ended', '']]
    with open(p19, 'w', newline='') as f:
        csv.writer(f, delimiter=';').writerows(rows19)
    _i19, sv19, tr19 = session_csv_parser.parse_session_csv(p19)
finally:
    shutil.rmtree(tmp19, ignore_errors=True)
pre_ok = (tr19[0]['vals'].get('TRIAL_INIT_START') == '1.0'
          and tr19[1]['vals'].get('TRIAL_INIT_START') == '9.0'
          and tr19[0]['vals'].get('OUTCOME') == 'Rewarded'
          and len(tr19[0]['vals'].get('WHEEL_POS', [])) == 3 and 'WHEEL_POS' not in sv19
          and 'TRIAL_INIT_START' not in sv19)
print("  TRIAL_INIT_START filed under its own trial, pre-trial-1 wheel rows kept: {0}".format(pre_ok))

# (c) lick chatter: an In < 40 ms after the previous Out is the same contact
merged19 = session_csv_parser.merge_lick_chatter([0.00, 0.05, 0.30, 0.45], [0.03, 0.08, 0.33, 0.48])
chatter_ok = merged19 == [0.00, 0.30, 0.45]
print("  In 20 ms after an Out merged, 120 ms after kept: {0} {1}".format(chatter_ok, merged19))

section19_pass = mono19 and pre_ok and chatter_ok
print("Section 19 result: {0}".format("PASS" if section19_pass else "FAIL -- see checks above"))

# ==================================================================================================
# Section 20: daily water total + session duration on the Bpod clock
# ==================================================================================================

print()
print("=" * 100)
print("Section 20: water_consumed_today() across sessions; training-log duration")
print("=" * 100)


def _write_session20(project, name, subject, n_rewarded, lick=True, reward_ul='7.0'):
    folder = os.path.join(project, 'experiments', 'Stage1', 'setups', 'Stage1', 'sessions', name)
    os.makedirs(folder)
    rows = [['INFO', 'pc', '', '', 'PROTOCOL-NAME', 'stage1_wheel_shaping'],
            ['INFO', 'pc', '', '', 'SUBJECT-NAME', "['{0}', 'x']".format(subject)],
            ['VAL', 'pc', '', '', 'REWARD_UL', reward_ul]]
    for i in range(n_rewarded):
        rows += [['TRIAL', 'pc', '', '', 'New trial', ''],
                 ['END-TRIAL', 'pc', '', '', 'The trial ended', ''],
                 ['INFO', 'pc', str(10.0 * i), str(10.0 * i + 1.5), 'TRIAL-BPOD-TIME', '1.5'],
                 ['STATE', 'pc', '0.5', '0.56', 'Reward', '0.06']]
        if lick:
            rows += [['EVENT', 'pc', '0.7', '', '68', 'Port1In'],
                     ['EVENT', 'pc', '0.75', '', '69', 'Port1Out']]
    with open(os.path.join(folder, name + '.csv'), 'w', newline='') as f:
        csv.writer(f, delimiter=';').writerows(rows)
    return os.path.join(folder, name + '.csv')


proj20 = tempfile.mkdtemp(prefix='daywater_')
try:
    _write_session20(proj20, '20261028-090000', 'M1', 10)            # 70 uL
    _write_session20(proj20, '20261028-100000', 'M1', 5)             # 35 uL
    _write_session20(proj20, '20261028-110000', 'M1', 5, lick=False) # delivered, never licked
    _write_session20(proj20, '20261028-120000', 'M2', 50)            # other animal
    _write_session20(proj20, '20261029-090000', 'M1', 50)            # next day
    now_csv = _write_session20(proj20, '20261028-130000', 'M1', 3)   # the session now starting
    tot20, names20 = session_csv_parser.water_consumed_today(proj20, 'M1', '20261028',
                                                             exclude_session='20261028-130000')
    dur20 = build_training_log.summarize_session(now_csv)['session_duration_s']
finally:
    shutil.rmtree(proj20, ignore_errors=True)
day_ok = abs(tot20 - 105.0) < 1e-9 and names20 == ['20261028-090000', '20261028-100000']
print("  same animal + same day only, consumed (licked) water only, current session excluded: "
      "{0} ({1:.0f} uL from {2})".format(day_ok, tot20, names20))
dur_ok = dur20 is not None and abs(dur20 - 21.5) < 1e-9
print("  session duration = last trial end - first trial start on the Bpod clock (21.5 s): "
      "{0} ({1})".format(dur_ok, dur20))

section20_pass = day_ok and dur_ok
print("Section 20 result: {0}".format("PASS" if section20_pass else "FAIL -- see checks above"))

# ==================================================================================================

print()
print("=" * 100)
print("Section 21: side-biased day halves the next day's Stage 2 starting threshold")
print("=" * 100)


def _write_session21(project, name, subject, outcomes, protocol='stage2_threshold_staircase'):
    folder = os.path.join(project, 'experiments', 'Stage2', 'setups', 'Stage2', 'sessions', name)
    os.makedirs(folder)
    rows = [['INFO', 'pc', '', '', 'PROTOCOL-NAME', protocol],
            ['INFO', 'pc', '', '', 'SUBJECT-NAME', "['{0}', 'x']".format(subject)]]
    for o in outcomes:
        rows += [['TRIAL', 'pc', '', '', 'New trial', ''],
                 ['VAL', 'pc', '', '', 'OUTCOME', o],
                 ['END-TRIAL', 'pc', '', '', 'The trial ended', '']]
    with open(os.path.join(folder, name + '.csv'), 'w', newline='') as f:
        csv.writer(f, delimiter=';').writerows(rows)


proj21 = tempfile.mkdtemp(prefix='biasday_')
try:
    none21 = session_csv_parser.previous_day_withheld(proj21, 'M1', '20261103', 'stage2_threshold_staircase')
    _write_session21(proj21, '20261030-090000', 'M1', ['Withheld'] * 50)          # older day
    _write_session21(proj21, '20261102-090000', 'M1', ['Rewarded'] * 6 + ['Withheld'] * 2 + ['NoMovement'] * 5)
    _write_session21(proj21, '20261102-100000', 'M1', ['Rewarded'] * 2)
    _write_session21(proj21, '20261102-110000', 'M2', ['Withheld'] * 50)          # other animal
    _write_session21(proj21, '20261102-120000', 'M1', ['Rewarded'] * 50, protocol='stage1_wheel_shaping')
    _write_session21(proj21, '20261103-090000', 'M1', ['Withheld'] * 50)          # today
    prev21 = session_csv_parser.previous_day_withheld(proj21, 'M1', '20261103', 'stage2_threshold_staircase')
    skip21 = session_csv_parser.previous_day_withheld(proj21, 'M1', '20261101', 'stage2_threshold_staircase')
    days21 = session_csv_parser.protocol_days_before(proj21, 'M1', '20261103', 'stage2_threshold_staircase')
    days21_early = session_csv_parser.protocol_days_before(proj21, 'M1', '20261030', 'stage2_threshold_staircase')
finally:
    shutil.rmtree(proj21, ignore_errors=True)
scan_ok = (none21 is None and prev21 == ('20261102', 2, 10, ['20261102-090000', '20261102-100000'])
           and skip21 == ('20261030', 50, 50, ['20261030-090000']))
print("  newest earlier day, this animal + Stage 2 only, sessions combined, NoMovement not a turn, "
      "today ignored, None without history: {0} ({1})".format(scan_ok, prev21))
_m = 12.5 / 35
_b = staircase.bias_day_start_fraction
halve_cases = [(_b(1.0, 0.26, 0.20, _m) * 35, 17.5), (_b(15.0 / 35, 0.20, 0.20, _m) * 35, 12.5),
               (_b(7.0 / 35, 0.21, 0.20, _m) * 35, 12.5), (_b(7.0 / 35, 0.10, 0.20, _m) * 35, 12.5),
               (_b(1.0, 0.19, 0.20, _m) * 35, 35.0), (_b(20.0 / 35, None, 0.20, _m) * 35, 20.0)]
halve_ok = all(abs(a - b) < 1e-9 for a, b in halve_cases)
print("  35->17.5, 15->12.5 (min), 7->12.5 biased or not, 19% and no history unchanged: {0} ({1})".format(
    halve_ok, [round(a, 2) for a, _ in halve_cases]))

days_ok = days21 == ['20261030', '20261102'] and days21_early == []
print("  Stage 2 day count (day-start rule only on days <= 3): this animal + Stage 2 only, one entry "
      "per day, today excluded: {0} ({1})".format(days_ok, days21))

_l = staircase.later_day_start_fraction
later_cases = [(_l(19.5 / 35, 30.0 / 35) * 35, 33.5), (_l(30.0 / 35, 20.0 / 35) * 35, 33.5),
               (_l(33.0 / 35, 34.0 / 35) * 35, 35.0), (_l(20.0 / 35, None) * 35, 23.5)]
later_ok = all(abs(a - b) < 1e-3 for a, b in later_cases)
print("  day >= 4 start: max(saved, yesterday's peak) + 3.5deg, cap 35, no peak -> saved: {0} ({1})".format(
    later_ok, [round(a, 2) for a, _ in later_cases]))
sigma_cases = [staircase.grow_direction_sigma(8.0), staircase.grow_direction_sigma(19.0),
               staircase.grow_direction_sigma(20.0)]
sigma_ok = sigma_cases == [10.0, 20.0, 20.0]
print("  direction sigma +2/day, ceiling 20: {0} ({1})".format(sigma_ok, sigma_cases))


def _recovery_turns(sigma, run=30):
    t = DirectionRatioTracker(history=['L', 'R'] * 20 + ['L'] * run, sigma=sigma)
    n = 0
    while t.over_used_side() == 'L' and n < 80:
        t.record('R')
        n += 1
    return n


recover8, recover20 = _recovery_turns(8.0), _recovery_turns(20.0)
recover_ok = recover20 > recover8
print("  a wider sigma needs more opposite turns to recover from a 30-turn run: {0} "
      "(sigma 8: {1}, sigma 20: {2})".format(recover_ok, recover8, recover20))

proj21b = tempfile.mkdtemp(prefix='daymax_')
try:
    for _name, _deg in [('20261109-090000', ['23.0', '26.5', '30.000000000000004', '19.5']),
                        ('20261109-100000', ['19.5', '23.0'])]:
        _folder = os.path.join(proj21b, 'experiments', 'Stage2', 'setups', 'Stage2', 'sessions', _name)
        os.makedirs(_folder)
        _rows = [['INFO', 'pc', '', '', 'PROTOCOL-NAME', 'stage2_threshold_staircase'],
                 ['INFO', 'pc', '', '', 'SUBJECT-NAME', "['M1', 'x']"]]
        for _d in _deg:
            _rows += [['TRIAL', 'pc', '', '', 'New trial', ''],
                      ['VAL', 'pc', '', '', 'THRESHOLD_DEG', _d],
                      ['END-TRIAL', 'pc', '', '', 'The trial ended', '']]
        with open(os.path.join(_folder, _name + '.csv'), 'w', newline='') as f:
            csv.writer(f, delimiter=';').writerows(_rows)
    max21 = session_csv_parser.day_max_threshold_deg(proj21b, 'M1', '20261109', 'stage2_threshold_staircase')
    max21_none = session_csv_parser.day_max_threshold_deg(proj21b, 'M1', '20261108', 'stage2_threshold_staircase')
finally:
    shutil.rmtree(proj21b, ignore_errors=True)
max_ok = max21 == 30.0 and max21_none is None
print("  yesterday's peak threshold over all that day's sessions, rounded: {0} ({1})".format(
    max_ok, max21))

section21_pass = scan_ok and halve_ok and days_ok and later_ok and sigma_ok and recover_ok and max_ok
print("Section 21 result: {0}".format("PASS" if section21_pass else "FAIL -- see checks above"))

# ==================================================================================================

print()
print("=" * 100)
print("Section 22: (retired 2026-11-11 -- Stage 3 side blocks replaced by fading scaffolds, see Section 35)")
print("=" * 100)
section22_pass = True
print("Section 22 result: {0}".format("PASS" if section22_pass else "FAIL -- see checks above"))

# ==================================================================================================

print()
print("=" * 100)
print("Section 23: A1: quiescence hold = truncated exponential scaled by q (IBL at q = 0.55)")
print("=" * 100)

import scipy.stats as _st23
_rng23 = np.random.RandomState(23)
q_checks = []
for _q in (0.1, 0.25, 0.55):
    _h = np.array([staircase.draw_quiescence_hold(_q, _rng23) for _ in range(20000)])
    _lo, _hi = staircase.QUIESCENCE_WINDOW_LO_FACTOR * _q, staircase.QUIESCENCE_WINDOW_HI_FACTOR * _q
    _in = bool(_h.min() >= _lo - 1e-12 and _h.max() <= _hi + 1e-12)
    _mean_ok = abs(_h.mean() / _q - 0.962) < 0.01
    # no mass piled on a bound: the share within 0.5% of the window width of each bound is ~0.5%
    _eps = 0.005 * (_hi - _lo)
    _at_bounds = float(np.mean((_h < _lo + _eps) | (_h > _hi - _eps)))
    _bounds_ok = _at_bounds < 0.02
    q_checks.append(_in and _mean_ok and _bounds_ok)
    print("  q={0:.2f}: window {1:.3f}-{2:.3f}s, observed {3:.3f}-{4:.3f}s, mean {5:.3f}s ({6:.3f}*q), "
          "{7:.1%} within 0.5% of a bound: {8}".format(_q, _lo, _hi, _h.min(), _h.max(), _h.mean(),
                                                       _h.mean() / _q, _at_bounds, q_checks[-1]))


def _ibl_texp(rng):   # iblrig base_choice_world.py: 0.2 + truncated_exponential(0.35, 0.2, 0.5)
    while True:
        x = rng.exponential(0.35)
        if 0.2 <= x <= 0.5:
            return 0.2 + x


_ibl = np.array([_ibl_texp(_rng23) for _ in range(20000)])
_ours = np.array([staircase.draw_quiescence_hold(0.55, _rng23) for _ in range(20000)])
_ks = _st23.ks_2samp(_ibl, _ours)
ibl_ok = _ks.pvalue > 0.01
print("  q=0.55 vs iblrig's own sampler: KS D={0:.4f}, p={1:.3f} (means {2:.3f} vs {3:.3f}s): {4}".format(
    _ks.statistic, _ks.pvalue, _ibl.mean(), _ours.mean(), ibl_ok))
ceiling_ok = staircase.QUIESCENCE_CEILING_S == 0.55 and staircase.QUIESCENCE_FLOOR_S == 0.1
print("  staircase floor/ceiling 0.10/0.55s: {0}".format(ceiling_ok))
section23_pass = all(q_checks) and ibl_ok and ceiling_ok

print("Section 23 result: {0}".format("PASS" if section23_pass else "FAIL -- see checks above"))

# ==================================================================================================

print()
print("=" * 100)
print("Section 24: B10: Stages 2-3 cap the quiescence scale at 0.25s, Stage 4 at 0.55s")
print("=" * 100)

_q24 = staircase.QuiescenceStaircase(current_s=0.2, ceiling_s=staircase.STAGE234_QUIESCENCE_CEILING_S)
for _ in range(400):
    _q24.record_outcome(True)
cap234_ok = abs(_q24.current_s - 0.25) < 1e-9
_q24b = staircase.QuiescenceStaircase(current_s=0.2)
for _ in range(400):
    _q24b.record_outcome(True)
cap5_ok = abs(_q24b.current_s - 0.55) < 1e-9
_q24c = staircase.QuiescenceStaircase(current_s=0.4, ceiling_s=staircase.STAGE234_QUIESCENCE_CEILING_S)
clamp_ok = abs(_q24c.current_s - 0.25) < 1e-9
_src24 = {}
for _stage_dir in ('stage2_threshold_staircase', 'stage3_tone_side_association', 'stage4_clicks_direction'):
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', _stage_dir, _stage_dir + '.py'),
              encoding='utf-8') as _f:
        _text24 = _f.read()
        _src24[_stage_dir] = ('234' if 'STAGE234_QUIESCENCE_CEILING_S' in _text24 else
                              '4' if 'STAGE4_QUIESCENCE_CEILING_S' in _text24 else None)
wiring_ok = (_src24['stage2_threshold_staircase'] == '234'
             and _src24['stage3_tone_side_association'] == '234'
             and _src24['stage4_clicks_direction'] == '4'
             and abs(staircase.STAGE4_QUIESCENCE_CEILING_S - 0.55) < 1e-9)
print("  Stage 2-3 staircase stops at 0.25s: {0}; Stage 4's (default) stops at 0.55s: {1}; a saved 0.40s "
      "is clamped to 0.25s in Stages 2-3: {2}; Stages 2-3 pass the 0.25s cap, Stage 4 its 0.55s: {3} {4}".format(
          cap234_ok, cap5_ok, clamp_ok, wiring_ok, _src24))
section24_pass = cap234_ok and cap5_ok and clamp_ok and wiring_ok

print("Section 24 result: {0}".format("PASS" if section24_pass else "FAIL -- see checks above"))

# ==================================================================================================

print()
print("=" * 100)
print("Section 25: A2: fixed ITIs in Stages 3-4 (correct 1.5s, error 7.0s), no ITI staircase")
print("=" * 100)

import re as _re25
_TASKS_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..')
STAGE_DIRS = {1: 'stage1_wheel_shaping', 2: 'stage2_threshold_staircase', 3: 'stage3_tone_side_association',
              4: 'stage4_clicks_direction'}   # the former Stage 5 was merged into Stage 4 on 2026-12-04


def stage_source(stage):
    """ A stage script's source text (used by the source-level checks from here on). """
    with open(os.path.join(_TASKS_DIR, STAGE_DIRS[stage], STAGE_DIRS[stage] + '.py'), encoding='utf-8') as f:
        return f.read()


def stage_var(stage, name):
    """ The literal value of a module-level `NAME = <number>` in a stage script, or None. """
    m = _re25.search(r'^' + name + r'\s*=\s*([0-9.]+)', stage_source(stage), _re25.M)
    return float(m.group(1)) if m else None


iti_checks = {}
for _st in (3, 4):
    _src = stage_source(_st)
    iti_checks[_st] = (stage_var(_st, 'VAR_ITI_S') == 1.5 and stage_var(_st, 'VAR_INCORRECT_ITI_S') == 7.0
                       and 'iti_staircase' not in _src and "state.set('iti_s'" not in _src
                       and "register_value('ITI_RESET_FROM_S'" in _src
                       and ('state_timer=iti_this_trial' in _src or 'state_timer=VAR_ITI_S' in _src))
print("  Stages 3-4: VAR_ITI_S 1.5, VAR_INCORRECT_ITI_S 7.0, no ITI staircase, never write 'iti_s', "
      "register ITI_RESET_FROM_S: {0}".format(iti_checks))
_ns25 = {'VAR_ITI_S': 1.5}
for _saved, _want in ((2.25, 2.25), (1.5, None), (1.3, None), (None, None)):
    # like StageState: .data, and get() raises on a missing key (None = no 'iti_s' saved, a
    # subject that never ran Stage 1/2 -- the 2026-11-16 KeyError)
    _d25 = {} if _saved is None else {'iti_s': _saved}
    _ns25['state'] = type('S', (), {'data': _d25, 'get': staticmethod(lambda k, d=_d25: d[k])})
    exec(_re25.search(r'^ITI_RESET_FROM_S = .*$', stage_source(3), _re25.M).group(0), _ns25)
    iti_checks['reset %s' % _saved] = _ns25['ITI_RESET_FROM_S'] == _want
print("  a saved 'iti_s' above 1.5s is reported, at or below it isn't: {0}".format(
    {k: v for k, v in iti_checks.items() if str(k).startswith('reset')}))
no_ramp_ok = not hasattr(staircase, 'new_iti_staircase') and not hasattr(staircase, 'STAGE34_ITI_STARTING_S')
print("  staircase.py has no ITI ramp left: {0}".format(no_ramp_ok))
section25_pass = all(iti_checks.values()) and no_ramp_ok

print("Section 25 result: {0}".format("PASS" if section25_pass else "FAIL -- see checks above"))

# ==================================================================================================

print()
print("=" * 100)
print("Section 26: A4: an abort costs the error ITI (AbortITI = VAR_INCORRECT_ITI_S)")
print("=" * 100)

abort_checks = {}
for _st in (3, 4):
    _src = stage_source(_st)
    _abort_iti = _re25.search(r"state_name='AbortITI',\s*state_timer=(\w+)", _src)
    # Stage 3 since 2026-12-16: a white-screen flash (0.1s since 12-17) (AbortPunish) inside the 7s, so AbortITI
    # is the remainder; the abort still costs VAR_INCORRECT_ITI_S in total.
    # Stage 4 the same since 2026-12-18 (premature handling ported from Stage 3).
    _iti_name = 'abort_iti_after_flash_s'
    abort_checks[_st] = ('VAR_ABORT_TIMEOUT' not in _src
                         and 'abort_timeout_this_trial = VAR_INCORRECT_ITI_S' in _src
                         and _abort_iti is not None and _abort_iti.group(1) == _iti_name
                         and 'abort_iti_after_flash_s = abort_timeout_this_trial - '
                             'VAR_ABORT_FLASH_S' in _src
                         and "runner.register('ABORT_ITI_S', abort_timeout_this_trial)" in _src)
print("  Stages 3-4: AbortITI lasts VAR_INCORRECT_ITI_S, no VAR_ABORT_TIMEOUT_* left, ABORT_ITI_S "
      "registered: {0}".format(abort_checks))
punish_checks = {_st: ('VAR_PUNISH_FLASH = False' in stage_source(_st)
                       and 'state_timer=PUNISH_STATE_S' in stage_source(_st)
                       and 'output_actions=PUNISH_OUTPUTS' in stage_source(_st)) for _st in (3, 4)}
print("  Stages 3-4: no LED / screen flash on errors (0s punish state, SoftCode only; Stage 4 also on "
      "aborts, Stage 3 flashes the screen on aborts -- section 39): {0}".format(punish_checks))
section26_pass = all(abort_checks.values()) and all(punish_checks.values())

print("Section 26 result: {0}".format("PASS" if section26_pass else "FAIL -- see checks above"))

# ==================================================================================================

print()
print("=" * 100)
print("Section 27: A5: J2 (crossing -> dot offset) is 0.3-0.6s in every stage, from one constant")
print("=" * 100)

j2_checks = {}
for _st in (1, 2, 3, 4):
    _src = stage_source(_st)
    j2_checks[_st] = ('VAR_DOT_DISAPPEAR_MIN_S = staircase.DOT_DISAPPEAR_MIN_S' in _src
                      and 'VAR_DOT_DISAPPEAR_MAX_S = staircase.DOT_DISAPPEAR_MAX_S' in _src
                      and 'uniform(VAR_DOT_DISAPPEAR_MIN_S, VAR_DOT_DISAPPEAR_MAX_S)' in _src)
window_ok = (staircase.DOT_DISAPPEAR_MIN_S, staircase.DOT_DISAPPEAR_MAX_S) == (0.3, 0.6)
print("  shared window 0.3-0.6s: {0}; every stage draws J2 from it (one window for both outcomes): "
      "{1}".format(window_ok, j2_checks))
section27_pass = window_ok and all(j2_checks.values())

print("Section 27 result: {0}".format("PASS" if section27_pass else "FAIL -- see checks above"))

# ==================================================================================================

print()
print("=" * 100)
print("Section 28: A6: initial cue 0.35s, and every trial's cue window has a click on its side")
print("=" * 100)

import click_train_v2 as _ct28
# Stage 4's own fixed cue is 0.5s since 2026-12-18 (D8); Stage 3 keeps CUE_DURATION_S = 0.35s.
cue_ok = (staircase.CUE_DURATION_S == 0.35 and staircase.STAGE4_CUE_S == 0.50 and 'VAR_STIM_DURATION_S = staircase.CUE_DURATION_S' in stage_source(3)
          and _re25.search(r'^VAR_STIM_DURATION_S = staircase\.STAGE4_CUE_S\b', stage_source(4), _re25.M) is not None)
print("  Stage 3 cue fixed at 0.35s, Stage 4's at 0.50s: {0}".format(cue_ok))
_rng28 = np.random.RandomState(28)
_n, _resampled, _empty = 20000, 0, 0
for _ in range(_n):
    _side = 'R' if _rng28.random_sample() < 0.5 else 'L'
    _c, _seed, _k = _ct28.draw_trial_clicks_with_cue('AOS', _side, 0.35, seed_rng=_rng28)
    _resampled += _k > 0
    _times = _c['right_times'] if _side == 'R' else _c['left_times']
    _empty += not np.any(np.asarray(_times) < 0.35)
    _again = _ct28.generate_trial_clicks('AOS', _side, rng=np.random.RandomState(_seed), stim_duration_s=0.35)
    assert list(_again['left_times']) == list(_c['left_times'])   # STIM_SEED reproduces the train
_raw_empty = sum(_ct28.generate_trial_clicks('AOS', 'R', rng=np.random.RandomState(s), stim_duration_s=0.35)['n_right'] == 0
                 for s in range(20000)) / 20000.0
resample_ok = _empty == 0 and _resampled / float(_n) < 0.005
print("  {0} draws at 0.35s: {1} with an empty cue side after resampling, {2:.2%} needed a redraw "
      "(raw empty-train rate {3:.2%}): {4}".format(_n, _empty, _resampled / float(_n), _raw_empty, resample_ok))
_c, _seed, _k = _ct28.draw_trial_clicks_with_cue('AOS', 'L', 0.35, train_duration_s=5.75, seed_rng=_rng28)
tail_ok = (max(_c['left_times']) > 1.0 and np.any(np.asarray(_c['left_times']) < 0.35) and _c['n_right'] == 0)
print("  a 5.75s train still needs a click inside the 0.35s cue window, and keeps clicking after it: "
      "{0}".format(tail_ok))
mig_checks = []
for _st in (3, 4):
    _src = stage_source(_st)
    mig_checks.append("register_value('STIM_DURATION_RESET_FROM_S'" in _src and 'draw_trial_clicks_with_cue' in _src)
print("  Stages 3-4 draw through draw_trial_clicks_with_cue, Stages 3/4 log a raised saved cue: {0}".format(mig_checks))
section28_pass = cue_ok and resample_ok and tail_ok and all(mig_checks)

print("Section 28 result: {0}".format("PASS" if section28_pass else "FAIL -- see checks above"))

# ==================================================================================================

print()
print("=" * 100)
print("Section 29: B3: the cue is fixed at 0.35s in Stages 3-4 (no cue-duration staircase)")
print("=" * 100)

cue_fixed = {}
for _st in (3, 4):
    _src = stage_source(_st)
    # Stage 4: its own fixed 0.50s (2026-12-18), saved at session end so 0.35 -> 0.50 logs once.
    cue_fixed[_st] = (('VAR_STIM_DURATION_S = staircase.CUE_DURATION_S' in _src
                       and "state.set('stim_duration_s'" not in _src) if _st == 3 else
                      (_re25.search(r'^VAR_STIM_DURATION_S = staircase\.STAGE4_CUE_S\b', _src, _re25.M) is not None
                       and "state.set('stim_duration_s', VAR_STIM_DURATION_S)" in _src
                       and "register_value('STIM_DURATION_CHANGED_FROM_S'" in _src))
    cue_fixed[_st] = (cue_fixed[_st] and 'stim_duration_staircase' not in _src
                      and ('CLICK_START_OFFSET_S + stim_duration_this_trial' in _src
                           or 'CLICK_START_OFFSET_S + VAR_STIM_DURATION_S' in _src))
for _st in (3, 4):
    cue_fixed['reset logged %d' % _st] = "register_value('STIM_DURATION_RESET_FROM_S'" in stage_source(_st)
gone_ok = not any(hasattr(staircase, n) for n in ('new_stim_duration_staircase', 'STAGE34_STIM_DURATION_STARTING_S'))
print("  Stages 3-4 play VAR_STIM_DURATION_S = CUE_DURATION_S, never write 'stim_duration_s', "
      "Stage 3/4 log a leftover saved value: {0}; staircase.py has no cue ramp: {1}".format(cue_fixed, gone_ok))
section29_pass = all(cue_fixed.values()) and gone_ok and staircase.CUE_DURATION_S == 0.35

print("Section 29 result: {0}".format("PASS" if section29_pass else "FAIL -- see checks above"))

# ==================================================================================================

print()
print("=" * 100)
print("Section 30: B8: the error flash comes 0.7-1.0s after the error crossing, never at a lick")
print("=" * 100)

flash_checks = {}
for _st in (3, 4):
    _src = stage_source(_st)
    _m = _re25.search(r"state_name='ErrorConsumption',\s*state_timer=(\w+),\s*state_change_conditions=\{([^}]*)\}", _src)
    flash_checks[_st] = (stage_var(_st, 'VAR_ERROR_FLASH_DELAY_MIN_S') == 0.7
                         and stage_var(_st, 'VAR_ERROR_FLASH_DELAY_MAX_S') == 1.0
                         and _m is not None and _m.group(1) == 'error_flash_delay_s' and 'Port1In' not in _m.group(2)
                         and "runner.register('ERROR_FLASH_DELAY_S', error_flash_delay_s)" in _src)
after_j2 = stage_var(3, 'VAR_ERROR_FLASH_DELAY_MIN_S') >= staircase.DOT_DISAPPEAR_MAX_S + 0.1 - 1e-9
print("  Stages 3-4: ErrorConsumption lasts error_flash_delay_s ~ U(0.7, 1.0), no Port1In exit, delay "
      "registered: {0}; the flash starts >= 100ms after the latest dot offset: {1}".format(flash_checks, after_j2))
section30_pass = all(flash_checks.values()) and after_j2

print("Section 30 result: {0}".format("PASS" if section30_pass else "FAIL -- see checks above"))

# ==================================================================================================

print()
print("=" * 100)
print("Section 31: B9: one threshold_fraction fallback for Stages 3-4")
print("=" * 100)

tf_checks = {_st: "'threshold_fraction': staircase.THRESHOLD_FRACTION_DEFAULT" in stage_source(_st)
             for _st in (3, 4)}
print("  Stages 3-4 fall back to staircase.THRESHOLD_FRACTION_DEFAULT ({0}): {1}".format(
    staircase.THRESHOLD_FRACTION_DEFAULT, tf_checks))
section31_pass = all(tf_checks.values()) and staircase.THRESHOLD_FRACTION_DEFAULT == 1.0

print("Section 31 result: {0}".format("PASS" if section31_pass else "FAIL -- see checks above"))

# ==================================================================================================

print()
print("=" * 100)
print("Section 32: B9: an attenuated-click session only counts down when it was a full session")
print("=" * 100)

att_checks = {_st: ("if _click_attenuation_remaining > 0 and session_trial_count >= VAR_TRIAL_COUNT_ADVANCE:"
                    in stage_source(_st)) for _st in (3, 4)}
print("  Stages 3/4 count an attenuated session only with >= VAR_TRIAL_COUNT_ADVANCE responded main "
      "trials: {0}".format(att_checks))
section32_pass = all(att_checks.values())

print("Section 32 result: {0}".format("PASS" if section32_pass else "FAIL -- see checks above"))

# ==================================================================================================

print()
print("=" * 100)
print("Section 33: B2: Stage 4 draws sides from the Hu debiaser and persist its history")
print("=" * 100)

hu_checks = {}
for _st in (4,):
    _src = stage_source(_st)
    hu_checks[_st] = ('debiaser.next_side(np.random)' in _src and 'next_side_after_error' not in _src
                      and 'VAR_DEBIAS_REPEAT_PROB' not in _src and "state.set('hu_debias_history'" in _src
                      and all("runner.register('%s'" % k in _src for k in
                              ('P_RIGHT_TARGET', 'E_RIGHT', 'E_LEFT', 'F_RIGHT_EMPIRICAL'))
                      # no same-side repeat after an abort since 2026-12-22 (per instruction)
                      and "trial_type = 'repeat'" not in _src and 'repeat_side' not in _src)
print("  Stage 4: Hu sides, P_RIGHT_TARGET/E_RIGHT/E_LEFT/F_RIGHT_EMPIRICAL registered, history "
      "saved, no same-side repeat after an abort: {0}".format(hu_checks))
section33_pass = all(hu_checks.values())

print("Section 33 result: {0}".format("PASS" if section33_pass else "FAIL -- see checks above"))

# ==================================================================================================

print()
print("=" * 100)
print("Section 34: Click-weight regression (Stages 3/4): listening agents pass, history agents don't")
print("=" * 100)

import choice_regression
_rng34 = np.random.RandomState(34)


def _reg_session(agent, n=150):
    d34 = debiasing.HuDebiaser()
    prev, trials34 = None, []
    for _ in range(n):
        side = d34.next_side(_rng34)
        choice = agent(side, prev)
        ok = choice == side
        d34.record(side, ok)
        prev = (choice, ok)
        trials34.append({'choice': choice, 'stim': side, 'rewarded': ok, 'fit': True})
    return choice_regression.fit_choice_regression(trials34)


def _listener(acc):
    return lambda side, prev: side if _rng34.random_sample() < acc else ('L' if side == 'R' else 'R')


def _wsls34(side, prev):
    if prev is None:
        return 'R'
    return prev[0] if prev[1] else ('L' if prev[0] == 'R' else 'R')


reg_rates = {}
for _name, _agent in (('perfect', _listener(1.0)), ('85% listener', _listener(0.85)),
                      ('win-stay/lose-shift', _wsls34), ('always right', lambda s, p: 'R'),
                      ('random', lambda s, p: 'R' if _rng34.random_sample() < 0.5 else 'L')):
    _fits = [_reg_session(_agent) for _ in range(20)]
    reg_rates[_name] = sum(f['criterion_met'] for f in _fits) / 20.0
    print("  {0}: criterion met in {1:.0%} of 20 simulated 150-trial sessions (mean z {2:.1f}, "
          "b_click {3:.2f})".format(_name, reg_rates[_name], np.mean([f['z_click'] for f in _fits]),
                                    np.mean([f['b_click'] for f in _fits])))
reg_ok = (reg_rates['perfect'] == 1.0 and reg_rates['85% listener'] == 1.0
          and reg_rates['win-stay/lose-shift'] == 0.0 and reg_rates['always right'] == 0.0
          and reg_rates['random'] <= 0.05)
_few = choice_regression.fit_choice_regression([{'choice': 'R', 'stim': 'R', 'rewarded': True, 'fit': True}] * 5)
_hist = choice_regression.build_design([
    {'choice': 'L', 'stim': 'L', 'rewarded': True, 'fit': False},      # warm-up: history only
    {'choice': None, 'stim': 'R', 'rewarded': False, 'fit': True},     # abort: skipped entirely
    {'choice': 'R', 'stim': 'L', 'rewarded': False, 'fit': True}])
design_ok = _few is None and _hist[0].tolist() == [[1.0, -1.0, -1.0, -1.0]] and _hist[1].tolist() == [1.0]
print("  too few trials -> no fit; a non-fit trial still sets the history terms, an abort is skipped: "
      "{0}".format(design_ok))
s4_src = stage_source(4)
wired_ok = all("runner.register('%s'" % k in s4_src for k in
               ('CLICK_WEIGHT', 'CLICK_WEIGHT_Z', 'PREV_CHOICE_WEIGHT', 'WIN_STAY_WEIGHT', 'CLICK_CRITERION_MET'))
print("  Stage 4 registers the weights and passes the criterion to its gate: {0}".format(
    wired_ok and 'click_criterion_met=click_criterion_met' in s4_src))
section34_pass = reg_ok and design_ok and wired_ok

print("Section 34 result: {0}".format("PASS" if section34_pass else "FAIL -- see checks above"))

# ==================================================================================================

print()
print("=" * 100)
print("Section 35: A7: Stage 3 fading scaffolds -- listening agents climb, history agents never qualify")
print("=" * 100)

import stage3_scaffold as _s3
import choice_regression as _cr35
_rng35 = np.random.RandomState(35)


def _s3_session(agent, progress, n_trials=180, warmup=20):
    """ One simulated Stage 3 session at `progress`; returns (new_progress, reward_rate, fit,
    n_fit_rows, n_noncorrection_main, advance_ready, flag). """
    d35 = debiasing.HuDebiaser()
    sides35 = _s3.Stage3Sides(d35, _s3.p_corr(progress['fade_step'], progress['asym_step']), _rng35)
    prev, prev_err, trials35, rewarded, n_main = None, None, [], 0, 0
    for i in range(n_trials):
        side, is_corr = sides35.next_side(prev_err)
        ttype = 'correction' if is_corr else ('warmup' if i < warmup else 'main')
        choice = agent(side, prev)
        ok = choice == side
        rewarded += ok
        if not is_corr:
            d35.record(side, ok)
        n_main += ttype == 'main'
        trials35.append({'choice': choice, 'stim': side, 'rewarded': ok, 'fit': ttype == 'main'})
        prev, prev_err = (choice, ok), (side if not ok else None)
    fit = _cr35.fit_choice_regression(trials35)
    met = bool(fit and fit['criterion_met'])
    qual = _s3.session_qualifies(n_main, 0.05, met)
    newp, _ev, adv, flag = _s3.end_session(progress, qual, fit['z_click'] if fit else None, met)
    return newp, rewarded / float(n_trials), fit, len(_cr35.build_design(trials35)[1]), n_main, adv, flag


def _listen85(side, prev):
    return side if _rng35.random_sample() < 0.85 else ('L' if side == 'R' else 'R')


def _wsls35(side, prev):
    if prev is None:
        return 'R'
    return prev[0] if prev[1] else ('L' if prev[0] == 'R' else 'R')


# A click-following agent climbs 0 -> 2 and becomes advance-ready after two consecutive qualifying
# sessions at the last step (the schedule is 0.8/0.4/0.2 since 2026-12-04; 2 at the last step since
# 2026-12-16, it was 1).
_p = dict(_s3.DEFAULT_PROGRESS)
_steps, _adv_at = [_p['fade_step']], None
for _sess in range(12):
    _p, _rate, _fit, _rows, _nmain, _adv, _flag = _s3_session(_listen85, _p)
    _steps.append(_p['fade_step'])
    if _adv and _adv_at is None:
        _adv_at = _sess + 1
climb_ok = _steps[:5] == [0, 1, 2, 2, 2] and _adv_at == 4
print("  85% click-follower: fade steps by session {0}, advance-ready after session {1}: {2}".format(
    _steps[:5], _adv_at, climb_ok))
excl_ok = _rows == _nmain
print("  the regression is fitted on main non-correction trials only ({0} rows = {1} main trials): "
      "{2}".format(_rows, _nmain, excl_ok))

# A click-blind win-stay/lose-shift agent: ~64% at step 0, ~55% at the last step (p_corr 0.2), never
# qualifies.
_wsls_rates, _wsls_met = {}, []
for _step in (0, 2):
    _rates = []
    for _ in range(15):
        _pp = dict(_s3.DEFAULT_PROGRESS)
        _pp['fade_step'] = _step
        _newp, _rate, _fit, _rows, _nmain, _adv, _flag = _s3_session(_wsls35, _pp, n_trials=400)
        _rates.append(_rate)
        _wsls_met.append(bool(_fit and _fit['criterion_met']))
    _wsls_rates[_step] = float(np.mean(_rates))
wsls_ok = (abs(_wsls_rates[0] - 0.64) < 0.03 and abs(_wsls_rates[2] - 0.55) < 0.03 and not any(_wsls_met))
print("  win-stay/lose-shift: rewarded {0:.1%} at step 0 (expect ~64%), {1:.1%} at step 2 (expect ~55%), "
      "criterion met in {2} of {3} sessions: {4}".format(
          _wsls_rates[0], _wsls_rates[2], sum(_wsls_met), len(_wsls_met), wsls_ok))

# Step back after 2 consecutive sessions with z < 1; a None z (too few trials) changes nothing.
# Since 2026-12-16 the last step (2) never steps back -- a warning instead -- so step 1 -> 0 is
# tested here (it was 2 -> 1).
_q = dict(_s3.DEFAULT_PROGRESS, fade_step=1, criterion_ever_met=True)
_q, _, _, _ = _s3.end_session(_q, False, 0.5, False)
_mid = _q['fade_step']
_q, _, _, _ = _s3.end_session(_q, False, None, False)
_q, _, _, _ = _s3.end_session(_q, False, 0.2, False)
_q2 = dict(_s3.DEFAULT_PROGRESS, fade_step=2, criterion_ever_met=True)
_q2, _, _, _ = _s3.end_session(_q2, False, 0.5, False)
_q2, _ev2, _, _ = _s3.end_session(_q2, False, 0.2, False)
stepback_ok = (_mid == 1 and _q['fade_step'] == 0 and _q['low_z_streak'] == 0
               and _q2['fade_step'] == 2 and any(e.startswith('WARNING') for e in _ev2))
print("  two sessions with z < 1 step back one step (1 -> 0), a no-fit session doesn't break the "
      "streak; at the last step a warning, no step back: {0}".format(stepback_ok))

# Reserve scaffold: on after 4 sessions at step 0 without the criterion, fades out over 4 qualifying
# sessions before step 1, triggers once; the flag comes at session 8. The scaffold is turned off
# (RESERVE_ASYM_ENABLED = False, 2026-12-14): first check that, then test the logic enabled.
_d = dict(_s3.DEFAULT_PROGRESS)
for _ in range(4):
    _d, _, _, _ = _s3.end_session(_d, False, 0.0, False)
_saved, _ev_off, _, _ = _s3.end_session(dict(_s3.DEFAULT_PROGRESS, asym_step=0, asym_used=True),
                                        False, 0.0, False)
off_ok = (_s3.RESERVE_ASYM_ENABLED is False and _d['asym_step'] is None and not _d['asym_used']
          and _saved['asym_step'] is None and _saved['asym_used']
          and any('cleared' in e for e in _ev_off)
          and "if stage3_scaffold.RESERVE_ASYM_ENABLED else None" in stage_source(3))
print("  reserve asymmetric threshold OFF by default: never triggers, a saved step is cleared and "
      "ignored by the task: {0}".format(off_ok))
_s3.RESERVE_ASYM_ENABLED = True
_r = dict(_s3.DEFAULT_PROGRESS)
for _ in range(4):
    _r, _, _, _flag4 = _s3.end_session(_r, False, 0.0, False)
on_ok = _r['asym_step'] == 0 and _s3.p_corr(_r['fade_step'], _r['asym_step']) == 0.8
_asym_trace = []
for _ in range(4):
    _r, _, _, _ = _s3.end_session(_r, True, 4.0, True)
    _asym_trace.append((_r['asym_step'], _r['fade_step']))
_r, _, _, _ = _s3.end_session(_r, True, 4.0, True)
fade_ok = _asym_trace == [(1, 0), (2, 0), (3, 0), (None, 0)] and _r['fade_step'] == 1
_f = dict(_s3.DEFAULT_PROGRESS, asym_used=True)
_flags = []
for _ in range(8):
    _f, _, _, _fl = _s3.end_session(_f, False, 0.0, False)
    _flags.append(_fl)
flag_ok = _flags == [False] * 7 + [True] and not _flag4
_s3.RESERVE_ASYM_ENABLED = False
print("  reserve asymmetric threshold: on after 4 sessions at step 0 ({0}), fades (asym, fade) {1} then "
      "step 1 ({2}); speaker-check flag only at session 8 ({3})".format(on_ok, _asym_trace, fade_ok, flag_ok))
frac_ok = (_s3.asym_fractions(0) == (0.40, 1.30) and _s3.asym_fractions(None) == (1.0, 1.0)
           and _s3.FADE_P_CORR == (0.8, 0.4, 0.2) and _s3.tail_mode(2) == 'cue_end'
           and _s3.tail_mode(1) == 'crossing' and _s3.ADVANCE_SESSIONS_AT_LAST_STEP == 2
           # a step saved under the old 6-step schedule is clamped to the last step
           and _s3.tail_mode(5) == 'cue_end' and _s3.p_corr(5) == 0.2
           and not _s3.end_session(dict(_s3.DEFAULT_PROGRESS, fade_step=4), True, 4.0, True)[2]
           and _s3.end_session(_s3.end_session(dict(_s3.DEFAULT_PROGRESS, fade_step=4), True, 4.0,
                                               True)[0], True, 4.0, True)[2])
_src3 = stage_source(3)
_cue_complete = _re25.search(r"state_name='CueComplete',.*?output_actions=(\[[^\]]*\])", _src3, _re25.S)
wiring_ok = (_cue_complete is not None and _cue_complete.group(1) == '[]'
             and 'Stage3Blocks' not in _src3 and 'BLOCK_INDEX' not in _src3
             and all("runner.register('%s'" % k in _src3 for k in
                     ('CLICK_STOP_S', 'N_CLICKS_PLAYED', 'P_CORR', 'FADE_STEP', 'CLICK_TAIL_MODE',
                      'CLICK_WEIGHT_Z', 'CLICK_CRITERION_MET', 'STAGE3_QUALIFYING'))
             and "'correction'" in _src3   # no abort repeats since 2026-12-22, correction trials kept
             and "trial_type = 'repeat'" not in _src3 and 'repeat_side' not in _src3
             and not hasattr(staircase, 'Stage3Blocks') and not hasattr(staircase, 'stage3_gates_met'))
print("  fade table / tail modes / asymmetric fractions: {0}; Stage 3 wiring (no STOP at CueComplete, "
      "no blocks, click-stop/fade/criterion VALs, correction trials, no abort repeats): {1}".format(frac_ok, wiring_ok))
section35_pass = (climb_ok and excl_ok and wsls_ok and stepback_ok and off_ok and on_ok and fade_ok
                  and flag_ok
                  and frac_ok and wiring_ok)

print("Section 35 result: {0}".format("PASS" if section35_pass else "FAIL -- see checks above"))

# ==================================================================================================

print()
print("=" * 100)
print("Section 36: B7: the warm-up ends on performance (>= 85%, <= 10 points side bias), 20-60 trials")
print("=" * 100)

def _warm(outcomes_fn, n=100, **kw):
    g = staircase.WarmupGate(**kw)
    i = 0
    while g.next_is_warmup() and i < n:
        side = 'R' if i % 2 else 'L'
        g.record(side, outcomes_fn(i, side))
        i += 1
    return g


_perfect = _warm(lambda i, s: True)
_bad = _warm(lambda i, s: i % 3 != 0)                 # 67% correct
_biased = _warm(lambda i, s: s == 'R' or i % 5 != 0)  # 100% on R, 80% on L: 20 points
_late = _warm(lambda i, s: i >= 30)                   # gets good after 30 trials
warm_ok = (_perfect.exit_reason == 'criterion' and _perfect.n_drawn == 20
           and _bad.exit_reason == 'cap' and _bad.n_drawn == 60
           and _biased.exit_reason == 'cap'
           and _late.exit_reason == 'criterion' and _late.n_drawn == 39)   # last 10 = 9/10 correct
print("  perfect -> criterion at 20 ({0}, {1}); 67% -> cap at 60 ({2}, {3}); side-biased -> cap ({4}); "
      "good from trial 30 -> criterion at 39 ({5}, {6}): {7}".format(
          _perfect.exit_reason, _perfect.n_drawn, _bad.exit_reason, _bad.n_drawn, _biased.exit_reason,
          _late.exit_reason, _late.n_drawn, warm_ok))
warm_wired = {}
for _st in (3, 4):
    _src = stage_source(_st)
    warm_wired[_st] = ('staircase.WarmupGate(' in _src and 'warmup.next_is_warmup()' in _src
                       and 'warmup.record(side, correct)' in _src and 'warmup_target' not in _src
                       and stage_var(_st, 'VAR_WARMUP_TRIAL_MAX') == 60
                       and "runner.register('WARMUP_EXIT_REASON'" in _src)
print("  Stages 3-4 use the gate and register WARMUP_EXIT_REASON: {0}".format(warm_wired))
section36_pass = warm_ok and all(warm_wired.values())

print("Section 36 result: {0}".format("PASS" if section36_pass else "FAIL -- see checks above"))

# ==================================================================================================

print()
print("=" * 100)
print("Section 37: Training log: a column for every session-by-session variable, no test sheets")
print("=" * 100)

import io
import openpyxl as _ox37
_col_keys = {k for k, _l in build_training_log.COLUMNS}
_persisted = set()
for _st in (1, 2, 3, 4):
    _persisted.update(_re25.findall(r"state\.set\('(\w+)'", stage_source(_st)))
_unmapped = sorted(k for k in _persisted if k not in build_training_log.STATE_KEY_COLUMNS)
_bad_cols = sorted(c for c in build_training_log.STATE_KEY_COLUMNS.values() if c and c not in _col_keys)
_field_cols = sorted(k for k, _v, _kind, _w in build_training_log.SESSION_VAL_FIELDS if k not in _col_keys)
guard_ok = not _unmapped and not _bad_cols and not _field_cols
print("  every persisted state key maps to a log column or is listed as internal: {0} (unmapped {1}, "
      "unknown columns {2}, fields without a column {3})".format(guard_ok, _unmapped, _bad_cols, _field_cols))
_wb37 = _ox37.Workbook()
_wb37.active.title = 'UM001'
_wb37.create_sheet('test_stage1')
_wb37.create_sheet('UMtest')
_wb37.create_sheet('UM002')
_removed = build_training_log.drop_test_sheets(_wb37)
drop_ok = _removed == ['test_stage1', 'UMtest'] and _wb37.sheetnames == ['UM001', 'UM002']
import xlsx_sheet_merge as _xm37
_b1, _b2 = io.BytesIO(), io.BytesIO()
_t = _ox37.Workbook(); _t.active.title = 'UM001'; _t.create_sheet('test_stage1'); _t.save(_b1)
_o = _ox37.Workbook(); _o.active.title = 'UM002'; _o.save(_b2)
_merged = _ox37.load_workbook(io.BytesIO(_xm37.merge_workbooks(_b1.getvalue(), _b2.getvalue(), {'UM002'})))
merge_ok = _merged.sheetnames == ['UM001', 'UM002']
print("  test sheets are dropped on build ({0}) and on a two-computer merge ({1}): {2}".format(
    _removed, _merged.sheetnames, drop_ok and merge_ok))
section37_pass = guard_ok and drop_ok and merge_ok

print("Section 37 result: {0}".format("PASS" if section37_pass else "FAIL -- see checks above"))

# ==================================================================================================

print()
print("=" * 100)
print("Section 38: per-box lick input (LICK_INPUT=BNC2 on training01)")
print("=" * 100)

import lick_input  # noqa: E402 -- _projects/_shared, already on sys.path for Section 16


def _write_session22(folder, name, lick_channel, lick_in, lick_out, n_rewarded=3):
    rows = [['INFO', 'pc', '', '', 'PROTOCOL-NAME', 'stage1_wheel_shaping'],
            ['INFO', 'pc', '', '', 'SUBJECT-NAME', "['M1', 'x']"],
            ['VAL', 'pc', '', '', 'REWARD_UL', '7.0']]
    if lick_channel:
        rows.append(['VAL', 'pc', '', '', 'LICK_INPUT', lick_channel])
    for i in range(n_rewarded):
        rows += [['TRIAL', 'pc', '', '', 'New trial', ''],
                 ['END-TRIAL', 'pc', '', '', 'The trial ended', ''],
                 ['INFO', 'pc', str(10.0 * i), str(10.0 * i + 1.5), 'TRIAL-BPOD-TIME', '1.5'],
                 ['STATE', 'pc', '0.5', '0.56', 'Reward', '0.06'],
                 ['EVENT', 'pc', '0.7', '', '68', lick_in],
                 ['EVENT', 'pc', '0.75', '', '69', lick_out],
                 # chatter: a second In 15 ms after the Out -- merged into one lick
                 ['EVENT', 'pc', '0.765', '', '68', lick_in],
                 ['EVENT', 'pc', '0.8', '', '69', lick_out],
                 # a stray edge on the OTHER input must not count
                 ['EVENT', 'pc', '0.9', '', '70', 'Port1In' if lick_in != 'Port1In' else 'BNC2High']]
    path = os.path.join(folder, name + '.csv')
    with open(path, 'w', newline='') as f:
        csv.writer(f, delimiter=';').writerows(rows)
    return path


tmp22 = tempfile.mkdtemp(prefix='lickinput_')
try:
    bnc_csv = _write_session22(tmp22, 'bnc', 'BNC2', 'BNC2High', 'BNC2Low')
    old_csv = _write_session22(tmp22, 'old', None, 'Port1In', 'Port1Out')
    res22 = {}
    for label, path in (('bnc', bnc_csv), ('old', old_csv)):
        info, svals, trials = session_csv_parser.parse_session_csv(path)
        inc_trials = session_csv_parser.IncrementalSessionParser(path).update()[2]
        res22[label] = {
            'events': trials[0].get('lick_events'),
            'licks': [session_csv_parser.trial_licks(t) for t in trials],
            'consumed': [session_csv_parser.classify_trial(
                t, session_csv_parser.PROTOCOL_CONFIG['stage1_wheel_shaping'])[3] for t in trials],
            'water': session_csv_parser.session_water_consumed(info, svals, trials),
            'log_licks': build_training_log.summarize_session(path)['lick_count'],
            'inc_same': [session_csv_parser.trial_licks(t) for t in inc_trials]
                        == [session_csv_parser.trial_licks(t) for t in trials],
        }
finally:
    shutil.rmtree(tmp22, ignore_errors=True)
bnc22, old22 = res22['bnc'], res22['old']
parse_ok = (bnc22['events'] == ('BNC2High', 'BNC2Low') and old22['events'] == ('Port1In', 'Port1Out')
            and bnc22['licks'] == [[0.7]] * 3 and old22['licks'] == [[0.7]] * 3
            and bnc22['consumed'] == [True] * 3 and abs((bnc22['water'] or 0) - 21.0) < 1e-9
            and bnc22['log_licks'] == 3 and old22['log_licks'] == 3
            and bnc22['inc_same'] and old22['inc_same'])
print("  LICK_INPUT=BNC2 session: BNC2High/Low read as licks (chatter merged, stray Port1In "
      "ignored), consumed water + training-log licks; no LICK_INPUT = Port1; incremental parser "
      "agrees: {0} ({1} / {2})".format(parse_ok, bnc22, old22))
map_ok = (lick_input.lick_input('TRAINING01') == 'BNC2' and lick_input.lick_input('training01') == 'BNC2'
          and lick_input.lick_input('TRAINING03') == 'Port1'
          and lick_input.lick_events('BNC2') == ('BNC2High', 'BNC2Low')
          and lick_input.lick_events('Port1') == ('Port1In', 'Port1Out')
          and lick_input.lick_events('Port1') == session_csv_parser.lick_event_names('Port1')
          and lick_input.lick_events('BNC2') == session_csv_parser.lick_event_names('BNC2'))
print("  lick_input: TRAINING01 -> BNC2, other boxes -> Port1, same event names as the parser: "
      "{0}".format(map_ok))



class _FakeBpod38:
    class hardware:
        class channels:
            event_names = None


def _named38(computer, names):
    b = _FakeBpod38()
    b.hardware = type('H', (), {})()
    b.hardware.channels = type('C', (), {})()
    b.hardware.channels.event_names = list(names)
    first = lick_input.name_lick_events(b, lick_input.lick_input(computer))
    again = lick_input.name_lick_events(b, lick_input.lick_input(computer))
    return first, again, b.hardware.channels.event_names


_names38 = ['Port1In', 'Port1Out', 'BNC1High', 'BNC1Low', 'BNC2High', 'BNC2Low', 'Tup']
_r01 = _named38('TRAINING01', _names38)
_r03 = _named38('TRAINING03', _names38)
_regs38 = []
_reg_bpod38 = type('R', (), {'register_value': lambda self, k, v: _regs38.append((k, v))})()
_old_cn38 = os.environ.get('COMPUTERNAME')
os.environ['COMPUTERNAME'] = 'TRAINING01'
try:
    lick_input.register_lick_input(_reg_bpod38)
finally:
    if _old_cn38 is None:
        os.environ.pop('COMPUTERNAME', None)
    else:
        os.environ['COMPUTERNAME'] = _old_cn38
name_ok = (_r01[0] is True and _r01[1] is False
           and _r01[2] == ['Port1In_unwired', 'Port1Out_unwired', 'BNC1High', 'BNC1Low',
                           'Port1In', 'Port1Out', 'Tup']
           and _r03 == (False, False, _names38)
           and lick_input.lick_events() == ('Port1In', 'Port1Out')
           and _regs38 == [('LICK_INPUT', 'Port1'), ('LICK_INPUT_PHYSICAL', 'BNC2')]
           and session_csv_parser.lick_event_names('Port1') == lick_input.lick_events())
print("  Same lick names on every box: training01's BNC2 events relabeled Port1In/Port1Out "
      "(physical Port1 -> *_unwired, idempotent), Port1 boxes untouched, LICK_INPUT=Port1 + "
      "LICK_INPUT_PHYSICAL=BNC2: {0} ({1} / {2} / {3})".format(name_ok, _r01, _r03, _regs38))

section38_pass = parse_ok and map_ok and name_ok
print("Section 38 result: {0}".format("PASS" if section38_pass else "FAIL -- see checks above"))

# ==================================================================================================

print()
print("=" * 100)
print("Section 39: Stage 3 rules of 2026-12-16 -- no delay, dot jitter, cue_end, premature trials, gate")
print("=" * 100)

import random as _rnd39
import stage3_scaffold as _s39
import click_train_v2 as _ct39
_src39_3, _src39_4 = stage_source(3), stage_source(4)

# 1. Jitter draws uniform on 0.05-0.25s (the task's own random.uniform over its constants).
_jmin, _jmax = stage_var(3, 'VAR_DOT_ONSET_JITTER_MIN_S'), stage_var(3, 'VAR_DOT_ONSET_JITTER_MAX_S')
_r39 = _rnd39.Random(39)
_draws = np.array([_r39.uniform(_jmin, _jmax) for _ in range(20000)])
_hist, _ = np.histogram(_draws, bins=10, range=(0.05, 0.25))
jitter_ok = (_jmin == 0.05 and _jmax == 0.25 and _draws.min() >= 0.05 and _draws.max() <= 0.25
             and _hist.min() > 0.9 * _hist.mean() and _hist.max() < 1.1 * _hist.mean()
             and stage_var(3, 'VAR_DOT_PAINT_LAG_S') == 0.043
             and 'max(0.0, dot_onset_jitter_s - VAR_DOT_PAINT_LAG_S)' in _src39_3)
print("  1. jitter U({0}, {1})s, flat over 10 bins (min/max bin {2}/{3} of {4:.0f}), timer = jitter - "
      "0.043s paint lag: {5}".format(_jmin, _jmax, _hist.min(), _hist.max(), _hist.mean(), jitter_ok))

# 2. No delay in Stage 3, nor in Stage 4 since 2026-12-18 (D1).
nodelay_ok = ("state_name='DelayPeriod'" not in _src39_3 and 'VAR_DELAY_DURATION_' not in _src39_3
              and "state_name='DelayPeriod'" not in _src39_4 and 'VAR_DELAY_DURATION_' not in _src39_4)
print("  2. Stages 3 and 4 have no DelayPeriod / VAR_DELAY_DURATION_*: {0}".format(nodelay_ok))

# 3. The gate fails on each condition alone; 2 consecutive qualifying sessions at the last step.
gate_ok = (_s39.session_qualifies(100, 0.29, True)
           and not _s39.session_qualifies(99, 0.29, True)
           and not _s39.session_qualifies(100, 0.30, True)
           and not _s39.session_qualifies(100, 0.29, False))
_g = dict(_s39.DEFAULT_PROGRESS, fade_step=2, criterion_ever_met=True)
_g, _, _adv1, _ = _s39.end_session(_g, True, 4.0, True)
_g, _, _adv2, _ = _s39.end_session(_g, False, 4.0, False)   # a non-qualifying session resets
_g, _, _adv3, _ = _s39.end_session(_g, True, 4.0, True)
_g, _, _adv4, _ = _s39.end_session(_g, True, 4.0, True)
advance_ok = (not _adv1 and not _adv2 and not _adv3 and _adv4
              and 'premature_rate' in _src39_3 and 'session_qualifies(session_trial_count, premature_rate_main' in _src39_3)
print("  3. gate fails on n < 100, premature rate >= 0.30, or no click criterion, each alone ({0}); "
      "advance needs 2 consecutive qualifying sessions at the last step ({1})".format(gate_ok, advance_ok))

# 4. The last step never steps back, however long z stays low; a warning instead.
_w = dict(_s39.DEFAULT_PROGRESS, fade_step=2, criterion_ever_met=True)
_warns = 0
for _ in range(6):
    _w, _ev39, _, _ = _s39.end_session(_w, False, 0.1, False)
    _warns += sum(1 for e in _ev39 if e.startswith('WARNING'))
nostepback_ok = _w['fade_step'] == 2 and _warns == 3 and "'STAGE3_LOW_Z_WARNING'" in _src39_3
print("  4. 6 sessions with z < 1 at the last step: still step {0}, {1} warnings: {2}".format(
    _w['fade_step'], _warns, nostepback_ok))

# 5. Training log counts attempts (bug 6): UM001 20261215-133436 -> 385 trials, abort rate 0.44.
_um001 = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'experiments', 'Stage3',
                      'setups', 'Stage3', 'sessions', '20261215-133436', '20261215-133436.csv')
_row39 = build_training_log.summarize_session(_um001) if os.path.exists(_um001) else None
recount_ok = (_row39 is not None and _row39['trial_count'] == 385
              and abs(_row39['abort_rate'] - 0.44) < 0.005)
print("  5. UM001 20261215-133436 recomputed: {0} trials, abort rate {1} (expect 385, 0.44): {2}".format(
    _row39 and _row39['trial_count'], _row39 and round(_row39['abort_rate'], 3), recount_ok))

# 6. 'cue_end': a 0.35s train, no click at/after 0.35s; 'crossing': the train outlasts the longest
#    jitter + the response window.
_cue = stage_var(3, 'VAR_STIM_DURATION_S') or staircase.CUE_DURATION_S
_resp = stage_var(3, 'VAR_RESPONSE_TIMEOUT_S')
_cross_train = _cue + _jmax + _resp + 0.1
_late, _short = 0, 0
for _i in range(200):
    _cl = _ct39.draw_trial_clicks_with_cue('AOS', 'L' if _i % 2 else 'R', _cue, train_duration_s=_cue)[0]
    _late += sum(1 for t in list(_cl['left_times']) + list(_cl['right_times']) if t >= _cue)
_wave = _ct39.build_waveform(_cl, 44100, stim_duration_s=_cue)[0]
_clx = _ct39.draw_trial_clicks_with_cue('AOS', 'R', _cue, train_duration_s=_cross_train)[0]
_wavex = _ct39.build_waveform(_clx, 44100, stim_duration_s=_cross_train)[0]
train_ok = (_s39.tail_mode(2) == 'cue_end' and _s39.tail_mode(0) == 'crossing' and _late == 0
            and len(_wave) / 44100.0 >= _cue
            # silent once the last possible click (starting just before 0.35s) has ended
            and np.all(_wave[int((_ct39.CLICK_START_OFFSET_S + _cue + _ct39.VAR_CLICK_DURATION_S)
                                 * 44100) + 2:] == 0)
            and _cross_train > _cue + _jmax + _resp and len(_wavex) / 44100.0 > _cue + _jmax + _resp
            and "VAR_STIM_DURATION_S + VAR_DOT_ONSET_JITTER_MAX_S + VAR_RESPONSE_TIMEOUT_S + 0.1" in _src39_3)
print("  6. cue_end: 0.35s train, {0} clicks at/after 0.35s in 200 trains, silent after; crossing train "
      "{1:.2f}s > jitter max + response window: {2}".format(_late, _cross_train, train_ok))

# 7. wheel_travel_deg: still -> 0; a +-180 wrap is a small step; a zero reset is not movement; a 3deg
#    movement is over the 2deg limit. (A movement size only: no position is unwrapped.)
_wt = _bth.wheel_travel_deg
travel_ok = (_wt([], ()) == 0.0 and _wt([(0.0, 5.0)], ()) == 0.0
             and abs(_wt([(0.0, 179.0), (0.01, -179.5)], ()) - 1.5) < 1e-9
             and _wt([(0.0, 8.0), (0.02, 0.3)], (0.01,)) == 0.0
             and abs(_wt([(0.0, 8.0), (0.02, 0.3), (0.04, 1.3)], (0.01,)) - 1.0) < 1e-9
             and _wt([(0.0, 0.0), (0.03, 1.5), (0.06, 3.0)], ()) == 3.0
             and _wt([(0.0, 0.0), (0.03, 1.5), (0.06, 3.0)], ()) > stage_var(3, 'VAR_PRE_DOT_STILL_DEG')
             and stage_var(3, 'VAR_PRE_DOT_STILL_WINDOW_S') == 0.1
             and 'PC_NotStill' in _bth.PC_EVENT_CODES and _bth.PC_EVENT_CODES['PC_NotStill'] == 3)
print("  7. wheel_travel_deg: still 0, wrap 179 -> -179.5 = 1.5deg, zero reset dropped, 3deg > 2deg "
      "limit; PC_NotStill = SoftCode3: {0}".format(travel_ok))

# Wiring: premature routes in the source. The dot is the go cue: no early-turn guard (removed the
# same day, per instruction) -- WheelDotPeriod is the whole response window again.
_dot_on = _re25.search(r"state_name='DotOn',.*?state_change_conditions=\{(.*?)\}", _src39_3, _re25.S)
_wdp = _re25.search(r"state_name='WheelDotPeriod',\s*state_timer=(\w+),\s*state_change_conditions=\{(.*?)\}",
                    _src39_3, _re25.S)
wiring39_ok = (_dot_on is not None and 'PC_EVENT_NOT_STILL' in _dot_on.group(1)
               and 'wheel_abort_event_neg' in _dot_on.group(1)
               and "state_name='WheelResponse'" not in _src39_3 and "state_name='EarlyTurn'" not in _src39_3
               and 'VAR_EARLY_TURN_S' not in _src39_3
               and _wdp is not None and _wdp.group(1) == 'VAR_RESPONSE_TIMEOUT_S'
               and "'Reward'" in _wdp.group(2) and "'ErrorConsumption'" in _wdp.group(2)
               and "state_name='PrematureITI'" in _src39_3
               and "state_name='WheelResponse'" not in _src39_4
               and "'jitter' if was_visited(cue_visited, 'DotOnsetDelay')" in _src39_3)
print("  wiring: DotOn -> MovedBeforeDot on PC_NotStill and 10deg aborts, no early-turn guard "
      "(WheelDotPeriod = the 5s choice window), PrematureITI, ABORT_EPOCH 'jitter'; Stage 4 untouched: "
      "{0}".format(wiring39_ok))

# Aborts (turns before the dot) flash the stimulus screen white -- no LED -- for 0.1s (0.5s until 2026-12-17) inside the 7s;
# errors don't flash. Its own SoftCode (4), which is what the render loop flashes on.
_ap = _re25.search(r"state_name='AbortPunish',\s*state_timer=(\w+),.*?output_actions=(\w+)\)", _src39_3, _re25.S)
_pp = _re25.search(r"state_name='PrematurePunish',\s*state_timer=(\w+),.*?output_actions=(\w+)\)", _src39_3, _re25.S)
_ep = _re25.search(r"state_name='ErrorPunish',\s*state_timer=(\w+),.*?output_actions=(\w+)\)", _src39_3, _re25.S)
flash39_ok = (stage_var(3, 'VAR_ABORT_FLASH_S') == 0.1 and stage_var(3, 'SOFTCODE_ABORT_FLASH') == 4
              and "ABORT_PUNISH_OUTPUTS = [('SoftCode', SOFTCODE_ABORT_FLASH)]" in _src39_3
              and _ap is not None and _ap.groups() == ('VAR_ABORT_FLASH_S', 'ABORT_PUNISH_OUTPUTS')
              and _pp is not None and _pp.groups() == ('VAR_ABORT_FLASH_S', 'ABORT_PUNISH_OUTPUTS')
              and _ep is not None and _ep.groups() == ('PUNISH_STATE_S', 'PUNISH_OUTPUTS')
              and 'VAR_PUNISH_FLASH = False' in _src39_3
              and 'punish_softcode=SOFTCODE_ABORT_FLASH' in _src39_3
              and 'punish_flash_s=VAR_ABORT_FLASH_S' in _src39_3
              and "state_timer=abort_iti_after_flash_s" in _src39_3)
print("  aborts: 0.1s white screen (SoftCode 4, no LED) inside the 7s, errors dark: {0}".format(flash39_ok))

section39_pass = (jitter_ok and nodelay_ok and gate_ok and advance_ok and nostepback_ok and recount_ok
                  and train_ok and travel_ok and wiring39_ok and flash39_ok)
print("Section 39 result: {0}".format("PASS" if section39_pass else "FAIL -- see checks above"))

# ==================================================================================================

print()
print("=" * 100)
print("Section 40: per-animal overrides (subject_overrides.py) -- UM002 only")
print("=" * 100)

import subject_overrides as _so
import click_train_v2 as _ct40

# 1. Only UM002 is overridden; every other subject gets exactly the defaults.
only_ok = (list(_so.OVERRIDES) == ['UM002']
           and _so.click_frequencies('UM002', 4000, 10000) == (4000, 8000)
           and _so.click_frequencies('UM001', 4000, 10000) == (4000, 10000)
           and _so.click_frequencies('test', 4000, 10000) == (4000, 10000)
           and _so.frequency_override_label('UM002') == 'R=8000'
           and _so.frequency_override_label('UM001') is None
           and _so.right_turn_threshold('UM001', None, 35.0) is None
           and _so.right_turn_threshold('UM001', 15.0, 35.0) is None)
print("  1. only UM002 overridden (8 kHz right clicks, right-turn threshold); UM001/test get the "
      "defaults and no threshold: {0}".format(only_ok))

# 2. The right-turn schedule: 15 -> +5 per good session (>= 100 responded, >= 40% right), capped at
#    the normal threshold, after which the override stops applying.
sched_ok = (_so.right_turn_threshold('UM002', None, 35.0) == 15.0
            and _so.right_turn_threshold('UM002', 25.0, 35.0) == 25.0
            and _so.right_turn_threshold('UM002', 35.0, 35.0) is None
            and _so.next_right_turn_threshold(15.0, 100, 40, 35.0) == 20.0
            and _so.next_right_turn_threshold(15.0, 100, 39, 35.0) == 15.0
            and _so.next_right_turn_threshold(15.0, 99, 60, 35.0) == 15.0
            and _so.next_right_turn_threshold(33.0, 200, 120, 35.0) == 35.0)
print("  2. right-turn threshold 15deg, +5 after >= 40% right turns over >= 100 responded, capped at "
      "35 then off: {0}".format(sched_ok))

# 3. No calibration fit for an overridden frequency -> refuse; other subjects never checked.
class _NoFit(object):
    def get_amplitude_for_spl(self, channel, frequency_hz, target):
        raise ValueError('no fit')
class _Fit(object):
    def get_amplitude_for_spl(self, channel, frequency_hz, target):
        return 0.4
try:
    _so.require_sound_calibration('UM002', 70.0, calibration=_NoFit())
    _refused = False
except RuntimeError:
    _refused = True
_so.require_sound_calibration('UM002', 70.0, calibration=_Fit())
_so.require_sound_calibration('UM001', 70.0, calibration=_NoFit())   # no override: never checked
cal_ok = _refused
print("  3. UM002 refuses to start without an 8 kHz fit, starts with one; UM001 never checked: "
      "{0}".format(cal_ok))

# 4. build_waveform: defaults byte-identical to passing the default frequencies; 8 kHz right channel.
_cl40 = _ct40.draw_trial_clicks_with_cue('AOS', 'R', 0.35, train_duration_s=0.35)[0]
_l0, _r0 = _ct40.build_waveform(_cl40, 44100, stim_duration_s=0.35)
_l1, _r1 = _ct40.build_waveform(_cl40, 44100, stim_duration_s=0.35,
                                left_freq_hz=_ct40.VAR_LEFT_FREQ_HZ, right_freq_hz=_ct40.VAR_RIGHT_FREQ_HZ)
_l8, _r8 = _ct40.build_waveform(_cl40, 44100, stim_duration_s=0.35, right_freq_hz=8000)
_seg = _r8[int(0.03 * 44100):]   # after the bilateral onset pulse: right clicks only
_spec = np.abs(np.fft.rfft(_seg))
_peak_hz = np.fft.rfftfreq(len(_seg), 1.0 / 44100)[int(np.argmax(_spec))]
wave_ok = (np.array_equal(_l0, _l1) and np.array_equal(_r0, _r1) and abs(_peak_hz - 8000) < 150
           and np.array_equal(_l8[int(0.03 * 44100):], _l0[int(0.03 * 44100):]))
print("  4. build_waveform defaults unchanged; right channel at 8 kHz peaks at {0:.0f} Hz: {1}".format(
    _peak_hz, wave_ok))

# 5. Dot geometry: the dot reaches the same edge offset at -15deg (right turn) as at +35deg.
try:
    import dot_display as _dd40
    import types as _types40
    _obj = _types40.SimpleNamespace(_deg_to_px_gain=None, _neg_deg_to_px_gain=None)
    _edge = 0.9 * 3072.0
    _dd40.DotDisplay.set_deg_to_px_gains(_obj, -_edge / 15.0, -_edge / 35.0)
    _off_neg = -15.0 * _dd40.DotDisplay._gain_for(_obj, -15.0)
    _off_pos = 35.0 * _dd40.DotDisplay._gain_for(_obj, 35.0)
    _sym = _types40.SimpleNamespace()
    _dd40.DotDisplay.set_deg_to_px_gain(_sym, -2.0)
    gain_ok = (abs(_off_neg - _edge) < 1e-6 and abs(_off_pos + _edge) < 1e-6
               and _dd40.DotDisplay._gain_for(_sym, -10.0) == -2.0
               and _dd40.DotDisplay._gain_for(_sym, 10.0) == -2.0)
except ImportError as _e40:   # no Qt on this machine
    print("    (dot_display not importable: {0})".format(_e40))
    gain_ok = False
print("  5. per-direction dot gain: edge at -15deg and at +35deg; one gain still symmetric: {0}".format(gain_ok))

# 6. The stage scripts: the override only through the else-free normal path; new key mapped.
_s3_40, _s4_40 = stage_source(3), stage_source(4)
wiring40_ok = ('NEG_RESPONSE_THRESHOLD_DEG = VAR_RESPONSE_THRESHOLD_DEG if RIGHT_TURN_DEG is None else RIGHT_TURN_DEG' in _s3_40
               and 'if RIGHT_TURN_DEG is not None:' in _s3_40
               and "CLICK_FREQ_KWARGS = ({'left_freq_hz': LEFT_HZ, 'right_freq_hz': RIGHT_HZ}" in _s3_40
               and 'if CLICK_FREQ_OVERRIDE is not None else {})' in _s3_40
               and 'stim_duration_s=VAR_CLICK_TRAIN_S, **CLICK_FREQ_KWARGS)' in _s3_40
               and 'stim_duration_s=VAR_STIM_DURATION_S, **CLICK_FREQ_KWARGS)' in _s4_40
               and 'RIGHT_TURN_DEG' not in _s4_40
               and build_training_log.STATE_KEY_COLUMNS.get('right_turn_threshold_deg') == 'right_turn_threshold_next_deg')
print("  6. stage wiring (Stage 3 threshold + frequencies, Stage 4 frequencies only), persisted key "
      "mapped: {0}".format(wiring40_ok))

section40_pass = only_ok and sched_ok and cal_ok and wave_ok and gain_ok and wiring40_ok
print("Section 40 result: {0}".format("PASS" if section40_pass else "FAIL -- see checks above"))

# ==================================================================================================
# Section 41 (2026-12-17): each trial's own side in the parser/dashboard; a response timeout counts
# in Stage 3's debiaser; UM002's aborts without the flash.
# ==================================================================================================

print()
print("=" * 100)
print("Section 41: attempt_vals (side/clicks per trial), NoResponse in the Stage 3 debiaser, "
      "UM002 abort flash")
print("=" * 100)

import stage3_scaffold as _s3_41


def _csv41(rows):
    fd, path = tempfile.mkstemp(suffix='.csv')
    with os.fdopen(fd, 'w', encoding='utf-8', newline='') as f:
        for r in rows:
            f.write(';'.join(str(x) for x in r) + '\n')
    return path


def _pre41(side, ttype, clicks):
    """ An attempt's pre-RUN VALs, written before its first machine (as Stage 3 does). """
    left = clicks if side == 'L' else ''
    right = clicks if side == 'R' else ''
    return [('VAL', 'd', '', '', 'TRIAL_TYPE', ttype), ('VAL', 'd', '', '', 'TRIAL_SIDE', side),
            ('VAL', 'd', '', '', 'RESPONSE_THRESHOLD_DEG', '35.0'),
            ('VAL', 'd', '', '', 'CLICK_TIMES_L', left), ('VAL', 'd', '', '', 'CLICK_TIMES_R', right),
            ('VAL', 'd', '', '', 'TRIAL_INIT_START', '1.0')]


def _cue41(aborted=False):
    rows = [('TRIAL', 'd', '', '', 'New trial', ''),
            ('STATE', 'd', 0.0, 0.3, 'WaitQuiescence', 0.3),
            ('STATE', 'd', 0.3, 0.5 if aborted else 0.67, 'CuePeriod', 0.2)]
    if aborted:
        rows += [('STATE', 'd', 0.5, 0.5, 'WheelAbort', 0.0), ('STATE', 'd', 0.5, 7.5, 'AbortITI', 7.0),
                 ('STATE', 'd', 'nan', 'nan', 'CueComplete', 'nan'),
                 ('EVENT', 'd', 0.5, '', '', 'RotaryEncoder1_6')]
    else:
        rows += [('STATE', 'd', 0.67, 0.8, 'DotOnsetDelay', 0.13), ('STATE', 'd', 0.8, 0.8, 'CueComplete', 0.0),
                 ('STATE', 'd', 'nan', 'nan', 'WheelAbort', 'nan')]
    rows += [('END-TRIAL', 'd', '', '', 'The trial ended', ''),
             ('VAL', 'd', '', '', 'CUE_LICK_TIMES_OUT', '')]
    return rows


def _choice41(outcome_state, neg_crossing):
    t = 1.0
    rows = [('TRIAL', 'd', '', '', 'New trial', ''),
            ('STATE', 'd', 0.0, 0.02, 'DotOn', 0.02), ('STATE', 'd', 0.02, t, 'WheelDotPeriod', t - 0.02),
            ('STATE', 'd', t, t + 0.1, outcome_state, 0.1),
            ('EVENT', 'd', t, '', '', 'RotaryEncoder1_3' if neg_crossing else 'RotaryEncoder1_4'),
            ('END-TRIAL', 'd', '', '', 'The trial ended', ''),
            ('VAL', 'd', '', '', 'CHOICE_LICK_TIMES_OUT', ''),
            ('VAL', 'd', '', '', 'CLICK_STOP_S', '0.35')]   # post-outcome, after the lick row
    return rows


_rows41 = ([('INFO', 'd', '', '', 'PROTOCOL-NAME', 'stage3_tone_side_association')]
           + _pre41('R', 'warmup', '0.1,0.2') + _cue41() + _choice41('Reward', True)      # R correct: -
           + _pre41('L', 'main', '0.05') + _cue41(aborted=True)                          # L abort
           + _pre41('L', 'repeat', '0.06,0.07') + _cue41() + _choice41('ErrorConsumption', True)  # L wrong: -
           + _pre41('R', 'main', '0.3'))                                                 # never ran
_path41 = _csv41(_rows41)
try:
    _info41, _sv41, _tr41 = session_csv_parser.parse_session_csv(_path41)
    _av41 = session_csv_parser.attempt_vals(_tr41, _sv41)
    _inc41 = session_csv_parser.IncrementalSessionParser(_path41)
    _inc41.update()
    _inc_tr41 = _inc41.result()[2]
finally:
    os.remove(_path41)

# 1. Each machine gets its own attempt's side and clicks (after an abort too, and trial 1 from
#    session_vals); the legacy 'vals' are untouched; next_vals = the block after *LICK_TIMES_OUT.
_sides41 = [a.get('TRIAL_SIDE') for a in _av41]
_types41 = [a.get('TRIAL_TYPE') for a in _av41]
attempt41_ok = (_sides41 == ['R', 'R', 'L', 'L', 'L']
                and _types41 == ['warmup', 'warmup', 'main', 'repeat', 'repeat']
                and _av41[1].get('CLICK_TIMES_R') == '0.1,0.2' and _av41[1].get('CLICK_TIMES_L') == ''
                and 'CLICK_STOP_S' not in _av41[2]   # attempt 1's post-outcome value stays out
                and _tr41[1]['vals'].get('TRIAL_SIDE') == 'L'   # legacy filing, unchanged
                and _tr41[1]['next_vals'].get('TRIAL_SIDE') == 'L'
                and 'CLICK_STOP_S' in _tr41[1]['next_vals']
                and 'CHOICE_LICK_TIMES_OUT' not in _tr41[1]['next_vals']
                and _tr41[0]['next_vals'] == {}   # nothing between the cue and choice machines
                and [t['next_vals'] for t in _inc_tr41] == [t['next_vals'] for t in _tr41])
print("  1. attempt_vals: each machine gets its own attempt's side/type/clicks; vals untouched; "
      "incremental parser agrees: {0}".format(attempt41_ok))

# 2. Real sessions on disk: the side attempt_vals gives each Reward/ErrorConsumption agrees with the
#    crossing that ended it (R clicks: the negative crossing is correct). Skipped without sessions.
_real41 = {'ok': 0, 'bad': 0}
_exp41 = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', 'experiments')
import glob as _glob41
for _stage41 in ('Stage3', 'Stage4'):
    for _csvp41 in sorted(_glob41.glob(os.path.join(_exp41, _stage41, 'setups', '*', 'sessions', '*',
                                                    '[0-9]*-[0-9]*.csv'))):
        _i41, _s41, _t41 = session_csv_parser.parse_session_csv(_csvp41)
        if 'stage' not in str(_i41.get('PROTOCOL-NAME', '')):
            continue
        for _t, _a in zip(_t41, session_csv_parser.attempt_vals(_t41, _s41)):
            for _o in ('Reward', 'ErrorConsumption'):
                _occ = _t['states'].get(_o)
                if _occ is None or _occ[0] is None or _occ[0] != _occ[0]:
                    continue
                _ev = [e for e in ('RotaryEncoder1_3', 'RotaryEncoder1_4')
                       if any(abs(x - _occ[0]) < 1e-3 for x in _t['events'].get(e, []))]
                if len(_ev) != 1 or _a.get('TRIAL_SIDE') not in ('L', 'R'):
                    continue   # e.g. the 12-14 asymmetric-threshold session's other events
                _neg = _ev[0] == 'RotaryEncoder1_3'
                _req = ('R' if _neg else 'L') if _o == 'Reward' else ('L' if _neg else 'R')
                _real41['ok' if _req == _a['TRIAL_SIDE'] else 'bad'] += 1
real41_ok = _real41['bad'] == 0
print("  2. real sessions: attempt side vs the crossing that ended the trial: {0} agree, {1} disagree"
      " -> {2}".format(_real41['ok'], _real41['bad'], real41_ok))

# 3. The dashboard (run_session.PlotFeeder) fed the synthetic session: each click row has its own
#    trial's side and ticks; the movement raster plots the crossing's sign (both turns negative).
try:
    import matplotlib as _mpl41
    _mpl41.use('Agg')
    sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
    import run_session as _rs41
    _feeder41 = _rs41.PlotFeeder('stage3_tone_side_association', _tr41[0]['vals'], _sv41)
    _feeder41.feed_new_trials(session_csv_parser.real_trials(_tr41), session_ended=True)
    _rows_fed41 = [(r[1], r[2], bool(r[4]), bool(r[5])) for r in _feeder41.plots._click_rows]
    feeder41_ok = (_rows_fed41 == [('R', 'correct', False, True), ('L', 'abort', True, False),
                                   ('L', 'incorrect', True, False)]
                   and list(_feeder41.plots._magnitude_deg) == [-35.0, 0.0, -35.0])
except ImportError as _e41:
    print("    (run_session not importable: {0})".format(_e41))
    feeder41_ok = False
print("  3. dashboard: click rows = own side/ticks, movement raster = crossing sign: {0}".format(
    feeder41_ok))

# 4. debiaser_entry: responses as before; a timeout = an error on its side; nothing for correction
#    trials, aborts or DotTimeout.
entry41_ok = (_s3_41.debiaser_entry('main', 'Reward', 'L', True) == ('L', True)
              and _s3_41.debiaser_entry('warmup', 'ErrorConsumption', 'R', False) == ('R', False)
              and _s3_41.debiaser_entry('main', 'NoResponse', 'R', None) == ('R', False)
              and _s3_41.debiaser_entry('repeat', 'NoResponse', 'L', None) == ('L', False)
              and _s3_41.debiaser_entry('correction', 'NoResponse', 'R', None) is None
              and _s3_41.debiaser_entry('correction', 'Reward', 'R', True) is None
              and _s3_41.debiaser_entry('main', 'MovedBeforeDot', 'R', None) is None
              and _s3_41.debiaser_entry('main', 'DotTimeout', 'R', None) is None)
print("  4. debiaser_entry cases: {0}".format(entry41_ok))


def _freeze_r41(acc_l, new_rule, seed=41, n=3000, p_corr=0.2):
    """ A mouse that never answers R trials and is acc_l correct on L trials, through Stage3Sides
    with correction trials, as the stage script records it. Returns (fraction of R trials after a
    300-trial burn-in, correction trials right after a timeout, responded-trial accuracy). """
    rng = np.random.RandomState(seed)
    d41 = debiasing.HuDebiaser()
    sides41 = _s3_41.Stage3Sides(d41, p_corr, rng)
    prev_err, last_nr, n_r, n_tot, corr_after_nr, n_resp, n_corr = None, False, 0, 0, 0, 0, 0
    for i in range(n):
        side, is_corr = sides41.next_side(prev_err)
        ttype = 'correction' if is_corr else 'main'
        corr_after_nr += last_nr and is_corr
        if side == 'R':
            outcome_state, correct = 'NoResponse', None
        else:
            correct = bool(rng.random_sample() < acc_l)
            outcome_state = 'Reward' if correct else 'ErrorConsumption'
        entry = _s3_41.debiaser_entry(ttype, outcome_state, side, correct)
        if not new_rule and outcome_state == 'NoResponse':
            entry = None   # before 2026-12-17
        if entry is not None:
            d41.record(*entry)
        if correct is not None:
            n_resp += 1
            n_corr += correct
        prev_err = side if correct is False else None   # the task: a timeout leaves it None
        last_nr = outcome_state == 'NoResponse'
        if i >= 300:
            n_tot += 1
            n_r += side == 'R'
    return n_r / float(n_tot), corr_after_nr, n_corr / float(max(n_resp, 1))


# 5. The freezing mouse: ~60% R trials (75% correct on L), > 75% under the old rule; a perfect-left
#    one drops from ~91% to ~84%; no correction trial ever follows a timeout; accuracy is over
#    responded trials only (the L trials' 75%).
_new75, _c75, _acc75 = _freeze_r41(0.75, True)
_old75, _, _ = _freeze_r41(0.75, False)
_new100, _, _ = _freeze_r41(1.0, True)
_old100, _, _ = _freeze_r41(1.0, False)
freeze41_ok = (0.55 <= _new75 <= 0.70 and _old75 > 0.75 and _new100 < _old100 - 0.04
               and _c75 == 0 and abs(_acc75 - 0.75) < 0.04)
print("  5. always freezes on R, 75% correct on L: R trials {0:.0%} (old rule {1:.0%}); perfect on L: "
      "{2:.0%} (old {3:.0%}); corrections after a timeout: {4}; accuracy {5:.0%} -> {6}".format(
          _new75, _old75, _new100, _old100, _c75, _acc75, freeze41_ok))

# 6. UM002's aborts have no flash; since 2026-12-21 the flash is off by default and switched on per
# animal (UM001 starts on) -- section 43 tests the rule; the stage script wires it.
_s3src41 = stage_source(3)
flash41_ok = (_so.abort_flash_on('UM002', None) is False and _so.abort_flash_on('UM001', None) is True
              and _so.abort_flash_on('test', None) is False
              and 'punish_softcode=SOFTCODE_ABORT_FLASH if ABORT_FLASH_ON else None' in _s3src41
              and 'hu_entry = stage3_scaffold.debiaser_entry(trial_type, outcome_state, side, correct)'
              in _s3src41)
print("  6. abort flash off for UM002 only, wired in Stage 3; debiaser_entry used: {0}".format(flash41_ok))

section41_pass = attempt41_ok and real41_ok and feeder41_ok and entry41_ok and freeze41_ok and flash41_ok
print("Section 41 result: {0}".format("PASS" if section41_pass else "FAIL -- see checks above"))

# ==================================================================================================
print()
print("=" * 100)
print("SECTION 42: a timeout costs the error ITI; disengagement stops at 5 min (2026-12-18)")
print("=" * 100)
checks42 = {}
for _st in (3, 4):
    _src42 = stage_source(_st)
    _nr = _re25.search(r"state_name='NoResponse',.*?state_change_conditions=\{Bpod\.Events\.Tup: '(\w+)'\}",
                       _src42, _re25.S)
    _no_init = _re25.search(r'^VAR_NO_INIT_TIMEOUT_S\s*=\s*([0-9 *]+?)\s*#', _src42, _re25.M)
    _no_choice = _re25.search(r'^VAR_NO_CHOICE_TIMEOUT_S\s*=\s*([0-9 *]+?)\s*#', _src42, _re25.M)
    checks42[_st] = (
        _nr is not None and _nr.group(1) == 'IncorrectITI'
        and "register_value('NO_RESPONSE_ITI_S', VAR_INCORRECT_ITI_S)" in _src42
        and _no_init is not None and eval(_no_init.group(1)) == 300
        and _no_choice is not None and eval(_no_choice.group(1)) == 300
        and "session_end_reason = 'no_initiation_5min'" in _src42
        and "if now - last_choice_time >= VAR_NO_CHOICE_TIMEOUT_S:" in _src42
        and "session_end_reason = 'no_choice_5min'" in _src42
        # only a real choice resets the timer
        and _re25.search(r"if outcome in \('Reward', 'NoReward'\):[^\n]*\n\s*last_choice_time = "
                         r"host_clock\.now\(\)", _src42) is not None
        and _src42.count('last_choice_time = ') == 2
        and 'consecutive_no_responses' not in _src42
        and "register_value('NO_CHOICE_TIMEOUT_S', VAR_NO_CHOICE_TIMEOUT_S)" in _src42)
    print("  Stage {0}: NoResponse -> IncorrectITI, stops at 5 min no choice / no trial: {1}".format(
        _st, checks42[_st]))
_s3src42 = stage_source(3)
rules42_ok = "'2026-12-18': a timeout costs the error ITI" in _s3src42   # STAGE3_RULES moved on (2026-12-21)
print("  STAGE3_RULES history has '2026-12-18': {0}".format(rules42_ok))
# dashboard checklist limits (display constants mirroring the stage VARs)
import wheel_shaping_plots as _wsp42
dash42_ok = (_wsp42._ENGAGEMENT_NO_CHOICE_S_DISPLAY == 300
             and _wsp42._ENGAGEMENT_NO_INIT_S_DISPLAY == 300
             and not hasattr(_wsp42, '_ENGAGEMENT_NO_RESPONSE_LIMIT_DISPLAY'))
print("  dashboard checklist limits 300s/300s: {0}".format(dash42_ok))
section42_pass = checks42[3] and checks42[4] and rules42_ok and dash42_ok
print("Section 42 result: {0}".format("PASS" if section42_pass else "FAIL -- see checks above"))

# ==================================================================================================
print()
print("=" * 100)
print("SECTION 43: Stage 4 fixed and retimed (stage_renumbering_and_timing spec, 2026-12-18)")
print("=" * 100)
checks43 = {}
# D4: in Stage 4 the turn threshold only ever rises, to 0.90, never past it.
_ts = staircase.ThresholdStaircase(0.8, floor=staircase.STAGE4_RESPONSE_THRESHOLD_FLOOR_FRACTION,
                                   ceiling=staircase.STAGE4_RESPONSE_THRESHOLD_FINAL_FRACTION,
                                   step_down=False)
for _ in range(200):
    _ts.record_outcome(False)
_after_fail = _ts.current_fraction
for _ in range(19):
    _ts.record_outcome(True)
_before_20 = _ts.current_fraction
_ts.record_outcome(True)
_after_20 = _ts.current_fraction
for _ in range(200):
    _ts.record_outcome(True)
_ts_hi = staircase.ThresholdStaircase(1.0, ceiling=0.90, step_down=False)
for _ in range(40):
    _ts_hi.record_outcome(True)
for _ in range(10):
    _ts_hi.record_outcome(False)
# Stage 2 (the defaults) still steps down after 5 failures and up to 1.0
_ts2 = staircase.ThresholdStaircase(0.5, floor=0.2)
for _ in range(5):
    _ts2.record_outcome(False)
_ts2b = staircase.ThresholdStaircase(0.95)
for _ in range(20):
    _ts2b.record_outcome(True)
checks43['threshold_only_rises'] = (
    abs(_after_fail - 0.8) < 1e-9 and abs(_before_20 - 0.8) < 1e-9 and abs(_after_20 - 0.9) < 1e-9
    and abs(_ts.current_fraction - 0.9) < 1e-9 and abs(_ts_hi.current_fraction - 1.0) < 1e-9
    and abs(_ts2.current_fraction - 0.4) < 1e-9 and abs(_ts2b.current_fraction - 1.0) < 1e-9)
print("  D4: 200 failures leave 0.80; 20 responses -> 0.90; never past 0.90; a 1.0 start kept; "
      "Stage 2 unchanged: {0}".format(checks43['threshold_only_rises']))
_s4src43 = stage_source(4)
_bpod43 = _s4src43.find('my_bpod = Bpod()')
_starts43 = [i for i in (_s4src43.find('VAR_MIN_START_THRESHOLD_FRACTION = 0.50'),
                         _s4src43.find('VAR_MIN_START_THRESHOLD_DEG = 20.0'),
                         _s4src43.find('_right_turn_override = subject_overrides.right_turn_threshold('))]
checks43['startup_checks'] = (_bpod43 > 0 and all(0 < i < _bpod43 for i in _starts43)
                              and _s4src43.count('sys.exit(1)') >= 2)
print("  D4/D7: threshold < 0.50 / 20deg and an active right-turn override stop Stage 4 before "
      "Bpod: {0}".format(checks43['startup_checks']))
# D1/D8/D6/D2 and the premature port, from the Stage 4 source
_dotoff = _re25.search(r"state_name='DotOn',.*?state_change_conditions=\{(.*?)\}", _s4src43, _re25.S)
checks43['stage4_timing'] = (
    "state_name='DelayPeriod'" not in _s4src43 and 'VAR_DELAY_DURATION' not in _s4src43
    and _re25.search(r'^VAR_STIM_DURATION_S = staircase\.STAGE4_CUE_S\b', _s4src43, _re25.M) is not None
    and abs(staircase.CUE_DURATION_S - 0.35) < 1e-12
    and _re25.search(r'^VAR_DOT_ONSET_JITTER_MIN_S = 0\.05\b', _s4src43, _re25.M) is not None
    and _re25.search(r'^VAR_DOT_ONSET_JITTER_MAX_S = 0\.25\b', _s4src43, _re25.M) is not None
    and 'dot_onset_delay_timer_s = max(0.0, dot_onset_jitter_s - VAR_DOT_PAINT_LAG_S)' in _s4src43
    and "Bpod.Events.Tup: 'DotOnsetDelay'" in _s4src43
    and "STAGE4_RULES = '2026-12-23'" in _s4src43 and "'2026-12-18':" in _s4src43 and "'2026-12-22':" in _s4src43
    and "register_value('STAGE4_RULES', STAGE4_RULES)" in _s4src43
    and 'stage3_scaffold.debiaser_entry(trial_type, outcome_state, side, correct)' in _s4src43
    and 'step_up_s=staircase.STAGE4_QUIESCENCE_STEP_UP_S' in _s4src43)
print("  D1/D8/D6: no DelayPeriod, 0.5s cue (Stage 3 keeps 0.35), jitter U(0.05,0.25)-paint lag, "
      "STAGE4_RULES, timeouts in the debiaser: {0}".format(checks43['stage4_timing']))
checks43['stage4_premature'] = (
    _dotoff is not None and all(k in _dotoff.group(1) for k in (
        "PC_EVENT_NOT_STILL: 'MovedBeforeDot'", "wheel_abort_event_neg: 'MovedBeforeDot'",
        "wheel_abort_event_pos: 'MovedBeforeDot'"))
    and _re25.search(r"state_name='MovedBeforeDot',.*?Tup: 'PrematurePunish'", _s4src43, _re25.S) is not None
    and _re25.search(r"state_name='PrematurePunish',.*?Tup: 'PrematureITI'", _s4src43, _re25.S) is not None
    and 'still_check_deg=VAR_PRE_DOT_STILL_DEG' in _s4src43
    and "runner.register('PREMATURE_RATE_MAIN'" in _s4src43
    and 'accuracy_aos, premature_rate_main, session_trial_count' in _s4src43
    and 'EarlyTurn' not in _s4src43)
print("  premature turns as Stage 3 (stillness check, DotOn aborts, PrematurePunish/ITI), gate on "
      "main-trial premature rate, no early-turn guard: {0}".format(checks43['stage4_premature']))
# D2: Stage 4's hold climbs 0.25 -> 0.55 in 0.05s steps, never down; Stage 2/3's step unchanged
_q43 = staircase.QuiescenceStaircase(0.25, ceiling_s=staircase.STAGE4_QUIESCENCE_CEILING_S,
                                     successes_to_step_up=staircase.STAGE4_QUIESCENCE_SUCCESSES_TO_STEP_UP,
                                     step_down=False, step_up_s=staircase.STAGE4_QUIESCENCE_STEP_UP_S)
_q43_seq = []
for _i in range(120):
    _q43.record_outcome(_i % 37 != 36)   # a broken hold now and then only restarts the count
    _q43_seq.append(_q43.current_s)
_q43_vals = sorted(set(_q43_seq))
_q2 = staircase.QuiescenceStaircase(0.1)
for _ in range(20):
    _q2.record_outcome(True)
checks43['hold_step'] = (
    _q43_vals == [0.25, 0.3, 0.35, 0.4, 0.45, 0.5, 0.55] and max(_q43_seq) <= 0.55 + 1e-12
    and all(b >= a for a, b in zip(_q43_seq, _q43_seq[1:])) and abs(_q2.current_s - 0.125) < 1e-9)
print("  D2: hold 0.25 -> 0.55 in 0.05s steps, never down, never past 0.55; Stage 2/3 step 0.025: "
      "{0}".format(checks43['hold_step']))
# Logging as Stage 3, and the readers
_s4src43 = stage_source(4)
checks43['stage4_logging'] = all(
    "'{0}'".format(k) in _s4src43 for k in (
        'N_CLICKS_PLAYED', 'CLICK_STOP_S', 'N_CLICKS_CUE_L', 'N_CLICKS_CUE_R', 'STIM_DURATION_S',
        'DOT_ONSET_JITTER_S', 'DOT_ONSET_JITTER_ACTUAL_S', 'PRE_DOT_MOVEMENT_DEG', 'PREMATURE_TYPE')) and (
    "protocol_name in ('stage3_tone_side_association', 'stage4_clicks_direction')"
    in open(build_training_log.__file__.replace('.pyc', '.py'), encoding='utf-8').read())
print("  Stage 4 logs clicks played / cue clicks / jitter / pre-dot movement; the log counts its "
      "attempts: {0}".format(checks43['stage4_logging']))
# Item 7: derive_intrial_threshold measures sound onset -> dot only, carries across a re-zero, and
# never writes state.
_tr43 = [{'vals': {'SM_SEND_TIME': 0.5, 'WHEEL_POS': ['0.9,0.0', '1.0,1.0', '1.2,4.0'],
                   'CUE_ONSET_TIME': 1.0}},
         {'vals': {'SM_RUN_TIME': 1.3, 'WHEEL_POS': ['1.35,1.0', '1.6,-20.0'], 'DOT_ONSET_TIME': 1.5}}]
_exc43 = derive_intrial_threshold.cue_window_excursions(_tr43)
_dsrc43 = open(derive_intrial_threshold.__file__.replace('.pyc', '.py'), encoding='utf-8').read()
checks43['derive_cue_window'] = (len(_exc43) == 1 and abs(_exc43[0] - 4.0) < 1e-9
                                 and 'state.set' not in _dsrc43 and 'StageState' not in _dsrc43
                                 and derive_intrial_threshold.CUE_WINDOW_PERCENTILES == (80, 95, 99))
print("  derive_intrial_threshold: sound onset -> dot only (4.0deg on the synthetic trial, after-dot "
      "movement ignored), percentiles 80/95/99, never writes state: {0}".format(checks43['derive_cue_window']))
# Part 4c: abort flash off by default, switched on per animal, never off automatically
import subject_overrides as _so43
_nf = _so43.next_abort_flash
checks43['abort_flash_rule'] = (
    _nf(False, True, 0.35)[0] is True              # listening, premature 0.35 -> on
    and _nf(False, False, 0.60)[0] is False        # not listening, premature 0.60 -> stays off
    and _nf(False, True, 0.10)[0] is False         # listening, premature 0.10 -> stays off
    and _nf(True, True, 0.05)[0] is True           # once on, a good session doesn't switch it off
    and _nf(True, False, 0.0)[0] is True
    and _so43.abort_flash_on('UM002', True) is False   # the override beats the saved state
    and _so43.abort_flash_on('UM001', None) is True    # migration: UM001 starts on
    and _so43.abort_flash_on('UM001', False) is False  # ...but a saved value wins after that
    and _so43.abort_flash_on('NEWMOUSE', None) is False
    and _so43.abort_flash_on('NEWMOUSE', True) is True)
_wire43 = all(all(k in stage_source(_st) for k in (
    "subject_overrides.abort_flash_on(VAR_SUBJECT_ID, state.get('abort_flash_on'))",
    "register_value('ABORT_FLASH_ON', ABORT_FLASH_ON)",
    "runner.register('ABORT_FLASH_NEXT', _flash_next)", "runner.register('ABORT_FLASH_REASON', _flash_reason)",
    "state.set('abort_flash_on', _flash_next)",
    'punish_softcode=SOFTCODE_ABORT_FLASH if ABORT_FLASH_ON else None')) for _st in (3, 4))
checks43['abort_flash_rule'] = checks43['abort_flash_rule'] and _wire43 and (
    "STAGE3_RULES = '2026-12-23'" in stage_source(3) and "'2026-12-21':" in stage_source(3)
    and "'2026-12-22':" in stage_source(3))
print("  4c: abort flash switches on (listening, premature >= 0.30) and never off; override beats "
      "state; UM001 on, UM002 forced off, new animals off; wired in Stages 3 and 4: {0}".format(
          checks43['abort_flash_rule']))
# Part 4b: the bigger dot (1.25x = 600px) is still fully on screen at the edge position; Stages 1-4
# use it and log it; the factory's default stays 480px for every other task.
import dot_display as _dd43   # noqa: E402 -- _projects/_shared, on sys.path since Section 16
_d43 = _dd43.scaled_diameter_px(staircase.DOT_DIAMETER_SCALE)
checks43['dot_size'] = (
    staircase.DOT_DIAMETER_SCALE == 1.25 and _d43 == 600 and _dd43.scaled_diameter_px() == 480
    and _dd43.dot_fits_on_screen(6144, _d43, 0.9) and not _dd43.dot_fits_on_screen(6144, 720, 0.9)
    and all('create_dot_display(diameter_scale=staircase.DOT_DIAMETER_SCALE)' in stage_source(_st)
            and "register_value('DOT_DIAMETER_PX'" in stage_source(_st) for _st in (1, 2, 3, 4)))
print("  4b: dot 480 -> {0}px in Stages 1-4 (logged), fully on screen at 0.9 of the 6144px half "
      "width (1.5x/720px would not be): {1}".format(_d43, checks43['dot_size']))
section43_pass = all(checks43.values())
print("Section 43 result: {0}".format("PASS" if section43_pass else "FAIL -- see checks above"))

# ==================================================================================================

print()
print("=" * 100)
print("Section 44: Stage 4 two-sided clicks after a reliable hold, abort limit raise, no abort repeats, "
      "per-stage cue shading (2026-12-22)")
print("=" * 100)

import click_train_v2 as _ct44
checks44 = {}
# the switch-on rule: >= 100 holds at 0.55s, >= 80% clean; never off
_nt = staircase.next_two_sided
checks44['two_sided_rule'] = (
    _nt(False, 99, 99) == (False, 'too_few_holds_at_final')
    and _nt(False, 100, 79) == (False, 'hold_fidelity_low')
    and _nt(False, 100, 80) == (True, 'hold_fidelity_met')
    and _nt(True, 0, 0) == (True, 'already_on'))
print("  two-sided on after >= 100 holds at 0.55s with >= 80% clean, never off: {0}".format(
    checks44['two_sided_rule']))
# gamma draws: off = always 1.0 and no RNG used; on = one third each of 1 / 0.8 / 0.65
_r44 = np.random.RandomState(44)
_st0 = _r44.get_state()[1].copy()
_off = set(staircase.draw_stage4_gamma(False, _r44) for _ in range(200))
_no_rng = bool(np.array_equal(_st0, _r44.get_state()[1]))
_on = [staircase.draw_stage4_gamma(True, _r44) for _ in range(6000)]
_frac = {g: _on.count(g) / 6000.0 for g in (1.0, 0.8, 0.65)}
checks44['gamma_draw'] = (_off == {1.0} and _no_rng and set(_on) == {1.0, 0.8, 0.65}
                          and all(abs(f - 1 / 3.0) < 0.03 for f in _frac.values()))
print("  gamma off: always 1, no RNG ({0}); on: {1}: {2}".format(
    _no_rng, ', '.join('{0:g} {1:.1%}'.format(g, f) for g, f in sorted(_frac.items())),
    checks44['gamma_draw']))
# click_train_v2: G80 added outside DIFFICULTY_ORDER, gamma -> level map
_g80 = _ct44.DIFFICULTY_GRID['G80']
checks44['g80_level'] = (abs(_g80['r_high'] - 18.0) < 1e-9 and abs(_g80['r_low'] - 2.0) < 1e-9
                         and _ct44.DIFFICULTY_ORDER == ['G05', 'G12', 'G22', 'G38', 'G65', 'AOS']
                         and _ct44.LEVEL_BY_GAMMA[1.0] == 'AOS' and _ct44.LEVEL_BY_GAMMA[0.8] == 'G80'
                         and _ct44.LEVEL_BY_GAMMA[0.65] == 'G65')
print("  G80 = 18/2 Hz, DIFFICULTY_ORDER unchanged, LEVEL_BY_GAMMA: {0}".format(checks44['g80_level']))
# honest trains: how often a 0.5s cue at gamma 0.8 / 0.65 needs a redraw for a margin >= 2
_need = {}
for _g in (0.8, 0.65):
    _bad = 0
    for _seed in range(2000):
        _c = _ct44.generate_trial_clicks(_ct44.LEVEL_BY_GAMMA[_g], 'R', rng=np.random.RandomState(_seed),
                                         stim_duration_s=staircase.STAGE4_CUE_S)
        _bad += (_c['n_right'] - _c['n_left']) < staircase.STAGE4_HONEST_MARGIN
    _need[_g] = _bad / 2000.0
print("  share of raw trains redrawn for a margin >= {0}: {1}".format(
    staircase.STAGE4_HONEST_MARGIN, ', '.join('gamma {0:g} {1:.1%}'.format(g, f) for g, f in sorted(_need.items()))))
# abort limit raise: >= 20 aborts of known direction, >= 80% toward the correct side, +2.5deg,
# capped at min(20, response - 5)
_nca = staircase.next_cue_abort_threshold
checks44['abort_raise'] = (
    _nca(10.0, 19, 19, 31.5) == (10.0, 'too_few_aborts')
    and _nca(10.0, 15, 20, 31.5) == (10.0, 'aborts_not_controlled')
    and _nca(10.0, 16, 20, 31.5) == (12.5, 'raised')
    and _nca(19.0, 20, 20, 31.5) == (20.0, 'raised')
    and _nca(20.0, 20, 20, 31.5) == (20.0, 'at_cap')
    and _nca(10.0, 20, 20, 22.0) == (12.5, 'raised')
    and _nca(16.0, 20, 20, 22.0) == (17.0, 'raised')
    and _nca(17.0, 20, 20, 22.0) == (17.0, 'at_cap'))
print("  abort limit +2.5deg after >= 80% of >= 20 early turns toward the correct side, cap "
      "min(20, response - 5): {0}".format(checks44['abort_raise']))
# Stage 4 / Stage 3 source wiring
_s4_44, _s3_44 = stage_source(4), stage_source(3)
checks44['stage4_wiring'] = all(k in _s4_44 for k in (
    "runner.register('GAMMA', gamma if side == 'R' else -gamma)", "runner.register('N_REDRAWS', n_redraws)",
    "my_bpod.register_value('STAGE4_GAMMA_LEVELS'", "my_bpod.register_value('STAGE4_GAMMA_MIX'",
    "TWO_SIDED_ON = bool(state.get('two_sided_clicks_on'))",
    "this_session_gates_met = bool(this_session_gates_met and TWO_SIDED_ON\n",
    "state.set('two_sided_clicks_on', two_sided_next)",
    "state.set('in_trial_threshold_deg', cue_abort_next_deg)",
    "runner.register('ABORT_DIRECTION_CORRECT', bool(correct))",
    'staircase.STAGE4_HONEST_MARGIN',
    'planned_main_gamma = staircase.draw_stage4_gamma(TWO_SIDED_ON, np.random, GAMMA_MIX_STEP)',
    # abort limit >= 12.5deg; deliberate early turns count for the response staircase
    'VAR_CUE_ABORT_THRESHOLD_MIN_DEG = 12.5',
    "VAR_CUE_ABORT_THRESHOLD_DEG = max(_saved_cue_abort_deg, VAR_CUE_ABORT_THRESHOLD_MIN_DEG)",
    'threshold_obj.record_outcome(success=bool(direction_correct))',
    "runner.register('STAIRCASE_COUNT', 'skip')"))
checks44['stage4_wiring'] = checks44['stage4_wiring'] and _s4_44.count('_staircase_premature(_note_abort_direction(') == 2
checks44['no_abort_repeats'] = all(k not in _src for _src in (_s3_44, _s4_44)
                                   for k in ('repeat_side', 'pending_repeat', "trial_type = 'repeat'"))
print("  Stage 4 wiring (GAMMA, two-sided state + done gate, abort limit, honest margin, gamma fixed "
      "before the ITI build): {0}; no abort repeats in Stages 3-4: {1}".format(
          checks44['stage4_wiring'], checks44['no_abort_repeats']))
# per-stage cue shading in the click raster
_cue44 = {}
for _stg in (3, 4):
    _p44 = _wsp42.WheelShapingPlots(_stg, 35.0, headless=True)
    _xy = np.asarray(_p44._cue_span.get_xy())
    _cue44[_stg] = round(float(_xy[:, 0].max()), 3)
checks44['cue_shading'] = _cue44 == {3: 0.35, 4: 0.5}
print("  click raster shades the stage's own cue: {0}: {1}".format(_cue44, checks44['cue_shading']))
section44_pass = all(checks44.values())
print("Section 44 result: {0}".format("PASS" if section44_pass else "FAIL -- see checks above"))

# ==================================================================================================

print()
print("=" * 100)
print("Section 45: Stage 4 gamma mix made safe -- graded mix, gamma-1 gate, click-difference fit, "
      "per-gamma summary, gamma levels in the log, Stage 3 12.5deg abort limit (2026-12-23)")
print("=" * 100)
checks45 = {}
import choice_regression as _cr45
# graded mix: each step's draws follow its weights; off uses no RNG
_r45 = np.random.RandomState(45)
_mix_ok = True
for _st45 in range(staircase.STAGE4_GAMMA_MIX_LAST_STEP + 1):
    _d45 = [staircase.draw_stage4_gamma(True, _r45, _st45) for _ in range(12000)]
    for _g45, _p45 in staircase.stage4_gamma_mix(_st45):
        _mix_ok = _mix_ok and abs(_d45.count(_g45) / 12000.0 - _p45) < 0.02
_st_before = _r45.get_state()[1].copy()
_off45 = [staircase.draw_stage4_gamma(False, _r45, 0) for _ in range(50)]
checks45['graded_mix'] = bool(
    _mix_ok and set(_off45) == {1.0} and (_r45.get_state()[1] == _st_before).all()
    and staircase.STAGE4_GAMMA_MIX_STEPS[0] == ((1.0, 0.60), (0.8, 0.25), (0.65, 0.15))
    and staircase.STAGE4_GAMMA_MIX_STEPS[-1] == staircase.STAGE4_TWO_SIDED_GAMMA_MIX
    and all(abs(sum(p for _g, p in m) - 1.0) < 1e-9 for m in staircase.STAGE4_GAMMA_MIX_STEPS))
print("  mix steps 0.60/0.25/0.15 -> 0.50/0.30/0.20 -> 1/3 each, draws match, off = gamma 1 with no "
      "RNG use: {0}".format(checks45['graded_mix']))
_ngm = staircase.next_gamma_mix_step
checks45['mix_step_rule'] = (
    _ngm(0, 100, 20, 14) == (1, 'stepped') and _ngm(0, 99, 20, 20) == (0, 'too_few_main')
    and _ngm(0, 100, 19, 19) == (0, 'too_few_g65') and _ngm(1, 100, 20, 13) == (1, 'g65_accuracy_low')
    and _ngm(1, 150, 30, 21) == (2, 'stepped') and _ngm(2, 200, 50, 0) == (2, 'at_uniform'))
print("  mix step +1 after >= 70% of >= 20 gamma-0.65 trials (>= 100 main), never back: {0}".format(
    checks45['mix_step_rule']))
# click-weight fit: default (no stim_key) is the side +-1 exactly; click_diff fits evidence
_rr = np.random.RandomState(7)
_tr45 = []
for _i in range(160):
    _side = 'R' if _rr.rand() < 0.5 else 'L'
    _g = [1.0, 0.8, 0.65][_rr.randint(3)]
    _hi, _lo = _rr.poisson(10 * (1 + _g) / 2), _rr.poisson(10 * (1 - _g) / 2)
    _dd = (_hi - _lo) if _side == 'R' else (_lo - _hi)
    _ch = 'R' if _dd + _rr.randn() * 2 > 0 else 'L'
    _tr45.append({'choice': _ch, 'stim': _side, 'rewarded': _ch == _side, 'fit': _rr.rand() < 0.9,
                  'click_diff': _dd})
_X45, _y45 = _cr45.build_design(_tr45)
_fit_rows = [t for t in _tr45 if t['fit']]
_hist45 = []
_prev = 'R'
for _i in range(160):
    _ch = _prev if _rr.rand() < 0.85 else ('L' if _prev == 'R' else 'R')
    _prev = _ch
    _sd = 'R' if _rr.rand() < 0.5 else 'L'
    _hist45.append({'choice': _ch, 'stim': _sd, 'rewarded': _ch == _sd, 'fit': True,
                    'click_diff': int(_rr.randint(-10, 11))})
_fe = _cr45.fit_choice_regression(_tr45, stim_key='click_diff')
_Xk, _ = _cr45.build_design(_tr45, stim_key='click_diff')
checks45['click_diff_fit'] = bool(
    list(_X45[:, 1]) == [1.0 if t['stim'] == 'R' else -1.0 for t in _fit_rows]
    and abs(np.std(_Xk[:, 1]) - 1.0) < 1e-9
    and _fe['criterion_met']
    and not _cr45.fit_choice_regression(_hist45, stim_key='click_diff')['criterion_met'])
print("  fit: default S = side +-1 (Stage 3 unchanged); stim_key S = click diff at unit SD; an evidence "
      "follower meets it, a history follower doesn't: {0}".format(checks45['click_diff_fit']))
# Stage 4 / Stage 3 wiring
_s4_45, _s3_45 = stage_source(4), stage_source(3)
checks45['stage4_wiring'] = all(k in _s4_45 for k in (
    "STAGE4_RULES = '2026-12-23'",
    'recent = main_correct_gamma1[-(VAR_SUBCHANCE_BLOCK_SIZE * VAR_SUBCHANCE_BLOCKS):]',
    'accuracy_aos = (sum(main_correct_gamma1) / float(len(main_correct_gamma1))',
    "runner.register('ACC_GAMMA1'",
    "choice_regression.fit_choice_regression(choice_trials, stim_key='click_diff')",
    "'click_diff': n_cue_r - n_cue_l",
    'GAMMA_MIX_STEP == staircase.STAGE4_GAMMA_MIX_LAST_STEP',
    "state.set('gamma_mix_step', gamma_mix_next)",
    "'MAIN_TRIALS_GAMMA_{0}'", "'PREMATURE_RATE_GAMMA_{0}'", "'MEDIAN_RT_GAMMA_{0}'",
    "os.environ.get('SOAK_ASSERTS') == '1'"))
print("  Stage 4: gate/stop on gamma 1, click-difference fit, graded mix, per-gamma VALs, soak asserts: "
      "{0}".format(checks45['stage4_wiring']))
checks45['stage3_unchanged_fit_and_limit'] = bool(
    'click_fit = choice_regression.fit_choice_regression(choice_trials)\n' in _s3_45
    and 'stim_key' not in _s3_45
    and 'VAR_CUE_ABORT_THRESHOLD_MIN_DEG = 12.5' in _s3_45
    and 'VAR_CUE_ABORT_THRESHOLD_DEG = max(_saved_cue_abort_deg, VAR_CUE_ABORT_THRESHOLD_MIN_DEG)' in _s3_45
    and "state.set('in_trial_threshold_deg', VAR_CUE_ABORT_THRESHOLD_DEG)" in _s3_45
    and "STAGE3_RULES = '2026-12-23'" in _s3_45)
print("  Stage 3: fit still on the side, abort limit >= 12.5deg: {0}".format(
    checks45['stage3_unchanged_fit_and_limit']))
# training log: gamma levels tested
_fmt = build_training_log._format_gamma_counts
_s4_sessions = sorted(_glob41.glob(os.path.join(_exp41, 'Stage4', 'setups', '*', 'sessions', '*',
                                                    '[0-9]*-[0-9]*.csv')))
_s4_sessions = [f for f in _s4_sessions if 'timestamps' not in f]
_glt = (build_training_log.summarize_session(_s4_sessions[-1])['gamma_levels_tested']
        if _s4_sessions else '1 (1)')
checks45['log_gamma_levels'] = bool(
    _fmt({1.0: 40, 0.8: 21, 0.65: 19}) == '1 (40), 0.8 (21), 0.65 (19)' and _fmt({}) is None
    and str(_glt).startswith('1 (')
    and build_training_log.STATE_KEY_COLUMNS.get('gamma_mix_step') == 'gamma_mix_step_next'
    and any(k == 'gamma_levels_tested' for k, _l in build_training_log.COLUMNS))
print("  training log 'Gamma levels tested' (last recorded Stage 4 session: {0}): {1}".format(
    _glt, checks45['log_gamma_levels']))
section45_pass = all(checks45.values())
print("Section 45 result: {0}".format("PASS" if section45_pass else "FAIL -- see checks above"))

# ==================================================================================================

print()
print("=" * 100)
overall_pass = (section1_pass and section2_pass and section3_pass and section4_pass and
                 section5_pass and section6_pass and section7_pass and section8_pass and
                 section9_pass and section10_pass and section11_pass and section12_pass and
                 section13_pass and section14_pass and section15_pass and section16_pass and
                 section17_pass and section18_pass and
                 section19_pass and section20_pass and section21_pass and section22_pass and
                 section23_pass and
                 section24_pass and
                 section25_pass and
                 section26_pass and
                 section27_pass and
                 section28_pass and
                 section29_pass and
                 section30_pass and
                 section31_pass and
                 section32_pass and
                 section33_pass and
                 section34_pass and
                 section35_pass and
                 section36_pass and
                 section37_pass and
                 section38_pass and
                 section39_pass and
                 section40_pass and
                 section41_pass and
                 section42_pass and
                 section43_pass and
                 section44_pass and
                 section45_pass)
print("OVERALL: {0}".format("ALL SECTIONS PASS" if overall_pass else "AT LEAST ONE SECTION FAILED"))
print("=" * 100)
