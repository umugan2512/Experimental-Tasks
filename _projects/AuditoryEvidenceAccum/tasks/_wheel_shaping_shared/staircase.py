# !/usr/bin/python3
# -*- coding: utf-8 -*-
"""
Pure-Python (no Bpod/hardware) rules for Stage 1's gain decay and Stage 2's movement-threshold
staircase and ITI growth -- training_protocol.md Part 4, Stage 1's parameter table and Stage 2(a)/(b).
Independently unit-testable offline, see validate_wheel_shaping.py.
"""
import math

STAIRCASE_STEP_UP = 0.10          # +10% (linear, of the FINAL threshold) after
STAIRCASE_SUCCESSES_TO_STEP_UP = 20  # this many consecutive successes
STAIRCASE_STEP_DOWN = 0.10        # -10% after
STAIRCASE_FAILURES_TO_STEP_DOWN = 5  # this many consecutive failures
# Doc: "Ceiling at the final threshold -- never exceed it." current_fraction is expressed as a
# fraction of the final threshold (0.0-1.0), so the ceiling is simply 1.0.

ITI_GROWTH_PER_SESSION_S = 0.3    # +0.3s per qualifying session since 2026-12-04 (per instruction;
                                  # the doc's "~0.1s per session" was too slow)
ITI_CEILING_S = 1.5               # doc-specified: Stage 2's final ITI

# Stage 2 from a subject's 4th Stage 2 day on (per explicit instruction, 2026-11-09): each day
# starts one staircase step above the previous day's PEAK threshold, and the direction ratio's
# recency-weighting sigma grows a fixed step per day, so a one-sided run takes more consecutive
# opposite turns to recover from. Same fixed-step shape as grow_iti().
DAY_START_STEP_FRACTION = 0.10      # 3.5deg of the 35deg final threshold
DIRECTION_SIGMA_STEP_PER_DAY = 2.0
DIRECTION_SIGMA_CEILING = 20.0      # the window is 40 trials; above ~20 it's nearly a flat mean

# Stage 1's threshold grows ACROSS sessions (one fixed step per qualifying session), NOT within a
# session like ThresholdStaircase above -- Stage 1 isn't tracking moment-to-moment performance the
# way Stage 2 is, it just needs to reach Stage 2's own starting point by the time Stage 1 ends.
# Same fixed-per-qualifying-session-step shape as ITI growth above, not the consecutive-count
# staircase. Rate not specified by the doc (which predates this progression existing at all) --
# flagged/tunable, picked so 0.05->0.20 takes roughly the same number of qualifying sessions as
# training_protocol.md's original 3-7 day Stage 1 duration estimate.
THRESHOLD_GROWTH_PER_SESSION_FRACTION = 0.02
THRESHOLD_GROWTH_CEILING_FRACTION = 0.20   # Stage 2's own starting point

# The doc states Stage 1's wheel gain drops "after a session >200 trials" but doesn't give an
# exact rate (unlike ITI's explicit "0.1s per session") -- flagged/tunable, picked to match the
# same fixed-per-qualifying-session-step convention as ITI growth. Fixed additive step (not
# multiplicative), same shape as grow_iti()/grow_stage1_threshold() -- confirmed on hardware that
# an early multiplicative version decayed too fast/too far (floor 1.0x made early-session
# movements barely discernible); the floor is now 2.0x, never below "clearly visually easy."
GAIN_DECAY_STEP_PER_SESSION = 0.1   # per qualifying (>200 trial) session
GAIN_FLOOR_MULT = 2.0               # never decay below 2x -- floor picked so movements stay
                                     # clearly discernible even late in Stage 1


