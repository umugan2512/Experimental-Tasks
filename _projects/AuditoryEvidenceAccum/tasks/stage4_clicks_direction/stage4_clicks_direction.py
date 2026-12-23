# !/usr/bin/python3
# -*- coding: utf-8 -*-
"""
training_protocol.md Revision 2, Stage 4 (formerly "Stage 3" before a new Stage 3 -- tone-side
association -- was inserted, pushing this and the old Stage 4 each up by one) -- "clicks and
direction".

Aim: the click-side association -- the first moment clicks and direction both appear together.
Since 2026-12-18 (STAGE4_RULES): hold -> 0.5s Poisson clicks at gamma=+-1.0 (all clicks on the
CLICK side, i.e. click_train_v2's 'AOS' grid entry; clicks only during the cue; since 2026-12-22
two-sided clicks at gamma 1 / 0.8 / 0.65 on main trials once the hold has been reached with good fidelity,
see TWO_SIDED_ON below; since 2026-12-23 the mix starts weighted toward gamma 1 and steps to one third
each, GAMMA_MIX_STEP -- the gamma mix planned for Stage 5 now starts here) -> dot jitter
U(0.05, 0.25)s (no cue-to-go delay any more) -> dot, 0.55-0.75s after sound onset -> turn AWAY FROM
the click side for reward (ITI 1.5s), toward it for no reward
(error ITI 7.0s, no LED/screen flash -- the same error conditions as Stage 3 since 2026-12-04) --
confirmed on real hardware that this rig's rotary encoder requires the OPPOSITE turn direction from
the click side, not the same one; see the rewarded_event/unrewarded_event assignment below for the
actual mapping.

The former Stage 5 ("resume staircases") was merged into this stage on 2026-12-04 (per instruction). Both of
its staircases run here, every session, at the same time:
  - response threshold (staircase.ThresholdStaircase, the same class and persisted keys as Stage 2):
    +10% of final per 20 responses in a row, up to STAGE4_RESPONSE_THRESHOLD_FINAL_FRACTION (90%),
    and since 2026-12-18 it never steps down. Re-armed between trials when it moves.
  - hold (staircase.QuiescenceStaircase): +50ms per 10 clean holds in a row (25ms until
    2026-12-18), up to 0.55s (IBL), and it never steps down -- a broken hold only restarts the count.
Every turn before the dot is premature, as in Stage 3 (ported 2026-12-18): the 10deg in-trial limit
through CuePeriod+DotOnsetDelay (cue / jitter aborts), and the PC's stillness check plus the abort
events in DotOn ('pre_dot'). Each ends the trial, costs 7.0s and RE-OFFERS the same side
(TRIAL_TYPE='repeat'), per SS3.3 -- until 2026-12-22; since then the next trial is a fresh draw.

Click level starts ~6dB below final for this subject's first VAR_CLICK_ATTENUATION_SESSIONS
sessions (persisted counter, decremented once per session run regardless of trial count), then
switches to full level -- an additive amplitude_scale on click_train_v2.build_waveform(), not a
change to its ISI/generation math. The in-trial threshold itself starts at a PLACEHOLDER value
(see VAR_CUE_ABORT_THRESHOLD_DEG_PLACEHOLDER below) since the doc's own empirical-derivation
procedure (derive_intrial_threshold.py) runs (by hand) at the END of Stage 4 -- replace the persisted
'in_trial_threshold_deg' once that has run at least once for this subject. Since 2026-12-22 the
task also raises it itself (+2.5deg per session, up to 20deg) after a session whose early turns were
mostly (>= 80% of >= 20) toward the correct side -- staircase.next_cue_abort_threshold().

Every session opens with a warm-up block (20-40 trials, drawn fresh each session, TRIAL_TYPE=
'warmup') excluded from the accuracy/abort-rate stats that feed advancement. Sides come from Hu
et al. (2009)'s debiaser (debiasing.HuDebiaser, spec B2, 2026-11-11), which replaced "after an error
re-present the same side with p=0.80" -- that rule paid a lose-shift animal 62% without listening.
Since 2026-12-22 an abort no longer re-offers the same side: every trial is a fresh draw. A session ends at the first
of: the 45-minute cap, 5 continuous minutes with no trial initiated or no choice, 20 consecutive
premature trials, or
sub-chance accuracy across 3 consecutive 20-trial blocks (SS3.2) -- SESSION_END_REASON records
which. Stage 4 is done after ONE session meeting staircase.stage4_gates_met() (since
2026-12-04; it was three in a row): the click-weight criterion of choice_regression.py, >70% correct
at gamma=+-1.0 (gamma-1 main trials only since 2026-12-23, B1; the sub-chance stop likewise, B3),
premature rate <20% on main trials, >=100 main trials, response threshold at 90% and hold at 0.55s;
since 2026-12-22 the session must also have run with two-sided clicks, since 2026-12-23 at the
uniform mix. The click-weight fit uses the cue's click difference since 2026-12-23 (B4).
It is the last built stage.

Tag H (day-5 triage) and Tag J (non-learner checklist: per-rig speaker SPL calibration, ear
inspection, supra-threshold click-train response check) are human judgment calls printed as
reminders at session end, same as Stage 2's own deferred-statistical-test reminder -- see
STAGE3_TEST_PLAN.md for the full manual checklist. Stage 4.5 (asymmetric response thresholds,
"held in reserve, deployed only by Stage-4 triage") is NOT built here -- see
VAR_ASYMMETRIC_THRESHOLD_ENABLED below, an unused hook for a future toggle.

Hardware/module connection plumbing, thread-inversion render loop, and camera integration are all
reused as-is from _shared/ and mirror full_protocol_lookback_test.py's already-hardware-validated
patterns exactly (including that file's own additions.txt instrumentation pass) -- see this
project's stage1_wheel_shaping.py/stage2_threshold_staircase.py for the same conventions applied
to this project's own persisted-state/subject-derivation machinery.

Deliberately NOT touched/reimplemented here: click_train_v2.py's ISI floor, rate calibration, or
Poisson generation math (only its new, additive stim_duration_s/amplitude_scale parameters are
used); trial_scheduler.py's lookback machinery. additions.txt's T9 monotonic-clock item is
deliberately NOT applied -- every timestamp in this file uses the same host_clock.now() - log_python_t0
convention as the rest of the codebase, for consistency; its CSV-flush-per-trial item needs no
action here -- pybpodapi's own Session.write() already flushes on every row (confirmed by reading
pybpod/base/pybpod-api/pybpodapi/session.py), so no submodule change was needed.
"""
import os
import random
import subprocess
import sys
import threading
import time
import traceback

import numpy as np
import matplotlib
matplotlib.use('Qt5Agg')  # DotDisplay owns the QApplication -- see CLAUDE.md's PyEval_RestoreThread
                           # crash note for why this must not be TkAgg.
import matplotlib.pyplot as plt

_TASK_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(_TASK_DIR, '..', '_wheel_shaping_shared'))
sys.path.insert(0, os.path.join(_TASK_DIR, '..', '..', '..', '_shared'))
sys.path.insert(0, os.path.join(_TASK_DIR, '..', '..', '..', '..', 'Calibration'))
import staircase
import session_state
import session_struct_export
import session_csv_parser
import debiasing
import choice_regression
import stage3_scaffold   # debiaser_entry() only
import click_train_v2 as click_train
import subject_overrides
from wheel_shaping_plots import WheelShapingPlots
from bpod_trial_helpers import (TrialRunner, was_visited, PC_EVENT_QUIESCENCE_MET, PC_EVENT_DOT_SHOWN,
                                PC_EVENT_NOT_STILL, triggering_event)
from trial_render import run_trial_render_loop, register_trial_timing, outcome_reached
import host_clock
import rotary_setup
import lick_input
# lick events: Port1In/Port1Out on every box (TrialRunner relabels training01's BNC2 input)
LICK_IN, LICK_OUT = lick_input.lick_events()
import hifi_setup
import next_trial_audio
import dot_display
from camera_recorder import CameraRecorder
from liquid_calibration import get_reward_duration_s

from confapp import conf as settings
from pybpodapi.protocol import Bpod, StateMachine


def _export_session_struct(csv_path):
    """ Every VAR_* constant this run used, harvested automatically -- stays complete as new
    parameters get added later, no hand-maintained list to fall out of sync. Wrapped in try/except
    so an export hiccup (e.g. a scipy/disk issue) never blocks session teardown -- the animal's run
    is already fully logged in the CSV regardless of whether this convenience export succeeds. """
    task_params = {k: v for k, v in globals().items() if k.startswith('VAR_')}
    try:
        mat_path, json_path = session_struct_export.export_session_struct(csv_path, task_params)
        print("Session struct exported: {0} / {1}".format(mat_path, json_path), flush=True)
    except Exception as err:
        print("WARNING: session struct export failed: {0}".format(err), flush=True)


def _cleanup_and_export():
    """ Shared teardown, called from every exit path (normal end, Stop-triggered break, Kill, and
    an unhandled per-trial exception) so hardware connections and the struct export are never
    skipped regardless of how the session ended -- see stage1_wheel_shaping.py's own identical
    helper for the fixed exception-path gap this pattern avoids. """
    try:
        runner.register('SESSION_WATER_UL', session_reward_count * VAR_REWARD_UL)
    except Exception as err:
        print("WARNING: could not register SESSION_WATER_UL: {0}".format(err), flush=True)
    runner.stop()   # writes the last buffered wheel samples, then stops the rotary's USB stream --
                     # before rotary.close() and my_bpod.close(), which it needs.
    camera.close()
    realized_fps = camera.compute_realized_fps()
    if realized_fps is not None:
        my_bpod.register_value('CAMERA_FPS_REALIZED', realized_fps)
    # longest frame read / video write -- tells a camera frame gap's cause (see CameraRecorder)
    my_bpod.register_value('CAMERA_MAX_READ_MS', camera.max_read_ms)
    my_bpod.register_value('CAMERA_MAX_WRITE_MS', camera.max_write_ms)
    dot.close()
    hifi.close()
    rotary.close()
    csv_path = my_bpod.session._path   # grab before close() -- close() deletes the Session object
                                        # that holds it
    my_bpod.close()
    _export_session_struct(csv_path)


def _git_commit():
    """ additions.txt T9: best-effort git commit hash (+dirty flag) for provenance, registered as
    a session-level VAL. Never blocks the task -- returns 'unknown' if git isn't available, this
    checkout isn't a git repo, or the git calls don't finish promptly.

    Runs the actual git calls on a background daemon thread and bounds the MAIN thread with
    thread.join(timeout=...) instead of relying on subprocess's own timeout= to bound the wait --
    confirmed on real hardware (log-stage3.txt) that subprocess.check_output(..., timeout=3) alone
    is NOT reliably enforced here: it still stalled ~84s with 'git rev-parse HEAD' despite the
    timeout. Root cause: on Windows, when Popen.communicate(timeout=...) hits its timeout it calls
    kill() then does a SECOND, unbounded communicate() to drain any remaining output before
    raising TimeoutExpired -- if git.exe (or something wrapping it) leaves a descendant process
    holding the stdout/stderr pipe open, kill() only terminates the immediate child, and that
    second unbounded drain blocks until the real operation finishes on its own. Bounding the JOIN
    instead sidesteps this entirely: even if the underlying subprocess call never returns, the main
    thread is never blocked past the join timeout -- the daemon thread is simply abandoned (same
    "stale thread" tolerance already used elsewhere in this codebase, e.g.
    TrialRunner.run_trial_state_machine()'s _stale_poll_threads).

    Timeout is 15s, not the original 5s -- confirmed on real hardware that even 'git rev-parse
    HEAD' alone (normally near-instant) was still regularly taking longer than 5s on this rig even
    after this threading fix went in (registering GIT_COMMIT='unknown' every real session since),
    so 5s was cutting it off before it could ever actually succeed. The underlying git slowness on
    this rig is unexplained and NOT fixed by this -- 15s just gives it more room to finish before
    giving up, while staying far below the original 60-90s stall this whole mechanism exists to
    bound. """
    result = {}

    def _worker():
        try:
            commit = subprocess.check_output(
                ['git', 'rev-parse', 'HEAD'], cwd=_TASK_DIR,
                stderr=subprocess.DEVNULL, timeout=15).decode('utf-8').strip()
        except Exception:
            return
        try:
            dirty = subprocess.call(
                ['git', 'diff', '--quiet'], cwd=_TASK_DIR,
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=15) != 0
            dirty_suffix = '-dirty' if dirty else ''
        except Exception:
            dirty_suffix = '-unknown'
        result['commit'] = '{0}{1}'.format(commit, dirty_suffix)

    worker = threading.Thread(target=_worker, daemon=True)
    worker.start()
    worker.join(timeout=15.0)
    return result.get('commit', 'unknown')


# --- who this session is for -----------------------------------------------------------------------

_raw_subjects = getattr(settings, 'PYBPOD_SUBJECTS', None)
if not _raw_subjects:
    raise RuntimeError(
        "No subject selected in the GUI for this session (PYBPOD_SUBJECTS is empty) -- select a "
        "subject before running this task.")
VAR_SUBJECT_ID = session_csv_parser.parse_subject_name(_raw_subjects[0])
VAR_PROJECT_DIR = os.path.abspath(os.path.join(_TASK_DIR, '..', '..'))

# --- stage parameters (training_protocol.md Revision 2, Stage 4) -------------------------------------

VAR_MAX_TRIALS = 1000                # hard-ceiling safety backstop, well above what a 90-min
                                      # session at this stage's pace should ever reach
