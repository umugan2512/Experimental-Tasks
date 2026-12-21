# !/usr/bin/python3
# -*- coding: utf-8 -*-
"""
Offline analysis tool (no hardware, no live Bpod connection): how far the wheel moves between sound
onset and the dot, on trials that reached the dot -- the movement the in-trial (cue-abort) limit has
to tolerate. training_protocol.md Revision 2 SS1.5: "The in-trial threshold is a procedure, not a
number. Derive at Stage 4, re-derive at the start of the next stage, and re-derive whenever the
abort rate exceeds the stage ceiling."

Since 2026-12-18 (stage_renumbering_and_timing spec, Part 4 item 7) it measures ONLY the cue window:
for each trial that reached the dot, the largest |wheel position - position at sound onset| from
CUE_ONSET_TIME to DOT_ONSET_TIME. The old procedure (sliding 2.75s windows over the whole session,
compute_window_excursions(), kept for the suite) took in every ITI, outcome and turn, and returned
147-211deg instead of ~10deg; it must not be used to set a limit.

Positions stay in the rotary's +-180deg range: each sample step is folded into +-180 (as Stage 3's
stillness check), and a rotary re-zero inside the window (the choice machine's start re-zeros it,
SM_RUN_TIME) continues from the new zero. Prints the 80th, 95th and 99th percentiles; it never
writes anything into a subject's state -- hand-enter a value only after looking at them:

    python derive_intrial_threshold.py <session.csv> [<session.csv> ...]
"""
import argparse
import sys

import numpy as np

import session_csv_parser


def _unwrap_deg(pos_array):
    """ Standard circular unwrap for a ±180deg-wrapped signal, via deg->rad->unwrap->deg -- not
    np.unwrap(..., period=360) directly, since this environment's NumPy may predate the `period`
    kwarg (added in 1.21). """
    return np.degrees(np.unwrap(np.radians(pos_array)))


# Each entry is a GROUP of keys whose values together mark every reset; groups are tried in order
# and the first that yields anything wins. Stream-mode sessions (2026-10-22 on) re-zero the rotary
# right before EVERY Bpod RUN, logged as SM_RUN_TIME (and, for stage3-4's cue machine,
# SM_SEND_TIME) -- so both together are the reset times. Older stage3-4 sessions logged only
# SM_SEND_TIME, older stage1/2 only TRIAL_START.
ANCHOR_KEYS = (('SM_RUN_TIME', 'SM_SEND_TIME'), ('TRIAL_START',))


def _trial_anchors(trials, anchor_keys=ANCHOR_KEYS):
    """ (sorted anchor times, the key group they came from) -- each anchor marks one rotary
    re-zero (session-elapsed seconds, the same basis WHEEL_POS uses). Tries each key group in
    order and takes the first that any trial actually carries (see ANCHOR_KEYS). Older stage1/2
    sessions register TRIAL_START instead (a few ms after their own reset, which is close enough --
    nothing polled the wheel in between). Checking only SM_SEND_TIME, as an earlier version did,
    silently sent every stage1/2 session down the session-wide fallback below; that path is
    measurably worse on real data, since it unwraps straight across the per-trial resets. Trials
    missing the keys (e.g. a trailing incomplete trial) are skipped. """
    for group in anchor_keys:
        group = (group,) if isinstance(group, str) else group
        anchors = []
        for trial in trials:
            for key in group:
                value = trial['vals'].get(key)
                if value is None:
                    continue
                try:
                    anchors.append(float(value[-1]) if isinstance(value, list) else float(value))
                except (TypeError, ValueError):
                    continue
        if anchors:
            return sorted(anchors), group
    return [], None


