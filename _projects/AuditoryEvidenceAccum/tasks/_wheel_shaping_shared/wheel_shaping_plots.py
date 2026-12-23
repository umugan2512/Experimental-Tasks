# !/usr/bin/python3
# -*- coding: utf-8 -*-
"""
Live-updating matplotlib window for the wheel-shaping stages (training_protocol.md Stages 1-4) --
originally scoped to what Stage 1/2 alone needed (no correct-side concept existed yet, so
poisson_clicks_test/live_plots_lookback.py's side-bias/remedial/circuit-breaker panels were all
irrelevant); Stage 3/4's own side-bias/debiasing panel (see "Extended for Stage 3/4" below) is the
one of those that became relevant once a real correct-side debiasing rule existed here too --
remedial/circuit-breaker panels are still Tests-only, no equivalent concept exists in Stage 3/4.
Deliberately not placed under poisson_clicks_test/ or _shared/ -- this is shared *within the
wheel-shaping stages only*, same "shared within this paradigm only, not generic enough for
_shared/" placement convention CLAUDE.md documents for poisson_clicks_test/ itself.

**Deliberately pruned to only the panels worth eyeballing live** -- anything whose information is
already inferable from another panel shown (or is more of a post-hoc/technical sanity check than a
live training-progress signal) was cut; the full data is still in the session CSV/struct export
either way, so nothing is lost, just not duplicated on screen. Panels: a movement raster (the doc's
own advancement criterion is about the SHAPE of this distribution -- bimodal, velocity-separated --
so this is the panel actually worth eyeballing, and its own outcome-colored dots already convey the
outcome mix that a separate tally panel would only restate), a progress/staircase-state panel
(persistent bars, same pattern as live_plots_lookback.py's disengagement panel, now also annotated
with each value's PREVIOUS session's ending value so day-over-day movement is visible without
cross-referencing -- state that's genuinely not visible anywhere else), (Stage 2 only) the rolling
direction ratio with its 30-70% withhold band (the actual mechanism driving reward withholding,
not otherwise visible), a reward-aligned lick raster, and a session-wide lick timeline -- the last
two mirror poisson_clicks_test/live_plots_lookback.py's own two lick panels exactly (adapted, not
imported -- see below), and are kept unconditionally regardless of the pruning above.

Movement raster and both lick panels use persistent artists (set_offsets()/incremental
eventplot+scatter), not clear-and-replot -- same "only touch what changed" principle CLAUDE.md
flags for any panel that grows for a whole session (confirmed elsewhere in this project: cla()+
replot every trial grows from ~0.8s to ~2.3s per redraw over 150 trials); the lick-panel persistent-
artist pattern is copied directly from live_plots_lookback.py's own already-optimized
`_redraw_reward_lick_raster()`/`_redraw_session_lick()`. The progress bars stay cheap cla()+redraw,
matching how even the fully-optimized live_plots_lookback.py still does this for its own
low-cardinality bar panels -- not a bottleneck at that scale.

`_style_axes()`/`_capped_figsize()` below are deliberately local copies of the identically-named
helpers in Tests/tasks/poisson_clicks_test/live_plots.py, not a cross-project import -- this is the
real, ongoing project and shouldn't depend on the bench-test one (the "moving to real protocols"
point of this whole module), and both helpers are small/stable enough that the duplication cost is
lower than that coupling.

Extended for Stage 3/4 (training_protocol.md Revision 2) with panels those stages actually need
that Stage 1/2 have no use for -- a rolling-accuracy line with warmup/repeat trials visually
distinguished from the advancement-relevant 'main' subset (the primary "is it working" signal), a
session-engagement indicator (against the same consecutive-abort/no-initiation thresholds the task
script itself uses to end a session -- the live "should I keep this session running" signal; since
2026-11-16 these are rows of the progress checklist, not a panel of their own), a
side-bias/debiasing panel (this trial's own P(right) target from the task script's
debiasing.next_side_after_error() rule, plus a rolling empirical R-fraction of the actual draws --
adapted, not ported, from live_plots_lookback.py's own three-line "sidebias" panel, since Stage 3/4's
debiasing mechanism computes a per-trial target rather than a continuous recency-weighted one, see
add_trial()'s own p_right_target docstring), and -- Stage 4 only -- a dual-staircase progress panel
highlighting which of response-threshold/quiescence is this session's Tag-B-selected active one.
A click raster, abort-by-epoch tally, and correct/incorrect response-time histogram were built and
then deliberately pruned -- all three are lower-priority technical/post-hoc detail (click timing is
audible live and fully logged per-trial in CLICK_TIMES_L/R regardless; abort epoch is logged in
ABORT_EPOCH and the engagement panel already surfaces the coarser "is aborting a problem at all"
signal via its consecutive-abort count; response latency distribution is a post-hoc analysis
question, not something that should change what a bench tester does mid-session) rather than a
live "is training going well" signal like the panels that remain.
"""
import time
from collections import deque

import matplotlib.pyplot as plt
from matplotlib.collections import LineCollection

import choice_regression   # Stage 3/4's click-weight criterion, refit live
import stage3_scaffold     # Stage 3's qualifying thresholds and fade steps, for the checklist
import staircase   # for Stage 4's own target constants (STAGE4_RESPONSE_THRESHOLD_FINAL_FRACTION/
                    # QUIESCENCE_CEILING_S/QUIESCENCE_FLOOR_S), so the progress panel's fractions
                    # match the task script's own advancement gate exactly rather than a second,
                    # separately-maintained copy of the same numbers.


def _legend_above(ax, ncol, fontsize=6):
    """ A legend in its own strip between the title and the plot (give the title pad=12), so it
    never covers data at any window size. """
    ax.legend(loc='lower center', bbox_to_anchor=(0.5, 1.0), ncol=ncol, fontsize=fontsize,
              frameon=False, borderaxespad=0.1, handlelength=1.5, columnspacing=1.0)


def _style_axes(ax):
    """ Despine (drop top/right borders) + soften remaining spines + light horizontal-only
    gridlines -- called after every ax.cla(), which resets spine visibility each time. """
    ax.spines['top'].set_visible(False)
    ax.spines['right'].set_visible(False)
    ax.spines['left'].set_color('#444444')
    ax.spines['bottom'].set_color('#444444')
    ax.grid(axis='y', alpha=0.25, linewidth=0.6)
    ax.set_axisbelow(True)


def _capped_figsize(desired_w_in, desired_h_in, margin_px=80, width_fraction=0.5):
    """ Targets `width_fraction` (default half) of the actual screen's own width -- queried via a
    throwaway Tk root, works regardless of which matplotlib backend (Tk or Qt) actually drives the
    persistent window -- scaling height to match, via (desired_h_in/desired_w_in), the mosaic's own
    natural aspect ratio (so panel proportions stay right at any width). If that height would still
    overflow the screen's available height (minus a small margin for window chrome/taskbar), both
    dimensions are shrunk further, preserving the same aspect ratio, until the whole figure fits
    vertically too -- fitting on screen always wins over hitting the exact width target. Falls back
    to the desired size unscaled if screen geometry can't be determined (e.g. headless). """
    try:
        import tkinter as tk
        root = tk.Tk()
        root.withdraw()
        screen_w_px, screen_h_px = root.winfo_screenwidth(), root.winfo_screenheight()
        root.destroy()
    except Exception:
        return desired_w_in, desired_h_in
    dpi = plt.rcParams['figure.dpi']
    max_w_in = max((screen_w_px - margin_px) / dpi, 1.0)
    max_h_in = max((screen_h_px - margin_px) / dpi, 1.0)

    target_w_in = min((screen_w_px * width_fraction) / dpi, max_w_in)
    aspect = desired_h_in / float(desired_w_in)
    target_h_in = target_w_in * aspect
    if target_h_in > max_h_in:
        scale = max_h_in / target_h_in
        target_w_in *= scale
        target_h_in *= scale
    return target_w_in, target_h_in


OUTCOME_COLORS = {
    'Rewarded': 'tab:green',
    'Withheld': 'tab:orange',
    'NoMovement': 'tab:gray',
    # Stage 3/4's own outcome vocabulary (a real 2AFC choice, unlike Stage 1/2's shaping-only set)
    'Reward': 'tab:green',
    'NoReward': 'tab:red',
    'NoResponse': 'tab:gray',
    'Abort': 'tab:purple',
}
SIDE_COLORS = {'L': 'tab:blue', 'R': 'tab:red'}
LICK_COLOR = 'tab:cyan'
FIRST_LICK_COLOR = 'tab:pink'
TRIAL_TYPE_MARKERS = {'main': 'o', 'warmup': '^', 'repeat': 's', 'correction': 'D'}
CLICK_Z_REFIT_EVERY = 10   # responded main trials between live click-weight refits

# Stage 3/4's whole-session outcome-percentage bars -- a fixed 4-category vocabulary (not the same
# as OUTCOME_COLORS' raw per-protocol outcome strings above), one bar order/coloring used
# consistently regardless of which of 'Reward'/'NoReward'/'NoResponse'/'Abort' produced it.
_OUTCOME4_ORDER = ['correct', 'incorrect', 'no_response', 'abort']
_OUTCOME4_LABELS = {'correct': 'Correct', 'incorrect': 'Incorrect', 'no_response': 'No resp.',
                     'abort': 'Abort'}
_OUTCOME4_COLORS = {'correct': 'tab:green', 'incorrect': 'tab:red', 'no_response': 'tab:gray',
                     'abort': 'tab:purple'}