VAR_QUIESCENCE_S = 0.1               # FIXED fallback only -- used unless 'quiescence_unlocked' is
                                      # already True (the normal case by the time a subject reaches
                                      # Stage 4; see Stage 2's own module for the unlock condition),
                                      # in which case the persisted per-trial staircase continues
                                      # uninterrupted instead (see the trial loop below).
VAR_STEADY_THRESHOLD_DEG = 4         # IBL convention, same as every other task -- hold-still deadzone
VAR_RESPONSE_TIMEOUT_S = 5.0         # doc's own epoch table: response window <=5s
VAR_PRE_DOT_STILL_DEG = 2.0          # as Stage 3 (2026-12-18, ported): when DotOn asks for the dot, the
VAR_PRE_DOT_STILL_WINDOW_S = 0.1     # wheel must have moved <= 2deg over the last 100ms, else no dot
                                      # and the trial is premature ('pre_dot', PC_NotStill)

VAR_THRESHOLD_FINAL_DEG = 35         # matches this project's established final-task convention
VAR_TRIAL_COUNT_ADVANCE = 100        # lowered from the doc's original 200, per explicit
                                      # instruction. (MAIN trials only -- warmup/
                                      # repeat excluded, see session_trial_count below)

VAR_STIM_DURATION_S = staircase.STAGE4_CUE_S   # 0.50s: Stage 4's own fixed cue since 2026-12-18 (D8; it was
                                      # staircase.CUE_DURATION_S = 0.35s, which Stage 3 keeps). The
                                      # one-sided click train plays during the cue only.
# No cue-to-dot delay since 2026-12-18 (D1; it was U(0.1, 0.2)s, DelayPeriod): no stage before the
# delay stage (Stage 6) waits between the cue and the dot other than the dot jitter below.
STAGE4_RULES = '2026-12-23'           # registered per session; change it whenever a Stage 4 rule
                                      # changes (GIT_COMMIT is 'unknown' on the rig). '2026-12-18':
                                      # no delay, 0.5s cue, dot jitter U(0.05, 0.25)s, premature
                                      # turns as Stage 3, threshold only rises (to 0.90), hold
                                      # +0.05s per 10 clean holds, timeouts in the Hu debiaser.
                                      # '2026-12-22': two-sided clicks (gamma 1 / 0.8 / 0.65) once
                                      # the hold is reached with good fidelity, and done needs a
                                      # two-sided session; a fresh side after an abort (no repeats);
                                      # the in-trial abort limit rises when early turns are controlled;
                                      # an early turn toward the correct side counts as a response
                                      # for the response-threshold staircase.
                                      # '2026-12-23' (stage4_gamma_mix_for_claude_code.md): signed
                                      # GAMMA; the > 70% gate and the sub-chance stop on gamma-1
                                      # trials; the click-weight fit on the cue's click difference;
                                      # a graded gamma mix (easy first, uniform once gamma 0.65 is
                                      # >= 70%); per-gamma summary VALs.

VAR_CUE_ABORT_THRESHOLD_DEG_PLACEHOLDER = 2.5 * VAR_STEADY_THRESHOLD_DEG   # 10deg -- PLACEHOLDER
                                      # only. Reused from full_protocol_lookback_test.py's own
                                      # hardware-precedented value since the doc's real derivation
                                      # procedure (derive_intrial_threshold.py) only runs at the
                                      # END of Stage 4 (by hand). Replace the persisted 'in_trial_threshold_deg'
                                      # once that has run at least once for this subject. Since
                                      # 2026-12-22 also raised by the task when early turns are
                                      # controlled (staircase.next_cue_abort_threshold).

VAR_ITI_S = 1.5                      # fixed correct-trial ITI from Stage 3 on (spec A2):
                                      # Stage 2's final 'iti_s'. No staircase after Stage 2.
# An abort (wheel moved during cue, delay or J1) costs the same time as an error (spec A4):
# AbortITI lasts VAR_INCORRECT_ITI_S. With a cheaper abort, breaking fixation would be the cheaper
# exit from a trial the animal expects to get wrong -- concentrated at low |gamma| once the cue has
# wrong-side clicks, which biases the psychometric and accumulator fits.
VAR_INCORRECT_ITI_S = 7.0            # fixed error/abort ITI, as Stage 3 (4.0s, the doc's epoch
                                      # table, until 2026-12-04)
VAR_CONSUMPTION_WINDOW_S = 3.0       # not doc-specified for this stage -- same flagged/tunable
                                      # placeholder convention as every other unspecified duration
                                      # in this codebase; matches full_protocol_lookback_test.py's
                                      # own value.

VAR_REWARD_UL = float(os.environ.get('RUN_SESSION_REWARD_UL', 4.0))   # target reward volume --
                                      # valve open time is derived from this via
                                      # Calibration/liquid_calibration.py's own fitted curve. The
                                      # env var lets run_session.py's own launch-time reward field
                                      # override this default; absent (real PyBpod-GUI launch) ->
                                      # falls back to the hardcoded default, unchanged behavior.
VAR_REWARD_DURATION = get_reward_duration_s(VAR_REWARD_UL)

VAR_DOT_ONSET_JITTER_MIN_S = 0.05    # dot jitter, as Stage 3 (2026-12-18, D1; it was U(0.1, 0.2)s
VAR_DOT_ONSET_JITTER_MAX_S = 0.25    # after the delay): cue end -> dot, U(0.05, 0.25)s. A native,
                                     # abort-guarded DotOnsetDelay state at the end of cue_sma.
VAR_DOT_PAINT_LAG_S = 0.043          # as Stage 3: measured median, end of the cue machine -> dot on
                                     # screen; subtracted from DotOnsetDelay's timer so the real
                                     # wait is the drawn jitter
VAR_DOT_DISAPPEAR_MIN_S = staircase.DOT_DISAPPEAR_MIN_S   # J2, shared by all stages (spec A5)
VAR_DOT_DISAPPEAR_MAX_S = staircase.DOT_DISAPPEAR_MAX_S

VAR_DOT_EDGE_FRACTION = 0.9
VAR_RENDER_HZ = 30

VAR_CLICK_ATTENUATION_DB = 6.0       # doc: "start ~6dB below final"
VAR_CLICK_ATTENUATION_SESSIONS = 2   # doc: "for 2-3 sessions" -- picked 2, tunable. Counted
                                      # down only by a full session (>= VAR_TRIAL_COUNT_ADVANCE
                                      # responded main trials), so a crashed or stopped-early
                                      # session doesn't use one up (spec B9)

VAR_HIFI_SAMPLING_RATE = 44100      # the HiFi's lowest rate: 4x less upload than its 192 kHz
                                    # default (5.75s stereo click tail: 1.0MB, ~0.1s); the
                                    # clicks (4/10 kHz) are far below its 22 kHz limit
VAR_TARGET_SPL_DB = 70.0             # not specified by the doc -- flagged/tunable, same "pick a
                                      # reasonable default" convention as other unset parameters
                                      # here. Waveform amplitude is derived from this via
                                      # Calibration/sound_calibration.py's fitted curve (see
                                      # VAR_LEFT_AMPLITUDE_SCALE/VAR_RIGHT_AMPLITUDE_SCALE below) --
                                      # VAR_CLICK_ATTENUATION_DB above is then an additional
                                      # multiplier ON TOP of this calibrated base amplitude during
                                      # the warmup-attenuation sessions, not a substitute for it.

VAR_WARMUP_TRIAL_MIN = 20            # warm-up (spec B7, Pinto et al. 2018): at least 20 trials,
VAR_WARMUP_TRIAL_MAX = 60            # then until the last 10 are >= 85% correct with <= 10 points
VAR_WARMUP_EXIT_ACCURACY = 0.85      # of L/R accuracy difference, at most 60. Excluded from the
VAR_WARMUP_EXIT_MAX_BIAS = 0.10      # advancement stats; WARMUP_EXIT_REASON says how it ended.

VAR_SESSION_CAP_S = 45 * 60          # 45-minute cap, per explicit instruction (was the doc SS3.2/
                                      # Tag E 90-minute value)
# If the LAST session for this subject+protocol ended via Stop/Kill/crash (no SESSION_END_REASON
# registered) and this one is starting soon enough to count as its own continuation (same
# merge-eligibility window build_training_log.py's own session-merging uses), reduce today's own
# time cap by however long that interrupted bout already ran -- so a restart doesn't hand the
# animal a full fresh 90 minutes on top of what it already did. Resets back to the full value
# automatically once a session reaches its own deliberate end (see
# session_csv_parser.compute_remaining_quota()'s own docstring).
_, VAR_SESSION_CAP_S = session_csv_parser.compute_remaining_quota(
    os.path.dirname(os.path.abspath(os.getcwd())), os.path.basename(os.path.abspath(os.getcwd())),
    os.path.splitext(os.path.basename(__file__))[0], VAR_SUBJECT_ID, full_cap_s=VAR_SESSION_CAP_S)
VAR_NO_INIT_TIMEOUT_S = 5 * 60       # ...or 5 continuous minutes with no trial initiated (3 min
                                     # until 2026-12-18, per instruction)
VAR_CONSECUTIVE_ABORT_LIMIT = 20     # ...or 20 consecutive aborts
VAR_NO_CHOICE_TIMEOUT_S = 5 * 60     # ...or 5 minutes since the last L/R choice: timeouts and
                                     # aborts don't reset it (2026-12-18, per instruction; until
                                     # then 10 timeouts with no choice between them)
VAR_SUBCHANCE_BLOCK_SIZE = 20        # ...or sub-chance accuracy across 3 consecutive 20-trial
VAR_SUBCHANCE_BLOCKS = 3             # blocks at the easiest level (every Stage-4 trial, here)

VAR_ASYMMETRIC_THRESHOLD_ENABLED = False   # Stage 4.5 scaffold hook ("held in reserve, deployed
                                      # only by Stage-4 triage") -- NOT built, per the doc's own
                                      # framing; this flag exists only so a future implementation
                                      # has an obvious place to hook in, not as a working feature.

VAR_ROTARY_USB_PORT = None
VAR_STILL_POLL_HZ = 100              # how often the hold-to-init check re-evaluates the streamed
                                      # samples. The wheel's own sample rate is set by the rotary
                                      # firmware's USB stream, not by this (see rotary_stream.py).
VAR_POLL_HZ = 100                    # unused in stream mode (polling-mode TrialRunner only)

SOFTCODE_DOT_ON = 1                  # sent by DotOn's entry: draw the dot (and answer once painted)
VAR_DOT_HANDSHAKE_TIMEOUT_S = 1.0    # DotOn -> DotTimeout if the PC hasn't confirmed the dot by then
VAR_WAIT_QUIESCENCE_MAX_S = 3600.0   # WaitQuiescence's own timer ("as long as it takes")
SOFTCODE_CROSSED = 2                 # sent by Reward/ErrorConsumption's entry: freeze the dot
SOFTCODE_PUNISH = 3                  # sent by AbortPunish/ErrorPunish's entry: white screen flash,
                                     # in lockstep with the native LED pulse

VAR_GO_CUE_LED_CHANNEL = 'PWM1'      # repurposed as a punishment signal only (abort / incorrect
                                      # choice) -- the dot alone is the go cue, see WheelDotPeriod.
# ErrorConsumption -> ErrorPunish: the error flash comes 0.7-1.0s after the error crossing, drawn per
# trial independently of J2 and never ended by a lick (spec B8). It used to come at the first lick
# or 0.5s, so it was locked to lick onset, overlapped most of the J2 window, and could hide the dot
# offset on error trials only. 0.7s is 100ms after the latest possible dot offset (0.6s).
VAR_ERROR_FLASH_DELAY_MIN_S = 0.7
VAR_ERROR_FLASH_DELAY_MAX_S = 1.0
VAR_ERROR_FLASH_S = 0.5              # 0.35s until 2026-11-16 (lengthened per instruction); punishment flash duration (LED + full-white screen), on
                                      # WheelAbort and the incorrect-choice path only.
VAR_PUNISH_FLASH = False             # no punishment flash since 2026-12-04, same as Stage 3 (per
                                      # instruction). Errors and aborts cost only the error ITI.
                                      # AbortPunish/ErrorPunish stay as 0s states sending
                                      # SOFTCODE_PUNISH: the outcome marker the next trial's audio
                                      # upload waits for.
# Aborts and premature turns (every turn before the dot) as in Stage 3 (2026-12-18, ported): their own
# SoftCode, which is also the abort's outcome marker for the next trial's audio upload; the flash
# state lasts VAR_ABORT_FLASH_S inside the abort's VAR_INCORRECT_ITI_S, whether or not the screen
# actually flashes (ABORT_FLASH_ON). Errors stay dark (VAR_PUNISH_FLASH).
SOFTCODE_ABORT_FLASH = 4
VAR_ABORT_FLASH_S = 0.1
ABORT_PUNISH_OUTPUTS = [('SoftCode', SOFTCODE_ABORT_FLASH)]
PUNISH_STATE_S = VAR_ERROR_FLASH_S if VAR_PUNISH_FLASH else 0
PUNISH_OUTPUTS = ([(VAR_GO_CUE_LED_CHANNEL, 255)] if VAR_PUNISH_FLASH else []) + [('SoftCode', SOFTCODE_PUNISH)]

VAR_CAMERA_INDEX = None
VAR_CAMERA_OUTPUT_PATH = 'session_video.avi'
VAR_CAMERA_FPS = 30.0
VAR_CAMERA_PREVIEW = os.environ.get('RUN_SESSION_DASHBOARD') != '1'   # preview shown only in short
                                       # snippets (see camera.show_snippet() calls below), never
                                       # continuously. False when launched from run_session.py --
                                       # see stage1_wheel_shaping.py's own identical comment.
VAR_CAMERA_SNIPPET_S = 1.0

