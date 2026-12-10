import asyncio
import getpass
import os
import sys
from calendar import monthrange
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime, time, timedelta
from typing import Any
from rich.text import Text
from tapo import ApiClient
from tapo.requests import EnergyDataInterval
from textual import events
from textual.app import App, ComposeResult
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.widgets import Button, Footer, Input, Select, Static


# Set $Env:TAPO_USERNAME= "<your username>" and $Env:TAPO_PASSWORD= "<your password>"
# if you don't want to be prompted 

# Add one entry per plug.
PLUGS = [
    {"ip": "X.X.X.X"},
    {"ip": "X.X.X.X"},
]

RATE_PER_KWH = 0.2000
SPARK_CHARS = " ▁▂▃▄▅▆▇█"


def format_duration(seconds: int) -> str:
    h, rem = divmod(int(seconds), 3600)
    m, s = divmod(rem, 60)
    return f"{h}h {m:02d}m {s:02d}s" if h else f"{m}m {s:02d}s"


def make_sparkline(values: list, width: int, compress: bool = False) -> str:
    if not values or width <= 0:
        return ""

    if compress and len(values) > width:
        # Average each time bucket so the sparkline spans the entire selected range.
        bucket_size = len(values) / width
        data = []
        for index in range(width):
            start = int(index * bucket_size)
            end = max(start + 1, int((index + 1) * bucket_size))
            bucket = values[start:end]
            data.append(sum(bucket) / len(bucket))
    else:
        data = values[-width:]

    lo, hi = min(data), max(data)
    if hi == lo:
        return "▄" * len(data)
    return "".join(
        SPARK_CHARS[
            min(
                len(SPARK_CHARS) - 1,
                int((value - lo) / (hi - lo) * (len(SPARK_CHARS) - 1)),
            )
        ]
        for value in data
    )


class DoubleClickButton(Button):
    """A button that emits Pressed only on a mouse double-click."""

    def on_click(self, event: events.Click) -> None:
        # Suppress Button._on_click for every mouse click. The first click only
        # focuses the button; the second click in the chain performs the press.
        event.prevent_default()
        if event.chain == 2:
            self.press()


def shift_months(value: datetime, months: int) -> datetime:
    """Shift a datetime by calendar months, clamping the day if necessary."""
    month_index = value.year * 12 + (value.month - 1) + months
    year, month_zero = divmod(month_index, 12)
    month = month_zero + 1
    day = min(value.day, monthrange(year, month)[1])
    return value.replace(year=year, month=month, day=day)