# Display-only reference matching stage3/4's own VAR_CONSECUTIVE_ABORT_LIMIT -- not imported from
# either task script (this module has no dependency on either), so kept as its own constant; if
# that VAR_ is ever retuned, update this one too.
_ENGAGEMENT_ABORT_LIMIT_DISPLAY = 20
_ENGAGEMENT_NO_CHOICE_S_DISPLAY = 300   # VAR_NO_CHOICE_TIMEOUT_S, same caveat (2026-12-18; was 10
                                        # timeouts in a row)
_ENGAGEMENT_NO_INIT_S_DISPLAY = 300     # VAR_NO_INIT_TIMEOUT_S (180 until 2026-12-18)

# Stage 3-4 click raster. The correct turn is AWAY from the click side on this rig: clicks on R
# are rewarded by the negative rotary crossing, clicks on L by the positive one (REWARDED_EVENT in
# stage3_tone_side_association.py, rewarded_event in stage4). Re-check it there if the
# rig's wiring changes.
CORRECT_TURN_SIGN = {'R': u'\u2212', 'L': '+'}
CLICK_RASTER_ROWS = 15
CLICK_RASTER_MAX_S = 6.0   # x range cap; Stage 3's tail runs until the crossing
_CLICK_RASTER_MARKS = {'correct': u'\u2713', 'incorrect': u'\u2717', 'abort': 'ab',
                       'no_response': u'\u2013'}
_CLICK_COLORS = {'L': 'tab:blue', 'R': 'tab:orange'}

# Display-only reference for the Stage 1 gain-progress bar (see _redraw_progress()) -- matches
# stage1_wheel_shaping.py's own VAR_GAIN_INITIAL_MULT (training_protocol.md's stated "~2x final").
# Not used by the actual decay logic (staircase.decay_gain()), which needs no such reference.
GAIN_INITIAL_MULT_DISPLAY_REF = 2.0


