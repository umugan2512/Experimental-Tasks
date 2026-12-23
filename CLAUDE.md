# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this repository is

This is **`Experimental-Tasks`**, the combined repo this lab actually works out of day to day:
PyBpod itself (a GUI application, built on PyForms/Qt, for controlling Bpod behavioral-experiment
hardware from Sanworks, maintained by the Champalimaud Foundation) as a git submodule, plus this
lab's own `_projects/` — real task code, training scripts, and the shared `training_log.xlsx` —
committed alongside it so the whole stack transfers cleanly across every behavior-box computer with
one `git clone` + `git submodule update --init --recursive`.

- `pybpod/` — the PyBpod application itself, as a git submodule pointed at **this lab's own fork**
  (`https://github.com/umugan2512/pybpod.git`, branch `save-local-changes`), not the official
  upstream (`github.com/pybpod/pybpod`, no push access there). See "Forked submodules" below for
  why, and for the same pattern applied one level deeper for the rotary encoder plugin.
- `_projects/` — this lab's real task code and training data (see "Local project data" below).
  Moved in as a real, mostly-committed part of *this* repo — no longer a separate, ungit'd sibling
  directory the way it was in the original single-machine `pybpod` checkout this was migrated from.
- `Calibration/` — hardware calibration tooling shared across every project (currently: liquid
  reward valve calibration; see "Liquid reward (valve) calibration" below) — a sibling of
  `_projects/`, not nested inside any single `_projects/<ProjectName>/`, since a rig's own physical
  calibration isn't specific to one experiment. The first top-level folder of this kind in the repo.
- `CLAUDE.md` (this file) — lives at this repo's own top level, not inside the `pybpod/` submodule,
  even though most of its historical content (the sections below down through "Architecture notes")
  was originally written for `pybpod` on its own. It now documents the whole combined repo.

### Submodules are not checked out by default

`pybpod/` itself, and everything under `pybpod/base/`, `pybpod/libraries/`, `pybpod/plugins/`, are
git submodules (nested — `pybpod` is `Experimental-Tasks`'s own submodule, and it in turn has ~17 of
its own). If any of these appear as **empty directories**, they have not been initialized — the
normal state right after a plain `git clone`. Before expecting to find real source code under those
paths, run:

```bash
git submodule update --init --recursive
```

Do not assume a submodule is "missing" or "broken" just because its folder is empty — check
submodule init status first (`git submodule status`, entries prefixed with `-` are uninitialized).
Confirmed the hard way: forgetting this step after the initial `Experimental-Tasks` migration left
every plugin folder (including the rotary encoder module, whose own local fixes this lab depends on
for hardware to work at all) completely empty, causing a real `AttributeError:
'RotaryEncoderModule' has no attribute 'discover'` crash mid-session.

## Forked submodules (pybpod itself, and the rotary encoder plugin)

Two submodules in this tree carry **real local changes this lab depends on** that don't exist
upstream, so both are pinned to a fork (not the official repo) on a branch literally named
`save-local-changes`:

- `pybpod` itself → `github.com/umugan2512/pybpod.git` — carries this repo's own `CLAUDE.md` (now
  superseded by the top-level copy, kept for history), `utils/install.py`'s local edit, and the
  from-scratch `pybpod-gui-plugin-hifi` package.
- `pybpod/plugins/pybpod-gui-plugin-rotaryencoder` → its own separate fork,
  `github.com/umugan2512/pybpod-gui-plugin-rotaryencoder.git` — carries `RotaryEncoderModule.discover()`
  (handshake-probes serial ports since a module's own USB connection is never reported over the
  Bpod relay — see "Hardware module notes" below), `BOOT_DELAY_S`/`HANDSHAKE_RETRIES`, retry-verified
  `set_zero_position()`/`set_thresholds()`, and `wheel_position_plot.py` (the "Wheel Position"
  live-plot GUI panel). **This whole plugin's local changes were originally uncommitted, vendored
  edits sitting directly in the submodule's working tree** — easy to lose entirely on any repo
  restructuring that doesn't specifically account for it (confirmed: got missed once already during
  the `Experimental-Tasks` migration, since a plain `git status` on the *parent* repo only shows a
  submodule as generically "dirty," not what's actually different inside it). **Before assuming any
  vendored/forked submodule's local state is "just pre-existing, unrelated" during a future
  restructuring, `cd` into it and run `git status`/`git diff` directly** — a submodule flagged dirty
  in the parent's own `git status` may be carrying real, load-bearing, never-upstreamed work.

**`pybpod/base/pybpod-api` is NOT forked, and is pinned to the official v1.8.2 release
(`4c9ced5`)** — its `origin` is the official `github.com/pybpod/pybpod-api.git`, with no push
access, so **never pin it to a local commit**. It used to be pinned to a local-only
`save-local-changes` commit (`df47a22`, `add_message(msg, flush)` + `register_value(flush=)`),
which exists on no remote: every other computer failed `git submodule update` with "pointing to a
commit that doesn't exist" (fixed 2026-10-28). What that commit provided now lives in this repo:
`_shared/bpod_trial_helpers.install_session_lock()` installs a locked `Session.add_message(msg,
flush)` (with a `SESSION_FLUSH_INTERVAL_S = 0.05` forced-flush floor) and routes `Session.__add__`
through it, on stock and patched pybpod-api alike, and `TrialRunner.register()` writes through it.
`df47a22` stays on that submodule's local branch for history only. The offline suite passes
against stock `4c9ced5` (checked by putting a `git archive` copy of it first on `PYTHONPATH`).

**Pushing order: forked submodules first, then `main`.** `records/sync_training_log.py`
(Sync Training Log) does it: `push_forked_submodules()` pushes the rotary fork's, then `pybpod`'s,
current branch if it is ahead of its remote. `pinned_commits_pushed()` then refuses to push a
`main` whose `pybpod`, `pybpod-api` or rotary gitlink isn't on GitHub. For a plain `git push`
by hand, push the same order yourself:
`git -C pybpod/plugins/pybpod-gui-plugin-rotaryencoder push origin save-local-changes`, then
`git -C pybpod push origin save-local-changes`, then `git push origin main`.
**Don't use `push.recurseSubmodules=on-demand`:** it reuses the superproject's refspec (`main`)
inside the submodules, which have no `main` branch, and the push fails ("src refspec main must
name a ref"). After pulling on another box: `git submodule update --init --recursive`. The rotary
fork's untested, never-pushed `12853a4` (display-rate decoupling) sits on its own local branch,
`display-rate-decouple`, not on `save-local-changes`.

Each fork's own remotes: `origin` = the fork (push access), `upstream` = the official repo (`git
fetch upstream` to pull in future official releases without losing the local branch). Each fork's
own `.gitmodules` entry in its *parent* repo (`Experimental-Tasks/pybpod/.gitmodules` for the
rotaryencoder fork) pins both the fork URL and the `save-local-changes` branch explicitly, so a
fresh `git submodule update --init --recursive` anywhere in the chain reliably resolves to the
fork with the local changes, not a stock upstream clone missing them.

**Editable installs must be re-pointed after any of this** — `utils/install.py`'s `pip install -e`
step links Python's site-packages to whatever directory it was run against; cloning/updating a
submodule alone does *not* automatically repoint an *already-installed* editable package. Confirmed
directly: after the migration, `pybpod_rotaryencoder_module.__file__` still resolved to the OLD,
pre-migration `pybpod` checkout on disk until `pip install -e` was re-run from inside the NEW
`Experimental-Tasks/pybpod/...` location for every package in `utils/install.py`'s
`SUBMODULES_FOLDERS` list.

## Repository layout

- `pybpod/base/` — the three core packages that make up PyBpod itself:
  - `pybpod` (`pybpod/base/pybpod/setup.py`) — the top-level PyPI package and `start-pybpod`
    console-script entry point (`pybpodgui_plugin.__main__:start`).
  - `pybpod-api` — low-level Python API / driver for talking to the Bpod device over serial.
  - `pybpod-gui-api` — GUI-facing API layer between `pybpod-api` and the GUI plugin.
  - `pybpod-gui-plugin` — the main PyForms-based GUI application (Setups, Subjects, Boards, running
    protocols).
- `pybpod/libraries/` — shared/forked dependencies vendored as submodules rather than plain pip
  deps: `pyforms-gui`, `pyforms-generic-editor`, `logging-bootstrap`, `safe-collaborative-architecture`.
- `pybpod/plugins/` — optional GUI plugins that extend `pybpod-gui-plugin` via the generic-editor
  plugin system (each is independently versioned and pip-installable): session history, timeline,
  trial-timeline, stmdiagram, emulator, waveplayer, soundcard, **rotaryencoder** (forked, see
  above), **hifi** (from-scratch driver for the Sanworks HiFi HD audio module, lives in the
  `pybpod` fork directly, no separate upstream), alyx, and a terminal plugin (`pge-plugin-terminal`).
- `pybpod/docs/` — Sphinx documentation source, published to Read the Docs
  (https://pybpod.readthedocs.io/) — describes upstream PyBpod, not this lab's own task code below.
- `pybpod/utils/` — dev/release tooling (see Commands below).
- `_projects/` — this lab's own task code and training data, see below.

Because every `pybpod/` submodule is its own package with its own version pin, cross-cutting changes
(e.g. a new feature touching both `pybpod-api` and `pybpod-gui-plugin`) require editing multiple
submodules and bumping their versions independently — check `pybpod/CHANGELOG.rst` for the
shared-versioning history (PyBpod's own version has been kept in sync with `pybpod-api`,
`pybpod-gui-api`, and `pybpod-gui-plugin` since v1.8.0).

## Local project data (`_projects/`)

`_projects/` is a **real, mostly-committed subfolder of this repo** (not an external sibling
directory the way it was before the `Experimental-Tasks` migration). Each subfolder is one PyBpod
GUI project — e.g. `_projects/AuditoryEvidenceAccum/` — containing a `<ProjectName>.json` descriptor
plus `boards/`, `experiments/`, `subjects/`, `tasks/`, and `users/` folders that the GUI reads/writes
when a project is open.

**Only actual code (and one specific data file) gets committed here — everything else is
gitignored, deliberately and strictly**, per this repo's own `.gitignore`:
- `tasks/` (the real task scripts) — committed, this is source code.
- `_projects/*/records/training_log.xlsx` — committed, an explicit exception to "no non-code
  files" (along with session data, next bullet). See "Multi-box training-log sync" below for why this one file is special.
- `AuditoryEvidenceAccum/experiments/` session folders (session CSV, `_struct.json`/`.mat`, video
  timestamps) — **committed to `main`** (since 2026-10-13, reversing an Oct 9 change that had
  gitignored the whole folder), so every box can see every box's sessions. Still gitignored inside
  it: `session_video.avi`, `session_video_latest.jpg`, launch `*.log`s, session-local
  `user_settings.py`, and the setup-level `experiments/*/setups/*/*.json` (they name the box's own
  board). Committed by `records/sync_training_log.py` (see "Multi-box training-log sync").
- `boards/`, `subjects/`, `users/`, and `Tests/experiments/` — gitignored. Board/subject configs are
  box-specific (different COM ports per machine).
- `docs_local/` (design docs like `training_protocol.md`, bench-test docs like
  `HARDWARE_TEST_EXAMPLES.md`) — gitignored. These exist locally on this machine but are
  deliberately not shared via git; treat them as this machine's own reference material, not
  something every box needs a copy of.
- Any generated, non-`training_log.xlsx` artifact (`session_startup_checklist.xlsx`/`.md`, `.png`
  validation plots, `*_struct.mat`/`.json` session exports) — gitignored, regenerable/local-only by
  design.

Don't assume something is missing from a fresh clone just because it's not in git — `docs_local/`,
real session data, and machine-specific board/subject config all need to exist locally on each box
independently (the GUI creates/writes most of it automatically; design docs need a manual copy).

## Commands

Development environment (Python 3.6, conda-based), from this repo's own top level:

```bash
conda create -n pybpod-environment python=3.6
activate pybpod-environment   # Windows; use `conda activate` on macOS/Linux
git submodule update --init --recursive   # pulls in pybpod/ AND its own ~17 nested submodules
cd pybpod && python utils/install.py      # pip install -e each submodule, then generate user_settings.py
cd ..
start-pybpod                              # run the application
```

Confirmed working on this machine's `pybpod-environment` conda env (Python 3.6.13):`start-pybpod`
launches the Qt GUI and stays resident in its event loop. A one-line `WARNING ... Plugins path was
not defined by user` on startup is expected/benign, not a failure.

`pybpod/utils/install.py` does two things, run from *inside* `pybpod/`:
1. `pip install -e` every folder listed in `SUBMODULES_FOLDERS` (all of `base/`, `libraries/`,
   `plugins/`, resolved relative to `pybpod/`) so the whole stack is editable in-place. **Re-run
   this (or at least the `pip install -e` loop) any time a submodule gets re-cloned/updated** — an
   existing editable install does not automatically follow a submodule to a new location; see
   "Forked submodules" above. `base/pybpod` itself — the package whose `setup.py` actually defines
   the `start-pybpod` console-script entry point — is deliberately listed **last** in
   `SUBMODULES_FOLDERS`, after every other package it depends on (it pins exact versions of
   `pyforms-gui`, `pybpod-api`/`pybpod-gui-api`/`pybpod-gui-plugin`, and every `plugins/` package):
   installing it earlier would make `pip` try to satisfy those pins from PyPI instead of the local
   editable installs, since they wouldn't exist yet at that point in the loop. Confirmed as a real
   gap during a from-scratch machine setup: `base/pybpod` was missing from this list entirely for a
   time, so `python utils/install.py` alone left `start-pybpod` unregistered (`pip show pybpod` /
   `where start-pybpod` both came up empty) even though every other submodule installed cleanly —
   needed a separate `pip install -e base/pybpod` run last to fix it.
2. Writes `user_settings.py` (if it doesn't already exist, inside `pybpod/`) with
   `GENERIC_EDITOR_PLUGINS_LIST` set to the default plugin set (`pybpodgui_plugin`,
   `pybpodgui_plugin_timeline`, `pybpodgui_plugin_session_history`). **This file is gitignored
   (machine-specific) and does NOT travel with the repo** — a fresh box needs its own copy,
   customized with whatever plugins that box actually needs (e.g. `pybpod_rotaryencoder_module`,
   `pybpodgui_plugin_trial_timeline`, and `PYBPOD_API_MODULES = ['pybpod_hifi_module',
   'pybpod_rotaryencoder_module']` for the modules this lab's tasks actually use) — copying it from
   another already-set-up box is the fastest way to get a new one going. Confirmed as a real
   failure mode: a box with only the *default* `user_settings.py` silently loses the "Wheel
   Position" live-plot feature (and any other non-default plugin) with no error, since the GUI just
   never loads a plugin package that isn't in `GENERIC_EDITOR_PLUGINS_LIST`. **A second, related
   failure mode, confirmed directly**: `start-pybpod` resolves `user_settings.py` off
   `sys.path.insert(0, os.getcwd())` — i.e. off whatever directory it happens to be launched
   *from*, not a fixed repo-relative path. `pybpodgui_plugin/__main__.py`'s own fallback, on
   `ModuleNotFoundError`, silently creates (if one doesn't already exist) `~/user_settings.py`
   (the OS user's home directory) with only `GENERIC_EDITOR_PLUGINS_LIST = ['pybpodgui_plugin']` —
   no rotaryencoder, no timeline, no session-history, no trial-timeline — and uses it with **no
   error or warning of any kind**. Confirmed as a real, already-hit failure mode on this machine:
   launching `start-pybpod` from a PowerShell `cd`'d somewhere other than `pybpod/` silently picked
   up a genuinely ancient (dated 2020, unrelated prior use of this machine) minimal home
   `user_settings.py`, which manifested as every session's right-click context menu showing *only*
   "Remove" — none of the timeline/session-history/rotaryencoder/trial-timeline menu items, since
   none of those plugins were in that stale file's list at all (traced all the way down through
   `pyforms_generic_editor`'s plugin-mixin composition mechanism before finding the real cause was
   this cwd-dependent fallback, not a code bug — the composed `Session` class is provably correct
   when the right `user_settings.py` is actually in use). Fixed by overwriting the stale home file
   to match `pybpod/user_settings.py` exactly, so it now works correctly as a fallback regardless of
   launch directory — but the underlying cwd-dependency itself is unchanged, so **always `cd` into
   `pybpod/` before running `start-pybpod`** rather than relying on this fallback catching every
   case; a *different* home directory (a different Windows user account, a different machine) would
   still hit the same silent-wrong-plugin-list trap unless its own `~/user_settings.py` is checked.

There are OS-specific conda environment files under `pybpod/utils/` (`environment-windows-10.yml`,
`environment-ubuntu-17.10.yml`, `environment-macOSx.yml`) with pinned native deps (Qt, PyQt, HDF5,
etc.) — use the one matching the dev machine's OS instead of a fresh `conda create` if native builds
are an issue.

There is no build/lint/test tooling at the top level of either `Experimental-Tasks` or `pybpod`
itself (no top-level `pytest.ini`, `tox.ini`, or CI test workflow). `_projects/`'s own offline test
suite is `_projects/AuditoryEvidenceAccum/tasks/_wheel_shaping_shared/validate_wheel_shaping.py` —
run it after any change to `staircase.py`/`direction_tracker.py`/`session_csv_parser.py`/
`build_training_log.py`'s merging logic (see "Wheel-shaping training stages" below); it needs no
hardware.

### Versioning / release

- `pybpod/base/pybpod/.bumpversion.cfg` drives version bumps for the top-level `pybpod` package via
  `bump2version`/`bumpversion`, run from `pybpod/base/pybpod/`. It keeps `setup.py`,
  `../../docs/source/conf.py`, and `../../README.md` in sync.
- `pybpod/utils/deploy-pypi.py` walks `libraries/`, `base/`, and `plugins/`, compares each
  submodule's local `setup.py --version` against the latest release on PyPI, and runs `sdist
  bdist_wheel` + `twine upload` for any that are ahead. This is a real publish action — do not run
  it without the user's explicit intent to release.

## Hardware module notes

Custom Bpod hardware modules (e.g. `pybpod-gui-plugin-soundcard`, `pybpod-gui-plugin-hifi`,
`pybpod-gui-plugin-rotaryencoder`, all under `pybpod/plugins/`) follow a consistent two-file
pattern: `module_api.py` (direct USB connection to the module for hardware-facing calls) +
`module.py` (a `BpodModule` subclass — the state-machine-relay side that self-announces to Bpod,
e.g. `HiFi1`, `RotaryEncoder1`). `pybpod/plugins/pybpod-gui-plugin-hifi/` (package
`pybpod_hifi_module`) is a from-scratch driver added this way for the Sanworks HiFi HD audio module
(no prior Python support anywhere); it lives directly in this lab's own `pybpod` fork, not a
separate upstream submodule like the other `plugins/` entries — a deliberate open decision, not an
oversight.

Durable facts/gotchas about this module layer and Bpod hardware in general:

- A module's own USB connection is a **separate physical connection** from the Bpod state
  machine's own COM port (Serial1-5 relay) — nothing about a module's own USB port is ever
  reported over that relay, so it's always either hardcoded or auto-discovered by handshake
  probing (e.g. `RotaryEncoderModule.discover()`, `HiFiModule.discover()`), never read off the
  connected `Bpod` object.
- Two separate, easy-to-conflate registration mechanisms in `user_settings.py`:
  `PYBPOD_API_MODULES` (module *classification* — must include a module's package name for
  `BpodModules.create_module()` to instantiate its custom class instead of a generic `BpodModule`)
  vs. `GENERIC_EDITOR_PLUGINS_LIST` (GUI *menu*/plugin registration, handled by
  `pyforms-generic-editor`). A module package usually needs to be in both to work end-to-end in
  the GUI.