# --- persisted cross-session state (same file as Stage 1/2) ------------------------------------------

state = session_state.StageState(VAR_PROJECT_DIR, VAR_SUBJECT_ID, defaults={
    'threshold_fraction': staircase.THRESHOLD_FRACTION_DEFAULT,   # fallback only -- normally
                                       # already set to Stage 2's real ending value.
    'in_trial_threshold_deg': VAR_CUE_ABORT_THRESHOLD_DEG_PLACEHOLDER,
    'click_attenuation_sessions_remaining': VAR_CLICK_ATTENUATION_SESSIONS,
    'sessions_trial_count_history': [],   # shared list name with Stage 1/2 -- harmless, unused by
                                           # this stage's own gate (stage4_sessions_history)
    'hu_debias_history': [],              # [[side, correct], ...] responded trials, Stage 3-4
    'gamma_mix_step': 0,                  # 2026-12-23: staircase.STAGE4_GAMMA_MIX_STEPS index
    'stage4_sessions_history': [],        # bools: did each past Stage-4 session meet
                                           # staircase.stage4_gates_met()? (a record only; one
                                           # qualifying session finishes Stage 4 since 2026-12-04)
    'stim_duration_s': VAR_STIM_DURATION_S,   # this stage's cue; written at session end since
                                               # 2026-12-18 (0.35 -> 0.50, logged once)
    'abort_flash_on': None,          # None = not decided yet (subject_overrides.ABORT_FLASH_INITIAL)
    'two_sided_clicks_on': False,    # 2026-12-22: set by staircase.next_two_sided() at session end
    'consecutive_successes': 0,      # the response staircase's streaks: Stage 2 normally sets
    'consecutive_failures': 0,       # them; a subject without Stage 2 history crashed (KeyError)
    'quiescence_unlocked': False,    # set by Stage 2 only -- fallback for a subject that somehow
                                      # skipped it (see VAR_QUIESCENCE_S above).
    'quiescence_s': staircase.QUIESCENCE_FLOOR_S,
    'quiescence_consecutive_successes': 0,
    'quiescence_consecutive_failures': 0,
})

# Response-threshold staircase (the former Stage 5's, merged in 2026-12-04): +10% of final per 20
# responses in a row (correct or not), up to STAGE4_RESPONSE_THRESHOLD_FINAL_FRACTION (0.90). Since
# 2026-12-18 (D4) it only ever rises: a timeout, a premature turn or DotTimeout breaks the run of 20
# but never lowers it (it used to drop 10% per 5 in a row, so a session ending on 10 timeouts could
# never pass the gate). A start above 0.90 is kept. Same class and persisted keys as Stage 2.
threshold_obj = staircase.ThresholdStaircase(
    current_fraction=state.get('threshold_fraction'),
    consecutive_successes=state.get('consecutive_successes'),
    consecutive_failures=state.get('consecutive_failures'),
    floor=staircase.STAGE4_RESPONSE_THRESHOLD_FLOOR_FRACTION,
    ceiling=staircase.STAGE4_RESPONSE_THRESHOLD_FINAL_FRACTION,
    step_down=False)
VAR_RESPONSE_THRESHOLD_DEG = threshold_obj.current_fraction * VAR_THRESHOLD_FINAL_DEG   # at start

# Start-up safety (2026-12-18, D4/D7), before anything connects to Bpod. The threshold never steps
# down in Stage 4, so a subject must arrive with a sensible one; at 0 the dot gain divides by zero.
VAR_MIN_START_THRESHOLD_FRACTION = 0.50
VAR_MIN_START_THRESHOLD_DEG = 20.0
if (threshold_obj.current_fraction < VAR_MIN_START_THRESHOLD_FRACTION - 1e-9
        or VAR_RESPONSE_THRESHOLD_DEG < VAR_MIN_START_THRESHOLD_DEG - 1e-9):
    print("STAGE 4 NOT STARTED: {0}'s saved turn threshold is {1:.3f} of final ({2:.1f}deg); Stage 4 "
          "needs at least {3:.2f} and {4:.0f}deg, because its threshold only ever rises. Check "
          "subjects/{0}/wheel_shaping_state.json ('threshold_fraction').".format(
              VAR_SUBJECT_ID, threshold_obj.current_fraction, VAR_RESPONSE_THRESHOLD_DEG,
              VAR_MIN_START_THRESHOLD_FRACTION, VAR_MIN_START_THRESHOLD_DEG), flush=True)
    sys.exit(1)
# The white-screen flash on a turn before the dot (D5): the same per-animal rule and saved state as
# Stage 3, so an animal arrives with the flash on or off as it left Stage 3.
ABORT_FLASH_SAVED = subject_overrides.abort_flash_saved_start(VAR_SUBJECT_ID, state.get('abort_flash_on'))
ABORT_FLASH_ON = subject_overrides.abort_flash_on(VAR_SUBJECT_ID, state.get('abort_flash_on'))
# A per-animal right-turn threshold (subject_overrides.py, Stage 3 only) that hasn't grown back to
# the normal threshold yet: Stage 4 has no asymmetric threshold, so the animal isn't ready.
_right_turn_override = subject_overrides.right_turn_threshold(
    VAR_SUBJECT_ID, state.data.get('right_turn_threshold_deg'), VAR_RESPONSE_THRESHOLD_DEG)
if _right_turn_override is not None:
    print("STAGE 4 NOT STARTED: {0} still has its Stage 3 right-turn threshold override active "
          "({1:.1f}deg vs the normal {2:.1f}deg, subject_overrides.py). Keep it in Stage 3 until "
          "that has grown to the normal threshold.".format(
              VAR_SUBJECT_ID, _right_turn_override, VAR_RESPONSE_THRESHOLD_DEG), flush=True)
    sys.exit(1)
# In-trial abort limit: at least 12.5deg in Stage 4 since 2026-12-22 (per instruction; the saved
# value was the 10deg placeholder for every animal), raised further by the early-turn rule.
VAR_CUE_ABORT_THRESHOLD_MIN_DEG = 12.5
_saved_cue_abort_deg = state.get('in_trial_threshold_deg')
VAR_CUE_ABORT_THRESHOLD_DEG = max(_saved_cue_abort_deg, VAR_CUE_ABORT_THRESHOLD_MIN_DEG)
CUE_ABORT_THRESHOLD_RAISED_FROM_DEG = (_saved_cue_abort_deg
                                       if VAR_CUE_ABORT_THRESHOLD_DEG > _saved_cue_abort_deg + 1e-9 else None)
_click_attenuation_remaining = state.get('click_attenuation_sessions_remaining')

# The saved cue: Stage 3's 0.35s is the normal arrival value, so 0.35 -> 0.50 is logged once as a
# change (STIM_DURATION_CHANGED_FROM_S), not as a reset; any other value was left by the old cue
# staircase (STIM_DURATION_RESET_FROM_S, as before).
_saved_stim_s = state.get('stim_duration_s') or 0
STIM_DURATION_CHANGED_FROM_S = (_saved_stim_s if abs(_saved_stim_s - staircase.CUE_DURATION_S) < 1e-9
                                else None)
STIM_DURATION_RESET_FROM_S = (_saved_stim_s if abs(_saved_stim_s - VAR_STIM_DURATION_S) > 1e-9
                              and STIM_DURATION_CHANGED_FROM_S is None else None)
# Read-only: Stage 1/2 own 'iti_s'. A value above VAR_ITI_S came from the old Stage 3/4 ramp.
ITI_RESET_FROM_S = (state.data.get('iti_s') if (state.data.get('iti_s') or 0) > VAR_ITI_S + 1e-9 else None)

# The trial-start hold always runs in Stage 4 (2026-12-18): a subject whose hold staircase Stage 2
# never unlocked starts it here at STAGE4_QUIESCENCE_START_S (0.25s) instead of failing the gate
# forever on quiescence_s=None; the latch is then set at session end.
QUIESCENCE_STARTED_HERE = not state.get('quiescence_unlocked')
quiescence_unlocked = True
quiescence_obj = staircase.QuiescenceStaircase(
    current_s=(staircase.STAGE4_QUIESCENCE_START_S if QUIESCENCE_STARTED_HERE
               else state.get('quiescence_s')),
    consecutive_successes=0 if QUIESCENCE_STARTED_HERE else state.get('quiescence_consecutive_successes'),
    consecutive_failures=0 if QUIESCENCE_STARTED_HERE else state.get('quiescence_consecutive_failures'),
    ceiling_s=staircase.STAGE4_QUIESCENCE_CEILING_S,
    successes_to_step_up=staircase.STAGE4_QUIESCENCE_SUCCESSES_TO_STEP_UP,
    step_down=False,   # never down (2026-12-04)
    step_up_s=staircase.STAGE4_QUIESCENCE_STEP_UP_S)   # +0.05s per 10 clean holds, up to 0.55s (D2)

# Two-sided clicks (2026-12-22): fixed for the whole session from the saved state, switched on at the
# end of a session in which the hold was reached with good fidelity (staircase.next_two_sided()).
# Off: every trial is gamma 1, exactly as before. On: main trials draw gamma from
# staircase.STAGE4_TWO_SIDED_GAMMA_MIX; warm-up trials stay gamma 1.
TWO_SIDED_ON = bool(state.get('two_sided_clicks_on'))
# The mix's step (2026-12-23): easy-weighted first, uniform once gamma 0.65 is >= 70% correct.
GAMMA_MIX_STEP = max(0, min(staircase.STAGE4_GAMMA_MIX_LAST_STEP, int(state.get('gamma_mix_step'))))

# --- connect to Bpod, resolve modules ----------------------------------------------------------------

my_bpod = Bpod()
print("Connected to Bpod on {0}".format(my_bpod.serial_port), flush=True)

rotary, rotary_bpod_module = rotary_setup.connect_rotary(my_bpod, usb_port=VAR_ROTARY_USB_PORT)
reset_positions_trigger_id, rotary_channel = rotary_setup.build_reset_trigger(
    rotary_bpod_module, marker_code=rotary_setup.DOT_ONSET_MARKER_CODE)

# 6 thresholds -- same ordering convention as full_protocol_lookback_test.py: steady (hold-still),
# response (choice), cue-abort (in-trial) -- index order determines event numbering.
# Armed once here, before the stream starts; the trial loop re-sets them (inside stream.paused())
# only when the response staircase moves.
applied_thresholds = [-VAR_STEADY_THRESHOLD_DEG, VAR_STEADY_THRESHOLD_DEG,
                      -VAR_RESPONSE_THRESHOLD_DEG, VAR_RESPONSE_THRESHOLD_DEG,
                      -VAR_CUE_ABORT_THRESHOLD_DEG, VAR_CUE_ABORT_THRESHOLD_DEG]
event_names = rotary_setup.set_and_enable_thresholds(rotary, applied_thresholds)
rotary.enable_evt_transmission()
left_event, right_event = event_names[2], event_names[3]
wheel_abort_event_neg, wheel_abort_event_pos = event_names[4], event_names[5]

hifi = hifi_setup.connect_hifi(my_bpod, sampling_rate=VAR_HIFI_SAMPLING_RATE)
hifi_stop_msg_id, hifi_channel = hifi_setup.build_stop_trigger(my_bpod)

# Per-animal click frequencies (subject_overrides.py, only UM002 has any): 4/10 kHz for everyone
# else, and then build_waveform() gets no frequency arguments, as before.
LEFT_HZ, RIGHT_HZ = subject_overrides.click_frequencies(
    VAR_SUBJECT_ID, click_train.VAR_LEFT_FREQ_HZ, click_train.VAR_RIGHT_FREQ_HZ)
CLICK_FREQ_OVERRIDE = subject_overrides.frequency_override_label(VAR_SUBJECT_ID)
CLICK_FREQ_KWARGS = ({'left_freq_hz': LEFT_HZ, 'right_freq_hz': RIGHT_HZ}
                     if CLICK_FREQ_OVERRIDE is not None else {})
subject_overrides.require_sound_calibration(VAR_SUBJECT_ID, VAR_TARGET_SPL_DB)
VAR_LEFT_AMPLITUDE_SCALE, VAR_RIGHT_AMPLITUDE_SCALE = hifi_setup.compute_calibrated_amplitudes(
    VAR_TARGET_SPL_DB, LEFT_HZ, RIGHT_HZ)

my_bpod.register_value('LEFT_THRESHOLD_DEG', -VAR_RESPONSE_THRESHOLD_DEG)
my_bpod.register_value('RIGHT_THRESHOLD_DEG', VAR_RESPONSE_THRESHOLD_DEG)
my_bpod.register_value('GIT_COMMIT', _git_commit())
my_bpod.register_value('REWARD_UL', VAR_REWARD_UL)
lick_input.register_lick_input(my_bpod)   # LICK_INPUT=Port1 (logged names), LICK_INPUT_PHYSICAL
my_bpod.register_value('SOFTCODE_MAP', '1=DotOnRequest,2=OutcomeFreeze,3={0},4=AbortFlash'.format(
    'PunishFlash' if VAR_PUNISH_FLASH else 'Error'))   # Bpod->PC SoftCode numbers (SOFTCODE rows)
# What compute_remaining_quota() found at startup (an interrupted-and-restarted bout shortens this
# session's quota) -- registered so a surprisingly short session is traceable to its cause.
my_bpod.register_value('QUOTA_REDUCED_BY', session_csv_parser.LAST_QUOTA_INFO.get('used_trials', 0))
my_bpod.register_value('QUOTA_CHAIN_SESSIONS',
                       ','.join(session_csv_parser.LAST_QUOTA_INFO.get('chain_sessions', [])))