class ThresholdStaircase(object):
    """ Tracks a movement threshold (as a fraction of the FINAL threshold, 0.0-1.0) plus
    consecutive success/failure counters, per training_protocol.md Stage 2(a): +10% threshold
    after 20 consecutive successes, -10% after 5 consecutive failures, ceiling at 1.0 (never
    exceed the final threshold; no floor is specified, but 0.0 is the natural lower bound). Each
    consecutive counter resets to 0 on the OPPOSITE outcome (a single failure resets the success
    streak and vice versa) -- same "streak resets on the opposite outcome" convention as
    trial_scheduler.py's own consecutive-run counters elsewhere in this project.

    Constructed fresh from persisted StageState each session (current_fraction/
    consecutive_successes/consecutive_failures all round-trip through it), not reset to an initial
    value -- the whole point of the staircase is that it survives across days. """

    def __init__(self, current_fraction, consecutive_successes=0, consecutive_failures=0,
                 floor=0.0, ceiling=1.0, step_down=True):
        """ :param floor: lowest fraction a step-down can reach. Stage 2 passes its own starting
        point (0.20) since 2026-11-02, when withheld turns started counting as failures. A value
        already below the floor is never raised by a step-down.
        :param ceiling: highest fraction a step-up can reach (1.0 = the final threshold). A value
        already above it is kept, never lowered. Stage 4 passes 0.90 (2026-12-18, D4).
        :param step_down: False = a failure only breaks the success streak and never lowers the
        threshold (Stage 4 since 2026-12-18, D4: it only ever rises). Stage 2 keeps True. """
        self.current_fraction = current_fraction
        self.floor = floor
        self.ceiling = ceiling
        self.step_down = step_down
        self.consecutive_successes = consecutive_successes
        self.consecutive_failures = consecutive_failures

    def record_outcome(self, success):
        """ success=True if this trial's movement cleared the CURRENT threshold (a genuine turn),
        False if it was a sub-threshold/aborted attempt. """
        if success:
            self.consecutive_successes += 1
            self.consecutive_failures = 0
            if self.consecutive_successes >= STAIRCASE_SUCCESSES_TO_STEP_UP:
                self.current_fraction = round(max(self.current_fraction,
                                                  min(self.ceiling,
                                                      self.current_fraction + STAIRCASE_STEP_UP)), 6)
                self.consecutive_successes = 0
        else:
            self.consecutive_failures += 1
            self.consecutive_successes = 0
            if not self.step_down:
                self.consecutive_failures = 0
            elif self.consecutive_failures >= STAIRCASE_FAILURES_TO_STEP_DOWN:
                self.current_fraction = round(max(min(self.floor, self.current_fraction),
                                                  self.current_fraction - STAIRCASE_STEP_DOWN), 6)
                self.consecutive_failures = 0

    def record_neutral(self):
        """ A trial that blocks a step-up but never counts toward a step-down: the success streak
        resets, the failure streak and the threshold stay. Stage 2 uses it for NoMovement
        (2026-11-05, per explicit instruction): those are disengagement, not a too-hard threshold,
        and on UM001's 20261104 they were 8 of the 35 failures behind its slide to the floor. """
        self.consecutive_successes = 0


def grow_iti(prev_iti_s):
    """ +ITI_GROWTH_PER_SESSION_S per qualifying session, ceiling at ITI_CEILING_S -- call once per
    session (not per trial), per training_protocol.md Stage 2(b). """
    return round(min(ITI_CEILING_S, prev_iti_s + ITI_GROWTH_PER_SESSION_S), 6)


def grow_stage1_threshold(prev_fraction):
    """ +THRESHOLD_GROWTH_PER_SESSION_FRACTION per qualifying session, ceiling at
    THRESHOLD_GROWTH_CEILING_FRACTION -- call once per qualifying session (not per trial), same
    call-site shape as grow_iti(). Not ThresholdStaircase: Stage 1 doesn't get a per-trial,
    consecutive-count-driven staircase, just this fixed session-level step. """
    return round(min(THRESHOLD_GROWTH_CEILING_FRACTION,
                     prev_fraction + THRESHOLD_GROWTH_PER_SESSION_FRACTION), 6)


def decay_gain(prev_gain_mult):
    """ -GAIN_DECAY_STEP_PER_SESSION per qualifying (>200 trial) session, floor at GAIN_FLOOR_MULT
    -- call once per qualifying session (not per trial), same call-site shape as grow_iti(). """
    return round(max(GAIN_FLOOR_MULT, prev_gain_mult - GAIN_DECAY_STEP_PER_SESSION), 6)


def bias_day_start_fraction(fraction, withheld_fraction, trigger, min_fraction):
    """ Stage 2's threshold for the first session of a day that follows an earlier Stage 2 day:
    half of `fraction` when `withheld_fraction` (of the previous day's turns) is >= `trigger`, and
    never below `min_fraction` -- a threshold already under it is raised to it, biased day or not.
    Per explicit instruction: the halving after UM001's 20261102 (26% withheld at 35 deg all day,
    2026-11-03), and the 12.5 deg day-start minimum after its 20261104 slid to the 7 deg staircase
    floor (2026-11-05). """
    if withheld_fraction is not None and withheld_fraction >= trigger:
        fraction = fraction / 2.0
    return max(min_fraction, fraction)


