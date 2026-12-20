import argparse
import asyncio
import getpass
import tomllib
import logging
import math
import os
import subprocess
import sys
import shlex
from calendar import monthrange
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime, time, timedelta
from typing import Any, Optional, cast
from tapo import ApiClient
from tapo.requests import EnergyDataInterval
from rich import print as rprint
from rich.text import Text
from rich.cells import cell_len
from rich.markup import escape as resc 
from textual import events
from textual.color import Color
from textual.css.query import NoMatches
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.widget import Widget
from textual.widgets import Button, Footer, Input, Select, Static
from textual.widgets._footer import FooterKey
from textual.theme import Theme


# ==========================================================
# Settings
# ==========================================================

# config.toml is created beside the Python file or executable when writable.
# Otherwise, it is created in the current user's standard config directory.
DEFAULT_CONFIG_TOML = r'''# https://github.com/lane-ftw/tapo-term
# tapo-term settings 

# Set $Env:TAPO_USERNAME = "<your username>" and $Env:TAPO_PASSWORD= "<your password>"
# if you don't want to be prompted

# Add one entry per plug.
plugs = [
    { ip = "X.X.X.X" },
    { ip = "Y.Y.Y.Y" },
]

[app]
rate_per_kwh = 0.2000

# Seconds to wait for one plug to answer a poll before marking it offline.
poll_timeout_s = 10

# Maximum number of live samples kept per plug (deque maxlen).
# 86400 = 24 hours at the 1-second polling interval.
history_max_points = 86400

# Width of the "More" dropdown button when tabs overflow.
more_button_width = 8

# Default theme. "textual-dark", "dracula", whatever.
theme = "custom"

# Default number of hours to look back in the Day view (0 = all available history)
history_hours = 0

# Show the keyboard shortcut bar when the application starts.
show_footer = true

# Start plug views in history only mode, hiding live telemetry and graph.
history_only = false

# Seconds between retry attempts while a plug is offline or waiting for NTP.
offline_retry_s = 10

[bindings]
# Keys are Textual action names; Textual runs action_<name> on the app.
# Each entry is { key = "...", show = true|false, label = "..." }.
#   key   - Textual key name ("p", "f2", "ctrl+p"). Set "" to disable.
#   show  - show in the bottom footer bar. Default: true.
#   label - footer text. Default: the action name.
previous_tab           = { key = "left",  label = "Prev" }    # Previous tab.
next_tab               = { key = "right", label = "Next" }    # Next tab.
show_all_plugs         = { key = "a", label = "All Plugs" }   # Show the All Plugs dashboard.
cycle_poll             = { key = "p", label = "Poll" }        # Cycle the detail polling interval.
cycle_range            = { key = "r", label = "Range" }       # Cycle the graph time range.
toggle_graph_style     = { key = "g", label = "Graph" }       # Toggle graph renderer (blocks / braille).
reset_peaks            = { key = "c", label = "Clear" }       # Clear history and peak stats.
toggle_graph_direction = { key = "d", label = "Dir" }         # Flip graph direction (newest left / right).
quit                   = { key = "q", label = "Quit" }        # Exit the application.
toggle_footer          = { key = "f", label = "Footer" }      # Toggle the bottom keyboard shortcut bar.
toggle_history_mode    = { key = "h", label = "History" }     # Toggle history only mode in a plug view.
select_plug_1          = { key = "1", show = false, label = "Plug 1" }   # Select plug tab 1.
select_plug_2          = { key = "2", show = false, label = "Plug 2" }   # Select plug tab 2.
select_plug_3          = { key = "3", show = false, label = "Plug 3" }   # Select plug tab 3.
select_plug_4          = { key = "4", show = false, label = "Plug 4" }   # Select plug tab 4.
select_plug_5          = { key = "5", show = false, label = "Plug 5" }   # Select plug tab 5.
select_plug_6          = { key = "6", show = false, label = "Plug 6" }   # Select plug tab 6.
select_plug_7          = { key = "7", show = false, label = "Plug 7" }   # Select plug tab 7.
select_plug_8          = { key = "8", show = false, label = "Plug 8" }   # Select plug tab 8.
select_plug_9          = { key = "9", show = false, label = "Plug 9" }   # Select plug tab 9.
select_plug_10         = { key = "0", show = false, label = "Plug 10" }  # Select plug tab 10.
toggle_relay           = { key = "",  show = false, label = "Toggle" }   # Disabled by default. NO SAFETY CONFIRMATION WHEN ENABLED.


[graph]
# Graph direction: False = newest sample on the right
#                  True  = newest sample on the left
reverse = true

# Start with user colors instead of the theme colors.
use_custom_colors = false

# Default renderer for detail graphs: "blocks" or "braille".
style = "braille"

# Default renderer for the All Plugs dashboard graphs: "blocks" or "braille".
dashboard_style = "braille"

# Number of text rows the detail graph should occupy
height_braille = 4
height_blocks = 4

# Use one of "█ ▓ ▒ ░" for full size blocks, "⣿" for the full braille cell
# Can use any single printable ASCII character
history_bar_char = "⣿"

# Graph blocks used by the "blocks" renderer.
blocks = "▁▂▃▄▅▆▇█"

# Braille dot -> bit. Index is (dot_row * 2 + dx), dot_row 0 is the top dot
# inside a cell, dx 0 is the left column.
braille_bits = [1,  8,  # row 0: left, right
                2, 16,  # row 1
                4, 32,  # row 2
                64, 128] # row 3

# Custom graph colors, from minimum load to peak.
custom_graph_colors = [
    "#00f5ff",  # cyan - minimum load
    "#009a4a",  # green - low
    "#00cc1f",  # green - low-mid
    "#aaff00",  # lime - mid
    "#ffff00",  # yellow - mid-high
    "#ffd500",  # yellow orange - high
    "#ff3b3b",  # red - very high
    "#ff0055",  # pink red - peak
]

[colors]
# One color per quantity, used everywhere. These are only fallbacks:
# TapoTerm._refresh_palette overwrites them in place from the active Textual theme.
power = "#f9e2af"
volt = "#89dceb"
amp = "#fab387"
pf = "#b4befe"
energy = "#a6e3a1"
cost = "#f5c2e7"
label = "#7f849c"
name = "#89b4fa"

# Add custom themes under [themes.<theme-name>].
# Send screenshots!
[themes.custom]
# ── Semantic roles (used by Textual widgets via $primary, $success, etc.)
primary = "#0099ff"     # blue - All Plugs button, blue borders, name/volt readouts
secondary = "#b0b0b0"   # grey - history cost figures, history-panel border
success = "#009a4a"     # green - ON status, history bars, energy values, telemetry-grid border
warning = "#ffff00"     # yellow - Clear button, graph-box border, power readouts
error = "#ff2244"       # red - OFFLINE status, Quit button, error text
accent = "#00f5ff"      # cyan - amp readout

# ── Base surfaces
foreground = "#f0f0f0"  # near white - default text, PF readout
background = "#0a0a0a"  # near black - app canvas
surface = "#161616"     # dark grey - Input/Select fill
panel = "#242424"       # dark grey - panel backgrounds
dark = true

[themes.custom.variables]
# Custom label color for this theme only. Read by _refresh_palette
# via get("app-label", …). Other themes don't define it, so they
# fall back to their own derived label color.
app-label = "#b0b0b0"


[web]
# Used by `tapo-term --serve`. Keep 127.0.0.1 unless a reverse proxy or VPN is in front.
host = "127.0.0.1"
port = 8000

# Public URL when served behind a reverse proxy ("" = none).
public_url = ""

# Browser tab title before the app sets its own.
title = "Tapo Terminal Power Monitor"


# TAPO_LOG        Log file path, or 1/true/yes for tapo_term.log in the same folder as tapo-term.
#                 Unset = silent. $Env:TAPO_LOG = "1" $Env:TAPO_LOG = "/logs/tapo.log"
# TAPO_LOG_LEVEL  DEBUG|INFO|WARNING|ERROR|CRITICAL (default WARNING, needs TAPO_LOG).
#                 $Env:TAPO_LOG_LEVEL = "DEBUG"
# LOG_FILE is generated automatically beside the source file or packaged executable.
'''




def get_app_directory() -> str:
    """Return the directory containing the script or packaged executable."""
    if getattr(sys, "frozen", False):
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.dirname(os.path.abspath(__file__))


def get_config_path() -> str:
    """Return the default config.toml path beside the script or executable."""
    return os.path.join(get_app_directory(), "config.toml")


def get_user_config_path() -> str:
    """Return config.toml in the platform's standard per-user config directory."""
    if sys.platform == "win32":
        base_directory = os.environ.get("LOCALAPPDATA")
        if not base_directory:
            base_directory = os.path.join(
                os.path.expanduser("~"), "AppData", "Local"
            )
    elif sys.platform == "darwin":
        base_directory = os.path.join(
            os.path.expanduser("~"), "Library", "Application Support"
        )
    else:
        base_directory = os.environ.get("XDG_CONFIG_HOME")
        if not base_directory:
            base_directory = os.path.join(os.path.expanduser("~"), ".config")

    return os.path.join(base_directory, "tapo-term", "config.toml")


def _ensure_config_file_writable(config_path: str, initial_contents: str) -> None:
    """Create the config if needed and verify the file can be written."""
    config_directory = os.path.dirname(config_path)
    if config_directory:
        os.makedirs(config_directory, exist_ok=True)

    if not os.path.exists(config_path):
        try:
            with open(config_path, "x", encoding="utf-8") as config_file:
                config_file.write(initial_contents)
        except FileExistsError:
            pass

    # Opening in append mode checks write access without changing the file.
    with open(config_path, "a", encoding="utf-8"):
        pass


def create_config_file(config_override: Optional[str] = None) -> str:
    """Create or locate a writable config.toml, using --config when supplied."""
    if config_override is not None:
        config_directory = os.path.abspath(os.path.expanduser(config_override))
        config_path = os.path.join(config_directory, "config.toml")
        try:
            _ensure_config_file_writable(config_path, DEFAULT_CONFIG_TOML)
        except OSError as err:
            raise SystemExit(
                f"Could not create or write settings file at {config_path}: {err}"
            ) from err
        return config_path

    app_config_path = get_config_path()
    initial_contents = DEFAULT_CONFIG_TOML
    try:
        _ensure_config_file_writable(app_config_path, initial_contents)
        return app_config_path
    except OSError as app_error:
        # A readonly config beside the app should be preserved when possible.
        fallback_contents = initial_contents
        if os.path.isfile(app_config_path):
            try:
                with open(app_config_path, "r", encoding="utf-8") as config_file:
                    fallback_contents = config_file.read()
            except OSError:
                pass

        user_config_path = get_user_config_path()
        try:
            _ensure_config_file_writable(user_config_path, fallback_contents)
            return user_config_path
        except OSError as user_error:
            raise SystemExit(
                "Could not create or write the settings file beside the app "
                f"({app_config_path}: {app_error}) or in the user config directory "
                f"({user_config_path}: {user_error}). Use --config /PATH/TO/DIR/ to choose "
                "another writable location."
            ) from user_error



def apply_config(config: dict[str, Any]) -> None:
    """Apply loaded TOML settings to the existing application constants."""
    global CONFIG, PLUGS, RATE_PER_KWH, POLL_TIMEOUT_S, OFFLINE_RETRY_S, DEFAULT_MORE_BUTTON_WIDTH
    global DEFAULT_THEME, DEFAULT_HISTORY_HOURS, DEFAULT_SHOW_FOOTER, DEFAULT_HISTORY_ONLY
    global HISTORY_MAX_POINTS
    global DEFAULT_GRAPH_REVERSE
    global DEFAULT_USE_CUSTOM_GRAPH_COLORS, DEFAULT_GRAPH_STYLE
    global DEFAULT_DASHBOARD_GRAPH_STYLE
    global DEFAULT_GRAPH_HEIGHT_BRAILLE, DEFAULT_GRAPH_HEIGHT_BLOCKS
    global DEFAULT_HISTORY_BAR_CHAR, BLOCKS, BRAILLE_BITS, C
    global CUSTOM_GRAPH_COLORS, GRAPH_COLORS, CUSTOM_THEMES

    app = config["app"]
    graph = config["graph"]

    # Reject values that would otherwise fail later, inside the running app.
    if not all(isinstance(p, dict) and "ip" in p for p in config["plugs"]):
        raise ValueError("every entry in plugs needs an ip, e.g. { ip = \"10.0.0.5\" }")
    if not isinstance(app["rate_per_kwh"], (int, float)):
        raise ValueError("app.rate_per_kwh must be a number")
    if not isinstance(app["poll_timeout_s"], (int,)) or app["poll_timeout_s"] <= 0:
        raise ValueError("app.poll_timeout_s must be a positive number")
    if not isinstance(app["offline_retry_s"], (int,)) or app["offline_retry_s"] <= 0:
        raise ValueError("app.offline_retry_s must be a positive number")
    if not isinstance(app["more_button_width"], int) or app["more_button_width"] < 1:
        raise ValueError("app.more_button_width must be a whole number of 1 or more")
    if not isinstance(app["offline_retry_s"], (int,)) or app["offline_retry_s"] <= 0:
        raise ValueError("app.offline_retry_s must be a positive number")
    if not isinstance(app["history_max_points"], int) or app["history_max_points"] < 1:
        raise ValueError("app.history_max_points must be a whole number of 1 or more")
    if graph["style"] not in ("blocks", "braille"):
        raise ValueError('graph.style must be "blocks" or "braille"')
    if graph["dashboard_style"] not in ("blocks", "braille"):
        raise ValueError('graph.dashboard_style must be "blocks" or "braille"')
    if len(graph["braille_bits"]) != 8:
        raise ValueError("graph.braille_bits must have exactly 8 numbers")
    if len(graph["blocks"]) != 8:
        raise ValueError("graph.blocks must be exactly 8 characters")
    if len(graph["history_bar_char"]) != 1:
        raise ValueError("graph.history_bar_char must be a single character")
    for key in ("height_braille", "height_blocks"):
        if not isinstance(graph[key], int) or graph[key] < 1:
            raise ValueError(f"graph.{key} must be a whole number of 1 or more")

    CONFIG = config
    PLUGS = config["plugs"]
    RATE_PER_KWH = app["rate_per_kwh"]
    POLL_TIMEOUT_S = app["poll_timeout_s"]
    OFFLINE_RETRY_S =(app["offline_retry_s"])
    HISTORY_MAX_POINTS = app["history_max_points"]
    DEFAULT_MORE_BUTTON_WIDTH = app["more_button_width"]
    DEFAULT_THEME = app["theme"]
    DEFAULT_HISTORY_HOURS = app["history_hours"]
    if not isinstance(app["show_footer"], bool):
        raise ValueError("app.show_footer must be true or false")
    DEFAULT_SHOW_FOOTER = app["show_footer"]
    if not isinstance(app["history_only"], bool):
        raise ValueError("app.history_only must be true or false")
    DEFAULT_HISTORY_ONLY = app["history_only"]
    DEFAULT_GRAPH_REVERSE = graph["reverse"]
    DEFAULT_USE_CUSTOM_GRAPH_COLORS = graph["use_custom_colors"]
    DEFAULT_GRAPH_STYLE = graph["style"]
    DEFAULT_DASHBOARD_GRAPH_STYLE = graph["dashboard_style"]
    DEFAULT_GRAPH_HEIGHT_BRAILLE = graph["height_braille"]
    DEFAULT_GRAPH_HEIGHT_BLOCKS = graph["height_blocks"]
    DEFAULT_HISTORY_BAR_CHAR = graph["history_bar_char"]
    BLOCKS = graph["blocks"]
    BRAILLE_BITS = tuple(graph["braille_bits"])
    C = dict(config["colors"])
    CUSTOM_GRAPH_COLORS = list(graph["custom_graph_colors"])
    GRAPH_COLORS = list(CUSTOM_GRAPH_COLORS)
    CUSTOM_THEMES = [
        Theme(name=name, **theme_settings)
        for name, theme_settings in config.get("themes", {}).items()
    ]