my_bpod.register_value('TARGET_SPL_DB', VAR_TARGET_SPL_DB)
my_bpod.register_value('HIFI_SAMPLING_RATE', hifi.sampling_rate)
my_bpod.register_value('ERROR_FLASH_S', PUNISH_STATE_S)   # 0 = no flash
my_bpod.register_value('ABORT_FLASH_ON', ABORT_FLASH_ON)
my_bpod.register_value('ABORT_FLASH_S', VAR_ABORT_FLASH_S if ABORT_FLASH_ON else 0)   # 0 = no flash
if 'abort_flash' in subject_overrides.OVERRIDES.get(VAR_SUBJECT_ID, {}):
    my_bpod.register_value('ABORT_FLASH_OVERRIDE', 'on' if ABORT_FLASH_ON else 'off')
my_bpod.register_value('INCORRECT_ITI_S', VAR_INCORRECT_ITI_S)
# A response timeout costs the error ITI too (2026-12-18, per instruction; was VAR_ITI_S): its
# NoResponse state goes to IncorrectITI.
my_bpod.register_value('NO_RESPONSE_ITI_S', VAR_INCORRECT_ITI_S)
my_bpod.register_value('NO_INIT_TIMEOUT_S', VAR_NO_INIT_TIMEOUT_S)
my_bpod.register_value('NO_CHOICE_TIMEOUT_S', VAR_NO_CHOICE_TIMEOUT_S)
if STIM_DURATION_RESET_FROM_S is not None:
    my_bpod.register_value('STIM_DURATION_RESET_FROM_S', STIM_DURATION_RESET_FROM_S)
if STIM_DURATION_CHANGED_FROM_S is not None:
    my_bpod.register_value('STIM_DURATION_CHANGED_FROM_S', STIM_DURATION_CHANGED_FROM_S)
    print("Cue {0:.2f}s from Stage 4 on (saved value was {1:.2f}s)".format(
        VAR_STIM_DURATION_S, STIM_DURATION_CHANGED_FROM_S), flush=True)
my_bpod.register_value('STAGE4_RULES', STAGE4_RULES)
my_bpod.register_value('TWO_SIDED_ON', TWO_SIDED_ON)
if CUE_ABORT_THRESHOLD_RAISED_FROM_DEG is not None:
    my_bpod.register_value('CUE_ABORT_THRESHOLD_RAISED_FROM_DEG', CUE_ABORT_THRESHOLD_RAISED_FROM_DEG)
    print("In-trial abort limit {0:.1f}deg (Stage 4 minimum; saved value was {1:.1f}deg)".format(
        VAR_CUE_ABORT_THRESHOLD_DEG, CUE_ABORT_THRESHOLD_RAISED_FROM_DEG), flush=True)
# The gamma levels main trials can draw this session, and their weights (2026-12-23; one level,
# gamma 1, while two-sided clicks are off). GAMMA (per trial) is signed: + = right.
_mix_now = staircase.stage4_gamma_mix(GAMMA_MIX_STEP) if TWO_SIDED_ON else ((1.0, 1.0),)
if TWO_SIDED_ON:
    my_bpod.register_value('GAMMA_MIX_STEP', GAMMA_MIX_STEP)
my_bpod.register_value('STAGE4_GAMMA_LEVELS', ','.join('{0:g}'.format(g) for g, _p in _mix_now))
my_bpod.register_value('STAGE4_GAMMA_MIX', ','.join('{0:g}:{1:g}'.format(g, p) for g, p in _mix_now))
my_bpod.register_value('STIM_DURATION_FIXED_S', VAR_STIM_DURATION_S)
if QUIESCENCE_STARTED_HERE:
    my_bpod.register_value('QUIESCENCE_STARTED_IN_STAGE4', True)
if ITI_RESET_FROM_S is not None:
    my_bpod.register_value('ITI_RESET_FROM_S', ITI_RESET_FROM_S)
    print("ITI fixed at {0:.2f}s from Stage 3 on (saved value was {1:.2f}s)".format(
        VAR_ITI_S, ITI_RESET_FROM_S), flush=True)
my_bpod.register_value('LEFT_FREQ_HZ', LEFT_HZ)
my_bpod.register_value('RIGHT_FREQ_HZ', RIGHT_HZ)
if CLICK_FREQ_OVERRIDE is not None:
    my_bpod.register_value('CLICK_FREQ_OVERRIDE', CLICK_FREQ_OVERRIDE)

log_python_t0 = host_clock.now()
runner = TrialRunner(my_bpod, rotary, log_python_t0, still_poll_hz=VAR_STILL_POLL_HZ,
                      poll_hz=VAR_POLL_HZ, use_stream=True,
                      marker_code=rotary_setup.DOT_ONSET_MARKER_CODE)
runner.start()   # starts the rotary's own session-long USB stream (see rotary_stream.py) -- from
                  # here on, never call an ack-reading rotary command directly.

dot = dot_display.create_dot_display(diameter_scale=staircase.DOT_DIAMETER_SCALE)   # 1.25x (2026-12-21)
dot.show()
dot.clear()

camera = CameraRecorder(log_python_t0, camera_index=VAR_CAMERA_INDEX,
                         output_path=VAR_CAMERA_OUTPUT_PATH, fps=VAR_CAMERA_FPS,
                         preview=VAR_CAMERA_PREVIEW)
camera.start()
# Diagnostic marker only (see STAGE3_TEST_PLAN.md) -- a real bench-test session froze right after
# CameraRecorder's own construction print, with the actual exception truncated by the GUI's CSV
# console capture ("Exception ignored in: ..." -- a GC/destructor-context error, which a try/except
# around construction would not catch, and which Python 3.6 has no sys.unraisablehook to intercept
# cleanly). This print exists only to confirm, on the next run, whether execution gets past
# camera.start() before whatever kills the process -- not a fix for the crash itself.
print("DEBUG: camera.start() returned OK", flush=True)

my_bpod.register_value('CAMERA_START_TIME', camera.start_time_s)
my_bpod.register_value('CAMERA_OUTPUT_PATH', camera.output_path)
my_bpod.register_value('CAMERA_FPS', camera.fps)
my_bpod.register_value('CAMERA_BACKEND', camera.backend)
my_bpod.register_value('DOT_DIAMETER_PX', dot_display.scaled_diameter_px(staircase.DOT_DIAMETER_SCALE))

# Geometry-aware gain (same derivation as every other dot-coupled script), signed via
# rotary_setup.screen_direction_gain() for this rig's confirmed wheel->screen direction.
screen_width_px = dot.get_screen_width_px()
dot_gain = rotary_setup.screen_direction_gain(
    (VAR_DOT_EDGE_FRACTION * (screen_width_px / 2.0)) / VAR_RESPONSE_THRESHOLD_DEG)
dot.set_deg_to_px_gain(dot_gain)
print("Dot gain calibrated to {0:.2f} px/wheel-deg (screen width {1}px, response threshold "
      "{2:.1f}deg)".format(dot_gain, screen_width_px, VAR_RESPONSE_THRESHOLD_DEG), flush=True)

render_interval = 1.0 / VAR_RENDER_HZ

bench_plots = WheelShapingPlots(
    stage=4, threshold_final_deg=VAR_THRESHOLD_FINAL_DEG,
    prev_session_values={'threshold_deg': VAR_RESPONSE_THRESHOLD_DEG},
    session_status={'click_attenuated': _click_attenuation_remaining > 0,
                     'in_trial_threshold_deg': VAR_CUE_ABORT_THRESHOLD_DEG,
                     'quiescence_s': quiescence_obj.current_s if quiescence_unlocked else None,
                     'two_sided_on': TWO_SIDED_ON,
                     'gamma_mix_step': GAMMA_MIX_STEP if TWO_SIDED_ON else None},
    reward_ul=VAR_REWARD_UL,
    # See stage1_wheel_shaping.py's own identical comment -- suppresses this script's own popup
    # window only when launched from run_session.py, which shows the same data in its own window.
    embed=(os.environ.get('RUN_SESSION_DASHBOARD') == '1'),
    headless=(os.environ.get('RUN_SESSION_DASHBOARD') == '1'))

# --- trial loop -----------------------------------------------------------------------------------

print("Starting Stage 4 -- response threshold {0:.1f}deg (staircase, target {4:.0%}), hold scale "
      "{5}, in-trial threshold {1:.1f}deg{2}, click level {3}".format(
          VAR_RESPONSE_THRESHOLD_DEG, VAR_CUE_ABORT_THRESHOLD_DEG,
          ' (PLACEHOLDER -- not yet empirically derived)'
          if VAR_CUE_ABORT_THRESHOLD_DEG == VAR_CUE_ABORT_THRESHOLD_DEG_PLACEHOLDER else '',
          'ATTENUATED (-{0:.0f}dB, {1} session(s) remaining)'.format(
              VAR_CLICK_ATTENUATION_DB, _click_attenuation_remaining)
          if _click_attenuation_remaining > 0 else 'FULL',
          staircase.STAGE4_RESPONSE_THRESHOLD_FINAL_FRACTION,
          '{0:.3f}s (staircase, up to {1:.2f}s)'.format(
              quiescence_obj.current_s, staircase.STAGE4_QUIESCENCE_CEILING_S)
          if quiescence_unlocked else '{0:.2f}s fixed'.format(VAR_QUIESCENCE_S)), flush=True)

session_start_time = host_clock.now()
# for the dashboard's elapsed / time-left line (host_clock time, same as the cap check)
my_bpod.register_value('SESSION_START_TIME', session_start_time)
my_bpod.register_value('SESSION_CAP_S', VAR_SESSION_CAP_S)
last_initiation_time = session_start_time
session_reward_count = 0
session_trial_count = 0        # MAIN trials only -- feeds VAR_TRIAL_COUNT_ADVANCE
total_attempts = 0              # every trial attempt (warmup+main+repeat), feeds abort_rate
total_aborts = 0                # wheel aborts in the cue machine
total_premature = 0             # every premature trial: wheel aborts + pre_dot
main_attempts = 0               # main-trial attempts (no warm-up, no repeats), for the D3 gate
main_premature = 0              # ...and how many of them were premature
consecutive_aborts = 0          # premature trials in a row (any type)
last_choice_time = session_start_time   # last Reward/error; VAR_NO_CHOICE_TIMEOUT_S
main_trial_correct = []         # bools, MAIN responded trials (every gamma)
main_correct_gamma1 = []        # ...gamma-1 main trials only: the > 70% gate (accuracy_aos) and the
                                # sub-chance stop (2026-12-23, B1/B3: harder gammas don't make
                                # Stage 4 harder to leave). Same list as above while two-sided is off.
warmup = staircase.WarmupGate(VAR_WARMUP_TRIAL_MIN, VAR_WARMUP_TRIAL_MAX, VAR_WARMUP_EXIT_ACCURACY,
                              VAR_WARMUP_EXIT_MAX_BIAS)
fresh_trial_count = 0           # non-repeat trial draws so far this session

# Hu debiaser, seeded with this subject's responded trials from earlier Stage 3-4 sessions.
debiaser = debiasing.HuDebiaser(history=state.get('hu_debias_history'))
my_bpod.register_value('HU_HISTORY_SEEDED', debiaser.seeded_trials)   # carried over from Stage 3/4
choice_trials = []              # every responded trial, for the click-weight regression
n_aborts_dir_known = 0          # cue/jitter/pre_dot aborts whose turn direction is known...
n_aborts_correct_dir = 0        # ...and of them, toward the correct side (abort-limit raise rule)
# The next main trial's gamma, drawn BEFORE its clicks are built (they're built during this trial's
# ITI, from the side alone -- trap D1): a fresh main trial uses it whether or not its audio was
# prepared, so the draw never depends on the outcome. None = draw at the trial.
planned_main_gamma = None
main_correct_by_gamma = {}      # gamma -> [bools], main responded trials (session-end accuracy per gamma)
main_attempts_by_gamma = {}     # gamma -> main attempts      } Part C of the 2026-12-23 spec:
main_premature_by_gamma = {}    # gamma -> premature of them  } per-gamma premature rate and
main_rt_by_gamma = {}           # gamma -> [s], response times } median RT (correct + error)
hold_trials_at_final = 0        # attempts whose hold scale was already at the 0.55s ceiling...
clean_holds_at_final = 0        # ...and of them, held without a break (the two-sided switch-on rule)


warmup_exit_logged = False


def _log_warmup_exit():
    """ Registered once, on the first main trial: how and when the warm-up ended. """
    global warmup_exit_logged
    warmup_exit_logged = True
    runner.register('WARMUP_EXIT_REASON', warmup.exit_reason)
    runner.register('WARMUP_TRIALS', warmup.n_drawn)
    print("Warm-up ended ({0}) after {1} trials".format(warmup.exit_reason, warmup.n_drawn), flush=True)

session_end_reason = None
trial = 0


def _register_clicks_played(stop_t, audio_start_t, trial_clicks, cap_s=VAR_STIM_DURATION_S):
    """ As Stage 3's (copied 2026-12-18). CLICK_STOP_S: the HiFi STOP's state start minus the
    click train's time zero (the audio start + CLICK_START_OFFSET_S), both host times, capped at the
    0.5s cue (the train's own end: no click plays after it); N_CLICKS_PLAYED: clicks before it.
    stop_t None = the train ended by itself. """
    click_stop_s = (float('inf') if stop_t is None
                    else stop_t - (audio_start_t + click_train.CLICK_START_OFFSET_S))
    if cap_s is not None:
        click_stop_s = min(click_stop_s, cap_s)
    runner.register('CLICK_STOP_S', round(click_stop_s, 4))
    runner.register('N_CLICKS_PLAYED', int(sum(1 for t in list(trial_clicks['left_times'])
                                               + list(trial_clicks['right_times']) if t < click_stop_s)))
    return click_stop_s