- **A task's own `PYBPOD_API_MODULES` may silently not apply to it.** Each session folder under
  `_projects/.../experiments/.../setups/.../sessions/<timestamp>/` gets its own auto-generated
  `user_settings.py` (board/serial/session identity only — no `PYBPOD_API_MODULES` key at all),
  and `board_com.py`'s `run_task()` launches the task as `subprocess.Popen(['python',
  task.filepath], cwd=self._running_session.path, ...)` — i.e. with that session folder as `cwd`,
  not the project root where the real `user_settings.py` (with `PYBPOD_API_MODULES` set) lives.
  `BpodModules.create_module()` only populates its custom-class registry once, the first time
  it's called, from whatever `conf.PYBPOD_API_MODULES` resolves to at that moment — if that's the
  session-local file (empty list), every custom module for the rest of that process resolves to a
  plain `BpodModule`, not its intended subclass, even though the *project's* `user_settings.py`
  looks correctly configured. Confirmed on hardware: `rotary_bpod_module.create_resetpositions_trigger()`
  raised `AttributeError: 'BpodModule' object has no attribute ...` for exactly this reason, while
  `hifi_bpod_module.load_message(...)` right next to it worked fine — because `load_message()` is
  defined on the `BpodModule` *base* class itself, so it works regardless of classification, but
  any subclass-only convenience method (like `RotaryEncoder.create_resetpositions_trigger()`)
  won't exist on the resolved instance. **Don't assume a module resolved via
  `next(m for m in my_bpod.modules if ...)` is actually its custom subclass inside a task script** —
  prefer building any subclass-specific serial message manually via the always-available
  `load_message()` plus the subclass's own command-byte class constants (importable directly from
  the class, no instance/classification needed), e.g.
  `rotary_bpod_module.load_message([RotaryEncoder.COM_SETZEROPOS, RotaryEncoder.COM_ENABLE_ALLTHRESHOLDS])`
  instead of `rotary_bpod_module.create_resetpositions_trigger()`.
- The rotary encoder board resets when a new serial connection opens and needs ~2s before it
  reliably responds to a handshake (`pybpod/plugins/pybpod-gui-plugin-rotaryencoder/
  pybpod_rotaryencoder_module/module_api.py`'s `BOOT_DELAY_S`/`HANDSHAKE_RETRIES`).
- Rotary encoder firmware disables a threshold the instant it fires, until
  `enable_all_thresholds()` (or `;` with a bitmask) re-arms it — **only the crossed threshold, not
  the whole set** (corrected 2026-10-22; this file used to say the whole set disarms). Confirmed
  in real Stage 1 session CSVs: after `RotaryEncoder1_2` (+threshold) fired, `RotaryEncoder1_1`
  (−threshold) still fired later in the same trial, while the wheel went to +66° with no second
  +event. MATLAB's `RotaryEncoderModule.enableThresholds()` doc says the same ("Thresholds are
  automatically disabled when crossed"). Consequence: a crossing during a state that isn't
  listening for it silently uses up that side for the rest of the trial — see the Stage 1
  `PreDotDelay` bug below.
- **A relay serial message (`load_serial_message`/`BpodModule.load_message`) is capped at 3 bytes**
  by `pybpod-api` (`_bpodcom_load_serial_message` raises past that). So `[Z, '#', code]` fits but
  `[Z, E, '#', code]` doesn't, which is why the stage scripts' first state sends `[Z, '#', code]`
  and the thresholds are re-armed over the rotary's USB (`rotary_setup.arm_for_trial()`) right
  before RUN.
- The rotary encoder's own firmware threshold-crossing *events* have shown an unexplained drift
  from what `current_position()` itself reports (which has been reliable and internally
  consistent) — don't depend on the firmware comparator for anything precision-sensitive; poll
  `current_position()` from Python instead.
- **`states_durations` contains an entry for every state *defined* in a state machine, not just
  ones actually visited** — Bpod logs a synthetic `(nan, nan)` duration for states never entered.
  `'SomeState' in trial.states_durations` is therefore **always true** regardless of whether that
  state actually ran; check the entry's start timestamp is a real float instead
  (`not math.isnan(durations[-1][0])`), or use `Trial.get_all_timestamps_by_event()`.
- **`Trial.events_occurrences` is a `list` of `EventOccurrence` objects, not a dict** —
  `.events_occurrences.items()` raises `AttributeError`. Use
  `Trial.get_all_timestamps_by_event()` (in `pybpod-api/pybpodapi/com/messaging/trial.py`) to get
  a `{event_name: [timestamps]}` dict instead.
- **Unbounded `thread.join()` around a `run_state_machine()` call risks hanging Kill.**
  `run_state_machine()`'s kill handling (`bpod_base.py`) calls `exit(0)` **from inside** the
  function once it reads a `kill` command off stdin, unwinding through any `try/finally` wrapped
  around the call. If that `finally` does an unbounded `join()` on a background thread that also
  talks to hardware and is ever mid-stall, Kill will appear to hang indefinitely even though the
  kill command was received and processed. Give such a join a bounded `timeout=`.
- **The lick input is per box, not always `Port1In`** (2026-11-04). training01's OPB815WZ IR
  beam break doesn't register on the Bpod lick port, so an Arduino
  (`Calibration/arduino_lick_relay/`) relays it into **BNC In 2**: `BNC2High` = lick in,
  `BNC2Low` = lick out. `_shared/lick_input.py` maps `COMPUTERNAME` to the channel
  (`LICK_INPUT_BY_COMPUTER`; default `Port1`).
  - Stages 1–5 take `LICK_IN, LICK_OUT = lick_input.lick_events()` and register a session-level
    `LICK_INPUT` value.
  - `TrialRunner.register_port_events()` defaults to the same events.
  - The parser files each trial's `('<in>', '<out>')` as `trial['lick_events']`, from the
    session's `LICK_INPUT`, or Port1 when the session has none.
  - Read licks through `session_csv_parser.lick_ins()`/`lick_outs()`/`trial_licks()`, never
    `events['Port1In']` directly. Otherwise training01's licks silently vanish from consumption
    windows, the water cap, the training log and the dashboard.
  - The `Tests/` bench scripts still hardcode `Port1In`.
  - **Since 2026-11-12, licks are logged as `Port1In`/`Port1Out` on every box**, so one script
    reads every box's new sessions the same way. `TrialRunner` calls
    `lick_input.name_lick_events(bpod)`, which relabels the physical lick events in
    `bpod.hardware.channels.event_names` (positional, like `PC_EVENT_CODES`). On training01 that
    turns `BNC2High`/`BNC2Low` into `Port1In`/`Port1Out`, and the unwired physical Port1 into
    `Port1In_unwired`/`Port1Out_unwired`. `lick_events()` with no argument returns the logged names.
    Sessions register `LICK_INPUT=Port1` (the names in the CSV) and `LICK_INPUT_PHYSICAL` (the real
    wiring, `BNC2` on training01). Older training01 sessions (`LICK_INPUT=BNC2`, `BNC2High` rows)
    were left as they are; the parser still reads them through `LICK_INPUT`. `rig_check.py` opens
    the Bpod without `TrialRunner`, so it still shows physical names.
- **Board console output** (`print()` inside a running protocol) only appears if the relevant
  Board's **Console** window has been explicitly opened (and stays open) in the GUI —
  `pybpodgui_api/models/board/board_com.py`'s `log2board()` silently drops output otherwise.
- **Known hazard, still unexplained**: triggering a custom Bpod-module output (a message
  registered via `Bpod.load_serial_message`, fired through `output_actions` on a `SerialN`
  channel) a *second* time within the same trial has reliably hung `run_state_machine()`
  indefinitely in testing; root cause unknown. Work around it (e.g. bake multiple events into one
  waveform triggered once) rather than firing a module output more than once per trial. This is
  specifically about relay-triggered *outputs* to a module — distinct from a module's own *input*
  events (e.g. threshold-crossing) driving `state_change_conditions`, which has not shown this
  hang.
- Redrawing/requerying a UI element off a growing `session.data` table on every timer tick is
  O(session-length) per tick and will make long sessions unresponsive (see
  `pybpod-gui-plugin-rotaryencoder`'s `wheel_position_plot.py` — now lives in that plugin's own
  fork, see "Forked submodules" above — added as a "Wheel Position" right-click option on session
  tree nodes, mirroring `pybpodgui_plugin_trial_timeline`'s
  session-treenode files). Slice only new rows (`iloc[rows_read:]`) instead of re-querying
  everything, and use persistent, updatable plot artists instead of clear-and-replot every tick —
  same "only touch what changed" principle on both the data and rendering side.

## Poisson-clicks / wheel-turn evidence-accumulation task

Building toward a wheel-turn analog of the Brunton-style Poisson-clicks 2AFC task — see
`_projects/docs_local/design_docs/mouse_auditory_accumulation_paradigm.md` (gitignored, see "Local
project data" above) for the original design and its `## 13. Implementation amendments` section for
how the built version deliberately diverges from it
(wheel-turn choice + single valve, not lick spouts on retractable arms).

**Two code locations, split by how reusable each piece is:**
- `_projects/_shared/` — protocol-*agnostic* Bpod trial-loop plumbing, usable by any task in any
  GUI project (a sibling of every project, not nested inside one — deliberately, since "used
  across protocols during training" was the stated goal, not just within `Tests/`):
  `bpod_trial_helpers.py` (`TrialRunner` — background WHEEL_POS-publishing thread, bounded-join
  `run_trial_state_machine()`, hold-to-init wait — plus standalone `was_visited()`),
  `rotary_setup.py` / `hifi_setup.py` (module connection boilerplate, the rotary reset-trigger and
  HiFi STOP_ALL relay-message builders, `set_and_enable_thresholds()`). Extracted after
  `wait_for_held_steady()`/`trial_poll_loop()`/`run_trial_state_machine()`/`was_visited()` were
  found duplicated near-verbatim across `wheel_turn_reward.py` and the two `hifi_*` scripts below
  (with `wheel_turn_reward.py`'s copy already quietly drifted out of sync, missing a later Kill-race
  fix) — **check here before writing a new copy of trial-loop/module-connection boilerplate for
  any future protocol.** State-machine *construction* (which states, which transitions) is
  deliberately not here — that stays protocol-specific, in the task script itself.
- `_projects/Tests/tasks/` — the protocols themselves:
  - `poisson_clicks_test/` — shared *within this paradigm only* (not generic enough for
    `_shared/`): `click_train.py` (difficulty grid, per-side floored-Poisson click generation,
    waveform assembly for the HiFi module) and `live_plots.py` (`LiveBenchPlots`, one combined
    matplotlib window: click raster; psychometric/rewarded-trial-lick-raster/outcome-tally row;
    full-session lick timeline), plus `validate_click_train.py` (offline stats validation, no
    hardware needed).
  - `hifi_singleside_test/`, `hifi_alternating_easy_test/` — actual GUI-runnable protocols (proper
    task folders: matching `.py`/`.json`/`__init__.py`) that import both the above and
    `_shared/` from their respective sibling/cross-project locations rather than duplicating them.
  - `wheel_turn_reward.py` still has its own local, now out-of-sync copies of the trial-loop
    helpers — not yet migrated to `_shared/` (flagged as a clear next candidate, not an oversight).

Durable facts/gotchas from building this:

- **A GUI task subprocess can cleanly import sibling modules from *another* task folder** via
  `sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '<folder>'))`
  at the top of the script — confirmed against `board_com.py`'s actual `run_task()`, which launches
  `subprocess.Popen(['python', os.path.abspath(task.filepath)], cwd=self._running_session.path,
  ...)`. Because that's a genuine subprocess invocation of the script's own absolute path,
  `__file__` always resolves to the task's real location regardless of the subprocess's `cwd`
  (which is the *session* folder, not the task folder) — this is how the shared
  `click_train.py`/`live_plots.py` above stay a single copy instead of being duplicated into every
  task folder that uses them.
- **Floored-Poisson click-train rate correction**: generating inter-click intervals as
  `max(Exponential(1/r), floor)` (clip up to a refractory floor) always undershoots the *realized*
  rate relative to the nominal `r` fed in, because clipping only ever lengthens intervals. Closed
  form: `realized_rate(r) = 1 / (floor + (1/r)*e^(-r*floor))`, strictly monotonic in `r` (derived
  from `E[max(X,floor)]` for `X~Exponential(r)` via the memoryless property) — so solving it
  backwards (a one-time root-find per target rate, e.g. `scipy.optimize.brentq`) gives the
  "attempt rate" that actually realizes a given nominal rate after flooring. Worth remembering for
  any future refractory-limited point-process generator, not just this task.
- **A Bpod state with no `state_change_conditions` tied to a given event silently ignores that
  event even if the hardware fires it** — Bpod still logs it in the trial's raw event list, it
  just never triggers a transition. Compare event timestamps against the state's own known
  `state_timer` window to catch input that arrived while nothing was listening for it, rather than
  trusting the choice-mapping logic alone.
- **Don't gate a reward/scoring decision on a background-thread timer re-arming hardware state**
  (e.g. re-enabling rotary thresholds once elapsed time crosses a boundary) — a background thread
  can't preempt a blocking `run_state_machine()` call, so any such timer has real slop (confirmed
  ~0.1s), enough for stale pre-choice wheel drift to immediately re-trigger the instant it's
  re-armed and score a trial off drift rather than a genuine choice. A background poll thread is
  fine for something purely informational to a human (e.g. a print cue); anything that gates a
  reward should instead be a native Bpod `output_actions` entry fired on the real state transition
  — exact lockstep with hardware, no Python timing involved.
- **A background thread can never signal into an already-running `run_state_machine()` call** —
  confirmed via `bpod_com_protocol.py`: `manual_override`/`trigger_output`/`trigger_softcode` all
  write the *same* physical Bpod USB connection that call's own blocking loop is reading, so a
  second thread calling any of them concurrently is genuinely unsynchronized access, not a style
  choice. The only thread-safe channel into a running trial (`self.stdin`, polled once per loop
  iteration inside `run_state_machine()` itself) is wired to the GUI's own subprocess management
  for Stop/Kill, not usable by a same-process background thread. Consequence: anything a
  background thread alone can detect (a Python-computed condition with no native Bpod event behind
  it) can only be *acted on* once the current call returns — never mid-call.
