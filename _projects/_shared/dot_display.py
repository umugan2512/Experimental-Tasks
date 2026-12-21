# !/usr/bin/python3
# -*- coding: utf-8 -*-
"""
Minimal filled-dot-on-a-second-monitor display, coupled to wheel position. Lives at
_projects/_shared/ (see bpod_trial_helpers.py's module docstring for why) since a wheel-coupled
visual stimulus isn't specific to any one protocol -- same placement rationale as gabor_display.py.

Forked from gabor_display.py's own architecture (QWidget + QPainter, screen selection with
fallback, show()/clear()/set_position_deg()/pump() driven by an external polling loop rather than
app.exec_()) but for training_protocol.md's dot stimulus instead of a Gabor patch: "one parameter,
no internal structure, no phase or orientation" (SS1.2) -- a plain filled circle via
QPainter.drawEllipse(), no numpy grating/envelope image buffer needed at all. Rigid wheel->azimuth
coupling starts from the same fixed-multiplier convention gabor_display.py's own
VAR_DEG_TO_PX_GAIN uses, but adds get_screen_width_px()/set_deg_to_px_gain() so a caller can instead
derive a geometry-aware gain (e.g. "reach 90% of the half-screen-width at the wheel threshold," per
SS1.3's placement principle) from the screen actually resolved at runtime -- real
degrees-of-visual-angle calibration (monitor size/viewing distance) still isn't established, but
this at least scales with the actual screen instead of an arbitrary guessed px/deg constant.

This module only implements the stimulus + rigid coupling itself -- the contrast-onset ramp
(SS1.2: "contrast ramped over ~50-100ms, not stepped") and everything else in
training_protocol.md (staircases, debiasing, the deliberateness gate, etc.) are out of scope here,
per current instruction; those are separate, later work.

Driven by an external polling loop (see dot_wheel_test.py), not app.exec_() -- same reasoning as
gabor_display.py: QApplication.exec_() would block whichever thread calls it, which doesn't fit a
task script that also needs to run its own trial loop. Call pump() repeatedly from that external
loop instead to actually process Qt's pending events/repaints.
"""
import math
import sys
import time

from PyQt5.QtWidgets import QApplication, QWidget
from PyQt5.QtGui import QPainter, QColor
from PyQt5.QtCore import Qt, QRect

import host_clock


def visual_deg_to_px(visual_deg, screen_width_px, screen_width_mm, viewing_distance_mm):
    """
    Converts a target size in VISUAL degrees (e.g. training_protocol.md SS1.2's 3-4deg dot
    diameter) to pixels, given the screen's actual physical width and the animal's viewing
    distance -- both still unmeasured on this rig (SS Part 6, item 1: "Measure the monitor's
    subtended azimuth"). NOT used anywhere yet -- VAR_DOT_DIAMETER_PX in dot_wheel_test.py is
    still a guessed pixel value, unconfirmed against the 3-4deg spec, until those two
    measurements exist. Once they do, this is a one-line fix:

        diameter_px = visual_deg_to_px(3.5, screen_width_px, screen_width_mm, viewing_distance_mm)

    :param float visual_deg: target size in visual degrees
    :param int screen_width_px: screen width in pixels (DotDisplay.get_screen_width_px())
    :param float screen_width_mm: screen's physical width in mm
    :param float viewing_distance_mm: distance from the animal's eye to the screen, in mm
    """
    total_visual_deg_width = 2.0 * math.degrees(math.atan((screen_width_mm / 2.0) / viewing_distance_mm))
    px_per_deg = screen_width_px / total_visual_deg_width
    return visual_deg * px_per_deg