def _note_abort_direction(events, state_start, side):
    """ A premature turn that crossed an in-trial abort threshold: was it toward the correct side?
    (the rewarded turn: the negative crossing for R clicks, positive for L -- as rewarded_event).
    Feeds the abort-limit raise rule (staircase.next_cue_abort_threshold, 2026-12-22). Registers
    ABORT_DIRECTION_CORRECT; nothing if the entry wasn't an abort event (e.g. PC_NotStill).
    Returns True / False, or None when the direction isn't known. """
    global n_aborts_dir_known, n_aborts_correct_dir
    ev = triggering_event(events, state_start, [wheel_abort_event_neg, wheel_abort_event_pos])
    if ev is None:
        return None
    correct = ev == (wheel_abort_event_neg if side == 'R' else wheel_abort_event_pos)
    n_aborts_dir_known += 1
    n_aborts_correct_dir += int(correct)
    runner.register('ABORT_DIRECTION_CORRECT', bool(correct))
    return bool(correct)


def _staircase_premature(direction_correct):
    """ The response staircase on a premature trial (2026-12-22, per instruction: "the response
    threshold should rise even in cases where aborts happen deliberately"): an early turn toward the
    correct side counts as a response (the trial still aborts and costs 7s); one toward the wrong
    side breaks the run of 20; a movement of unknown direction (the PC stillness check just before
    the dot) neither counts nor breaks it. Registers STAIRCASE_COUNT = response / break / skip. """
    if direction_correct is None:
        runner.register('STAIRCASE_COUNT', 'skip')
        return
    threshold_obj.record_outcome(success=bool(direction_correct))
    runner.register('STAIRCASE_COUNT', 'response' if direction_correct else 'break')


def _draw_honest_clicks(side, gamma):
    """ gamma 1: draw_trial_clicks_with_cue('AOS', ...) exactly as before (>= 1 click on its side).
    gamma < 1 (two-sided, 2026-12-22): redrawn until the correct side has at least
    staircase.STAGE4_HONEST_MARGIN more clicks than the other inside the cue (honest trains, as
    planned for Stage 5). Returns (trial_clicks, stim_seed, stim_resamples, gamma, n_redraws). """
    level = click_train.LEVEL_BY_GAMMA[gamma]
    for n_redraws in range(1000):
        clicks, seed, resamples = click_train.draw_trial_clicks_with_cue(
            level, side, VAR_STIM_DURATION_S)
        if gamma >= 1.0:
            return clicks, seed, resamples, gamma, 0
        n_l = sum(1 for t in clicks['left_times'] if t < VAR_STIM_DURATION_S)
        n_r = sum(1 for t in clicks['right_times'] if t < VAR_STIM_DURATION_S)
        if ((n_r - n_l) if side == 'R' else (n_l - n_r)) >= staircase.STAGE4_HONEST_MARGIN:
            return clicks, seed, resamples, gamma, n_redraws
    raise RuntimeError('no honest gamma-{0} train after 1000 draws'.format(gamma))


def _make_trial_audio(side, gamma=1.0):
    """ This stage's click train for `side` at `gamma`: ((trial_clicks, stim_seed, stim_resamples,
    gamma, n_redraws), stereo waveform). Depends only on the side and the gamma (fixed durations,
    per-session level), so the next trial's can be built for both sides before its side is drawn,
    once its gamma is fixed. """
    clicks = _draw_honest_clicks(side, gamma)
    # Warmup attenuation is a multiplier ON TOP of the calibrated base amplitude (dB below the
    # calibrated target), not a substitute for it.
    attenuation_mult = (10 ** (-VAR_CLICK_ATTENUATION_DB / 20.0)
                         if _click_attenuation_remaining > 0 else 1.0)
    left_wave, right_wave = click_train.build_waveform(
        clicks[0], hifi.sampling_rate,
        amplitude_scale_left=VAR_LEFT_AMPLITUDE_SCALE * attenuation_mult,
        amplitude_scale_right=VAR_RIGHT_AMPLITUDE_SCALE * attenuation_mult,
        stim_duration_s=VAR_STIM_DURATION_S, **CLICK_FREQ_KWARGS)
    return clicks, np.array([left_wave, right_wave])


next_audio = next_trial_audio.NextTrialAudio(hifi)

