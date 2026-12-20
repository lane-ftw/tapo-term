# Tapo Terminal Power Monitor

A terminal based dashboard for monitoring and controlling Tapo P110(M)/P115(M) smart plugs over your local network. <br>
![All Plugs](All_Plugs.png)
![Per Plug](Per_Plug.png)





This project uses [tapo](https://github.com/mihai-dinculescu/tapo) for local communication with Tapo devices. <br>
[tapo](https://github.com/mihai-dinculescu/tapo) also provides a way to [set up devices without creating a TP-Link account](https://github.com/mihai-dinculescu/tapo/blob/main/tapo-py/examples/tapo_setup_bluetooth.py). <br>
No separate logging or database is required. Historical energy data is retrieved directly from the Plug. <br>

<details>
<summary>Installation</summary>

### Requirements

- Python (for running from source)
- TP-Link Tapo P110 / P110M / P115 / P115M smart plugs
- Plug on your LAN

### PyPI

```bash
pip install tapo-term
```

For browser mode (`--serve`):

```bash
pip install "tapo-term[web]"
```

### Prebuilt executable

Download the executable for your operating system from GitHub Releases and run it. No separate Python installation or dependency installation is required.

### Running from source

Clone the repository and enter its directory.

Create a virtual environment:

```bash
python -m venv .venv
```

Activate it:

**Windows**
```powershell
.venv\Scripts\activate
```

**Linux**
```bash
source .venv/bin/activate
```

Install the project and its dependencies:

```bash
python -m pip install .
```

To enable `--serve` (browser mode), install the `web` extra:

```bash
python -m pip install ".[web]"
```

Or, if `tapo-term` is already installed:

```bash
python -m pip install textual-serve
```

### Running

```bash
tapo-term
```

The application will prompt for your login credentials.

To serve the app in a browser instead of the terminal:

```bash
tapo-term --serve
```

Web mode requires `TAPO_USERNAME` and `TAPO_PASSWORD` to be set beforehand.

</details>

<details>
<summary>Configuration</summary>

The app creates `config.toml` automatically on first launch.

The file is created beside the application or executable when writable. Otherwise, it is created in the current user's standard config directory.

To open the settings file in your default editor:

```bash
tapo-term --config
```

To create or open `config.toml` in a specific directory (opens it in your editor, then exits):

```bash
tapo-term --config "/path/to/folder"
```
Add an entry for each plug:

```toml
plugs = [
    { ip = "X.X.X.X" },
    { ip = "Y.Y.Y.Y" },
]

[app]
rate_per_kwh = 0.2000 # Cost per kWh, used for the $ figures.
poll_timeout_s = 10 # Seconds to wait for one plug to answer a poll before marking it offline.
offline_retry_s = 10 # Seconds between retry attempts while a plug is offline or waiting for NTP.
more_button_width = 8 # Width of the "More" dropdown button when tabs overflow.
theme = "custom" # Default theme, "textual-dark", "dracula", whatever.
history_hours = 0 # Default number of hours to look back in the Day view (0 = all available history).
history_max_points = 86400 # Maximum number of live samples kept per plug.
show_footer = true # Show the keyboard shortcut bar when the application starts.
history_only = false # Start plug views in history only mode, hiding live telemetry and graph.
```

To skip the credential prompt, set your environment variables beforehand:

**Windows (PowerShell)**
```powershell
$Env:TAPO_USERNAME = "<your username>"
$Env:TAPO_PASSWORD = "<your password>"
```

**Linux / macOS**
```bash
export TAPO_USERNAME="<your username>"
export TAPO_PASSWORD="<your password>"
```

- Polling intervals on the `All Plugs` page are independent of the individual plug pages.
- Offline plugs, and plugs waiting for NTP time sync, are retried every `offline_retry_s` seconds (default 10), independent of the configured poll interval.
- Setting the device's name in `Device Info` saves the name directly to the plug (rejects empty names and names exceeding 128 UTF-8 bytes).

### Graph and history display

These settings are under `[graph]` in `config.toml`:

```toml
[graph]
style = "braille"                 # Per Plug "blocks" or "braille"
dashboard_style = "braille"       # All Plugs graphs: "blocks" or "braille"
height_braille = 4                # Number of text rows the detail graph should occupy
height_blocks = 4
reverse = true                    # True = newest sample on the left
history_bar_char = "⣿"            # Fill character for Day/Month/Year history bars
use_custom_colors = false         # Use custom_graph_colors instead of theme colors
blocks = "▁▂▃▄▅▆▇█"
```

- `history_bar_char` can be any single width-1 character.
- The `blocks` graph uses an 8 step bottom up ramp defined by the `blocks` string.

### Theme

```toml
[app]
theme = "custom"   # or "textual-dark", "dracula", whatever
```

- The `custom` theme is defined under `[themes.custom]` in `config.toml`. Edit it there to change colors.
- `custom_graph_colors` under `[graph]` is the gradient used by the graphs when `use_custom_colors` is true. Otherwise the gradient is derived from the active theme.

### Web

```toml
[web]
host = "127.0.0.1"   # Bind address. 
port = 8000          # Port to listen on.
public_url = ""      # Public URL when served behind a reverse proxy ("" = none).
title = "Tapo Terminal Power Monitor"  # Browser tab title before the app sets its own.
```

- One app instance is created per visitor (handled by `textual-serve`).
- Set `public_url` only when serving behind a reverse proxy so links and redirects use the external URL.

### Logging (off by default)

```bash
# TAPO_LOG        Log file path OR 1/true/yes (=> tapo_term.log beside the application).
#                 Unset = silent.   e.g. $Env:TAPO_LOG = "C:\logs\tapo.log"
#                                        $Env:TAPO_LOG = "1"
# TAPO_LOG_LEVEL  DEBUG|INFO|WARNING|ERROR|CRITICAL (default WARNING, needs TAPO_LOG).
#                 e.g. $Env:TAPO_LOG_LEVEL = "DEBUG"
```

**Windows (PowerShell)**
```powershell
$Env:TAPO_LOG = "1"
$Env:TAPO_LOG_LEVEL = "DEBUG"
```

**Linux / macOS**
```bash
export TAPO_LOG=1
export TAPO_LOG_LEVEL=DEBUG
```

### Tab Overflow

If you have more plugs than terminal width, the top navigation bar will collapse the extra plugs into a **More** dropdown menu.

```toml
[app]
more_button_width = 8    # Width of the "More" dropdown button when tabs overflow
```

</details>

<details>
<summary>Web</summary>

Serve the dashboard in a browser using [`textual-serve`](https://github.com/Textualize/textual-serve). Each visitor gets their own independent app instance.

### Requirements

- `tapo-term` installed with the `web` extra: `pip install "tapo-term[web]"`
- `TAPO_USERNAME` and `TAPO_PASSWORD` set in the environment.

### Running

```bash
tapo-term --serve
```

Then open `http://127.0.0.1:8000` in your browser.

**Windows (PowerShell)**
```powershell
$Env:TAPO_USERNAME = "<your username>"
$Env:TAPO_PASSWORD = "<your password>"
tapo-term --serve
```

**Linux / macOS**
```bash
export TAPO_USERNAME="<your username>"
export TAPO_PASSWORD="<your password>"
tapo-term --serve
```

### Configuration

Listen address, port, title, and reverse-proxy URL are configured under `[web]` in `config.toml`:

```toml
[web]
host = "127.0.0.1"   # Keep on loopback unless a reverse proxy or VPN is in front.
port = 8000
public_url = ""      # Set when behind a reverse proxy.
title = "Tapo Terminal Power Monitor"
```

- Set `public_url` to the external URL when serving behind a reverse proxy.

### Notes

- `--serve` does not run the terminal UI; it hands off to `textual-serve`, which spawns a fresh `tapo-term` process per visitor.
- `--serve` requires the optional `textual-serve` package. The import is lazy, so people who never use `--serve` don't need it installed.

</details>

<details>
<summary>Keyboard shortcuts</summary>

| Key | Action | Footer label |
| --- | --- | --- |
| `p` | Cycle polling interval | Poll |
| `r` | Cycle graph time range | Range |
| `g` | Toggle graph style (blocks / braille) | Graph |
| `c` | Clear history and peak values | Clear |
| `d` | Reverse graph direction | Dir |
| `q` | Quit | Quit |
| `f` | Toggle the footer | Footer |
| `h` | Toggle history only mode | History |
| `←` / `→` | Previous / next tab | Arrows |
| `a` | Show All Plugs dashboard | All Plugs |
| `1`–`9`, `0` | Select plug tabs 1–10 | Hidden by default |
| `t` | Toggle the plug relay on/off (disabled by default) | Toggle |

- Keyboard bindings are configured under `[bindings]` in `config.toml`. Set a binding to `""` to disable it.
- Under `[bindings]`, `show = false` hides a shortcut from the footer without disabling the key. Numbered plug shortcuts (`select_plug_1` … `select_plug_10`) are hidden from the footer by default.
- `t` (toggle relay) is disabled by default. Set the `key` field in the `toggle_relay` binding to `"t"` under `[bindings]` in `config.toml`:

    toggle_relay = { key = "t", show = false, label = "Toggle" }

  THERE IS NO SAFETY, it turns the relay off with one button press.

</details>


## Notes

- **PLUG ON/OFF REQUIRES A DOUBLE CLICK**
- Tested on P110M running firmware `1.4.4`.
- Even when provisioned locally with [tapo](https://github.com/mihai-dinculescu/tapo), the plug still reaches out to `security.iot.i.tplinkcloud.com`. Block that shit.
- `get_device_usage()` can return `-1601` (`TIME_ERROR`) if the plug cannot synchronize its clock with an NTP server. The app will display `Waiting for NTP time sync...` and retry every `offline_retry_s` seconds.
- If a plug is offline or fails to connect at startup, it will show up as `OFFLINE`. Offline plugs are retried automatically every `offline_retry_s` seconds. The **Reconnect** button on the dashboard attempts every currently offline plug once, immediately, without waiting for the next scheduled retry.
- If you like this check out [btop](https://github.com/aristocratos/btop)

## License

GPLv3