def later_day_start_fraction(saved_fraction, prev_day_max_fraction):
    """ Stage 2's day-start threshold from a subject's 4th Stage 2 day on: one
    DAY_START_STEP_FRACTION above the higher of the saved (end-of-yesterday) threshold and
    yesterday's peak (None = no peak known), ceiling 1.0. Never halved, biased day or not. """
    base = saved_fraction if prev_day_max_fraction is None else max(saved_fraction,
                                                                    prev_day_max_fraction)
    return round(min(1.0, base + DAY_START_STEP_FRACTION), 6)


def grow_direction_sigma(prev_sigma):
    """ +DIRECTION_SIGMA_STEP_PER_DAY per Stage 2 day from day 4 on, ceiling
    DIRECTION_SIGMA_CEILING -- same call-site shape as grow_iti(). """
    return round(min(DIRECTION_SIGMA_CEILING, prev_sigma + DIRECTION_SIGMA_STEP_PER_DAY), 6)


def stage2_simple_gates_met(trial_count, iti_s, direction_ratio_in_band, trial_count_gate=200):
    """ The three simple, doc-specified numeric gates for Stage 2 advancement (trial count, ITI at
    its ceiling, direction ratio in-band) -- NOT the full advancement decision, which per
    training_protocol.md is primarily a statistical test (bimodal movement distribution + a
    velocity-separation criterion) deliberately deferred (no real Stage 2 movement data exists yet
    to validate a concrete algorithm against -- see stage2_threshold_staircase.py's module
    docstring). This only reports whether the easy, unambiguous gates are met; the statistical
    test remains a human judgment call until it's built.

    >=, not > -- Stage 2's own session is now deliberately capped AT trial_count_gate trials (see
    stage2_threshold_staircase.py's own session cap), so it can never exceed that count. """
    return trial_count >= trial_count_gate and iti_s >= ITI_CEILING_S and direction_ratio_in_band


# --- Every stage ----------------------------------------------------------------------------------

# J2: threshold crossing -> dot offset, one window for every stage and both outcomes (spec A5,
# 2026-11-11; was 0.4-0.9s). Any jitter gives most of the separability and 300ms of width is past
# the knee of the J1 simulation (Methods B 4.2); the 0.3s lower bound keeps the offset transient out
# of the first few hundred ms after the crossing (valve click, earliest outcome responses).
DOT_DISAPPEAR_MIN_S = 0.3
DOT_DISAPPEAR_MAX_S = 0.6

# The dot's size in every wheel-shaping stage (2026-12-21, per instruction: "half a size bigger"):
# 1.25x dot_display's 480px default = 600px, so it is more noticeable as the go cue. The spec asked
# for 1.5x (720px), but at the edge position (0.9 of the half width of the 6144px stimulus window,
# where the dot freezes at the threshold) that would put 53px of it off screen; 600px fits (3065 of
# 3072px). Only the size changes: colour, contrast, gain, edge fraction, J2 and the freeze don't.
DOT_DIAMETER_SCALE = 1.25


# --- Stages 3-4 (training_protocol.md Revision 2) -----------------------------------------------

QUIESCENCE_STEP_UP_S = 0.025        # doc: "+25ms per 20 consecutive successful initiations"
QUIESCENCE_SUCCESSES_TO_STEP_UP = 20
QUIESCENCE_STEP_DOWN_S = 0.025      # doc: "-25ms per 5 resets"
QUIESCENCE_FAILURES_TO_STEP_DOWN = 5
QUIESCENCE_FLOOR_S = 0.1            # Stage 1's own frozen value -- the natural starting point
QUIESCENCE_CEILING_S = 0.55         # IBL level (2026-11-11 spec A1), superseding the earlier
                                     # explicit 100-250ms instruction. At q = 0.55 the hold is IBL's
                                     # own: iblrig draws 0.2 + truncated_exponential(scale 0.35,
                                     # 0.2..0.5), which by memorylessness is Exp(scale 0.35)
                                     # truncated to 0.4-0.7s, mean 0.53s.