while True:
    now = host_clock.now()
    if now - session_start_time >= VAR_SESSION_CAP_S:
        session_end_reason = 'cap_45min'
        break
    if now - last_initiation_time >= VAR_NO_INIT_TIMEOUT_S:
        session_end_reason = 'no_initiation_5min'
        break
    if consecutive_aborts >= VAR_CONSECUTIVE_ABORT_LIMIT:
        session_end_reason = 'consecutive_aborts'
        break
    if now - last_choice_time >= VAR_NO_CHOICE_TIMEOUT_S:
        session_end_reason = 'no_choice_5min'
        break
    if len(main_correct_gamma1) >= VAR_SUBCHANCE_BLOCK_SIZE * VAR_SUBCHANCE_BLOCKS:
        recent = main_correct_gamma1[-(VAR_SUBCHANCE_BLOCK_SIZE * VAR_SUBCHANCE_BLOCKS):]
        blocks = [recent[i:i + VAR_SUBCHANCE_BLOCK_SIZE]
                  for i in range(0, len(recent), VAR_SUBCHANCE_BLOCK_SIZE)]
        if all((sum(b) / float(len(b))) < 0.5 for b in blocks):
            session_end_reason = 'subchance_accuracy'
            break
    if trial >= VAR_MAX_TRIALS:
        session_end_reason = 'max_trials'
        break

    trial += 1
    try:
        # This trial's response threshold: the staircase may have moved on an earlier trial.
        cur_response_threshold_deg = threshold_obj.current_fraction * VAR_THRESHOLD_FINAL_DEG
        thresholds_this_trial = [-VAR_STEADY_THRESHOLD_DEG, VAR_STEADY_THRESHOLD_DEG,
                                 -cur_response_threshold_deg, cur_response_threshold_deg,
                                 -VAR_CUE_ABORT_THRESHOLD_DEG, VAR_CUE_ABORT_THRESHOLD_DEG]
        if thresholds_this_trial != applied_thresholds:
            # set_thresholds() reads an ack byte, so it runs inside stream.paused() -- between
            # trials, before this trial's hold-to-init wait, never while a machine is running.
            rotary_setup.set_and_enable_thresholds(rotary, thresholds_this_trial,
                                                   stream=runner.stream)
            applied_thresholds = thresholds_this_trial
            # Geometry-aware gain follows the threshold, so the dot still reaches the edge at it.
            dot_gain = rotary_setup.screen_direction_gain(
                (VAR_DOT_EDGE_FRACTION * (screen_width_px / 2.0)) / cur_response_threshold_deg)
            dot.set_deg_to_px_gain(dot_gain)

        # Every trial is a fresh draw since 2026-12-22 (per instruction): an abort no longer
        # re-offers the same side (TRIAL_TYPE='repeat' is gone from Stage 4).
        fresh_trial_count += 1
        trial_type = 'warmup' if warmup.next_is_warmup() else 'main'
        if trial_type == 'main' and warmup.n_drawn and not warmup_exit_logged:
            _log_warmup_exit()
        side = debiaser.next_side(np.random)
        p_right_target = debiaser.last['p_right']
        if trial_type == 'main':
            gamma = (planned_main_gamma if planned_main_gamma is not None
                     else staircase.draw_stage4_gamma(TWO_SIDED_ON, np.random, GAMMA_MIX_STEP))
        else:
            gamma = 1.0   # warm-up: one-sided
        planned_main_gamma = None
        hu_e = (debiaser.last['e_right'], debiaser.last['e_left'])

        if quiescence_unlocked:
            quiescence_scale_this_trial = quiescence_obj.current_s
            quiescence_duration_this_trial = staircase.draw_quiescence_hold(
                quiescence_scale_this_trial, np.random)
        else:
            quiescence_scale_this_trial = None
            quiescence_duration_this_trial = VAR_QUIESCENCE_S

        # additions.txt T1: fresh per-trial seed, not a globally reseeded generator.
        stim_duration_this_trial = VAR_STIM_DURATION_S
        iti_this_trial = VAR_ITI_S
        # Built and uploaded during the previous trial's ITI (hifi_setup.NextTrialAudio, like MATLAB
        # Bpod's HiFiSound2AFC_TrialManager); the first trial, or one after a trial whose outcome
        # the PC never saw, builds it here and uploads it during its own WaitQuiescence (slot 0).
        prepared = next_audio.take(side)
        if prepared is not None and prepared[0][3] != gamma:
            # Built for another gamma (two-sided only: the warm-up's end): rebuild here
            # and upload during WaitQuiescence, like a first trial.
            runner.register('AUDIO_GAMMA_MISMATCH', prepared[0][3])
            prepared = None
        if prepared is not None:
            (trial_clicks, stim_seed, stim_resamples, _g, n_redraws), cue_slot, prep_ms, prep_wait_ms = prepared
            trial_wave = None
            runner.register('AUDIO_PREP_MS', round(prep_ms, 1))
            runner.register('AUDIO_PREP_WAIT_MS', round(prep_wait_ms, 1))
        else:
            (trial_clicks, stim_seed, stim_resamples, _g, n_redraws), trial_wave = _make_trial_audio(side, gamma)
            cue_slot = 0
        if os.environ.get('SOAK_ASSERTS') == '1':
            # Soak only (2026-12-23): the logged gamma is the gamma played -- the train in hand was
            # generated at that gamma's rates, for this trial's side.
            _r_high, _r_low = click_train._rates_for_gamma(gamma, click_train.VAR_TOTAL_RATE_HZ)
            _want = (_r_low, _r_high) if side == 'R' else (_r_high, _r_low)
            assert _g == gamma, ('prepared gamma', _g, gamma)
            assert (abs(trial_clicks['nominal_r_left'] - _want[0]) < 1e-9
                    and abs(trial_clicks['nominal_r_right'] - _want[1]) < 1e-9), (
                'played rates', trial_clicks['nominal_r_left'], trial_clicks['nominal_r_right'], gamma, side)
        runner.register('AUDIO_SOURCE', 'iti' if trial_wave is None else 'quiescence')
        runner.register('GAMMA', gamma if side == 'R' else -gamma)   # signed, + = right (2026-12-23)
        if gamma < 1.0:
            runner.register('N_REDRAWS', n_redraws)

        runner.register('TRIAL_TYPE', trial_type)
        runner.register('TRIAL_SIDE', side)
        if True:   # every trial is a fresh draw (no repeats since 2026-12-22)
            runner.register('P_RIGHT_TARGET', round(debiaser.last['p_right'], 4))
            runner.register('P_RIGHT_DRAW', round(debiaser.last['prob_right'], 4))
            runner.register('E_RIGHT', round(debiaser.last['e_right'], 4))
            runner.register('E_LEFT', round(debiaser.last['e_left'], 4))
            runner.register('F_RIGHT_EMPIRICAL', round(debiaser.last['f_right'], 4))
        runner.register('CLICK_TIMES_L', ','.join(
            '{0:.4f}'.format(t) for t in trial_clicks['left_times']))
        runner.register('CLICK_TIMES_R', ','.join(
            '{0:.4f}'.format(t) for t in trial_clicks['right_times']))
        runner.register('N_CLICKS_L', trial_clicks['n_left'])
        runner.register('N_CLICKS_R', trial_clicks['n_right'])
        # Clicks inside the 0.5s cue window (the whole train in Stage 4; logged as in Stage 3)
        n_cue_l = int(sum(1 for t in trial_clicks['left_times'] if t < VAR_STIM_DURATION_S))
        n_cue_r = int(sum(1 for t in trial_clicks['right_times'] if t < VAR_STIM_DURATION_S))
        runner.register('N_CLICKS_CUE_L', n_cue_l)
        runner.register('N_CLICKS_CUE_R', n_cue_r)
        runner.register('STIM_SEED', stim_seed)
        if stim_resamples:
            runner.register('STIM_RESAMPLES', stim_resamples)
        runner.register('CUE_ABORT_THRESHOLD_DEG', VAR_CUE_ABORT_THRESHOLD_DEG)
        runner.register('RESPONSE_THRESHOLD_DEG', round(cur_response_threshold_deg, 3))
        runner.register('QUIESCENCE_DUR_S', quiescence_duration_this_trial)
        if quiescence_scale_this_trial is not None:
            runner.register('QUIESCENCE_SCALE_S', quiescence_scale_this_trial)
        runner.register('STIM_DURATION_S', stim_duration_this_trial)
        runner.register('ITI_S', iti_this_trial)
        runner.register('CLICK_LEVEL_ATTENUATED', _click_attenuation_remaining > 0)

        print("Trial {0} ({1}): side={2}, gamma={5:g}, n_L={3}, n_R={4}".format(
            trial, trial_type, side, trial_clicks['n_left'], trial_clicks['n_right'], gamma), flush=True)

        abort_timeout_this_trial = VAR_INCORRECT_ITI_S
        abort_iti_after_flash_s = abort_timeout_this_trial - VAR_ABORT_FLASH_S   # flash + this = 7s
        # J1 is a native, abort-guarded state at the END of cue_sma (DotOnsetDelay), so the wheel
        # must stay within the cue-abort tolerance right up to the moment the dot appears -- the
        # dot itself appears the instant `sma`'s first state (WheelDotPeriod) is entered, signalled
        # by SoftCode, not by a host timer. (It used to appear at a host-timed `send_epoch + J1`,
        # while WheelDotPeriod -- already listening for the choice -- started whenever the upload
        # and RUN happened to finish.)
        dot_onset_jitter_s = random.uniform(VAR_DOT_ONSET_JITTER_MIN_S, VAR_DOT_ONSET_JITTER_MAX_S)
        runner.register('DOT_ONSET_JITTER_S', dot_onset_jitter_s)   # every trial, aborted ones too
        # DotOnsetDelay's timer is the drawn jitter minus the paint lag, so cue end -> dot on screen
        # is the drawn jitter (as Stage 3).
        dot_onset_delay_timer_s = max(0.0, dot_onset_jitter_s - VAR_DOT_PAINT_LAG_S)
        disappear_delay_s = random.uniform(VAR_DOT_DISAPPEAR_MIN_S, VAR_DOT_DISAPPEAR_MAX_S)
        error_flash_delay_s = random.uniform(VAR_ERROR_FLASH_DELAY_MIN_S, VAR_ERROR_FLASH_DELAY_MAX_S)

        cue_sma = StateMachine(my_bpod)

        # The hold-to-init wait runs INSIDE this machine (licks logged, Stop/Kill handled): the PC
        # injects SoftCode1 once the wheel has been still for the hold window (and starts the
        # audio right then) -- see _shared/trial_render.py.
        cue_sma.add_state(
            state_name='WaitQuiescence',
            state_timer=VAR_WAIT_QUIESCENCE_MAX_S,
            state_change_conditions={PC_EVENT_QUIESCENCE_MET: 'CuePeriod', Bpod.Events.Tup: 'exit'},
            output_actions=[])

        cue_sma.add_state(
            state_name='CuePeriod',
            state_timer=click_train.CLICK_START_OFFSET_S + stim_duration_this_trial,
            state_change_conditions={
                wheel_abort_event_neg: 'WheelAbort',
                wheel_abort_event_pos: 'WheelAbort',
                Bpod.Events.Tup: 'DotOnsetDelay',
            },
            output_actions=[])

        cue_sma.add_state(
            state_name='DotOnsetDelay',
            state_timer=dot_onset_delay_timer_s,
            state_change_conditions={
                wheel_abort_event_neg: 'WheelAbort',
                wheel_abort_event_pos: 'WheelAbort',
                Bpod.Events.Tup: 'CueComplete',
            },
            output_actions=[])

        cue_sma.add_state(
            state_name='WheelAbort',
            state_timer=0,
            state_change_conditions={Bpod.Events.Tup: 'AbortPunish'},
            output_actions=[(hifi_channel, hifi_stop_msg_id)])

        # SoftCode on entry so the screen flash lands in near-lockstep with the native LED pulse --
        # a hardware signal, instead of the render loop's own threshold comparison.
        cue_sma.add_state(
            state_name='AbortPunish',
            state_timer=VAR_ABORT_FLASH_S,
            state_change_conditions={Bpod.Events.Tup: 'AbortITI'},
            output_actions=ABORT_PUNISH_OUTPUTS)

        cue_sma.add_state(
            state_name='AbortITI',
            state_timer=abort_iti_after_flash_s,
            state_change_conditions={Bpod.Events.Tup: 'exit'},
            output_actions=[])

        cue_sma.add_state(
            state_name='CueComplete',
            state_timer=0,
            state_change_conditions={Bpod.Events.Tup: 'exit'},
            output_actions=[(hifi_channel, hifi_stop_msg_id)])

        # Confirmed on real hardware: the correct response is turning the wheel OPPOSITE to the
        # click side, not toward it -- left_event/right_event's own left/right naming is purely a
        # raw-rotary-sign convention (see applied_thresholds above), not guaranteed to match
        # physical turn direction one-to-one, and on this rig it's inverted relative to the
        # click side. If this rig's wiring/mounting ever changes, re-confirm this mapping on
        # hardware again rather than assuming it still holds.
        rewarded_event = left_event if side == 'R' else right_event
        unrewarded_event = right_event if rewarded_event == left_event else left_event

        # Built now (everything it needs is already known) so it can be uploaded and run the moment
        # cue_sma ends, from the same thread -- see _run_cue_then_choice() below.
        sma = StateMachine(my_bpod)

        # The choice window opens only once the PC confirms the dot is painted (same handshake as
        # Stage 1/2). As Stage 3 (ported 2026-12-18): the PC first checks the wheel was still over
        # the last 100ms (PC_NotStill if not), and a turn before the dot -- the 10deg abort or the
        # response threshold crossed in DotOn -- ends the trial as MovedBeforeDot, a premature
        # trial that costs the same as an abort. No early-turn guard: the dot is the go cue.
        sma.add_state(
            state_name='DotOn',
            state_timer=VAR_DOT_HANDSHAKE_TIMEOUT_S,
            state_change_conditions={
                PC_EVENT_DOT_SHOWN: 'WheelDotPeriod',
                PC_EVENT_NOT_STILL: 'MovedBeforeDot',   # the PC's stillness check failed
                rewarded_event: 'MovedBeforeDot',
                unrewarded_event: 'MovedBeforeDot',
                wheel_abort_event_neg: 'MovedBeforeDot',
                wheel_abort_event_pos: 'MovedBeforeDot',
                Bpod.Events.Tup: 'DotTimeout',
            },
            output_actions=[('SoftCode', SOFTCODE_DOT_ON)])

        sma.add_state(
            state_name='MovedBeforeDot',
            state_timer=0,
            state_change_conditions={Bpod.Events.Tup: 'PrematurePunish'},
            output_actions=[])

        sma.add_state(
            state_name='PrematurePunish',
            state_timer=VAR_ABORT_FLASH_S,
            state_change_conditions={Bpod.Events.Tup: 'PrematureITI'},
            output_actions=ABORT_PUNISH_OUTPUTS)

        sma.add_state(
            state_name='PrematureITI',
            state_timer=abort_iti_after_flash_s,
            state_change_conditions={Bpod.Events.Tup: 'exit'},
            output_actions=[])

        sma.add_state(
            state_name='DotTimeout',
            state_timer=0,
            state_change_conditions={Bpod.Events.Tup: 'ITI'},
            output_actions=[])

        sma.add_state(
            state_name='WheelDotPeriod',
            state_timer=VAR_RESPONSE_TIMEOUT_S,
            state_change_conditions={
                rewarded_event: 'Reward',
                unrewarded_event: 'ErrorConsumption',
                Bpod.Events.Tup: 'NoResponse',
            },
            output_actions=[(rotary_channel, reset_positions_trigger_id)])

        sma.add_state(
            state_name='Reward',
            state_timer=VAR_REWARD_DURATION,
            state_change_conditions={Bpod.Events.Tup: 'Consumption'},
            output_actions=[(Bpod.OutputChannels.Valve, 1), ('SoftCode', SOFTCODE_CROSSED)])

        sma.add_state(
            state_name='Consumption',
            state_timer=VAR_CONSUMPTION_WINDOW_S,
            state_change_conditions={LICK_IN: 'ITI', Bpod.Events.Tup: 'ITI'},
            output_actions=[])

        sma.add_state(
            state_name='ErrorConsumption',
            state_timer=error_flash_delay_s,
            state_change_conditions={Bpod.Events.Tup: 'ErrorPunish'},
            output_actions=[('SoftCode', SOFTCODE_CROSSED)])

        sma.add_state(
            state_name='ErrorPunish',
            state_timer=PUNISH_STATE_S,
            state_change_conditions={Bpod.Events.Tup: 'IncorrectITI'},
            output_actions=PUNISH_OUTPUTS)

        sma.add_state(
            state_name='IncorrectITI',
            state_timer=VAR_INCORRECT_ITI_S,
            state_change_conditions={Bpod.Events.Tup: 'exit'},
            output_actions=[])

        sma.add_state(
            state_name='NoResponse',
            state_timer=0,
            # as costly as an error since 2026-12-18 (per instruction): 'ITI' (1.5s) before
            state_change_conditions={Bpod.Events.Tup: 'IncorrectITI'},
            output_actions=[])

        sma.add_state(
            state_name='ITI',
            state_timer=iti_this_trial,
            state_change_conditions={Bpod.Events.Tup: 'exit'},
            output_actions=[])

        runner.upload(cue_sma)
        camera.show_snippet(VAR_CAMERA_SNIPPET_S)
        camera.pump()

        # cue_sma and then (unless it aborted) `sma` run back-to-back on ONE background thread, so
        # there's no unwatched gap between the cue ending and the choice period starting. cue_sma's
        # own rows are registered from that thread, right after it returns and before `sma` runs,
        # so they land in the CSV between the two machines' rows, as always.
        cue_result = {}
        decision_result = {}
        cue_done = threading.Event()
        choice_started = threading.Event()
        decision_done = threading.Event()
        cue_audio = {}
        click_stop_s = None   # for the live click raster

        def _start_cue_audio():
            # Called by the render loop the moment quiescence is met and the cue machine has been
            # told to enter CuePeriod -- the audio starts within milliseconds of CuePeriod.
            if 'error' in audio_upload:   # never play the previous trial's waveform
                return
            hifi.play(cue_slot)
            cue_audio['t'] = host_clock.now() - log_python_t0

        def _run_cue_then_choice():
            try:
                cue_result['ran'] = runner.run_trial_state_machine(cue_sma, expect_marker=False)
                cue_result['anchor_t'] = runner.last_run_t
                cue_result['return_t'] = runner.last_return_t
                proceed = False
                if cue_result['ran']:
                    trial_obj = my_bpod.session.current_trial
                    cue_result['visited'] = trial_obj.states_durations
                    cue_result['events'] = trial_obj.get_all_timestamps_by_event()
                    runner.register('SM_SEND_TIME', cue_result['anchor_t'])
                    if 't' in cue_audio:
                        runner.register('CUE_ONSET_TIME',
                                        cue_audio['t'] + click_train.CLICK_START_OFFSET_S)
                    cue_result['lick_times_abs'], _cue_lick_times_out = \
                        runner.register_port_events('CUE_LICK', cue_result['events'],
                                                    cue_result['anchor_t'])
                    proceed = was_visited(cue_result['visited'], 'CueComplete')
                if proceed:
                    runner.begin_trial()   # fresh signal window for the choice machine
                    choice_started.set()
                cue_done.set()
                if proceed:
                    decision_result['ran'] = runner.run_trial_state_machine(
                        sma, arm_rotary=True, marker_state='WheelDotPeriod')
            except SystemExit:
                decision_result['killed'] = True
            except Exception:
                decision_result['error'] = traceback.format_exc()
            finally:
                cue_done.set()
                decision_done.set()

        decision_thread = threading.Thread(target=_run_cue_then_choice, daemon=True)
        prev_return_t = runner.last_return_t
        runner.begin_trial()   # main thread, BEFORE the Bpod thread -- see its docstring
        runner.start_quiescence(quiescence_duration_this_trial, VAR_STEADY_THRESHOLD_DEG)
        decision_thread.start()

        # The click train uploads while the cue machine sits in WaitQuiescence (licks, wheel and
        # Stop/Kill all logged), not in a gap between machines; quiescence can't be declared met,
        # so the audio can't start, until the upload is done. The HiFi has its own USB port.
        audio_uploaded = threading.Event()
        audio_upload = {}

        def _upload_trial_audio():
            t_up = host_clock.now()
            try:
                hifi.load(0, trial_wave)
                hifi.push()
            except Exception:
                audio_upload['error'] = traceback.format_exc()
            finally:
                audio_upload['ms'] = (host_clock.now() - t_up) * 1e3
                audio_uploaded.set()

        if trial_wave is None:
            audio_uploaded.set()   # uploaded during the previous trial's ITI
        else:
            threading.Thread(target=_upload_trial_audio, daemon=True).start()
        # The next main trial's gamma is drawn now, before its clicks are built (trap D1). Built for
        # gamma 1 while the warm-up is still running; a mismatch only costs an upload in WaitQuiescence.
        planned_main_gamma = staircase.draw_stage4_gamma(TWO_SIDED_ON, np.random, GAMMA_MIX_STEP)
        _build_gamma = planned_main_gamma if warmup.exit_reason is not None else 1.0
        next_audio.prepare_after_outcome(
            lambda s, g=_build_gamma: _make_trial_audio(s, g),
            # An abort (AbortPunish / PrematurePunish) is marked by SOFTCODE_ABORT_FLASH, which
            # outcome_reached() doesn't know about.
            lambda: (outcome_reached(runner, choice_started, SOFTCODE_DOT_ON, SOFTCODE_CROSSED,
                                     SOFTCODE_PUNISH, VAR_RESPONSE_TIMEOUT_S)
                     or runner.softcode_seen(SOFTCODE_ABORT_FLASH) is not None),
            decision_done)

        render = run_trial_render_loop(
            runner, dot, camera, decision_done, cur_response_threshold_deg, disappear_delay_s,
            render_interval, SOFTCODE_DOT_ON, (SOFTCODE_CROSSED,),
            quiescence=(quiescence_duration_this_trial, VAR_STEADY_THRESHOLD_DEG),
            # aborts only; errors don't flash. None = no flash
            punish_softcode=SOFTCODE_ABORT_FLASH if ABORT_FLASH_ON else None,
            punish_flash_s=VAR_ABORT_FLASH_S,
            on_quiescence_met=_start_cue_audio, dot_phase_event=choice_started,
            quiescence_gate=audio_uploaded,
            still_check_deg=VAR_PRE_DOT_STILL_DEG, still_check_window_s=VAR_PRE_DOT_STILL_WINDOW_S)
        n_breaks = runner.quiescence_breaks
        last_initiation_time = host_clock.now()
        if quiescence_unlocked:
            # hold fidelity at the final hold (the two-sided switch-on rule): this attempt's hold was
            # drawn at the ceiling scale; clean = no break. Counted exactly like the staircase's own
            # success/failure on the next line.
            if (quiescence_scale_this_trial is not None
                    and quiescence_scale_this_trial >= staircase.STAGE4_QUIESCENCE_CEILING_S - 1e-9):
                hold_trials_at_final += 1
                clean_holds_at_final += int(n_breaks == 0)
            quiescence_obj.record_outcome(success=(n_breaks == 0))

        decision_thread.join(timeout=3.0)
        if decision_thread.is_alive():
            print("WARNING: trial Bpod thread did not stop within 3s -- continuing anyway.",
                  flush=True)

        dot.clear()
        dot.pump()
        camera.pump()

        if decision_result.get('killed'):
            print("Bpod Kill received -- ending session.", flush=True)
            _cleanup_and_export()
            sys.exit(0)

        audio_uploaded.wait(5.0)   # set long before this unless the machine ended early
        if 'ms' in audio_upload:
            runner.register('AUDIO_UPLOAD_MS', round(audio_upload['ms'], 1))
        if audio_upload.get('error') and not decision_result.get('error'):
            decision_result['error'] = 'HiFi upload failed:\n' + audio_upload['error']

        if decision_result.get('error'):
            # Reported as what it is -- it used to fall through to the "Stop/Kill" message below.
            print("Trial {0} CRASHED in the Bpod thread -- ending session:\n{1}".format(
                trial, decision_result['error']), flush=True)
            runner.register('SESSION_ERROR', decision_result['error'].strip().splitlines()[-1])
            session_end_reason = 'error'
            break

        if not cue_result.get('ran', False) or 'visited' not in cue_result:
            print("Bpod stopped running trials (Stop/Kill) -- ending session early after trial "
                  "{0}.".format(trial), flush=True)
            break
        if prev_return_t is not None:
            runner.register('INTER_TRIAL_GAP_MS', (cue_result['anchor_t'] - prev_return_t) * 1e3)

        cue_send_t = cue_result['anchor_t']
        cue_visited = cue_result['visited']
        aborted = was_visited(cue_visited, 'WheelAbort')
        cue_lick_times_abs = cue_result['lick_times_abs']

        total_attempts += 1
        if trial_type == 'main':
            main_attempts += 1
            main_attempts_by_gamma[gamma] = main_attempts_by_gamma.get(gamma, 0) + 1

        if aborted:
            total_aborts += 1
            total_premature += 1
            if trial_type == 'main':
                main_premature += 1
                main_premature_by_gamma[gamma] = main_premature_by_gamma.get(gamma, 0) + 1
            consecutive_aborts += 1
            abort_time_abs = cue_send_t + cue_visited['WheelAbort'][-1][0]
            abort_epoch = 'jitter' if was_visited(cue_visited, 'DotOnsetDelay') else 'cue'
            runner.register('ABORT', abort_time_abs)
            if 't' in cue_audio:   # the abort's HiFi STOP ended the click train
                click_stop_s = _register_clicks_played(abort_time_abs, cue_audio['t'], trial_clicks)
            runner.register('ABORT_EPOCH', abort_epoch)
            runner.register('ABORT_ITI_S', abort_timeout_this_trial)
            runner.register('PREMATURE_TYPE', abort_epoch)
            # 'INCLUDED' means: did this trial produce a genuine L/R response (Reward or
            # ErrorConsumption)? False here (and for NoResponse) -- analysis applies its own
            # filters downstream, this is not a second, redundant filter.
            runner.register('INCLUDED', False)
            register_trial_timing(runner, render, quiescence_duration_this_trial, n_breaks, None,
                                  cue_visited, cue_send_t, response_state='WheelDotPeriod')

            _staircase_premature(_note_abort_direction(cue_result.get('events', {}),
                                                       cue_visited['WheelAbort'][-1][0], side))

            print("Trial {0}: Abort ({1} epoch) -- next trial draws a fresh side.".format(
                trial, abort_epoch), flush=True)

            bench_plots.add_trial(side, 0.0, cur_response_threshold_deg, 'Abort',
                                   lick_times_abs=cue_lick_times_abs, trial_type=trial_type,
                                   p_right_target=p_right_target, e_right=hu_e[0], e_left=hu_e[1], iti_s=iti_this_trial,
                                   stim_duration_s=stim_duration_this_trial,
                                   quiescence_s=quiescence_scale_this_trial,
                                   click_times_l=trial_clicks['left_times'],
                                   click_times_r=trial_clicks['right_times'],
                                   click_stop_s=click_stop_s, gamma=gamma)
            continue

        if not decision_result.get('ran', False):
            print("Bpod stopped running trials (Stop/Kill) -- ending session early after trial "
                  "{0}.".format(trial), flush=True)
            break

        # Host anchor for every choice-period Bpod-relative time below: captured right before RUN
        # (see TrialRunner.run_trial_state_machine()).
        send_t = runner.last_run_t
        runner.register('SM_RUN_TIME', send_t)
        runner.register('CUE_TO_CHOICE_GAP_MS', (send_t - cue_result['return_t']) * 1e3)
        register_trial_timing(runner, render, quiescence_duration_this_trial, n_breaks, None,
                              my_bpod.session.current_trial.states_durations, send_t,
                              response_state='WheelDotPeriod')

        visited = my_bpod.session.current_trial.states_durations
        choice_events = my_bpod.session.current_trial.get_all_timestamps_by_event()
        # Realised jitter: dot onset (WheelDotPeriod start) - DotOnsetDelay start, host clock.
        if was_visited(visited, 'WheelDotPeriod') and was_visited(cue_visited, 'DotOnsetDelay'):
            runner.register('DOT_ONSET_JITTER_ACTUAL_S', round(
                (send_t + visited['WheelDotPeriod'][-1][0])
                - (cue_send_t + cue_visited['DotOnsetDelay'][-1][0]), 4))

        if was_visited(visited, 'Reward'):
            outcome_state, outcome, rewarded = 'Reward', 'Reward', True
        elif was_visited(visited, 'ErrorConsumption'):
            outcome_state, outcome, rewarded = 'ErrorConsumption', 'NoReward', False
        elif was_visited(visited, 'NoResponse'):
            outcome_state, outcome, rewarded = 'NoResponse', 'NoResponse', False
        elif was_visited(visited, 'MovedBeforeDot'):
            outcome_state, outcome, rewarded = 'MovedBeforeDot', 'Abort', False
        elif was_visited(visited, 'DotTimeout'):
            outcome_state, outcome, rewarded = 'DotTimeout', 'Abort', False
        else:
            outcome_state, outcome, rewarded = 'Unknown', 'Unknown', False
        if render['pre_dot_movement_deg'] is not None:   # the stillness check ran (DotOn reached)
            runner.register('PRE_DOT_MOVEMENT_DEG', round(render['pre_dot_movement_deg'], 2))
        # Premature trials in the choice machine (as Stage 3): same cost as an abort (7s, the same
        # side re-offered, counted toward consecutive aborts); not choices, so not in the debiaser,
        # the regression or accuracy.
        premature_type = {'MovedBeforeDot': 'pre_dot'}.get(outcome_state)
        if premature_type is not None:
            total_premature += 1
            if trial_type == 'main':
                main_premature += 1
                main_premature_by_gamma[gamma] = main_premature_by_gamma.get(gamma, 0) + 1
            consecutive_aborts += 1
            # direction known only when an abort event (not PC_NotStill) entered MovedBeforeDot
            _staircase_premature(_note_abort_direction(choice_events, visited['MovedBeforeDot'][-1][0], side))
            runner.register('PREMATURE_TYPE', premature_type)
        else:
            consecutive_aborts = 0
        if outcome in ('Reward', 'NoReward'):   # a real L/R choice; timeouts/aborts don't count
            last_choice_time = host_clock.now()

        # Response staircase: "success" = cleared the threshold at all (a genuine response, correct
        # or incorrect) -- same convention as Stage 2 and the former Stage 5, not gated on
        # correctness. Timeouts and DotTimeout only break the run (step_down=False). Premature
        # trials are handled by _staircase_premature() (above, and for cue aborts before they
        # `continue`): a deliberate early turn toward the correct side counts as a response.
        if premature_type is None:
            threshold_obj.record_outcome(success=outcome_state in ('Reward', 'ErrorConsumption'))
            runner.register('STAIRCASE_COUNT', 'response' if outcome_state in ('Reward', 'ErrorConsumption')
                            else 'break')

        if outcome_state == 'Reward':
            response = side
            session_reward_count += 1
        elif outcome_state == 'ErrorConsumption':
            response = 'L' if side == 'R' else 'R'
        else:
            response = None
        correct = rewarded if outcome_state in ('Reward', 'ErrorConsumption') else None

        # The debiaser (D6, 2026-12-18, as Stage 3): responses, and a response timeout as an error
        # on its side; never an abort, a premature turn or DotTimeout. Stage 4 has no correction
        # trials, and no repeats after an abort (since 2026-12-22).
        hu_entry = stage3_scaffold.debiaser_entry(trial_type, outcome_state, side, correct)
        if hu_entry is not None:
            debiaser.record(*hu_entry)
        if correct is not None:
            choice_trials.append({'choice': response, 'stim': side, 'rewarded': bool(correct),
                                  'fit': trial_type == 'main',
                                  'click_diff': n_cue_r - n_cue_l})   # B4, 2026-12-23

        # accuracy_aos (session end) is conditional on a genuine L/R response -- a NoResponse
        # trial contributes to neither the numerator nor denominator here (it's already a
        # separately-tracked engagement signal via VAR_NO_INIT_TIMEOUT_S/consecutive_aborts, not
        # folded into "accuracy," matching the same "correct is not None" gate INCLUDED uses).
        if trial_type == 'warmup' and correct is not None:
            warmup.record(side, correct)
        if trial_type == 'main' and correct is not None:
            session_trial_count += 1
            main_trial_correct.append(bool(correct))
            main_correct_by_gamma.setdefault(gamma, []).append(bool(correct))
            if gamma >= 1.0:
                main_correct_gamma1.append(bool(correct))

        # When the click train stopped (the 0.5s cue's end; CueComplete's STOP), and how many
        # clicks the animal heard.
        if 't' in cue_audio:
            click_stop_s = _register_clicks_played(None, cue_audio['t'], trial_clicks)

        consumption_state_name = {'Reward': 'Consumption',
                                   'ErrorConsumption': 'ErrorConsumption'}.get(outcome_state)
        consumption_licked = None
        if consumption_state_name is not None:
            c_start, c_end = visited[consumption_state_name][-1]
            consumption_licked = any(c_start <= t <= c_end for t in choice_events.get(LICK_IN, []))

        # 'INCLUDED' means: did this trial produce a genuine L/R response (Reward or
        # ErrorConsumption)? False for NoResponse/Abort -- analysis applies its own filters
        # downstream, this is not a second, redundant filter.
        runner.register('INCLUDED', response is not None)
        runner.register('CONSUMPTION_LICKED', consumption_licked)

        # DOT_ONSET_TIME (WheelDotPeriod's start = the dot confirmed on screen) is registered by
        # register_trial_timing() above. LED_ON_TIME is no longer registered: the LED stopped being
        # a go cue (punishment signal only).

        if outcome_state in ('Reward', 'ErrorConsumption'):
            threshold_crossing_t = send_t + visited[outcome_state][-1][0]
            dot_disappear_t = threshold_crossing_t + disappear_delay_s
            runner.register('THRESHOLD_CROSSING_TIME', threshold_crossing_t)
            runner.register('DOT_DISAPPEAR_JITTER_S', disappear_delay_s)
            if outcome_state == 'ErrorConsumption':
                runner.register('ERROR_FLASH_DELAY_S', error_flash_delay_s)
            runner.register('DOT_DISAPPEAR_TIME', dot_disappear_t)
            runner.register('CORRECT', rewarded)
        elif outcome_state == 'NoResponse':
            runner.register('TIMED_OUT', send_t + visited['NoResponse'][-1][0])

        print("Trial {0} ({1}): side={2}, {3}{4}".format(
            trial, trial_type, side, outcome, ' -> reward' if rewarded else ''), flush=True)

        choice_lick_times_abs, _choice_lick_times_out = runner.register_port_events(
            'CHOICE_LICK', choice_events, send_t)
        lick_times_abs = sorted(cue_lick_times_abs + choice_lick_times_abs)

        reward_time_abs = None
        if rewarded:
            reward_time_abs = send_t + visited['Reward'][-1][0]

        # WheelDotPeriod is state index 0 of `sma`, so its own trial-relative outcome timestamp IS
        # already "time since go-cue" -- no extra send_t arithmetic needed. click_diff (signed
        # click-count evidence) feeds the psychometric curve; both are None (and simply not fed to
        # the panel) for a NoResponse trial, matching add_trial()'s own gating.
        response_time_s = (visited[outcome_state][-1][0]
                            if outcome_state in ('Reward', 'ErrorConsumption') else None)
        click_diff = (n_cue_r - n_cue_l) if response_time_s is not None else None   # cue window
        if trial_type == 'main' and response_time_s is not None:
            main_rt_by_gamma.setdefault(gamma, []).append(response_time_s)

        # Display only: the turn's rotary sign for the movement raster (a right turn, response 'R',
        # is the negative crossing: rewarded_event for R clicks is left_event).
        turn_sign = None if response is None else (-1 if response == 'R' else 1)
        bench_plots.add_trial(side, cur_response_threshold_deg if response is not None else 0.0,
                               cur_response_threshold_deg, outcome, turn_sign=turn_sign,
                               lick_times_abs=lick_times_abs, reward_time_abs=reward_time_abs,
                               trial_type=trial_type, p_right_target=p_right_target, e_right=hu_e[0], e_left=hu_e[1],
                               response_time_s=response_time_s, click_diff=click_diff,
                               iti_s=iti_this_trial, stim_duration_s=stim_duration_this_trial,
                               quiescence_s=quiescence_scale_this_trial,
                               click_times_l=trial_clicks['left_times'],
                               click_times_r=trial_clicks['right_times'],
                               click_stop_s=click_stop_s, gamma=gamma)

    except Exception as err:
        print("Trial {0} FAILED: {1}".format(trial, err), flush=True)
        traceback.print_exc(file=sys.stdout)
        sys.stdout.flush()
        _cleanup_and_export()
        raise