- **Wheel position now comes from the rotary's own USB stream, not polling** (since 2026-10-22, all
  5 AuditoryEvidenceAccum stages; `_shared/rotary_stream.py`, `TrialRunner(use_stream=True)`) —
  MATLAB Bpod_Gen2's own approach (`RotaryEncoderModule.m` `startUSBStream()`/
  `readUSBStream(eventCode)`). The firmware pushes 7-byte `P` (position + module-clock time) and
  `E` (type, code, time) messages. A reader thread that **only ever reads** the port parses them,
  so it can't collide with anything (the reason the poll thread below crashed was that it WROTE).
  Consequences and rules:
  - **No logging gap at trial onset any more.** Sample times come from the module clock, mapped to
    host time via the minimum observed USB latency (`WHEEL_CLOCK_OFFSET` rows, logged per flush).
  - **While streaming, never send a rotary command that reads a reply byte** — `current_position()`,
    `set_zero_position()` (it verifies with `Q`), `set_thresholds()`,
    `enable/disable_evt_transmission()`. Either the stream eats the ack or the ack read eats stream
    bytes. MATLAB enforces the same rule (`assertNotUSBStreaming`). Use `runner.current_position()`,
    and wrap the rare ack command in `with runner.stream.paused():` (between trials only).
    `rotary_setup.set_and_enable_thresholds(..., stream=runner.stream)` does that for you.
    No-reply commands (`Z`, `E`, relay `#`) are safe at any time.
  - Event transmission is enabled once per session and never toggled per trial (MATLAB's
    `sendThresholdEvents`).
  - The stream tick unit (µs on fw v6 per MATLAB, ms per pybpod's own `read_stream()`) is
    auto-detected against host time. **None of this is verified on hardware yet** — run
    `_projects/Tests/tasks/rotary_stream_test/` (it prints PASS/FAIL per assumption) before the
    first real session on this code.
  - Every `Tests/` script still uses the old polling path (`use_stream=False`, the default),
    untouched.
- **(Historical, polling mode only) Never run a continuous background poll thread on the rotary's
  serial connection.** Confirmed
  the hard way: a session-long `WHEEL_POS` poll thread (replacing the per-call-scoped one
  `TrialRunner.run_trial_state_machine()` spawns and joins around each Bpod call) crashed real
  sessions with `SerialTimeoutException: Write timeout` raised from the *main* thread's own
  `rotary.enable_evt_transmission()` -> `module_api.py` -> `arcom.write_array()`, in 4 of 6
  consecutive attempts (traced in those sessions' own CSV error rows). The rotary's USB connection
  has no request/response multiplexing of any kind, so a poll thread writing `COM_GETCURRENTPOS`
  continuously genuinely collides with every main-thread write (`set_zero_position()`,
  `set_thresholds()`, `enable_evt_transmission()`), and `rotary_lock` does not save you — it
  serializes the writes but the poll thread still holds it often enough to push a main-thread write
  past its own serial timeout. Polling only *inside* a `run_state_machine()` call (the original
  design, reverted back to) works because the main thread is blocked in that call and issues no
  rotary writes for its duration. The known cost of that design is a real wheel-logging blind
  window (~0.1-0.6s) at every trial onset, where the per-trial rotary re-zero/threshold writes
  happen and nothing is polling — a deliberate, accepted trade-off, not an oversight. Same episode
  also re-established that `TrialRunner.wait_for_held_steady()`'s `require_no_lick=True` branch is
  **dead code on purpose**: every one of the 5 stage scripts passes `False`, and flipping them to
  `True` (to restore native lick visibility during the hold-wait by sending a retrying
  `HoldCheck`/`LickDuringHold` machine) was part of the same reverted change. Don't flip it back
  without testing it in isolation, on hardware, as its own change.
- **`Port1In` (a lick sensor) has no "read current state" API outside a running state machine in
  `pybpod-api` — but the firmware itself does support one, which `pybpod-api` simply never wraps.**
  Checked `bpod_base.py`/`bpod_com_protocol.py`: `manual_override`/`trigger_input` only *set*
  outputs; a digital input is only observable while some state machine is actively listening via
  `state_change_conditions`. MATLAB Bpod (`sanworks/Bpod_Gen2`,
  `Functions/Internal Functions/ReadBpodInput.m`) shows the state machine accepts an `'I'` opcode
  plus a channel number and returns that input's instantaneous high/low state over USB with no
  state machine running at all — so an any-time input *query* is a real, unused firmware
  capability here. It is NOT equivalent to event reporting, though: `Functions/RunStateMachine.m`
  confirms timestamped In/Out *edges* still only arrive inside its own
  `while BpodSystem.Status.InStateMatrix` loop, with no background streaming mode anywhere. Polling
  `'I'` from Python would therefore sample state at the poll rate and miss any contact shorter than
  one interval, and would put continuous traffic on the main Bpod connection (see the rotary hazard
  directly above for how that class of thing has already gone wrong once). Rotary encoder *threshold-crossing events* are the same way (need a
  running machine *and* `enable_evt_transmission()`), but the rotary's own `current_position()` is
  independently pollable from Python at any time via its separate USB connection, regardless of
  Bpod. This is why this task's cue-period abort detection could go **fully native** once a second
  pair of rotary thresholds (at the abort tolerance) was added: `CuePeriod`'s own
  `state_change_conditions` listen for both `Port1In` (`-> EarlyLick`) and the new threshold
  crossings (`-> WheelAbort`) directly, giving the wheel-abort check the same instant, in-band
  reaction as the lick check — no background thread involved in that decision at all anymore (an
  earlier version used one, flagging a Python-only wheel-abort_event for the main thread to check
  after the call returned, which meant a `WheelAbort` couldn't stop cue playback until the whole
  cue duration had already elapsed).
- **Hold-to-init still needs the hybrid (Bpod-chunk + background-thread) pattern, unlike
  wheel-abort, because the wheel-steadiness check itself isn't expressible as a native Bpod event**
  — it's "hasn't moved more than X° at any point in the trailing N-second window," a continuous
  rolling-window computation Bpod's own threshold-crossing events can't reproduce (only "did a
  crossing happen," not "stayed within bounds the whole time"). `TrialRunner.wait_for_held_steady()`
  (`_shared/bpod_trial_helpers.py`) runs that unchanged Python algorithm in a background thread,
  concurrently with the foreground repeatedly sending a short `HoldCheck`/`LickDuringHold` Bpod
  machine to gate on licking too — looping until both conditions hold at once, since (per the
  bullet above) neither side can cancel or signal the other mid-call.
- **`Consumption`/`ErrorConsumption` are lick-detection windows lumped together with whichever ITI
  follows, not a separate fixed duration stacked before it.** After `Reward`, `Consumption` listens
  for `Port1In` and exits into `ITI` the instant a lick occurs, or once the full
  `VAR_CONSUMPTION_WINDOW_S` elapses if it never does; the mirrored `ErrorConsumption` (entered
  instead of going straight from `WheelDotPeriod` to `IncorrectITI`) does the same, leading into
  `IncorrectITI` either way. Total post-outcome time is therefore variable trial-to-trial, not
  fixed. Whether the animal licked at all during that window (`consumption_licked`, logged as
  `CONSUMPTION_LICKED`) is a second, independent disengagement signal in
  `trial_scheduler.should_stop_session()` alongside the original no-response-to-cue one — a mouse
  that keeps turning the wheel but stops checking for/consuming the outcome can still trip the
  circuit-breaker.
- **A rate computed as "fraction of the last N trials" silently degrades to pure noise once fewer
  than N trials exist** — `history.recent(n_lookback)` returns however many trials are actually
  available if there are fewer than `n_lookback`, so a rate check with no minimum-sample gate can
  fire off a single early data point (e.g. trial 1's lone no-response/no-lick trial = "100% rate").
  Confirmed on hardware: a session's circuit-breaker fired after trial 1 for exactly this reason.
  `trial_scheduler.should_stop_session()`'s rate checks (both the no-response one and the newer
  no-consumption-lick one) now require `len(history) >= window_size` before trusting the rate at
  all — mirrors the `has_full_window` gate `PerformanceMonitor`'s remedial-easy trigger already
  used. Worth remembering for any future "rate over a trailing window" check, not just this one.
- **`draw_side_debiased()`'s raw output can still produce long, structurally predictable
  `TRIAL_SIDE` runs purely by chance** — the `P_RIGHT_CLIP=(0.15,0.85)` bound only keeps the
  *target probability* from running away, it does nothing about the *realized sequence*
  occasionally drawing a long same-side run OR a long strict-alternation run (`R L R L R L R...`),
  either of which a mouse could learn to automate off instead of attending to the stimulus.
  Confirmed on hardware: a real session showed a 7-trial alternation and a 5-trial same-side run.
  `draw_side_debiased_capped()` wraps `draw_side_debiased()` and forces a flip whenever honoring
  the natural draw would extend either pattern past `MAX_SAME_SIDE_RUN`/`MAX_ALTERNATION_RUN`
  (3 trials each) — this is what the task actually calls now, not `draw_side_debiased()` directly.
- **A live per-trial plot and a live full-session plot need different time bases** — a panel that
  resets every trial (e.g. lick timing relative to that trial's own reward) can't just be
  concatenated across trials to get a full-session view, since each trial's own zero point is a
  different absolute time. A continuously-growing panel needs absolute session-elapsed time
  (matching how `WHEEL_POS` is logged, as `now - log_python_t0`) — add back whatever wall-clock
  offset was subtracted out.
- **Fatal interpreter crash** (`Fatal Python error: PyEval_RestoreThread: NULL tstate`) hit twice in
  `full_protocol_lookback_test.py`, mid-trial, inside the `WHEEL_POS`-publishing poll thread's
  `time.sleep()` (`bpod_trial_helpers.py`'s `_trial_poll_loop`) — a CPython-internal GIL/thread-state
  fault, not a catchable Python exception. **Root cause identified on the second occurrence**: the
  user was actively dragging/moving the live-plot window when it happened both times. The script was
  mixing **two independent native GUI toolkits on the same main thread** — `matplotlib.use('TkAgg')`
  (Tcl/Tk event loop for the live-plot window) alongside `DotDisplay`/`GaborDisplay`'s own PyQt5
  event loop (`dot.pump()`) — on top of a background `decision_thread` blocked in
  `run_state_machine()` with a nested `WHEEL_POS` poll thread. Dragging a Tk window floods Tcl/Tk's
  event loop with window-manager messages right as Qt's event loop and the background threads are
  also active on/around the same thread — two competing native toolkits' C-level event pumps
  interleaving under concurrent GIL pressure is a known-fragile combination. **Fix**: switched
  `full_protocol_lookback_test.py` to `matplotlib.use('Qt5Agg')` instead of `TkAgg` — the live-plot
  window becomes a Qt window too, and matplotlib's first figure creation reuses the *same*
  `QApplication` `DotDisplay` already constructed (confirmed via smoke test: `id()`-identical
  instance) instead of spinning up a second, competing toolkit. One event loop for the whole process
  going forward. **Still needs hardware confirmation** that dragging the window no longer crashes it
  — not yet re-tested at the time of writing. **Known, not-yet-fixed residual risk**:
  `hifi_singleside_gabor_test.py`/`hifi_alternating_easy_gabor_test.py` have the identical
  `TkAgg` + `GaborDisplay` (PyQt5) mix and are exposed to the same crash class if their live-plot
  window is ever dragged during a run — left untouched per the don't-touch-already-tested-scripts
  discipline; backport the same one-line `Qt5Agg` fix to them once confirmed working here. Also
  found and fixed, while investigating, one real independent latent bug (kept regardless of the
  above): `TrialRunner.run_trial_state_machine()`'s poll-thread stop signal used to be a single
  instance-level `threading.Event()` reused across every trial's call — if a previous trial's poll
  thread ever failed to join within its 3s timeout (only warned about, not tracked), the next
  trial's `.clear()` would silently un-signal that stale thread too, letting it keep running
  indefinitely alongside the new one. Each call now gets its own fresh `Event`, scoped to that call
  only, and a stale thread (join timeout) is tracked in `self._stale_poll_threads` for visibility.
  `VAR_RENDER_HZ` was also lowered (60→30) in `full_protocol_lookback_test.py` — harmless, but a
  minor mitigation, not the fix.
- **`remedial_easy` (the performance-triggered easy block in `trial_scheduler.py`'s
  `PerformanceMonitor`) does NOT lock `TRIAL_SIDE`** — an earlier version of this session's work
  did add a side lock (`PerformanceMonitor.next_side()`, drawing the side once via the debiasing
  correction when the block started and holding it fixed for the whole block), but it was
  deliberately reverted: `TRIAL_SIDE` keeps drawing fresh every trial from the normal debiasing
  pipeline (`side_error_fraction`/`compute_p_right`/`recency_weighted_right_fraction`/
  `draw_side_debiased`, including its existing 85%/15% floor), remedial_easy included. What
  actually makes remedial trials easy is `next_difficulty()` forcing `DIFFICULTY_LEVEL` to `'AOS'`
  (fully one-sided click train, gamma=1.0) unconditionally for the whole block — not the
  `'AOS'`/`'G65'` 50/50 draw an even earlier version used, since `'G65'` (gamma=0.65) is still
  graded/ambiguous, not "all on one side." Traced from a real session's `log.txt`: a stretch where
  the logged `P_RIGHT_TARGET`/`RECENT_RIGHT_FRACTION` implied ~33% chance of 'R' yet 'R' kept
  landing anyway turned out to be the (now-reverted) side lock — `TRIAL_TYPE == 'remedial_easy'`
  for that whole stretch, with the live debiasing values still being computed/logged for display
  even though they weren't driving the (locked) side decision at the time. Don't reintroduce a
  side lock without re-checking this reasoning.
- **A rig with multiple physical monitors for the dot stimulus may still only expose ONE combined
  Qt screen, not one per physical panel.** Confirmed on this rig via a direct, read-only
  `QApplication().screens()` query: three physical dot-stimulus monitors reported as a single
  6144x1536 `QScreen` (`DISPLAY2`; 6144 / 3 = 2048px, a standard panel width — almost certainly the
  GPU bonding the three outputs into one combined surface), alongside one separate, genuinely
  distinct 1920x1080 `DISPLAY1`. `DotDisplay` (unmodified) draws relative to that whole combined
  window's own center/width, so its full range of motion visibly crosses from the intended middle
  physical monitor onto the two outer ones as the wheel turns — there is no separate `QScreen` for
  those outer panels to black out independently. `_shared/dot_display.py`'s new, purely additive
  `MiddleScreenDotDisplay` (+ its own `_MiddleOnlyDotWidget`) fixes this correctly for that
  situation: it still spans the one combined window, but always paints every column except one
  `active_segment_index`-th of `n_segments` equal columns solid black, and confines the dot's
  rendering AND its full range of motion (via `get_screen_width_px()` returning just that active
  column's width) to that one column — a drop-in replacement for `DotDisplay` (identical public
  method surface), used by `dot_wheel_midscreen_test.py` and, behind a `VAR_USE_MIDDLE_SCREEN_ONLY`
  flag, `hifi_singleside_dot_test.py`. Before assuming "N physical monitors = N `QScreen`s" on any
  rig, check `screens()` directly rather than trusting the monitor count alone. **Other boxes
  differ:** `training01` exposes the same three panels as three separate 2048x1536 `QScreen`s
  (1, 2, 3, left to right), so a window on screen 1 alone put the dot's "centre" on the leftmost
  panel. `dot_display._stimulus_geometry()` (2026-11-02) makes the window span
  `screens[DEFAULT_DOT_SCREEN_INDEX:]`, which is the same 6144px window, centred on the middle
  panel, on both kinds of box (verified on `training01` by screenshot).
- **This rig's rotary encoder's raw positive-position direction is the physical direction that
  visually moves a wheel-coupled display element toward screen-LEFT, not screen-right** — confirmed
  directly on hardware (a user turning the wheel observed the dot moving opposite to the expected
  direction). This does NOT affect which physical direction crosses
  `VAR_LEFT_THRESHOLD_DEG`/`VAR_RIGHT_THRESHOLD_DEG` or which event (`left_event`/`right_event`)
  fires — those are driven directly by the rotary's own raw position sign via native firmware
  thresholds, entirely independent of anything rendered on screen. Centralized as
  `rotary_setup.WHEEL_TO_SCREEN_SIGN` (currently `-1`) and `rotary_setup.screen_direction_gain
  (magnitude)` — every wheel-coupled dot-display script (`dot_wheel_test.py`,
  `dot_wheel_midscreen_test.py`, `hifi_singleside_dot_test.py`, `full_protocol_lookback_test.py`)
  calls `rotary_setup.screen_direction_gain(...)` around its own gain calculation instead of
  hardcoding a sign flip locally, so a future rewiring/remounting only needs one constant changed,
  not every display-coupling script individually. **Not yet ported to the Gabor-based scripts**
  (`gabor_wheel_test.py` and its hifi-combined variants) — no complaint has been raised there, and
  they haven't been checked; don't assume they share (or don't share) this same sign issue without
  checking directly.
- **`full_protocol_lookback_test.py` has the same `VAR_USE_MIDDLE_SCREEN_ONLY` flag as
  `hifi_singleside_dot_test.py`** (full/spanned `DotDisplay` vs. `MiddleScreenDotDisplay`) — it was
  already `DotDisplay`-based (a prior pass had already swapped it in from `GaborDisplay`) by the
  time the sign-fix/screen-flag work happened, so both fixes just needed applying there too, no new
  display logic.
- **Camera recording (`_shared/camera_recorder.py`, `CameraRecorder`/`discover_camera()`)**: a USB
  camera recorded alongside a Bpod session, time-synced to the exact same `log_python_t0`-relative
  clock every other VAL registration in this codebase already uses (per-frame, not an assumed fixed
  fps — no live camera can guarantee an exact delivered rate, so a companion
  `<output>_timestamps.csv` records each frame's real `time.time() - log_python_t0` instead).
  Recording runs on its own background thread, fully decoupled from any caller's render-loop
  cadence — "nothing has to be done with the video during the task" was the explicit requirement,
  so it's fire-and-forget by design. Mirrors `rotary_setup.py`/`hifi_setup.py`'s house style and
  `bpod_trial_helpers.py`'s `TrialRunner` threading idiom exactly (one lock scoped to just the
  hardware access, a fresh `Event()` per `start()`, daemon thread, bounded `join()`, broad
  `except Exception: break`). Live preview reuses `QApplication.instance()` (same single-Qt-toolkit
  convention as `dot_display.py`/`gabor_display.py`) rather than `cv2`'s own `imshow()`/HighGUI
  window, specifically to avoid the same native-toolkit-conflict crash class already documented
  below (`TkAgg` + PyQt5). **Confirmed on hardware: the capture loop needs an explicit rate limit**
  — the first real run had no throttle at all (an oversight relative to `TrialRunner`'s own poll
  loop, which does sleep between iterations) and caused a real, noticeable system-wide lag, since
  `cv2.VideoCapture.read()` doesn't reliably block on every camera/backend combination; fixed with
  a "measure elapsed, sleep the remainder" throttle to `~fps`.
- **Two preview modes**: `.show()` for continuous repaint (used by the standalone
  `_projects/Tests/tasks/camera_test/camera_test.py` bench task — simple script, no competing
  background threads, continuous preview is fine there), and `.show_snippet(duration_s)` for a
  brief windowed preview that auto-hides after the deadline (used by
  `full_protocol_lookback_test.py`, which already runs a `WHEEL_POS` poll thread + a
  `decision_thread` and has the documented `PyEval_RestoreThread` GIL-pressure crash history below
  — a continuous preview repaint there would add to that same risk). `full_protocol_lookback_test.py`
  calls `show_snippet()` at exactly two moments per trial (decision-period start, right after the
  choice resolves) rather than every render-loop iteration — confirmed as a real, worthwhile
  further lag reduction on top of the capture-loop throttle, not just a cosmetic choice, since the
  per-frame `cv2.cvtColor`/`QImage`/`QPixmap` conversion+repaint is the dominant remaining
  main-thread cost once the background thread itself is rate-limited. The full video recording is
  completely unaffected by which preview mode (or neither) is active.
- **`dot_display.create_dot_display()`** is now the one place every dot-coupled task script across
  both projects constructs its dot display — added after confirming a real, already-happened drift
  bug: `stage2_threshold_staircase.py`, `stage4_clicks_direction.py`, `stage5_resume_staircases.py`,
  and `dot_wheel_test.py` were all still constructing a plain, full-spanned `DotDisplay` (silently
  showing the dot smeared across all three physical monitors on this rig), never updated to match
  the `MiddleScreenDotDisplay` fix already applied to `stage1_wheel_shaping.py` and
  `full_protocol_lookback_test.py` — each script had independently copy-pasted its own
  `VAR_USE_MIDDLE_SCREEN_ONLY`/`VAR_DOT_SCREEN_INDEX`/`VAR_N_PHYSICAL_MONITORS_IN_SPAN`/
  `VAR_ACTIVE_MONITOR_INDEX`/`VAR_DOT_DIAMETER_PX` constants and its own if/else construction, with
  no single source of truth. `create_dot_display(diameter_px=None, background_gray=128, dot_gray=0,
  screen_index=None, use_middle_screen_only=None, n_segments=None, active_segment_index=None)` now
  holds this rig's real monitor/size configuration as `DEFAULT_*` module-level constants in
  `dot_display.py` itself — every caller just does
  `dot_display.create_dot_display(background_gray=..., dot_gray=...)` (the two genuinely
  per-experiment contrast parameters), no local screen/middle-screen constants needed at all unless
  a script has a real reason to override one explicitly. A future remounting/resizing only needs
  the `DEFAULT_*` constants changed once, not every task script individually.
- **`_MiddleOnlyDotWidget`'s inactive-segment fill has flipped between black and mean-gray twice,
  both times per explicit instruction, not a bug either time** — originally hardcoded black; changed
  to mean-gray (`self._background_gray`) after a Stage 1 bench-test report asked for it; then
  changed back to solid black after a later explicit "black out the two unused screens" instruction.
  Currently: solid black. If this ever needs revisiting again, check which behavior is actually
  wanted directly rather than assuming either direction is "the fix" — this specific pixel has now
  been deliberately flipped in both directions once already.

## Wheel-shaping training stages (Stages 1-5, `AuditoryEvidenceAccum`)

`training_protocol.md` (in `_projects/docs_local/design_docs/`, alongside
`mouse_auditory_accumulation_paradigm.md` — gitignored, local-machine-only, see "Local project
data" above) is the full staged training curriculum (Part 4: Stage 1 through Stage 8) for the
wheel-turn/dot variant of the evidence-accumulation task. **Four stages are built**, each its own
task folder under `_projects/AuditoryEvidenceAccum/tasks/` — the **real** project, not `Tests/`:
`stage1_wheel_shaping`, `stage2_threshold_staircase`, `stage3_tone_side_association`,
`stage4_clicks_direction`. **`stage5_resume_staircases` was folded into Stage 4 and deleted on
2026-12-04** (per instruction; no Stage 5 session was ever recorded); older text below that says
"Stages 3-5" or "Stage 5" describes what is now Stage 4. `Tests/` stays what it always was
(bench-test/dry-run scripts, `full_protocol_lookback_test.py` etc.) and is untouched by this work;
`AuditoryEvidenceAccum` is where actual animal training happens. **Stage 3 (tone/side association)
was inserted after the other four already existed, shifting the two downstream stages up by one** —
anything referring to a `stage3_clicks_direction.py` or `stage4_resume_staircases.py` predates that
and means today's `stage4_`/`stage5_` files. Stage 1 and 2 still have no auditory stimulus,
correct-side concept, or error condition (those start at Stage 3), but the dot **is** coupled to the
wheel from Stage 1 onward (no wheel-only, dot-less phase anywhere in the curriculum).

- **2026-12-04 speed-ups (per instruction)** -- details in `parameter_progression.md`:
  - Stage 2's ITI grows +0.3s per qualifying session (was +0.1s), ceiling 1.5s.
  - Stage 3's fade is 0.8 → 0.4 → 0.2 (`stage3_scaffold.FADE_P_CORR`), the click tail stopping at
    dot onset at 0.2, and 1 qualifying session at 0.2 marks it advance-ready. A saved `fade_step`
    keeps its number (UM001's 1 went from 0.6 to 0.4); a step past 2 is clamped.
  - Stage 4 = old Stage 4 + Stage 5: error and abort ITI 7.0s and no flash (as Stage 3); the
    response-threshold staircase (+10%/20 responses, -10%/5 misses, target 90%) and the hold
    (+25ms per 10 clean holds, never down, cap 0.55s) both run every session; done after ONE
    session meeting `staircase.stage4_gates_met()` (now incl. both staircase targets), VALs
    `STAGE4_GATES_MET`/`STAGE4_ADVANCE_READY`. Stage 3's hold still stops at 0.25s.
- **Stage 3's reserve asymmetric threshold is turned off (2026-12-14, per instruction;
  `stage3_scaffold.RESERVE_ASYM_ENABLED = False`).** Its first real run (UM002, `20261214-140928`)
  set the correct turn to 14° (40% of 35°) while the dot gain is sized to the nominal threshold, so
  at the crossing the dot was only ~40% of the way to the screen edge. The task ignores a saved
  `asym_step` and `end_session()` clears it. Don't re-enable it without sizing the dot gain to
  the threshold actually in use. (The user ruled out a per-direction gain for that scaffold on
  2026-12-14, then asked for one for UM002's right-turn threshold on 2026-12-16 -- see next bullet.)
- **Per-animal overrides live in `_wheel_shaping_shared/subject_overrides.py` (since 2026-12-16;
  only UM002).** Every other animal must get exactly the normal behaviour, per explicit
  instruction ("make sure that this only affects UM002"): the stage scripts branch on the override
  (`RIGHT_TURN_DEG is not None`, `CLICK_FREQ_OVERRIDE is not None`) and otherwise run the
  unchanged path, registering no new VALs or state keys. UM002: right-side clicks at 8 kHz
  (Stages 3 and 4; the stage refuses to start until `calibrate_sound.py` has an R / 8 kHz fit on
  that rig, since `get_calibrated_amplitude()` would silently play full amplitude), and in Stage 3
  every right turn (raw negative) crosses at 15°, +5° per session with >= 40% right turns over
  >= 100 responded, up to 35°. `DotDisplay.set_deg_to_px_gains(neg, pos)` keeps the dot reaching
  the screen edge at each direction's own threshold; `run_trial_render_loop` takes a
  `(neg, pos)` threshold. Section 40 of the suite checks that only UM002 is affected.
  Since 2026-12-17 UM002's Stage 3 aborts also have no white-screen flash
  (`subject_overrides.abort_flash()`; the abort, its 7s and SoftCode 4 are unchanged), and its
  `hu_debias_history` was cleared once by hand (hand-helped trials; backup in that day's session
  scratchpad only).
- **Read Stage 3/4 per-trial values through `session_csv_parser.attempt_vals()`, never a parsed
  trial's own `vals` (2026-12-17).** An attempt's `TRIAL_SIDE`, `TRIAL_TYPE`, `CLICK_TIMES_L/R`,
  `P_RIGHT_TARGET`, `E_RIGHT/E_LEFT`, `QUIESCENCE_SCALE_S`... (`ATTEMPT_KEYS`) are registered
  before its first machine's `TRIAL` row, so the parser files them under the PREVIOUS machine.
  The dashboard paired trial N's outcome with trial N+1's side and clicks ("the click display
  doesn't show the side I heard"), and the training log's Stage 3 `Accuracy (gamma=1.0)` used the
  next trial's `TRIAL_TYPE` (a trial followed by a correction trial, i.e. an error, was dropped:
  inflated, e.g. 11-23 logged 86% vs the task's own 50%). The task itself always used the right
  side. The parser now also keeps each machine's post-`*LICK_TIMES_OUT` VALs as `next_vals`
  (mixed with that trial's own late post-outcome VALs, hence the `ATTEMPT_KEYS` filter);
  `attempt_vals()` hands each attempt its own, shared by its cue and choice machines, so count
  per-attempt tallies at the attempt's first machine (`is_attempt_start()`). Suite section 41
  checks every recorded Stage 3/4 session's side against the crossing that ended each trial
  (3783/3783). Stage 1/2 readers are unchanged. The movement raster (Stages 3/4) now plots the
  actual crossing's rotary sign, and click-raster labels read `R→− #12 ✓`, coloured by click side.
- **Stage 3 rules of 2026-12-16 (the user's `stage3_dot_jitter_for_claude_code.md`; session VAL
  `STAGE3_RULES`, change it with any Stage 3 rule change since `GIT_COMMIT` is `unknown` on the
  rig)** -- details in `parameter_progression.md` §4, §5, "Stage 3", stops, punishment:
  - No `DelayPeriod`; the dot jitter U(0.05, 0.25)s minus a 0.043s paint lag is the only cue→dot
    wait. At the last fade step the train is the 0.35s cue only (`'cue_end'`).
  - Turns that start before the dot can't be rewarded: the PC's stillness check
    (`run_trial_render_loop(still_check_deg=...)`, `PC_NotStill` = SoftCode3,
    `TrialRunner.recent_travel_deg()`, which needs `note_zero()` because a USB zero leaves no trace
    in the rotary stream) and 10° abort events in `DotOn`. A turn after the dot is the choice and
    is never punished (the dot is the go cue; a 150ms early-turn guard was removed the same day,
    per instruction). Every turn before the dot costs 7s, re-offers the side, and flashes the
    stimulus screen white for 0.1s (0.5s until 2026-12-17) inside those 7s (no LED; SoftCode 4). Errors stay dark.
  - Gate: premature rate < 30%, 2 consecutive qualifying sessions at the last step, which never
    steps back.
  - `STAGE3_RULES='2026-12-17'`: a response timeout counts in the Hu debiaser as an error on its
    side (`stage3_scaffold.debiaser_entry()`), never in accuracy/regression, no correction trial.
  - `STAGE3_RULES='2026-12-18'` (Stages 3 and 4): a timeout costs the error ITI (`NoResponse` →
    `IncorrectITI`, 7.0s; was the 1.5s `ITI`), and the disengagement stops are 5 min: no choice
    (`no_choice_5min`, replaces 10 timeouts in a row) and no trial started (`no_initiation_5min`,
    was 3 min). Training log `Trials`/`Abort Rate` count attempts (cue machines), not Bpod
    machines.
  - Wheel turns are always shown as ±180° (per instruction): the stillness check only folds each
    sample step into ±180° and reports a movement size; nothing is unwrapped for display.
  - Not on hardware yet: photodiode jitter, clicks ending at 0.35s, the stillness check with a
    hand-turned wheel, the 7s `PrematureITI`.
- **Stage numbering and Stage 4 retime (Dr. Mugan's `stage_renumbering_and_timing_for_claude_code.md`,
  2026-12-18; built 2026-12-21 on branch `stage4-retime-2026-12-21`)** -- details in
  `parameter_progression.md` (numbering table, "Timing in every stage", "Stages 5-8"):
  - New numbers: the former Stage 5 is merged into Stage 4, so cue extension (+ easy two-sided
    clicks) is Stage 5, the delay Stage 6, harder gammas Stage 7, the full set Stage 8. Only text
    changed; module, VAL, state-key and session names are unchanged. `FINAL_CUE_S = 1.5`,
    `FINAL_DELAY_S = 0.5` (`staircase.py`, unused until Stage 5/6 are built). No delay before Stage 6.
  - `STAGE4_RULES='2026-12-18'`: no `DelayPeriod`; 0.5s cue (Stage 4's own `VAR_STIM_DURATION_S`;
    `CUE_DURATION_S` stays 0.35 for Stage 3); dot jitter U(0.05, 0.25)s as Stage 3; premature turns
    ported from Stage 3 (stillness check, `DotOn` aborts, `PrematurePunish`/`PrematureITI`, 7s, same
    side again); the gate uses `PREMATURE_RATE_MAIN` < 0.20 (main trials only); the threshold only
    rises (`ThresholdStaircase(step_down=False, ceiling=0.90)`); the hold steps +0.05s per 10 clean
    holds to 0.55s (`QuiescenceStaircase(step_up_s=)`); timeouts in the Hu debiaser. Stage 4 refuses
    to start (before Bpod) on a threshold < 0.50 of final / 20deg or an active right-turn override.
  - Abort flash (Stages 3 and 4, `STAGE3_RULES='2026-12-21'`): off by default, saved per animal as
    `abort_flash_on`, switched on after a session with the click criterion met and
    `PREMATURE_RATE` >= 0.30, never off automatically; a `subject_overrides` `'abort_flash'` entry
    beats it (UM002 forced off). UM001 starts on via `ABORT_FLASH_INITIAL` (code, not `subjects/`).
  - The dot is 1.25x in Stages 1-4 (480 -> 600px, `staircase.DOT_DIAMETER_SCALE`, VAL
    `DOT_DIAMETER_PX`): 1.5x would put 53px off screen at the edge position.
  - `derive_intrial_threshold.py` measures only sound onset -> dot (80/95/99th percentiles), never
    writes state.
- **Stage 4 rules of 2026-12-22 (per instruction; `STAGE4_RULES='2026-12-22'`, `STAGE3_RULES='2026-12-22'`)**
  -- details in `parameter_progression.md` ("Stage 4: two-sided clicks", "Stage 4: in-trial abort limit"):
  - Two-sided clicks: off until a session with >= 100 attempts at the 0.55s hold, >= 80% held
    cleanly (`staircase.next_two_sided()`, state key `two_sided_clicks_on`, never off); then main
    trials are gamma 1 / 0.8 / 0.65, one third each, warm-up gamma 1, honest trains (correct side
    >= 2 clicks ahead in the cue). `click_train_v2` gained `G80` (not in `DIFFICULTY_ORDER`) and
    `LEVEL_BY_GAMMA`. The next main trial's gamma is drawn before the ITI build (trap D1). Stage 4
    is done only after a qualifying session with two-sided clicks.
  - Stage 4's in-trial abort limit is at least 12.5deg (`VAR_CUE_ABORT_THRESHOLD_MIN_DEG`; saved 10deg
    placeholders are raised at start). An early turn toward the correct side counts as a response
    for the response-threshold staircase (`STAIRCASE_COUNT`); wrong side breaks the run; unknown
    direction (pre-dot stillness check) is skipped.
  - In-trial abort limit: +2.5deg next session after >= 20 early turns of known direction, >= 80%
    toward the correct side (`staircase.next_cue_abort_threshold()`), up to min(20deg, response -
    5deg); writes `in_trial_threshold_deg`. The 2deg pre-dot stillness check is unchanged.
  - Stage 3's qualifying premature rate counts main trials only (`PREMATURE_RATE_MAIN`, as Stage 4);
    `PREMATURE_RATE` (all attempts) is still logged and still drives the abort-flash rule.
  - No same-side repeat after an abort in Stages 3 and 4: the next trial is an ordinary draw.
    Stage 3's correction trials after errors are unchanged. Old sessions' `TRIAL_TYPE='repeat'`
    still parse.
  - The click raster shades each stage's own cue (`staircase.STAGE4_CUE_S` = 0.5s for Stage 4); it
    showed 0.35s for Stage 4.
- **Stage 4 gamma mix made safe (the user's `stage4_gamma_mix_for_claude_code.md`, 2026-12-23;
  `STAGE4_RULES='2026-12-23'`, `STAGE3_RULES='2026-12-23'`)** -- details in `parameter_progression.md`:
  - Graded mix (per instruction): `staircase.STAGE4_GAMMA_MIX_STEPS` 0.60/0.25/0.15 -> 0.50/0.30/0.20
    -> 1/3 each (gamma 1/0.8/0.65), +1 step per session with >= 70% of >= 20 gamma-0.65 main trials
    (and >= 100 main trials); state key `gamma_mix_step`; done needs the uniform step.
  - `GAMMA` is signed (+ = right); `STAGE4_GAMMA_LEVELS`/`STAGE4_GAMMA_MIX` per session; per-gamma
    `MAIN_TRIALS_/ACCURACY_/PREMATURE_RATE_/MEDIAN_RT_GAMMA_g` and `ACC_GAMMA1` at the end.
  - The > 70% gate and the sub-chance stop use gamma-1 main trials; the click-weight fit uses the
    cue's click difference (`choice_regression` `stim_key`, optional, so Stage 3 is unchanged).
  - Training log: "Gamma levels tested" (|gamma| with attempts); `Accuracy (gamma=1.0)` skips gamma < 1.
  - Stage 3's in-trial abort limit is also >= 12.5deg (per instruction).
  - Soak: `SOAK_IDEAL=1` (ideal listener), the seed seeds numpy too, `SOAK_ASSERTS=1` makes Stage 4
    assert played = logged gamma. Same-seed soaks still diverge (the fake mouse runs on wall time).
- **2026-11-11 training changes (the user's `training_changes_spec.md`, after Ott et al. 2024
  and Pinto et al. 2018)** -- details per parameter in `parameter_progression.md`:
  - Quiescence: IBL's truncated exponential (`staircase.draw_quiescence_hold()`), ceiling 0.55s,
    but Stages 2-4 stop at 0.25s (`STAGE234_QUIESCENCE_CEILING_S`). Verified against iblrig's
    `base_choice_world.py`: IBL's hold is Exp(0.35) truncated to 0.4-0.7s, so the scale is
    0.636·q, not q as the spec first said.
  - Stages 3-5: fixed ITIs (1.5s / 4.0s; Stage 3's error ITI is 7.0s since 2026-11-19), abort ITI = error ITI (4.0s), fixed 0.35s cue (no cue
    staircase), every cue with >= 1 click on its side, J2 0.3-0.6s in every stage, the error flash
    0.7-1.0s after the crossing with no lick exit, a performance-gated warm-up
    (`staircase.WarmupGate`), and the Hu et al. (2009) debiaser (`debiasing.HuDebiaser`) instead of
    repeat-after-error.
  - **Stage 3 has no side blocks any more** (they lasted 2026-11-09 to 11-11): win-stay/lose-shift
    scored 93-98% within blocks without listening. It now uses random Hu sides plus fading
    correction trials and a click tail (`stage3_scaffold.py`), gated on a click-weight logistic
    regression (`choice_regression.py`, also Stage 4's gate). See "Stage 3: fading scaffolds" in
    `parameter_progression.md`.
  - Training log: a column for every session-by-session variable (`SESSION_VAL_FIELDS`), every
    persisted state key mapped in `STATE_KEY_COLUMNS` (the suite fails on an unmapped one), and no
    sheets with "test" in the name (`drop_test_sheets()`, also on the two-computer merge).
  - Live plots: each stage's progress panel shows the numbers its gate uses, with targets.
  - Stages 3-5 were soak-tested only (fake Bpod, full audit PASS) until a first bench session
    with a `test` subject on 2026-11-16 (`20261116-121858`, full audit PASS); no animal has run them.
  - **HiFi audio in Stages 3-5 (2026-11-16):**
    - The click tail was 4.4MB per trial at 192 kHz and its one-shot upload failed on the rig
      with `SerialTimeoutException: Write timeout`. That's pyserial reporting a SHORT write
      (`write_timeout=None`): Windows' USB-serial driver completed the multi-MB `WriteFile`
      partly. `HiFiModule.load()` (pybpod fork) now writes 64KB chunks: 4.4MB in 0.37s on the rig.
    - Stages 3-5 run the HiFi at 44.1 kHz (`VAR_HIFI_SAMPLING_RATE`, its lowest rate; VAL
      `HIFI_SAMPLING_RATE`): 4x less to upload. Recheck SPL calibration at that rate (it was
      measured at 192 kHz).
    - The next trial's click train is built for BOTH sides and uploaded to slots 1/2 during this
      trial's ITI, after the outcome (`_shared/next_trial_audio.NextTrialAudio`,
      `trial_render.outcome_reached()`), like MATLAB's `HiFiSound2AFC_TrialManager`; the next
      trial pushes and plays the drawn side's slot. Possible because the waveform depends only on
      the side. The first trial (or one whose outcome the PC never saw) uploads to slot 0 while
      its cue machine sits in `WaitQuiescence`, and quiescence can't be declared until that's
      done (`poll_quiescence(allow_met=)`, `quiescence_gate`). Never in a gap between machines.
      VALs `AUDIO_SOURCE` (iti/quiescence), `AUDIO_PREP_MS`, `AUDIO_PREP_WAIT_MS`, `AUDIO_UPLOAD_MS`.
    - Don't make the new slots live with a state-machine `'*'` push like the MATLAB example: that's
      a second HiFi relay output in a trial that can also send STOP (the twice-per-trial hang).
  - **The Stage 3-5 progress panel is a checklist** (2026-11-16): each check the task makes (its
    `WarmupGate`, `session_qualifies`/`stage4_gates_met`/`stage5_gates_met`, the engagement stops),
    its value, target and ok/no. The bars it replaced were each value divided by its target.
  - **Click raster (2026-11-20):** next to the now half-width click-weight z panel, the last 15
    trials' `CLICK_TIMES_L/R` from cue onset (cue shaded), newest on top, drawn only up to when
    the clicks stopped (black tick): Stage 3's `CLICK_STOP_S`, else the abort or crossing time
    minus `CUE_ONSET_TIME` (logged with the cue machine's trial, one parsed trial earlier than
    the crossing). Each row is
    labelled with the CORRECT turn's rotary sign (`CORRECT_TURN_SIGN`: R clicks -> −, L -> +,
    as the stage scripts' rewarded event) and its outcome. The dashboard canvas now keeps the
    figure's full height and scrolls (`_embed_plots_canvas`); squeezed to the window height, the
    checklist rows ran into each other.
  - **(Until 2026-12-18; now 5 min with no choice, `no_choice_5min`.)** Stages 3-5 stopped after
  10 response timeouts with no choice between them (2026-11-18,
    `VAR_CONSECUTIVE_NO_RESPONSE_LIMIT`, `SESSION_END_REASON=consecutive_no_responses`). Aborts
    in between neither count nor reset: UM001's first Stage 3 session mixed timeouts with
    aborts once it disengaged, so a strict "in a row" never fired. All stops are listed in
    `parameter_progression.md` ("Session stops").
  - **A subject with no Stage 1/2 history has no `iti_s`** in its state; Stages 3-5 read it with
    `state.data.get('iti_s')` (a `test` subject crashed with `KeyError` on 2026-11-16).
    `StageState.get()` raises on a missing key, and so does the soak's fake state now.
  - **The soak harness is in the repo since 2026-11-16:** `_wheel_shaping_shared/soak.py` (it used
    to live in a session scratchpad, and was wiped once). Fake-mouse profiles are env vars
    (`SOAK_P_CORRECT` = a mouse that listens, `SOAK_P_LEFT`, `SOAK_P_REPEAT`, `SOAK_P_NOMOVE`,
    `SOAK_P_EARLY`). `SOAK_STATE_FILE` persists the stage state between runs, so runs chain like
    days. `soak_matrix.py matrix [n] [stages]` runs every profile, and `soak_matrix.py chain
    <stage> <profile> <n_sessions>` runs back-to-back days. Both print one summary line per run.
    Use the `UM-pybpod` conda env (Python 3.6) on this machine.

- **`parameter_progression.md`** (in `_wheel_shaping_shared/` — and unlike the gitignored
  `docs_local/` design docs, it IS committed) is the written record of how every staircased/stepped
  parameter moves within and across sessions, per stage. Check it before changing any
  threshold/ITI/gain/duration progression, and update it alongside the code.
- **The LED (`VAR_GO_CUE_LED_CHANNEL = 'PWM1'`) is NOT a go cue anywhere any more — it is a
  punishment signal only, and no built stage uses it now**: Stage 3 since 2026-11-19, Stage 4
  since 2026-12-04 (`VAR_PUNISH_FLASH = False`, per instruction; the error/abort ITI went to 7.0s
  at the same time, and `AbortPunish`/`ErrorPunish` are 0s states that still send SoftCode 3 as
  the outcome marker for the ITI audio upload). Before that, Stages 4-5 fired it for `VAR_ERROR_FLASH_S` (0.5s since 2026-11-16, was 0.35s) together with a
  full-white screen (`DotDisplay.flash_white()`, pumped concurrently so the screen flash lands in
  near-lockstep with the native LED output) from their own `AbortPunish`/`ErrorPunish` states —
  i.e. on aborts and incorrect choices only, never on a correct trial and never as a trial-start
  cue. Stage 1/2 have no error condition at all, so they never flash.
- **A session's hard trial cap and its advancement-qualifying trial count are two different
  numbers** (Stage 1/2): `VAR_TRIAL_CAP` (per session: 250 in Stage 1, 300 in Stage 2 since 2026-11-05) ends the session, checked against
  every *attempted* trial, as does 30 min.
  - **No water cap since 2026-11-06** (per explicit instruction). From 2026-10-28 to 11-06,
    water was capped at 1.5 mL **consumed** per animal per calendar day (`VAR_DAILY_WATER_CAP_UL`,
    `SESSION_END_REASON=water_cap`).
  - Water is still logged: the task sums that animal's earlier sessions of the day
    (`session_csv_parser.water_consumed_today()`, `WATER_CONSUMED_EARLIER_TODAY_UL`), plus this
    session's water (`DAY_WATER_CONSUMED_UL` per trial). The dashboard's launch label shows the
    day's total.
  - Consumed = licked after delivery, a later trial's lick included
    (`_wheel_shaping_shared/water_tracker.py`, `SESSION_WATER_CONSUMED_UL`). The training log's
    `Water Consumed (uL)`/`Water Delivered (uL)` columns use the same rule.
  - Advancement is deliberately unchanged (per explicit decision): every session with ≥ 100
    rewarded trials qualifies, same-day and Stopped ones included.

  `VAR_TRIAL_COUNT_ADVANCE` (100) is only the qualifying threshold for advancing a subject,
  and counts only trials where the animal actually did something — **incorrect trials DO count;
  aborts, no-movement trials and response timeouts do NOT** (per explicit instruction). Stage 1
  implements that as `if rewarded:` (its only genuine-response outcome); Stage 2 as
  `if staircase_success:`, which deliberately includes a debiasing-*withheld* trial (a real
  movement that simply wasn't rewarded) while excluding `NoMovement`. Stage 3-5's pre-existing
  `if trial_type == 'main' and correct is not None:` already matched this rule and was left alone.

- `AuditoryEvidenceAccum/tasks/_wheel_shaping_shared/` is shared *within these five stages only* —
  same "shared within this paradigm, not generic enough for `_shared/`" placement convention as
  `Tests/tasks/poisson_clicks_test/`. It deliberately does NOT import from `Tests/` (the real project
  shouldn't depend on the bench-test one) — `_style_axes()`/`_capped_figsize()` in
  `wheel_shaping_plots.py` are small, intentional duplicates of the identically-named helpers in
  `poisson_clicks_test/live_plots.py`, not a cross-project import.
- **Cross-session state (movement threshold staircase, ITI, wheel gain, spout-position reminder,
  the two-consecutive-qualifying-sessions advancement check) persists via a self-persisting JSON
  file** (`session_state.py`'s `StageState`) at
  `AuditoryEvidenceAccum/subjects/<VAR_SUBJECT_ID>/wheel_shaping_state.json` — read/written
  automatically by the task script itself, no manual data entry between sessions. **`VAR_SUBJECT_ID`
  is derived automatically from the GUI's own selected subject**, not hand-edited — both stage
  scripts do `from confapp import conf as settings; ...
  session_csv_parser.parse_subject_name(settings.PYBPOD_SUBJECTS[0])` (confirmed this resolves
  correctly: `pybpodapi/__init__.py` itself does `import user_settings; conf += user_settings` at
  import time, picking up the session-local `user_settings.py` `board_com.py` generates per run —
  same settings-resolution mechanism already documented below for `PYBPOD_API_MODULES`; a script
  reading `settings.PYBPOD_SUBJECTS` only needs to import `pybpodapi` *before* reading it, which
  both scripts already do via `from pybpodapi.protocol import Bpod, StateMachine`). Raises loudly
  (`RuntimeError`) if `PYBPOD_SUBJECTS` is empty rather than silently falling back to a placeholder
  — a prior hardcoded `VAR_SUBJECT_ID = 'REPLACE_ME'` constant was confirmed, on real hardware, to
  have never been updated across many real sessions, silently pooling all of one animal's real
  staircase progress under a shared placeholder identity instead of its own. **This is a
  DIFFERENT identity from the GUI's own project-level "subject" used for `SUBJECT-NAME`/session
  merging** (see `build_training_log.py` below) — both now derive from the same underlying GUI
  selection, but conceptually serve different consumers (persisted staircase state vs. the training
  log), so don't assume changing one automatically explains behavior tied to the other. **Stage 1
  and Stage 2 share one continuous state file per subject** (same filename, same path derivation) —
  Stage 2's own new keys (`threshold_fraction` etc.) default to Stage 1's known ending values the
  first time it runs for a given subject, rather than each stage starting its own separate record.
- **Stage 1's wheel gain (`VAR_GAIN_INITIAL_MULT`) decays by a FIXED step per qualifying session
  (`staircase.GAIN_DECAY_STEP_PER_SESSION = 0.1`), floored at `staircase.GAIN_FLOOR_MULT = 2.0`** —
  same `grow_iti()`-shaped mechanism as ITI/Stage-1-threshold growth, not the multiplicative decay
  (`x0.90`/session toward a `1.0x` floor) an earlier version used. Confirmed on hardware the
  multiplicative version's `1.0x` floor made movements barely discernible late in Stage 1; `3.0x` ->
  `2.0x` over ~10 qualifying sessions was chosen instead. `decay_gain()` in `staircase.py` is the
  one function to change if this rate/floor needs retuning again — same call site
  (`state.set('gain_mult', staircase.decay_gain(cur_gain_mult))`), only the internal math differs
  from `grow_iti()`'s (subtracting instead of adding).
- `training_protocol.md`'s Stage 2 advancement criterion is primarily a **statistical** test
  (bimodal movement distribution + rewarded-turn velocity clearly separated from drift) that the doc
  describes conceptually but doesn't fully specify an algorithm for. Deliberately deferred (per
  explicit decision, not an oversight): `stage2_threshold_staircase.py` auto-checks only the simple,
  unambiguous numeric gates (trial count, ITI at its ceiling, direction ratio in-band, via
  `staircase.stage2_simple_gates_met()`) and prints an explicit reminder that the statistical test
  isn't implemented — advancement should stay a human judgment call (reviewing the movement raster)
  until there's real Stage 2 movement data to validate a concrete implementation against, rather than
  guessing at unspecified details blind.
- **A "detect outcome, then decide reward" need doesn't always require the two-Bpod-machine pattern**
  used elsewhere in this codebase for a superficially similar problem
  (`full_protocol_lookback_test.py`'s `cue_sma`-then-`sma`, needed because which side is rewarded
  there depends on that trial's own freshly-drawn `TRIAL_SIDE`, unknowable before the state machine
  is built). Stage 2's reward-withholding decision is different: which side (if either) is currently
  over-used is knowable from `DirectionRatioTracker` *before* the trial starts (it only depends on
  the last ~40 trials' history, not on anything this trial does), so a single state machine can bake
  the reward-or-withhold branching directly into its `state_change_conditions` up front — no second
  Bpod round-trip needed. Worth checking which situation actually applies before reaching for the
  two-machine pattern by default.
- **`DirectionRatioTracker.right_fraction()` needs a `has_full_window()` gate before its ratio is
  trusted for withholding decisions** — same class of bug as the `should_stop_session()` rate-check
  gotcha already documented above, just not originally applied here too. Confirmed directly in a
  real Stage 2 session log: `DIRECTION_RATIO=0.0` was already registered after trial 1 (a single
  `'L'` trial pushes the raw ratio to an extreme with zero real signal behind it), and
  `OUTCOME=Withheld` fired as early as trial 2. `in_band()` now returns `True` unconditionally until
  `len(self._sides) >= self._sides.maxlen` (the full ~40-trial window) — `right_fraction()` itself
  stays unchanged (still reports the real rolling value for logging/display regardless of window
  fullness), only the withhold-triggering `in_band()`/`over_used_side()`/`should_withhold()` chain
  is gated.
  **Since 2026-11-02 the gate is 20 known directions, and the window carries over between
  sessions** (`recent_directions` in the state file, `DIRECTION_HISTORY_SEEDED` VAL). The old
  "full 40-trial window of this session" gate let UM001 turn left on 22/22 trials of
  `20261102-160353`, all rewarded, with `DIRECTION_RATIO` sitting at 0.0. UM001's state was
  seeded by hand from its last two Stage 2 sessions (right fraction 0.28, so left turns are
  withheld from the next session's first trial).
  **Since later on 2026-11-02 the ratio is recency-weighted and a withheld turn is a staircase
  failure.** In `20261102-161142` UM001 turned in long runs (R×31, L×29, …; 22% switches). The
  flat 40-trial ratio rewarded each run for ~16 trials, then withheld until the animal flipped,
  so the session oscillated. The threshold sat at its 35° ceiling throughout, because a withheld
  turn counted as a success. Now `right_fraction()` is half-Gaussian weighted (sigma 8, about 10
  effective trials), the gate is 10 known directions, and `DIRECTION_RATIO_FLAT` logs the old
  value. Replayed on that session's turns, the R×31 run would have earned 6 rewards instead of 23.
  5 withheld turns in a row step the threshold down, to a floor of 0.20. Since 2026-11-05 a
  NoMovement trial is neutral (`ThresholdStaircase.record_neutral()`, per explicit instruction
  after the 11-04 QC): it resets the success streak, so it blocks a step-up, but it never counts
  toward a step-down and doesn't break a running failure streak. Logged thresholds are rounded
  (3 decimals; staircase steps to 6), so no more `7.000000000000002`.
  Withheld turns still count toward the 100-trial advancement gate.
  **Since 2026-11-03 a side-biased day also halves the next day's starting threshold** (per
  explicit instruction): if ≥ 20% of the previous Stage 2 day's turns were withheld, the first
  session of the day starts at half. It's checked once per day via the state key
  `bias_day_checked` and saved at once, so a restart after Stop/Kill/crash neither halves again
  nor reverts. UM001's 20261102 (65 of 249 withheld) takes it from 35° to 17.5°.
  **Since 2026-11-05 every Stage 2 day after the first starts at ≥ 12.5°**
  (`VAR_DAY_START_MIN_THRESHOLD_DEG`, per explicit instruction), raised if the saved threshold
  is lower, biased day or not; `THRESHOLD_DAY_START_RAISED` VAL. That minimum also replaces
  halving's old 10°. The within-session floor is still 0.20 (7°). UM001's 20261104 ended at 7°.
  **Since 2026-11-06 halving and the 12.5° minimum apply only on a subject's first 3 Stage 2
  days** (`VAR_DAY_START_RULE_DAYS`, per explicit instruction). The day number is the count of
  earlier days with a Stage 2 session for that subject, plus 1
  (`session_csv_parser.protocol_days_before()`, VAL `STAGE2_DAY_NUMBER`). From day 4 on, a day
  starts where the previous one ended. UM001 was on day 7 by then.
  **Since 2026-11-09, from day 4 on a day steps UP instead** (per explicit instruction): it is
  never halved. The first session starts at max(saved threshold, the previous day's peak
  `THRESHOLD_DEG`) + 3.5° (`staircase.later_day_start_fraction()`,
  `session_csv_parser.day_max_threshold_deg()`), with both streaks reset. The direction ratio's
  sigma also grows +2 per day up to 20 (`direction_sigma` state key, `grow_direction_sigma()`).
  VALs: `PREV_DAY_MAX_THRESHOLD_DEG`, `THRESHOLD_DAY_START_STEPPED`, `DIRECTION_SIGMA`.
  - A wider sigma has two effects. Withholding starts later in a one-sided run: 6 same-side
    turns from a balanced history at sigma 8, 12 at sigma 20. Recovering from a long run takes
    more opposite turns: after 30 left turns, 3 at sigma 8 and 7 at sigma 20.
  - The once-per-day check only reaches disk at session end (`state.save()`). It is
    idempotent: a same-day restart after a crash recomputes the same start from the same saved
    values and the previous day's sessions.
- **`wheel_position_plot.py`'s live "Wheel Position" plot only ever recognized `LEFT_THRESHOLD_DEG`/
  `RIGHT_THRESHOLD_DEG` VAL names for its threshold reference lines** — neither stage script has
  ever registered those; both register a single symmetric `THRESHOLD_DEG` instead (matching
  `rotary_setup.set_and_enable_thresholds(rotary, [-cur_threshold_deg, cur_threshold_deg])`'s own
  symmetric convention), so the threshold lines never appeared. Fixed by also recognizing
  `THRESHOLD_DEG` and drawing both `±value` lines from it (LEFT/RIGHT handling kept, in case a
  future task genuinely has asymmetric thresholds). This lives in the rotaryencoder fork (see
  "Forked submodules" above) — any fix here needs the same commit-to-both-checkouts-then-push
  discipline, not just an edit to the working copy.
- **Stage 1's movement threshold grows ACROSS sessions (one fixed step per qualifying session), NOT
  Stage 2's within-session, per-trial `ThresholdStaircase`** — per explicit correction: Stage 1 isn't
  tracking moment-to-moment performance the way Stage 2 is, so `staircase.grow_stage1_threshold()`
  (same shape as `grow_iti()`) is used instead, starting ~5% of final and capped at Stage 2's own 20%
  starting point. Both stages still update the *same* persisted `threshold_fraction` — just via
  different mechanisms depending on which stage is currently active. Don't reach for
  `ThresholdStaircase` by default for a "should this grow over time" need — check whether the growth
  is meant to be *responsive* (per-trial, performance-driven, Stage 2's case) or just a *scheduled*
  step (per-session, Stage 1's case, same as ITI/gain/spout-position) first.
- **Prefer parsing the native Bpod `STATE`/`EVENT`/`TRIAL` rows directly out of a session CSV over
  adding new custom `VAL` registrations, wherever the native rows already have the answer** — per
  explicit instruction, for consistency across training and future experiment code. Confirmed
  directly against a real session CSV: every `STATE` row (`state_name;start;end;duration`, `nan` for
  a state never visited — this **is** `states_durations`/MATLAB Bpod's
  `SessionData.RawEvents.Trial{n}.States`, serialized as plain rows instead of an in-memory dict) and
  every `EVENT` row (raw hardware/software events including `Port1In` licks — the
  `get_all_timestamps_by_event()` equivalent) is already in the file; `VAL` rows are only the
  custom, script-level extras layered on top. `AuditoryEvidenceAccum/records/build_training_log.py`
  reconstructs this native per-trial structure straight from the CSV text (no live Bpod connection
  needed) and reads reward count/duration, L/R turn counts, and lick count from it directly — a small
  per-protocol config (`PROTOCOL_CONFIG` in that file) maps state names to meaning (which states
  count as rewarded/withheld/no-movement, and whether side comes from state-name suffixes or raw
  event names), so the *parsing technique* itself stays identical as new protocols with different
  state names get added; only that config needs to grow. Custom `VAL` registrations
  (`THRESHOLD_DEG`/`GAIN_MULT`/`DIRECTION_RATIO`/`TRIAL_TYPE`) are still the right call for anything
  genuinely absent from any state machine — Python-level scheduling decisions, not hardware states.
  **A trailing trial with no `STATE` rows at all means the session was stopped/killed mid-hold**,
  before that trial's Bpod machine ever ran — confirmed on a real bench-test log (its own `vals` had
  only `WHEEL_POS`/`TRIAL_START`, none of the outcome-time registrations). Don't assume the *last*
  trial in a parsed session is a genuine one; search backward for the last trial that actually has
  `STATE` data instead (`build_training_log.py`'s `_find_val_backward()`).
- **`AuditoryEvidenceAccum/records/`** holds the lab's record-keeping — see "Multi-box training-log
  sync" below for the full design (`build_training_log.py`, session merging, struct export, the
  `.bat` launchers) — plus `session_startup_checklist.xlsx`/`.md` (a static, printable form template
  generated once by `build_startup_checklist.py`, both formats from one shared `CHECKLIST_SECTIONS`
  data structure — animal ID, protocol run, equipment on/off checklist, pre-session checks, outcome
  summary; purely physical record-keeping, never auto-populated, since none of it has a digital
  source).
- **Every trial is now ONE Bpod state machine, start to end, with a PC<->Bpod SoftCode handshake
  (2026-10-23).** This replaced the 2026-10-22 design described in the next bullet, which still had
  two problems on the rig (session `20261022-162023`):
  - 4 of 36 trials were rewarded before the dot was painted.
  - 24% of the session ran with no state machine at all (the hold-to-init wait plus bookkeeping),
    so licks went unlogged and Stop was ignored then.

  The machine, MATLAB Bpod's model:
  ```
  WaitQuiescence -> (PC: still for hold+J1; re-arm rotary; inject PC_QuiescenceMet) -> DotOn
  DotOn -> SoftCode 1 to PC; PC draws the dot, pumps Qt, re-arms, injects PC_DotShown -> WheelPeriod/WheelDotPeriod
  ```
  - A crossing in `DotOn` -> `MovedBeforeDot`; no PC answer within 1 s -> `DotTimeout`. Both are
    `aborted_states` in `PROTOCOL_CONFIG`.
  - Stage 3–5 cue machines start in `WaitQuiescence` too; the audio starts when quiescence is met.
    Cue and choice machines run back to back on one thread.
  - The PC side lives in one shared place, `_shared/trial_render.py` (`run_trial_render_loop()`,
    `register_trial_timing()`), so the five stages can't drift.
  - **PC -> Bpod mid-trial is thread-safe only through pybpod's stdin command channel.**
    `run_state_machine()` polls `self.stdin` every loop iteration, and a `SoftCodeN` line makes
    *that* loop send soft code N. `TrialRunner` wraps `bpod.stdin` in `_InjectableStdin` (injected
    lines first, then the GUI's real Stop/Kill). `inject_softcode()` sends no trailing newline,
    because `handle_inline` parses `int(inline[-1]) - 1`. As in MATLAB's `SendBpodSoftCode`, line
    `SoftCodeN` sends byte N-1, raising event `SoftCodeN`. `TrialRunner` renames those entries of
    `bpod.hardware.channels.event_names` to what they mean (`PC_EVENT_CODES`: `SoftCode1` ->
    `PC_QuiescenceMet`, `SoftCode2` -> `PC_DotShown`). Names are positional, so only the label
    changes, in state machines and in every CSV `EVENT` row. Bpod->PC SoftCodes can't be renamed
    (pybpod logs them as bare numbers), so each session registers `SOFTCODE_MAP`.
  - **Re-arm the rotary when quiescence is met, not at RUN.** Thresholds armed during
    `WaitQuiescence` would be silently disarmed by any turn there (the `PreDotDelay` bug class).
  - **`runner.begin_trial()` must run on the main thread BEFORE the Bpod thread starts.**
    Resetting SoftCodes/marker inside the Bpod thread let the render loop's first frames act on the
    PREVIOUS trial's signals: the dot froze before its trial began on 10 of 13 trials in session
    `20261022-150327`.
  - **pybpod's `Session.add_message()` is not thread-safe, and that crashed a real session.** It
    does `self.current_trial += msg`, a property get then set. When the Bpod thread appends a new
    `Trial` between another thread's get and set, the set writes the PREVIOUS trial back over the
    new one. That trial's events then land in the old trial's list, and pybpod's
    `__update_timestamps()` raises `IndexError` (session `20261023-120425`, trial 5; reproduced
    with the real classes: 24/3000 trials corrupted). Any main-thread `register_value()` or `print()`
    during a trial can trigger it. `TrialRunner` calls `install_session_lock()`, which wraps
    `add_message` in one lock (runtime patch, no pybpod-api edit). `TRIAL_INIT_START` is now
    registered before the Bpod thread starts.
  - **A crash in the Bpod thread ends the session as an error, not a "Stop/Kill".** It is caught
    in the stage's `_run_decision()`, printed with its traceback, and registered as
    `SESSION_ERROR` + `SESSION_END_REASON='error'`. `audit_session.py` fails on it, and also on
    any traceback text in the CSV.
  - **The dot widgets repaint only the dot's footprint (dirty rect), and nothing when it didn't
    move.** A full repaint of the rig's 6144x1536 bonded window took ~19 ms in Python's
    `paintEvent` while holding the GIL, and the render loop asked for one every frame. That gave
    43 ms frames, 19 ms dot-onset latency and up to 123 ms reader-thread stalls (session
    `20261023-122212`). With dirty-rect repaints it's ~0.1-0.3 ms per frame and a median 1 ms
    onset, checked pixel-for-pixel on screen for no leftover dot pixels. Only `set_punish_active()`
    (the white flash) still repaints everything.
  - **The dashboard reads the session CSV incrementally**
    (`session_csv_parser.IncrementalSessionParser`, only appended bytes, complete lines only; the
    same per-row code as `parse_session_csv()`, so their output is identical).
    - It feeds a trial to the plots as soon as its last post-trial row (`*LICK_TIMES_OUT`) is in.
    - The old full re-parse (twice per 2 s poll) cost 114 ms at 3 min and grew with the file.
    - The old "hold back the last trial" rule, on top of `real_trials()` already dropping the
      running trial, kept the plots ~2 trials behind.
    - A replay of a real session shows 0 trials of lag at every 500 ms poll, at a flat ~22 ms.
  - **pybpod's run loop sleeps `BPOD_LOOP_SLEEP_S` (5 ms) per iteration** (`TrialRunner._loop_sleep`,
    installed as `bpod.loop_handler`). Measured on the rig (scratchpad `stall_diag.py`, 120 s of
    Bpod + dot render + camera):
    - Previously, polling the Bpod's USB serial port continuously made *every* thread in the
      process wake 25–93 ms late (74 stalls > 25 ms per 120 s, including a thread only doing
      `sleep(1ms)`). These were the audit's "rotary reader stalls"; garbage collection, the camera
      and the serial read itself were ruled out. (Garbage collection only for a 120 s run: in
      long sessions it is the main remaining stall, see "Full garbage collections" below.)
    - With the 5 ms sleep: 0–2 stalls per 120 s, all ≤ 41 ms.
    - Cost: the dot handshake `DotOn` → response is 20 ms on the Bpod clock, instead of 7 ms.
      Event timing is unaffected (hardware timestamps).
  - **`SM_RUN_TIME` is taken where pybpod writes the RUN byte.** `TrialRunner._hook_run_write()`
    wraps the instance's `_bpodcom_run_state_machine()`. It used to be taken before
    `run_state_machine()`, which first adds the Trial to the (locked) session log, so RUN sometimes
    left ms later: one 8 ms clock-fit outlier in session `20261027-095504`. On the rig: 50 trials,
    max residual 0.83 ms, SD 0.32 ms; the RUN write itself takes ~0.7 ms.
  - **The host->Bpod clock fit is outlier-resistant** (`session_csv_parser.fit_host_to_bpod()`):
    a Theil-Sen start, anchors beyond max(1 ms, 4 x MAD) dropped, then least squares on the rest.
    It reports `n_outliers`/`outliers`. The audit lists each outlier and only estimates drift for
    sessions ≥ 120 s; a plain least-squares start let one bad anchor hide itself in a 5-trial fit.
  - **The task process runs at HIGH priority class and the rotary reader thread at ABOVE_NORMAL**
    (Windows, `TrialRunner.start()`/`stop()`). The stalls left after the loop sleep hit all threads
    at once (OS scheduling). Back to back on the rig, 120 s each: normal priority gave 4 stalls/max
    60 ms and 2/27 ms; high gave 2/33.5 ms and 0/25 ms. Not REALTIME, which can starve the OS's own
    USB handling.
  - **On Windows/Python 3.6, `threading.Event.wait(timeout)` has a ~15.6 ms timeout floor, even
    with `timeBeginPeriod(1)`** (`wait(0.005)` measured 15.4 ms; `time.sleep(0.005)` 5.0 ms). Don't
    use an Event timeout for anything finer than ~16 ms. `TrialRunner.wait_signal()` subtracts
    one tick, so a 33 ms frame isn't stretched to 47 ms (measured 32 frames/s).
  - **Known, not fixed: `Bpod()` can fail its handshake with `UnicodeDecodeError`** when a stray
    byte is left in the port by a previous run that ended moments before. pybpod doesn't flush the
    input before the handshake. Seen twice while starting diagnostic runs back to back; it doesn't
    occur mid-session.
  - **Embedded plots (dashboard launch) are `headless=True` in the task process.** Their deferred
    `draw_idle()` redraw (~200 ms here) ran inside the first `dot.pump()` of every trial, delaying the
    dot by 300–470 ms on the rig. The dashboard draws its own copy from the CSV.
  - **Windows timer resolution is set to 1 ms for the session** (`timeBeginPeriod`, in
    `TrialRunner.start()`). With the default 15.6 ms every sleep/wait quantized reaction times to
    16/32/48 ms. The rotary reader blocks in the driver instead of sleep-polling.
  - **Wheel logging is continuous.** `WHEEL_POS` keepalive rows at 50 ms while the wheel is still
    (the firmware only streams changes). Rows are `t,pos,t_module`, so
    `wheel_samples_bpod_time()` places each one on the Bpod clock exactly. The module->PC map is a
    never-reset lower envelope (it used to restart high after still periods: 30 ms jitter).
  - **Follow-ups from the independent QC of `20261027-102843` (2026-10-28):**
    - The audit's wheel clock-map check is detrended. The module and PC crystals differ by
      ~20 ppm, so the raw offset ramps over a session (82→95 ms), and undetrended it failed every
      session longer than ~4 min. Residual spread: 0.41 ms. Since 2026-11-04 it detrends each
      stream epoch on its own. Each epoch starts with a threshold step (`THRESHOLD_DEG` /
      `RESPONSE_THRESHOLD_DEG` changed). Every stream pause re-anchors the module clock on
      that epoch's first message, and the offset then steps down 1–5 ms. Host-mapped times
      stay correct, but one line through the whole session reads that as jitter
      (`20261104-165242`: 5.2 ms FAIL; 0.5 ms per epoch). The reader-stall check excludes
      trial 1 (stream start-up) and names any trial over budget.
    - Keepalive `WHEEL_POS` rows' module time (an estimate, host − offset) is clamped between the
      previous row's and the next real sample's, so the third field never steps backward.
    - Parser: `TRIAL_INIT_START` (`PRE_TRIAL_KEYS`) registered between `END-TRIAL` and the next
      `TRIAL` is filed under the next trial. It used to land one trial early. Stream rows logged
      before trial 1 are filed under trial 1, instead of collapsing to a `session_vals` scalar.
    - **Lick sensor chatter:** ~17% of inter-lick intervals are 25–30 ms, an In ~15 ms after the
      previous Out (one contact broken in two). `session_csv_parser.merge_lick_chatter()`
      (`LICK_CHATTER_GAP_S = 0.040`) / `trial_licks()` merge them for derived counts: the
      training log's `Licks` and the dashboard rasters. Raw `EVENT`/`LICK_TIMES_*` rows are
      untouched.
    - **Known, not fixed: ~48 ms per trial with no lick logging**, at the ITI→next-machine
      handover, because pybpod can't load the next machine while one runs. Mask that window in
      lick analyses (0.559–0.607 s post-reward in that session). `INTER_TRIAL_GAP_MS` is the
      host-side gap and runs ~22 ms shorter than the Bpod's own dead time.
  - **The audit's coverage check excludes the normal machine-to-machine handovers** (gaps ≤ the
    150 ms between-machine budget, which has its own check) and requires ≥ 99% of the rest. With
    1.2 s trials the ~49 ms handover alone is 4%, so the old raw ≥ 97% check failed every
    fast session. It still fails the old hold-wait-outside-a-machine design (76%).
  - **The audit judges wheel data loss on the rotary module's own clock, not host reader
    pauses** (2026-10-29). "No wheel samples lost" requires the module-time gap between
    consecutive `WHEEL_POS` rows to stay < 100 ms and never go backward. Rare 50–70 ms holds of
    the whole process (1–2 per session, falling in the machine-to-machine handover, so OS
    scheduling) failed the old "rotary reader never stalls > 50 ms" check every session, while
    the module buffered through them with no sample lost. Reader pauses are now INFO only.
  - **Host times come from `_shared/host_clock.now()`, not `time.time()`** (2026-10-30). It is
    the wall time once at import plus `time.perf_counter()` elapsed: same epoch-like values, but
    the Windows Time service can't step it. In Stage 2 session `20261030-142131` an NTP sync
    stepped the wall clock +1.158 s mid-session (System log, Kernel-General event 1). Every host
    time after that moved against the Bpod clock (clock fit: trials 1–102 as outliers), and the
    camera, CSV and rotary reader all showed a 1.2 s "gap" that never happened. This rig's
    hardware clock was 3 h 19 min off at boot, so Windows corrects it in big steps; check the
    BIOS clock/CMOS battery. `time.monotonic()` is no alternative: it ticks at 15.6 ms on Windows.
    pybpod's own CSV row stamps still use `datetime.now()`. The audit's CSV-silence check
    recognizes a silence that the host_clock-stamped `WHEEL_POS` rows don't share, and labels
    it a wall-clock step, not a stall. The clock-fit check names a run of outliers at one
    offset as a host clock step.
  - **The rotary firmware restarts its clock at 0 every time streaming is re-enabled**, so every
    `stream.paused()` started a new module-clock epoch. Stage 2 pauses whenever its staircase
    steps the threshold. The offset estimate could only creep up at 50 ppm after that, and
    `flush_wheel_log()`'s never-backward clamp pinned every later sample to one timestamp: 77%
    of `20261030-142131`'s wheel samples (everything after trial 22) have frozen times, and
    that session's wheel timing can't be recovered beyond the ~30 ms CSV row stamps.
    `RotaryStream._begin_epoch()` now shifts each new epoch to continue on the old offset, so
    module times stay increasing and the host mapping stays right. A trial's `ROTARY_MARKER`
    and its samples are always in the same epoch, so marker-relative placement stays exact.
    The audit's "wheel module timestamps advance" check fails on 3+ rows sharing one module
    time while the position changes (one repeat is the keepalive clamp, a few ms). The
    "no wheel samples lost" gap check can't see a frozen clock. The soak's fake firmware now
    restarts its clock on stream start too (`SOAK_P_NOMOVE=0 SOAK_P_EARLY=0` forces Stage 2
    threshold steps).
  - **Session CSV rows are written by a background thread** (2026-11-02,
    `install_session_lock()`). Stock pybpod wrote and flushed every row (the session CSV plus
    the task's stdout log, both on disk) inside the calling thread. A slow flush blocked that
    thread: the render loop for 240 ms in Stage 1 session `20261102-122138`, and 30–70 ms in
    most earlier sessions. Every render frame over 50 ms in Oct 27–Nov 2 matched a
    `WHEEL_LOG_LOCK_MAX_MS` hold of the same length, except Oct 30's trial 181.
    - The Bpod thread writes the same way, so it also stalled `run_state_machine()`'s loop,
      which delivers the dot-handshake SoftCodes.
    - Now `add_message()` does the in-memory part and queues the row under the lock, so CSV
      order still equals call order. One writer thread writes and flushes each batch.
    - The queue is drained by `Session._lab_drain()`, called from the wrapped `Bpod.close()`
      (stage scripts read the CSV right after it), from `Session.__del__`, and `atexit` (Kill
      exits via `exit(0)`).
    - `add_message(flush=)` is accepted and ignored.
    - `WHEEL_LOG_LOCK_MAX_MS` over a few ms now means lock contention, not disk.
    - Suite Section 16 checks it with a stream whose flush sleeps 200 ms.
  - **First rig run with the step-free clock, stream-restart and async-writer fixes**
    (2026-11-02): an accidental 24-trial UM001 Stage 2 test (`20261102-124326`, since deleted)
    passed every audit check.
    - The threshold stepped twice mid-session and `ROTARY_MARKER` module times stayed
      continuous.
    - Worst render frame 34 ms; dot onset ≤ 1.9 ms.
    - `WHEEL_LOG_LOCK_MAX_MS` max 27 ms (was up to 240 ms).
  - **Removing an accidental session also means undoing its state write.** A stage's session-end
    bookkeeping saves `subjects/<id>/wheel_shaping_state.json`, even after a Stop. That file
    is gitignored and has no backup. For the deleted test above (2026-11-02):
    - Rebuild the pre-session values by replaying the previous real session's `OUTCOME`s through
      `staircase.ThresholdStaircase`. Stage 2's success rule: Rewarded or Withheld. Check the
      replay reproduces every logged `THRESHOLD_DEG`.
    - Quiescence keys go back to defaults if that session only unlocked quiescence.
    - Drop the test's appended entry from `sessions_trial_count_history`.
    - Deleting the session folder also removes its water from `water_consumed_today()`.
    - Copies of the removed sessions and the pre-restore state file went to the session
      scratchpad, which is temporary.
  - **Keepalive `WHEEL_POS` rows stop at the reader's caught-up time** (2026-11-02,
    `RotaryStream.caught_up_t()`). `flush_wheel_log()` treated "no new samples" as "wheel
    still" and wrote keepalive rows up to now. When the reader thread was briefly behind
    (session `20261102-161142`, t=763.5 s), a row landed ahead of samples still in flight. The
    never-backward clamp then pinned 6 of them to that row's time (audit: 5 frozen samples).
  - **Camera frames are written on their own thread** (2026-11-02). With `cap.read()` and
    `VideoWriter.write()` on one thread, one slow write gave a 229 ms frame gap while the wheel and
    CSV logged normally (`20261102-161142`). `CAMERA_MAX_READ_MS`/`CAMERA_MAX_WRITE_MS` now say
    which side a future gap came from.
  - **Full garbage collections are held off for the session** (2026-11-03,
    `bpod_trial_helpers._hold_full_gc()`, called from `TrialRunner.start()`/`stop()`).
    - In `20261102-161142` (250 trials), the reader, render loop and log lock stalled TOGETHER on
      trials 75/101/144/191/249 for 46/54/59/72/87 ms. Landing between machines, the same stall
      stretched `INTER_TRIAL_GAP_MS` to 69/80/95/116 ms (trials 50/143/190/248), which is
      lick-blind time.
    - The stalls grow longer and further apart (26 → 58 trials) as the session goes on. That
      matches CPython's automatic full (generation-2) collection, which holds the GIL while it
      scans every tracked object, on a heap that grows all session (pybpod keeps every message).
    - The 120 s `stall_diag` runs couldn't see this: their heap was too small.
    - Now the generation-2 threshold is set to 10⁹ for the session (Python 3.6 has no
      `gc.freeze()`). Generation 0/1 collections stay automatic, and only cyclic garbage waits.
    - Every collection is timed; the per-trial max is registered as `GC_MAX_MS`. The audit
      reports it as INFO.
    - **Not yet confirmed on the rig.** The GC cause is inferred from the pattern above. A
      full-length session should show no more joint reader+render+log-lock stalls, and
      `GC_MAX_MS` of a few ms at most.
  - **Camera: DirectShow backend, and the capture loop can catch up** (2026-11-03,
    `camera_recorder.open_capture()`).
    - Every session through `20261102-161142` ran at 28.5 fps (median interval 35 ms) from a
      30 fps camera. The loop's minimum period was one whole frame interval, so read plus
      bookkeeping made each iteration slightly longer than the camera's own period. A backlog
      never drained: frames waited in the driver and were dropped, and each frame's timestamp is
      when `read()` returned, so it was late by however many frames were queued. In the suite's
      stub, a 5-frame backlog left frames read ~234 ms late, still growing.
    - The minimum period is now half a frame (`CAPTURE_MIN_PERIOD_FRACTION`). A camera-paced
      read never sleeps, and an instant-returning backend is still capped at 2× fps.
    - OpenCV's default backend (MSMF) delivered in bursts on training05: 21–31 gaps > 50 ms per
      15 s. DirectShow was steady: no gap > 50 ms, max 49 ms. `CameraRecorder` on training05 with
      both changes: DSHOW, 29.85 fps realized, interval p1 31 ms, max 49 ms over 20 s.
    - `open_capture()` tries DirectShow, then falls back to the default backend. The backend is
      registered as `CAMERA_BACKEND`.
    - An explicit camera index follows DirectShow's device order. The stages use discovery, and
      `Calibration/rig_check.py` opens its preview through `open_capture()` too, so the two
      agree. On a box with a virtual camera (OBS etc.), DirectShow may list it first: check
      `CAMERA_BACKEND` and the preview.
  - **The dashboard skips polls with no new CSV bytes, and runs the audit on a worker thread**
    (2026-11-02). After a 250-trial session it kept rebuilding the wheel panel every 500 ms poll,
    forever: `cla()` plus one artist per trial line, 0.62 s per poll. The audit (~5.5 s) also
    froze the window at session end. The panel now uses persistent artists (one line, two
    `LineCollection`s): 143 ms per redraw with new data, nothing when idle.
  - **A render-loop frame can block for ~0.5–1 s with nothing else wrong.** In `20261030-142131`
    trial 181, the camera and the rotary reader ran normally, so it wasn't the GIL or the
    process. Only the main thread stopped, inside Qt's `processEvents()`. That fits a task
    window being clicked or dragged, which on Windows blocks the thread's message pump until
    the mouse is released. Bpod timing is unaffected; the dot just doesn't move during it.
  - **Unchanged outputs are not rewritten.** `merge_session_structs()` skips writing a
    `_combined_struct.mat/.json` whose JSON is identical, and `build_training_log` skips saving
    `training_log.xlsx` when every part except `docProps/core.xml` (the save timestamp) matches.
    Both used to show up as changed in git after every rebuild.
  - **The training log's `Duration (min)` is on the Bpod clock** (first trial start → last trial
    end). It used to be max − min over trial-RELATIVE event times, i.e. roughly the longest single
    trial (7.5 s for a 5-min session), for every row ever written.
  - **To check a session: `python records/audit_session.py <session_folder>`.** It gives PASS/FAIL
    for: dot before reward, dot never frozen early, state-machine coverage ≥ 97%, no wheel/CSV
    gaps, clock fit, camera gaps, and render/onset/freeze/between-machine/reader-stall budgets. The
    dashboard runs it when a session it launched ends, writing `<session>/audit_report.txt`.
  - **Hardware-free test:** `_wheel_shaping_shared/soak.py` drives a real stage script against a fake Bpod that
    interprets any state machine (timers, injected stdin SoftCodes, rotary events, relay/SoftCode
    outputs) plus fake firmware. All 5 stages pass the full audit there. It is not a substitute for
    the rig: run `Tests/tasks/rotary_stream_test` (now incl. the injected-SoftCode round trip)
    first.
  - Still host-timed: Stage 3–5 audio onset (`hifi.play()` the moment quiescence is met). The
    upload itself happens during the previous ITI (see "HiFi audio in Stages 3-5").
- **The `PreDotDelay` state described in the next bullet was itself a bug, and is gone (2026-10-22).**
  Its thresholds were armed but nothing listened for them, and the firmware disarms a crossed
  threshold (see "Hardware module notes"). So a turn during the 100–200ms delay used up that side,
  and the trial was later rewarded by the *opposite* crossing, often seconds later and far from
  where the dot had frozen. This happened in 64 of 341 rewarded trials across 2026-10-21/22.
  Many "NoMovement" trials were the same bug (9 of 10 in one session): the mouse kept turning the
  dead side. It also mislabeled `MOVEMENT_DIRECTION` on exactly those trials (the side logic
  picked the earliest crossing) and in `session_csv_parser.classify_trial()`, so the training log's
  L/R turn counts were wrong too.
  Replaced, per explicit instruction ("the dot can only appear if there has been a quiescence ...
  the wheel needs to be zeroed the moment the dot appears"):
  - J1 is now part of the hold-to-init requirement (`QUIESCENCE_HOLD_S` = quiescence + J1).
  - The trial's first state (`WheelPeriod`/`WheelDotPeriod`) is the dot onset. It re-zeroes the
    rotary, sends the `#` marker and fires `SoftCode` 1; the render loop draws the dot on that
    signal.
  - The outcome state fires `SoftCode` 2 to freeze the dot.
  - Side = the crossing whose timestamp equals the outcome state's start
    (`bpod_trial_helpers.triggering_event()` / `session_csv_parser.side_of_outcome()`).
  - Separately, the dot used to be drawn at a host-timed `send_epoch + J1`, but the hardware trial
    started 0.23–1.4s after `send_epoch` (median 370/583ms), so the dot was routinely on screen,
    moving and even frozen before Bpod had started the trial. That's fixed by the same SoftCode
    onset, and by uploading each trial's machine *before* the hold-wait (`runner.upload()`), so RUN
    follows quiescence within ms.
  - Stages 3–5 had the same host-timed dot onset (with `WheelDotPeriod` already listening for the
    choice before the dot appeared) plus an unwatched gap between `cue_sma` and `sma`. Both
    machines now run back-to-back on one thread, J1 is a native abort-guarded `DotOnsetDelay` at
    the end of `cue_sma`, and the abort/error screen flash is driven by `SoftCode` 3 from
    `AbortPunish`/`ErrorPunish` (truly in lockstep with the LED now).
  - **Still host-timed in Stages 3–5:** audio onset (`hifi.play(0)` from Python, now ms before
    RUN). Triggering it from the state machine would need a second HiFi relay output in the same
    machine as `WheelAbort`'s STOP — exactly the "module output twice in one trial" hang hazard —
    so it was left alone.
- **Stage 1 bench-test fixes (real bugs found via actual bench testing, not just code review)**:
  starting threshold raised `VAR_THRESHOLD_STARTING_FRACTION` 0.05→0.10 (1.75deg→3.5deg — only
  affects a subject's very first Stage 1 session). A real "reward given when the dot isn't moving"
  bug: rotary thresholds were armed and Bpod's `WheelPeriod` state was already listening within ms
  of trial start, well before the dot's own 100-200ms J1 onset delay, so a brisk turn right as
  quiescence released could fire `Reward` before the dot ever rendered. Fixed by splitting
  `WheelPeriod` into `PreDotDelay` (a native Bpod `state_timer=dot_onset_delay`, no
  `neg_event`/`pos_event` wired — a crossing during this window is still logged by Bpod as a raw
  event, it just can't trigger a transition, matching the documented "a state with no
  `state_change_conditions` for an event silently ignores it" behavior elsewhere in this file) +
  the real `WheelPeriod` (entered only once that same delay has elapsed, `state_timer =
  VAR_RESPONSE_TIMEOUT_S - dot_onset_delay` so the total LED-on-to-timeout window is unchanged).
  Keeps reward gating fully Bpod-native/hardware-timed, not Python-timed — same principle as every
  other reward-timing decision in this codebase. Two compounding display bugs fixed alongside it in
  `dot_display.py` (affecting `DotDisplay`/`MiddleScreenDotDisplay` both): the render loop wasn't
  calling `set_position_deg()` on the frame the dot's first visible position was already past
  threshold (dot jumped straight from invisible to frozen, no travel shown); and `clear()` wasn't
  resetting the x-offset, so a new trial's dot could reappear at a stale off-center position left
  over from the previous trial's frozen spot.
- **Stage 3's real startup freeze (confirmed via a real bench-test log, `log-stage3.txt`) — root
  cause was a Windows-specific `subprocess`/pipe hang, not what it first looked like.** The
  session-startup `_git_commit()` helper (`stage4_clicks_direction.py`/`stage5_resume_staircases.py`,
  identical copy in both) originally used `subprocess.check_output(['git', 'rev-parse', 'HEAD'],
  timeout=N)` — this `timeout=` is **not reliably enforced on Windows** in this scenario: CPython's
  `Popen.communicate(timeout=...)`, on hitting the timeout, calls `kill()` then does a SECOND,
  **unbounded** `communicate()` to drain any remaining output before raising `TimeoutExpired` — if
  `git.exe` (or something wrapping it) leaves a descendant process holding the stdout/stderr pipe
  open, `kill()` only terminates the immediate child, and that second unbounded drain blocks until
  the real operation finishes on its own regardless of the requested timeout. Confirmed directly: a
  real session stalled ~84s on `git rev-parse HEAD` alone despite `timeout=3` already being passed.
  **Fix**: run the actual git calls on a background daemon thread and bound the MAIN thread with
  `thread.join(timeout=...)` instead — even if the underlying subprocess call never returns, the
  main thread is never blocked past the join timeout; the daemon thread is simply abandoned (same
  "stale thread" tolerance already documented for `TrialRunner.run_trial_state_machine()`'s
  `_stale_poll_threads`). **The underlying git slowness on this rig is still unexplained and NOT
  fixed by this** — confirmed on real hardware that even after the threading fix, `git rev-parse
  HEAD` alone was still regularly taking longer than the initial 5s join timeout (registering
  `GIT_COMMIT='unknown'` every real session), so the timeout was bumped to 15s — enough room to
  usually succeed, while staying far below the original 60-90s stall this mechanism exists to
  bound. If `GIT_COMMIT` still shows `'unknown'` after this, that's this same pre-existing rig-level
  git slowness, not a new problem.
- **`WheelShapingPlots` (`_wheel_shaping_shared/wheel_shaping_plots.py`) was deliberately pruned,
  then partially re-expanded, per explicit back-and-forth feedback — check current scope before
  assuming a panel is or isn't wanted.** An early pass removed the outcome tally, click raster,
  abort-by-epoch tally, and response-time histogram panels as either redundant with panels already
  shown or more post-hoc-analysis than live-session-relevant. A later explicit request restored (in
  a different, more compact form) the outcome-percentage bars (now a fixed 4-category
  correct/incorrect/no_response/abort vocabulary, `_OUTCOME4_ORDER`/`_OUTCOME4_COLORS`, distinct
  from the raw per-protocol `OUTCOME_COLORS` dict) and the reaction-time histogram
  (correct/incorrect), and added a genuinely new psychometric-curve panel (P(chose right) vs. signed
  click-count evidence via `trial_clicks['realized_delta']` — confirmed to be exactly `n_right -
  n_left`, signed independent of presented side — binned; only meaningful for a genuine
  Reward/NoReward response, gated the same way `response_time_s`/`click_diff` are in `add_trial()`).
  Click raster and abort-by-epoch tally stayed pruned (not re-requested). Layout was also reworked:
  `constrained_layout=True` (not a one-time `tight_layout()` call, which doesn't recompute as
  legends/content change) + per-row `gridspec_kw={'height_ratios': [...]}` so only the movement
  raster and the two lick panels span full width — every other panel (bars, small line plots) is
  genuinely compact, not stretched to a full-width row's default height. `_capped_figsize()` also
  changed semantics: instead of only ever shrinking a fixed "desired" size to fit the screen, it now
  targets `width_fraction` (default 0.5, i.e. half the actual screen width, queried the same
  Tk-root way as before) and scales height to match the mosaic's own natural aspect ratio, THEN
  shrinks both dimensions further (preserving that ratio) only if the resulting height would still
  overflow the screen — fitting on screen always wins over hitting the exact width target. On this
  rig's real 1920x1080 screen, Stage 3/4's taller 6-row mosaic lands around 786x1000px (height-bound,
  short of the full half-width target), Stage 1/2's shorter mosaic around 909x1000px (closer to it)
  — expected and correct given the aspect-ratio math, not a bug. `WheelShapingPlots.__init__()` also
  gained a `reward_ul=None` constructor parameter (passed by all 4 stage scripts as
  `reward_ul=VAR_REWARD_UL`) purely so the reward-aligned lick raster's own title can show total
  **consumed** water (`VAR_REWARD_UL * count of rewarded trials with >=1 lick registered`, not
  merely delivered) — every panel `fontsize=`/`tick_params(labelsize=...)` was also generally
  reduced for panels that are now half-width, since the earlier layout rework otherwise left
  several titles/legends visibly overflowing their own panel (confirmed by rendering real preview
  PNGs and reading them back, not just running headless-without-inspecting).
- **The rotary really does wrap at +/-180deg, and the two consumers of `WHEEL_POS` deliberately
  disagree about whether to unwrap it.** Verified empirically rather than assumed: across every
  session recorded on this rig (50k+ samples) not one raw `WHEEL_POS` value falls outside +/-180,
  so the firmware wrap is real and the raw stream is bounded by construction. What a consumer
  should do with that differs:
  - `_wheel_shaping_shared/derive_intrial_threshold.py` (`_session_wheel_trace()`) **does** unwrap,
    per trial segment, because its sliding-window excursion percentile needs true cumulative
    rotation — a window straddling a wrap would otherwise report a spurious ~360deg excursion for a
    tiny real movement. It must never unwrap across a segment boundary (each trial re-zeros via
    `rotary.set_zero_position()`), and its anchor lookup tries `SM_SEND_TIME` then `TRIAL_START`:
    checking only the former, as an earlier version did, silently sent every Stage 1/2 session down
    the session-wide fallback that unwraps straight across those resets (measurably worse on a real
    session: -865..+1900deg vs -1635..+895deg).
  - `run_session.py` (`parse_wheel_position_series()`) deliberately does **not** unwrap, and plots
    the raw wrapped degrees. It did unwrap briefly, added on the same reasoning as the above, and
    that was a real reported bug: on a real session it drove the dashboard panel to -1635..+895deg,
    because every genuine wrap crossing of a briskly-turned wheel accumulates into true total
    rotation (one trial there crossed the boundary 5 times in 5.5s, ~4.5 rotations). Cumulative
    rotation is the right quantity for an excursion percentile and the wrong one for a monitoring
    panel whose threshold reference lines sit at single-digit degrees. **Before "fixing" a wheel
    trace in either direction, decide which of these two questions the consumer is asking.**
- **Clocks: MATLAB Bpod's convention is to put everything on the state machine's own clock**
  (`TrialStartTimestamp` + trial-relative state/event times; external devices are synced to it,
  never to the PC clock). Here:
  - The parser now reads each trial's `TRIAL-BPOD-TIME` INFO row (`BPOD-INITIAL-TIME` is that
    trial's `TrialStartTimestamp`) into `bpod_start`.
  - `session_csv_parser.fit_host_to_bpod()` fits host→Bpod linearly from each trial's host anchor.
    Measured on real sessions: 6–16ppm drift, ~4ms residual SD, 10ms max.
  - `wheel_samples_bpod_time()` places stream-mode wheel samples exactly, via the per-trial
    `ROTARY_MARKER` (module clock) vs the first state's start (Bpod clock).
  - `session_struct_export` writes `TrialStartTimestamp`, `WHEEL_POS_bpod_t`, `camera.bpod_t` and
    the fit into every struct.
  - The host anchor is now `SM_RUN_TIME` (= `runner.last_run_t`, taken right before RUN), registered
    by every stage for every choice machine; Stage 3–5's cue machine keeps `SM_SEND_TIME`. Older
    sessions with neither get an anchor recovered from `THRESHOLD_CROSSING_TIME`/`LICK_TIMES_IN`
    (`derived_host_anchor()`).
  - **Never use `TRIAL_START` as a per-trial anchor.** It is registered before the trial's own
    TRIAL row, so the parser files it under the *previous* trial. `run_session.py` did exactly this
    for Stage 1/2 lick/reward times until 2026-10-22, offsetting them by roughly one trial. Use
    `session_csv_parser.trial_host_anchor()`.
- **`SM_SEND_TIME`-style host-clock anchors must be captured AFTER `send_state_machine()`, not
  before the state machine is built.** Bpod's own event offsets are hardware-relative, zeroed at
  the real (later) hardware trial start, so anchoring them to a `time.time()` taken before SM
  construction + USB upload added that whole gap as drift — measured at 0.22-0.48s on a real
  session. `TrialRunner.run_trial_state_machine()` now records `self.last_send_t` immediately after
  the upload returns, and every stage script reassigns `send_t = runner.last_send_t` (and
  `cue_send_t` likewise, for stage3-5's separate cue-period machine) right after the corresponding
  thread's `join()`, before deriving anything from it. Every derived VAL in all 5 stages uses that
  anchor — `SM_SEND_TIME`, `THRESHOLD_CROSSING_TIME`, `LED_ON_TIME`, `DOT_ONSET_TIME`,
  `DOT_DISAPPEAR_TIME`, `ABORT`, `TIMED_OUT`, the reward time, and the port-event times below. Two
  deliberate exceptions: `CUE_ONSET_TIME` stays tied to the real `hifi.play()` moment, and the
  *early* `send_t` the render loop uses for its own dot-onset-delay comparison is left alone (it is
  a UX timing decision, not an arithmetic anchor). The residual RUN/install-ack latency inside the
  blocking call is still unaccounted for — expect this to shrink the drift, not zero it.
- **Lick events are registered as both edges, via one shared helper.**
  `TrialRunner.register_port_events(prefix, events_dict, anchor_t)` registers
  `{prefix}_TIMES_IN`/`{prefix}_TIMES_OUT` (comma-joined, same convention as `CLICK_TIMES_L/R`) and
  returns both lists — prefixes `LICK` in stage1/2, `CUE_LICK`/`CHOICE_LICK` in stage3-5. Pairing
  In with Out makes per-contact duration auditable directly, which is what a suspected sensor
  debounce/threshold problem needs; there is no software knob for debounce anywhere in `pybpod-api`,
  so diagnosing that is a physical check on the behavior port, not a code change.
- **`CAMERA_FPS` is nominal and `CAMERA_FPS_REALIZED` is what actually happened** — both are
  registered. `CameraRecorder`'s throttle can only ever slow *toward* the nominal rate, never catch
  up past it, so the realized rate is routinely well below it (30.0 nominal vs ~21.3 measured);
  `compute_realized_fps()` derives it from the per-frame timestamps already being collected. Use
  the realized value for any analysis that converts frame indices to time.
- **(Polling mode only — the Tests/ scripts; the stages now stream, see "Hardware module notes")
  The `WHEEL_POS` poll rate is ~33Hz no matter what `VAR_POLL_HZ` says** (100 requested). The
  per-iteration rotary serial round-trip plus a synchronous CSV flush dominates, and
  `_trial_poll_loop`'s `time.sleep(self.poll_interval)` is additive on top of that work rather than
  sleeping only the remainder. Both the elapsed-adjusted sleep and the batched-flush work aimed at
  raising this ceiling were part of the reverted change described under "Hardware module notes", so
  the ~33Hz figure stands — treat `VAR_POLL_HZ` as a request, and take the real sample spacing from
  the data.

## Multi-box training-log sync (`AuditoryEvidenceAccum/records/build_training_log.py`)

`training_log.xlsx` is the **one non-code file this repo commits** (see "Local project data"
above) — one workbook, one sheet per animal, shared across every behavior box via plain `git
pull`/`push`, each box only ever able to see its own local session CSVs. This drove several
non-obvious design choices:

- **Computer-specific branches.** All code lives on `main`. A box that needs machine-only patches
  (e.g. its own conda interpreter path in the `.bat` launchers / `run_session.py`'s
  `_TASK_PYTHON_CANDIDATES`) stays checked out on its own branch named after the machine (e.g.
  `training05`) = `main` + just those patches — never put real code changes there, and never merge
  it into `main`. `sync_training_log.py` handles this: on a non-`main` branch it merges `main` in,
  then commits ONLY data (`training_log.xlsx` + `experiments/` session files) onto `main` via a
  temporary index (no checkout of `main`) and writes the main->branch merge commit by hand —
  a plain `git merge` refuses because the new data files already exist on disk untracked.
  Every `run_session.py` weight/notes Save commits and pushes (`sync(rebuild=False)`, since
  2026-11-05; it used to be `commit_data_locally()`, commit only). If the push fails the commit
  stays local and the dashboard's save label says so. `Sync Training Log.bat` also rebuilds
  the workbook first. Uses `git add --ignore-removal`, so deleting old local
  sessions never deletes them from `main`.
- **One mouse, one computer — nothing another computer wrote is overwritten.** Since session data
  is shared, every box has every box's sessions on disk, so `build_training_log.build_workbook()`
  only rebuilds sheets (and writes combined structs) for `owned_subjects()`: mice whose most recent
  session ran on THIS computer, detected by the session folder's own `user_settings.py` (gitignored,
  so it only exists where the session actually ran). `sync_training_log.tree_with_data()` likewise
  never commits changes to session files that ran elsewhere. When another computer pushed in the
  meantime, `reconcile_with_origin()` merges the two mains instead of failing: session files are
  unioned (refusing — not overwriting — if one file differs on both sides) and `training_log.xlsx`
  is merged sheet by sheet (`records/xlsx_sheet_merge.py`: their workbook, with this computer's own
  mice's sheets taken from ours). Verified with a simulated two-computer setup (both computers
  hand-typing into their own mouse's sheet while the other pushed). Two computers both running the
  same subject name (e.g. a shared `test` subject) would each claim it — the later sync's version
  of that one sheet wins.
  Code edits made on such a box should be committed on `main` (`git switch main`), then pulled into
  the machine branch (`git merge origin/main`, or just run the sync).
- **Update-in-place, not rebuild-from-scratch.** Rebuilding fresh every run (an earlier design)
  would silently wipe every OTHER box's sheet it can't see locally the moment two boxes' xlsx
  copies diverged even slightly. `build_workbook()` instead loads the existing file if present and
  touches ONLY the sheet(s) for subjects it found sessions for locally — every other sheet is left
  byte-for-byte untouched. There are no more separate `animals_metadata.json`/
  `session_manual_entries.csv` files (an earlier design) — DOB/Sex/Strain/Baseline weight
  (hand-typed once, in each sheet's own header block) and per-session `Weight (g)`/`Weight after
  task (g)`/`Notes`/`Water given by hand after task` (hand-typed per row) are now fields directly
  in the xlsx itself, since that's the one file already committed and synced; the script never
  overwrites a cell that's already been hand-filled.
- **Baseline weight is per row since 2026-12-03** (`Baseline (g)` column). A new row takes the
  header's current `Baseline weight (g)` and keeps it from then on (carried forward like the manual
  columns), and both `%` formulas divide by the row's own cell, not `$B$5`. So a new baseline
  (e.g. after a change in water schedule) applies from the session it's saved with onward, and
  never rewrites older rows. The dashboard asks before saving a changed baseline. The first
  rebuild after this change froze every existing row at the then-current header value.
- **Dashboard top line** (above the plots): elapsed, time left and water consumed/delivered,
  ticking every second. Start and cap come from the session VALs `SESSION_START_TIME`
  (host_clock) and `SESSION_CAP_S`, registered by all 5 stages. Older sessions fall back to
  `SESSION-STARTED` and show no time left.
- **`Weight after task (g)`/`Weight after task %`/`Water given by hand after task`** — three
  columns added alongside the original `Weight (g)`/`Weight %` pair, same placement logic
  (clustered together, right after `Weight %`, pushing `Trials`/etc. down). `Weight after task (g)`
  and `Water given by hand after task` are **manual** (added to `_MANUAL_COLUMNS`, carried forward
  across each run's full-sheet rewrite via the same read-before-clear/carry-forward-by-session-
  identity mechanism `Weight (g)`/`Notes` already use — extended the same non-generalized way,
  two more explicit keys in the same two spots, not refactored into a loop). `Weight after task %`
  is a **formula column**, byte-identical pattern to `Weight %`
  (`=IFERROR(<weight cell>/$<baseline cell>,"")`, refreshed every run) just referencing
  `Weight after task (g)`'s own resolved column letter instead of `Weight (g)`'s — both formulas
  read the *same* per-subject baseline weight cell, so a session's before/after weight both stay
  comparable to the same reference point.
- **`scan_all_sessions()` now scans the `Tests` project too, not just `AuditoryEvidenceAccum`**
  (`_SCAN_PROJECT_DIRS`) — added per explicit request once `full_protocol_lookback_test.py` (see
  "Poisson-clicks..." above) was confirmed working well on hardware, so its sessions could start
  feeding into the same per-animal training log. **Only protocols with a real `PROTOCOL_CONFIG`
  entry generate a row at all** (`summarize_session()` now returns `None` for anything else) — the
  `Tests` project has many bench-test protocols (`dot_wheel_test`, `camera_test`, `lick_reward`,
  ...) with no meaningful outcome taxonomy to report, and blindly including all of them would flood
  the log with all-`'unknown'`-outcome noise. Currently only `full_protocol_lookback_test` has a
  config entry beyond stage1/2. Its rows land in their own **`Test` section**
  (`_stage_label()`/`_TEST_PROTOCOL_LABELS`) within the relevant subject's own sheet, sorted after
  every numbered stage (the existing `_stage_sort_key()` fallback already sorted non-`stageN_`
  protocols last, alphabetically — no change needed there).
- **`full_protocol_lookback_test` needed two genuinely new outcome types in `classify_trial()`,
  not a fit into Stage 1/2's existing vocabulary.** It's a real 2AFC choice protocol — `incorrect`
  (`ErrorConsumption` visited, a real wrong-choice outcome) and `aborted` (`WheelAbort` visited, a
  mid-*cue*-period wheel movement from the separate `cue_sma` that runs before the choice state
  machine even exists for that trial — never co-occurs with rewarded/incorrect/no-response, since
  an aborted trial never reaches the second state machine at all) have no equivalent in Stage 1/2's
  shaping-only outcome set (`rewarded`/`withheld`/`no_movement`). Approximating them onto
  `withheld`/`aborts` was considered and rejected — those columns would then mean different things
  for different protocols' rows in the same sheet, which is exactly the kind of silent mismapping
  this codebase's own "native-STATE/EVENT-parsing" preference exists to avoid. Added as real new
  columns instead: `Incorrect`, `Wheel Aborts` (both auto, summed across a merged group same as
  `Withheld`/`No-movement`) — distinct from the pre-existing `Aborts` column, which is Stage 1/2's
  own `QUIESCENCE_BREAKS` VAL count and means something different again. `no_movement_states` is
  reused for `NoResponse` (a response-timeout, not "never moved the wheel") — close enough in
  spirit ("no choice made") that a new column wasn't worth it there. `side_from: 'event'` for this
  protocol, keyed on the same raw `RotaryEncoder1_3`/`RotaryEncoder1_4` threshold-crossing events
  the task script itself uses for `left_event`/`right_event` (its `Reward`/`ErrorConsumption` state
  names don't carry an L/R suffix the way Stage 2's `RewardL`/`RewardR` do, so `side_from: 'state'`
  doesn't apply here — same reasoning Stage 1 already established for its own `side_from: 'event'`
  choice).
- **Column layout is fully canonicalized (header row included) on every run**, not just
  append-only. An earlier design only ever *appended* new columns to whatever historical order a
  sheet already had, self-migrating the schema but never actually fixing a column's *position* once
  set — confirmed as a real, user-visible problem: `Weight (g)`/`Weight %` stayed stuck in their
  original positions across several schema revisions despite `COLUMNS`'s own list order changing
  each time. `_rewrite_subject_sheet()` now fully clears the table (`ws.delete_rows()`, header row
  included) and rewrites every column fresh from `COLUMNS`' own fixed order every run — a column
  reorder in code now actually reorders the real sheet, not just future ones. Old, now-orphaned
  labels (e.g. a since-removed `Protocol / Stage` column — redundant once rows are grouped into
  per-stage sections with their own header row, so it was dropped entirely) simply don't get
  recreated; nothing of value is lost since retired columns were already fully superseded.
- **`ws.column_dimensions` (width/hidden) is keyed by LETTER and survives `delete_rows()`/schema
  changes** — a real gotcha, confirmed directly: the hidden `Session started` key column used to sit
  at a different letter in an earlier schema iteration, and that letter's `hidden=True` flag
  lingered forever after the column moved elsewhere, making an unrelated *visible* column (`Num.
  Sessions`) appear hidden too. Every column's `hidden` flag is now explicitly reset to `False`
  before re-hiding only whichever letter `Session started` currently resolves to, every run — don't
  assume a fresh `_canonical_col_map()` write alone clears stale column-level (as opposed to
  cell-level) formatting.
- **Session merging (restart-combining)**: a session that got Stopped, Killed, or crashed partway
  through and was restarted within an hour (`_MERGE_GAP = 3600.0`s, same protocol only) is combined
  into ONE row — see `group_sessions()`/`combine_group()`. A session that reached its own natural
  end (`VAR_MAX_TRIALS`, registered as `SESSION_END_REASON='completed'` in the task script's own
  `for...else` branch — nothing is registered on the Stop/Kill/crash paths, so *absence* uniformly
  covers all three) always ends a group, never merging with what follows. Applies to every subject
  uniformly, including bench-test ones — an earlier design specifically excluded the `test` GUI
  subject from merging, which was reverted per explicit instruction once it became a recurring
  point of confusion ("why didn't these two sessions merge" turned out, twice, to be "they were run
  under the `test` GUI subject" before the exclusion was removed).
  - A session's own end time comes from the native `SESSION-ENDED` INFO row (`Bpod.close()` writes
    it) via `session_csv_parser.session_end_datetime()`; falls back to `started + event-span
    duration` when absent (the crash case — nothing wrote a clean end record).
  - Combining a group sums per-trial tallies (trial count, L/R turns, licks, aborts, consumed
    reward volume) and each member's own event-span `session_duration_s` (**not** the wall-clock
    gap between them — confirmed as a real bug and fixed: naively using `last.ended_dt -
    first.started_dt` inflated a plain, unmerged singleton session's own Duration from ~8s to
    ~116s by including Bpod connection/handshake overhead between `SESSION-STARTED` and the first
    real trial). `threshold_start_deg` comes from the first member, everything else "as of end of
    session" (`threshold_end_deg`, `gain_mult_end`, `direction_ratio_end`, `reward_ul`) from the
    last — same semantics a single session's own `_end` fields always had, just now "end of bout."
  - `Num. Sessions` is blank for an ordinary un-merged row (not `1`) — a bare `1` there read as if
    something had been combined when nothing had; it only shows a count once a real merge happened.
  - The hidden `Session started` column stores ALL member session-start timestamps, `; `-joined —
    this is the actual matching key across runs (exact match, or a strict-subset match when a
    restart later absorbs a session that used to stand alone into a bigger group), which is why
    hand-typed `Weight (g)`/`Notes` values correctly carry forward across a merge appearing later.
    **Splitting an already-merged group back apart (e.g. temporarily testing/reverting a merge
    behavior) is the one case this carry-forward doesn't handle** — the old row's superset key
    doesn't subset-match either resulting singleton, so hand-typed values on that row get orphaned
    and need restoring by hand. Confirmed hit twice while iterating on the merge-exclusion
    behavior above; not expected to come up in normal forward-only usage (real restarts only ever
    grow a group, never shrink one).
- **`session_struct_export.py`** (`_wheel_shaping_shared/`) writes a `.mat` (`scipy.io.savemat`,
  MATLAB-openable, `trials` comes out as a 1xN cell array of structs — the same shape as Bpod's own
  native `SessionData.RawEvents.Trial`) and `.json` (Python-readable) snapshot of a session,
  wired into both stage scripts at every termination path (normal finish, Stop, Kill) — enough to
  reconstruct exactly what a task was configured to do (`task_params`, harvested automatically via
  `{k: v for k, v in globals().items() if k.startswith('VAR_')}`, not a hand-maintained list) plus
  everything that happened. **The session's own CSV path must be captured BEFORE calling
  `my_bpod.close()`, not after** — confirmed directly in `bpod_base.py`: `close()` does `del
  self._session`, so `my_bpod.session._path` raises/is gone once `close()` has run. Local-only,
  never committed (see "Local project data" above). `merge_session_structs()` combines multiple
  raw sessions' own already-exported structs (preferring each member's own `.json`, which has
  `task_params` — not recoverable by re-parsing the raw CSV alone, since `VAR_*` values are never
  written into the CSV itself) into one `<first_session>_combined_struct.mat`/`.json`, called from
  `build_training_log.py`'s grouping step for any merged group. Since 2026-11-05 every combined
  trial carries `session_member` (1-based index into `members`) and `session_name`: each
  member's `bpod_start` restarts near 0, so sorting the combined trials by time alone would
  interleave the members.
- **One native Bpod INFO row's own "key" is a full descriptive sentence** ("This is a PYBPOD file.
  Find more info at ..."), not a short identifier like every other INFO key — confirmed present in
  every real session CSV's preamble, not a parsing bug. Broke `scipy.io.savemat` (`ValueError:
  Field names are restricted to 63 characters`) the first time struct export tried to use it
  directly as a MATLAB struct field name; `session_struct_export._sanitize_key()` strips
  non-identifier characters and truncates to 63 chars for exactly this reason — worth remembering
  for any future consumer that turns raw INFO-row keys into identifiers of any kind.
- **Batch launchers** in `records/`, for anyone who'd rather double-click than use a terminal:
  `Update Training Log.bat` (local refresh only, no git action), `Sync Training Log.bat` (`git
  pull` -> refresh -> commit+push `training_log.xlsx`, but only if it actually changed — a failed
  `pull` from a real conflict, which *will* happen eventually since `.xlsx` is a binary format git
  can't auto-merge, stops the script immediately with a clear message rather than risking a silent
  overwrite), and `Print Startup Checklist.bat` (regenerates the blank template). All three `cd
  /d "%~dp0"` first and try a hardcoded known-good Python path before falling back to `conda
  activate pybpod-environment`, so they work whether or not that exact interpreter path exists on
  a given box.

## Liquid reward (valve) calibration (`Calibration/`)

Water reward volume was never calibrated anywhere in this codebase until this section's own work —
`VAR_REWARD_UL` in the wheel-shaping stage scripts was a purely cosmetic placeholder (only ever
`register_value()`'d for logging, never fed into `VAR_REWARD_DURATION`, which is what actually
drives the valve, hardcoded to `0.1`s in every task script that fires one). `Calibration/` ports the
same underlying approach Sanworks' original MATLAB Bpod software uses
(`Bpod_Gen2/Functions/Calibration/Liquid Reward/LegacyBpodLiquidCalibration.m`/
`LegacyGetValveTimes.m` — the current MATLAB `master` has moved to a newer OOP wrapper around the
same idea; `pybpod-api` itself has no calibration functionality of its own at all, confirmed by
reading its source tree, so this is this lab's own from-scratch port, not something reused from the
Python Bpod stack):

- **Data collection**: fire a valve N times (100-500) at a given duration, weigh the *total*
  dispensed liquid in grams, convert to a per-pulse volume assuming water density 1 g/mL
  (`volume_uL = mass_g * 1000 / N`), append `(duration_ms, volume_uL)` to that valve's table.
  Repeat at a few different durations — needs ≥3 points before fitting (same minimum MATLAB's own
  `LegacyGetValveTimes.m` enforces).
- **Fit**: per-valve 2nd-order polynomial fit as `duration_ms = f(volume_uL)` (`numpy.polyfit(
  volumes, durations_ms, 2)`) — **not** the reverse, and not piecewise interpolation between raw
  points, matching MATLAB's own direction/order exactly.
- **Lookup**: `LiquidCalibration.get_valve_time_s(volume_ul, valve_id=1)` evaluates that polynomial
  and returns the open duration directly in **seconds**, ready to assign straight to a `state_timer`
  — the Python equivalent of `GetValveTimes(volume_uL, valveID)`. Raises `ValueError` rather than
  ever silently returning a guessed duration if that valve hasn't been fit yet.
- `Calibration/liquid_calibration.py` — the importable data/fit/lookup module (`LiquidCalibration`
  class), JSON-persisted (not MATLAB's `.mat` — git-diffable, same precedent as
  `wheel_shaping_state.json` elsewhere in this repo) at `Calibration/liquid_calibration.json`.
  **That JSON file is gitignored, not committed** — a valve's physical calibration (tubing, wear,
  reservoir height) is specific to *this* rig's own hardware, same reasoning already applied to
  `boards/`/`subjects/` configs being machine-specific and gitignored elsewhere in this repo. The
  `.py` files themselves ARE committed, as shared tooling.
- `Calibration/calibrate_liquid.py` — the interactive data-collection front end: a standalone PyQt5
  GUI (valve dropdown, editable duration/pulse-count/mass fields, a live points table, fit button,
  and a volume→duration lookup preview) — the Python/PyQt5 equivalent of MATLAB's own
  `BpodLiquidCalibration('Calibrate')` GUI, not a command-line prompt sequence. PyQt5 needed no new
  dependency (already pulled in by `pyforms-gui`). Deliberately **not** a PyBpod GUI task/plugin —
  calibration is a bench maintenance procedure, not project/session-tracked experiment data, so it
  connects to the Bpod board directly (`Bpod()`, same convention every task script uses) and skips
  all PyBpod project/task scaffolding. Firing the requested pulses (each pulse a real one-state Bpod
  `StateMachine`, hardware-timed — not a Python `time.sleep()` loop, same "prefer native Bpod timing"
  principle used throughout this codebase) runs on a background `QThread` so the UI stays responsive;
  the pulse-related buttons are disabled for the run's duration so only one thread ever touches the
  Bpod connection at a time (per the "background thread can never safely share a live Bpod
  connection with another thread" hazard documented under "Hardware module notes" below).
- **`calibrate_liquid.py` needs `Bpod(serial_port=VAR_BPOD_SERIAL_PORT)`, not a bare `Bpod()` —
  confirmed as a real, previously-shipped bug, not a hypothetical.** `BpodCOMProtocol.__init__`
  (`pybpod-api`) only calls `self.open()` automatically `if self.serial_port:`, and
  `self.serial_port` normally resolves from `settings.PYBPOD_SERIAL_PORT` — which every *real* task
  script gets for free from the session-local `user_settings.py` the PyBpod GUI auto-generates per
  run (confirmed on disk: `PYBPOD_SERIAL_PORT = 'COM10'` in dozens of session folders). This tool
  deliberately skips all of that GUI/project scaffolding, which also means it skips the one
  mechanism that gets a serial port into `Bpod()` automatically — so a bare `Bpod()` here silently
  never opens, `hardware.max_states` stays `None`, and "Run Pulses" fails with `TypeError: can't
  multiply sequence by non-int type 'NoneType'` deep inside `state_machine_base.py`. This shipped
  broken (the tool's very first hardware test hit exactly this, and it went unfixed and
  undocumented for a while — confirmed via git history: `Calibration/`'s entire history was one
  commit that added both files, no follow-up) until traced all the way through the actual
  `Bpod`/`BpodIO`/`BpodCOMProtocol` MRO chain. Fixed by adding `VAR_BPOD_SERIAL_PORT = 'COM10'` as
  a module-level, machine-specific constant (same "edit per box" convention as
  `VAR_ROTARY_USB_PORT`/etc. elsewhere) and passing it explicitly. **No real calibration data had
  ever been collected before this fix** (`liquid_calibration.json` didn't exist on this machine).
- **Fit-curve plot** (added per explicit follow-up — "similar to what is implemented in matlab"):
  a `matplotlib.backends.backend_qt5agg.FigureCanvasQTAgg` embedded directly in
  `CalibrationWindow`'s own PyQt5 layout (genuinely embedded, not a separate popup) — scatters the
  selected valve's raw points and overlays the fitted curve once one exists, refreshed from the
  same two places (`_refresh_table()`, `_on_fit()`) the points table/coefficients already refresh
  from, so it can't go stale relative to what else is on screen.
- **Fit persistence**: the fitted polynomial coefficients live in the same
  `Calibration/liquid_calibration.json` as the raw points (per-valve `coeffs` +
  `last_modified`, written by `LiquidCalibration.fit()`), not a separate file — same
  gitignored-machine-specific file as the raw data itself, so a fresh box always needs its own
  "Run Pulses" + "Fit" pass before any task script's calibrated-duration lookup will return real
  data (see `get_reward_duration_s()`'s fallback behavior below).
- **LED-blink diagnostic** (added after a hardware report of "no pulses heard, no liquid
  dispensed" during Run Pulses, with no error surfaced): `PulseRunner.run()`'s per-pulse
  `StateMachine` now also turns on `VAR_PULSE_LED_CHANNEL` (`'PWM1'`, Port 1's built-in LED — same
  channel/convention every task script already uses for a go-cue LED) for the same duration as the
  valve, in the same state, so both outputs start and stop together. Purely a diagnostic signal
  for a hardware run: if the LED blinks but no liquid comes out, Bpod is issuing the command
  correctly and the problem is physical (valve/tubing/reservoir); if the LED doesn't blink either,
  the problem is upstream of the valve command itself. The state-machine shape itself was
  structurally identical to every other reward-firing script in this codebase even before this
  diagnostic was added, so this doesn't fix anything by itself — it only narrows down *where* to
  keep looking. Root cause of the original "no liquid" report on this rig was never explicitly
  confirmed back to this tool; real calibration data has since been collected successfully.
- **Delete-point** (added after spotting a real data-quality issue in this rig's own collected
  data — duplicate 100ms entries logged at inconsistent volumes, 5.0 vs 10.0 µL/pulse, implying one
  was a bad run): `LiquidCalibration.remove_point(valve_id, index)` deletes one table entry and
  clears that valve's `coeffs`/`last_modified` (forces a re-fit before the next lookup rather than
  leaving a stale fit computed with the bad point still baked in). Exposed in the GUI as a "Delete
  Selected Point" button next to the points table (single-row selection, confirmation dialog before
  deleting) — no undo, so double-check the selected row before confirming.
- **`get_reward_duration_s(target_volume_ul, valve_id=1, fallback_s=0.1)`** (module-level function
  in `liquid_calibration.py`) is the actual integration point every task script uses — a thin
  try/except wrapper around `LiquidCalibration().get_valve_time_s()` that returns `fallback_s`
  (with a printed warning) instead of raising if that valve has no calibration data/fit yet, so an
  uncalibrated box still runs (at the old hardcoded 0.1s default) rather than crashing at import
  time. **All ~13 reward-delivering task scripts now call this** in place of a hardcoded
  `VAR_REWARD_DURATION`, across both projects:
  `Tests/tasks/{full_protocol_lookback_test, hifi_singleside_dot_test, hifi_singleside_gabor_test,
  hifi_singleside_test, hifi_alternating_easy_test, hifi_alternating_easy_gabor_test,
  gabor_wheel_test, camera_test, wheel_turn_reward, lick_reward, lick_timer}` and
  `AuditoryEvidenceAccum/tasks/{stage1_wheel_shaping, stage2_threshold_staircase,
  stage4_clicks_direction, stage5_resume_staircases}` (stage2 has two reward states,
  `RewardL`/`RewardR`, that already shared one `VAR_REWARD_DURATION` variable, so one substitution
  covers both). Each script sets its own `VAR_REWARD_UL` (target volume, `4.0` by default — the
  same magnitude the fallback's 0.1s was already approximating) and computes
  `VAR_REWARD_DURATION = get_reward_duration_s(VAR_REWARD_UL)` at import time, right where the
  hardcoded constant used to be. Every task file is exactly 4 directory levels below the repo root
  (`_projects/<Project>/tasks/<taskname>/<file>.py`), so the import boilerplate is identical
  everywhere: `sys.path.insert(0, os.path.join(_TASK_DIR, '..', '..', '..', '..', 'Calibration'))`
  before `from liquid_calibration import get_reward_duration_s`. Re-run "Run Pulses" + "Fit" in
  `calibrate_liquid.py` any time the physical rig's tubing/valve/reservoir changes — every script
  reads the JSON fresh at its own next launch, no code change needed to pick up a new fit.
- **`get_reward_duration_s(VAR_REWARD_UL)` (drives the valve) and `register_value('REWARD_UL',
  VAR_REWARD_UL)` (drives the training log's "Reward Amount (uL)" column) are two SEPARATE
  integration points — using one does not give you the other.** Confirmed as a real, already-shipped
  gap: `stage4_clicks_direction.py`/`stage5_resume_staircases.py` both computed and used
  `VAR_REWARD_UL` for the valve (and for their own `SESSION_WATER_UL` VAL) but never actually called
  `my_bpod.register_value('REWARD_UL', VAR_REWARD_UL)` the way `stage1_wheel_shaping.py`/
  `stage2_threshold_staircase.py` already did — so `build_training_log.py`'s
  `find_val_backward(trials, session_vals, 'REWARD_UL')` never found it, and every Stage 3/4 row's
  "Reward Amount (uL)"/"Total Volume (uL)" stayed blank even for sessions with real trials. Fixed by
  adding the missing `register_value()` call to both — but this only affects sessions recorded
  *after* the fix; already-recorded CSVs genuinely don't have the VAL and will stay blank for those
  historical rows, same "new column, old rows blank" precedent as every other column added to this
  training log.

## Sound (SPL) calibration (`Calibration/`) and its wiring into task scripts

Same underlying approach as `liquid_calibration.py` (see "Liquid reward" above), ported for HiFi
output level instead of valve timing: per-`(channel, frequency_hz)` `(amplitude, measured_spl_db)`
points, a 2nd-order polynomial fit as `amplitude = f(spl_db)` (the useful lookup direction, same
"fit in the direction actually needed at runtime" convention `liquid_calibration.py` already uses),
JSON-persisted at `Calibration/sound_calibration.json` (gitignored, rig-specific, same reasoning as
`liquid_calibration.json`). The HiFi driver has no native volume/gain/attenuation command at all —
`HiFiModule`'s own API is only `load()`/`push()`/`play()`/`stop()` — so "gain" here can only mean
the waveform's own peak-amplitude scale, a `[0, 1]` multiplier applied before `load()`.

- **Calibration axis is `(channel, frequency_hz)`, not just frequency, and channel/frequency are
  NOT independently choosable**: left is always the low-frequency channel, right always the
  high-frequency channel (`sound_calibration.CHANNEL_FREQUENCIES_HZ`: `'L': [4000, 5000]`,
  `'R': [10000, 12000]`) — one source of truth both this module's own validation and
  `calibrate_sound.py`'s GUI read from, matching the same left=low/right=high convention
  `click_train_v2.py`'s own `VAR_LEFT_FREQ_HZ`/`VAR_RIGHT_FREQ_HZ` now use (see below — this
  wasn't always true, and the mismatch was a real, confirmed bug).
- **`calibrate_sound.py`'s calibration stimulus is a repeated click train, not one long continuous
  tone — a real, confirmed methodology gap, not a hypothetical one.** It originally played one long
  tone (`VAR_DEFAULT_DURATION_S = 5.0`s) for the SPL meter to read, but the real task plays 8ms
  click pips (`click_train_v2.VAR_CLICK_DURATION_S`). An SPL meter's time-integration (even on
  "fast" response, ~125ms) cannot fully catch up to something that brief, so a click at the SAME
  peak amplitude as a long calibration tone reads (and sounds) noticeably quieter than the tone
  did — the peak-amplitude-to-dB mapping from a sustained tone simply doesn't transfer to something
  that short; it's a different measurement, not just a less-precise one. Fixed by building the
  actual "Play Tone" playback out of `click_train_v2.py`'s own `VAR_CLICK_DURATION_S`/
  `VAR_CLICK_RAMP_MS` click shape (imported directly, not duplicated, so it can never silently drift
  from what a real task actually plays) repeated at a fixed `VAR_CALIBRATION_CLICK_ISI_S` (0.1s,
  10Hz) interval for the requested play duration — steady enough for the meter to read, while being
  duty-cycle-representative of the real stimulus instead of a continuous tone. Any calibration data
  collected before this fix (with the old tone-based stimulus) should be treated as suspect and
  probably worth re-collecting.
- **`get_calibrated_amplitude(target_spl_db, frequency_hz, channel='L', fallback_amplitude=1.0)`**
  (module-level function in `sound_calibration.py`) is the actual integration point every task
  script uses — same "thin try/except wrapper with a graceful hardcoded fallback" shape as
  `liquid_calibration.get_reward_duration_s()`. Unlike the raw `SoundCalibration.get_amplitude_for_spl()`
  it wraps (which stays intentionally unclamped, for the GUI's own preview/display purposes), this
  wrapper DOES clip the result to `[0, 1]` with a printed warning if the fit predicts something
  outside that range — a target dB beyond what the fit supports at unity gain would otherwise
  produce a waveform that clips/distorts, and this is the function whose output goes straight into
  a real waveform.
- **A `(channel, frequency_hz)` pair can have real measurement points collected but still have no
  usable fit** — confirmed directly on this rig's own `sound_calibration.json`: R/10000Hz had 5 real
  points spanning the full amplitude range, but `"coeffs": null` (never fit, or fit then cleared —
  `SoundCalibration.remove_point()` clears any existing fit as a side effect and requires an
  explicit re-fit afterward, same "don't show stale data" principle as `liquid_calibration.py`'s own
  `remove_point()`). `get_calibrated_amplitude()` can't distinguish "no data" from "data but no
  fit" from its own caller's perspective — both raise the same `ValueError` internally and fall back
  to `fallback_amplitude` — so a task script silently playing at an uncalibrated hardcoded fallback
  doesn't necessarily mean no calibration data exists for that pairing; check
  `calibrate_sound.py`'s own points table / `sound_calibration_report.txt` directly rather than
  assuming.
- **Click frequencies changed from 1000Hz(L)/4000Hz(R) to 4000Hz(L)/10000Hz(R)** in both
  `_shared/click_train_v2.py` and the older, separate `Tests/tasks/poisson_clicks_test/click_train.py`
  (v1, still used by `hifi_singleside_test.py`/`hifi_alternating_easy_test.py`, not yet migrated to
  v2) — the lower of each of `sound_calibration.CHANNEL_FREQUENCIES_HZ`'s calibrated pairs, so a
  real dB-SPL calibration fit actually exists for the frequencies really being played (the old
  1000/4000Hz values were never in the calibrated set at all, and calibration literally cannot
  apply to a frequency it has no data for). `build_waveform()` in both modules also changed from a
  single `amplitude_scale=1.0` parameter to two independent `amplitude_scale_left=1.0`/
  `amplitude_scale_right=1.0` parameters (applied as a final multiply of the whole `left`/`right`
  buffer, same place the old single scalar multiply happened) — necessary because the calibration
  fit is genuinely per-channel and the two channels' curves generally differ.
- **`hifi_setup.compute_calibrated_amplitudes(target_spl_db, left_freq_hz, right_freq_hz)`** is the
  one shared helper every HiFi-using task script calls to turn its own `VAR_TARGET_SPL_DB` into the
  actual per-channel `amplitude_scale_left`/`amplitude_scale_right` passed to `build_waveform()` —
  added to `hifi_setup.py` (all 8 HiFi-using scripts already import it) for the same "one place this
  computation lives, can't drift between scripts" reasoning as `create_dot_display()` above. Wired
  into all 8 HiFi-using task scripts across both projects:
  `AuditoryEvidenceAccum/tasks/{stage4_clicks_direction, stage5_resume_staircases}` and
  `Tests/tasks/{full_protocol_lookback_test, hifi_singleside_gabor_test, hifi_singleside_dot_test,
  hifi_alternating_easy_gabor_test, hifi_singleside_test, hifi_alternating_easy_test}` — each sets
  its own `VAR_TARGET_SPL_DB = 70.0` (flagged tunable, no doc-specified value) and registers it plus
  `LEFT_FREQ_HZ`/`RIGHT_FREQ_HZ` as session-level VALs before its trial loop, same "registered once,
  lands in `session_vals` not per-trial `vals`" pattern `GIT_COMMIT` already uses. Stage 3's existing
  warmup click-level attenuation (`10 ** (-VAR_CLICK_ATTENUATION_DB / 20.0)`) is layered ON TOP of
  the calibrated base amplitude per channel (dB below the calibrated target, not below a raw
  uncalibrated amplitude) — the only script with this extra layering; the other 7 apply the
  calibrated amplitudes directly. `build_training_log.py` reads `TARGET_SPL_DB`/`LEFT_FREQ_HZ`/
  `RIGHT_FREQ_HZ` the same session-level-VAL way as `GIT_COMMIT`, as three new columns — populated
  only for the 3 protocols with a `PROTOCOL_CONFIG` entry (`stage4_clicks_direction`,
  `stage5_resume_staircases`, `full_protocol_lookback_test`), blank elsewhere.

## Architecture notes

- The GUI plugin system (`pybpod-gui-plugin` + everything in `pybpod/plugins/`) is built on the
  `pyforms-generic-editor` framework (in `pybpod/libraries/`), which loads plugins by Python package
  name from `GENERIC_EDITOR_PLUGINS_LIST` in `pybpod/user_settings.py`. Adding a new plugin
  submodule to the repo is not enough by itself — it must also be added to that list (and
  installed) to actually load. `SETTINGS_PRIORITY` in `user_settings.py` controls settings-file
  precedence when multiple `user_settings.py` files are discoverable (see
  `logging-bootstrap`/`pyforms` settings resolution).
- `pybpod-api` talks to the physical Bpod device over serial; `pybpod-gui-api` and
  `pybpod-gui-plugin` are the layers that expose that over the desktop GUI (built on `pyforms-gui`,
  a Qt-based forms framework). Hardware-facing changes typically belong in `pybpod-api`; UI/workflow
  changes belong in `pybpod-gui-plugin` or the relevant plugin under `pybpod/plugins/`.
- Because packages are versioned and pinned against each other (see
  `pybpod/base/pybpod/setup.py`'s `install_requires`), a change in one submodule generally isn't
  picked up by a pip-installed (non-editable) instance of another until versions are bumped and
  republished — this only doesn't matter in the `-e` editable-install dev setup produced by
  `pybpod/utils/install.py`.