def _stimulus_geometry(screens, screen_index, who):
    """ The rectangle the stimulus window covers: screens[screen_index] united with every later
    screen. Rigs differ in how Windows exposes the three dot panels: one rig bonds them into a
    single 6144x1536 Qt screen (index 1 is then all three), another exposes them as three separate
    2048x1536 screens (1, 2, 3). Spanning screen_index..last gives the same 6144px window on both,
    centred on the middle panel, and changes nothing on the bonded rig. """
    if screen_index >= len(screens):
        print("WARNING: {0} requested screen index {1} but only {2} screen(s) detected -- "
              "falling back to screen 0.".format(who, screen_index, len(screens)), flush=True)
        screen_index = 0
    rect = screens[screen_index].geometry()
    for s in screens[screen_index + 1:]:
        rect = rect.united(s.geometry())
    return rect


def _dot_bounds(cx, cy, diameter_px, margin=2):
    r = diameter_px // 2
    return QRect(cx - r - margin, cy - r - margin, diameter_px + 2 * margin, diameter_px + 2 * margin)


class _DotWidget(QWidget):
    def __init__(self, diameter_px, background_gray, dot_gray):
        super(_DotWidget, self).__init__()
        self._diameter_px = diameter_px
        self._background_gray = background_gray
        self._dot_gray = dot_gray
        self._x_offset_px = 0
        self._visible_dot = False
        self._punish_active = False

    def _dot_rect(self, x_offset_px):
        """ Widget-local bounding box of the dot at x_offset_px, with a small margin for
        antialiasing -- the only pixels a dot move can change. """
        return _dot_bounds(self.width() // 2 + int(round(x_offset_px)), self.height() // 2,
                           self._diameter_px)

    def set_x_offset(self, x_offset_px):
        """ Repaints only the dot's old and new footprint, and nothing if it didn't move: a
        full-window repaint of the rig's 6144x1536 bonded screen took ~19ms in paintEvent (holding
        the GIL) on every frame, starving the rotary reader thread and delaying the dot's onset
        (session 20261023-122212); the dirty-rect repaint takes ~0.1ms. """
        if int(round(x_offset_px)) == int(round(self._x_offset_px)):
            self._x_offset_px = x_offset_px
            return
        old = self._dot_rect(self._x_offset_px)
        self._x_offset_px = x_offset_px
        if self._visible_dot:
            self.update(old.united(self._dot_rect(x_offset_px)))

    def set_dot_visible(self, visible):
        if visible == self._visible_dot:
            return
        self._visible_dot = visible
        self.update(self._dot_rect(self._x_offset_px))

    def set_punish_active(self, active):
        """ Orthogonal overlay flag -- when True, paintEvent below paints a full-white (255)
        background instead of the normal background_gray, without touching background_gray/
        dot_gray themselves. Driven by DotDisplay.flash_white()/pump() below. """
        self._punish_active = active
        self.update()

    def paintEvent(self, event):
        painter = QPainter(self)
        bg = 255 if self._punish_active else self._background_gray
        painter.fillRect(self.rect(), QColor(bg, bg, bg))
        if self._visible_dot:
            cx = self.width() // 2 + int(round(self._x_offset_px))
            cy = self.height() // 2
            r = self._diameter_px // 2
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(self._dot_gray, self._dot_gray, self._dot_gray))
            painter.drawEllipse(cx - r, cy - r, self._diameter_px, self._diameter_px)