def merge_defaults(defaults: dict[str, Any], user: dict[str, Any]) -> dict[str, Any]:
    """Overlay the user's settings on the defaults, so a key missing from an
    older config.toml falls back to its default instead of failing the load."""
    merged = dict(defaults)
    for key, value in user.items():
        if isinstance(value, dict) and isinstance(merged.get(key), dict):
            merged[key] = merge_defaults(merged[key], value)
        else:
            merged[key] = value
    return merged

def _wait_for_keypress() -> None:
    """Block until any key is pressed. Returns immediately if stdin is not a TTY."""
    if sys.stdin is None or not sys.stdin.isatty():
        return
    try:
        if sys.platform == "win32":
            import msvcrt
            key = msvcrt.getch()
            # Extended keys (arrows, F-keys) arrive as two bytes: a prefix
            # (\x00 or \xe0) followed by a scan code. Consume the second byte
            # so it is not left in the input buffer for the next read.
            if key in (b"\x00", b"\xe0"):
                msvcrt.getch()
            return
        import termios
        import tty
        fd = sys.stdin.fileno()
        old = termios.tcgetattr(fd)
        try:
            tty.setraw(fd)
            sys.stdin.read(1)
        finally:
            termios.tcsetattr(fd, termios.TCSADRAIN, old)
    except Exception:
        # Raw mode unavailable (unusual terminal, redirected stdin after the
        # isatty check, etc.) — don't hang the process.
        pass


def load_config() -> dict[str, Any]:
    """Load config.toml and apply its settings.

    First run (no config beside the app and none in the user config dir):
    create the default config, print where it was written and what to do
    next, wait for a keypress, then exit.
    """
    global CONFIG_PATH

    app_path = get_config_path()
    user_path = get_user_config_path()
    if os.path.isfile(app_path):
        config_path = app_path
    elif os.path.isfile(user_path):
        config_path = user_path
    else:
        config_path = create_config_file()
        rprint(
            f"[bold bright_white]No config.toml found[/] created default at:\n"
            f"  [bold cyan]{resc(config_path)}[/]\n"
            "\n"
            "  [green]1.[/] Edit it ([bold cyan]tapo-term --config[/]) and replace the placeholder plugs with your plug IPs.\n"
            "     [bold blue](X.X.X.X / Y.Y.Y.Y)[/]\n"
            "  [green]2.[/] Set [bold cyan]TAPO_USERNAME[/] and [bold cyan]TAPO_PASSWORD[/] in your environment\n"
            "     or you will be prompted on the next run.\n"
            "  [green]3.[/] Run the app again.\n",
            flush=True,
        )
        _t = Text()
        _t.append("Press any key to exit ", style="green")
        _t.append(" <3 ", style="bold bright_yellow")
        rprint(_t, flush=True)


        _wait_for_keypress()
        raise SystemExit(0)

    CONFIG_PATH = config_path
    try:
        with open(config_path, "rb") as config_file:
            user_config = tomllib.load(config_file)
    except tomllib.TOMLDecodeError as err:
        raise SystemExit(f"Invalid TOML in {config_path}: {err}") from err
    except OSError as err:
        raise SystemExit(f"Could not read settings file at {config_path}: {err}") from err

    if not isinstance(user_config.get("plugs"), list):
        raise SystemExit(f"The 'plugs' setting must be an array in {config_path}.")
    config = merge_defaults(tomllib.loads(DEFAULT_CONFIG_TOML), user_config)
    try:
        apply_config(config)
    except (KeyError, TypeError, ValueError) as err:
        raise SystemExit(f"Invalid setting in {config_path}: {err}") from err
    return config

def open_config_file(config_override: Optional[str] = None) -> None:
    """Open config.toml with the operating system's default editor."""
    config_path = create_config_file(config_override)
    try:
        if sys.platform == "win32":
            os.startfile(config_path)
        elif sys.platform == "darwin":
            subprocess.Popen(["open", config_path])
        else:
            subprocess.Popen(["xdg-open", config_path])
    except OSError as err:
        raise SystemExit(
            f"Could not open settings file automatically. Edit it here: {config_path}\n{err}"
        ) from err


# Set defaults at import time so the module remains importable before main() runs.
CONFIG: dict[str, Any] = {}
CONFIG_PATH = ""
PLUGS: list[dict[str, Any]] = []
RATE_PER_KWH = 0.2000
POLL_TIMEOUT_S = 10
HISTORY_MAX_POINTS = 86400
DEFAULT_MORE_BUTTON_WIDTH = 8
DEFAULT_THEME = "custom"
DEFAULT_HISTORY_HOURS = 0
DEFAULT_SHOW_FOOTER = True
DEFAULT_HISTORY_ONLY = False
DEFAULT_GRAPH_REVERSE = True
DEFAULT_USE_CUSTOM_GRAPH_COLORS = False
DEFAULT_GRAPH_STYLE = "braille"
DEFAULT_DASHBOARD_GRAPH_STYLE = "braille"
DEFAULT_GRAPH_HEIGHT_BRAILLE = 4
DEFAULT_GRAPH_HEIGHT_BLOCKS = 4
DEFAULT_HISTORY_BAR_CHAR = "⣿"
BLOCKS = "▁▂▃▄▅▆▇█"
BRAILLE_BITS = (0x01, 0x08, 0x02, 0x10, 0x04, 0x20, 0x40, 0x80)
C = {}
CUSTOM_GRAPH_COLORS: list[str] = []
GRAPH_COLORS: list[str] = []
CUSTOM_THEMES: list[Theme] = []
apply_config(tomllib.loads(DEFAULT_CONFIG_TOML))


# ==========================================================
# Logging & Error Helpers
# ==========================================================
LOG_FILE = os.path.join(get_app_directory(), "tapo_term.log")
log = logging.getLogger("tapo_term")


def setup_logging() -> None:
    """Logging is opt in via TAPO_LOG. Default: no file, no handlers, silent."""
    path = os.getenv("TAPO_LOG")
    if not path:
        log.addHandler(logging.NullHandler())
        return
    filename = LOG_FILE if path.lower() in ("1", "true", "yes") else path
    try:
        handler = logging.FileHandler(filename, encoding="utf-8")
    except OSError:
        log.addHandler(logging.NullHandler())
        return
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    log.addHandler(handler)
    log.setLevel(os.getenv("TAPO_LOG_LEVEL", "WARNING").upper())
    log.propagate = False


def format_error(err: BaseException) -> str:
    """Exception text that is never blank. A bare TimeoutError has no message."""
    text = str(err)
    return f"{type(err).__name__}: {text}" if text else type(err).__name__


def record_failure(ip: str, what: str, previous: str, err: BaseException) -> str:
    """Return the display text for err, and log it only when it differs from previous.

    Without the comparison a dead plug would write a traceback on every poll.
    """
    message = format_error(err)
    if message != previous:
        log.warning(
            "%s %s: %s",
            ip,
            what,
            message,
            exc_info=err if err.__traceback__ else None,
        )
    return message


def esc(value: Any) -> str:
    """Escape device or user supplied text before it goes into markup strings.

    Textual's own escape only handles complete tags. It leaves a stray "[/" alone
    and drops "[A]" from a nickname. Escaping every opening bracket is simpler and
    always safe.
    """
    text = str(value).replace("[", "\\[")
    # A trailing backslash would escape the bracket of the markup that follows.
    return text + " " if text.endswith("\\") else text


# ==========================================================
# Formatting & Date Helpers
# ==========================================================
def format_duration(seconds: int) -> str:
    seconds = int(seconds)
    d, rem = divmod(seconds, 86400)
    h, rem = divmod(rem, 3600)
    m, s = divmod(rem, 60)

    if d > 0:
        return f"{d}d {h:02d}h {m:02d}m"

    if h > 0:
        return f"{h}h {m:02d}m {s:02d}s"

    return f"{m}m {s:02d}s"


def shift_months(value: datetime, months: int) -> datetime:
    """Shift a datetime by calendar months, clamping the day if necessary."""
    month_index = value.year * 12 + (value.month - 1) + months
    year, month_zero = divmod(month_index, 12)
    month = month_zero + 1
    day = min(value.day, monthrange(year, month)[1])
    return value.replace(year=year, month=month, day=day)


# ==========================================================
# Stats & Bucketing
# ==========================================================
def nice_bucket(seconds: float) -> int:
    for step in (1, 2, 5, 10, 15, 30, 60, 120, 300, 600, 900, 1800, 3600):
        if seconds <= step:
            return step
    return math.ceil(seconds / 3600) * 3600


def calc_stats(history, range_sec, now_ts):
    if not history:
        return 0, 0.0, 0.0, 0.0, 0.0  # count, avg_w, min_w, max_w, avg_v

    cutoff = now_ts - range_sec if range_sec > 0 else 0
    count = 0
    sum_w = 0.0
    min_w = float("inf")
    max_w = -float("inf")
    sum_v = 0.0

    for sample in reversed(history):
        if range_sec > 0 and sample[0] < cutoff:
            break
        count += 1
        w = sample[1]
        sum_w += w
        if w < min_w:
            min_w = w
        if w > max_w:
            max_w = w
        if len(sample) > 2:
            sum_v += sample[2]

    if count == 0:
        return 0, 0.0, 0.0, 0.0, 0.0

    return count, sum_w / count, min_w, max_w, sum_v / count


