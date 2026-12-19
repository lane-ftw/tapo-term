# Tapo Terminal Power Monitor

A terminal based dashboard for monitoring and controlling Tapo P110(M)/P115(M) smart plugs over your local network. <br>
<img width="1020" height="218" alt="pic" src="https://github.com/user-attachments/assets/404979bc-b2e1-4dd7-a6d9-86146b1b0a1c" />
<img width="1017" height="441" alt="pic2" src="https://github.com/user-attachments/assets/01f22320-8ba8-4879-875f-6a490f2b71e7" />




This project uses [tapo](https://github.com/mihai-dinculescu/tapo) for local communication with Tapo devices. <br>
[tapo](https://github.com/mihai-dinculescu/tapo) also provides a way to [set up devices without creating a TP-Link account](https://github.com/mihai-dinculescu/tapo/blob/main/tapo-py/examples/tapo_setup_bluetooth.py). <br>
No separate logging or database is required. Historical energy data is retrieved directly from the Plug. <br>

<details>
<summary>Installation</summary>

### Requirements

- Python (for running from source)
- TP-Link Tapo P110 / P110M / P115 / P115M smart plugs
- Plug on your LAN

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

### Running

```bash
tapo-term
```

The application will prompt for your login credentials.

### One-file version

The repository also includes `tapo-term-standalone.py`, a one file version that does not use `config.toml`.

It still requires Python and the dependencies above. It's settings are edited directly in the Python file.

Run it with:

```bash
python tapo-term-standalone.py
```

</details>


<details>
<summary>Configuration</summary>

The config based version creates `config.toml` automatically on first launch.

The file is created beside the application or executable when writable. Otherwise, it is created in the current user's standard config directory.

To open the settings file in your default editor:

```bash
tapo-term --config
```

To create or open `config.toml` in a specific directory:

```bash
tapo-term --config "C:\path\to\folder"
```

Add an entry for each plug:

```toml
plugs = [
    { ip = "X.X.X.X" },
    { ip = "Y.Y.Y.Y" },
]

[app]
rate_per_kwh = 0.2000
poll_timeout_s = 10
more_button_width = 8
theme = "custom"
history_hours = 0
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
- Setting the device's name in `Device Info` saves the name directly to the plug (rejects empty names and names exceeding 128 UTF-8 bytes).

### Graph and history display

These settings are under `[graph]` in `config.toml`:

```toml
[graph]
style = "braille"                 # "blocks" or "braille"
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

The selected theme is set under `[app]`:

```toml
[app]
theme = "custom"   # or "textual-dark", "dracula", whatever
```

- The `custom` theme is defined under `[themes.custom]` in `config.toml`. Edit it there to change colors.
- `custom_graph_colors` under `[graph]` is the gradient used by the graphs when `use_custom_colors` is true. Otherwise the gradient is derived from the active theme.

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
| `h` | Toggle history <img width="1017" height="441" alt="pic2" src="https://github.com/user-attachments/assets/a71972a9-79f6-4fc3-a2eb-a1af4fb338c1" />
<img width="1020" height="218" alt="pic" src="https://github.com/user-attachments/assets/588fda0d-74b4-49da-be40-97cc7295e56d" />
only mode | History |
| `←` / `→` | Previous / next tab | Arrows |
| `a` | Show All Plugs dashboard | All Plugs |
| `1`–`9`, `0` | Select plug tabs 1–10 | Hidden by default |
| `t` | Toggle the plug relay on/off (disabled by default) | Toggle |

- Keyboard bindings are configured under `[bindings]` in `config.toml`. Set a binding to `""` to disable it.
- The `[footer]` section controls which shortcuts are displayed. These settings do not disable the keys. Numbered plug shortcuts are hidden by default with `plug_numbers = false`.
- `t` (toggle relay) is disabled by default. Set `toggle_relay = "t"` under `[bindings]` in `config.toml` to enable it. THERE IS NO SAFETY, it turns the relay off with one button press.

</details>


## Notes

- **PLUG ON/OFF REQUIRES A DOUBLE CLICK**
- Tested on P110M running firmware `1.4.4`.
- Even when provisioned locally with [tapo](https://github.com/mihai-dinculescu/tapo), the plug still reaches out to `security.iot.i.tplinkcloud.com`. Block that shit.
- `get_device_usage()` can return `-1601` (`TIME_ERROR`) if the plug cannot synchronize its clock with an NTP server. The app will display `Waiting for NTP time sync...` and automatically retry (once every poll interval) until the plug recovers.
- If a plug is offline or fails to connect at startup, it will show up as `OFFLINE`. You can click the **Reconnect** button on the dashboard to try connecting to it again.
- If a plug goes offline while the app is running, it will attempt to reconnect automatically in the background (once every poll interval).
- If you like this check out [btop](https://github.com/aristocratos/btop)

## License

GPLv3