# SESSION_END_REASON is only registered for the four deliberate, explicitly-detected end
# conditions above (cap/no-init/consecutive-aborts/consecutive-no-responses/subchance/max-trials) -- a Stop/Kill/crash
# mid-trial break leaves session_end_reason as None and registers nothing, same "absence signals
# an abnormal/early end" convention already established by full_protocol_lookback_test.py/Stage 1/2.
if session_end_reason is not None:
    runner.register('SESSION_END_REASON', session_end_reason)
print("Session ending: {0}".format(session_end_reason or 'Stop/Kill/crash (see log above)'),
      flush=True)

# --- session-end bookkeeping: advancement gate + click-attenuation countdown -------------------------

# The gate's accuracy: gamma-1 main trials only (2026-12-23, B1); every main trial while two-sided
# clicks are off.
accuracy_aos = (sum(main_correct_gamma1) / float(len(main_correct_gamma1))
                if main_correct_gamma1 else 0.0)
runner.register('ACC_GAMMA1', round(accuracy_aos, 4) if main_correct_gamma1 else None)
abort_rate = (total_aborts / float(total_attempts)) if total_attempts else 0.0   # wheel aborts only
# Premature = every turn before the dot (cue/jitter wheel aborts + pre_dot), as Stage 3.
# PREMATURE_RATE: all attempts (Stage 3's meaning); PREMATURE_RATE_MAIN: main-trial attempts only
# (no warm-up, no repeats) -- the gate's figure (D3, 2026-12-18).
premature_rate = (total_premature / float(total_attempts)) if total_attempts else 0.0
premature_rate_main = (main_premature / float(main_attempts)) if main_attempts else 0.0
runner.register('PREMATURE_RATE', round(premature_rate, 4))
runner.register('PREMATURE_RATE_MAIN', round(premature_rate_main, 4))
runner.register('MAIN_ATTEMPTS', main_attempts)

