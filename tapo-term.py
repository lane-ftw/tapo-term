import asyncio
import getpass
from calendar import monthrange
from collections import deque
from datetime import datetime, time, timedelta
from tapo import ApiClient
from tapo.requests import EnergyDataInterval
from textual.app import App, ComposeResult
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.widgets import Button, Footer, Input, Static

IP = "10.10.3.10"
RATE_PER_KWH = 0.2000
SPARK_CHARS = " ▁▂▃▄▅▆▇█"


def format_duration(seconds: int) -> str:
    h, rem = divmod(int(seconds), 3600)
    m, s = divmod(rem, 60)
    return f"{h}h {m:02d}m {s:02d}s" if h else f"{m}m {s:02d}s"


def make_sparkline(values: list, width: int) -> str:
    if not values or width <= 0:
        return ""
    data = values[-width:]
    lo, hi = min(data), max(data)
    if hi == lo:
        return "▄" * len(data)
    return "".join(
        SPARK_CHARS[min(len(SPARK_CHARS) - 1, int((v - lo) / (hi - lo) * (len(SPARK_CHARS) - 1)))]
        for v in data
    )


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


class TapoMonitorApp(App):
    CSS = (
        "Screen { background: transparent; }\n"
        "#toolbar { height: 1; padding: 0 1; background: transparent; align: left middle; }\n"
        "#toolbar Button { margin-right: 1; min-width: 11; height: 1; border: none; padding: 0 1; }\n"
        "#status-badge { padding: 0 1; height: 1; width: 1fr; }\n"
        "#toolbar .nav-button { min-width: 12; margin-left: 1; }\n"
        "#live-view, #info-view { height: 1fr; }\n"
        "#history-panel { height: 1fr; min-width: 1; border: round #cba6f7; padding: 0 1; margin: 0 1; background: transparent; }\n"
        "#history-controls { height: 1; width: 1fr; min-width: 1; padding: 0; align: left middle; }\n"
        "#history-hours-label { width: 6; min-width: 6; height: 1; content-align: left middle; }\n"
        "#history-controls Input { width: 7; min-width: 7; height: 1; margin: 0 1 0 0; padding: 0; border: none; background: $surface; color: $text; }\n"
        "#history-controls Button { height: 1; min-height: 1; margin: 0 1 0 0; padding: 0; border: none; }\n"
        "#history-controls #btn-history-day { width: 5; min-width: 5; }\n"
        "#history-controls #btn-history-month { width: 7; min-width: 7; }\n"
        "#history-controls #btn-history-year { width: 4; min-width: 4; }\n"
        "#history-controls #btn-hours { width: 3; min-width: 3; }\n"
        "#history-controls #btn-history-values { width: 9; min-width: 9; }\n"
        "#history-scroll { height: 1fr; width: 1fr; min-width: 1; }\n"
        "#hourly-box { height: auto; width: 1fr; min-width: 1; padding: 0; margin: 0; background: transparent; }\n"

        ".box { border: round #89b4fa; padding: 0 1; margin: 0 1; height: auto; background: transparent; }\n"
        "#telemetry-grid { border: round #a6e3a1; }\n"
        "#graph-box { border: round #f9e2af; }\n"
    )

    BINDINGS = [
        ("t", "toggle_relay", "Toggle"),
        ("p", "cycle_poll", "Poll"),
        ("w", "cycle_window", "Window"),
        ("r", "reset_peaks", "Reset"),
        ("q", "quit", "Quit"),
    ]

    def __init__(self, device, device_tz):
        super().__init__()
        self.device = device
        self.device_tz = device_tz
        self.poll_intervals = [5, 2, 1]
        self.poll_idx = 0
        self.window_options = [60, 300, 900, 3600, 0]  # seconds (0 = All)
        self.win_idx = 1  # Default 5m
        self.history = deque(maxlen=3600)  # stores (timestamp_sec, watts)
        self.stats = {"max_w": 0.0, "max_a": 0.0, "min_v": float("inf"), "max_v": 0.0}
        self.info = {}
        self.energy_history = []  # (device-local timestamp, energy Wh)
        self.history_mode = "day"  # day=hourly, month=daily, year=monthly
        self.hourly_hours = 0  # 0 = all hourly data returned by the device
        self.history_values_left = False
        self.all_history_wh = None  # sum of all monthly records retained by the plug
        self.all_history_last_refresh = None
        self.tick = 0

    def compose(self) -> ComposeResult:
        with Horizontal(id="toolbar"):
            yield Button("Plug: ON", id="btn-toggle", variant="success")
            yield Button("Poll: 5s", id="btn-poll", variant="primary")
            yield Button("Win: 5m", id="btn-win", variant="default")
            yield Button("Reset", id="btn-reset", variant="warning")
            yield Button("Quit", id="btn-quit", variant="error")
            yield Static("Connecting...", id="status-badge")
            yield Button("LIVE", id="btn-view-live", classes="nav-button", variant="primary")
            yield Button("Device Info", id="btn-view-info", classes="nav-button", variant="default")

        with Vertical(id="live-view"):
            yield Static("Loading...", id="telemetry-grid", classes="box")
            yield Static("Loading...", id="graph-box", classes="box")
            with Vertical(id="history-panel"):
                with Horizontal(id="history-controls"):
                    yield Button("Day", id="btn-history-day", variant="primary")
                    yield Button("Month", id="btn-history-month", variant="default")
                    yield Button("Yr", id="btn-history-year", variant="default")
                    yield Static("Hours:", id="history-hours-label")
                    yield Input(value="0", placeholder="0=All", id="history-hours")
                    yield Button("✓", id="btn-hours", variant="primary")
                    yield Button("Wh/$:R", id="btn-history-values", variant="default")
                with VerticalScroll(id="history-scroll"):
                    yield Static("Loading...", id="hourly-box")

        with VerticalScroll(id="info-view"):
            yield Static("Loading...", id="device-details", classes="box")

        yield Footer()

    async def on_mount(self) -> None:
        self._show_view("live")
        self._sync_history_controls()
        await self.refresh_slow_data()
        await self.refresh_all_history_total()
        await self.refresh_history_data()
        await self.poll_device()
        self.poll_timer = self.set_interval(self.poll_intervals[self.poll_idx], self.poll_device)
        self.set_focus(None)

    async def refresh_slow_data(self) -> None:
        self.info = (await self.device.get_device_info()).to_dict()
        dev_usage = (await self.device.get_device_usage()).to_dict()

        details = [
            f"[bold cyan]Device:[/]   {self.info.get('nickname')} ({self.info.get('model')} HW {self.info.get('hw_ver')}) | FW: {self.info.get('fw_ver')}",
            f"[bold cyan]Network:[/]  {self.info.get('ssid')} ({self.info.get('rssi')} dBm) | IP: {IP} | MAC: {self.info.get('mac')}",
            f"[bold cyan]Uptime:[/]   {format_duration(self.info.get('on_time', 0))} | Prot: OC:{self.info.get('overcurrent_status')} OT:{self.info.get('overheat_status') or 'normal'} PP:{self.info.get('power_protection_status')}",
            f"[bold cyan]7d / 30d:[/] {dev_usage.get('power_usage', {}).get('past7', 0)} Wh / {dev_usage.get('power_usage', {}).get('past30', 0)} Wh ({dev_usage.get('time_usage', {}).get('past7', 0)}m / {dev_usage.get('time_usage', {}).get('past30', 0)}m)",
        ]
        self.query_one("#device-details", Static).update("\n".join(details))

    def _sync_history_controls(self) -> None:
        for mode in ("day", "month", "year"):
            button = self.query_one(f"#btn-history-{mode}", Button)
            button.variant = "primary" if self.history_mode == mode else "default"

        day_view = self.history_mode == "day"
        self.query_one("#history-hours", Input).disabled = not day_view
        self.query_one("#btn-hours", Button).disabled = not day_view

    async def _fetch_available_monthly_history(self, now_local: datetime):
        """Fetch the monthly buckets in the device's retained 12-month window."""
        current_month = now_local.replace(
            day=1, hour=0, minute=0, second=0, microsecond=0
        )
        first_month = shift_months(current_month, -11)
        results = []
        for year in range(first_month.year, now_local.year + 1):
            year_start = datetime(year, 1, 1, tzinfo=self.device_tz)
            results.append(
                await self.device.get_energy_data(
                    EnergyDataInterval.Monthly,
                    year_start,
                    timezone=self.device_tz,
                )
            )

        records = {}
        for result in results:
            for entry in result.entries:
                data = entry.to_dict()
                timestamp = datetime.fromisoformat(
                    data["start_date_time"].replace("Z", "+00:00")
                ).astimezone(self.device_tz)
                if first_month <= timestamp <= now_local:
                    records[timestamp] = float(data.get("energy", 0) or 0)

        return first_month, records

    async def refresh_all_history_total(self) -> None:
        """Calculate the total from all monthly history currently retained by Tapo."""
        now_local = datetime.now(self.device_tz)
        try:
            _, records = await self._fetch_available_monthly_history(now_local)
            self.all_history_wh = sum(records.values()) if records else None
            self.all_history_last_refresh = now_local
        except Exception as err:
            # Keep the most recent valid total and avoid hammering the API
            # if the monthly-history request is temporarily unavailable.
            self.all_history_last_refresh = now_local
            self.query_one("#status-badge", Static).update(
                f"[bold red]All-history error: {err}[/]"
            )

    async def refresh_history_data(self) -> None:
        """Fetch the selected Tapo energy-history resolution."""
        now_local = datetime.now(self.device_tz)
        records = {}

        try:
            if self.history_mode == "day":
                # Hourly data accepts an inclusive range of device-local dates,
                # with no more than eight days between the endpoints.
                if self.hourly_hours > 0:
                    cutoff = now_local - timedelta(hours=self.hourly_hours)
                    requested_start = cutoff.date()
                else:
                    cutoff = None
                    requested_start = now_local.date() - timedelta(days=7)

                start_dt = datetime.combine(requested_start, time.min, tzinfo=self.device_tz)
                end_dt = datetime.combine(now_local.date(), time.min, tzinfo=self.device_tz)
                result = await self.device.get_energy_data(
                    EnergyDataInterval.Hourly,
                    start_dt,
                    end_dt,
                    timezone=self.device_tz,
                )
                results = [result]
                minimum_time = cutoff

            elif self.history_mode == "month":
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
                        await self.device.get_energy_data(
                            EnergyDataInterval.Daily,
                            cursor,
                            timezone=self.device_tz,
                        )
                    )
                    cursor = shift_months(cursor, 3)

            else:
                # The monthly view and All history share the same monthly records.
                minimum_time, monthly_records = await self._fetch_available_monthly_history(
                    now_local
                )
                self.all_history_wh = sum(monthly_records.values()) if monthly_records else None
                self.all_history_last_refresh = now_local
                records.update(monthly_records)

            if self.history_mode != "year":
                for result in results:
                    for entry in result.entries:
                        data = entry.to_dict()
                        timestamp = datetime.fromisoformat(
                            data["start_date_time"].replace("Z", "+00:00")
                        ).astimezone(self.device_tz)
                        energy_wh = float(data.get("energy", 0) or 0)
                        if timestamp <= now_local and (minimum_time is None or timestamp >= minimum_time):
                            records[timestamp] = energy_wh

            self.energy_history = sorted(records.items(), key=lambda item: item[0])
            self._update_history_display()
        except Exception as err:
            self.query_one("#status-badge", Static).update(
                f"[bold red]History error: {err}[/]"
            )

    def _update_history_display(self) -> None:
        if self.history_mode == "day":
            heading = (
                f"[bold]Hourly energy — Day view, last {self.hourly_hours}h[/]"
                if self.hourly_hours > 0
                else "[bold]Hourly energy — Day view, all returned history[/]"
            )
            label_format = "%m-%d %H:%M"
        elif self.history_mode == "month":
            heading = "[bold]Daily energy — Month view, last 3 calendar months[/]"
            label_format = "%m-%d"
        else:
            heading = "[bold]Monthly energy — Year view, last 12 calendar months[/]"
            label_format = "%b %Y"

        total_wh = sum(wh for _, wh in self.energy_history)
        total_cost = (total_wh / 1000.0) * RATE_PER_KWH
        bar_max_width = max(3, self.size.width - 48)
        lines = [heading, f"Total: {total_wh:.0f}Wh (${total_cost:.3f})"]

        if self.energy_history:
            max_wh = max((wh for _, wh in self.energy_history), default=0) or 1
            for timestamp, wh in reversed(self.energy_history):
                bar_len = max(1, int((wh / max_wh) * bar_max_width)) if wh > 0 else 0
                bar = "█" * bar_len
                cost = (wh / 1000.0) * RATE_PER_KWH
                timestamp_text = f"[cyan]{timestamp:{label_format}}[/]"
                value_text = f"{wh:.0f}Wh (${cost:.3f})"
                bar_text = f"[green]{bar:<{bar_max_width}}[/]"
                if self.history_values_left:
                    lines.append(f"{timestamp_text} {bar_text}")
                    lines.append(value_text)
                else:
                    lines.append(f"{timestamp_text} {bar_text} {wh:7.0f}Wh (${cost:.3f})")
        else:
            lines.append("[dim]No energy history returned for this period.[/]")

        self.query_one("#hourly-box", Static).update("\n".join(lines))

    def _window_label(self, sec: int) -> str:
        if sec == 0:
            return "All"
        return f"{sec // 60}m" if sec >= 60 else f"{sec}s"

    async def poll_device(self) -> None:
        try:
            if self.tick > 0 and self.tick % 12 == 0:
                await self.refresh_slow_data()
            if self.tick > 0 and self.tick % 60 == 0:
                await self.refresh_history_data()

            now_local = datetime.now(self.device_tz)
            if (
                self.all_history_last_refresh is None
                or now_local - self.all_history_last_refresh >= timedelta(hours=1)
            ):
                await self.refresh_all_history_total()

            meter = (await self.device.get_energy_meter_data()).to_dict()
            usage = (await self.device.get_energy_usage()).to_dict()

            watts = meter.get("power_mw", 0) / 1000.0
            volts = meter.get("voltage_mv", 0) / 1000.0
            amps = meter.get("current_ma", 0) / 1000.0
            va = volts * amps
            pf = min(watts / va, 1.0) if va > 0 else 0.0
            since_restart_wh = meter.get("energy_mwh", 0) / 1000.0

            today_wh = usage.get("today_energy", 0)
            month_wh = usage.get("month_energy", 0)
            today_min = usage.get("today_runtime", 0)
            cost_hr = (watts / 1000.0) * RATE_PER_KWH
            today_cost = (today_wh / 1000.0) * RATE_PER_KWH
            month_cost = (month_wh / 1000.0) * RATE_PER_KWH
            run_cost = (since_restart_wh / 1000.0) * RATE_PER_KWH
            all_history_cost = (
                (self.all_history_wh / 1000.0) * RATE_PER_KWH
                if self.all_history_wh is not None
                else None
            )
            currency = "$"

            now_ts = datetime.now().timestamp()
            self.history.append((now_ts, watts))
            self.stats["max_w"] = max(self.stats["max_w"], watts)
            self.stats["max_a"] = max(self.stats["max_a"], amps)
            if volts > 0:
                self.stats["min_v"] = min(self.stats["min_v"], volts)
                self.stats["max_v"] = max(self.stats["max_v"], volts)

            is_on = self.info.get("device_on", True)
            btn_toggle = self.query_one("#btn-toggle", Button)
            btn_toggle.label = "Plug: ON" if is_on else "Plug: OFF"
            btn_toggle.variant = "success" if is_on else "error"

            self.query_one("#status-badge", Static).update(
                f"{self.info.get('nickname')} | IP: {IP} | "
                f"{self.info.get('rssi')}dBm | {datetime.now():%H:%M:%S} | "
                f"Up: {format_duration(self.info.get('on_time', 0))}"
            )

            all_history_text = (
                f"{self.all_history_wh:.2f}Wh ({currency}{all_history_cost:.3f})"
                if self.all_history_wh is not None
                else "Loading..."
            )
            telem_text = (
                f"[bold green]Power:[/] {watts:6.2f}W  [bold cyan]Volt:[/] {volts:6.2f}V  [bold yellow]Curr:[/] {amps:5.3f}A  "
                f"[bold]VA:[/] {va:6.2f}  [bold]PF:[/] {pf:4.2f}  [bold magenta]Rate:[/] {currency}{cost_hr:.3f}/h\n"
                f"[bold]Today:[/] {today_wh}Wh ({currency}{today_cost:.3f}, {today_min}m)  |  "
                f"[bold]Month:[/] {month_wh}Wh ({currency}{month_cost:.3f})  |  "
                f"[bold]Run:[/] {since_restart_wh:.2f}Wh ({currency}{run_cost:.3f})  |  "
                f"[bold]All history:[/] {all_history_text}"
            )
            self.query_one("#telemetry-grid", Static).update(telem_text)

            win_sec = self.window_options[self.win_idx]
            if win_sec > 0:
                filtered = [w for ts, w in self.history if now_ts - ts <= win_sec]
            else:
                filtered = [w for _, w in self.history]

            graph_width = max(20, self.size.width - 6)
            spark = make_sparkline(filtered, width=graph_width)
            min_h = min(filtered) if filtered else 0.0
            max_h = max(filtered) if filtered else 0.0
            min_v_disp = self.stats["min_v"] if self.stats["min_v"] != float("inf") else 0.0

            graph_text = (
                f"[bold green]{spark}[/]\n"
                f"Win({self._window_label(win_sec)}, {len(filtered)}pts): [cyan]{min_h:.1f}W[/]–[yellow]{max_h:.1f}W[/] | "
                f"Peaks: [bold yellow]{self.stats['max_w']:.1f}W[/] / [bold yellow]{self.stats['max_a']:.3f}A[/] | "
                f"V: [cyan]{min_v_disp:.1f}–{self.stats['max_v']:.1f}V[/]"
            )
            self.query_one("#graph-box", Static).update(graph_text)

            self._update_history_display()
            self.tick += 1

        except (RuntimeError, ValueError, OSError) as err:
            self.query_one("#status-badge", Static).update(f"[bold red]Err: {err}[/]")

    async def on_input_submitted(self, event: Input.Submitted) -> None:
        if event.input.id == "history-hours" and self.history_mode == "day":
            await self.apply_hourly_hours()

    async def apply_hourly_hours(self) -> None:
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

        self.hourly_hours = hours
        self.query_one("#btn-hours", Button).label = "…"
        await self.refresh_history_data()
        self.query_one("#btn-hours", Button).label = "✓"
    async def on_button_pressed(self, event: Button.Pressed) -> None:
        if event.button.id == "btn-toggle":
            await self.action_toggle_relay()
        elif event.button.id == "btn-poll":
            await self.action_cycle_poll()
        elif event.button.id == "btn-win":
            await self.action_cycle_window()
        elif event.button.id == "btn-hours":
            await self.apply_hourly_hours()
        elif event.button.id == "btn-history-values":
            self.history_values_left = not self.history_values_left
            event.button.label = "Wh/$:L" if self.history_values_left else "Wh/$:R"
            self._update_history_display()
        elif event.button.id == "btn-view-live":
            self._show_view("live")
        elif event.button.id == "btn-view-info":
            self._show_view("info")
        elif event.button.id in {"btn-history-day", "btn-history-month", "btn-history-year"}:
            await self.action_select_history_mode(event.button.id.removeprefix("btn-history-"))
        elif event.button.id == "btn-reset":
            await self.action_reset_peaks()
        elif event.button.id == "btn-quit":
            self.exit()

        self.set_focus(None)

    def _show_view(self, view: str) -> None:
        show_live = view == "live"
        self.query_one("#live-view").display = show_live
        self.query_one("#info-view").display = not show_live
        self.query_one("#btn-view-live", Button).variant = (
            "primary" if show_live else "default"
        )
        self.query_one("#btn-view-info", Button).variant = (
            "default" if show_live else "primary"
        )

    async def action_select_history_mode(self, mode: str) -> None:
        if mode not in {"day", "month", "year"}:
            return
        self.history_mode = mode
        self._sync_history_controls()
        self.query_one("#status-badge", Static).update(f"Loading {mode} energy history...")
        await self.refresh_history_data()

    async def action_toggle_relay(self) -> None:
        if self.info.get("device_on", True):
            await self.device.off()
        else:
            await self.device.on()
        await self.refresh_slow_data()
        await self.poll_device()

    async def action_cycle_poll(self) -> None:
        self.poll_idx = (self.poll_idx + 1) % len(self.poll_intervals)
        new_sec = self.poll_intervals[self.poll_idx]
        self.query_one("#btn-poll", Button).label = f"Poll: {new_sec}s"
        self.poll_timer.stop()
        self.poll_timer = self.set_interval(new_sec, self.poll_device)

    async def action_cycle_window(self) -> None:
        self.win_idx = (self.win_idx + 1) % len(self.window_options)
        lbl = self._window_label(self.window_options[self.win_idx])
        self.query_one("#btn-win", Button).label = f"Win: {lbl}"
        await self.poll_device()

    async def action_reset_peaks(self) -> None:
        self.stats = {"max_w": 0.0, "max_a": 0.0, "min_v": float("inf"), "max_v": 0.0}
        self.history.clear()
        await self.poll_device()


async def start():
    email = input("login: ")
    password = getpass.getpass("password: ")

    client = ApiClient(email, password)
    device = await client.p110(IP)
    tz_info = await device.get_timezone()

    app = TapoMonitorApp(device, tz_info.timezone)
    await app.run_async()


if __name__ == "__main__":
    asyncio.run(start())