# The hold window and the exponential's scale both scale with q, so q = 0.55 reproduces IBL exactly
# (0.4/0.55, 0.7/0.55, 0.35/0.55) and q = 0.1 gives ~0.073-0.127s. Mean hold ~0.96*q.
# Stages 2-3 stop the scale at 0.25s (spec B10): one new demand per stage, so q can't climb while
# the click -> side rule is being learned. Stage 4 continues it up to QUIESCENCE_CEILING_S (the former
# Stage 5 did until 2026-12-04, when it was merged into Stage 4).
STAGE234_QUIESCENCE_CEILING_S = 0.25
QUIESCENCE_WINDOW_LO_FACTOR = 0.727
QUIESCENCE_WINDOW_HI_FACTOR = 1.273
QUIESCENCE_SCALE_FACTOR = 0.636


def draw_quiescence_hold(q, rng):
    """ One trial's quiescence hold (s) for staircase scale q: an exponential with scale
    QUIESCENCE_SCALE_FACTOR*q, truncated to [LO_FACTOR*q, HI_FACTOR*q] by inverse-CDF sampling
    (one draw, no rejection loop). Truncating an exponential rather than drawing uniformly keeps
    the go signal's hazard roughly flat inside the window, so it can't be timed. rng: anything with
    random_sample() (np.random or a RandomState). Replaces the old
    clip(exponential(q), 0.1, 0.25), which piled ~70% of trials exactly on the two bounds. """
    lo = QUIESCENCE_WINDOW_LO_FACTOR * q
    hi = QUIESCENCE_WINDOW_HI_FACTOR * q
    scale = QUIESCENCE_SCALE_FACTOR * q
    u = float(rng.random_sample())
    return lo - scale * math.log(1.0 - u * (1.0 - math.exp(-(hi - lo) / scale)))

# Stage 3 qualifies sessions by stage3_scaffold.session_qualifies() since 2026-11-11 (spec A7).

STAGE4_ACCURACY_GATE = 0.70         # doc: ">70% correct at gamma=+-1.0"
STAGE4_ABORT_RATE_GATE = 0.20       # doc: "abort rate <20%"

# The former Stage 5 was merged into Stage 4 on 2026-12-04 (per instruction): Stage 4 now runs both
# staircases the former Stage 5 used to run, at the same time, and finishes after ONE qualifying session.
STAGE4_RESPONSE_THRESHOLD_FINAL_FRACTION = 0.90   # doc: "current -> final (90% of edge azimuth)"
                                                    # -- the target, and since 2026-12-18 (D4) also
                                                    # Stage 4's ceiling: its threshold only ever
                                                    # rises, so it must not step past the target.
STAGE4_RESPONSE_THRESHOLD_FLOOR_FRACTION = 0.20    # never reached in Stage 4 (no step-down); a guard
                                                    # so a corrupted saved value can't take it to 0
# Stage 4's hold: up to IBL's level, +25ms per 10 clean holds (not 20), and it never steps down.
STAGE4_QUIESCENCE_CEILING_S = QUIESCENCE_CEILING_S   # 0.55s
STAGE4_QUIESCENCE_SUCCESSES_TO_STEP_UP = 10
STAGE4_QUIESCENCE_STEP_UP_S = 0.05   # since 2026-12-18 (D2; 0.025 before): 0.25 -> 0.55s in 6 steps,
                                     # at least 60 clean holds. Stage 2/3 keep QUIESCENCE_STEP_UP_S.
STAGE4_QUIESCENCE_START_S = STAGE234_QUIESCENCE_CEILING_S   # where Stage 4's hold starts for a
                                     # subject whose hold staircase was never unlocked