def _session_wheel_trace(trials, anchor_keys=ANCHOR_KEYS):
    """ Concatenates every trial's own WHEEL_POS stream (session-elapsed-time, degrees) into one
    time-sorted (t, pos) pair of arrays spanning the whole session, unwrapping the ±180deg-wrapped
    position WITHIN each trial's own segment (bounded by its anchor_key reset time) but NEVER
    across a segment boundary -- a sliding-window excursion straddling a rotary.set_zero_position()
    reset or an in-trial wrap would otherwise register a spurious excursion equal to roughly the
    pre-reset position magnitude, directly contaminating the percentile-based threshold this tool
    derives. This reverses an earlier, deliberate version of this function that concatenated the
    whole session with no regard for trial edges at all -- that choice predated the discovery that
    the rotary re-zeros every single trial and wraps at ±180deg, both of which are a real problem
    for a *session-wide* sliding window specifically (reasoning that still holds for drift/
    excursion being a continuous, not trial-scoped, phenomenon in general -- just not across a
    hard reset). Trials with no WHEEL_POS rows at all (state-machine-only, e.g. a trailing
    incomplete trial -- see session_csv_parser.real_trials()) simply contribute nothing.

    Buckets by each sample's own timestamp against the sorted anchor list, NOT by which trial dict
    a WHEEL_POS row happens to be grouped under in the CSV -- robust to a continuously-polling
    poll thread (see bpod_trial_helpers.py's TrialRunner) logging a sample that logically belongs
    to "the gap before trial N" under trial N-1's own row group. """
    raw_times, raw_positions = [], []
    for trial in trials:
        for raw in trial['vals'].get('WHEEL_POS', []):
            t_str, pos_str = raw.split(',')[:2]   # stream rows add a 3rd field (module time)
            raw_times.append(float(t_str))
            raw_positions.append(float(pos_str))
    if not raw_times:
        return np.asarray([]), np.asarray([])
    order = np.argsort(raw_times)
    raw_times = np.asarray(raw_times)[order]
    raw_positions = np.asarray(raw_positions)[order]

    anchors, _anchor_key = _trial_anchors(trials, anchor_keys)
    if not anchors:
        print("WARNING: none of the per-trial anchors {0} were found in this session -- falling "
              "back to session-wide unwrap (the old behavior); per-trial segmentation is NOT "
              "applied, so a sliding window straddling a rotary reset may still register a "
              "spurious excursion.".format(list(anchor_keys)), file=sys.stderr)
        return raw_times, _unwrap_deg(raw_positions)

    anchors_arr = np.asarray(anchors)
    bucket_idx = np.clip(np.searchsorted(anchors_arr, raw_times, side='right') - 1,
                          0, len(anchors_arr) - 1)
    out_positions = np.empty_like(raw_positions)
    for b in np.unique(bucket_idx):
        mask = bucket_idx == b
        out_positions[mask] = _unwrap_deg(raw_positions[mask])
    return raw_times, out_positions


def compute_window_excursions(times, positions, window_s):
    """ For each sample as a window START, the max-min wheel position (degrees) among every sample
    falling within [t, t + window_s) -- a sliding-window excursion series, one value per input
    sample (the last few samples near the end of the trace produce a short/partial window and are
    still included, same as every other window; callers wanting only full windows can filter by
    checking the window's own sample count if needed, not done here since the doc's own procedure
    doesn't distinguish partial windows).

    :return: 1-D numpy array of excursions, same length as times/positions.
    """
    n = len(times)
    excursions = np.empty(n)
    right = 0
    # Two-pointer sliding window -- times is sorted, so the window's right edge only ever advances
    # as the left edge (the loop variable) advances, making this O(n) instead of O(n^2).
    for left in range(n):
        if right < left:
            right = left
        while right < n and times[right] < times[left] + window_s:
            right += 1
        window = positions[left:right]
        excursions[left] = window.max() - window.min() if len(window) else 0.0
    return excursions


CUE_WINDOW_PERCENTILES = (80, 95, 99)


def _fold180(d):
    return (d + 180.0) % 360.0 - 180.0


def _scalar(v):
    try:
        return float(v[-1]) if isinstance(v, list) else float(v)
    except (TypeError, ValueError):
        return None