class DotDisplay(object):
    """
    Owns a QApplication (reuses QApplication.instance() if one already exists, else creates one)
    and a frameless window positioned on a specific screen. Meant to be constructed once per
    session, driven by an external render loop calling set_position_deg()/pump() repeatedly during
    a trial's decision period -- same usage pattern as gabor_display.py's GaborDisplay.
    """

    def __init__(self, screen_index=1, diameter_px=60, background_gray=128, dot_gray=0,
                 deg_to_px_gain=4.0):
        self._deg_to_px_gain = deg_to_px_gain
        self._punish_until = None

        self._app = QApplication.instance()
        if self._app is None:
            self._app = QApplication(sys.argv)

        screen_geometry = _stimulus_geometry(self._app.screens(), screen_index, 'DotDisplay')

        self._widget = _DotWidget(diameter_px, background_gray, dot_gray)
        self._widget.setWindowFlags(Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self._widget.setGeometry(screen_geometry)

    def show(self):
        self._widget.show()

    def close(self):
        self._widget.close()

    def get_screen_width_px(self):
        """ The actual resolved screen's width in px -- lets a caller compute a geometry-aware
        deg_to_px_gain (e.g. so a given wheel threshold reaches some target fraction of the
        half-screen-width) instead of guessing a fixed gain, then apply it via
        set_deg_to_px_gain() before the render loop starts. """
        return self._widget.geometry().width()

    def set_deg_to_px_gain(self, deg_to_px_gain):
        self._deg_to_px_gain = deg_to_px_gain
        self._neg_deg_to_px_gain = None   # one gain for both directions (the normal case)

    def set_deg_to_px_gains(self, neg_deg_to_px_gain, pos_deg_to_px_gain):
        """ A separate gain for negative and positive wheel positions -- for a per-animal
        direction-specific threshold, so the dot still reaches the edge at each direction's own
        threshold. set_deg_to_px_gain() goes back to one gain. """
        self._deg_to_px_gain = pos_deg_to_px_gain
        self._neg_deg_to_px_gain = neg_deg_to_px_gain

    def _gain_for(self, wheel_position_deg):
        neg = getattr(self, '_neg_deg_to_px_gain', None)
        return neg if (neg is not None and wheel_position_deg < 0) else self._deg_to_px_gain

    def clear(self):
        """ Blank/neutral screen -- call between trials, before a decision period starts. Also
        resets the x-offset back to center, so a reappearing dot never starts from a stale
        off-center position left over from a previous trial's frozen spot. """
        self._widget.set_dot_visible(False)
        self._widget.set_x_offset(0)

    def set_position_deg(self, wheel_position_deg):
        """ Repositions the (already-visible) dot from the current wheel position, using
        deg_to_px_gain (an uncalibrated placeholder -- see module docstring) to convert wheel
        degrees to an on-screen pixel offset from center. """
        self._widget.set_dot_visible(True)
        self._widget.set_x_offset(wheel_position_deg * self._gain_for(wheel_position_deg))

    def flash_white(self, duration_s):
        """ Non-blocking: arms a full-white background override (covering the whole window --
        every bonded physical monitor it spans) for duration_s seconds starting now, as an
        aversive punishment cue. Caller's own existing render loop (already calling pump() every
        render_interval) clears it automatically once the deadline passes -- no caller-side timing
        needed. Re-arms (extends) if called again before a previous flash finishes; does not
        stack. Orthogonal to background_gray/dot_gray -- does not mutate either. """
        self._punish_until = host_clock.now() + duration_s
        self._widget.set_punish_active(True)

    def pump(self):
        """ Processes pending Qt events/repaints -- call repeatedly from an external polling loop
        instead of app.exec_() (which would block the calling thread). Also clears any active
        flash_white() overlay once its deadline has passed. """
        if self._punish_until is not None and host_clock.now() >= self._punish_until:
            self._widget.set_punish_active(False)
            self._punish_until = None
        self._app.processEvents()


class _MiddleOnlyDotWidget(QWidget):
    """
    Same rendering idea as _DotWidget, but for a rig where several physical monitors are bonded by
    the GPU into a single Qt/Windows screen -- confirmed on this rig via a direct screens() query:
    three physical panels report as ONE wide QScreen (6144x1536, i.e. three 2048px-wide panels),
    not three separate QScreen entries, so there is no separate screen to point a second window at
    for the other two panels. Instead, this widget still spans the whole combined window, but only
    ever draws (background + dot) inside one active_segment_index-th of n_segments equal-width
    columns; everything outside that column is always painted solid black.
    """
    def __init__(self, diameter_px, background_gray, dot_gray, n_segments, active_segment_index):
        super(_MiddleOnlyDotWidget, self).__init__()
        self._diameter_px = diameter_px
        self._background_gray = background_gray
        self._dot_gray = dot_gray
        self._n_segments = n_segments
        self._active_segment_index = active_segment_index
        self._x_offset_px = 0
        self._visible_dot = False

    def _dot_rect(self, x_offset_px):
        """ Widget-local bounding box of the dot at x_offset_px (see _DotWidget._dot_rect()). """
        x0, w = self._active_rect()
        return _dot_bounds(x0 + w // 2 + int(round(x_offset_px)), self.height() // 2,
                           self._diameter_px)

    def set_x_offset(self, x_offset_px):
        """ Repaints only the dot's old and new footprint -- see _DotWidget.set_x_offset(). """
        if int(round(x_offset_px)) == int(round(self._x_offset_px)):
            self._x_offset_px = x_offset_px
            return
        old = self._dot_rect(self._x_offset_px)
        self._x_offset_px = x_offset_px
        if self._visible_dot:
            self.update(old.united(self._dot_rect(x_offset_px)))

    def set_dot_visible(self, visible):
        if visible == self._visible_dot:
            return
        self._visible_dot = visible
        self.update(self._dot_rect(self._x_offset_px))

    def _active_rect(self):
        """ (x0, width) in widget-local px of the active_segment_index-th of n_segments equal
        columns -- the last column absorbs any leftover px from integer division. """
        seg_w = self.width() // self._n_segments
        x0 = seg_w * self._active_segment_index
        if self._active_segment_index == self._n_segments - 1:
            return x0, self.width() - x0
        return x0, seg_w

    def paintEvent(self, event):
        painter = QPainter(self)
        # Inactive segments solid black, per explicit instruction -- reversed back from an earlier
        # mean-gray fix (also per explicit instruction at the time). Only the active column below
        # gets the real mean-gray background; the two unused physical monitors stay black.
        painter.fillRect(self.rect(), QColor(0, 0, 0))
        x0, w = self._active_rect()
        bg = self._background_gray
        painter.fillRect(x0, 0, w, self.height(), QColor(bg, bg, bg))
        if self._visible_dot:
            cx = x0 + w // 2 + int(round(self._x_offset_px))
            cy = self.height() // 2
            r = self._diameter_px // 2
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(self._dot_gray, self._dot_gray, self._dot_gray))
            painter.drawEllipse(cx - r, cy - r, self._diameter_px, self._diameter_px)