# Two-sided clicks in Stage 4 (2026-12-22, per instruction: "clicks from both sides ... high gamma
# values, after hold to initiate has been reached with good fidelity"). Off until a session in which
# the hold reached STAGE4_QUIESCENCE_CEILING_S and was held cleanly (no break) on at least
# STAGE4_TWO_SIDED_MIN_CLEAN_HOLD of >= STAGE4_TWO_SIDED_MIN_HOLD_TRIALS attempts at that level; on
# from the NEXT session (one mix for a whole session) and never off again. One third each of gamma
# 1, 0.8 and 0.65 (the user's choice, 2026-12-22). Warm-up stays gamma 1.
STAGE4_TWO_SIDED_GAMMA_MIX = ((1.0, 1 / 3.0), (0.8, 1 / 3.0), (0.65, 1 / 3.0))   # (gamma, p), main trials
# The mix starts weighted toward the easy end and steps toward uniform (2026-12-23, per instruction:
# "higher weights for the easier ones ... as criteria is met the probabilities should become
# uniform"). One step per session that had >= STAGE4_GAMMA_STEP_MIN_MAIN responded main trials and
# >= STAGE4_GAMMA_STEP_MIN_G65 responded gamma-0.65 main trials, >= STAGE4_GAMMA_STEP_MIN_ACC of them
# correct (next_gamma_mix_step()). Never back. Saved per animal as gamma_mix_step.
STAGE4_GAMMA_MIX_STEPS = (
    ((1.0, 0.60), (0.8, 0.25), (0.65, 0.15)),
    ((1.0, 0.50), (0.8, 0.30), (0.65, 0.20)),
    STAGE4_TWO_SIDED_GAMMA_MIX,
)
STAGE4_GAMMA_MIX_LAST_STEP = len(STAGE4_GAMMA_MIX_STEPS) - 1
STAGE4_GAMMA_STEP_MIN_MAIN = 100
STAGE4_GAMMA_STEP_MIN_G65 = 20
STAGE4_GAMMA_STEP_MIN_ACC = 0.70
STAGE4_TWO_SIDED_MIN_HOLD_TRIALS = 100
STAGE4_TWO_SIDED_MIN_CLEAN_HOLD = 0.80
STAGE4_HONEST_MARGIN = 2     # a two-sided train is redrawn until its correct side has >= 2 more
                             # clicks than the other inside the 0.5s cue

STAGE4_CUE_S = 0.50          # Stage 4's fixed cue (since 2026-12-18; Stage 3 keeps CUE_DURATION_S).
                             # Here so the live plots shade the right cue per stage.

# Stage 4's in-trial abort limit rises when the early turns are controlled (2026-12-22, per
# instruction): after a session with >= STAGE4_ABORT_RAISE_MIN_ABORTS cue/jitter aborts of known
# direction, >= STAGE4_ABORT_RAISE_MIN_CORRECT of them toward the correct side, the next session's
# limit is +STAGE4_ABORT_RAISE_STEP_DEG, up to min(STAGE4_ABORT_LIMIT_MAX_DEG, response threshold -
# STAGE4_ABORT_LIMIT_RESPONSE_GAP_DEG). Never lowered automatically.
STAGE4_ABORT_RAISE_MIN_ABORTS = 20
STAGE4_ABORT_RAISE_MIN_CORRECT = 0.80
STAGE4_ABORT_RAISE_STEP_DEG = 2.5
STAGE4_ABORT_LIMIT_MAX_DEG = 20.0
STAGE4_ABORT_LIMIT_RESPONSE_GAP_DEG = 5.0


def next_cue_abort_threshold(cur_deg, n_correct_dir, n_known, response_deg):
    """ (next_deg, reason) for Stage 4's in-trial abort limit next session. """
    cap = min(STAGE4_ABORT_LIMIT_MAX_DEG, response_deg - STAGE4_ABORT_LIMIT_RESPONSE_GAP_DEG)
    if n_known < STAGE4_ABORT_RAISE_MIN_ABORTS:
        return cur_deg, 'too_few_aborts'
    if n_correct_dir / float(n_known) < STAGE4_ABORT_RAISE_MIN_CORRECT - 1e-9:
        return cur_deg, 'aborts_not_controlled'
    if cur_deg >= cap - 1e-9:
        return cur_deg, 'at_cap'
    return round(min(cap, cur_deg + STAGE4_ABORT_RAISE_STEP_DEG), 3), 'raised'


def stage4_gamma_mix(step):
    """ The (gamma, p) mix of a mix step (clipped to the valid steps). """
    return STAGE4_GAMMA_MIX_STEPS[max(0, min(STAGE4_GAMMA_MIX_LAST_STEP, int(step)))]


def draw_stage4_gamma(two_sided_on, rng, step=STAGE4_GAMMA_MIX_LAST_STEP):
    """ A main trial's gamma: 1.0 while two-sided clicks are off (no RNG use), else one draw from
    the mix of `step` (STAGE4_GAMMA_MIX_STEPS; default the last, uniform one). """
    if not two_sided_on:
        return 1.0
    mix = stage4_gamma_mix(step)
    gammas = [g for g, _ in mix]
    probs = [p for _, p in mix]
    return float(gammas[int(rng.choice(len(gammas), p=probs))])