class WheelShapingPlots(object):

    def __init__(self, stage, threshold_final_deg, prev_session_values=None, session_status=None,
                 reward_ul=None, embed=False, headless=False):
        """
        :param int stage: 1, 2, 3 or 4 -- controls which panels are meaningful. Stage 1 has no
            direction-ratio withholding and a fixed threshold/decaying gain instead of a staircase.
            Stage 3/4 are a real 2AFC choice (correct/incorrect/abort exist) with clicks -- a
            structurally different panel set from Stage 1/2's shaping-only one, see the new
            mosaic below. Stage 3 (tone-side association) fixes the side for the whole session;
            Stage 4 (formerly "Stage 3") ramps click level, runs per-trial sides and (since
            2026-12-04, when the former Stage 5 was merged in) the response-threshold and hold staircases.
        :param float threshold_final_deg: the FINAL (Stage 3+) movement threshold, used to draw the
            raster's y-axis in real degrees and to express the progress panel's threshold bar as a
            fraction of this value.
        :param dict prev_session_values: this session's own STARTING values (i.e. where the LAST
            session left off), e.g. {'threshold_deg': 7.0, 'iti_s': 0.5, 'gain_mult': 1.8} -- the
            caller already has these loaded from StageState before this session's own trials can
            change them. Shown as an annotation on the progress panel so day-over-day movement is
            visible without cross-referencing the state file. Keys not present are simply not
            annotated (e.g. Stage 1 has no 'iti_s').
        :param dict session_status: Stage 3/4 only -- static-for-the-whole-session display info
            the progress panel can't derive from prev_session_values/add_trial() alone:
            {'in_trial_threshold_deg': 10.0} (Stage 3-4, the in-trial abort threshold in force),
            {'stage2_day', 'day_start_rule', 'prev_day_peak_deg', 'direction_sigma'} (Stage 2),
            {'fade_step', 'p_corr', 'tail_mode', 'asym_step'} (Stage 3's fade schedule),
            {'click_attenuated': True} (Stage 3/4, whether the clicks are still -6dB),
            {'quiescence_s': 0.25} (Stage 4, the hold scale at session start).
        :param float reward_ul: this session's own VAR_REWARD_UL (constant for the whole session,
            same as threshold_final_deg) -- used only to show total CONSUMED water (reward_ul times
            the count of rewarded trials with at least one lick registered, not merely delivered)
            in the reward-aligned lick raster's own title. None (the default) just omits that part
            of the title.
        :param bool embed: False (default, used by every real stage script -- unchanged behavior)
            builds the figure via plt.subplot_mosaic(), which always creates its own top-level
            window via pyplot's global figure manager. True builds a bare matplotlib Figure
            directly (never registered with pyplot at all, so no window is ever created) and
            exposes it as `self.canvas` (a FigureCanvasQTAgg) for the caller to embed into its own
            Qt layout -- used by run_session.py's own integrated live view instead of letting this
            open as a separate popup window.
        """
        self._stage = stage
        self._threshold_final_deg = threshold_final_deg
        self._prev_session_values = prev_session_values or {}
        self._session_status = session_status or {}
        self._reward_ul = reward_ul

        self._trial_idx = []
        self._magnitude_deg = []
        self._side_colors = []
        self._direction_ratio_series = []

        self._cur_threshold_deg = None
        self._cur_gain_mult = None
        self._cur_iti_s = None
        self._session_trial_count = 0

        # Staircase trajectory panel (Stage 2/3/4 only) -- one entry per trial, aligned 1:1 with
        # self._trial_idx (None for a trial/stage that didn't pass that particular value, filtered
        # out at redraw time rather than ever interpolated/guessed).
        self._threshold_deg_series = []
        self._iti_s_series = []
        self._stim_duration_s_series = []   # Stage 3/4 only
        self._quiescence_s_series = []      # Stage 2-4 hold scale

        self._total_lick_count = 0
        self._all_lick_times = []
        self._all_first_lick_times = []
        self._reward_lick_rows = []      # list of lick-time lists (relative to reward), one per
                                          # rewarded trial so far -- mirrors live_plots.py's own
        self._lickraster_rendered_n = 0

        # --- Stage 3/4 only, from here down -----------------------------------------------------
        self._accuracy_trial_idx = []
        self._accuracy_values = []       # 1.0/0.0 per MAIN trial, for the rolling-mean line
        self._accuracy_rolling = []
        self._accuracy_marker_idx = {t: [] for t in TRIAL_TYPE_MARKERS}
        self._accuracy_marker_val = {t: [] for t in TRIAL_TYPE_MARKERS}
        # Progress-panel tallies (every stage) and the live click-weight fit (Stage 3/4).
        self._rewarded_count = 0
        self._withheld_count = 0
        self._turns = {'L': 0, 'R': 0}
        self._main_responded = 0
        self._main_attempts = 0          # Stage 3/4 gates: premature on main trials
        self._main_aborts = 0
        self._main_correct = 0
        self._main_responded_g1 = 0      # Stage 4 (2026-12-23): the gate's accuracy is on gamma-1
        self._main_correct_g1 = 0        # main trials; gamma None (older sessions) counts as 1
        self._cur_day_water_ul = None
        self._cur_quiescence_s = None
        self._warmup_ended_at = None
        self._warmup_gate = staircase.WarmupGate()   # mirror of the task's (same defaults), fed
                                                      # its warm-up trials, for the checklist
        self._choice_trials = []
        self._click_fit = None
        self._click_z_series = []        # (trial, z) at each refit
        # click raster: (trial, side, outcome4 key, trial type, left times, right times, stop)
        self._click_rows = deque(maxlen=CLICK_RASTER_ROWS)
        self._e_series = []              # (trial, e_right, e_left), Hu debiaser (Stage 3-4)
        self._consecutive_aborts = 0
        self._last_choice_time_s = None      # wall time of the last L/R choice (timeouts/aborts don't
        self._time_since_last_choice_s = None   # reset it), as the task's VAR_NO_CHOICE_TIMEOUT_S
        self._last_trial_time_s = None
        self._time_since_last_trial_s = None
        self._cur_in_trial_threshold_deg = self._session_status.get('in_trial_threshold_deg')

        # Side-bias/debiasing panel -- the equivalent of poisson_clicks_test/live_plots_lookback.py's
        # own "sidebias" panel, absent here until now (this module's own docstring used to call it
        # "irrelevant... no correct-side concept until Stage 3" -- true when only Stage 1/2 existed,
        # no longer true now that Stage 3/4 have a real correct-side debiasing rule). Adapted, not
        # ported: Stage 3/4's actual mechanism (debiasing.next_side_after_error(), a binary
        # repeat-after-error rule) computes a per-trial TARGET probability rather than
        # live_plots_lookback.py's continuous recency-weighted one, so only two lines are plotted
        # (target P(right) for the draw, and a rolling empirical R-fraction of the actual draws --
        # computed here from `side`, not passed in) instead of that module's three.
        self._sidebias_trial_idx = []
        self._p_right_target_series = []
        self._side_history = []          # raw 'L'/'R' per trial, for the rolling empirical fraction
        self._recent_right_frac_series = []

        # Whole-session outcome-percentage bars (correct/incorrect/no-response/abort) -- a coarser,
        # whole-session-total complement to the accuracy panel's rolling-window trend (which only
        # covers correct/incorrect and says nothing about no-response/abort rates).
        self._outcome4_counts = {'correct': 0, 'incorrect': 0, 'no_response': 0, 'abort': 0}

        # Psychometric curve: P(chose right) vs. signed click-count evidence (trial_clicks['
        # realized_delta'], i.e. n_right-n_left) -- only for trials with a genuine L/R response
        # (Reward/NoReward), not Abort/NoResponse. Stage 3/4 currently only ever presents 'AOS'
        # (fully one-sided) trials, so the sign always matches the presented side and only the
        # click COUNT varies trial-to-trial (Poisson) -- still a real, informative x-axis, and this
        # panel is written difficulty-level-agnostic so it stays useful once later stages add
        # graded difficulties.
        self._psychometric_points = []   # list of (click_diff, chose_right) tuples

        # Reaction time (go-cue to threshold-crossing), split by correct/incorrect -- restored per
        # explicit request after an earlier pruning pass removed it; kept small/non-full-width now.
        self._reaction_times_correct = []
        self._reaction_times_incorrect = []

        # Only the raster and the two lick panels grow/need to be read across a whole session's
        # trial range -- everything else (bars, small tallies, per-trial-type rolling lines) is
        # legible at half width, so only those three span both columns. height_ratios keeps small
        # bar/text panels visually compact instead of stretching to match a full-width row's default
        # height, which is what made the previous layout feel unaligned/oversized for its content.
        if stage in (3, 4, 5):
            mosaic = [['raster', 'raster'],
                      ['progress', 'progress'],
                      ['percent_outcome', 'psychometric'],
                      ['accuracy', 'sidebias'],
                      ['reaction_time', 'reward_licks'],
                      ['staircase_trajectory', 'click_raster'],
                      ['lick_timeline', 'lick_timeline']]
            height_ratios = [2.2, 1.5, 1.0, 1.1, 1.1, 1.4, 0.9]
        elif stage == 2:
            # Each label's cells must form one contiguous rectangle (subplot_mosaic's own
            # requirement).
            mosaic = [['raster', 'raster'],
                      ['progress', 'direction_ratio'],
                      ['staircase_trajectory', 'staircase_trajectory'],
                      ['reward_licks', 'reward_licks'],
                      ['lick_timeline', 'lick_timeline']]
            height_ratios = [2.2, 1.2, 0.9, 1.3, 1.0]
        else:
            mosaic = [['raster', 'raster'],
                      ['progress', 'progress'],
                      ['reward_licks', 'reward_licks'],
                      ['lick_timeline', 'lick_timeline']]
            height_ratios = [2.2, 1.1, 1.3, 1.0]

        self._embed = embed
        # headless: keep accumulating data but never draw. Stage scripts launched from
        # run_session.py pass it -- that dashboard draws its own copy from the CSV, this figure is
        # never shown, and its deferred draw_idle() redraw (~200ms here, more on the rig) used to
        # run inside the first dot.pump() of the next trial, delaying the dot by 300-470ms.
        self._headless = headless
        # Stage 2/3/4 each get one extra row now (the new staircase-trajectory panel) -- Stage 1
        # doesn't, since it has no within-session, per-trial staircase at all (its own
        # threshold/gain change once per QUALIFYING SESSION, constant within any one session, so
        # a within-session trajectory would just be a flat, uninformative line).
        if stage in (3, 4, 5):
            figsize = (11, 15.5)
        elif stage == 2:
            figsize = (10, 12.5)
        else:
            figsize = (10, 11)
        # constrained_layout instead of a one-time tight_layout() call -- handles the mixed
        # panel sizes/legends/titles here far more robustly (recomputes automatically on every
        # redraw as content changes, e.g. a legend appearing once data exists), which is what was
        # actually causing the previous layout to look unaligned/inconsistently sized.
        if embed:
            # A bare Figure + FigureCanvasQTAgg, built directly rather than via plt.subplot_mosaic()
            # -- never registered with pyplot's own global figure manager, so pyplot never creates
            # a top-level window for it at all (that window is what plt.subplot_mosaic() always
            # creates, and is exactly what a real stage script wants -- just not this embedded
            # caller). self.canvas is the caller's own hook to embed into its own Qt layout.
            from matplotlib.figure import Figure
            from matplotlib.backends.backend_qt5agg import FigureCanvasQTAgg
            self._fig = Figure(figsize=figsize, constrained_layout=True)
            self._axes = self._fig.subplot_mosaic(mosaic, gridspec_kw={'height_ratios': height_ratios})
            self.canvas = FigureCanvasQTAgg(self._fig)
        else:
            plt.ion()
            self._fig, self._axes = plt.subplot_mosaic(
                mosaic, figsize=_capped_figsize(*figsize),
                gridspec_kw={'height_ratios': height_ratios}, constrained_layout=True)
            try:
                self._fig.canvas.manager.set_window_title(
                    'Wheel shaping -- Stage {0} live plots'.format(stage))
            except Exception:
                pass
            self.canvas = None

        self._setup_raster_axes()
        self._setup_progress_axes()
        self._setup_reward_licks_axes()
        self._setup_lick_timeline_axes()
        if stage == 2:
            self._setup_direction_ratio_axes()
        if stage in (3, 4, 5):
            self._setup_accuracy_axes()
            self._setup_sidebias_axes()
            self._setup_percent_outcome_axes()
            self._setup_psychometric_axes()
            self._setup_reaction_time_axes()
            self._setup_click_raster_axes()
        if stage in (2, 3, 4, 5):
            self._setup_staircase_trajectory_axes()
        self._redraw()

    # --- data intake -------------------------------------------------------------------------------

    def _fit_clicks(self):
        """ The click-weight fit as the task makes it: Stage 4 on the cue's click difference
        (2026-12-23, B4) when every responded trial has one, Stage 3 on the side (+-1). """
        if self._stage == 4 and all(t.get('click_diff') is not None for t in self._choice_trials):
            return choice_regression.fit_choice_regression(self._choice_trials, stim_key='click_diff')
        return choice_regression.fit_choice_regression(self._choice_trials)

    def add_trial(self, side, magnitude_deg, threshold_deg, outcome, gain_mult=None, iti_s=None,
                   direction_ratio=None, lick_times_abs=None, reward_time_abs=None,
                   trial_type=None, in_trial_threshold_deg=None, p_right_target=None,
                   response_time_s=None, click_diff=None, stim_duration_s=None,
                   quiescence_s=None, day_water_ul=None, e_right=None, e_left=None,
                   click_times_l=None, click_times_r=None, click_stop_s=None, turn_sign=None,
                   gamma=None):
        """ Call once per trial. side='L'/'R' (whichever direction the movement was, even if
        below threshold -- use the larger-magnitude direction for a NoMovement trial); magnitude_deg
        is the signed peak displacement that trial; outcome is 'Rewarded'/'Withheld'/'NoMovement'
        (Stage 1/2) or 'Reward'/'NoReward'/'NoResponse'/'Abort' (Stage 3/4); threshold_deg is that
        trial's own (possibly staircase-updated) threshold. gain_mult (Stage 1) / direction_ratio
        (Stage 2) are stage-specific, pass whichever applies.

        lick_times_abs: this trial's own Port1In event times, in absolute session-elapsed seconds
        (same basis as WHEEL_POS logging) -- feeds the full-session lick timeline, same convention
        as live_plots.py's add_trial_licks(). reward_time_abs: this trial's own absolute
        reward-delivery time, required only when outcome is a reward outcome -- feeds the
        reward-aligned lick raster.

        Stage 3/4 only, all optional: trial_type ('main'/'warmup'/'repeat') -- feeds the accuracy
        line's marker style and excludes non-'main' trials from the rolling-accuracy/advancement
        computation shown here (the task script's own advancement gate is the authority, this is
        display only). in_trial_threshold_deg -- if given (and different from the previous call),
        redraws the raster's extra abort-threshold reference lines. p_right_target -- this trial's
        own P(right) the task script's side-draw actually used
        (0.5 for a fresh coin flip, or debiasing.VAR_DEBIAS_REPEAT_PROB/its complement when biased
        toward/away from repeating the previous error's side) -- feeds the side-bias panel, along
        with `side` itself for the rolling empirical R-fraction. Called for EVERY trial including
        Abort (an abort still had a side presented/drawn), unlike most other Stage 3/4-only
        parameters above which only apply to trials that reach a real response. response_time_s
        (go-cue to threshold-crossing, only for a genuine Reward/NoReward response) -- feeds the
        correct/incorrect reaction-time panel. click_diff (signed click-count evidence for this
        trial, e.g. trial_clicks['realized_delta'] = n_right-n_left, only for a genuine
        Reward/NoReward response) -- feeds the psychometric curve, paired internally with whether
        the response was actually to the right (derived from side+outcome, not a separate
        parameter). stim_duration_s (Stage 3/4 only) / quiescence_s (Stage 4 only; the former Stage 5) -- this
        trial's own CURRENT staircase.BoundedStaircase/QuiescenceStaircase value, feeds the
        staircase-trajectory panel alongside threshold_deg/iti_s (Stage 2/3/4 all feed that
        panel from whichever of these four values apply to that stage). quiescence_s is also the
        Stage 2 quiescence scale. day_water_ul (Stage 1/2): water consumed today so far, for the
        progress panel. e_right/e_left (Stage 3-4): the Hu debiaser's error rates, for the
        side-bias panel. click_times_l/click_times_r (Stage 3-4, every trial, aborts included):
        the trial's click times in seconds from cue onset (CLICK_TIMES_L/R), for the click raster.
        click_stop_s: when the clicks stopped (Stage 3's CLICK_STOP_S, else the abort or wheel
        crossing), same zero; clicks after it weren't heard and aren't drawn.
        turn_sign (Stage 3/4, -1/+1): the rotary sign of the crossing that ended the trial; the
        movement raster then plots magnitude_deg at that sign (where the wheel went, wrong turns
        included), in the same sign convention as the click raster's labels. None: by `side`.
        """
        self._session_trial_count += 1
        self._trial_idx.append(self._session_trial_count)
        if turn_sign is not None:
            signed_mag = turn_sign * abs(magnitude_deg)
        else:
            signed_mag = magnitude_deg if side == 'R' else -magnitude_deg
        self._magnitude_deg.append(signed_mag)
        self._side_colors.append(OUTCOME_COLORS.get(outcome, 'gray'))

        self._cur_side = side
        self._cur_threshold_deg = threshold_deg
        self._cur_gain_mult = gain_mult
        self._cur_iti_s = iti_s
        self._threshold_deg_series.append(threshold_deg)
        self._iti_s_series.append(iti_s)
        self._stim_duration_s_series.append(stim_duration_s)
        self._quiescence_s_series.append(quiescence_s)
        if direction_ratio is not None:
            self._direction_ratio_series.append(direction_ratio)
        if day_water_ul is not None:
            self._cur_day_water_ul = day_water_ul
        if quiescence_s is not None:
            self._cur_quiescence_s = quiescence_s
        if outcome in ('Rewarded', 'Reward'):
            self._rewarded_count += 1
        elif outcome == 'Withheld':
            self._withheld_count += 1
        if outcome in ('Rewarded', 'Withheld') and side in self._turns:
            self._turns[side] += 1
        if in_trial_threshold_deg is not None:
            self._cur_in_trial_threshold_deg = in_trial_threshold_deg

        lick_times_abs = lick_times_abs or []
        self._total_lick_count += len(lick_times_abs)
        self._all_lick_times.extend(lick_times_abs)
        if lick_times_abs:
            self._all_first_lick_times.append(min(lick_times_abs))
        if outcome in ('Rewarded', 'Reward') and reward_time_abs is not None:
            self._reward_lick_rows.append([t - reward_time_abs for t in lick_times_abs])

        if self._stage in (3, 4, 5):
            row = self._session_trial_count

            if outcome == 'Abort':
                self._consecutive_aborts += 1
            else:
                self._consecutive_aborts = 0

            outcome4_key = {'Reward': 'correct', 'NoReward': 'incorrect',
                             'NoResponse': 'no_response', 'Abort': 'abort'}.get(outcome)
            if outcome4_key is not None:
                self._outcome4_counts[outcome4_key] += 1

            ttype0 = trial_type or 'main'
            if ttype0 == 'main':
                self._main_attempts += 1
                if outcome == 'Abort':
                    self._main_aborts += 1
            if ttype0 == 'main' and self._warmup_ended_at is None:
                self._warmup_ended_at = row
            if ttype0 == 'warmup':   # as the task: one draw per warm-up trial, record if responded
                self._warmup_gate.n_drawn += 1
                if outcome in ('Reward', 'NoReward'):
                    self._warmup_gate.record(side, outcome == 'Reward')
            if outcome in ('Reward', 'NoReward'):
                choice = side if outcome == 'Reward' else ('L' if side == 'R' else 'R')
                self._choice_trials.append({'choice': choice, 'stim': side,
                                            'rewarded': outcome == 'Reward', 'fit': ttype0 == 'main',
                                            'click_diff': click_diff})
                if ttype0 == 'main':
                    self._main_responded += 1
                    self._main_correct += outcome == 'Reward'
                    if gamma is None or abs(float(gamma)) >= 1.0:
                        self._main_responded_g1 += 1
                        self._main_correct_g1 += outcome == 'Reward'
                    if self._stage in (3, 4) and self._main_responded % CLICK_Z_REFIT_EVERY == 0:
                        self._click_fit = self._fit_clicks()
                        if self._click_fit is not None:
                            self._click_z_series.append((row, self._click_fit['z_click']))
            if e_right is not None and e_left is not None:
                self._e_series.append((row, e_right, e_left))
            if click_times_l is not None and click_times_r is not None:
                heard = (lambda ts: [t for t in ts if click_stop_s is None or t < click_stop_s])
                self._click_rows.append((row, side, outcome4_key, ttype0, heard(click_times_l),
                                         heard(click_times_r), click_stop_s))

            if p_right_target is not None:
                self._sidebias_trial_idx.append(row)
                self._p_right_target_series.append(
                    p_right_target if ttype0 in ('main', 'warmup') else float('nan'))
                self._side_history.append(side)
                window = self._side_history[-20:]
                self._recent_right_frac_series.append(
                    sum(1 for s in window if s == 'R') / float(len(window)))

            if response_time_s is not None:
                if outcome == 'Reward':
                    self._reaction_times_correct.append(response_time_s)
                elif outcome == 'NoReward':
                    self._reaction_times_incorrect.append(response_time_s)

            if click_diff is not None and outcome in ('Reward', 'NoReward'):
                chose_right = (side == 'R') if outcome == 'Reward' else (side == 'L')
                self._psychometric_points.append((click_diff, chose_right))

            correct = 1.0 if outcome == 'Reward' else (0.0 if outcome == 'NoReward' else None)
            ttype = trial_type or 'main'
            if correct is not None and ttype == 'main':
                self._accuracy_trial_idx.append(row)
                self._accuracy_values.append(correct)
                window = self._accuracy_values[-20:]
                self._accuracy_rolling.append(sum(window) / float(len(window)))
            if correct is not None:
                self._accuracy_marker_idx[ttype if ttype in TRIAL_TYPE_MARKERS else 'main'].append(row)
                self._accuracy_marker_val[ttype if ttype in TRIAL_TYPE_MARKERS else 'main'].append(
                    correct)

            now = time.time()
            if self._last_trial_time_s is not None:
                self._time_since_last_trial_s = now - self._last_trial_time_s
            self._last_trial_time_s = now
            if outcome in ('Reward', 'NoReward') or self._last_choice_time_s is None:
                self._last_choice_time_s = now
            self._time_since_last_choice_s = now - self._last_choice_time_s

        self._redraw()

    # --- raster (persistent scatter) ----------------------------------------------------------------

    def _setup_raster_axes(self):
        ax = self._axes['raster']
        self._raster_scatter = ax.scatter([], [], s=14, c=[])
        self._raster_threshold_pos = ax.axhline(0, color='k', linestyle=':', linewidth=0.8)
        self._raster_threshold_neg = ax.axhline(0, color='k', linestyle=':', linewidth=0.8)
        ax.axhline(0, color='#888888', linewidth=0.6)
        if self._stage in (3, 4, 5):
            # Stage 3/4 only: a second, TIGHTER pair of reference lines for the in-trial
            # (cue-abort) threshold, distinct from the (looser) response/choice threshold the
            # first pair above already draws -- so it's visible at a glance how close excursions
            # are running to the abort boundary vs. the actual choice boundary.
            self._raster_intrial_pos = ax.axhline(
                0, color='tab:purple', linestyle='--', linewidth=0.8, alpha=0.7)
            self._raster_intrial_neg = ax.axhline(
                0, color='tab:purple', linestyle='--', linewidth=0.8, alpha=0.7)
        ax.set_xlabel('trial')
        if self._stage in (3, 4, 5):
            ax.set_ylabel(u'turn, rotary sign (deg; \u2212 moves the dot right)', fontsize=8)
        else:
            ax.set_ylabel('signed peak movement (deg)')
        ax.set_title('Movement raster (watch for bimodality)')
        _style_axes(ax)

    def _redraw_raster(self, ax):
        if not self._trial_idx:
            return
        offsets = list(zip(self._trial_idx, self._magnitude_deg))
        self._raster_scatter.set_offsets(offsets)
        self._raster_scatter.set_color(self._side_colors)
        if self._cur_threshold_deg is not None:
            self._raster_threshold_pos.set_ydata([self._cur_threshold_deg] * 2)
            self._raster_threshold_neg.set_ydata([-self._cur_threshold_deg] * 2)
        if self._stage in (3, 4, 5) and self._cur_in_trial_threshold_deg is not None:
            self._raster_intrial_pos.set_ydata([self._cur_in_trial_threshold_deg] * 2)
            self._raster_intrial_neg.set_ydata([-self._cur_in_trial_threshold_deg] * 2)
        ax.set_xlim(0, max(10, self._trial_idx[-1] + 1))
        y_span = max(self._threshold_final_deg, max(abs(m) for m in self._magnitude_deg)) * 1.1
        ax.set_ylim(-y_span, y_span)

    # --- progress / staircase state (persistent bars, mirrors live_plots_lookback.py's style) ------

    _PROGRESS_LABELS = {
        1: ['rewarded/100', 'threshold/20% cap', 'gain -> 2.0x', 'L/R balance', 'water today'],
        2: ['trials/100', 'threshold/35deg', 'ITI/1.5s', 'withheld (<20%)', 'quiescence/0.25s'],
    }
    _CHECKLIST_ROWS = 10   # Stage 3-4 checklist: rows per column (two columns)
    _CHECKLIST_COLORS = {'ok': 'tab:green', 'no': 'tab:red', 'head': 'black', 'info': 'dimgray'}

    def _setup_progress_axes(self):
        """ Stage 1/2: one bar per number the stage's own advancement or health check uses, each
        scaled so 1.0 (the dashed line) is its target; green once met, orange when a
        must-stay-below value is over its limit. Stage 3-4: a checklist instead (2026-11-16, the
        bars were unreadable): each row is a check the task itself makes, its value now, its target
        and whether it's met -- the warm-up, then what the session needs to qualify. """
        ax = self._axes['progress']
        if self._stage in (3, 4, 5):
            ax.axis('off')
            n = self._CHECKLIST_ROWS
            self._checklist_texts = [[ax.text(x, 1.0 - (i + 0.5) / n, '', transform=ax.transAxes,
                                              va='center', ha='left', fontsize=8.5, family='monospace')
                                      for i in range(n)] for x in (0.0, 0.53)]
            self._progress_title = ax.set_title('Session progress', fontsize=8)
            canvas = self.canvas if self.canvas is not None else self._fig.canvas
            canvas.mpl_connect('resize_event', lambda _e: self._fit_checklist_font())
            return
        labels = self._PROGRESS_LABELS[self._stage]
        self._progress_bars = ax.barh(labels, [0] * len(labels), color='tab:blue')
        self._progress_texts = [ax.text(0.02, i, '', va='center', fontsize=7,
                                        bbox=dict(facecolor='white', alpha=0.75, edgecolor='none', pad=1))
                                 for i in range(len(labels))]
        ax.invert_yaxis()
        ax.axvline(1.0, color='black', linestyle='--', linewidth=0.8)
        ax.set_xlim(0, 1.3)
        ax.tick_params(axis='y', labelsize=7)
        ax.tick_params(axis='x', labelsize=6)
        self._progress_title = ax.set_title('Session progress', fontsize=8)
        _style_axes(ax)

    def _prev_session_suffix(self, key, fmt):
        """ '' if prev_session_values has no entry for key, else ' (was <fmt(value)>)' -- used to
        annotate each progress-bar's text label with where it stood at the START of this session
        (i.e. the END of the last one), so day-over-day movement is visible without opening the
        state file. """
        if key not in self._prev_session_values:
            return ''
        return ' (was {0})'.format(fmt.format(self._prev_session_values[key]))

    def _progress_header(self):
        """ The title line: what this session started with, per stage. """
        st = self._session_status
        parts = []
        if self._stage == 2:
            if st.get('stage2_day'):
                parts.append('day {0}'.format(st['stage2_day']))
            if st.get('day_start_rule'):
                parts.append('start {0}{1}'.format(
                    st['day_start_rule'], ' from {0:g}deg peak'.format(st['prev_day_peak_deg'])
                    if st.get('prev_day_peak_deg') and 'stepped' in st['day_start_rule'] else ''))
            if st.get('direction_sigma') is not None:
                parts.append('debias sigma {0:g}'.format(st['direction_sigma']))
        if self._stage in (3, 4, 5):
            if self._stage == 3 and st.get('asym_step') not in (None, 'off'):
                parts.append('ASYMMETRIC threshold step {0}'.format(st['asym_step']))
            if st.get('click_attenuated'):
                parts.append('clicks -6dB')
        return 'Session progress' + (' -- ' + ', '.join(parts) if parts else '')

    def _progress_specs(self):
        """ [(fraction of target, text, state)] per bar; state 'ok' (green when >= 1), 'bad'
        (orange: over a must-stay-below limit) or 'info' (blue). Stage 1/2 only. """
        thr = self._cur_threshold_deg or 0
        n = self._session_trial_count

        def _limit(value, limit, text):
            return (min(value / limit, 1.3), text, 'bad' if value >= limit else 'info')

        if self._stage == 1:
            cap = staircase.THRESHOLD_GROWTH_CEILING_FRACTION * self._threshold_final_deg
            gain = self._cur_gain_mult or GAIN_INITIAL_MULT_DISPLAY_REF
            gain_start = self._prev_session_values.get('gain_mult', gain) or gain
            gain_frac = (1.0 if gain <= staircase.GAIN_FLOOR_MULT else
                         min(max((3.0 - gain) / (3.0 - staircase.GAIN_FLOOR_MULT), 0.0), 1.0))
            l, r = self._turns['L'], self._turns['R']
            water = self._cur_day_water_ul
            return [
                (min(self._rewarded_count / 100.0, 1.3), '{0} rewarded'.format(self._rewarded_count), 'ok'),
                (min(thr / cap, 1.3) if cap else 0, '{0:.1f}/{1:.1f}deg{2}'.format(
                    thr, cap, self._prev_session_suffix('threshold_deg', '{0:.1f}deg')), 'ok'),
                (gain_frac, '{0:.2f}x (floor {1:.1f}x){2}'.format(
                    gain, staircase.GAIN_FLOOR_MULT, self._prev_session_suffix('gain_mult', '{0:.2f}x')), 'ok'),
                (min(l, r) / float(max(l, r)) if max(l, r) else 0.0, 'L {0} / R {1}'.format(l, r), 'ok'),
                ((min(water / 1500.0, 1.3), '{0:.0f} uL consumed today (line: 1.5 mL)'.format(water), 'info')
                 if water is not None else (0.0, 'water today: n/a', 'info')),
            ]
        if self._stage == 2:
            responded = self._rewarded_count + self._withheld_count
            withheld = self._withheld_count / float(responded) if responded else 0.0
            q = self._cur_quiescence_s
            return [
                (min(n / 100.0, 1.3), '{0} trials'.format(n), 'ok'),
                (min(thr / self._threshold_final_deg, 1.3), '{0:.1f}/{1:.0f}deg{2}'.format(
                    thr, self._threshold_final_deg,
                    self._prev_session_suffix('threshold_deg', '{0:.1f}deg')), 'ok'),
                (min((self._cur_iti_s or 0) / 1.5, 1.3), '{0:.2f}/1.50s{1}'.format(
                    self._cur_iti_s or 0, self._prev_session_suffix('iti_s', '{0:.2f}s')), 'ok'),
                _limit(withheld, 0.20, '{0:.0%} of turns withheld ({1} L / {2} R turns)'.format(
                    withheld, self._turns['L'], self._turns['R'])),
                ((min(q / staircase.STAGE234_QUIESCENCE_CEILING_S, 1.3), 'scale {0:.3f}s'.format(q), 'ok')
                 if q is not None else (0.0, 'fixed 0.1s (unlocks once the threshold steps up)', 'info')),
            ]
        return []

    def _checklist_rows(self):
        """ Stage 3-4 progress checklist: (left rows, right rows), each [(text, state)], state
        'ok'/'no' (a check met or not),
        'head' (section line) or 'info'. Same checks and targets as the task's own gates
        (stage3_scaffold.session_qualifies, staircase.stage4_gates_met) and its
        WarmupGate, so the numbers here are the ones that decide. """
        st = self._session_status
        n = self._session_trial_count
        acc = self._main_correct / float(self._main_responded) if self._main_responded else None
        fit = self._click_fit
        rows = []

        def check(label, now, target, met):
            mark = '' if met is None else ('ok' if met else 'no')
            rows.append(('  {0:<21}{1:>7}  {2:<10}{3}'.format(label, now, target, mark),
                         'info' if met is None else ('ok' if met else 'no')))

        def pct(x):
            return '-' if x is None else '{0:.0%}'.format(x)

        # warm-up: same numbers as the task's WarmupGate
        gate = self._warmup_gate
        recent = gate.outcomes[-gate.accuracy_window:]
        recent_acc = (sum(c for _, c in recent) / float(len(recent))) if recent else None
        by_side = {s: [c for side, c in gate.outcomes[-gate.bias_window:] if side == s] for s in ('L', 'R')}
        gap = (abs(sum(by_side['L']) / float(len(by_side['L'])) - sum(by_side['R']) / float(len(by_side['R'])))
               if by_side['L'] and by_side['R'] else None)
        if self._warmup_ended_at is None:
            rows.append(('WARM-UP: {0} trials (ends {1}-{2})'.format(
                gate.n_drawn, gate.n_min, gate.n_max), 'head'))
        else:
            rows.append(('WARM-UP done at #{0} ({1})'.format(
                self._warmup_ended_at, 'cap' if gate.n_drawn >= gate.n_max else 'criterion'), 'head'))
        check('last {0} correct'.format(gate.accuracy_window), pct(recent_acc),
              '>= {0:.0%}'.format(gate.accuracy),
              None if len(recent) < gate.accuracy_window else recent_acc >= gate.accuracy)
        check('L/R accuracy gap', '-' if gap is None else '{0:.0f} pts'.format(gap * 100),
              '<= {0:.0f} pts'.format(gate.max_bias * 100), None if gap is None else gap <= gate.max_bias)

        # what this session needs to qualify (main trials = after the warm-up, no correction trials)
        if self._stage == 3:
            need_n, n_ok = '>= 100', self._main_responded >= stage3_scaffold.QUALIFY_MIN_MAIN_TRIALS
            abort_limit = stage3_scaffold.QUALIFY_MAX_PREMATURE_RATE
        else:
            need_n, n_ok = '>= 100', self._main_responded >= 100
            abort_limit = staircase.STAGE4_ABORT_RATE_GATE
        # Both gates count premature trials over MAIN attempts only (no warm-up, no correction
        # trials), as the tasks' PREMATURE_RATE_MAIN: Stage 4 since 2026-12-18 (D3), Stage 3 since
        # 2026-12-22 (per instruction)
        abort_rate = (self._main_aborts / float(self._main_attempts)) if self._main_attempts else 0.0
        z_ok = None if fit is None else bool(fit['criterion_met'])
        checks = [n_ok, abort_rate < abort_limit]
        if self._stage == 4:
            acc_gate = staircase.STAGE4_ACCURACY_GATE
            # as the task (2026-12-23, B1): gamma-1 main trials only
            acc = (self._main_correct_g1 / float(self._main_responded_g1)
                   if self._main_responded_g1 else None)
            checks.append(acc is not None and acc > acc_gate)
        checks.append(bool(z_ok))
        if self._stage == 4:
            # the two staircases (the former Stage 5's until it was merged in, 2026-12-04)
            thr = self._cur_threshold_deg or 0
            resp_target = staircase.STAGE4_RESPONSE_THRESHOLD_FINAL_FRACTION
            q = self._cur_quiescence_s if self._cur_quiescence_s is not None else st.get('quiescence_s')
            resp_ok = thr >= resp_target * self._threshold_final_deg - 1e-9
            q_ok = q is not None and q >= staircase.STAGE4_QUIESCENCE_CEILING_S - 1e-9
            # done needs a two-sided session (2026-12-22) at the uniform gamma mix (2026-12-23)
            mix_step = st.get('gamma_mix_step')
            two_sided_ok = bool(st.get('two_sided_on')) and (
                mix_step is None or mix_step >= staircase.STAGE4_GAMMA_MIX_LAST_STEP)
            checks += [resp_ok, q_ok, two_sided_ok]
        rows.append(('SESSION QUALIFIES: {0}'.format('YES' if all(checks) else 'not yet'), 'head'))
        check('responded main trials', self._main_responded, need_n, n_ok)
        # the 'abort' outcomes are every premature trial (wheel aborts, MovedBeforeDot), main trials
        check('premature (main)', pct(abort_rate),
              '< {0:.0%}'.format(abort_limit), abort_rate < abort_limit)
        if self._stage == 4:
            check('accuracy (gamma 1)', pct(acc), '> {0:.0%}'.format(acc_gate), checks[2])
        check('click-weight z', '-' if fit is None else '{0:.1f}'.format(fit['z_click']),
              '>= {0:g}'.format(choice_regression.CLICK_WEIGHT_Z_CRITERION), z_ok)
        if fit is None:
            rows.append(('    (fitted once {0} main trials responded)'.format(
                choice_regression.CHOICE_REGRESSION_MIN_TRIALS), 'info'))
        else:
            rows.append(('    click {0:.2f} must beat {1:.2f}, {2:.2f}'.format(
                fit['b_click'], fit['b_prev'], fit['b_win']), 'info'))

        split = len(rows)   # left column: warm-up and qualifying; right: the rest
        if self._stage == 3:
            step = st.get('fade_step') or 0
            rows.append(('FADE {0}/{1}: p_corr {2}, clicks to {3}'.format(
                step, stage3_scaffold.FADE_LAST_STEP, st.get('p_corr'),
                str(st.get('tail_mode', '?')).replace('_', ' ')), 'head'))
            rows.append((('  next session: step {0} if qualifies'.format(step + 1)
                          if step < stage3_scaffold.FADE_LAST_STEP else
                          '  last step: advance after {0} qualifying in a row'.format(
                              stage3_scaffold.ADVANCE_SESSIONS_AT_LAST_STEP)), 'info'))
            check('accuracy (main)', pct(acc), 'info only', None)
        else:
            # part of qualifying too; in this column for room
            rows.append(('STAIRCASES (also needed to qualify)', 'head'))
            check('response threshold', '{0:.1f}deg'.format(thr),
                  '>= {0:.1f}deg'.format(resp_target * self._threshold_final_deg), resp_ok)
            check('hold (+50ms/10 clean)', '-' if q is None else '{0:.3f}s'.format(q),
                  '>= {0:.2f}s'.format(staircase.STAGE4_QUIESCENCE_CEILING_S), q_ok)
            check('two-sided clicks', ('off' if not st.get('two_sided_on') else
                                       'mix {0}/{1}'.format(mix_step, staircase.STAGE4_GAMMA_MIX_LAST_STEP)
                                       if mix_step is not None else 'on'),
                  'uniform', two_sided_ok)
            if st.get('two_sided_on') and not two_sided_ok:
                rows.append(('    mix steps up after >= {0:.0%} correct at gamma 0.65'.format(
                    staircase.STAGE4_GAMMA_STEP_MIN_ACC), 'info'))
            if not st.get('two_sided_on'):
                rows.append(('    on after a session at {0:.2f}s, >= {1:.0%} clean holds'.format(
                    staircase.STAGE4_QUIESCENCE_CEILING_S, staircase.STAGE4_TWO_SIDED_MIN_CLEAN_HOLD), 'info'))
            rows.append(('DONE after 1 qualifying session', 'head'))
        # the task ends the session on either of these (it used to be its own panel)
        rows.append(('ENGAGEMENT (else session ends)', 'head'))
        check('premature in a row' if self._stage == 3 else 'consecutive aborts', self._consecutive_aborts,
              '< {0}'.format(_ENGAGEMENT_ABORT_LIMIT_DISPLAY),
              self._consecutive_aborts < _ENGAGEMENT_ABORT_LIMIT_DISPLAY)
        choice_gap_s = self._time_since_last_choice_s
        check('since last choice', '-' if choice_gap_s is None else '{0:.0f}s'.format(choice_gap_s),
              '< {0}s'.format(_ENGAGEMENT_NO_CHOICE_S_DISPLAY),
              None if choice_gap_s is None else choice_gap_s < _ENGAGEMENT_NO_CHOICE_S_DISPLAY)
        gap_s = self._time_since_last_trial_s
        check('since last trial', '-' if gap_s is None else '{0:.0f}s'.format(gap_s),
              '< {0}s'.format(_ENGAGEMENT_NO_INIT_S_DISPLAY),
              None if gap_s is None else gap_s < _ENGAGEMENT_NO_INIT_S_DISPLAY)
        return rows[:split], rows[split:]

    _CHECKLIST_MAX_FONT = 8.5

    def _fit_checklist_font(self):
        """ Largest monospace size (<= 8.5pt) at which each column's longest row fits its share of
        the panel's width, and the rows fit its height, so text never runs into the other column
        or the next row in a narrow or short window. """
        ax = self._axes['progress']
        pos = ax.get_position()
        panel_pts = pos.width * self._fig.get_figwidth() * 72.0
        row_pts = pos.height * self._fig.get_figheight() * 72.0 / self._CHECKLIST_ROWS
        for (x0, x1), texts in zip(((0.0, 0.53), (0.53, 1.0)), self._checklist_texts):
            longest = max([len(t.get_text()) for t in texts] + [1])
            size = 0.97 * (x1 - x0) * panel_pts / (0.6 * longest)   # monospace: ~0.6 em per char
            for t in texts:
                t.set_fontsize(min(self._CHECKLIST_MAX_FONT, size, 0.8 * row_pts))

    def _redraw_progress(self, ax):
        if self._stage in (3, 4, 5):
            for rows, texts in zip(self._checklist_rows(), self._checklist_texts):
                for i, text in enumerate(texts):
                    label, state = rows[i] if i < len(rows) else ('', 'info')
                    text.set_text(label)
                    text.set_color(self._CHECKLIST_COLORS[state])
                    text.set_fontweight('bold' if state == 'head' else 'normal')
            self._progress_title.set_text(self._progress_header())
            self._fit_checklist_font()
            return
        for i, (bar, text, (frac, label, state)) in enumerate(
                zip(self._progress_bars, self._progress_texts, self._progress_specs())):
            bar.set_width(frac)
            bar.set_color('tab:orange' if state == 'bad' else
                          'tab:green' if state == 'ok' and frac >= 1.0 else 'tab:blue')
            text.set_position((0.02, i))
            text.set_text(label)
        self._progress_title.set_text(self._progress_header())

    # --- reward-aligned lick raster (persistent: incremental eventplot+scatter, copied from
    # live_plots_lookback.py's own already-optimized _redraw_reward_lick_raster()) ------------------

    def _setup_reward_licks_axes(self):
        ax = self._axes['reward_licks']
        ax.axvline(0.0, color='black', linestyle='-', linewidth=0.8)
        ax.set_ylim(1, -1)
        ax.set_xlabel('time rel. to reward (s)', fontsize=8)
        ax.set_ylabel('rewarded trial', fontsize=8)
        ax.tick_params(axis='both', labelsize=7)
        _style_axes(ax)

    def _redraw_reward_licks(self, ax):
        n = len(self._reward_lick_rows)
        for i in range(self._lickraster_rendered_n, n):
            row = self._reward_lick_rows[i]
            if row:
                ax.eventplot([row], lineoffsets=[i], colors=LICK_COLOR, linelengths=0.8)
                ax.scatter([row[0]], [i], color=FIRST_LICK_COLOR, s=60, zorder=3,
                           edgecolors='black', linewidths=0.8, alpha=0.85)
        self._lickraster_rendered_n = n
        if n:
            ax.set_ylim(max(n, 1), -1)
        n_consumed = sum(1 for row in self._reward_lick_rows if row)
        if self._reward_ul is not None:
            ax.set_title('Lick raster (n={0}, {1:.0f}uL consumed)'.format(
                n, self._reward_ul * n_consumed), fontsize=8)
        else:
            ax.set_title('Lick raster (n={0})'.format(n), fontsize=8)

    # --- session-wide lick timeline (persistent: two scatter artists, offsets replaced each call,
    # copied from live_plots_lookback.py's own already-optimized _redraw_session_lick()) ------------

    def _setup_lick_timeline_axes(self):
        ax = self._axes['lick_timeline']
        self._lick_timeline_scatter = ax.scatter([], [], color=LICK_COLOR, s=20, zorder=2,
                                                  alpha=0.85, label='licks')
        self._lick_timeline_first_scatter = ax.scatter(
            [], [], color=FIRST_LICK_COLOR, s=90, zorder=3, edgecolors='black', linewidths=0.8,
            alpha=0.85, label='first lick of trial')
        ax.set_yticks([])
        # Every marker sits at the SAME y=0 -- with no explicit ylim, matplotlib's autoscale on
        # zero-variance data squeezes the usable vertical band down to almost nothing, which is
        # what made a loc='upper right' legend anchored INSIDE the axes visually collide with the
        # marker row itself (confirmed, not just a theoretical risk). An explicit ylim gives the
        # markers real headroom, and the legend now sits ABOVE the axes entirely
        # (bbox_to_anchor y>1) instead of overlapping any of it, same fix as the new
        # staircase-trajectory panel's own legend above.
        ax.set_ylim(-2, 2)
        ax.set_xlabel('session time (s)')
        # framealpha (not frameon=False) -- this panel is now visually tighter than before (one
        # more row was added above it for the new staircase-trajectory panel), so a borderless
        # legend sitting at the same corner as a late-session lick marker is still hard to read at
        # a glance even with real y-headroom; an opaque-ish frame keeps it legible regardless.
        _legend_above(ax, ncol=2, fontsize=7)
        _style_axes(ax)

    def _redraw_lick_timeline(self, ax):
        if self._all_lick_times:
            self._lick_timeline_scatter.set_offsets(
                list(zip(self._all_lick_times, [0] * len(self._all_lick_times))))
        if self._all_first_lick_times:
            self._lick_timeline_first_scatter.set_offsets(
                list(zip(self._all_first_lick_times, [0] * len(self._all_first_lick_times))))
        all_x = list(self._all_lick_times) + list(self._all_first_lick_times)
        if all_x:
            ax.set_xlim(min(all_x) - 1, max(all_x) + 1)
        ax.set_title('Lick events -- full session ({0} total licks logged)'.format(
            self._total_lick_count), pad=14)

    # --- direction ratio (Stage 2 only, persistent line) --------------------------------------------

    def _setup_direction_ratio_axes(self):
        ax = self._axes['direction_ratio']
        self._direction_ratio_line, = ax.plot([], [], color='tab:purple')
        ax.axhline(0.30, color='gray', linestyle=':', linewidth=0.8)
        ax.axhline(0.70, color='gray', linestyle=':', linewidth=0.8)
        ax.axhline(0.5, color='#cccccc', linewidth=0.6)
        ax.set_ylim(0, 1)
        ax.set_xlabel('trial')
        ax.set_ylabel('rolling R-fraction')
        sigma = self._session_status.get('direction_sigma')
        ax.set_title('Direction ratio (withhold band 0.30-0.70{0})'.format(
            ', sigma {0:g}'.format(sigma) if sigma is not None else ''), fontsize=8)
        _style_axes(ax)

    def _redraw_direction_ratio(self, ax):
        if not self._direction_ratio_series:
            return
        x = self._trial_idx[-len(self._direction_ratio_series):]
        self._direction_ratio_line.set_data(x, self._direction_ratio_series)
        ax.set_xlim(0, max(10, x[-1] + 1))

    # --- staircase trajectory (Stage 2/3/4 only -- the within-session staircase(s) each of
    # those stages actually has, plotted trial-by-trial rather than just the progress panel's own
    # single CURRENT-value bar) --------------------------------------------------------------------

    def _setup_staircase_trajectory_axes(self):
        ax = self._axes['staircase_trajectory']
        self._staircase_lines = {}
        self._staircase_trajectory_ax2 = None
        # loc='best' (not a fixed corner, and NOT placed outside the axes via bbox_to_anchor --
        # confirmed by rendering a real preview that the latter collides with ax.set_title(),
        # which sits in roughly the same spot just above the axes) -- a light, semi-opaque frame
        # (framealpha, not frameon=False) so the legend stays readable even on the rare trial
        # range where matplotlib's own "emptiest corner" heuristic still picks a spot a line later
        # passes through, same principle as the lick-timeline panel's own legend fix below.
        if self._stage == 2:
            self._staircase_lines['threshold_deg'], = ax.plot(
                [], [], color='tab:blue', label='response threshold (deg)')
            ax.set_ylabel('deg', fontsize=8)
            ax.legend(fontsize=6, loc='best', framealpha=0.8)
        elif self._stage in (3, 4):
            # The cue and ITIs are fixed since 2026-11-11: what changes within a session is whether
            # the choice follows the clicks -- the click-weight z, refit every 10 main trials.
            self._staircase_lines['click_z'], = ax.plot(
                [], [], color='tab:blue', marker='o', markersize=3, label='click weight z')
            ax.axhline(choice_regression.CLICK_WEIGHT_Z_CRITERION, color='gray', linestyle=':',
                       linewidth=0.8)
            ax.axhline(0, color='#cccccc', linewidth=0.6)
            ax.set_ylabel('z', fontsize=8)
        ax.set_xlabel('trial', fontsize=8)
        ax.set_title('Click-weight z (dotted: criterion 3)' if self._stage in (3, 4)
                     else 'Staircase trajectory', fontsize=8)
        ax.tick_params(axis='both', labelsize=7)
        _style_axes(ax)

    def _redraw_staircase_trajectory(self, ax):
        def _series_xy(series):
            pairs = [(t, v) for t, v in zip(self._trial_idx, series) if v is not None]
            return list(zip(*pairs)) if pairs else ([], [])

        if self._stage == 2:
            x, y = _series_xy(self._threshold_deg_series)
            self._staircase_lines['threshold_deg'].set_data(x, y)
        elif self._stage in (3, 4):
            if self._click_z_series:
                self._staircase_lines['click_z'].set_data(*zip(*self._click_z_series))

        if self._trial_idx:
            ax.set_xlim(0, max(10, self._trial_idx[-1] + 1))
        ax.relim()
        ax.autoscale_view(scalex=False, scaley=True)
        if self._staircase_trajectory_ax2 is not None:
            self._staircase_trajectory_ax2.relim()
            self._staircase_trajectory_ax2.autoscale_view(scalex=False, scaley=True)

    # --- rolling accuracy (Stage 3/4 only, persistent line + per-trial-type marker scatter) --------

    def _setup_accuracy_axes(self):
        ax = self._axes['accuracy']
        # Black rolling line + 70%/50% reference lines are self-explanatory from the title/axis
        # alone -- only the trial-type marker colors are genuinely ambiguous without a legend, so
        # that's all the legend shows now (was overlapping the plot area at half-width otherwise).
        self._accuracy_line, = ax.plot([], [], color='black', linewidth=1.2)
        self._accuracy_scatters = {}
        for ttype, marker in TRIAL_TYPE_MARKERS.items():
            self._accuracy_scatters[ttype] = ax.scatter(
                [], [], s=14, marker=marker, alpha=0.5,
                color={'main': 'tab:blue', 'correction': 'tab:orange'}.get(ttype, 'tab:gray'),
                label=ttype)
        ax.axhline(0.70, color='gray', linestyle=':', linewidth=0.8)
        ax.axhline(0.5, color='#cccccc', linewidth=0.6)
        ax.set_ylim(0, 1)
        ax.set_xlabel('trial', fontsize=8)
        ax.set_ylabel('accuracy', fontsize=8)
        ax.set_title('Rolling accuracy (main, w=20; dotted 70%)', fontsize=8, pad=12)
        ax.tick_params(axis='both', labelsize=7)
        _legend_above(ax, ncol=4)
        _style_axes(ax)

    def _redraw_accuracy(self, ax):
        if self._accuracy_trial_idx:
            self._accuracy_line.set_data(self._accuracy_trial_idx, self._accuracy_rolling)
        for ttype, scatter in self._accuracy_scatters.items():
            idx = self._accuracy_marker_idx[ttype]
            val = self._accuracy_marker_val[ttype]
            if idx:
                scatter.set_offsets(list(zip(idx, val)))
        if self._trial_idx:
            ax.set_xlim(0, max(10, self._trial_idx[-1] + 1))

    # --- outcome percentage bars (Stage 3/4 only, cheap cla()+bar -- small panel, whole-session
    # totals across all 4 trial-level outcomes including Abort/NoResponse, which the accuracy
    # panel's rolling correct/incorrect line doesn't cover at all) -------------------------------

    def _setup_percent_outcome_axes(self):
        ax = self._axes['percent_outcome']
        labels = [_OUTCOME4_LABELS[k] for k in _OUTCOME4_ORDER]
        colors = [_OUTCOME4_COLORS[k] for k in _OUTCOME4_ORDER]
        self._outcome4_bars = ax.bar(labels, [0] * len(labels), color=colors)
        ax.set_ylim(0, 100)
        ax.set_ylabel('% of trials', fontsize=8)
        ax.set_title('Outcome breakdown', fontsize=9)
        ax.tick_params(axis='both', labelsize=7)
        _style_axes(ax)

    def _redraw_percent_outcome(self, ax):
        total = sum(self._outcome4_counts.values())
        for key, bar in zip(_OUTCOME4_ORDER, self._outcome4_bars):
            bar.set_height(100.0 * self._outcome4_counts[key] / total if total else 0.0)

    # --- psychometric curve (Stage 3/4 only, small panel, cheap cla()+scatter -- P(chose right) vs.
    # signed click-count evidence, binned; see add_trial()'s own click_diff docstring) --------------

    def _setup_psychometric_axes(self):
        ax = self._axes['psychometric']
        self._psychometric_scatter = ax.scatter([], [], s=24, color='tab:blue', zorder=3)
        ax.axhline(0.5, color='#cccccc', linewidth=0.6)
        ax.axvline(0.0, color='#cccccc', linewidth=0.6)
        ax.set_ylim(-0.05, 1.05)
        ax.set_xlabel('click evidence (n_right-n_left)', fontsize=8)
        ax.set_ylabel('P(chose right)', fontsize=8)
        ax.set_title('Psychometric curve', fontsize=9)
        ax.tick_params(axis='both', labelsize=7)
        _style_axes(ax)

    def _redraw_psychometric(self, ax):
        points = self._psychometric_points
        if not points:
            return
        diffs = [d for d, _ in points]
        lo, hi = min(diffs), max(diffs)
        if lo == hi:
            # Only one evidence level seen so far (e.g. early in an AOS-only session) -- a single
            # point, not a degenerate/zero-width binning range.
            frac_right = sum(1 for _, cr in points if cr) / float(len(points))
            self._psychometric_scatter.set_offsets([[lo, frac_right]])
            ax.set_xlim(lo - 1, lo + 1)
            return
        n_bins = min(10, max(3, len(set(diffs))))
        edges = [lo + i * (hi - lo) / n_bins for i in range(n_bins + 1)]
        bin_x, bin_y = [], []
        for i in range(n_bins):
            lo_e, hi_e = edges[i], edges[i + 1]
            in_bin = [(d, cr) for d, cr in points
                      if d >= lo_e and (d < hi_e or i == n_bins - 1)]
            if in_bin:
                bin_x.append(sum(d for d, _ in in_bin) / len(in_bin))
                bin_y.append(sum(1 for _, cr in in_bin if cr) / float(len(in_bin)))
        self._psychometric_scatter.set_offsets(list(zip(bin_x, bin_y)))
        margin = max(0.05 * (hi - lo), 1)
        ax.set_xlim(lo - margin, hi + margin)

    # --- reaction time, correct vs. incorrect (Stage 3/4 only, small panel, cheap cla()+hist) ------

    def _setup_reaction_time_axes(self):
        _style_axes(self._axes['reaction_time'])

    def _redraw_reaction_time(self, ax):
        ax.cla()
        all_times = self._reaction_times_correct + self._reaction_times_incorrect
        if all_times:
            bins = min(15, max(5, len(all_times) // 2))
            if self._reaction_times_correct:
                ax.hist(self._reaction_times_correct, bins=bins, alpha=0.6, color='tab:green',
                        label='correct')
            if self._reaction_times_incorrect:
                ax.hist(self._reaction_times_incorrect, bins=bins, alpha=0.6, color='tab:red',
                        label='incorrect')
            ax.legend(fontsize=6, loc='upper right', frameon=False)
        ax.set_xlabel('go-cue to threshold-crossing (s)', fontsize=8)
        ax.set_ylabel('count', fontsize=8)
        ax.set_title('Reaction time', fontsize=9)
        ax.tick_params(axis='both', labelsize=7)
        _style_axes(ax)

    # --- side-bias / debiasing (Stage 3/4 only) -- adapted from poisson_clicks_test/
    # live_plots_lookback.py's own "sidebias" panel, see add_trial()'s own p_right_target docstring
    # for how Stage 3/4's simpler (binary repeat-after-error) rule maps onto this ----------------------

    def _setup_sidebias_axes(self):
        ax = self._axes['sidebias']
        self._sidebias_line_target, = ax.plot(
            [], [], color='tab:purple', linewidth=1.2, label='target')
        self._sidebias_line_recent, = ax.plot(
            [], [], color='tab:blue', linewidth=1.0, alpha=0.8, label='actual (w=20)')
        self._sidebias_line_er, = ax.plot([], [], color='tab:red', linewidth=0.8, linestyle='--',
                                          label='error rate R')
        self._sidebias_line_el, = ax.plot([], [], color='tab:cyan', linewidth=0.8, linestyle='--',
                                          label='error rate L')
        ax.axhline(0.5, color='#cccccc', linewidth=0.6)
        ax.set_ylim(0, 1)
        ax.set_xlabel('trial', fontsize=8)
        ax.set_ylabel('P(right)', fontsize=8)
        ax.set_title('Side bias (Hu debiaser)', fontsize=8, pad=12)
        ax.tick_params(axis='both', labelsize=7)
        _legend_above(ax, ncol=4)
        _style_axes(ax)

    def _redraw_sidebias(self, ax):
        if self._sidebias_trial_idx:
            self._sidebias_line_target.set_data(self._sidebias_trial_idx, self._p_right_target_series)
            self._sidebias_line_recent.set_data(self._sidebias_trial_idx, self._recent_right_frac_series)
        if self._e_series:
            rows, e_r, e_l = zip(*self._e_series)
            self._sidebias_line_er.set_data(rows, e_r)
            self._sidebias_line_el.set_data(rows, e_l)
        if self._trial_idx:
            ax.set_xlim(0, max(10, self._trial_idx[-1] + 1))

    # --- click raster (Stage 3-4): the last CLICK_RASTER_ROWS trials' click trains, newest on top,
    # each row labelled with the turn that was correct (rotary sign) and the outcome ---------------

    def _setup_click_raster_axes(self):
        ax = self._axes['click_raster']
        self._click_coll = {}
        for s, name in (('L', 'L clicks'), ('R', 'R clicks')):
            self._click_coll[s] = LineCollection([], colors=_CLICK_COLORS[s], linewidths=1.0,
                                                 label=name)
            ax.add_collection(self._click_coll[s])
        self._click_stop_coll = LineCollection([], colors='black', linewidths=2.0,
                                               label='crossing / stop')
        ax.add_collection(self._click_stop_coll)
        # The cue of the stage shown: Stage 4's is 0.5s (2026-12-18), Stage 3's 0.35s. It used to
        # be CUE_DURATION_S for both, so Stage 4's raster shaded a 0.35s cue.
        cue_s = staircase.STAGE4_CUE_S if self._stage == 4 else staircase.CUE_DURATION_S
        self._cue_span = ax.axvspan(0, cue_s, color='#eeeeee', zorder=0)
        ax.axvline(cue_s, color='gray', linestyle='--', linewidth=0.7)
        ax.set_xlim(0, 1.0)
        ax.set_ylim(-0.5, CLICK_RASTER_ROWS - 0.5)
        ax.set_yticks([])
        ax.set_xlabel('s from cue onset (shaded: {0:g}s cue)'.format(cue_s),
                      fontsize=8)
        ax.set_title(u'Clicks, last {0} trials (label: click side \u2192 correct turn)'.format(
            CLICK_RASTER_ROWS), fontsize=8, pad=12)
        ax.tick_params(axis='x', labelsize=7)
        _legend_above(ax, ncol=3)
        _style_axes(ax)

    def _redraw_click_raster(self, ax):
        if not self._click_rows:
            return
        segs = {'L': [], 'R': []}
        stops = []
        ticks, labels, colors = [], [], []
        t_max = 0.0
        for k, (row, side, out4, ttype, left, right, stop) in enumerate(reversed(self._click_rows)):
            y = CLICK_RASTER_ROWS - 1 - k
            if stop is not None:
                stops.append([(stop, y - 0.45), (stop, y + 0.45)])
                t_max = max(t_max, stop)
            for s, times in (('L', left), ('R', right)):
                segs[s].extend([[(t, y - 0.38), (t, y + 0.38)] for t in times])
                if times:
                    t_max = max(t_max, max(times))
            ticks.append(y)
            # The click side and the turn that was correct for it, coloured like that side's
            # ticks; the outcome is the mark after the trial number.
            labels.append(u'{0}\u2192{1} #{2} {3}{4}'.format(
                side, CORRECT_TURN_SIGN.get(side, '?'), row, _CLICK_RASTER_MARKS.get(out4, '?'),
                ' c' if ttype in ('correction', 'repeat') else ''))
            colors.append(_CLICK_COLORS.get(side, 'black'))
        for s in ('L', 'R'):
            self._click_coll[s].set_segments(segs[s])
        self._click_stop_coll.set_segments(stops)
        ax.set_yticks(ticks)
        ax.set_yticklabels(labels, fontsize=6)
        for lbl, c in zip(ax.get_yticklabels(), colors):
            lbl.set_color(c)
        ax.set_xlim(0, min(CLICK_RASTER_MAX_S, max(1.0, t_max * 1.05)))

    # --- unified redraw ------------------------------------------------------------------------------

    def _redraw(self):
        if self._headless:
            return
        self._redraw_raster(self._axes['raster'])
        self._redraw_progress(self._axes['progress'])
        self._redraw_reward_licks(self._axes['reward_licks'])
        self._redraw_lick_timeline(self._axes['lick_timeline'])
        if self._stage == 2:
            self._redraw_direction_ratio(self._axes['direction_ratio'])
        if self._stage in (3, 4, 5):
            self._redraw_accuracy(self._axes['accuracy'])
            self._redraw_sidebias(self._axes['sidebias'])
            self._redraw_percent_outcome(self._axes['percent_outcome'])
            self._redraw_psychometric(self._axes['psychometric'])
            self._redraw_reaction_time(self._axes['reaction_time'])
            self._redraw_click_raster(self._axes['click_raster'])
        if self._stage in (2, 3, 4, 5):
            self._redraw_staircase_trajectory(self._axes['staircase_trajectory'])
        if self._embed:
            # draw_idle() -- the standard embedded-in-Qt redraw call. plt.pause() would do a full
            # global pyplot event-loop pump across every pyplot-tracked figure, unneeded here since
            # this figure was never registered with pyplot at all (see __init__).
            self.canvas.draw_idle()
        else:
            plt.pause(0.001)