def cue_window_excursions(trials, max_window_s=3.0):
    """ One value per trial that reached the dot: max |position - position at sound onset| (deg)
    between CUE_ONSET_TIME and DOT_ONSET_TIME (session-elapsed seconds, the WHEEL_POS basis).
    A trial's sound onset is the last CUE_ONSET_TIME before its DOT_ONSET_TIME (the cue and choice
    machines are separate parsed trials); pairs further apart than max_window_s are dropped. Rotary
    re-zeros (SM_RUN_TIME / SM_SEND_TIME anchors) restart the position at 0, so the displacement
    carries on from the new zero instead of jumping. """
    samples = []
    for trial in trials:
        for raw in trial['vals'].get('WHEEL_POS', []):
            parts = raw.split(',')
            samples.append((float(parts[0]), float(parts[1])))
    samples.sort()
    if not samples:
        return []
    times = np.asarray([t for t, _ in samples])
    positions = np.asarray([p for _, p in samples])
    anchors, _ = _trial_anchors(trials)
    anchors = np.asarray(anchors)

    windows = []
    cue_t = None
    for trial in trials:
        v = _scalar(trial['vals'].get('CUE_ONSET_TIME'))
        if v is not None:
            cue_t = v
        dot_t = _scalar(trial['vals'].get('DOT_ONSET_TIME'))
        if dot_t is not None and cue_t is not None and 0 < dot_t - cue_t <= max_window_s:
            windows.append((cue_t, dot_t))
            cue_t = None

    out = []
    for cue_t, dot_t in windows:
        i0 = int(np.searchsorted(times, cue_t, side='right')) - 1   # last sample at/before onset
        i1 = int(np.searchsorted(times, dot_t, side='right'))
        if i0 < 0 or i1 - i0 < 1:
            continue
        disp, prev_p, prev_t, worst = 0.0, positions[i0], times[i0], 0.0
        for k in range(i0 + 1, i1):
            t, p = times[k], positions[k]
            reset = len(anchors) and np.any((anchors > prev_t) & (anchors <= t))
            disp += _fold180(p - (0.0 if reset else prev_p))
            worst = max(worst, abs(disp))
            prev_p, prev_t = p, t
        out.append(worst)
    return out


def derive_cue_window(session_csv_path, percentiles=CUE_WINDOW_PERCENTILES):
    """ (percentile -> deg, n_trials) over cue_window_excursions(). Never writes state. """
    _info, _session_vals, trials = session_csv_parser.parse_session_csv(session_csv_path)
    exc = cue_window_excursions(trials)
    if not exc:
        raise ValueError("No trial in {0} has both CUE_ONSET_TIME and DOT_ONSET_TIME with wheel "
                         "samples between them.".format(session_csv_path))
    return {p: float(np.percentile(exc, p)) for p in percentiles}, len(exc)


def derive_intrial_threshold(session_csv_path, window_s=2.75, percentile=80):
    """ OLD whole-session procedure (2.75s windows), kept only for the suite: it returns 147-211deg
    on real sessions and must NOT be used to set a limit -- use derive_cue_window(). Reads
    session_csv_path, returns (threshold_deg, n_samples, n_windows). Raises ValueError if the
    session has no WHEEL_POS data at all (e.g. recorded before the STREAM_KEYS fix, or a
    zero-trial session). """
    _info, _session_vals, trials = session_csv_parser.parse_session_csv(session_csv_path)
    times, positions = _session_wheel_trace(trials)
    if len(times) < 2:
        raise ValueError(
            "No (or only one) WHEEL_POS sample found in {0} -- either an empty session, or "
            "recorded before session_csv_parser.py's STREAM_KEYS fix (which is required for this "
            "tool to see more than the last sample per trial).".format(session_csv_path))

    excursions = compute_window_excursions(times, positions, window_s)
    threshold_deg = float(np.percentile(excursions, percentile))
    return threshold_deg, len(times), len(excursions)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('session_csv', nargs='+', help="Stage 3/4 session CSV(s).")
    args = parser.parse_args()
    for path in args.session_csv:
        pct, n = derive_cue_window(path)
        print("{0}: {1} trials that reached the dot; wheel movement from sound onset to the dot: "
              "{2}".format(path, n, ', '.join('{0}th {1:.1f}deg'.format(p, v) for p, v in sorted(pct.items()))))
    print("Nothing was written to any subject's state; enter a cue-abort limit by hand if wanted.")


if __name__ == '__main__':
    sys.exit(main())
