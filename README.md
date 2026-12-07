# IPChanger

A cross-platform Python tool (Windows, Linux, macOS) that automatically rotates your Tor exit IP address every minute while browsing in **Google Chrome** or **Tor Browser**.

![IPChanger Screenshot](img/screenshot.png)

## Features

- **Browser selection**: Choose between **Google Chrome** (routed through a bundled/local Tor proxy) or **Tor Browser** on startup.
- **Auto IP rotation**: Automatically requests a new Tor exit node every **60 seconds** (customizable with `-i`).
- **Auto-start Tor**: Automatically starts the local Tor daemon (`tor/tor/tor.exe` or system `tor`) and waits until Tor reaches `100%` bootstrap.
- **DNS leak protection**: Uses `socks5h://` for IP checks and launches Chrome with `--host-resolver-rules` and an isolated profile (`chrome-tor-profile/`) so traffic and DNS stay inside Tor without affecting your normal Chrome windows.
- **Optional camera & microphone blocking (locked via browser policy)**: Optionally block and lock camera and microphone access so users cannot re-enable or allow them in browser settings — using **Google Chrome** managed policies (`VideoCaptureAllowed=0`, `AudioCaptureAllowed=0`, plus `Default/Preferences` and `--deny-permission-prompts`) and **Tor Browser** enterprise policies (`distribution/policies.json` with `Locked: true`, plus `user.js`). Controlled via the interactive startup prompt or `--block-media`, and cleanly unlocked/reverted when disabled.
- **Optional ad & tracker blocking**: Optionally block ads, pop-ups, and trackers via `--block-ads` or the startup prompt — in **Google Chrome** using a built-in local ad-blocking SOCKS5 proxy chained to Tor (160+ ad/tracker/popunder domains + optional `adblock-domains.txt`, plus Chrome's intrusive ad/popup settings), and in **Tor Browser** via `distribution/policies.json` (`WebsiteFilter`, `EnableTrackingProtection`, and `PopupBlocking`).
- **Rate-limit & error handling**: Respects Tor's 10-second `NEWNYM` cooldown, validates returned IP addresses, and supports manual rotation or Python library imports.

---

## How It Works

1. **Choose a browser**:
   - **Google Chrome mode (`1` / `--browser chrome`)**: Connects to standalone Tor on SOCKS port `9050` and ControlPort `9051` (automatically starting `tor/tor/tor.exe` if it is not already running). Launches an isolated Google Chrome window configured with:
     - `--proxy-server=socks5://127.0.0.1:9050`
     - `--host-resolver-rules=MAP * ~NOTFOUND , EXCLUDE 127.0.0.1`
     - `--user-data-dir=./chrome-tor-profile`
   - **Tor Browser mode (`2` / `--browser tor`)**: Connects to Tor Browser's built-in Tor proxy on SOCKS port `9150` and ControlPort `9151` (launching Tor Browser automatically if installed and not yet open).
2. **Verify current IP**: Sends a request through the Tor SOCKS5h proxy (`socks5h://127.0.0.1:<port>`) to `https://icanhazip.com` and validates the IP address.
3. **Rotate IP automatically**: Every 60 seconds (or whenever you press **Enter** in `--manual` mode), `IPChanger.py` authenticates with Tor's ControlPort via `stem` and sends `SIGNAL NEWNYM`, requesting a fresh Tor circuit. It repeats until Tor assigns a genuinely different exit IP and logs `Old IP -> New IP` with a timestamp.

> **Note:** Only traffic routed through the launched Tor-proxied Chrome window or Tor Browser uses the rotating Tor IP. Your other system applications and normal Chrome windows keep your regular IP. After an IP change, refresh the page or open a new tab so Chrome opens a fresh connection on the new circuit.

---

## Installation

### 1. Install Python dependencies

```bash
pip install -r requirements.txt
```

Dependencies installed:
- `requests[socks]` (`requests` + `PySocks`)
- `stem`
- `fake-useragent`
- `colorama`

### 2. Set up Tor (choose one)

- **Windows (Bundled Tor Expert Bundle — used by Chrome mode):**
  Download the **Tor Expert Bundle** from https://www.torproject.org/download/tor/ (or EFF mirror https://tor.eff.org/dist/torbrowser/) and extract it into a `tor/` folder inside this project so that `tor/tor/tor.exe` exists. `IPChanger.py` will start and configure it automatically.
- **Tor Browser (used by Tor Browser mode):**
  Install **Tor Browser** from https://www.torproject.org/download/. When you choose option `2`, `IPChanger.py` connects to Tor Browser's ControlPort (`9151`).
- **Linux / macOS (System Tor):**
  ```bash
  sudo apt install tor   # Debian/Ubuntu
  ```
  `IPChanger.py` can launch `tor` from your `PATH` automatically, or connect to an already-running Tor service with `ControlPort 9051` and `CookieAuthentication 1` in `/etc/tor/torrc`.

---

## Usage

### Interactive mode (choose Chrome or Tor Browser, auto-rotate every 60s)

```bash
python IPChanger.py
```

You will be prompted to select a browser:

```text
  Choose which browser to change IP for:
    [1] Google Chrome (via bundled Tor proxy)
    [2] Tor Browser   (via Tor Browser ControlPort 9151)

  Select browser [1/2]:

  Block camera and microphone access in Google Chrome? [y/N]:

  Block ads and trackers in Google Chrome? [y/N]:
```

### Command-line options

```bash
# Open Google Chrome via Tor and auto-rotate IP every 60 seconds
python IPChanger.py --browser chrome

# Open Google Chrome via Tor with camera, microphone, and ads blocked
python IPChanger.py --browser chrome --block-media --block-ads

# Connect to Tor Browser and auto-rotate IP every 60 seconds
python IPChanger.py --browser tor

# Open Tor Browser with camera, microphone, and ads blocked
python IPChanger.py --browser tor --block-media --block-ads

# Explicitly allow default camera/microphone or ad behavior without prompting
python IPChanger.py --allow-media --allow-ads

# Custom rotation interval (e.g. every 30 seconds; minimum is 10s)
python IPChanger.py --browser chrome -i 30

# Manual mode (press Enter whenever you want a new IP)
python IPChanger.py --browser chrome --manual

# Rotate Tor IP every 60 seconds without opening a browser window
python IPChanger.py --no-chrome

# Change Tor IP once and exit
python IPChanger.py --once

# Stop the background Tor daemon
python IPChanger.py --stop-tor
```

Run `python IPChanger.py --help` to see all options (`--block-media`, `--allow-media`, `--block-ads`, `--allow-ads`, `--control-port`, `--socks-port`, `--password`, `--url`, `--no-auto-start`).

> **Tip:** To block additional custom ad or tracker domains, create an `adblock-domains.txt` file (one domain per line, `#` for comments, or hosts-file format like `0.0.0.0 ads.example.com`) next to `IPChanger.py` / `IPChanger.exe`.

### Run as a standalone Windows `.exe`

A self-contained executable (`dist/IPChanger.exe`, bundling Python, dependencies, and `tor.exe`) can be run directly by double-clicking it or from PowerShell without installing Python or Tor separately:

```powershell
.\dist\IPChanger.exe
```

To rebuild `dist/IPChanger.exe` yourself:

```powershell
pip install pyinstaller
python -m PyInstaller --onefile --console --clean --name IPChanger --icon img\icon.ico --add-binary "tor\tor\tor.exe;tor" --collect-data stem --collect-data fake_useragent --collect-data certifi --exclude-module tkinter --exclude-module unittest --exclude-module pydoc --exclude-module PIL --exclude-module lxml --exclude-module reportlab IPChanger.py
```

### Use as a Python library

```python
import IPChanger

oldip, newip = IPChanger.getNewIP(display=True)
print(f'Old IP: {oldip} | New IP: {newip}')
```

---

## Author & License

- **Maintainer / Modifications:** yahongie2014 (<a.saeed@null.net>), Copyright © 2026
- **License:** Released under the **GNU General Public License v3.0 (GPL-3.0)** — see [LICENSE](LICENSE) for full terms.