def next_gamma_mix_step(step, n_main, n_g65, correct_g65):
    """ (next_step, reason) for the next Stage 4 session's gamma mix. n_main: responded main trials;
    n_g65 / correct_g65: responded gamma-0.65 main trials and how many were correct. """
    step = max(0, min(STAGE4_GAMMA_MIX_LAST_STEP, int(step)))
    if step >= STAGE4_GAMMA_MIX_LAST_STEP:
        return step, 'at_uniform'
    if n_main < STAGE4_GAMMA_STEP_MIN_MAIN:
        return step, 'too_few_main'
    if n_g65 < STAGE4_GAMMA_STEP_MIN_G65:
        return step, 'too_few_g65'
    if correct_g65 / float(n_g65) < STAGE4_GAMMA_STEP_MIN_ACC - 1e-9:
        return step, 'g65_accuracy_low'
    return step + 1, 'stepped'


def next_two_sided(on, hold_trials_at_final, clean_holds_at_final):
    """ (next_on, reason) for the next Stage 4 session. Never switches off. hold_trials_at_final:
    attempts this session whose hold scale was already at STAGE4_QUIESCENCE_CEILING_S;
    clean_holds_at_final: those of them held without a break. """
    if on:
        return True, 'already_on'
    if hold_trials_at_final < STAGE4_TWO_SIDED_MIN_HOLD_TRIALS:
        return False, 'too_few_holds_at_final'
    if clean_holds_at_final / float(hold_trials_at_final) < STAGE4_TWO_SIDED_MIN_CLEAN_HOLD - 1e-9:
        return False, 'hold_fidelity_low'
    return True, 'hold_fidelity_met'

# The response threshold's fallback for Stages 3-4 when a subject's state has no
# 'threshold_fraction' yet (normally Stage 2 has set it): one value for all three (spec B9), Stage
# 2's own ceiling. The former Stage 5 used to fall back to 0.45 instead.
THRESHOLD_FRACTION_DEFAULT = 1.0

# Stages 3-4 play a FIXED cue (spec A6/B3, 2026-11-11): 0.35s, Ott et al. 2024's stimulus
# duration. The former STAGE34_STIM_DURATION_* staircase (0.25 -> 2.0s) is gone: it added a
# second change while direction was being learned, and with one-sided clicks it only added
# more same-side clicks. Cue extension becomes its own stage (Stage 5, not built).
CUE_DURATION_S = 0.35

# The plan for the stages after Stage 4 (2026-12-18, Dr. Mugan's decisions; not built yet -- see
# parameter_progression.md "Stages 5-8"). One constant each, so they change in one place.
FINAL_CUE_S = 1.5     # Stage 5's cue grows 0.5 -> 1.5s: the practical minimum for fitting an
                      # accumulation model, to be revisited once mice reach it
FINAL_DELAY_S = 0.5   # Stage 6's silent delay grows 0 -> 0.5s; may later rise to 0.75s (the
                      # proposal's 2:1 ratio of cue region to delay region)

# No ITI staircase after Stage 2 (2026-11-11 spec A2): Stages 3-4 use a fixed VAR_ITI_S = 1.5s and
# VAR_INCORRECT_ITI_S = 7.0s (4.0s until 2026-11-19 in Stage 3, 2026-12-04 in Stage 4). The former STAGE34_ITI_* ramp (1.5 -> 3.0s) is gone.


class BoundedStaircase(object):
    """ Generic step-up-after-N-consecutive-successes / step-down-after-N-consecutive-failures
    staircase, bounded by [floor_value, ceiling_value] -- the same mechanic as ThresholdStaircase/
    QuiescenceStaircase above, generalized for any further bounded ramp (Stage 3/4's former
    stimulus-duration and ITI ramps used it; both are gone since 2026-11-11, spec A2/B3). Each
    consecutive counter resets to 0 on the OPPOSITE outcome, same
    "streak resets on the opposite outcome" convention used throughout this file.

    Constructed fresh from persisted StageState each session (current_value/consecutive_successes/
    consecutive_failures all round-trip through it), not reset to the starting value -- the whole
    point is that it survives across days (and, for Stage 3/4's shared ramps, across the stage
    boundary too). """

    def __init__(self, current_value, step_up, step_down, successes_to_step_up,
                 failures_to_step_down, floor_value, ceiling_value,
                 consecutive_successes=0, consecutive_failures=0):
        self.current_value = current_value
        self._step_up = step_up
        self._step_down = step_down
        self._successes_to_step_up = successes_to_step_up
        self._failures_to_step_down = failures_to_step_down
        self._floor_value = floor_value
        self._ceiling_value = ceiling_value
        self.consecutive_successes = consecutive_successes
        self.consecutive_failures = consecutive_failures

    def record_outcome(self, success):
        if success:
            self.consecutive_successes += 1
            self.consecutive_failures = 0
            if self.consecutive_successes >= self._successes_to_step_up:
                self.current_value = min(self._ceiling_value, self.current_value + self._step_up)
                self.consecutive_successes = 0
        else:
            self.consecutive_failures += 1
            self.consecutive_successes = 0
            if self.consecutive_failures >= self._failures_to_step_down:
                self.current_value = max(self._floor_value, self.current_value - self._step_down)
                self.consecutive_failures = 0


