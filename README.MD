# Tapo Terminal Power Monitor

A terminal based dashboard for monitoring and controlling Tapo P110(M) smart plugs over your local network. <br>
![All Plugs](pic2.png)
![Per Plug](pic.png)


This project uses [tapo](https://github.com/mihai-dinculescu/tapo) for local communication with Tapo devices. <br>
[tapo](https://github.com/mihai-dinculescu/tapo) also provides a way to [set up devices without creating a TP-Link account](https://github.com/mihai-dinculescu/tapo/blob/main/tapo-py/examples/tapo_setup_bluetooth.py). <br>
No separate logging or database is required. Historical energy data is retrieved directly from the Plug. <br>

<details>
<summary>Installation</summary>

### Requirements

- Python
- TP-Link Tapo P110 / P110M smart plugs
- Plug on your LAN

### Setup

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

Install dependencies:

```bash
pip install -r requirements.txt
```

### Running

```bash
python tapo-term.py
```

The application will prompt for your login credentials.

</details>
<details>
<summary>Configuration</summary>

Edit the values near the top of `tapo-term.py`:

```python
PLUGS = [
    {"ip": "X.X.X.X"},
    {"ip": "X.X.X.X"},
]

RATE_PER_KWH = 0.2000
```

Add an entry for each plug.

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

</details>

## Notes

- **PLUG ON/OFF REQUIRES A DOUBLE CLICK**
- Tested on P110M running firmware `1.4.4`.
- Even when provisioned locally with [tapo](https://github.com/mihai-dinculescu/tapo), the plug still reaches out to `security.iot.i.tplinkcloud.com`. Block that shit.
- `get_device_usage()` can return `-1601` (`TIME_ERROR`) if the plug cannot synchronize its clock with an NTP server (keep outbound UDP port `123` open if you isolate the plug from WAN).

## License

GPLv3