def bucket_series(samples, width, range_sec, min_bucket=1, reverse=False):
    """samples: time ordered (ts, value, ...) tuples. Returns exactly `width` slots."""
    if not samples or width <= 0:
        return []
    last_ts = samples[-1][0]
    span = range_sec if range_sec > 0 else max(last_ts - samples[0][0], 1)
    bucket = nice_bucket(max(span / width, min_bucket))
    end_idx = int(last_ts // bucket)
    count = width if range_sec == 0 else min(width, math.ceil(range_sec / bucket))
    start_idx = end_idx - count + 1

    sums = {}
    for sample in reversed(samples):
        idx = int(sample[0] // bucket)
        if idx < start_idx:
            break
        acc = sums.get(idx)
        if acc is None:
            sums[idx] = [sample[1], 1]
        else:
            acc[0] += sample[1]
            acc[1] += 1

    out, prev = [], None
    for idx in range(start_idx, end_idx + 1):
        acc = sums.get(idx)
        if acc is not None:
            prev = acc[0] / acc[1]
        out.append(prev)

    # nice_bucket rounded `bucket` up, so count < width.  Stretch each bucket
    # column to fill `width` instead of leaving a blank strip.
    if len(out) < width and out:
        base, extra = divmod(width, len(out))
        stretched = []
        for i, v in enumerate(out):
            stretched.extend([v] * (base + (1 if i < extra else 0)))
        result = stretched
    else:
        result = [None] * (width - len(out)) + out
    return result[::-1] if reverse else result


# ==========================================================
# Graph Render
# ==========================================================
def _graph_bounds(vals: list[float], min_span: float) -> tuple[float, float]:
    """Step-align [lo, hi] around the values so the graph has stable gridlines."""
    lo, hi = min(vals), max(vals)
    span = max(hi - lo, min_span, hi * 0.05)
    step = 10 ** math.floor(math.log10(span)) / 2
    lo = math.floor(lo / step) * step
    hi = max(math.ceil(hi / step) * step, lo + span)
    return lo, hi


def _render_runs(line: list[tuple[str, Optional[str]]]) -> str:
    """Collapse a (char, color) row into Rich markup.

    Strips trailing blanks and merges consecutive same colored cells so the
    result has one [color]...[/] pair per run instead of per character.
    """
    while line and line[-1][0] == " ":
        line.pop()
    out = []
    buf: list[str] = []
    run_color: Optional[str] = None
    for ch, color in line:
        if color != run_color:
            if buf:
                out.append(
                    f"[{run_color}]{''.join(buf)}[/]" if run_color else "".join(buf)
                )
                buf = []
            run_color = color
        buf.append(ch)
    if buf:
        out.append(f"[{run_color}]{''.join(buf)}[/]" if run_color else "".join(buf))
    return "".join(out)


def render_graph(series, height: int = 1, min_span: float = 1.0) -> str:
    """Return Rich markup: one colored run per consecutive same-colored block."""
    vals = [v for v in series if v is not None]
    if not vals:
        return "\n".join(" " * len(series) for _ in range(height))

    lo, hi = _graph_bounds(vals, min_span)
    levels = height * 8
    top = len(GRAPH_COLORS) - 1

    col_units = []
    col_colors = []
    for v in series:
        if v is None:
            col_units.append(-1)
            col_colors.append(None)
            continue

        if hi > lo:
            unit = max(0, min(levels - 1, int((v - lo) / (hi - lo) * levels)))
        else:
            unit = 0

        col_units.append(unit)
        color_idx = int(unit / (levels - 1) * top) if levels > 1 else 0
        col_colors.append(GRAPH_COLORS[color_idx])

    rendered_rows = []
    for r in range(height):
        line = []
        base_unit = (height - 1 - r) * 8

        for i, unit in enumerate(col_units):
            if unit < 0:
                line.append((" ", None))
                continue

            if unit > base_unit + 7:
                ch = "█"
            elif unit > base_unit:
                filled = unit - base_unit
                ch = BLOCKS[filled - 1]
            else:
                ch = " "

            if ch == " ":
                line.append((" ", None))
            else:
                line.append((ch, col_colors[i]))

        rendered_rows.append(_render_runs(line))

    return "\n".join(rendered_rows)


def render_braille(series, height: int = 3, min_span: float = 1.0) -> str:
    """Return Rich markup for a braille cell graph."""
    vals = [v for v in series if v is not None]
    if not vals:
        blank = " " * max(1, len(series) // 2)
        return "\n".join(blank for _ in range(height))

    lo, hi = _graph_bounds(vals, min_span)
    width = max(1, len(series) // 2)
    levels = height * 4
    top = len(GRAPH_COLORS) - 1

    rows = []
    for row in range(height):
        line = []
        base_level = (height - 1 - row) * 4
        for col in range(width):
            bits = 0
            cell_max_l = -1
            for dx in (0, 1):
                idx = col * 2 + dx
                if idx >= len(series) or series[idx] is None:
                    continue
                v = series[idx]
                level = int((v - lo) / (hi - lo) * (levels - 1)) if hi > lo else 0

                if level >= base_level:
                    max_l = min(level, base_level + 3) - base_level
                    if max_l > cell_max_l:
                        cell_max_l = max_l
                    for l_in_cell in range(max_l + 1):
                        dot_row = 3 - l_in_cell
                        bits |= BRAILLE_BITS[dot_row * 2 + dx]

            if bits:
                cell_level = base_level + max(cell_max_l, 0)
                color_idx = int(cell_level / (levels - 1) * top)
                line.append((chr(0x2800 + bits), GRAPH_COLORS[color_idx]))
            else:
                line.append((" ", None))
        rows.append(line)

    return "\n".join(_render_runs(line) for line in rows)


# ==========================================================
# Models & Custom Widgets
# ==========================================================
class DoubleClickButton(Button):
    """A button that emits Pressed only on a mouse double-click."""

    def on_click(self, event: events.Click) -> None:
        # Suppress Button._on_click for every mouse click. The first click only
        # focuses the button; the second click in the chain performs the press.
        event.prevent_default()
        if event.chain == 2:
            self.press()
        else:
            self.app.set_focus(None)

    def _release_focus(self) -> None:
        if self.has_focus:
            self.app.set_focus(None)


class HistoryScroll(VerticalScroll):
    """Redraws the history bars once resizing settles."""

    _redraw_timer = None

    def on_resize(self, event: events.Resize) -> None:
        if self._redraw_timer is not None:
            self._redraw_timer.stop()
        redraw_history = getattr(self.app, "_redraw_history")
        self._redraw_timer = self.set_timer(0.05, redraw_history)


class NavBar(Horizontal):
    """Refits the plug tabs whenever this bar is laid out at a new size."""

    def on_resize(self, event: events.Resize) -> None:
        cast("TapoTerm", self.app)._update_nav_layout()


class GraphBox(Static):
    """Redraws the detail graph once its content width is final.

    A drag sends a Resize roughly every 15 ms, so the redraw is debounced.
    """

    _redraw_timer = None

    def on_resize(self, event: events.Resize) -> None:
        if self._redraw_timer is not None:
            self._redraw_timer.stop()
        self._redraw_timer = self.set_timer(0.05, self._redraw)

    def _redraw(self) -> None:
        self._redraw_timer = None
        cast("TapoTerm", self.app)._update_detail_widgets()


class TapoFooter(Footer):
    """Footer that suppresses tooltips for grouped navigation keys."""

    def compose(self) -> ComposeResult:
        for child in super().compose():
            if isinstance(child, FooterKey) and child.has_class("-grouped"):
                child.tooltip = None
            yield child


# eq=False keeps identity comparison. Generated equality would compare every
# field, including the large history deque, and would make instances unhashable.
@dataclass(eq=False)
class PlugState:
    name: str
    ip: str
    device: Any = None
    device_tz: Any = None
    # Held for every request to this plug: timer polls, toggles, renames and
    # history fetches. Only one request per plug is in flight at a time.
    lock: asyncio.Lock = field(default_factory=asyncio.Lock, repr=False)
    # True while a poll task for this plug is running, so the scheduler never
    # starts a second one. Plugs are polled independently of each other.
    polling: bool = False
    # Keep 24 hours of samples at the shortest 1 second polling interval.
    history: deque = field(default_factory=lambda: deque(maxlen=HISTORY_MAX_POINTS))
    stats: dict = field(
        default_factory=lambda: {
            "max_w": 0.0,
            "max_a": 0.0,
            "min_v": float("inf"),
            "max_v": 0.0,
        }
    )
    info: dict = field(default_factory=dict)
    usage_info: dict = field(default_factory=dict)
    energy_history: list = field(default_factory=list)
    history_mode: str = "day"  # day=hourly, month=daily, year=monthly
    range_idx: int = 1  # Default 5m graph range for this plug
    graph_reverse: bool = field(default_factory=lambda: DEFAULT_GRAPH_REVERSE)
    graph_style: str = field(default_factory=lambda: DEFAULT_GRAPH_STYLE)
    # Cached (key, markup) for rendered graphs.  Invalidated implicitly when
    # the key changes. see TapoTerm._graph_cache_key.  One slot per view so
    # the dashboard and the detail graph don't evict each other.
    _dash_graph_cache: Any = None
    _detail_graph_cache: Any = None
    _last_label: Any = None
    dashboard_poll_idx: int = 3  # Polling interval while using All Plugs
    detail_poll_idx: int = 3  # Polling interval while viewing this plug
    next_poll_at: Any = None
    history_days: int = 0  # Month view lookback; 0 = last 3 calendar months
    hourly_hours: int = field(
        default_factory=lambda: DEFAULT_HISTORY_HOURS  # 0 = all hourly data returned by the device
    )
    history_values_left: bool = False
    all_history_wh: Any = None
    all_history_last_refresh: Any = None
    all_history_error: str = ""
    history_error: str = ""
    info_error: str = ""
    error: str = ""
    tick: int = 0
    online: bool = False
    watts: float = 0.0
    volts: float = 0.0
    amps: float = 0.0
    va: float = 0.0
    pf: float = 0.0
    since_restart_wh: float = 0.0
    today_wh: float = 0.0
    month_wh: float = 0.0
    today_min: int = 0
    last_updated: Any = None


@dataclass
class _DashboardRow:
    """Cached widget references for one row of the All Plugs dashboard."""

    index: int
    name_btn: Button
    poll_sel: Select
    status_btn: DoubleClickButton
    power: Static
    volt: Static
    amp: Static
    pf: Static
    today: Static
    peak: Static
    avg: Static
    graph: Static
    history_err: Static

    @classmethod
    def from_dom(cls, app: "TapoTerm", index: int) -> "_DashboardRow":
        return cls(
            index=index,
            name_btn=app.query_one(f"#btn-dashboard-plug-{index}", Button),
            poll_sel=app.query_one(f"#select-poll-plug-{index}", Select),
            status_btn=app.query_one(f"#btn-dashboard-status-{index}", DoubleClickButton),
            power=app.query_one(f"#dashboard-power-{index}", Static),
            volt=app.query_one(f"#dashboard-volt-{index}", Static),
            amp=app.query_one(f"#dashboard-amp-{index}", Static),
            pf=app.query_one(f"#dashboard-pf-{index}", Static),
            today=app.query_one(f"#dashboard-today-{index}", Static),
            peak=app.query_one(f"#dashboard-peak-{index}", Static),
            avg=app.query_one(f"#dashboard-avg-{index}", Static),
            graph=app.query_one(f"#dashboard-graph-{index}", Static),
            history_err=app.query_one(f"#dashboard-history-error-{index}", Static),
        )


# ==========================================================
# App: TapoTerm
# ==========================================================
class TapoTerm(App):
    AUTO_FOCUS = None


    # ------------------------------------------------------
    # Setup (CSS, bindings, init)
    # ------------------------------------------------------
    CSS = (
        "#main-nav { height: 1; padding: 0 1; background: transparent; align: left middle; }\n"
        "#main-nav Button { margin-right: 1; min-width: 9; height: 1; min-height: 1; border: none; padding: 0 1; }\n"
        "#main-nav #btn-all-plugs { min-width: 10; padding: 0; }\n"
        "#plug-tabs { height: 1; width: auto; min-width: 1; }\n"
        "#plug-tabs Button { min-width: 10; max-width: 22; }\n"
        "#status-badge { padding: 0 1; height: 1; width: 1fr; min-width: 8; }\n"
        "#detail-toolbar { height: 1; padding: 0 1; background: transparent; align: left middle; }\n"
        "#detail-toolbar Button { margin-right: 1; min-width: 8; height: 1; min-height: 1; border: none; padding: 0 1; }\n"
        "#detail-toolbar Button#btn-toggle { width: 11; min-width: 11; max-width: 11; padding: 0; }\n"
        "#detail-toolbar .toolbar-label { width: auto; height: 1; content-align: left middle; margin-right: 0; }\n"
        "#detail-toolbar Select { height: 1; min-height: 1; padding: 0; margin-right: 1; }\n"
        "#detail-toolbar #select-poll { width: 8; min-width: 8; }\n"
        "#detail-toolbar #select-range { width: 9; min-width: 9; }\n"
        "#detail-toolbar .nav-button { min-width: 12; margin-left: 1; }\n"
        "#dashboard-view, #info-view { height: 1fr; }\n"
        "#live-view { height: 1fr; }\n"
        "#plug-tabs .hidden-dropdown { display: none; }\n"
        "#plug-tabs Select { width: auto; min-width: 12; max-width: 22; height: 1; min-height: 1; padding: 0; margin-right: 1; background: transparent; border: none; }\n"
        "#plug-tabs Select:focus { background: $primary; color: $background; }\n"
        "#plug-tabs #select-plug-overflow > SelectOverlay { width: auto; }\n"
        "#dashboard-summary { border: round $success; padding: 0 1; margin: 0; height: auto; background: transparent; }\n"
        "#dashboard-controls { height: 1; padding: 0; margin: 0 1; align: left middle; }\n"
        "#dashboard-controls .toolbar-label { width: 9; min-width: 9; height: 1; content-align: left middle; }\n"
        "#dashboard-controls Select { width: 10; min-width: 10; height: 1; min-height: 1; padding: 0; }\n"
        "#dashboard-controls #btn-retry { width: 13; min-width: 13; height: 1; min-height: 1; padding: 0 1; margin-left: 2; border: none; color: $text; }\n"
        "#dashboard-header, .dashboard-row { height: 1; width: 1fr; align: left middle; }\n"
        "#dashboard-header Static { height: 1; content-align: center middle; text-align: center; text-style: bold; padding: 0; margin: 0; color: $text-muted; }\n"
        "#dashboard-header .dash-poll-col { content-align: left middle; }\n"
        "#dashboard-header .dash-status-col { content-align: center middle; }\n"
        "#dashboard-header .dash-graph-col { content-align: left middle; padding: 0 0 0 1; }\n"
        "#dashboard-header .dash-name-col { content-align: left middle; text-align: left; }\n"
        "#dashboard-header .dash-name-col, #dashboard-list .dash-name { width: 20 ; min-width: 10; max-width: 26; padding: 0 1; }\n"
        "#dashboard-header .dash-poll-col, #dashboard-list .dash-poll { width: 8; min-width: 8; max-width: 8; }\n"
        "#dashboard-header .dash-status-col, #dashboard-list .dash-status { width: 8; min-width: 8; max-width: 8; }\n"
        "#dashboard-header .dash-power-col, #dashboard-list .dash-power { width: 9; min-width: 9; max-width: 9; }\n"
        "#dashboard-header .dash-volt-col, #dashboard-list .dash-volt { width: 9; min-width: 9; max-width: 9; }\n"
        "#dashboard-header .dash-amp-col, #dashboard-list .dash-amp { width: 8; min-width: 8; max-width: 8; }\n"
        "#dashboard-header .dash-pf-col, #dashboard-list .dash-pf { width: 5; min-width: 5; max-width: 5; }\n"
        "#dashboard-header .dash-today-col, #dashboard-list .dash-today { width: 8; min-width: 8; max-width: 8; }\n"
        "#dashboard-header .dash-peak-col, #dashboard-list .dash-peak { width: 9; min-width: 9; max-width: 9; }\n"
        "#dashboard-header .dash-avg-col, #dashboard-list .dash-avg { width: 9; min-width: 9; max-width: 9; }\n"
        "#dashboard-header .dash-graph-col, #dashboard-list .dash-graph { width: 16; min-width: 16; max-width: 16; content-align: left middle; text-align: left;}\n"
        "#dashboard-list { border: round $primary; padding: 0; margin: 0; height: auto; background: transparent; }\n"
        "#dashboard-list .dash-name, #dashboard-list .dash-status { height: 1; min-height: 1; border: none; padding: 0; margin: 0; }\n"
        "#dashboard-list .dash-name { content-align: left middle; text-align: left; background: transparent; color: $primary; }\n"
        "#dashboard-list .dash-status { content-align: center middle; }\n"
        "#dashboard-list .dash-poll { height: 1; min-height: 1; padding: 0; margin: 0; }\n"
        "#dashboard-list .dashboard-value { height: 1; content-align: center middle; text-align: center; padding: 0; margin: 0; }\n"
        "#dashboard-list .dash-graph { content-align: left middle; text-align: left; padding: 0 0 0 1; }\n"
        "#dashboard-list .dashboard-history-error { height: 1; padding: 0 1; margin: 0; color: yellow; }\n"
        "#history-panel { height: 1fr; min-width: 1; border: round $secondary; padding: 0; margin: 0; background: transparent; }\n"
        "#history-controls { height: 1; width: 1fr; min-width: 1; padding: 0; align: left middle; }\n"
        "#history-hours-label { width: 6; min-width: 6; height: 1; content-align: left middle; }\n"
        "#history-controls Input { width: 7; min-width: 7; height: 1; margin: 0 1 0 0; padding: 0 1; border: none; background: $surface; color: $text; content-align: center middle; }\n"
        "#history-controls Button { height: 1; min-height: 1; margin: 0 1 0 0; padding: 0; border: none; }\n"
        "#history-controls #btn-history-day { width: 5; min-width: 5; }\n"
        "#history-controls #btn-history-month { width: 7; min-width: 7; }\n"
        "#history-controls #btn-history-year { width: 6; min-width: 6; }\n"
        "#history-controls #btn-hours { width: 3; min-width: 3; }\n"
        "#history-controls #btn-history-values { width: 9; min-width: 9; }\n"
        "#history-scroll { height: 1fr; width: 1fr; min-width: 1; padding: 0; margin: 0; scrollbar-gutter: stable; scrollbar-background: $background; }\n"
        "#hourly-box { height: auto; width: 1fr; min-width: 1; padding: 0; margin: 0; background: transparent; text-wrap: nowrap; text-overflow: clip; }\n"
        "#rename-controls { height: 3; padding: 0 1; margin: 0 1; align: left middle; }\n"
        "#rename-controls Input { width: 1fr; height: 3; margin-right: 1; }\n"
        "#rename-controls Button { width: 12; min-width: 12; height: 3; }\n"
        "#rename-status { height: 1; margin: 0 2; }\n"
        ".box { border: round $primary; padding: 0; margin: 0; height: auto; background: transparent; }\n"
        "#telemetry-grid { border: round $success; }\n"
        "#graph-box { border: round $warning; height: auto; text-wrap: nowrap; text-overflow: clip; }\n"
        
    )


    DASHBOARD_BLOCKED_ACTIONS = frozenset(
        {
            "toggle_relay",
            "cycle_poll",
            "cycle_range",
        }
    )

    # Exact button id -> handler method name (handler takes (self, event)).
    _BUTTON_EXACT = {
        "btn-all-plugs":        "_btn_all_plugs",
        "btn-retry":            "_btn_retry",
        "btn-toggle":           "_btn_toggle",
        "btn-hours":            "_btn_hours",
        "btn-history-values":   "_btn_history_values",
        "btn-view-live":        "_btn_view_live",
        "btn-view-info":        "_btn_view_info",
        "btn-rename":           "_btn_rename",
        "btn-history-day":      "_btn_history_mode",
        "btn-history-month":    "_btn_history_mode",
        "btn-history-year":     "_btn_history_mode",
        "btn-reset":            "_btn_reset",
        "btn-quit":             "_btn_quit",
    }

    # Button id prefix -> handler method name (handler takes (self, index, event)).
    _BUTTON_PREFIX = (
        ("btn-dashboard-plug-",   "_btn_dashboard_plug"),
        ("btn-dashboard-status-", "_btn_dashboard_status"),
        ("btn-plug-",             "_btn_plug_tab"),
    )

    def __init__(self, plugs: list[PlugState]):
        super().__init__()
        self.plugs = plugs
        self.client: Optional[ApiClient] = (
            None  # set by start(); used to reconnect dead plugs
        )
        self._retrying = False
        self.selected_plug_idx = 0
        self.current_view = "dashboard"
        self.history_only = DEFAULT_HISTORY_ONLY
        self.use_custom_graph_colors = DEFAULT_USE_CUSTOM_GRAPH_COLORS
        self.dashboard_graph_style = DEFAULT_DASHBOARD_GRAPH_STYLE
        self.poll_intervals = [1, 2, 5, 10, 30, 60, 300, 600, 1800, 3600]  # seconds
        self.range_options = [
            60,
            300,
            900,
            3600,
            10800,
            28800,
            43200,
            86400,
            0,
        ]  # seconds (0 = All)
        self.poll_timer = None
        self._last_history_text = None
        self._last_title: Optional[str] = None
        # Options currently loaded into the "More" dropdown. Select.set_options
        # resets the selection, so it is only called when this list changes.
        self._overflow_options: list[tuple[str, int]] = []
        self._palette_gen = 0  # bumped by _refresh_palette; part of the graph cache key
        # Cached widget references. Populated once in on_mount.
        self._summary_widget: Any = None
        self._retry_button: Any = None
        self._poll_all_select: Any = None
        self._telemetry_grid: Any = None
        self._graph_box: Any = None
        self._dashboard_rows: list[_DashboardRow] = []

    @property
    def selected_plug(self) -> PlugState:
        return self.plugs[self.selected_plug_idx]

    def check_action(
        self, action: str, parameters: tuple[object, ...]
    ) -> Optional[bool]:
        """Hide actions that don't apply to the current view."""
        if action == "toggle_history_mode" and self.current_view != "live":
            return None
        if (
            self.current_view == "dashboard"
            and action in self.DASHBOARD_BLOCKED_ACTIONS
        ):
            return None
        return True

    # ------------------------------------------------------
    # Layout
    # ------------------------------------------------------
    def compose(self) -> ComposeResult:
        with NavBar(id="main-nav"):
            yield Button("All Plugs", id="btn-all-plugs", variant="primary")
            with Horizontal(id="plug-tabs"):
                for index, plug in enumerate(self.plugs):
                    yield Button(
                        self._plug_label(plug),
                        id=f"btn-plug-{index}",
                        variant="default",
                    )
                yield Select(
                    [],
                    prompt="More",
                    allow_blank=True,
                    compact=True,
                    id="select-plug-overflow",
                    classes="hidden-dropdown",
                )
            yield Static("Connecting...", id="status-badge")

        with Horizontal(id="detail-toolbar"):
            yield DoubleClickButton("Plug: -- ", id="btn-toggle", variant="default")
            yield Static("Poll:", classes="toolbar-label")
            yield Select(
                [(self._poll_label(sec), sec) for sec in self.poll_intervals],
                value=self.poll_intervals[self.selected_plug.detail_poll_idx],
                allow_blank=False,
                compact=True,
                id="select-poll",
            )
            yield Static("Range:", classes="toolbar-label")
            yield Select(
                [(self._range_label(sec), sec) for sec in self.range_options],
                value=self.range_options[self.selected_plug.range_idx],
                allow_blank=False,
                compact=True,
                id="select-range",
            )
            yield Button("Clear", id="btn-reset", variant="warning")
            yield Button("Quit", id="btn-quit", variant="error")
            yield Button(
                "LIVE", id="btn-view-live", classes="nav-button", variant="primary"
            )
            yield Button(
                "Device Info",
                id="btn-view-info",
                classes="nav-button",
                variant="default",
            )

        with VerticalScroll(id="dashboard-view"):
            yield Static("Connecting to plugs...", id="dashboard-summary")
            with Vertical(id="dashboard-list"):
                with Horizontal(id="dashboard-controls"):
                    yield Static("Poll all:", classes="toolbar-label")
                    yield Select(
                        [("Mixed", "mixed")]
                        + [(self._poll_label(sec), sec) for sec in self.poll_intervals],
                        value=(
                            self.poll_intervals[self.plugs[0].dashboard_poll_idx]
                            if self.plugs
                            else self.poll_intervals[3]
                        ),
                        allow_blank=False,
                        compact=True,
                        id="select-poll-all",
                    )
                    yield Button("Reconnect", id="btn-retry", variant="default")
                with Horizontal(id="dashboard-header"):
                    yield Static("PLUG", classes="dash-name-col")
                    yield Static("POLL", classes="dash-poll-col")
                    yield Static("STATUS", classes="dash-status-col")
                    yield Static("POWER", classes="dash-power-col")
                    yield Static("VOLT", classes="dash-volt-col")
                    yield Static("AMP", classes="dash-amp-col")
                    yield Static("PF", classes="dash-pf-col")
                    yield Static("TODAY", classes="dash-today-col")
                    yield Static("PEAK", classes="dash-peak-col")
                    yield Static("AVG", classes="dash-avg-col")
                    yield Static("LIVE GRAPH", classes="dash-graph-col")
                for index, plug in enumerate(self.plugs):
                    with Horizontal(
                        id=f"dashboard-row-{index}", classes="dashboard-row"
                    ):
                        yield Button(
                            self._plug_label(plug)[:26],
                            id=f"btn-dashboard-plug-{index}",
                            classes="dash-name",
                            variant="default",
                        )
                        yield Select(
                            [
                                (self._poll_label(sec), sec)
                                for sec in self.poll_intervals
                            ],
                            value=self.poll_intervals[plug.dashboard_poll_idx],
                            allow_blank=False,
                            compact=True,
                            id=f"select-poll-plug-{index}",
                            classes="dash-poll",
                        )
                        yield DoubleClickButton(
                            "OFFLINE",
                            id=f"btn-dashboard-status-{index}",
                            classes="dash-status",
                            variant="error",
                            disabled=plug.device is None,
                        )
                        yield Static(
                            "--",
                            id=f"dashboard-power-{index}",
                            classes="dashboard-value dash-power",
                        )
                        yield Static(
                            "--",
                            id=f"dashboard-volt-{index}",
                            classes="dashboard-value dash-volt",
                        )
                        yield Static(
                            "--",
                            id=f"dashboard-amp-{index}",
                            classes="dashboard-value dash-amp",
                        )
                        yield Static(
                            "--",
                            id=f"dashboard-pf-{index}",
                            classes="dashboard-value dash-pf",
                        )
                        yield Static(
                            "--",
                            id=f"dashboard-today-{index}",
                            classes="dashboard-value dash-today",
                        )
                        yield Static(
                            "--",
                            id=f"dashboard-peak-{index}",
                            classes="dashboard-value dash-peak",
                        )
                        yield Static(
                            "--",
                            id=f"dashboard-avg-{index}",
                            classes="dashboard-value dash-avg",
                        )
                        yield Static(
                            "--",
                            id=f"dashboard-graph-{index}",
                            classes="dashboard-value dash-graph",
                        )
                    yield Static(
                        "",
                        id=f"dashboard-history-error-{index}",
                        classes="dashboard-history-error",
                    )
                if not self.plugs:
                    yield Static("No plugs are configured.")

        with Vertical(id="live-view"):
            yield Static("Loading...", id="telemetry-grid", classes="box")
            yield GraphBox("Loading...", id="graph-box", classes="box")
            with Vertical(id="history-panel"):
                with Horizontal(id="history-controls"):
                    yield Button("Day", id="btn-history-day", variant="primary")
                    yield Button("Month", id="btn-history-month", variant="default")
                    yield Button("Year", id="btn-history-year", variant="default")
                    yield Static("Hours:", id="history-hours-label")
                    yield Input(value="0", placeholder="0=All", id="history-hours")
                    yield Button("✓", id="btn-hours", variant="primary")
                    yield Button("Wh/$:R", id="btn-history-values", variant="default")
                with HistoryScroll(id="history-scroll", can_focus=True):
                    yield Static("Loading...", id="hourly-box")

        with VerticalScroll(id="info-view"):
            yield Static("Loading...", id="device-details", classes="box")
            with Horizontal(id="rename-controls"):
                yield Input(placeholder="New device name", id="rename-input")
                yield Button("Rename", id="btn-rename", variant="primary")
            yield Static("", id="rename-status")

        yield TapoFooter()

    # ------------------------------------------------------
    # Theme & Palette
    # ------------------------------------------------------
    def _refresh_palette(self) -> None:
        """Rebuild the value colors and graph gradient from the active theme."""
        v = self.get_css_variables()

        def get(name: str, fallback: str) -> str:
            return v.get(name) or fallback

        def rich_name(value: str) -> str:
            # Textual's ANSI themes use "ansi_yellow"; Rich wants "yellow".
            return value[5:] if value.startswith("ansi_") else value

        def is_ansi(value: str) -> bool:
            return value.startswith("ansi_")

        def mix(a: str, b: str, factor: float, fallback: str) -> str:
            # ANSI colors have no fixed RGB value, so they cannot be blended.
            if is_ansi(a) or is_ansi(b):
                return fallback
            return Color.parse(a).blend(Color.parse(b), factor).hex

        fg = get("foreground", "#ffffff")
        bg = get("background", "#000000")
        ok = get("success", "#a6e3a1")
        warn = get("warning", "#f9e2af")
        bad = get("error", "#f38ba8")

        # Per-theme override via [themes.<name>.variables].app-label, else a
        # dimmed foreground.
        app_label = rich_name(get("app-label", ""))

        C.update(
            power=rich_name(warn),
            volt=rich_name(get("primary", "#89dceb")),
            amp=rich_name(get("accent", "#fab387")),
            pf=rich_name(fg),
            energy=rich_name(ok),
            cost=rich_name(get("secondary", "#f5c2e7")),
            label=app_label or mix(fg, bg, 0.45, "bright_black"),
            name=rich_name(get("primary", "#89b4fa")),
        )

        if self.use_custom_graph_colors:
            GRAPH_COLORS[:] = CUSTOM_GRAPH_COLORS
        elif any(is_ansi(c) for c in (ok, warn, bad)):
            GRAPH_COLORS[:] = [
                "green",
                "green",
                "green",
                "yellow",
                "yellow",
                "red",
                "red",
                "bright_red",
            ]
        else:
            GRAPH_COLORS[:] = [mix(ok, warn, i / 4, ok) for i in range(4)] + [
                mix(warn, bad, i / 3, warn) for i in range(4)
            ]

        # Any change to the palette invalidates every cached graph.
        self._palette_gen += 1

    def action_toggle_graph_colors(self) -> None:
        self.use_custom_graph_colors = not self.use_custom_graph_colors
        self._refresh_palette()
        self._update_dashboard()
        self._update_detail_widgets()

    def _on_theme_changed(self, _theme) -> None:
        self._refresh_palette()
        self._last_history_text = None
        self._update_dashboard()
        self._update_detail_widgets()

    # ------------------------------------------------------
    # Lifecycle
    # ------------------------------------------------------
    async def on_mount(self) -> None:
        for custom_theme in CUSTOM_THEMES:
            self.register_theme(custom_theme)
        if DEFAULT_THEME:
            try:
                self.theme = DEFAULT_THEME
            except Exception:
                pass
        self._refresh_palette()
        self.theme_changed_signal.subscribe(self, self._on_theme_changed)
        self._update_nav_layout()
        self.query_one(Footer).display = DEFAULT_SHOW_FOOTER

        overflow = self.query_one("#select-plug-overflow", Select)
        overflow.styles.width = DEFAULT_MORE_BUTTON_WIDTH
        overflow.styles.min_width = DEFAULT_MORE_BUTTON_WIDTH
        overflow.styles.max_width = DEFAULT_MORE_BUTTON_WIDTH

        # Cache widget references used in the poll-tick update paths.
        self._summary_widget = self.query_one("#dashboard-summary", Static)
        self._retry_button = self.query_one("#btn-retry", Button)
        self._poll_all_select = self.query_one("#select-poll-all", Select)
        self._telemetry_grid = self.query_one("#telemetry-grid", Static)
        self._graph_box = self.query_one("#graph-box", GraphBox)
        self._dashboard_rows = [
            _DashboardRow.from_dom(self, i) for i in range(len(self.plugs))
        ]
        for row in self._dashboard_rows:
            row.poll_sel.styles.border = None
            row.poll_sel.styles.margin = 0
            row.poll_sel.styles.padding = 0
            row.status_btn.styles.margin = 0
        # Draw the UI immediately so the user sees something.
        self._show_view("dashboard")
        self._sync_history_controls()
        self._update_nav_layout()

        # Start the polling timer immediately.
        now = asyncio.get_running_loop().time()
        for plug in self.plugs:
            plug.next_poll_at = now + self._effective_interval(plug)
        self.poll_timer = self.set_interval(0.25, self.poll_due_devices)

        # Fetch initial data for all plugs in the background.
        self.run_worker(self._initial_fetch_all())

    async def _initial_fetch_all(self) -> None:
        """Fetch initial data for all plugs in parallel without blocking the UI."""
        targets = [plug for plug in self.plugs if plug.device is not None]

        if targets:
            results = await asyncio.gather(
                *(self._initial_fetch_one(plug) for plug in targets),
                return_exceptions=True,
            )
            for plug, result in zip(targets, results):
                if isinstance(result, BaseException) and not isinstance(
                    result, asyncio.CancelledError
                ):
                    log.warning(
                        "%s initial fetch failed: %s",
                        plug.ip,
                        format_error(result),
                        exc_info=result if result.__traceback__ else None,
                    )

        # The first poll tells us which plugs are online. Reschedule from that
        # state so offline/NTP plugs retry at OFFLINE_RETRY_S instead of
        # waiting out a long configured interval.
        loop_now = asyncio.get_running_loop().time()
        for plug in self.plugs:
            plug.next_poll_at = loop_now + self._effective_interval(plug)

        try:
            self._update_dashboard()
            self._update_detail_widgets()
            self._update_status_badge()

            for plug in self.plugs:
                self._sync_plug_tab_label(plug)
            self._update_nav_layout()
        except NoMatches:
            pass

    async def _initial_fetch_one(self, plug: PlugState) -> None:
        plug.polling = True
        try:
            async with plug.lock:
                await self.refresh_slow_data(plug)
                await self.refresh_all_history_total(plug)
                await self.refresh_history_data(plug)
                await self.poll_device(plug)
        finally:
            plug.polling = False

    # ------------------------------------------------------
    # Label Helpers
    # ------------------------------------------------------
    def _plug_label(self, plug: PlugState) -> str:
        return str(plug.info.get("nickname") or plug.name)

    def _poll_label(self, sec: int) -> str:
        if sec == 3600:
            return "1hr"
        if sec == 60:
            return "60s"
        if sec >= 60 and sec % 60 == 0:
            return f"{sec // 60}m"
        return f"{sec}s"

    def _range_label(self, sec: int) -> str:
        if sec == 0:
            return "All"
        if sec >= 3600 and sec % 3600 == 0:
            return f"{sec // 3600}h"
        return f"{sec // 60}m" if sec >= 60 else f"{sec}s"

    # ------------------------------------------------------
    # Device Communication
    # ------------------------------------------------------
    async def poll_device(self, plug: PlugState, _is_retry: bool = False) -> None:
        """Read one plug. The caller must hold plug.lock."""
        if plug.device is None:
            return
        # While waiting on NTP, the slow/history refreshes run on every poll,
        # and the scheduler probes the plug at OFFLINE_RETRY_S instead of the
        # configured poll interval (see _effective_interval). Once the error
        # clears, the 12/60 tick schedule resumes automatically.
        waiting_for_ntp = self._waiting_for_ntp(plug)
        slow_due = (plug.tick > 0 and plug.tick % 12 == 0) or waiting_for_ntp
        history_due = (plug.tick > 0 and plug.tick % 60 == 0) or waiting_for_ntp

        if slow_due:
            await self.refresh_slow_data(plug)
        if history_due:
            await self.refresh_history_data(plug)

        now_local = datetime.now(plug.device_tz)
        if (
            plug.all_history_last_refresh is None
            or now_local - plug.all_history_last_refresh >= timedelta(hours=1)
        ):
            await self.refresh_all_history_total(plug)

        try:
            meter = (await plug.device.get_energy_meter_data()).to_dict()

            # Catch -1601 on usage so it doesn't mark the whole plug as OFFLINE
            try:
                usage = (await plug.device.get_energy_usage()).to_dict()
            except Exception as usage_err:
                if "-1601" in str(usage_err):
                    usage = {}  # Fall back to keeping previous values
                else:
                    raise

            watts = (meter.get("power_mw", 0) or 0) / 1000.0
            volts = (meter.get("voltage_mv", 0) or 0) / 1000.0
            amps = (meter.get("current_ma", 0) or 0) / 1000.0
            va = volts * amps
            pf = min(watts / va, 1.0) if va > 0 else 0.0
            since_restart_wh = (meter.get("energy_mwh", 0) or 0) / 1000.0

            today_wh = usage.get("today_energy", 0) or 0
            month_wh = usage.get("month_energy", 0) or 0
            today_min = usage.get("today_runtime", 0) or 0

            now_ts = datetime.now().timestamp()
            plug.history.append((now_ts, watts, volts))
            plug.stats["max_w"] = max(plug.stats["max_w"], watts)
            plug.stats["max_a"] = max(plug.stats["max_a"], amps)
            if volts > 0:
                plug.stats["min_v"] = min(plug.stats["min_v"], volts)
                plug.stats["max_v"] = max(plug.stats["max_v"], volts)

            plug.watts = watts
            plug.volts = volts
            plug.amps = amps
            plug.va = va
            plug.pf = pf
            plug.since_restart_wh = since_restart_wh
            plug.today_wh = float(today_wh)
            plug.month_wh = float(month_wh)
            plug.today_min = int(today_min)
            plug.last_updated = datetime.now()
            if plug.error:
                log.info("%s recovered after: %s", plug.ip, plug.error)
            plug.online = True
            plug.error = ""
        except Exception as err:
            err_str = str(err)
            if not _is_retry and (
                "SESSION_TIMEOUT" in err_str or "Unauthorized" in err_str
            ):
                log.info(
                    "%s session expired during poll, auto-reconnecting...", plug.ip
                )
                if self.client is not None:
                    try:
                        await self._reconnect_locked(self.client, plug)
                        return  # _reconnect_locked handles the successful poll
                    except Exception as re_err:
                        # Keep the existing device object and report the plug as
                        # offline. The next scheduled poll hits the expired
                        # session again and retries the reconnect by itself.
                        plug.online = False
                        plug.error = record_failure(
                            plug.ip, "auto-reconnect failed", plug.error, re_err
                        )
                else:
                    plug.online = False
                    plug.error = "Session expired. No client available."
            else:
                plug.online = False
                plug.error = record_failure(plug.ip, "poll failed", plug.error, err)

        plug.tick += 1

    async def refresh_slow_data(self, plug: PlugState) -> None:
        """Reload device info and usage. The caller must hold plug.lock."""
        try:
            plug.info = (await plug.device.get_device_info()).to_dict()
            plug.usage_info = (await plug.device.get_device_usage()).to_dict()
            plug.info_error = ""
        except Exception as err:
            if "-1601" in str(err):
                plug.info_error = "Waiting for NTP time sync..."
            else:
                plug.info_error = record_failure(
                    plug.ip, "device info refresh failed", plug.info_error, err
                )

        # Only touch the tabs when the visible name actually changed.
        label = self._plug_label(plug)
        if label != plug._last_label:
            plug._last_label = label
            self._sync_plug_tab_label(plug)

        if plug is self.selected_plug:
            self._update_device_details(plug)
            self._update_toggle_button(plug)

    async def _fetch_available_monthly_history(
        self, plug: PlugState, now_local: datetime
    ):
        """Fetch the monthly buckets in the device's retained 12-month window."""
        current_month = now_local.replace(
            day=1, hour=0, minute=0, second=0, microsecond=0
        )
        first_month = shift_months(current_month, -11)
        results = []
        for year in range(first_month.year, now_local.year + 1):
            year_start = datetime(year, 1, 1, tzinfo=plug.device_tz)
            results.append(
                await plug.device.get_energy_data(
                    EnergyDataInterval.Monthly,
                    year_start,
                    timezone=plug.device_tz,
                )
            )

        records = {}
        for result in results:
            for entry in result.entries:
                data = entry.to_dict()
                timestamp = datetime.fromisoformat(
                    data["start_date_time"].replace("Z", "+00:00")
                ).astimezone(plug.device_tz)
                if first_month <= timestamp <= now_local:
                    records[timestamp] = float(data.get("energy", 0) or 0)

        return first_month, records

    async def refresh_all_history_total(self, plug: PlugState) -> None:
        """Calculate the total from all monthly history currently retained by Tapo.

        The caller must hold plug.lock.
        """
        now_local = datetime.now(plug.device_tz)
        try:
            _, records = await self._fetch_available_monthly_history(plug, now_local)
            plug.all_history_wh = sum(records.values()) if records else None
            plug.all_history_error = ""
        except Exception as err:
            # Keep the most recent valid total and avoid hammering the API
            # if the monthly-history request is temporarily unavailable.
            plug.all_history_error = record_failure(
                plug.ip,
                "monthly history refresh failed",
                plug.all_history_error,
                err,
            )
        finally:
            plug.all_history_last_refresh = now_local

    async def refresh_history_data(self, plug: PlugState) -> None:
        """Fetch the selected Tapo energy-history resolution for one plug.

        The caller must hold plug.lock.
        """
        now_local = datetime.now(plug.device_tz)
        records = {}

        try:
            results = []
            if plug.history_mode == "day":
                if plug.hourly_hours > 0:
                    cutoff = now_local - timedelta(hours=plug.hourly_hours)
                    requested_start = cutoff.date()
                else:
                    cutoff = None
                    requested_start = now_local.date() - timedelta(days=7)

                start_dt = datetime.combine(
                    requested_start, time.min, tzinfo=plug.device_tz
                )
                end_dt = datetime.combine(
                    now_local.date(), time.min, tzinfo=plug.device_tz
                )
                result = await plug.device.get_energy_data(
                    EnergyDataInterval.Hourly,
                    start_dt,
                    end_dt,
                    timezone=plug.device_tz,
                )
                results = [result]
                minimum_time = cutoff

            elif plug.history_mode == "month":
                current_month = now_local.replace(
                    day=1, hour=0, minute=0, second=0, microsecond=0
                )
                minimum_time = shift_months(current_month, -2)
                if plug.history_days > 0:
                    # Count today as day 1, and start at midnight so the oldest
                    # bar is a full day.
                    today_start = now_local.replace(
                        hour=0, minute=0, second=0, microsecond=0
                    )
                    minimum_time = max(
                        minimum_time,
                        today_start - timedelta(days=plug.history_days - 1),
                    )

                daily = {}
                chunk_end = now_local
                while chunk_end > minimum_time:
                    chunk_start = max(chunk_end - timedelta(days=7), minimum_time)
                    chunk = await plug.device.get_energy_data(
                        EnergyDataInterval.Hourly,
                        chunk_start,
                        chunk_end,
                        timezone=plug.device_tz,
                    )
                    if not chunk.entries:
                        break
                    for entry in chunk.entries:
                        data = entry.to_dict()
                        ts = datetime.fromisoformat(
                            data["start_date_time"].replace("Z", "+00:00")
                        ).astimezone(plug.device_tz)
                        if ts < minimum_time or ts > now_local:
                            continue
                        day = ts.replace(hour=0, minute=0, second=0, microsecond=0)
                        daily[day] = daily.get(day, 0.0) + float(
                            data.get("energy", 0) or 0
                        )
                    if chunk_start <= minimum_time:
                        break
                    chunk_end = chunk_start

                records.update(daily)
                results = []
                minimum_time = None

            else:
                minimum_time, monthly_records = (
                    await self._fetch_available_monthly_history(plug, now_local)
                )
                plug.all_history_wh = (
                    sum(monthly_records.values()) if monthly_records else None
                )
                plug.all_history_last_refresh = now_local
                plug.all_history_error = ""
                records.update(monthly_records)

            if plug.history_mode != "year":
                for result in results:
                    for entry in result.entries:
                        data = entry.to_dict()
                        timestamp = datetime.fromisoformat(
                            data["start_date_time"].replace("Z", "+00:00")
                        ).astimezone(plug.device_tz)
                        energy_wh = float(data.get("energy", 0) or 0)
                        if timestamp <= now_local and (
                            minimum_time is None or timestamp >= minimum_time
                        ):
                            records[timestamp] = energy_wh

            plug.energy_history = sorted(records.items(), key=lambda item: item[0])
            plug.history_error = ""
        except Exception as err:
            if "-1601" in str(err):
                plug.history_error = "Waiting for NTP time sync..."
            else:
                plug.history_error = record_failure(
                    plug.ip,
                    f"{plug.history_mode} history refresh failed",
                    plug.history_error,
                    err,
                )

        if plug is self.selected_plug:
            self._update_history_display(plug)

    # ------------------------------------------------------
    # Polling Scheduler
    # ------------------------------------------------------
    def poll_due_devices(self) -> None:
        """Timer entry point: start a task for every plug that is due.

        Each plug gets its own task, so a slow or dead plug (up to
        POLL_TIMEOUT_S per attempt) never delays the others. Plugs that never
        connected at startup are handed to the reconnect path. Offline and
        NTP waiting plugs are rescheduled at OFFLINE_RETRY_S by
        _effective_interval. The `polling` flag keeps a plug from running two
        tasks at once.
        """
        now = asyncio.get_running_loop().time()
        for plug in self.plugs:
            if plug.polling:
                continue
            if plug.next_poll_at is None or now < plug.next_poll_at:
                continue
            if plug.device is None:
                if self.client is None:
                    continue
                plug.polling = True
                self.run_worker(self._reconnect_plug(self.client, plug))
            else:
                plug.polling = True
                self.run_worker(self._poll_and_refresh(plug))

    async def _poll_and_refresh(self, plug: PlugState) -> None:
        """Poll one plug, schedule its next poll, then refresh what it affects."""
        try:
            try:
                await self.poll_with_timeout(plug)
            except Exception as err:
                # poll_device already handles device errors; this only catches
                # something unexpected. Show it on the plug instead of crashing.
                plug.online = False
                plug.error = record_failure(plug.ip, "poll task failed", plug.error, err)

            # Keep a steady cadence, but skip missed slots instead of bursting.
            now = asyncio.get_running_loop().time()
            interval = self._effective_interval(plug)
            nxt = (plug.next_poll_at or now) + interval
            plug.next_poll_at = nxt if nxt > now else now + interval

            now_ts = datetime.now().timestamp()
            try:
                self._update_dashboard([self.plugs.index(plug)], now_ts)
                if plug is self.selected_plug:
                    self._update_detail_widgets(now_ts)
                self._update_status_badge()
            except NoMatches:
                pass  # the app quit while this poll was in flight
        finally:
            plug.polling = False

    async def poll_with_timeout(self, plug: PlugState) -> None:
        """Take the plug lock, then poll with a deadline.

        The deadline only starts once the lock is held, so waiting behind a toggle
        or a history fetch is never mistaken for a dead plug. A plug that does not
        answer in time is marked offline.
        """
        async with plug.lock:
            try:
                await asyncio.wait_for(self.poll_device(plug), timeout=POLL_TIMEOUT_S)
            except asyncio.TimeoutError:
                plug.online = False
                plug.error = record_failure(
                    plug.ip,
                    "poll failed",
                    plug.error,
                    TimeoutError(f"no reply after {POLL_TIMEOUT_S}s"),
                )
                # poll_device was cancelled before it counted this tick. Count it
                # here so a slow periodic refresh is not retried on every poll.
                plug.tick += 1

    def _poll_interval_for(self, plug: PlugState) -> int:
        """Use the active view's polling setting for the selected plug."""
        if self.current_view != "dashboard" and plug is self.selected_plug:
            return self.poll_intervals[plug.detail_poll_idx]
        return self.poll_intervals[plug.dashboard_poll_idx]

    def _clamp_poll_deadlines(self) -> None:
        """Pull deadlines in after a view change, but never push them out.

        Resetting every deadline to now plus the interval starved slow plugs
        whenever the view changed. Capping each deadline at now plus the
        current effective interval keeps the existing cadence, still lets a
        plug that was polling hourly refresh quickly once it is opened, and
        never pushes an offline plug's fast retry back out to a long interval.
        """
        now = asyncio.get_running_loop().time()
        for plug in self.plugs:
            if plug.next_poll_at is not None:
                plug.next_poll_at = min(
                    plug.next_poll_at, now + self._effective_interval(plug)
                )
    @staticmethod
    def _waiting_for_ntp(plug: PlugState) -> bool:
        return "NTP" in (plug.info_error or "") or "NTP" in (plug.history_error or "")

    def _effective_interval(self, plug: PlugState) -> int:
        """Retry quickly while offline or waiting on NTP; otherwise use the
        configured poll interval. NTP is transient and offline plugs have
        nothing to lose by probing faster."""
        if not plug.online or self._waiting_for_ntp(plug):
            return min(self._poll_interval_for(plug), OFFLINE_RETRY_S)
        return self._poll_interval_for(plug)



    # ------------------------------------------------------
    # Reconnect
    # ------------------------------------------------------
    async def retry_offline_plugs(self) -> None:
        """Manually retry every plug that is currently offline, once.

        The scheduler already retries offline plugs at OFFLINE_RETRY_S; this
        is a oneshot try that doesn't wait for the next scheduled attempt."""
        client = self.client
        targets = [p for p in self.plugs if not p.online]
        if client is None or not targets:
            return

        button = self._retry_button
        self._retrying = True
        button.disabled = True
        self.query_one("#status-badge", Static).update(
            f"Retrying {len(targets)} plug(s)..."
        )
        try:
            results = await asyncio.gather(
                *(self._reconnect_plug(client, p) for p in targets),
                return_exceptions=True,
            )
            for plug, result in zip(targets, results):
                if isinstance(result, BaseException) and not isinstance(
                    result, asyncio.CancelledError
                ):
                    log.warning(
                        "%s reconnect failed: %s",
                        plug.ip,
                        format_error(result),
                        exc_info=result if result.__traceback__ else None,
                    )
        finally:
            self._retrying = False
            self._update_dashboard()
            self._update_detail_widgets()
            self._update_status_badge()

    async def _reconnect_plug(self, client: ApiClient, plug: PlugState) -> None:
        """Reconnect one plug, record any error, and reschedule its next attempt.

        Safe to call from the scheduler and from the Reconnect button: the
        `polling` flag and the plug lock keep them from overlapping.
        """
        plug.polling = True
        try:
            try:
                async with plug.lock:
                    await asyncio.wait_for(
                        self._reconnect_locked(client, plug),
                        timeout=POLL_TIMEOUT_S * 6,
                    )
            except Exception as err:
                plug.online = False
                plug.error = record_failure(
                    plug.ip, "reconnect failed", plug.error, err
                )

            now = asyncio.get_running_loop().time()
            interval = self._effective_interval(plug)
            nxt = (plug.next_poll_at or now) + interval
            plug.next_poll_at = nxt if nxt > now else now + interval

            try:
                self._update_dashboard(
                    [self.plugs.index(plug)], datetime.now().timestamp()
                )
                if plug is self.selected_plug:
                    self._update_detail_widgets()
                self._update_status_badge()
            except NoMatches:
                pass
        finally:
            plug.polling = False

    async def _reconnect_locked(self, client: ApiClient, plug: PlugState) -> None:
        # Does NOT acquire the lock. Caller must hold it.
        device = await asyncio.wait_for(client.p110(plug.ip), timeout=POLL_TIMEOUT_S)
        tz_info = await asyncio.wait_for(device.get_timezone(), timeout=POLL_TIMEOUT_S)
        plug.device = device
        plug.device_tz = tz_info.timezone
        plug.error = ""
        await self.refresh_slow_data(plug)
        await self.refresh_all_history_total(plug)
        await self.refresh_history_data(plug)
        await self.poll_device(plug, _is_retry=True)

    # ------------------------------------------------------
    # UI Updates
    # ------------------------------------------------------
    def _graph_cache_key(
        self,
        plug: PlugState,
        width: int,
        range_sec: int,
        poll_interval: int,
        graph_style: Optional[str] = None,
    ) -> tuple:
        """Everything bucket_series / render_graph read that can change between
        ticks.  Identical key ⇒ identical markup, so the caller can skip the
        re-bucket entirely."""
        last_ts = plug.history[-1][0] if plug.history else 0.0
        return (
            last_ts,  # changes on every new sample → catches normal growth
            len(plug.history),  # catches action_reset_peaks (clear + immediate repoll)
            width,  # terminal resize (detail view) or width changes
            range_sec,  # plug.range_idx changes
            poll_interval,  # plug.dashboard_poll_idx / detail_poll_idx changes
            plug.graph_reverse,  # reverse toggle
            graph_style if graph_style is not None else plug.graph_style,
            self._palette_gen,  # theme change or custom-colors toggle
        )

    def _redraw_history(self) -> None:
        if self.current_view == "dashboard":
            return
        self._last_history_text = None
        self.selected_plug._detail_graph_cache = None
        self._update_detail_widgets()

    def _update_dashboard(self, changed_indices=None, now_ts=None) -> None:
        if now_ts is None:
            now_ts = datetime.now().timestamp()

        total_watts = sum(plug.watts for plug in self.plugs if plug.online)
        plugs_with_usage = [
            plug for plug in self.plugs if plug.last_updated is not None
        ]
        total_today_wh = sum(plug.today_wh for plug in plugs_with_usage)
        total_month_wh = sum(plug.month_wh for plug in plugs_with_usage)
        known_all_history = [
            plug.all_history_wh
            for plug in self.plugs
            if plug.all_history_wh is not None
        ]
        all_history_text = (
            f"{sum(known_all_history):.2f}Wh" if known_all_history else "Loading..."
        )
        today_cost = total_today_wh / 1000.0 * RATE_PER_KWH
        month_cost = total_month_wh / 1000.0 * RATE_PER_KWH
        all_cost_text = (
            f"${(sum(known_all_history) / 1000.0) * RATE_PER_KWH:.3f}"
            if known_all_history
            else "--"
        )

        # Usage totals include plugs with a successful reading; offline plugs retain their last successful values.
        L = C["label"]
        summary = (
            f"[bold]ALL PLUGS[/]   [{L}]Power[/] [bold {C['power']}]{total_watts:.2f}W[/]   "
            f"[{L}]Today[/] [{C['energy']}]{total_today_wh:.0f}Wh[/] [{C['cost']}](${today_cost:.3f})[/]   "
            f"[{L}]Month[/] [{C['energy']}]{total_month_wh:.0f}Wh[/] [{C['cost']}](${month_cost:.3f})[/]   "
            f"[{L}]All history[/] [{C['energy']}]{all_history_text}[/] [{C['cost']}]({all_cost_text})[/]"
        )
        self._summary_widget.update(summary)
        self._sync_dashboard_poll_control()

        retry_button = self._retry_button
        has_dead_plugs = any(not plug.online for plug in self.plugs)
        retry_button.disabled = (
            self._retrying or not has_dead_plugs or self.client is None
        )
        retry_button.variant = "warning" if has_dead_plugs else "default"

        changed_set = set(changed_indices) if changed_indices is not None else None

        for index, plug in enumerate(self.plugs):
            if changed_set is not None and index not in changed_set:
                continue

            row = self._dashboard_rows[index]
            row.name_btn.label = self._plug_label(plug)[:26]

            poll_value = self.poll_intervals[plug.dashboard_poll_idx]
            if row.poll_sel.value != poll_value:
                row.poll_sel.value = poll_value

            if plug.online:
                relay_on = bool(plug.info.get("device_on", True))
                row.status_btn.label = "ON" if relay_on else "OFF"
                row.status_btn.variant = "success" if relay_on else "error"
            else:
                row.status_btn.label = "OFFLINE"
                row.status_btn.variant = "error"
            row.status_btn.disabled = plug.device is None

            if plug.online:
                range_sec = self.range_options[plug.range_idx]
                _, avg_w, _, _, _ = calc_stats(plug.history, range_sec, now_ts)

                poll_interval = self.poll_intervals[plug.dashboard_poll_idx]
                graph_width = 15
                cache_key = self._graph_cache_key(
                    plug,
                    graph_width,
                    range_sec,
                    poll_interval,
                    graph_style=self.dashboard_graph_style,
                )
                cached = plug._dash_graph_cache
                if cached is not None and cached[0] == cache_key:
                    graph_value = None  # unchanged; leave the widget alone
                else:
                    samples = bucket_series(
                        plug.history,
                        graph_width * (2 if self.dashboard_graph_style == "braille" else 1),
                        range_sec,
                        poll_interval,
                        reverse=plug.graph_reverse,
                    )
                    if self.dashboard_graph_style == "braille":
                        graph_value = render_braille(samples, height=1)
                    else:
                        graph_value = render_graph(samples)
                    plug._dash_graph_cache = (cache_key, graph_value)

                values = {
                    "power": f"[bold {C['power']}]{plug.watts:.2f}W[/]",
                    "volt": f"[{C['volt']}]{plug.volts:.2f}V[/]",
                    "amp": f"[{C['amp']}]{plug.amps:.3f}A[/]",
                    "pf": f"[{C['pf']}]{plug.pf:.2f}[/]",
                    "today": f"[{C['energy']}]{plug.today_wh:.0f}Wh[/]",
                    "peak": f"[dim {C['power']}]{plug.stats['max_w']:.2f}W[/]",
                    "avg": f"[dim {C['power']}]{avg_w:.2f}W[/]",
                }
                row.history_err.update(
                    f"[yellow]History: {esc(plug.history_error)}[/]"
                    if plug.history_error
                    else ""
                )
                row.history_err.display = bool(plug.history_error)
            else:
                detail = plug.error or plug.info_error or "Waiting for first reading"
                values = {
                    "power": "--",
                    "volt": "--",
                    "amp": "--",
                    "pf": "--",
                    "today": "--",
                    "peak": "--",
                    "avg": "--",
                }
                # Offline: always push, so a stale sparkline is replaced by the error text.
                graph_value = f"[dim]{esc(detail[:16])}[/]"
                row.history_err.update("")
                row.history_err.display = False

            for field_name, value in values.items():
                getattr(row, field_name).update(value)
            if graph_value is not None:
                row.graph.update(graph_value)

        self._sync_terminal_title()

    def _telemetry_text(self, plug: PlugState) -> str:
        """Telemetry panel body. Includes the offline message when needed."""
        if not plug.online:
            message = plug.error or "Waiting for first reading..."
            return f"[bold red]No live reading:[/] {esc(message)}"

        cost_hr = (plug.watts / 1000.0) * RATE_PER_KWH
        today_cost = (plug.today_wh / 1000.0) * RATE_PER_KWH
        month_cost = (plug.month_wh / 1000.0) * RATE_PER_KWH
        run_cost = (plug.since_restart_wh / 1000.0) * RATE_PER_KWH
        all_history_cost = (
            (plug.all_history_wh / 1000.0) * RATE_PER_KWH
            if plug.all_history_wh is not None
            else None
        )
        all_history_text = (
            f"{plug.all_history_wh:.2f}Wh (${all_history_cost:.3f})"
            if plug.all_history_wh is not None
            else "Loading..."
        )
        L = C["label"]
        return (
            f"[{L}]Power[/] [bold {C['power']}]{plug.watts:6.2f}W[/]  "
            f"[{L}]Volt[/] [{C['volt']}]{plug.volts:6.2f}V[/]  "
            f"[{L}]Curr[/] [{C['amp']}]{plug.amps:5.3f}A[/]  "
            f"[{L}]VA[/] {plug.va:6.2f}  "
            f"[{L}]PF[/] [{C['pf']}]{plug.pf:4.2f}[/]  "
            f"[{L}]Rate[/] [{C['cost']}]${cost_hr:.3f}/h[/]\n"
            f"[{L}]Today[/] [{C['energy']}]{plug.today_wh:g}Wh[/] [{C['cost']}](${today_cost:.3f})[/] [{L}]{plug.today_min}m[/]  "
            f"[{L}]Month[/] [{C['energy']}]{plug.month_wh:g}Wh[/] [{C['cost']}](${month_cost:.3f})[/]  "
            f"[{L}]Run[/] [{C['energy']}]{plug.since_restart_wh:.2f}Wh[/] [{C['cost']}](${run_cost:.3f})[/]  "
            f"[{L}]All[/] [{C['energy']}]{all_history_text}[/]"
        )

    def _graph_text(self, plug: PlugState, now_ts: float, graph_width: int) -> Text:
        """Detail graph body. Returns a Rich Text already cropped to fit."""
        if not plug.online:
            return Text("No graph data available.")

        range_sec = self.range_options[plug.range_idx]
        count, avg_w, min_h, max_h, avg_v = calc_stats(plug.history, range_sec, now_ts)
        poll_interval = self.poll_intervals[plug.detail_poll_idx]
        cache_key = self._graph_cache_key(plug, graph_width, range_sec, poll_interval)
        cached = plug._detail_graph_cache
        if cached is not None and cached[0] == cache_key:
            spark = cached[1]
        else:
            if plug.graph_style == "braille":
                samples = bucket_series(
                    plug.history,
                    graph_width * 2,
                    range_sec,
                    poll_interval,
                    reverse=plug.graph_reverse,
                )
                spark = render_braille(samples, height=DEFAULT_GRAPH_HEIGHT_BRAILLE)
            else:
                samples = bucket_series(
                    plug.history,
                    graph_width,
                    range_sec,
                    poll_interval,
                    reverse=plug.graph_reverse,
                )
                spark = render_graph(samples, height=DEFAULT_GRAPH_HEIGHT_BLOCKS)
            plug._detail_graph_cache = (cache_key, spark)

        L = C["label"]
        min_v_disp = plug.stats["min_v"] if plug.stats["min_v"] != float("inf") else 0.0
        text = Text.from_markup(
            f"{spark}\n"
            f"[{L}]Range {self._range_label(range_sec)}, {count}pts[/]  "
            f"[{C['power']}]{min_h:.1f}–{max_h:.1f}W[/]  "
            f"[{L}]Peak[/] [{C['power']}]{plug.stats['max_w']:.1f}W[/] [{C['amp']}]{plug.stats['max_a']:.3f}A[/]  "
            f"[{L}]V[/] [{C['volt']}]{min_v_disp:.1f}–{plug.stats['max_v']:.1f}V[/]  "
            f"[{L}]Avg[/] [{C['power']}]{avg_w:.1f}W[/] [{C['volt']}]{avg_v:.1f}V[/]"
        )
        text.no_wrap = True
        text.overflow = "crop"
        return text

    def _update_detail_widgets(self, now_ts=None) -> None:
        if self.current_view == "dashboard":
            return
        if now_ts is None:
            now_ts = datetime.now().timestamp()

        self._sync_terminal_title()
        plug = self.selected_plug
        self._update_toggle_button(plug)
        self._update_device_details(plug)
        self._update_status_badge()

        graph_box = self._graph_box
        graph_width = graph_box.content_size.width or max(20, self.size.width - 8)

        self._telemetry_grid.update(self._telemetry_text(plug))
        graph_box.update(self._graph_text(plug, now_ts, graph_width))
        self._update_history_display(plug)

    def _update_history_display(self, plug: PlugState) -> None:
        if plug.history_mode == "day":
            heading = (
                f"[bold]Hourly energy — Day view, last {plug.hourly_hours}h[/]"
                if plug.hourly_hours > 0
                else "[bold]Hourly energy — Day view, all returned history[/]"
            )
            label_format = "%m-%d %H:%M"
        elif plug.history_mode == "month":
            heading = (
                f"[bold]Daily energy — Month view, last {plug.history_days} days[/]"
                if plug.history_days > 0
                else "[bold]Daily energy — Month view, last 3 calendar months[/]"
            )
            label_format = "%m-%d"
        else:
            heading = "[bold]Monthly energy — Year view, last 12 calendar months[/]"
            label_format = "%b %Y"

        total_wh = sum(wh for _, wh in plug.energy_history)
        total_cost = (total_wh / 1000.0) * RATE_PER_KWH

        box = self.query_one("#hourly-box", Static)
        scroll = self.query_one("#history-scroll", VerticalScroll)
        avail = scroll.scrollable_content_region.width or max(20, self.size.width - 4)
        ts_w = len(f"{datetime(2000, 1, 1):{label_format}}")

        lines = [
            heading,
            f"[{C['label']}]Total[/] [{C['energy']}]{total_wh:.0f}Wh[/] [{C['cost']}](${total_cost:.3f})[/]",
        ]

        if plug.history_error:
            lines.append(f"[bold red]History error: {esc(plug.history_error)}[/]")

        if plug.energy_history:
            rows = [
                (ts, wh, (wh / 1000.0) * RATE_PER_KWH)
                for ts, wh in reversed(plug.energy_history)
            ]
            max_wh = max((wh for _, wh, _ in rows), default=0) or 1
            wh_w = max(len(f"{wh:.0f}") for _, wh, _ in rows)
            cost_w = max(len(f"${cost:.3f}") for _, _, cost in rows)
            value_w = wh_w + 2 + 1 + cost_w + 2  # digits + "Wh" + space + "(...)"

            if plug.history_values_left:
                bar_max_width = max(3, avail - ts_w - 1)
            else:
                # timestamp, space, bar, 2 spaces, values, then the scrollbar
                bar_max_width = max(3, avail - ts_w - 1 - 2 - value_w)

            for timestamp, wh, cost in rows:
                bar_len = int((wh / max_wh) * bar_max_width) if wh > 0 else 0
                if wh > 0 and bar_len == 0:
                    bar_len = 1

                bar = DEFAULT_HISTORY_BAR_CHAR * bar_len
                padding = " " * (bar_max_width - bar_len)

                ratio = wh / max_wh
                color_idx = min(len(GRAPH_COLORS) - 1, int(ratio * len(GRAPH_COLORS)))
                bar_color = GRAPH_COLORS[color_idx]

                timestamp_text = f"[{C['label']}]{timestamp:{label_format}}[/]"
                bar_text = f"[{bar_color}]{bar}{padding}[/]"
                value_text = (
                    f"[{C['energy']}]{wh:{wh_w}.0f}Wh[/] "
                    f"[{C['cost']}]({'$' + format(cost, '.3f'):>{cost_w}})[/]"
                )

                if plug.history_values_left:
                    lines.append(f"{timestamp_text} {bar_text}")
                    lines.append(value_text)
                else:
                    lines.append(f"{timestamp_text} {bar_text}  {value_text}")
        else:
            lines.append("[dim]No energy history returned for this period.[/]")

        text = "\n".join(lines)
        if self._last_history_text != text:
            self._last_history_text = text
            rich_text = Text.from_markup(text)
            rich_text.no_wrap = True
            rich_text.overflow = "crop"
            box.update(rich_text)

    def _update_status_badge(self) -> None:
        try:
            badge = self.query_one("#status-badge", Static)
        except Exception:
            return  # UI not ready yet, or shutting down

        if self.current_view == "dashboard":
            online_count = sum(1 for plug in self.plugs if plug.online)
            badge.update(
                f"{online_count}/{len(self.plugs)} online | {datetime.now():%H:%M:%S}"
            )
            return

        plug = self.selected_plug
        label = esc(self._plug_label(plug))
        if plug.error:
            text = f"{label} | {plug.ip} | Err: {esc(plug.error)}"
        elif plug.info_error:
            text = f"{label} | {plug.ip} | Info: {esc(plug.info_error)}"
        else:
            text = (
                f"{label} | {plug.ip} | "
                f"{plug.info.get('rssi', '--')}dBm | {datetime.now():%H:%M:%S} | "
                f"Up: {format_duration(plug.info.get('on_time', 0))}"
            )
        badge.update(text)

    def _update_toggle_button(self, plug: PlugState) -> None:
        button = self.query_one("#btn-toggle", DoubleClickButton)
        device_on = plug.info.get("device_on")
        if device_on is None:
            is_on = None
        elif isinstance(device_on, str):
            value = device_on.strip().lower()
            if value in {"true", "1", "on"}:
                is_on = True
            elif value in {"false", "0", "off"}:
                is_on = False
            else:
                is_on = None
        else:
            is_on = bool(device_on)

        if is_on is True:
            text, variant = "Plug: ON", "success"
        elif is_on is False:
            text, variant = "Plug: OFF", "error"
        else:
            text, variant = "Plug: --", "default"

        # 9 cells = width 11 minus 1 cell of line-pad on each side, so the
        # focus highlight covers the whole button.
        button.label = f"{text:^9}"
        button.variant = variant
        button.disabled = plug.device is None

    def _update_device_details(self, plug: PlugState) -> None:
        if plug.device is None:
            details = [
                f"[bold cyan]Device:[/]   {esc(plug.name)}",
                f"[bold cyan]Network:[/]  IP: {esc(plug.ip)}",
                f"[bold red]Connection error:[/] {esc(plug.error or 'Unable to connect')}",
            ]
        else:
            dev_usage = plug.usage_info
            info = plug.info
            details = [
                f"[bold cyan]Device:[/]   {esc(info.get('nickname') or plug.name)} ({esc(info.get('model'))} HW {esc(info.get('hw_ver'))}) | FW: {esc(info.get('fw_ver'))}",
                f"[bold cyan]Network:[/]  {esc(info.get('ssid'))} ({esc(info.get('rssi'))} dBm) | IP: {esc(plug.ip)} | MAC: {esc(info.get('mac'))}",
                f"[bold cyan]Uptime:[/]   {format_duration(info.get('on_time', 0))} | Prot: OC:{esc(info.get('overcurrent_status'))} OT:{esc(info.get('overheat_status') or 'normal')} PP:{esc(info.get('power_protection_status'))}",
                f"[bold cyan]7d / 30d:[/] {dev_usage.get('power_usage', {}).get('past7', 0)} Wh / {dev_usage.get('power_usage', {}).get('past30', 0)} Wh ({dev_usage.get('time_usage', {}).get('past7', 0)}m / {dev_usage.get('time_usage', {}).get('past30', 0)}m)",
            ]
            if plug.info_error:
                details.append(f"[bold red]Info error:[/] {esc(plug.info_error)}")
        self.query_one("#device-details", Static).update("\n".join(details))

    # ------------------------------------------------------
    # UI Sync (nav, controls, title, views)
    # ------------------------------------------------------
    def _sync_terminal_title(self) -> None:
        if self.current_view == "dashboard":
            watts = sum(plug.watts for plug in self.plugs if plug.online)
            title = f"tapo-term | {watts:.1f}W"
        else:
            plug = self.selected_plug
            power = f"{plug.watts:.1f}W" if plug.online else "--"
            title = f"{self._plug_label(plug)} | {power}"

        # Only touch the terminal when the title actually changed: Textual's
        # writer thread shares this stream, so fewer direct writes means fewer
        # chances of interleaving with its output.
        if title == self._last_title:
            return
        self._last_title = title
        self.title = title

        stream = sys.__stdout__
        if stream is None:
            return
        try:
            if stream.isatty():
                stream.write(f"\x1b]0;{title}\x07")
                stream.flush()
        except (OSError, ValueError):
            pass

    def _sync_plug_tab_label(self, plug: PlugState) -> None:
        index = next(i for i, candidate in enumerate(self.plugs) if candidate is plug)
        label = self._plug_label(plug)

        try:
            self.query_one(f"#btn-plug-{index}", Button).label = label
        except Exception:
            pass

        self._dashboard_rows[index].name_btn.label = label[:26]

        # Just re-run the layout check immediately (no async needed)
        self._update_nav_layout()

    def _sync_navigation(self) -> None:
        on_dashboard = self.current_view == "dashboard"
        self.query_one("#btn-all-plugs", Button).variant = (
            "primary" if on_dashboard else "default"
        )
        self.query_one("#detail-toolbar").display = not on_dashboard

        # Safely update variants for whatever buttons currently exist
        for index, _plug in enumerate(self.plugs):
            try:
                btn = self.query_one(f"#btn-plug-{index}", Button)
                btn.variant = (
                    "primary"
                    if not on_dashboard and index == self.selected_plug_idx
                    else "default"
                )
            except Exception:
                pass  # This button is currently hidden in the dropdown


    @staticmethod
    def _cells(scalar: Any) -> Optional[int]:
        """A CSS scalar as whole terminal cells, or None when unset."""
        return int(scalar.value) if scalar is not None else None

    def _button_width(self, widget: Widget, label: str) -> int:
        """Width a button-like widget takes, derived from its CSS."""
        s = widget.styles
        width = cell_len(label) + s.padding.width
        min_w = self._cells(s.min_width)
        max_w = self._cells(s.max_width)
        if min_w is not None:
            width = max(width, min_w)
        if max_w is not None:
            width = min(width, max_w)
        return width + s.margin.width

    def _nav_chrome_width(self) -> int:
        """Space in the nav bar that is not plug tabs or the More dropdown."""
        all_btn = self.query_one("#btn-all-plugs", Button)
        badge = self.query_one("#status-badge", Static)
        badge_w = (self._cells(badge.styles.min_width) or 0) + badge.styles.margin.width
        return self._button_width(all_btn, "All Plugs") + badge_w

    def _fit_tabs(self, available_width: int) -> int:
        """Count how many plug tabs fit in `available_width`."""
        if not self.plugs:
            return 0
        style_source = self.query_one("#btn-plug-0", Button)
        tabs = 0
        used = 0
        for plug in self.plugs:
            btn_width = self._button_width(style_source, self._plug_label(plug))
            if used + btn_width > available_width:
                break
            used += btn_width
            tabs += 1
        return tabs

    def _update_nav_layout(self) -> None:
        """Show as many plug tabs as fit and move the rest into the More dropdown.

        The width always comes from the nav bar's own content size, so the bar's
        padding is never counted twice and every caller gets the same answer.
        """
        if not self.is_mounted:
            return

        try:
            dropdown = self.query_one("#select-plug-overflow", Select)
            nav = self.query_one("#main-nav")
            available_width = (
                nav.size.width or max(0, self.size.width - nav.gutter.width)
            ) - self._nav_chrome_width()
        except Exception:
            return

        more_width = DEFAULT_MORE_BUTTON_WIDTH + dropdown.styles.margin.width

        # Try without More first; reserve its width only if tabs overflow.
        tabs_to_show = self._fit_tabs(available_width)
        needs_more = tabs_to_show < len(self.plugs)
        if needs_more:
            tabs_to_show = self._fit_tabs(available_width - more_width)

        for i in range(len(self.plugs)):
            try:
                self.query_one(f"#btn-plug-{i}", Button).display = i < tabs_to_show
            except Exception:
                pass

        if needs_more:
            remaining = [
                (self._plug_label(p), i)
                for i, p in enumerate(self.plugs)
                if i >= tabs_to_show
            ]
            # set_options resets the selection, so only call it on a real change.
            if remaining != self._overflow_options:
                self._overflow_options = remaining
                dropdown.set_options(remaining)
            dropdown.display = True
            dropdown.remove_class("hidden-dropdown")
        else:
            dropdown.display = False
            dropdown.add_class("hidden-dropdown")


    def _sync_history_only(self) -> None:
        show_live_boxes = not self.history_only
        self._telemetry_grid.display = show_live_boxes
        self._graph_box.display = show_live_boxes

    def _sync_history_controls(self) -> None:
        plug = self.selected_plug
        for mode in ("day", "month", "year"):
            button = self.query_one(f"#btn-history-{mode}", Button)
            button.variant = "primary" if plug.history_mode == mode else "default"

        month_view = plug.history_mode == "month"
        hours_enabled = plug.history_mode in ("day", "month")
        self.query_one("#history-hours", Input).value = str(
            plug.history_days if month_view else plug.hourly_hours
        )
        self.query_one("#history-hours", Input).disabled = not hours_enabled
        self.query_one("#btn-hours", Button).disabled = not hours_enabled
        self.query_one("#history-hours-label", Static).update(
            "Days:" if month_view else "Hours:"
        )

        

        self.query_one("#select-poll", Select).value = self.poll_intervals[
            plug.detail_poll_idx
        ]
        self.query_one("#select-range", Select).value = self.range_options[
            plug.range_idx
        ]
        self._sync_dashboard_poll_control()

    def _sync_dashboard_poll_control(self) -> None:
        select = self._poll_all_select
        configured = {plug.dashboard_poll_idx for plug in self.plugs}
        value = (
            self.poll_intervals[next(iter(configured))]
            if len(configured) == 1
            else "mixed"
        )
        if select.value != value:
            select.value = value

    def _show_view(self, view: str) -> None:
        self.current_view = view
        self._clamp_poll_deadlines()
        show_dashboard = view == "dashboard"
        self.query_one("#dashboard-view").display = show_dashboard
        self.query_one("#live-view").display = view == "live"
        self.query_one("#info-view").display = view == "info"
        self._sync_history_only()
        self._sync_navigation()
        if not show_dashboard:
            self._sync_history_controls()
            self._update_detail_widgets()
        else:
            self._update_dashboard()
            self._update_status_badge()

        if view == "live":
            self.query_one("#btn-view-live", Button).variant = "primary"
            self.query_one("#btn-view-info", Button).variant = "default"
        elif view == "info":
            self.query_one("#btn-view-live", Button).variant = "default"
            self.query_one("#btn-view-info", Button).variant = "primary"

        # check_action depends on the current view, so the footer must evaluate it again.
        self.refresh_bindings()

    # ------------------------------------------------------
    # Event Handlers
    # ------------------------------------------------------
    async def on_button_pressed(self, event: Button.Pressed) -> None:
        button_id = event.button.id or ""

        handler_name = self._BUTTON_EXACT.get(button_id)
        if handler_name is not None:
            await getattr(self, handler_name)(event)
        else:
            for prefix, name in self._BUTTON_PREFIX:
                if button_id.startswith(prefix):
                    try:
                        index = int(button_id.removeprefix(prefix))
                    except ValueError:
                        return
                    await getattr(self, name)(index, event)
                    break
            else:
                return  # unknown id

        self.set_focus(None)

    async def _btn_all_plugs(self, event: Button.Pressed) -> None:
        self._show_view("dashboard")

    async def _btn_retry(self, event: Button.Pressed) -> None:
        await self.retry_offline_plugs()

    async def _btn_toggle(self, event: Button.Pressed) -> None:
        await self.action_toggle_relay()

    async def _btn_hours(self, event: Button.Pressed) -> None:
        await self.apply_hourly_hours()

    async def _btn_history_values(self, event: Button.Pressed) -> None:
        plug = self.selected_plug
        plug.history_values_left = not plug.history_values_left
        event.button.label = "Wh/$:L" if plug.history_values_left else "Wh/$:R"
        self._update_history_display(plug)

    async def _btn_view_live(self, event: Button.Pressed) -> None:
        self._show_view("live")

    async def _btn_view_info(self, event: Button.Pressed) -> None:
        self._show_view("info")

    async def _btn_rename(self, event: Button.Pressed) -> None:
        await self.rename_selected_plug()

    async def _btn_history_mode(self, event: Button.Pressed) -> None:
        mode = (event.button.id or "").removeprefix("btn-history-")
        await self.action_select_history_mode(mode)

    async def _btn_reset(self, event: Button.Pressed) -> None:
        await self.action_reset_peaks()

    async def _btn_quit(self, event: Button.Pressed) -> None:
        self.exit()

    async def _btn_dashboard_plug(self, index: int, event: Button.Pressed) -> None:
        if 0 <= index < len(self.plugs):
            self.selected_plug_idx = index
            self._show_view("live")

    async def _btn_dashboard_status(self, index: int, event: Button.Pressed) -> None:
        if 0 <= index < len(self.plugs):
            await self.action_toggle_relay_for(self.plugs[index])

    async def _btn_plug_tab(self, index: int, event: Button.Pressed) -> None:
        if 0 <= index < len(self.plugs):
            self.selected_plug_idx = index
            self._show_view("live")

    def on_select_changed(self, event: Select.Changed) -> None:
        plug = self.selected_plug
        if event.select.id == "select-plug-overflow":
            if isinstance(event.value, int):
                self.selected_plug_idx = event.value
                self._show_view("live")
                # Reset the dropdown to show "More" again
                event.select.clear()
                event.select.prompt = "More"
            return
        if event.select.id == "select-poll-all":
            if (
                not isinstance(event.value, int)
                or event.value not in self.poll_intervals
            ):
                return
            now = asyncio.get_running_loop().time()
            new_idx = self.poll_intervals.index(event.value)
            for configured_plug in self.plugs:
                configured_plug.dashboard_poll_idx = new_idx
                configured_plug.next_poll_at = now + self._poll_interval_for(
                    configured_plug
                )
            self._sync_dashboard_poll_control()
            self._update_dashboard()
        elif event.select.id and event.select.id.startswith("select-poll-plug-"):
            if (
                not isinstance(event.value, int)
                or event.value not in self.poll_intervals
            ):
                return
            try:
                index = int(event.select.id.removeprefix("select-poll-plug-"))
            except ValueError:
                return
            if not 0 <= index < len(self.plugs):
                return
            configured_plug = self.plugs[index]
            new_idx = self.poll_intervals.index(event.value)
            if new_idx == configured_plug.dashboard_poll_idx:
                return
            configured_plug.dashboard_poll_idx = new_idx
            configured_plug.next_poll_at = (
                asyncio.get_running_loop().time()
                + self._poll_interval_for(configured_plug)
            )
            self._sync_dashboard_poll_control()
            self._update_dashboard()
        elif event.select.id == "select-poll":
            if (
                not isinstance(event.value, int)
                or event.value not in self.poll_intervals
            ):
                return
            new_idx = self.poll_intervals.index(event.value)
            if new_idx == plug.detail_poll_idx:
                return
            plug.detail_poll_idx = new_idx
            plug.next_poll_at = (
                asyncio.get_running_loop().time() + self._poll_interval_for(plug)
            )
        elif event.select.id == "select-range":
            if (
                not isinstance(event.value, int)
                or event.value not in self.range_options
            ):
                return
            new_idx = self.range_options.index(event.value)
            if new_idx == plug.range_idx:
                return
            plug.range_idx = new_idx
            self._update_detail_widgets()

    async def on_input_submitted(self, event: Input.Submitted) -> None:
        if (
            event.input.id == "history-hours"
            and self.selected_plug.history_mode in ("day", "month")
        ):
            await self.apply_hourly_hours()
        elif event.input.id == "rename-input":
            await self.rename_selected_plug()

    async def rename_selected_plug(self) -> None:
        plug = self.selected_plug
        name_input = self.query_one("#rename-input", Input)
        nickname = name_input.value.strip()

        if plug.device is None:
            self.query_one("#rename-status", Static).update(
                "[bold red]This plug is not connected.[/]"
            )
            return
        if not nickname:
            self.query_one("#rename-status", Static).update(
                "[bold red]Device name cannot be empty.[/]"
            )
            return
        if len(nickname.encode("utf-8")) > 128:
            self.query_one("#rename-status", Static).update(
                "[bold red]Device name cannot exceed 128 UTF-8 bytes.[/]"
            )
            return

        button = self.query_one("#btn-rename", Button)
        button.disabled = True
        self.query_one("#rename-status", Static).update(
            f"Renaming {esc(self._plug_label(plug))}..."
        )
        try:
            async with plug.lock:
                await plug.device.set_nickname(nickname)
            plug.info["nickname"] = nickname
            self._sync_plug_tab_label(plug)
            self._update_device_details(plug)
            self._update_status_badge()
            self._update_dashboard()

            # Force the tab button to recalculate its width
            try:
                index = next(
                    i for i, candidate in enumerate(self.plugs) if candidate is plug
                )
                self.query_one(f"#btn-plug-{index}").refresh(layout=True)
            except Exception:
                pass
            name_input.value = ""
            self.query_one("#rename-status", Static).update(
                f"[bold green]Successfully renamed device to '{esc(nickname)}'.[/]"
            )
        except Exception as err:
            message = record_failure(plug.ip, "rename failed", "", err)
            self.query_one("#rename-status", Static).update(
                f"[bold red]Rename failed: {esc(message)}[/]"
            )
        finally:
            button.disabled = False

    async def apply_hourly_hours(self) -> None:
        plug = self.selected_plug
        month_view = plug.history_mode == "month"
        max_value = 93 if month_view else 168  # 93 days = the 3 calendar month window
        raw_value = self.query_one("#history-hours", Input).value.strip()
        try:
            value = int(raw_value)
            if value < 0 or value > max_value:
                raise ValueError
        except ValueError:
            self.query_one("#status-badge", Static).update(
                f"[bold red]Enter 0 (all returned history) or a whole number from 1 to {max_value}.[/]"
            )
            return

        if month_view:
            plug.history_days = value
        else:
            plug.hourly_hours = value
        self.query_one("#btn-hours", Button).label = "…"
        async with plug.lock:
            await self.refresh_history_data(plug)
        self.query_one("#btn-hours", Button).label = "✓"
        self.set_focus(None)

    # ------------------------------------------------------
    # Actions (key bindings and button commands)
    # ------------------------------------------------------
    def action_toggle_footer(self) -> None:
        footer = self.query_one(Footer)
        footer.display = not footer.display

    def action_toggle_history_mode(self) -> None:
        if self.current_view != "live":
            return
        self.history_only = not self.history_only
        self._sync_history_only()

    def _select_plug_tab(self, index: int) -> None:
        if 0 <= index < len(self.plugs):
            self.selected_plug_idx = index
            self._show_view("live")

    def action_previous_tab(self) -> None:
        if not self.plugs:
            return
        if self.current_view == "dashboard":
            self._select_plug_tab(len(self.plugs) - 1)
        elif self.selected_plug_idx == 0:
            self._show_view("dashboard")
        else:
            self._select_plug_tab(self.selected_plug_idx - 1)

    def action_next_tab(self) -> None:
        if not self.plugs:
            return
        if self.current_view == "dashboard":
            self._select_plug_tab(0)
        elif self.selected_plug_idx >= len(self.plugs) - 1:
            self._show_view("dashboard")
        else:
            self._select_plug_tab(self.selected_plug_idx + 1)

    def action_show_all_plugs(self) -> None:
        self._show_view("dashboard")

    def action_select_plug_1(self) -> None:
        self._select_plug_tab(0)

    def action_select_plug_2(self) -> None:
        self._select_plug_tab(1)

    def action_select_plug_3(self) -> None:
        self._select_plug_tab(2)

    def action_select_plug_4(self) -> None:
        self._select_plug_tab(3)

    def action_select_plug_5(self) -> None:
        self._select_plug_tab(4)

    def action_select_plug_6(self) -> None:
        self._select_plug_tab(5)

    def action_select_plug_7(self) -> None:
        self._select_plug_tab(6)

    def action_select_plug_8(self) -> None:
        self._select_plug_tab(7)

    def action_select_plug_9(self) -> None:
        self._select_plug_tab(8)

    def action_select_plug_10(self) -> None:
        self._select_plug_tab(9)

    async def action_toggle_relay(self) -> None:
        await self.action_toggle_relay_for(self.selected_plug)

    async def action_toggle_relay_for(self, plug: PlugState) -> None:
        if plug.device is None:
            return
        # Hold the lock for the whole sequence so the timer cannot poll this
        # plug between reading its state and switching it.
        async with plug.lock:
            try:
                info = (await plug.device.get_device_info()).to_dict()
                plug.info = info
                device_on = info.get("device_on")
                if device_on is None:
                    raise RuntimeError(
                        "Device info did not include device_on; relay was not toggled."
                    )

                if bool(device_on):
                    await plug.device.off()
                    plug.info["device_on"] = False
                else:
                    await plug.device.on()
                    plug.info["device_on"] = True

                # Update the visible state immediately, then confirm it from the plug.
                self._update_toggle_button(plug)
                await self.refresh_slow_data(plug)
                self._update_toggle_button(plug)
                await self.poll_device(plug)
            except Exception as err:
                plug.error = record_failure(
                    plug.ip, "relay toggle failed", plug.error, err
                )
        self._update_detail_widgets()
        self._update_dashboard()

    async def action_cycle_poll(self) -> None:
        plug = self.selected_plug
        plug.detail_poll_idx = (plug.detail_poll_idx + 1) % len(self.poll_intervals)
        new_sec = self.poll_intervals[plug.detail_poll_idx]
        plug.next_poll_at = asyncio.get_running_loop().time() + self._poll_interval_for(
            plug
        )
        self.query_one("#select-poll", Select).value = new_sec

    async def action_cycle_range(self) -> None:
        plug = self.selected_plug
        plug.range_idx = (plug.range_idx + 1) % len(self.range_options)
        self.query_one("#select-range", Select).value = self.range_options[
            plug.range_idx
        ]
        self._update_detail_widgets()

    def action_toggle_graph_direction(self) -> None:
        # On the dashboard every plug's graph is visible, so flip them all
        # together. On a plug view, flip only that plug.
        targets = (
            self.plugs if self.current_view == "dashboard" else [self.selected_plug]
        )
        if not targets:
            return
        new_value = not targets[0].graph_reverse
        for plug in targets:
            plug.graph_reverse = new_value
        self._update_detail_widgets()
        self._update_dashboard()

    def action_toggle_graph_style(self) -> None:
        if self.current_view == "dashboard":
            self.dashboard_graph_style = (
                "braille"
                if self.dashboard_graph_style == "blocks"
                else "blocks"
            )
            self._update_dashboard()
            return

        plug = self.selected_plug
        plug.graph_style = "braille" if plug.graph_style == "blocks" else "blocks"
        plug._detail_graph_cache = None
        self._update_detail_widgets()

    async def action_select_history_mode(self, mode: str) -> None:
        if mode not in {"day", "month", "year"}:
            return
        plug = self.selected_plug
        plug.history_mode = mode
        self._sync_history_controls()
        self.query_one("#status-badge", Static).update(
            f"Loading {mode} energy history..."
        )
        try:
            async with plug.lock:
                await self.refresh_history_data(plug)
        finally:
            self._update_status_badge()

    async def action_reset_peaks(self) -> None:
        # On the dashboard there is no single visible target, so clear every
        # plug. On a plug view, clear only that plug.
        targets = (
            self.plugs if self.current_view == "dashboard" else [self.selected_plug]
        )
        results = await asyncio.gather(
            *(self._reset_plug_peaks(plug) for plug in targets),
            return_exceptions=True,
        )
        for plug, result in zip(targets, results):
            if isinstance(result, BaseException) and not isinstance(
                result, asyncio.CancelledError
            ):
                log.warning(
                    "%s reset peaks failed: %s",
                    plug.ip,
                    format_error(result),
                    exc_info=result if result.__traceback__ else None,
                )
        self._update_detail_widgets()
        self._update_dashboard()

    async def _reset_plug_peaks(self, plug: PlugState) -> None:
        # Clear inside the lock so a poll already in flight cannot append a
        # sample after the history was wiped.
        async with plug.lock:
            plug.stats = {
                "max_w": 0.0,
                "max_a": 0.0,
                "min_v": float("inf"),
                "max_v": 0.0,
            }
            plug.history.clear()
            await self.poll_device(plug)


# ==========================================================
# Entry Point
# ==========================================================
def create_configured_app_class(config: dict[str, Any]) -> type:
    """Create the Textual app class with configured keys and footer visibility."""
    binding_settings = config["bindings"]

    tab_nav = Binding.Group(compact=True)
    tab_nav_actions = {"previous_tab", "next_tab"}
    key_display = {"previous_tab": "←", "next_tab": "→"}

    configured_bindings = []
    for action, entry in binding_settings.items():
        if not isinstance(entry, dict):
            raise SystemExit(
                f"Invalid [bindings].{action}: expected "
                f'{{ key = "...", show = true|false, label = "..." }}.'
            )

        key = entry.get("key", "")
        if not isinstance(key, str):
            raise SystemExit(f"Invalid [bindings].{action}.key: expected a string.")
        if not key:
            continue  # disabled — do not register a Binding at all

        show = entry.get("show", True)
        if not isinstance(show, bool):
            raise SystemExit(f"Invalid [bindings].{action}.show: expected true or false.")

        label = str(entry.get("label", action))

        configured_bindings.append(
            Binding(
                key=key,
                action=action,
                description=label,
                show=show,
                key_display=key_display.get(action),
                group=tab_nav if action in tab_nav_actions else None,
                priority=action in tab_nav_actions,
            )
        )

    class ConfiguredTapoTerm(TapoTerm):
        TITLE = TapoTerm.__name__
        BINDINGS = configured_bindings

    return ConfiguredTapoTerm


async def connect_plug(client: ApiClient, index: int, config: dict[str, Any]) -> PlugState:
    """Connect to one plug. Never raises: a failure becomes an offline PlugState."""
    name = str(config.get("name") or f"Plug {index}")
    ip = str(config["ip"])
    try:
        device = await asyncio.wait_for(client.p110(ip), timeout=POLL_TIMEOUT_S)
        tz_info = await asyncio.wait_for(device.get_timezone(), timeout=POLL_TIMEOUT_S)
        return PlugState(name=name, ip=ip, device=device, device_tz=tz_info.timezone)
    except Exception as err:
        message = format_error(err)
        log.warning(
            "could not connect to %s (%s): %s", name, ip, message, exc_info=True
        )
        print(f"Could not connect to {name} ({ip}): {message}", flush=True)
        return PlugState(name=name, ip=ip, error=message)


async def start(app_class: type = TapoTerm) -> None:
    if not PLUGS:
        raise SystemExit(
            "No plugs are configured. Add at least one entry to `plugs` in config.toml."
        )

    setup_logging()
    log.info("starting with %d plug(s)", len(PLUGS))

    email = os.getenv("TAPO_USERNAME") or input("login: ")
    password = os.getenv("TAPO_PASSWORD") or getpass.getpass("password: ")
    client = ApiClient(email, password)

    print(f"Connecting to {len(PLUGS)} plug(s)...", flush=True)
    plugs = list(
        await asyncio.gather(
            *(
                connect_plug(client, index, config)
                for index, config in enumerate(PLUGS, start=1)
            )
        )
    )

    app = app_class(plugs)
    app.client = client
    try:
        await app.run_async()
    except Exception:
        log.exception("app crashed")
        raise

# ==========================================================
# Web
# ==========================================================
def serve_web() -> None:
    """Serve this app in a browser using textual-serve (one app instance per visitor)."""
    try:
        from textual_serve.server import Server
    except ImportError:
        raise SystemExit("Web serving needs textual-serve: pip install textual-serve")

    web = CONFIG["web"]

    # Command the server runs for each visitor: this same program, without --serve.
    if getattr(sys, "frozen", False):
        argv = [sys.executable]
    else:
        argv = [sys.executable, os.path.abspath(__file__)]
    command = (
        subprocess.list2cmdline(argv) if sys.platform == "win32" else shlex.join(argv)
    )

    if not (os.getenv("TAPO_USERNAME") and os.getenv("TAPO_PASSWORD")):
        raise SystemExit(
            "Set TAPO_USERNAME and TAPO_PASSWORD first: "
            "the web version has no terminal to prompt in."
        )

    Server(
        command,
        host=web["host"],
        port=web["port"],
        title=web["title"],
        public_url=web["public_url"] or None,
    ).serve()

def main() -> None:
    parser = argparse.ArgumentParser(description="Tapo Terminal Power Monitor")
    parser.add_argument(
        "--config",
        nargs="?",
        const="",
        metavar="DIRECTORY",
        help="Create and open config.toml; optionally specify its directory",
    )
    parser.add_argument(
        "--serve",
        action="store_true",
        help="Serve the app in a web browser (settings in [web] of config.toml)",
    )
    args = parser.parse_args()

    if args.config is not None:
        open_config_file(args.config or None)
        return

    global CONFIG
    CONFIG = load_config()

    if args.serve:
        serve_web()
        return

    app_class = create_configured_app_class(CONFIG)
    asyncio.run(start(app_class))


if __name__ == "__main__":
    main()