def quarter_start(value: datetime) -> datetime:
    """Return midnight on the first day of value's calendar quarter."""
    month = ((value.month - 1) // 3) * 3 + 1
    return value.replace(month=month, day=1, hour=0, minute=0, second=0, microsecond=0)


@dataclass
class PlugState:
    name: str
    ip: str
    device: Any = None
    device_tz: Any = None
    # Keep 24 hours of samples at the shortest 1 second polling interval.
    history: deque = field(default_factory=lambda: deque(maxlen=86400))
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
    dashboard_poll_idx: int = 3  # Polling interval while using All Plugs
    detail_poll_idx: int = 3  # Polling interval while viewing this plug
    next_poll_at: Any = None
    hourly_hours: int = 0  # 0 = all hourly data returned by the device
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


class TapoTerm(App):
    CSS = (
        "Screen { background: transparent; }\n"
        "#main-nav { height: 1; padding: 0 1; background: transparent; align: left middle; }\n"
        "#main-nav Button { margin-right: 1; min-width: 9; height: 1; min-height: 1; border: none; padding: 0 1; }\n"
        "#main-nav #btn-all-plugs { min-width: 12; padding: 0 0 0 0; }\n"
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
        "#dashboard-view, #live-view, #info-view { height: 1fr; }\n"
        "#dashboard-summary { border: round #a6e3a1; padding: 0 1; margin: 0 1; height: auto; background: transparent; }\n"
        "#dashboard-controls { height: 1; padding: 0 1; margin: 0 1; align: left middle; }\n"
        "#dashboard-controls .toolbar-label { width: 9; min-width: 9; height: 1; content-align: left middle; }\n"
        "#dashboard-controls Select { width: 10; min-width: 10; height: 1; min-height: 1; padding: 0; }\n"
        "#dashboard-list { border: round #89b4fa; padding: 0 1; margin: 0 1; height: auto; background: transparent; }\n"
        "#dashboard-header, .dashboard-row { height: 1; width: 1fr; align: left middle; }\n"
        "#dashboard-header Static { height: 1; content-align: right middle; text-style: bold; padding: 0; margin: 0; }\n"
        "#dashboard-header .dash-name-col { content-align: left middle; }\n"
        "#dashboard-header .dash-name-col, #dashboard-list .dash-name { width: 26; min-width: 26; max-width: 26; }\n"
        "#dashboard-header .dash-poll-col, #dashboard-list .dash-poll { width: 8; min-width: 8; max-width: 8; }\n"
        "#dashboard-header .dash-status-col, #dashboard-list .dash-status { width: 8; min-width: 8; max-width: 8; }\n"
        "#dashboard-header .dash-power-col, #dashboard-list .dash-power { width: 9; min-width: 9; max-width: 9; }\n"
        "#dashboard-header .dash-volt-col, #dashboard-list .dash-volt { width: 9; min-width: 9; max-width: 9; }\n"
        "#dashboard-header .dash-amp-col, #dashboard-list .dash-amp { width: 8; min-width: 8; max-width: 8; }\n"
        "#dashboard-header .dash-pf-col, #dashboard-list .dash-pf { width: 5; min-width: 5; max-width: 5; }\n"
        "#dashboard-header .dash-today-col, #dashboard-list .dash-today { width: 8; min-width: 8; max-width: 8; }\n"
        "#dashboard-header .dash-peak-col, #dashboard-list .dash-peak { width: 9; min-width: 9; max-width: 9; }\n"
        "#dashboard-header .dash-avg-col, #dashboard-list .dash-avg { width: 9; min-width: 9; max-width: 9; }\n"
        "#dashboard-header .dash-graph-col, #dashboard-list .dash-graph { width: 16; min-width: 16; max-width: 16; }\n"
        "#dashboard-list .dash-name, #dashboard-list .dash-status { height: 1; min-height: 1; border: none; padding: 0; margin: 0; }\n"
        "#dashboard-list .dash-name { content-align: left middle; text-align: left; background: transparent; color: cyan; }\n"
        "#dashboard-list .dash-status { content-align: center middle; }\n"
        "#dashboard-list .dash-poll { height: 1; min-height: 1; padding: 0; margin: 0; }\n"
        "#dashboard-list .dashboard-value { height: 1; content-align: right middle; padding: 0; margin: 0; }\n"
        "#dashboard-list .dash-graph { content-align: left middle; padding: 0 0 0 1; }\n"
        "#dashboard-list .dashboard-history-error { height: 1; padding: 0 1; margin: 0; color: yellow; }\n"
        "#history-panel { height: 1fr; min-width: 1; border: round #cba6f7; padding: 0 1; margin: 0 1; background: transparent; }\n"
        "#history-controls { height: 1; width: 1fr; min-width: 1; padding: 0; align: left middle; }\n"
        "#history-hours-label { width: 6; min-width: 6; height: 1; content-align: left middle; }\n"
        "#history-controls Input { width: 7; min-width: 7; height: 1; margin: 0 1 0 0; padding: 0; border: none; background: $surface; color: $text; }\n"
        "#history-controls Button { height: 1; min-height: 1; margin: 0 1 0 0; padding: 0; border: none; }\n"
        "#history-controls #btn-history-day { width: 5; min-width: 5; }\n"
        "#history-controls #btn-history-month { width: 7; min-width: 7; }\n"
        "#history-controls #btn-history-year { width: 6; min-width: 6; }\n"
        "#history-controls #btn-hours { width: 3; min-width: 3; }\n"
        "#history-controls #btn-history-values { width: 9; min-width: 9; }\n"
        "#history-scroll { height: 1fr; width: 1fr; min-width: 1; }\n"
        "#hourly-box { height: auto; width: 1fr; min-width: 1; padding: 0; margin: 0; background: transparent; }\n"
        "#rename-controls { height: 3; padding: 0 1; margin: 0 1; align: left middle; }\n"
        "#rename-controls Input { width: 1fr; height: 3; margin-right: 1; }\n"
        "#rename-controls Button { width: 12; min-width: 12; height: 3; }\n"
        "#rename-status { height: 1; margin: 0 2; }\n"
        ".box { border: round #89b4fa; padding: 0 1; margin: 0 1; height: auto; background: transparent; }\n"
        "#telemetry-grid { border: round #a6e3a1; }\n"
        "#graph-box { border: round #f9e2af; }\n"
    )

    BINDINGS = [
        ("t", "toggle_relay", "Toggle"),
        ("p", "cycle_poll", "Poll"),
        ("r", "cycle_range", "Range"),
        ("c", "reset_peaks", "Clear"),
        ("q", "quit", "Quit"),
    ]

    def __init__(self, plugs: list[PlugState]):
        super().__init__()
        self.plugs = plugs
        self.selected_plug_idx = 0
        self.current_view = "dashboard"
        self.poll_intervals = [1, 2, 5, 10, 30, 60, 300, 600, 1800, 3600] # seconds
        self.range_options = [60, 300, 900, 3600, 10800, 28800, 43200, 86400, 0]  # seconds (0 = All)
        self.poll_timer = None

    @property
    def selected_plug(self) -> PlugState:
        return self.plugs[self.selected_plug_idx]

    def _plug_label(self, plug: PlugState) -> str:
        return str(plug.info.get("nickname") or plug.name)

    def _sync_terminal_title(self) -> None:
        if self.current_view == "dashboard":
            watts = sum(plug.watts for plug in self.plugs if plug.online)
            title = f"tapo-term | {watts:.1f}W"
        else:
            plug = self.selected_plug
            power = f"{plug.watts:.1f}W" if plug.online else "--"
            title = f"{self._plug_label(plug)} | {power}"

        stream = sys.__stdout__
        if stream is None:
            return
        try:
            if stream.isatty():
                stream.write(f"\x1b]0;{title}\x07")
                stream.flush()
        except (OSError, ValueError):
            pass

    def compose(self) -> ComposeResult:
        with Horizontal(id="main-nav"):
            yield Button("All Plugs", id="btn-all-plugs", variant="primary")
            with Horizontal(id="plug-tabs"):
                for index, plug in enumerate(self.plugs):
                    yield Button(
                        self._plug_label(plug),
                        id=f"btn-plug-{index}",
                        variant="default",
                    )
            yield Static("Connecting...", id="status-badge")

        with Horizontal(id="detail-toolbar"):
            yield DoubleClickButton("Plug: --", id="btn-toggle", variant="default")
            yield Static("Poll:", classes="toolbar-label")
            yield Select(
                [(self._poll_label(sec), sec) for sec in self.poll_intervals],
                value=self.poll_intervals[self.selected_plug.detail_poll_idx],
                allow_blank=False, compact=True, id="select-poll",
            )
            yield Static("Range:", classes="toolbar-label")
            yield Select(
                [(self._range_label(sec), sec) for sec in self.range_options],
                value=self.range_options[self.selected_plug.range_idx],
                allow_blank=False, compact=True, id="select-range",
            )
            yield Button("Reset", id="btn-reset", variant="warning")
            yield Button("Quit", id="btn-quit", variant="error")
            yield Button("LIVE", id="btn-view-live", classes="nav-button", variant="primary")
            yield Button("Device Info", id="btn-view-info", classes="nav-button", variant="default")

        with VerticalScroll(id="dashboard-view"):
            yield Static("Connecting to plugs...", id="dashboard-summary")
            with Horizontal(id="dashboard-controls"):
                yield Static("Poll all:", classes="toolbar-label")
                yield Select(
                    [("Mixed", "mixed")] + [(self._poll_label(sec), sec) for sec in self.poll_intervals],
                    value=self.poll_intervals[self.plugs[0].dashboard_poll_idx] if self.plugs else self.poll_intervals[3],
                    allow_blank=False, compact=True, id="select-poll-all",
                )
            with Vertical(id="dashboard-list"):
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
                    with Horizontal(id=f"dashboard-row-{index}", classes="dashboard-row"):
                        yield DoubleClickButton(
                            self._plug_label(plug)[:26],
                            id=f"btn-dashboard-plug-{index}",
                            classes="dash-name",
                            variant="default",
                        )
                        yield Select(
                            [(self._poll_label(sec), sec) for sec in self.poll_intervals],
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
                        yield Static("--", id=f"dashboard-power-{index}", classes="dashboard-value dash-power")
                        yield Static("--", id=f"dashboard-volt-{index}", classes="dashboard-value dash-volt")
                        yield Static("--", id=f"dashboard-amp-{index}", classes="dashboard-value dash-amp")
                        yield Static("--", id=f"dashboard-pf-{index}", classes="dashboard-value dash-pf")
                        yield Static("--", id=f"dashboard-today-{index}", classes="dashboard-value dash-today")
                        yield Static("--", id=f"dashboard-peak-{index}", classes="dashboard-value dash-peak")
                        yield Static("--", id=f"dashboard-avg-{index}", classes="dashboard-value dash-avg")
                        yield Static("--", id=f"dashboard-graph-{index}", classes="dashboard-value dash-graph")
                    yield Static("", id=f"dashboard-history-error-{index}", classes="dashboard-history-error")
                if not self.plugs:
                    yield Static("No plugs are configured.")

        with Vertical(id="live-view"):
            yield Static("Loading...", id="telemetry-grid", classes="box")
            yield Static("Loading...", id="graph-box", classes="box")
            with Vertical(id="history-panel"):
                with Horizontal(id="history-controls"):
                    yield Button("Day", id="btn-history-day", variant="primary")
                    yield Button("Month", id="btn-history-month", variant="default")
                    yield Button("Year", id="btn-history-year", variant="default")
                    yield Static("Hours:", id="history-hours-label")
                    yield Input(value="0", placeholder="0=All", id="history-hours")
                    yield Button("✓", id="btn-hours", variant="primary")
                    yield Button("Wh/$:R", id="btn-history-values", variant="default")
                with VerticalScroll(id="history-scroll"):
                    yield Static("Loading...", id="hourly-box")

        with VerticalScroll(id="info-view"):
            yield Static("Loading...", id="device-details", classes="box")
            with Horizontal(id="rename-controls"):
                yield Input(placeholder="New device name", id="rename-input")
                yield Button("Rename", id="btn-rename", variant="primary")
            yield Static("", id="rename-status")

        yield Footer()

    async def on_mount(self) -> None:
        self._show_view("dashboard")
        self._sync_history_controls()
        self._sync_navigation()

        # Initialize plugs independently so one unavailable plug does not
        # prevent the other plugs from starting.
        for plug in self.plugs:
            if plug.device is None:
                continue
            await self.refresh_slow_data(plug)
            await self.refresh_all_history_total(plug)
            await self.refresh_history_data(plug)
            await self.poll_device(plug)

        self._update_dashboard()
        self._update_detail_widgets()
        now = asyncio.get_running_loop().time()
        for plug in self.plugs:
            plug.next_poll_at = now + self._poll_interval_for(plug)
        self.poll_timer = self.set_interval(1, self.poll_due_devices)
        self.set_focus(None)

    async def refresh_slow_data(self, plug: PlugState) -> None:
        try:
            plug.info = (await plug.device.get_device_info()).to_dict()
            plug.usage_info = (await plug.device.get_device_usage()).to_dict()
            plug.info_error = ""
        except Exception as err:
            plug.info_error = str(err)
        self._sync_plug_tab_label(plug)
        if plug is self.selected_plug:
            self._update_device_details(plug)
            self._update_toggle_button(plug)

    def _sync_plug_tab_label(self, plug: PlugState) -> None:
        index = next(i for i, candidate in enumerate(self.plugs) if candidate is plug)
        label = self._plug_label(plug)
        button = self.query_one(f"#btn-plug-{index}", Button)
        button.label = label
        self.query_one(f"#btn-dashboard-plug-{index}", DoubleClickButton).label = label[:26]

    def _sync_navigation(self) -> None:
        on_dashboard = self.current_view == "dashboard"
        self.query_one("#btn-all-plugs", Button).variant = (
            "primary" if on_dashboard else "default"
        )
        self.query_one("#detail-toolbar").display = not on_dashboard
        for index, _plug in enumerate(self.plugs):
            self.query_one(f"#btn-plug-{index}", Button).variant = (
                "primary"
                if not on_dashboard and index == self.selected_plug_idx
                else "default"
            )

    def _sync_history_controls(self) -> None:
        plug = self.selected_plug
        for mode in ("day", "month", "year"):
            button = self.query_one(f"#btn-history-{mode}", Button)
            button.variant = "primary" if plug.history_mode == mode else "default"

        day_view = plug.history_mode == "day"
        self.query_one("#history-hours", Input).value = str(plug.hourly_hours)
        self.query_one("#history-hours", Input).disabled = not day_view
        self.query_one("#btn-hours", Button).disabled = not day_view
        self.query_one("#btn-history-values", Button).label = (
            "Wh/$:L" if plug.history_values_left else "Wh/$:R"
        )
        self.query_one("#select-poll", Select).value = self.poll_intervals[plug.detail_poll_idx]
        self.query_one("#select-range", Select).value = self.range_options[plug.range_idx]
        self._sync_dashboard_poll_control()

    async def _fetch_available_monthly_history(self, plug: PlugState, now_local: datetime):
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
        """Calculate the total from all monthly history currently retained by Tapo."""
        now_local = datetime.now(plug.device_tz)
        try:
            _, records = await self._fetch_available_monthly_history(plug, now_local)
            plug.all_history_wh = sum(records.values()) if records else None
            plug.all_history_error = ""
        except Exception as err:
            # Keep the most recent valid total and avoid hammering the API
            # if the monthly-history request is temporarily unavailable.
            plug.all_history_error = str(err)
        finally:
            plug.all_history_last_refresh = now_local

    async def refresh_history_data(self, plug: PlugState) -> None:
        """Fetch the selected Tapo energy-history resolution for one plug."""
        now_local = datetime.now(plug.device_tz)
        records = {}

        try:
            if plug.history_mode == "day":
                # Hourly data accepts an inclusive range of device-local dates,
                # with no more than eight days between the endpoints.
                if plug.hourly_hours > 0:
                    cutoff = now_local - timedelta(hours=plug.hourly_hours)
                    requested_start = cutoff.date()
                else:
                    cutoff = None
                    requested_start = now_local.date() - timedelta(days=7)

                start_dt = datetime.combine(requested_start, time.min, tzinfo=plug.device_tz)
                end_dt = datetime.combine(now_local.date(), time.min, tzinfo=plug.device_tz)
                result = await plug.device.get_energy_data(
                    EnergyDataInterval.Hourly,
                    start_dt,
                    end_dt,
                    timezone=plug.device_tz,
                )
                results = [result]
                minimum_time = cutoff

            elif plug.history_mode == "month":
                # Daily history is returned one calendar quarter at a time.
                # Request every quarter touched by the latest three calendar months.
                current_month = now_local.replace(
                    day=1, hour=0, minute=0, second=0, microsecond=0
                )
                minimum_time = shift_months(current_month, -2)
                cursor = quarter_start(minimum_time)
                final_quarter = quarter_start(now_local)
                results = []
                while cursor <= final_quarter:
                    results.append(
                        await plug.device.get_energy_data(
                            EnergyDataInterval.Daily,
                            cursor,
                            timezone=plug.device_tz,
                        )
                    )
                    cursor = shift_months(cursor, 3)

            else:
                # The monthly view and All history share the monthly records.
                minimum_time, monthly_records = await self._fetch_available_monthly_history(
                    plug, now_local
                )
                plug.all_history_wh = sum(monthly_records.values()) if monthly_records else None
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
            plug.history_error = str(err)

        if plug is self.selected_plug:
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
            heading = "[bold]Daily energy — Month view, last 3 calendar months[/]"
            label_format = "%m-%d"
        else:
            heading = "[bold]Monthly energy — Year view, last 12 calendar months[/]"
            label_format = "%b %Y"

        total_wh = sum(wh for _, wh in plug.energy_history)
        total_cost = (total_wh / 1000.0) * RATE_PER_KWH
        bar_max_width = max(3, self.size.width - 48)
        lines = [heading, f"Total: {total_wh:.0f}Wh (${total_cost:.3f})"]

        if plug.history_error:
            lines.append(f"[bold red]History error: {plug.history_error}[/]")

        if plug.energy_history:
            max_wh = max((wh for _, wh in plug.energy_history), default=0) or 1
            for timestamp, wh in reversed(plug.energy_history):
                bar_len = max(1, int((wh / max_wh) * bar_max_width)) if wh > 0 else 0
                bar = "█" * bar_len
                cost = (wh / 1000.0) * RATE_PER_KWH
                timestamp_text = f"[cyan]{timestamp:{label_format}}[/]"
                bar_text = f"[green]{bar:<{bar_max_width}}[/]"
                if plug.history_values_left:
                    lines.append(f"{timestamp_text} {bar_text}")
                    lines.append(f"{wh:.0f}Wh (${cost:.3f})")
                else:
                    lines.append(f"{timestamp_text} {bar_text} {wh:7.0f}Wh (${cost:.3f})")
        else:
            lines.append("[dim]No energy history returned for this period.[/]")

        self.query_one("#hourly-box", Static).update("\n".join(lines))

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

    def _sync_dashboard_poll_control(self) -> None:
        select = self.query_one("#select-poll-all", Select)
        configured = {plug.dashboard_poll_idx for plug in self.plugs}
        value = (
            self.poll_intervals[next(iter(configured))]
            if len(configured) == 1
            else "mixed"
        )
        if select.value != value:
            select.value = value

    def _poll_interval_for(self, plug: PlugState) -> int:
        """Use the active view's polling setting for the selected plug."""
        if self.current_view != "dashboard" and plug is self.selected_plug:
            return self.poll_intervals[plug.detail_poll_idx]
        return self.poll_intervals[plug.dashboard_poll_idx]

    def _reset_poll_deadlines(self) -> None:
        now = asyncio.get_running_loop().time()
        for plug in self.plugs:
            plug.next_poll_at = now + self._poll_interval_for(plug)

    async def poll_due_devices(self) -> None:
        now = asyncio.get_running_loop().time()
        due = [
            plug for plug in self.plugs
            if plug.device is not None
            and (plug.next_poll_at is None or now >= plug.next_poll_at)
        ]
        if not due:
            return
        await asyncio.gather(*(self.poll_device(plug) for plug in due))
        for plug in due:
            plug.next_poll_at = now + self._poll_interval_for(plug)
        self._update_dashboard()
        self._update_detail_widgets()
        self._update_status_badge()

    async def poll_device(self, plug: PlugState) -> None:
        if plug.device is None:
            return

        if plug.tick > 0 and plug.tick % 12 == 0:
            await self.refresh_slow_data(plug)
        if plug.tick > 0 and plug.tick % 60 == 0:
            await self.refresh_history_data(plug)

        now_local = datetime.now(plug.device_tz)
        if (
            plug.all_history_last_refresh is None
            or now_local - plug.all_history_last_refresh >= timedelta(hours=1)
        ):
            await self.refresh_all_history_total(plug)

        try:
            meter = (await plug.device.get_energy_meter_data()).to_dict()
            usage = (await plug.device.get_energy_usage()).to_dict()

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
            plug.online = True
            plug.error = ""
        except Exception as err:
            plug.online = False
            plug.error = str(err)

        plug.tick += 1

    def _update_dashboard(self) -> None:
        total_watts = sum(plug.watts for plug in self.plugs if plug.online)
        plugs_with_usage = [plug for plug in self.plugs if plug.last_updated is not None]
        total_today_wh = sum(plug.today_wh for plug in plugs_with_usage)
        total_month_wh = sum(plug.month_wh for plug in plugs_with_usage)
        known_all_history = [
            plug.all_history_wh
            for plug in self.plugs
            if plug.all_history_wh is not None
        ]
        all_history_text = (
            f"{sum(known_all_history):.2f}Wh"
            if known_all_history
            else "Loading..."
        )
        today_cost = total_today_wh / 1000.0 * RATE_PER_KWH
        month_cost = total_month_wh / 1000.0 * RATE_PER_KWH
        all_cost_text = (
            f"${(sum(known_all_history) / 1000.0) * RATE_PER_KWH:.3f}"
            if known_all_history
            else "--"
        )

        # Usage totals include plugs with a successful reading; offline plugs retain their last successful values.
        summary = (
            f"[bold]ALL PLUGS[/]   [bold green]Power:[/] {total_watts:.2f}W   "
            f"[bold]Today:[/] {total_today_wh:.0f}Wh (${today_cost:.3f})   "
            f"[bold]Month:[/] {total_month_wh:.0f}Wh (${month_cost:.3f})   "
            f"[bold]All history:[/] {all_history_text} ({all_cost_text})"
        )
        self.query_one("#dashboard-summary", Static).update(summary)
        self._sync_dashboard_poll_control()

        now_ts = datetime.now().timestamp()
        for index, plug in enumerate(self.plugs):
            name_button = self.query_one(f"#btn-dashboard-plug-{index}", DoubleClickButton)
            name_button.label = self._plug_label(plug)[:26]

            poll_select = self.query_one(f"#select-poll-plug-{index}", Select)
            poll_value = self.poll_intervals[plug.dashboard_poll_idx]
            if poll_select.value != poll_value:
                poll_select.value = poll_value

            status_button = self.query_one(f"#btn-dashboard-status-{index}", DoubleClickButton)
            if plug.online:
                relay_on = bool(plug.info.get("device_on", True))
                status_button.label = "ON" if relay_on else "OFF"
                status_button.variant = "success" if relay_on else "error"
            else:
                status_button.label = "OFFLINE"
                status_button.variant = "error"
            status_button.disabled = plug.device is None

            if plug.online:
                range_sec = self.range_options[plug.range_idx]
                samples = (
                    [sample for sample in plug.history if now_ts - sample[0] <= range_sec]
                    if range_sec > 0 else list(plug.history)
                )
                avg_w = sum(watts for _, watts, _ in samples) / len(samples) if samples else 0.0
                graph = make_sparkline([watts for _, watts, _ in plug.history], 16)
                values = {
                    "power": Text(f"{plug.watts:.2f}W", style="bold #ffff00"),
                    "volt": Text(f"{plug.volts:.2f}V", style="bold cyan"),
                    "amp": Text(f"{plug.amps:.3f}A", style="bold #ffff00"),
                    "pf": Text(f"{plug.pf:.2f}", style="bold"),
                    "today": Text(f"{plug.today_wh:.0f}Wh"),
                    "peak": Text(f"{plug.stats['max_w']:.2f}W", style="bold #ffff00"),
                    "avg": Text(f"{avg_w:.2f}W", style="bold #ffff00"),
                    "graph": Text(graph, style="bold green"),
                }
                self.query_one(f"#dashboard-history-error-{index}", Static).update(
                    f"[yellow]History: {plug.history_error}[/]" if plug.history_error else ""
                )
                self.query_one(f"#dashboard-history-error-{index}", Static).display = bool(plug.history_error)
            else:
                detail = plug.error or plug.info_error or "Waiting for first reading"
                values = {
                    "power": "--", "volt": "--", "amp": "--", "pf": "--",
                    "today": "--", "peak": "--", "avg": "--",
                    "graph": Text(detail[:16], style="dim"),
                }
                self.query_one(f"#dashboard-history-error-{index}", Static).update("")
                self.query_one(f"#dashboard-history-error-{index}", Static).display = False

            for field_name, value in values.items():
                self.query_one(f"#dashboard-{field_name}-{index}", Static).update(value)

        self._sync_terminal_title()

    def _update_status_badge(self) -> None:
        if self.current_view == "dashboard":
            online_count = sum(1 for plug in self.plugs if plug.online)
            self.query_one("#status-badge", Static).update(
                f"{online_count}/{len(self.plugs)} online | {datetime.now():%H:%M:%S}"
            )
            return

        plug = self.selected_plug
        if plug.error:
            text = f"{self._plug_label(plug)} | {plug.ip} | Err: {plug.error}"
        elif plug.info_error:
            text = f"{self._plug_label(plug)} | {plug.ip} | Info: {plug.info_error}"
        else:
            text = (
                f"{self._plug_label(plug)} | {plug.ip} | "
                f"{plug.info.get('rssi', '--')}dBm | {datetime.now():%H:%M:%S} | "
                f"Up: {format_duration(plug.info.get('on_time', 0))}"
            )
        self.query_one("#status-badge", Static).update(text)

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
            button.label = "Plug: ON"
            button.variant = "success"
        elif is_on is False:
            button.label = "Plug: OFF"
            button.variant = "error"
        else:
            button.label = "Plug: --"
            button.variant = "default"
        button.disabled = plug.device is None

    def _update_device_details(self, plug: PlugState) -> None:
        if plug.device is None:
            details = [
                f"[bold cyan]Device:[/]   {plug.name}",
                f"[bold cyan]Network:[/]  IP: {plug.ip}",
                f"[bold red]Connection error:[/] {plug.error or 'Unable to connect'}",
            ]
        else:
            dev_usage = plug.usage_info
            details = [
                f"[bold cyan]Device:[/]   {plug.info.get('nickname') or plug.name} ({plug.info.get('model')} HW {plug.info.get('hw_ver')}) | FW: {plug.info.get('fw_ver')}",
                f"[bold cyan]Network:[/]  {plug.info.get('ssid')} ({plug.info.get('rssi')} dBm) | IP: {plug.ip} | MAC: {plug.info.get('mac')}",
                f"[bold cyan]Uptime:[/]   {format_duration(plug.info.get('on_time', 0))} | Prot: OC:{plug.info.get('overcurrent_status')} OT:{plug.info.get('overheat_status') or 'normal'} PP:{plug.info.get('power_protection_status')}",
                f"[bold cyan]7d / 30d:[/] {dev_usage.get('power_usage', {}).get('past7', 0)} Wh / {dev_usage.get('power_usage', {}).get('past30', 0)} Wh ({dev_usage.get('time_usage', {}).get('past7', 0)}m / {dev_usage.get('time_usage', {}).get('past30', 0)}m)",
            ]
            if plug.info_error:
                details.append(f"[bold red]Info error:[/] {plug.info_error}")
        self.query_one("#device-details", Static).update("\n".join(details))

    def _update_detail_widgets(self) -> None:
        if self.current_view == "dashboard":
            return

        self._sync_terminal_title()
        plug = self.selected_plug
        self._update_toggle_button(plug)
        self._update_device_details(plug)
        self._update_status_badge()

        if not plug.online:
            message = plug.error or "Waiting for first reading..."
            self.query_one("#telemetry-grid", Static).update(
                f"[bold red]No live reading:[/] {message}"
            )
            self.query_one("#graph-box", Static).update("No graph data available.")
            self._update_history_display(plug)
            return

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
        telem_text = (
            f"[bold yellow]Power:[/] [bold yellow]{plug.watts:6.2f}W[/]  [bold cyan]Volt:[/] [bold cyan]{plug.volts:6.2f}V[/]  [bold]Curr:[/] [bold]{plug.amps:5.3f}A[/]  "
            f"[bold]VA:[/] [bold]{plug.va:6.2f}[/]  [bold]PF:[/] [bold]{plug.pf:4.2f}[/]  [bold magenta]Rate:[/] [bold]${cost_hr:.3f}/h[/]\n"
            f"[bold]Today:[/] {plug.today_wh:g}Wh (${today_cost:.3f}, {plug.today_min}m)  |  "
            f"[bold]Month:[/] {plug.month_wh:g}Wh (${month_cost:.3f})  |  "
            f"[bold]Run:[/] {plug.since_restart_wh:.2f}Wh (${run_cost:.3f})  |  "
            f"[bold]All history:[/] {all_history_text}"
        )
        self.query_one("#telemetry-grid", Static).update(telem_text)

        now_ts = datetime.now().timestamp()
        range_sec = self.range_options[plug.range_idx]
        if range_sec > 0:
            filtered_samples = [sample for sample in plug.history if now_ts - sample[0] <= range_sec]
        else:
            filtered_samples = list(plug.history)

        filtered_watts = [watts for _, watts, _ in filtered_samples]
        avg_w = sum(filtered_watts) / len(filtered_watts) if filtered_watts else 0.0
        avg_v = (
            sum(volts for _, _, volts in filtered_samples) / len(filtered_samples)
            if filtered_samples else 0.0
        )
        avg_text = (
            f"[bold]Avg:[/] [bold yellow]{avg_w:.1f}W[/] / [bold cyan]{avg_v:.1f}V[/]"
            if filtered_samples else "[bold]Avg: --[/]"
        )
        graph_width = max(20, self.size.width - 6)
        spark = make_sparkline(filtered_watts, width=graph_width, compress=True)
        min_h = min(filtered_watts) if filtered_watts else 0.0
        max_h = max(filtered_watts) if filtered_watts else 0.0
        min_v_disp = plug.stats["min_v"] if plug.stats["min_v"] != float("inf") else 0.0
        graph_text = (
            f"[bold green]{spark}[/]\n"
            f"Range({self._range_label(range_sec)}, {len(filtered_samples)}pts): "
            f"[bold yellow]{min_h:.1f}W[/][bold yellow]–[/][bold yellow]{max_h:.1f}W[/] | "
            f"[bold yellow]Peak: {plug.stats['max_w']:.1f}W / {plug.stats['max_a']:.3f}A[/] | "
            f"[bold cyan]V: {min_v_disp:.1f}–{plug.stats['max_v']:.1f}V[/] | {avg_text}"
        )
        self.query_one("#graph-box", Static).update(graph_text)
        self._update_history_display(plug)

    async def on_input_submitted(self, event: Input.Submitted) -> None:
        if event.input.id == "history-hours" and self.selected_plug.history_mode == "day":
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
            f"Renaming {self._plug_label(plug)}..."
        )
        try:
            await plug.device.set_nickname(nickname)
            plug.info["nickname"] = nickname
            self._sync_plug_tab_label(plug)
            self._update_device_details(plug)
            self._update_status_badge()
            self._update_dashboard()
            name_input.value = ""
            self.query_one("#rename-status", Static).update(
                f"[bold green]Successfully renamed device to '{nickname}'.[/]"
            )
        except Exception as err:
            self.query_one("#rename-status", Static).update(
                f"[bold red]Rename failed: {err}[/]"
            )
        finally:
            button.disabled = False

    async def apply_hourly_hours(self) -> None:
        plug = self.selected_plug
        raw_value = self.query_one("#history-hours", Input).value.strip()
        try:
            hours = int(raw_value)
            if hours < 0 or hours > 168:
                raise ValueError
        except ValueError:
            self.query_one("#status-badge", Static).update(
                "[bold red]Enter 0 (all returned history) or a whole number from 1 to 168.[/]"
            )
            return

        plug.hourly_hours = hours
        self.query_one("#btn-hours", Button).label = "…"
        await self.refresh_history_data(plug)
        self.query_one("#btn-hours", Button).label = "✓"
        self.set_focus(None)

    def on_select_changed(self, event: Select.Changed) -> None:
        plug = self.selected_plug
        if event.select.id == "select-poll-all":
            if event.value not in self.poll_intervals:
                return
            now = asyncio.get_running_loop().time()
            new_idx = self.poll_intervals.index(event.value)
            for configured_plug in self.plugs:
                configured_plug.dashboard_poll_idx = new_idx
                configured_plug.next_poll_at = now + self._poll_interval_for(configured_plug)
            self._sync_dashboard_poll_control()
            self._update_dashboard()
        elif event.select.id and event.select.id.startswith("select-poll-plug-"):
            if event.value not in self.poll_intervals:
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
            configured_plug.next_poll_at = asyncio.get_running_loop().time() + self._poll_interval_for(configured_plug)
            self._sync_dashboard_poll_control()
            self._update_dashboard()
        elif event.select.id == "select-poll":
            if event.value not in self.poll_intervals:
                return
            new_idx = self.poll_intervals.index(event.value)
            if new_idx == plug.detail_poll_idx:
                return
            plug.detail_poll_idx = new_idx
            plug.next_poll_at = asyncio.get_running_loop().time() + self._poll_interval_for(plug)
        elif event.select.id == "select-range":
            if event.value not in self.range_options:
                return
            new_idx = self.range_options.index(event.value)
            if new_idx == plug.range_idx:
                return
            plug.range_idx = new_idx
            self._update_detail_widgets()

    async def on_button_pressed(self, event: Button.Pressed) -> None:
        button_id = event.button.id or ""

        if button_id == "btn-all-plugs":
            self._show_view("dashboard")
        elif button_id.startswith("btn-dashboard-plug-"):
            try:
                index = int(button_id.removeprefix("btn-dashboard-plug-"))
            except ValueError:
                index = -1
            if 0 <= index < len(self.plugs):
                self.selected_plug_idx = index
                self._show_view("live")
                self._sync_history_controls()
                self._update_detail_widgets()
        elif button_id.startswith("btn-dashboard-status-"):
            try:
                index = int(button_id.removeprefix("btn-dashboard-status-"))
            except ValueError:
                index = -1
            if 0 <= index < len(self.plugs):
                await self.action_toggle_relay_for(self.plugs[index])
        elif button_id.startswith("btn-plug-"):
            try:
                index = int(button_id.removeprefix("btn-plug-"))
            except ValueError:
                index = -1
            if 0 <= index < len(self.plugs):
                self.selected_plug_idx = index
                self._show_view("live")
                self._sync_history_controls()
                self._update_detail_widgets()
        elif button_id == "btn-toggle":
            # Mouse presses reach this handler only after a DoubleClickButton double-click.
            # Keyboard activation retains the standard Button.Pressed behavior.
            await self.action_toggle_relay()
        elif button_id == "btn-hours":
            await self.apply_hourly_hours()
        elif button_id == "btn-history-values":
            plug = self.selected_plug
            plug.history_values_left = not plug.history_values_left
            event.button.label = "Wh/$:L" if plug.history_values_left else "Wh/$:R"
            self._update_history_display(plug)
        elif button_id == "btn-view-live":
            self._show_view("live")
        elif button_id == "btn-view-info":
            self._show_view("info")
        elif button_id == "btn-rename":
            await self.rename_selected_plug()
        elif button_id in {"btn-history-day", "btn-history-month", "btn-history-year"}:
            await self.action_select_history_mode(button_id.removeprefix("btn-history-"))
        elif button_id == "btn-reset":
            await self.action_reset_peaks()
        elif button_id == "btn-quit":
            self.exit()

        self.set_focus(None)

    def _show_view(self, view: str) -> None:
        self.current_view = view
        self._reset_poll_deadlines()
        show_dashboard = view == "dashboard"
        self.query_one("#dashboard-view").display = show_dashboard
        self.query_one("#live-view").display = view == "live"
        self.query_one("#info-view").display = view == "info"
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

    async def action_select_history_mode(self, mode: str) -> None:
        if mode not in {"day", "month", "year"}:
            return
        plug = self.selected_plug
        plug.history_mode = mode
        self._sync_history_controls()
        self.query_one("#status-badge", Static).update(f"Loading {mode} energy history...")
        await self.refresh_history_data(plug)

    async def action_toggle_relay(self) -> None:
        await self.action_toggle_relay_for(self.selected_plug)

    async def action_toggle_relay_for(self, plug: PlugState) -> None:
        if plug.device is None:
            return
        try:
            info = (await plug.device.get_device_info()).to_dict()
            plug.info = info
            device_on = info.get("device_on")
            if device_on is None:
                raise RuntimeError("Device info did not include device_on; relay was not toggled.")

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
            plug.error = str(err)
        self._update_detail_widgets()
        self._update_dashboard()

    async def action_cycle_poll(self) -> None:
        plug = self.selected_plug
        plug.detail_poll_idx = (plug.detail_poll_idx + 1) % len(self.poll_intervals)
        new_sec = self.poll_intervals[plug.detail_poll_idx]
        plug.next_poll_at = asyncio.get_running_loop().time() + self._poll_interval_for(plug)
        self.query_one("#select-poll", Select).value = new_sec

    async def action_cycle_range(self) -> None:
        plug = self.selected_plug
        plug.range_idx = (plug.range_idx + 1) % len(self.range_options)
        self.query_one("#select-range", Select).value = self.range_options[plug.range_idx]
        self._update_detail_widgets()

    async def action_reset_peaks(self) -> None:
        plug = self.selected_plug
        plug.stats = {
            "max_w": 0.0,
            "max_a": 0.0,
            "min_v": float("inf"),
            "max_v": 0.0,
        }
        plug.history.clear()
        await self.poll_device(plug)
        self._update_detail_widgets()
        self._update_dashboard()



async def start() -> None:
    if not PLUGS:
        raise RuntimeError("Add at least one plug to the PLUGS list before starting.")

    email = os.getenv("TAPO_USERNAME") or input("login: ")
    password = os.getenv("TAPO_PASSWORD") or getpass.getpass("password: ")
    client = ApiClient(email, password)

    plugs = []
    for index, config in enumerate(PLUGS, start=1):
        name = str(config.get("name") or f"Plug {index}")
        ip = str(config["ip"])
        print(f"Connecting to {name} ({ip})...", flush=True)
        try:
            device = await client.p110(ip)
            tz_info = await device.get_timezone()
            plugs.append(
                PlugState(
                    name=name,
                    ip=ip,
                    device=device,
                    device_tz=tz_info.timezone,
                )
            )
        except Exception as err:
            print(f"Could not connect to {name} ({ip}): {err}", flush=True)
            plugs.append(PlugState(name=name, ip=ip, error=str(err)))

    app = TapoTerm(plugs)
    await app.run_async()


if __name__ == "__main__":
    asyncio.run(start())
