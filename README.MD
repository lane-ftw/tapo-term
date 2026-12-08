# Tapo Terminal Power Monitor

A terminal based dashboard for monitoring and controlling Tapo P110(M) smart plugs over your local network. <br>


![pic](pic.png)

This project uses [tapo](https://github.com/mihai-dinculescu/tapo) for local communication with Tapo devices.<br>
[tapo](https://github.com/mihai-dinculescu/tapo) also provides a way to [set up devices without creating a TP-Link account.](https://github.com/mihai-dinculescu/tapo/blob/main/tapo-py/examples/tapo_setup_bluetooth.py)  </br>
No separate logging or database is required. Historical energy data is retrieved directly from the Tapo plug. <br>


<details>
<summary>Installation</summary>

### Requirements

- Python
- TP-Link Tapo P110 / P110M smart plug
- Local network connectivity to the plug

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

### Configuration

Edit the values near the top of `tapo-term.py`:

```python
IP = "x.x.x.x"
RATE_PER_KWH = 0.2000
```

### Running

```bash
python tapo-term.py
```

The application will prompt for your login credentials.

</details>
<details>
<summary>Hotkeys</summary>


| Key | Action |
|---|---|
| T | Toggle plug |
| P | Change polling interval |
| W | Change graph time window |
| R | Reset peak statistics |
| Q | Quit |
</details>

##  Notes
**WIP** </br>
Multi plug support is next.<br>
Tested on a P110M running 1.4.4.<br>
Even when provisioned with [tapo](https://github.com/mihai-dinculescu/tapo) the plug still reaches out to `security.iot.i.tplinkcloud.com` block that shit. Haven't inspected what it's doing yet.<br>
`get_device_usage()` can return `-1601` (`TIME_ERROR`) if the plug cannot synchronize its clock with an NTP server.
## License

GPLv3
