# !/usr/bin/python3
# -*- coding: utf-8 -*-
"""
Per-animal deviations from a stage's normal parameters -- the one place they live, so a deviation
can never leak to another animal. A subject not in OVERRIDES gets exactly the normal behaviour:
every function here returns the stage default (or None) for it, and the stage scripts then take
their normal code path unchanged.

UM002 (2026-12-16, per instruction): in Stage 3 it was 94-98% correct on L-click trials (4 kHz)
but 50-70% on R-click trials (10 kHz), with most of its response timeouts there, and only ~37% of
its choices were right turns (its Stage 2 turns already favoured the left turn, ~65%). Two changes,
UM002 only:
  - right-side clicks at 8 kHz instead of 10 kHz (one octave from the 4 kHz left clicks); the
    right speaker needs its own 8 kHz SPL calibration first (require_sound_calibration());
  - a smaller threshold for every right turn (raw negative rotary: the turn that moves the dot
    right, correct on R-click trials): 15deg, +5deg after each session with >= 100 responded
    trials and >= 40% of them right turns (correct or not), until it equals the normal threshold;
    the dot gain is set per direction so the dot still reaches the screen edge at each
    direction's own threshold.
UM002 (2026-12-17, per instruction): no white-screen flash when it turns before the dot (Stage 3).
The abort itself is unchanged: the trial ends, 7s, the same side is offered again.

Abort flash (2026-12-21, Dr. Mugan's stage_renumbering_and_timing spec, Part 4c; Stages 3 and 4):
OFF by default. Saved per animal as the state key 'abort_flash_on'; switched on for the next
session after a session that met the click-weight criterion (listening) with PREMATURE_RATE >= 0.30
(aborting a lot), and never switched off automatically. An 'abort_flash' entry here forces it
either way and beats the saved state (UM002: forced off). ABORT_FLASH_INITIAL is the one-time
starting value for an animal whose state has no 'abort_flash_on' yet (UM001 had the flash).
"""

OVERRIDES = {
    'UM002': {'right_freq_hz': 8000, 'right_turn_start_deg': 15.0, 'abort_flash': False},
}

ABORT_FLASH_INITIAL = {'UM001': True}   # one-time migration (2026-12-21): UM001 listens, ~30%
                                       # premature, and already had the flash. Everyone else: off.
ABORT_FLASH_SWITCH_ON_PREMATURE_RATE = 0.30

RIGHT_TURN_STEP_DEG = 5.0          # per good session
RIGHT_TURN_GOOD_FRACTION = 0.40    # good session: >= 40% of responded choices are right turns
RIGHT_TURN_MIN_RESPONDED = 100     # ...out of at least this many responded trials


def _override(subject):
    return OVERRIDES.get(subject) or {}


def click_frequencies(subject, default_left_hz, default_right_hz):
    """ (left_hz, right_hz) for this subject's clicks: the defaults unless overridden. """
    o = _override(subject)
    return o.get('left_freq_hz', default_left_hz), o.get('right_freq_hz', default_right_hz)


def frequency_override_label(subject):
    """ e.g. 'R=8000' for a subject with an overridden frequency, None otherwise. """
    o = _override(subject)
    parts = ['{0}={1}'.format(side, o[key]) for side, key in (('L', 'left_freq_hz'), ('R', 'right_freq_hz'))
             if key in o]
    return ','.join(parts) or None


def require_sound_calibration(subject, target_spl_db, calibration=None):
    """ Raises RuntimeError if an overridden click frequency of this subject has no SPL
    calibration fit on this rig -- sound_calibration.get_calibrated_amplitude() would otherwise
    silently play it at full amplitude. No-op for a subject without a frequency override. The
    caller's sys.path must already include Calibration/. """
    o = _override(subject)
    pairs = [(ch, o[key]) for ch, key in (('L', 'left_freq_hz'), ('R', 'right_freq_hz')) if key in o]
    if not pairs:
        return
    if calibration is None:
        from sound_calibration import SoundCalibration
        calibration = SoundCalibration()
    for channel, freq in pairs:
        try:
            calibration.get_amplitude_for_spl(channel, freq, target_spl_db)
        except ValueError as err:
            raise RuntimeError(
                "{0} plays {1} clicks at {2} Hz (subject_overrides.py), but this rig has no sound "
                "calibration fit for {1} {2} Hz: {3} Run Calibration/calibrate_sound.py, measure "
                "{1} / {2} Hz and fit it, then start the session again.".format(
                    subject, channel, freq, err))


def right_turn_threshold(subject, saved_deg, normal_deg):
    """ This session's right-turn threshold in degrees, or None (= the normal symmetric
    threshold) for a subject without the override, or once it has grown to normal_deg.
    saved_deg: the persisted 'right_turn_threshold_deg' (None the first time). """
    o = _override(subject)
    if 'right_turn_start_deg' not in o:
        return None
    cur = o['right_turn_start_deg'] if saved_deg is None else float(saved_deg)
    return None if cur >= normal_deg - 1e-9 else cur


def abort_flash_on(subject, saved):
    """ Whether this session flashes the screen white on a turn before the dot (Stages 3 and 4):
    the subject's 'abort_flash' override if it has one (it beats the saved state), else the saved
    'abort_flash_on', else ABORT_FLASH_INITIAL (False for every animal not listed). saved: the
    persisted 'abort_flash_on' (None the first time). """
    o = _override(subject)
    if 'abort_flash' in o:
        return bool(o['abort_flash'])
    if saved is not None:
        return bool(saved)
    return bool(ABORT_FLASH_INITIAL.get(subject, False))


def abort_flash_saved_start(subject, saved):
    """ The saved value this session starts from (before the override is applied): saved, or the
    one-time ABORT_FLASH_INITIAL value. """
    return bool(saved) if saved is not None else bool(ABORT_FLASH_INITIAL.get(subject, False))


def next_abort_flash(on, click_criterion_met, premature_rate):
    """ (next session's saved value, reason). Switches on after a session that met the click-weight
    criterion with premature_rate >= 0.30; once on it stays on (only switched off by hand). """
    if on:
        return True, 'stays_on'
    if click_criterion_met and premature_rate >= ABORT_FLASH_SWITCH_ON_PREMATURE_RATE - 1e-12:
        return True, 'switched_on_listening_and_premature'
    if not click_criterion_met:
        return False, 'off_not_listening'
    return False, 'off_premature_below_{0:.2f}'.format(ABORT_FLASH_SWITCH_ON_PREMATURE_RATE)


def is_good_right_turn_session(n_responded, n_right):
    return (n_responded >= RIGHT_TURN_MIN_RESPONDED
            and n_right >= RIGHT_TURN_GOOD_FRACTION * n_responded)


def next_right_turn_threshold(cur_deg, n_responded, n_right, normal_deg):
    """ The threshold for the next session: +RIGHT_TURN_STEP_DEG after a good session, capped at
    normal_deg (where the override stops applying). """
    if is_good_right_turn_session(n_responded, n_right):
        return min(cur_deg + RIGHT_TURN_STEP_DEG, float(normal_deg))
    return cur_deg