def next_alternating_value(last_value, last_date_str, today_str, choices):
    """ Deterministic part of Stage 3's own "same value within a calendar day, alternates across
    days" persisted side choice -- callers handle the separate "very first time ever" random-pick
    branch themselves (last_value is None), since there's nothing to unit-test about picking
    randomly from `choices`. Returns last_value unchanged if last_date_str == today_str (a
    same-day restart); otherwise returns the OTHER entry in `choices` (deterministically
    alternates, NOT a fresh random draw). `choices` must have exactly 2 distinct entries for "the
    other one" to be well-defined -- e.g. ('L', 'R'). """
    if last_date_str == today_str:
        return last_value
    return next(c for c in choices if c != last_value)


class QuiescenceStaircase(object):
    """ Tracks the quiescence-duration EXPONENTIAL DRAW's scale parameter (seconds). Frozen at
    100ms in Stage 1, and in Stage 2 until that stage's own movement-threshold staircase steps up
    at least once within a session (a one-way 'quiescence_unlocked' latch, persisted in
    StageState) -- staircasing then begins the NEXT session and continues uninterrupted through
    Stage 2/3/4: +25ms per 20 consecutive successful initiations (no reset during that trial's
    quiescence hold), -25ms per 5 consecutive resets, floor QUIESCENCE_FLOOR_S, ceiling
    STAGE234_QUIESCENCE_CEILING_S in Stages 2-3. Stage 4 (since 2026-12-04) passes
    successes_to_step_up=10, step_down=False and ceiling 0.55s (IBL): +25ms per 10 clean holds
    (+50ms since 2026-12-18, step_up_s=STAGE4_QUIESCENCE_STEP_UP_S), and a reset only breaks the
    streak, never lowers the hold. Same consecutive-counter/
    streak-reset shape as ThresholdStaircase above.
    A trial's actual quiescence duration is drawn fresh each trial by draw_quiescence_hold(current_s)
    -- current_s here is the distribution's scale parameter, not a fixed per-trial duration.

    Constructed fresh from persisted StageState each session, same round-trip convention as
    ThresholdStaircase. """

    def __init__(self, current_s, consecutive_successes=0, consecutive_failures=0,
                 ceiling_s=QUIESCENCE_CEILING_S,
                 successes_to_step_up=QUIESCENCE_SUCCESSES_TO_STEP_UP, step_down=True,
                 step_up_s=QUIESCENCE_STEP_UP_S):
        self.ceiling_s = ceiling_s
        self.successes_to_step_up = successes_to_step_up
        self.step_down = step_down
        self.step_up_s = step_up_s
        self.current_s = min(current_s, ceiling_s)
        self.consecutive_successes = consecutive_successes
        self.consecutive_failures = consecutive_failures

    def record_outcome(self, success):
        """ success=True if this trial's quiescence hold completed without a reset (a genuine
        clean initiation), False if at least one reset occurred during it. """
        if success:
            self.consecutive_successes += 1
            self.consecutive_failures = 0
            if self.consecutive_successes >= self.successes_to_step_up:
                self.current_s = round(min(self.ceiling_s, self.current_s + self.step_up_s), 6)
                self.consecutive_successes = 0
        else:
            self.consecutive_failures += 1
            self.consecutive_successes = 0
            if not self.step_down:
                self.consecutive_failures = 0
            elif self.consecutive_failures >= QUIESCENCE_FAILURES_TO_STEP_DOWN:
                self.current_s = round(max(QUIESCENCE_FLOOR_S, self.current_s - QUIESCENCE_STEP_DOWN_S), 6)
                self.consecutive_failures = 0