# Is the choice driven by the clicks rather than by trial history? (spec A7)
# S = the cue's right-minus-left click count, unit SD (2026-12-23, B4), not the side +-1
click_fit = choice_regression.fit_choice_regression(choice_trials, stim_key='click_diff')
click_criterion_met = bool(click_fit and click_fit['criterion_met'])
if click_fit:
    runner.register('CLICK_WEIGHT', round(click_fit['b_click'], 4))
    runner.register('CLICK_WEIGHT_Z', round(click_fit['z_click'], 3))
    runner.register('PREV_CHOICE_WEIGHT', round(click_fit['b_prev'], 4))
    runner.register('WIN_STAY_WEIGHT', round(click_fit['b_win'], 4))
    runner.register('CLICK_WEIGHT_N', click_fit['n'])
runner.register('CLICK_CRITERION_MET', click_criterion_met)

this_session_gates_met = staircase.stage4_gates_met(
    accuracy_aos, premature_rate_main, session_trial_count, trial_count_gate=VAR_TRIAL_COUNT_ADVANCE,
    click_criterion_met=click_criterion_met,
    response_threshold_fraction=threshold_obj.current_fraction,
    quiescence_s=quiescence_obj.current_s if quiescence_unlocked else None)
# Since 2026-12-22 Stage 4 is only done after a qualifying session WITH two-sided clicks; since
# 2026-12-23 at the uniform gamma mix.
this_session_gates_met = bool(this_session_gates_met and TWO_SIDED_ON
                              and GAMMA_MIX_STEP == staircase.STAGE4_GAMMA_MIX_LAST_STEP)

# Per gamma (Part C, 2026-12-23): main attempts, accuracy (main responded trials), premature rate
# (main attempts), median response time (dot -> crossing, correct and error). Keys _100/_80/_65.
gamma_summary = []
for _g in sorted(main_attempts_by_gamma, reverse=True):
    _k = int(round(_g * 100))
    _n = main_attempts_by_gamma[_g]
    _c = main_correct_by_gamma.get(_g, [])
    _rt = main_rt_by_gamma.get(_g, [])
    _acc = round(sum(_c) / float(len(_c)), 4) if _c else None
    _prem = round(main_premature_by_gamma.get(_g, 0) / float(_n), 4)
    _mrt = round(float(np.median(_rt)), 4) if _rt else None
    runner.register('MAIN_TRIALS_GAMMA_{0}'.format(_k), _n)
    if _acc is not None:
        runner.register('ACCURACY_GAMMA_{0}'.format(_k), _acc)
    runner.register('PREMATURE_RATE_GAMMA_{0}'.format(_k), _prem)
    if _mrt is not None:
        runner.register('MEDIAN_RT_GAMMA_{0}'.format(_k), _mrt)
    gamma_summary.append((_g, _n, _acc, _prem, _mrt))
hold_clean_fraction = (clean_holds_at_final / float(hold_trials_at_final)) if hold_trials_at_final else None
runner.register('HOLD_TRIALS_AT_FINAL', hold_trials_at_final)
if hold_clean_fraction is not None:
    runner.register('HOLD_CLEAN_FRACTION_AT_FINAL', round(hold_clean_fraction, 4))
two_sided_next, two_sided_reason = staircase.next_two_sided(TWO_SIDED_ON, hold_trials_at_final,
                                                            clean_holds_at_final)
runner.register('TWO_SIDED_NEXT', two_sided_next)
runner.register('TWO_SIDED_REASON', two_sided_reason)
state.set('two_sided_clicks_on', two_sided_next)
# The gamma mix's step for the next session (only moves while two-sided clicks are on).
gamma_mix_next, gamma_mix_reason = GAMMA_MIX_STEP, 'two_sided_off'
if TWO_SIDED_ON:
    _c65 = main_correct_by_gamma.get(0.65, [])
    gamma_mix_next, gamma_mix_reason = staircase.next_gamma_mix_step(
        GAMMA_MIX_STEP, session_trial_count, len(_c65), sum(_c65))
    runner.register('GAMMA_MIX_STEP_NEXT', gamma_mix_next)
    runner.register('GAMMA_MIX_STEP_REASON', gamma_mix_reason)
state.set('gamma_mix_step', gamma_mix_next)

# The in-trial abort limit for the next session (2026-12-22): raised when the early turns were
# controlled, i.e. mostly toward the correct side.
cue_abort_next_deg, cue_abort_reason = staircase.next_cue_abort_threshold(
    VAR_CUE_ABORT_THRESHOLD_DEG, n_aborts_correct_dir, n_aborts_dir_known,
    threshold_obj.current_fraction * VAR_THRESHOLD_FINAL_DEG)
runner.register('ABORTS_DIR_KNOWN', n_aborts_dir_known)
runner.register('ABORTS_CORRECT_DIR', n_aborts_correct_dir)
runner.register('CUE_ABORT_THRESHOLD_NEXT_DEG', cue_abort_next_deg)
runner.register('CUE_ABORT_THRESHOLD_REASON', cue_abort_reason)
state.set('in_trial_threshold_deg', cue_abort_next_deg)

history = state.get('stage4_sessions_history')
history.append(this_session_gates_met)
state.set('stage4_sessions_history', history[-3:])
advance_ready = this_session_gates_met   # one qualifying session finishes Stage 4 (since 2026-12-04;
                                         # it was 3 in a row)
runner.register('STAGE4_GATES_MET', this_session_gates_met)
runner.register('STAGE4_ADVANCE_READY', advance_ready)

if _click_attenuation_remaining > 0 and session_trial_count >= VAR_TRIAL_COUNT_ADVANCE:
    state.set('click_attenuation_sessions_remaining', _click_attenuation_remaining - 1)


state.set('threshold_fraction', threshold_obj.current_fraction)
state.set('consecutive_successes', threshold_obj.consecutive_successes)
state.set('consecutive_failures', threshold_obj.consecutive_failures)
if quiescence_unlocked:
    state.set('quiescence_s', quiescence_obj.current_s)
    state.set('quiescence_consecutive_successes', quiescence_obj.consecutive_successes)
    state.set('quiescence_consecutive_failures', quiescence_obj.consecutive_failures)

state.set('hu_debias_history', debiaser.history())
# Abort flash for the next session (same rule as Stage 3, on all attempts' PREMATURE_RATE).
_flash_next, _flash_reason = subject_overrides.next_abort_flash(ABORT_FLASH_SAVED, click_criterion_met,
                                                                premature_rate)
runner.register('ABORT_FLASH_NEXT', _flash_next)
runner.register('ABORT_FLASH_REASON', _flash_reason)
state.set('abort_flash_on', _flash_next)
if _flash_next != ABORT_FLASH_SAVED:
    print("Abort flash: switched ON from the next session (click criterion met, premature rate "
          "{0:.0%} >= 30%)".format(premature_rate), flush=True)
state.set('stim_duration_s', VAR_STIM_DURATION_S)   # so 0.35 -> 0.50 is logged only once
if QUIESCENCE_STARTED_HERE:
    state.set('quiescence_unlocked', True)
state.save()

print("Session: {0} main trials, accuracy(gamma 1, the gate's)={1:.1%}, premature rate={2:.1%} on main trials "
      "({3:.1%} on all attempts; wheel aborts {4:.1%}), gates_met={5}".format(
          session_trial_count, accuracy_aos, premature_rate_main, premature_rate, abort_rate,
          this_session_gates_met), flush=True)
print("Response threshold {0:.1f}deg = {1:.0%} of final (target {2:.0%}); hold scale {3}".format(
    threshold_obj.current_fraction * VAR_THRESHOLD_FINAL_DEG, threshold_obj.current_fraction,
    staircase.STAGE4_RESPONSE_THRESHOLD_FINAL_FRACTION,
    '{0:.3f}s (target {1:.2f}s)'.format(quiescence_obj.current_s, staircase.STAGE4_QUIESCENCE_CEILING_S)
    if quiescence_unlocked else 'fixed (quiescence never unlocked)'), flush=True)
print("Clicks: {0}".format(
    'two-sided (gamma mix {0})'.format(', '.join('{0:g}: {1:.0%}'.format(g, p) for g, p in _mix_now))
    if TWO_SIDED_ON else 'one-sided (gamma 1)'), flush=True)
if TWO_SIDED_ON:
    print("Gamma mix step {0}/{1}; next session: step {2} ({3})".format(
        GAMMA_MIX_STEP, staircase.STAGE4_GAMMA_MIX_LAST_STEP, gamma_mix_next, gamma_mix_reason), flush=True)
for _g, _n, _acc, _prem, _mrt in gamma_summary:
    print("  gamma {0:g}: {1} main trials, accuracy {2}, premature {3:.0%}, median RT {4}".format(
        _g, _n, '-' if _acc is None else '{0:.0%}'.format(_acc), _prem,
        '-' if _mrt is None else '{0:.3f}s'.format(_mrt)), flush=True)
print("Hold at {0:.2f}s: {1} attempts, {2} clean ({3}); two-sided clicks next session: {4} ({5})".format(
    staircase.STAGE4_QUIESCENCE_CEILING_S, hold_trials_at_final, clean_holds_at_final,
    '-' if hold_clean_fraction is None else '{0:.0%}'.format(hold_clean_fraction),
    'ON' if two_sided_next else 'off', two_sided_reason), flush=True)
if two_sided_next and not TWO_SIDED_ON:
    print("Two-sided clicks switched ON from the next session (hold reached with >= {0:.0%} clean "
          "holds over >= {1} attempts)".format(staircase.STAGE4_TWO_SIDED_MIN_CLEAN_HOLD,
                                               staircase.STAGE4_TWO_SIDED_MIN_HOLD_TRIALS), flush=True)
print("Early turns of known direction: {0}, toward the correct side: {1} ({2}); in-trial abort limit "
      "next session: {3:.1f}deg ({4})".format(
          n_aborts_dir_known, n_aborts_correct_dir,
          '{0:.0%}'.format(n_aborts_correct_dir / float(n_aborts_dir_known)) if n_aborts_dir_known else '-',
          cue_abort_next_deg, cue_abort_reason), flush=True)
if click_fit:
    print("Click weight {0:.2f} (z {1:.1f}), previous-choice weight {2:.2f}, win-stay weight {3:.2f} "
          "over {4} trials -- click criterion {5}".format(
              click_fit['b_click'], click_fit['z_click'], click_fit['b_prev'], click_fit['b_win'],
              click_fit['n'], 'MET' if click_criterion_met else 'not met'), flush=True)
else:
    print("Click weight: too few main trials to fit -- criterion not met", flush=True)
print("STAGE 4 DONE (1 qualifying session with two-sided clicks; last built stage): {0}".format(
    "yes" if advance_ready else "no"), flush=True)
if accuracy_aos <= 0.5 and len(main_correct_gamma1) >= VAR_SUBCHANCE_BLOCK_SIZE:
    print("NOTE: accuracy is at or below chance -- per the doc's Tag J, before declaring a "
          "non-learner: (1) verify per-rig speaker SPL calibration measured at the head position, "
          "(2) inspect ears for infection, (3) confirm response to a brief supra-threshold "
          "unilateral click-train block. See STAGE3_TEST_PLAN.md for the full checklist.",
          flush=True)

_cleanup_and_export()

print("Close the plot window to exit.", flush=True)
plt.ioff()
plt.show()