class MiddleScreenDotDisplay(object):
    """
    Purely additive alternative to DotDisplay -- does not read, call, or modify DotDisplay/
    _DotWidget in any way. For a rig where n_segments physical monitors are bonded into a single
    Qt screen_index (see _MiddleOnlyDotWidget's own docstring for how that was confirmed on this
    rig), this keeps the dot's rendering AND its full range of motion confined to one
    active_segment_index-th column of that combined window, with the rest of the window always
    solid black -- so the two other physical monitors sharing that same combined screen appear
    blank even though they're not separate windows.

    Same constructor shape and exact same public method surface as DotDisplay (show()/close()/
    get_screen_width_px()/set_deg_to_px_gain()/clear()/set_position_deg()/pump()) -- a drop-in
    replacement for DotDisplay in a task script. get_screen_width_px() here deliberately returns
    the ACTIVE COLUMN's width, not the full spanned window's width, so a caller's existing
    geometry-aware gain calibration (e.g. dot_wheel_test.py's own VAR_DOT_EDGE_FRACTION-based gain)
    automatically keeps the dot's full range of motion within one physical monitor with no other
    code changes needed.
    """

    def __init__(self, screen_index=1, n_segments=3, active_segment_index=1, diameter_px=60,
                 background_gray=128, dot_gray=0, deg_to_px_gain=4.0):
        self._deg_to_px_gain = deg_to_px_gain

        self._app = QApplication.instance()
        if self._app is None:
            self._app = QApplication(sys.argv)

        screen_geometry = _stimulus_geometry(self._app.screens(), screen_index,
                                             'MiddleScreenDotDisplay')

        self._widget = _MiddleOnlyDotWidget(diameter_px, background_gray, dot_gray,
                                             n_segments, active_segment_index)
        self._widget.setWindowFlags(Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self._widget.setGeometry(screen_geometry)

    def show(self):
        self._widget.show()

    def close(self):
        self._widget.close()

    def get_screen_width_px(self):
        """ The ACTIVE COLUMN's width in px (not the full spanned window's width) -- see class
        docstring for why. """
        _x0, w = self._widget._active_rect()
        return w

    def set_deg_to_px_gain(self, deg_to_px_gain):
        self._deg_to_px_gain = deg_to_px_gain
        self._neg_deg_to_px_gain = None   # one gain for both directions (the normal case)

    def set_deg_to_px_gains(self, neg_deg_to_px_gain, pos_deg_to_px_gain):
        """ A separate gain for negative and positive wheel positions -- for a per-animal
        direction-specific threshold, so the dot still reaches the edge at each direction's own
        threshold. set_deg_to_px_gain() goes back to one gain. """
        self._deg_to_px_gain = pos_deg_to_px_gain
        self._neg_deg_to_px_gain = neg_deg_to_px_gain

    def _gain_for(self, wheel_position_deg):
        neg = getattr(self, '_neg_deg_to_px_gain', None)
        return neg if (neg is not None and wheel_position_deg < 0) else self._deg_to_px_gain

    def clear(self):
        """ Blank/neutral active column (rest of the window stays black regardless) -- call
        between trials, before a decision period starts. Also resets the x-offset back to center,
        so a reappearing dot never starts from a stale off-center position left over from a
        previous trial's frozen spot. """
        self._widget.set_dot_visible(False)
        self._widget.set_x_offset(0)

    def set_position_deg(self, wheel_position_deg):
        """ Repositions the (already-visible) dot from the current wheel position, using
        deg_to_px_gain to convert wheel degrees to a pixel offset from the active column's own
        center. """
        self._widget.set_dot_visible(True)
        self._widget.set_x_offset(wheel_position_deg * self._gain_for(wheel_position_deg))

    def pump(self):
        """ Processes pending Qt events/repaints -- call repeatedly from an external polling loop
        instead of app.exec_() (which would block the calling thread). """
        self._app.processEvents()


# --- rig-wide defaults + factory -------------------------------------------------------------------
#
# This rig's monitor geometry (three physical dot-stimulus monitors bonded into one combined Qt
# screen -- see MiddleScreenDotDisplay's own docstring for how that was confirmed), dot size, and
# background/dot contrast are all RIG properties, not per-experiment choices -- every dot-coupled
# task script across every stage/project should show the dot the same way. Before this, each task
# script independently defined its own VAR_USE_MIDDLE_SCREEN_ONLY/VAR_DOT_SCREEN_INDEX/
# VAR_N_PHYSICAL_MONITORS_IN_SPAN/VAR_ACTIVE_MONITOR_INDEX/VAR_DOT_DIAMETER_PX and its own
# if/else DotDisplay-vs-MiddleScreenDotDisplay construction -- confirmed as a real, already-happened
# drift risk: stage2_threshold_staircase.py, stage4_clicks_direction.py, stage5_resume_staircases.py
# (formerly stage3_clicks_direction.py/stage4_resume_staircases.py, before a new Stage 3 was
# inserted), and dot_wheel_test.py were all still constructing a plain, full-spanned DotDisplay (never updated
# to match the middle-screen fix applied elsewhere), silently showing the dot smeared across all
# three physical monitors on this rig instead of confined to the middle one. create_dot_display()
# is the one place this rig's actual monitor/size/contrast configuration lives now -- a future
# remounting/resizing/recoloring only needs the DEFAULT_* constants below changed, not every task
# script individually. Any script with a genuine reason to differ can still override any of the
# factory's own parameters explicitly.
DEFAULT_USE_MIDDLE_SCREEN_ONLY = False        # False = full combined-window span across all three
                                               # physical monitors. True = confined to one column
                                               # (MiddleScreenDotDisplay) -- see that class's own
                                               # docstring; flip back if the dot should again be
                                               # confined to the middle monitor only.
DEFAULT_DOT_SCREEN_INDEX = 1                  # first dot screen; the window spans it and every
                                               # later screen (_stimulus_geometry), so this works
                                               # whether the panels are one bonded screen or three
                                               # separate ones. Falls back to 0 with a warning if
                                               # not found.
DEFAULT_N_PHYSICAL_MONITORS_IN_SPAN = 3       # confirmed via screens(): the combined Qt screen on
                                               # this rig is 6144px wide, 6144/3 = 2048px/panel.
                                               # Only used when DEFAULT_USE_MIDDLE_SCREEN_ONLY=True.
DEFAULT_ACTIVE_MONITOR_INDEX = 1              # 0=left, 1=middle, 2=right -- only used when
                                               # DEFAULT_USE_MIDDLE_SCREEN_ONLY=True.
DEFAULT_DOT_DIAMETER_PX = 480                 # UNCONFIRMED against training_protocol.md SS1.2's
                                               # 3-4 visual-deg spec -- same flag every dot-stimulus
                                               # script already carried locally. 3x the previous
                                               # 60px default, per explicit instruction.
DEFAULT_BACKGROUND_GRAY = 0                   # black background.
DEFAULT_DOT_GRAY = 255                        # white dot.


def scaled_diameter_px(diameter_scale=1.0, diameter_px=None):
    """ The dot diameter create_dot_display() draws for this diameter_scale (and base diameter_px,
    default DEFAULT_DOT_DIAMETER_PX) -- for logging it (DOT_DIAMETER_PX). """
    base = DEFAULT_DOT_DIAMETER_PX if diameter_px is None else diameter_px
    return int(round(base * diameter_scale))


def dot_fits_on_screen(screen_width_px, diameter_px, edge_fraction):
    """ True if a dot of diameter_px centred at edge_fraction of the half-screen-width (where the
    wheel-shaping stages freeze it at the threshold) is still fully on screen. """
    return edge_fraction * (screen_width_px / 2.0) + diameter_px / 2.0 <= screen_width_px / 2.0


def create_dot_display(diameter_px=None, background_gray=None, dot_gray=None, screen_index=None,
                        use_middle_screen_only=None, n_segments=None, active_segment_index=None,
                        diameter_scale=1.0):
    """
    diameter_scale (2026-12-21, optional): multiplies the diameter; the default 1.0 keeps every
    caller's size unchanged. The wheel-shaping stages pass staircase.DOT_DIAMETER_SCALE.
    The one place a task script should construct its dot display -- returns a MiddleScreenDotDisplay
    or plain DotDisplay per this rig's own DEFAULT_* constants above (identical public method
    surface either way, so callers never need to branch on which one they got). Every parameter
    defaults to this module's own rig-wide constant; pass an explicit value only to deliberately
    override it for one script.
    """
    diameter_px = scaled_diameter_px(diameter_scale, diameter_px)
    background_gray = DEFAULT_BACKGROUND_GRAY if background_gray is None else background_gray
    dot_gray = DEFAULT_DOT_GRAY if dot_gray is None else dot_gray
    screen_index = DEFAULT_DOT_SCREEN_INDEX if screen_index is None else screen_index
    use_middle_screen_only = (DEFAULT_USE_MIDDLE_SCREEN_ONLY if use_middle_screen_only is None
                               else use_middle_screen_only)
    n_segments = DEFAULT_N_PHYSICAL_MONITORS_IN_SPAN if n_segments is None else n_segments
    active_segment_index = (DEFAULT_ACTIVE_MONITOR_INDEX if active_segment_index is None
                             else active_segment_index)
    if use_middle_screen_only:
        return MiddleScreenDotDisplay(
            screen_index=screen_index, n_segments=n_segments,
            active_segment_index=active_segment_index, diameter_px=diameter_px,
            background_gray=background_gray, dot_gray=dot_gray)
    return DotDisplay(screen_index=screen_index, diameter_px=diameter_px,
                       background_gray=background_gray, dot_gray=dot_gray)