class WarmupGate(object):
    """ Stage 3-4's session-opening warm-up, gated on performance (spec B7, after Pinto et al.
    2018: >= 85% correct and <= 10% side bias) instead of a random 20-40 trials. At least n_min
    warm-up draws, then it ends as soon as the last `accuracy_window` responded warm-up trials are
    >= accuracy correct AND the % correct on left and right trials (over the last `bias_window`
    responded warm-up trials, both sides present) differ by <= max_bias; it ends anyway at n_max.
    next_is_warmup() once per fresh (non-repeat) draw; record() after each responded warm-up trial.
    exit_reason: None while running, then 'criterion' or 'cap'. """

    def __init__(self, n_min=20, n_max=60, accuracy=0.85, max_bias=0.10, accuracy_window=10,
                 bias_window=20):
        self.n_min, self.n_max = n_min, n_max
        self.accuracy, self.max_bias = accuracy, max_bias
        self.accuracy_window, self.bias_window = accuracy_window, bias_window
        self.n_drawn = 0
        self.outcomes = []          # (side, correct), responded warm-up trials
        self.exit_reason = None

    def record(self, side, correct):
        self.outcomes.append((side, bool(correct)))

    def criterion_met(self):
        recent = self.outcomes[-self.accuracy_window:]
        if len(recent) < self.accuracy_window:
            return False
        if sum(c for _, c in recent) / float(len(recent)) < self.accuracy:
            return False
        window = self.outcomes[-self.bias_window:]
        by_side = {s: [c for side, c in window if side == s] for s in ('L', 'R')}
        if not by_side['L'] or not by_side['R']:
            return False
        acc = {s: sum(v) / float(len(v)) for s, v in by_side.items()}
        return abs(acc['L'] - acc['R']) <= self.max_bias

    def next_is_warmup(self):
        if self.exit_reason is not None:
            return False
        if self.n_drawn >= self.n_max:
            self.exit_reason = 'cap'
        elif self.n_drawn >= self.n_min and self.criterion_met():
            self.exit_reason = 'criterion'
        if self.exit_reason is not None:
            return False
        self.n_drawn += 1
        return True


def stage4_gates_met(accuracy_aos, abort_rate, trial_count, trial_count_gate=200,
                     click_criterion_met=False, response_threshold_fraction=None,
                     quiescence_s=None):
    """ training_protocol.md Stage 4 (formerly "Stage 3" before a new Stage 3 -- tone-side
    association -- was inserted) advancement: >70% correct at gamma=+-1.0 (AOS), abort rate
    <20%, >200 trials/session. Unlike Stage 2's gate (stage2_simple_gates_met -- deliberately
    partial, since Stage 2's real criterion is a deferred statistical test), this covers Stage 4's
    ENTIRE doc-specified advancement criterion; no separate human-judgment component. Caller
    finishes Stage 4 on the first session that meets these (since 2026-12-04; it was three
    consecutive sessions). accuracy_aos/abort_rate must already exclude warmup/repeat trials (see
    stage4_clicks_direction.py's own trial classification) -- this function trusts its inputs,
    it doesn't re-derive them from raw trial data. Since 2026-12-18 (D3) Stage 4 passes its
    premature rate on main trials (PREMATURE_RATE_MAIN: cue/jitter aborts + pre_dot turns over
    main-trial attempts) as abort_rate.
    Since 2026-11-11 (spec A7) the session must also meet the click-weight criterion
    (choice_regression.py): accuracy alone can't show the animal is using the clicks.
    Since 2026-12-04 (former Stage 5 merged in) both staircases must also be at their finals: response
    threshold >= STAGE4_RESPONSE_THRESHOLD_FINAL_FRACTION and hold scale at
    STAGE4_QUIESCENCE_CEILING_S. None (not passed) fails the gate. trial_count >= the gate. """
    response_at_final = (response_threshold_fraction is not None and response_threshold_fraction
                         >= STAGE4_RESPONSE_THRESHOLD_FINAL_FRACTION - 1e-9)
    quiescence_at_final = (quiescence_s is not None
                           and quiescence_s >= STAGE4_QUIESCENCE_CEILING_S - 1e-9)
    return (accuracy_aos > STAGE4_ACCURACY_GATE and abort_rate < STAGE4_ABORT_RATE_GATE
            and trial_count >= trial_count_gate and bool(click_criterion_met)
            and response_at_final and quiescence_at_final)

