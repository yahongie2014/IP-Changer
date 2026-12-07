# IPChanger.py
# Copyright (C) 2026 yahongie2014 <a.saeed@null.net>
# Modified from original IPChanger (https://github.com/hevnsnt/IPChanger)
# Released under GNU General Public License v3.0 (see LICENSE)
#
# Usage:
#   python IPChanger.py                 # Choose Chrome or Tor Browser, auto-change IP every 60s
#   python IPChanger.py --browser chrome
#   python IPChanger.py --browser tor
#   python IPChanger.py -i 30           # Auto-change IP every 30s
#   python IPChanger.py --manual        # Press Enter to change IP manually
#   python IPChanger.py --once          # Change Tor IP once and exit
#   python IPChanger.py --stop-tor      # Stop the local Tor daemon
#
# Or as a library:
#   import IPChanger
#   oldip, newip = IPChanger.getNewIP(display=True)

import argparse
from datetime import datetime
import ipaddress
import os
from pathlib import Path
import re
import shutil
from signal import SIGINT, signal
import subprocess
import sys
from time import monotonic, sleep

import requests
from colorama import Fore, Style, init
from fake_useragent import UserAgent
from stem import ControllerError, Signal, SocketError
from stem.connection import AuthenticationFailure
from stem.control import Controller

init()

###########################Basic Setup########################################
IS_FROZEN = getattr(sys, 'frozen', False)
BASE_DIR = Path(sys.executable).resolve().parent if IS_FROZEN else Path(__file__).resolve().parent
BUNDLE_DIR = Path(getattr(sys, '_MEIPASS', BASE_DIR))
RUNTIME_DIR = (
    Path(os.environ.get('LOCALAPPDATA', str(BASE_DIR))) / 'IPChanger'
    if IS_FROZEN
    else BASE_DIR
)
toraddress = '127.0.0.1'
torsocksport = 9050
torport = 9051
torpassword = ''
proxies = {
    'http': f'socks5h://{toraddress}:{torsocksport}',
    'https': f'socks5h://{toraddress}:{torsocksport}',
}  # This is for the local TOR proxy (socks5h resolves DNS via TOR)
IPCheckURL = 'https://icanhazip.com'  # URL to determine IP address
NEWNYM_WAIT_SECONDS = 10.0
DEFAULT_INTERVAL_SECONDS = 60.0
##############################################################################

_last_newnym = 0.0


class TorControllerError(RuntimeError):
    """Raised when communicating with the local Tor ControlPort fails."""


def _configure_ports(control_port, socks_port):
    global torport, torsocksport
    torport = control_port
    torsocksport = socks_port
    proxies['http'] = f'socks5h://{toraddress}:{socks_port}'
    proxies['https'] = f'socks5h://{toraddress}:{socks_port}'


def find_tor_executable():
    candidates = [
        BASE_DIR / 'tor' / 'tor' / 'tor.exe',
        BASE_DIR / 'tor' / 'tor.exe',
        BASE_DIR / 'tor' / 'tor' / 'tor',
    ]
    for path in candidates:
        if path.is_file():
            return path

    bundled_tor = BUNDLE_DIR / 'tor' / 'tor.exe'
    if IS_FROZEN and bundled_tor.is_file():
        cached_tor = RUNTIME_DIR / 'tor' / 'tor.exe'
        if not cached_tor.is_file() or cached_tor.stat().st_size != bundled_tor.stat().st_size:
            cached_tor.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(bundled_tor, cached_tor)
        return cached_tor

    found = shutil.which('tor')
    return Path(found) if found else None


def find_chrome_executable():
    candidates = []
    if sys.platform == 'win32':
        for env_var in ('PROGRAMFILES', 'PROGRAMFILES(X86)', 'LOCALAPPDATA'):
            root = os.environ.get(env_var)
            if root:
                candidates.append(Path(root) / 'Google' / 'Chrome' / 'Application' / 'chrome.exe')
        for name in ('chrome.exe', 'chrome'):
            found = shutil.which(name)
            if found:
                candidates.append(Path(found))
    elif sys.platform == 'darwin':
        candidates.append(Path('/Applications/Google Chrome.app/Contents/MacOS/Google Chrome'))
    else:
        for name in ('google-chrome', 'google-chrome-stable', 'chromium', 'chromium-browser'):
            found = shutil.which(name)
            if found:
                candidates.append(Path(found))

    for path in candidates:
        if path.is_file():
            return path
    return None


def find_tor_browser_executable():
    candidates = []
    if sys.platform == 'win32':
        home = Path.home()
        candidates.extend([
            home / 'Desktop' / 'Tor Browser' / 'Browser' / 'firefox.exe',
            home / 'Tor Browser' / 'Browser' / 'firefox.exe',
        ])
        for env_var in ('LOCALAPPDATA', 'PROGRAMFILES', 'PROGRAMFILES(X86)'):
            root = os.environ.get(env_var)
            if root:
                candidates.append(Path(root) / 'Tor Browser' / 'Browser' / 'firefox.exe')
    elif sys.platform == 'darwin':
        candidates.append(Path('/Applications/Tor Browser.app/Contents/MacOS/firefox'))
    else:
        home = Path.home()
        candidates.extend([
            home / 'tor-browser' / 'Browser' / 'start-tor-browser',
            Path('/usr/bin/torbrowser-launcher'),
        ])
        for name in ('torbrowser-launcher', 'tor-browser'):
            found = shutil.which(name)
            if found:
                candidates.append(Path(found))

    for path in candidates:
        if path.is_file():
            return path
    return None


def launch_tor_browser(display=True):
    tb_exe = find_tor_browser_executable()
    if tb_exe is None:
        return None

    popen_kwargs = {
        'stdout': subprocess.DEVNULL,
        'stderr': subprocess.DEVNULL,
    }
    if sys.platform == 'win32':
        popen_kwargs['creationflags'] = getattr(subprocess, 'DETACHED_PROCESS', 0)
    else:
        popen_kwargs['start_new_session'] = True

    proc = subprocess.Popen([str(tb_exe)], **popen_kwargs)
    if display:
        print(
            '  [' + Fore.GREEN + '+' + Style.RESET_ALL
            + f'] Launched Tor Browser ({tb_exe})'
        )
    return proc


def choose_browser():
    print('  Choose which browser to change IP for:')
    print('    [' + Fore.GREEN + '1' + Style.RESET_ALL + '] Google Chrome (via bundled Tor proxy)')
    print('    [' + Fore.GREEN + '2' + Style.RESET_ALL + '] Tor Browser   (via Tor Browser ControlPort 9151)')
    while True:
        try:
            choice = input('\n  Select browser [1/2]: ').strip().lower()
        except EOFError:
            raise RuntimeError('No browser selected.')
        if choice in ('1', 'chrome', 'c', 'google chrome'):
            return 'chrome'
        if choice in ('2', 'tor', 't', 'tor browser'):
            return 'tor'
        print(
            '  [' + Fore.RED + '!' + Style.RESET_ALL
            + '] Invalid choice. Enter 1 for Chrome or 2 for Tor Browser.'
        )


def _wait_for_tor_browser(display=True, timeout=120):
    try:
        with Controller.from_port(address=toraddress, port=torport) as c:
            c.authenticate(password=torpassword)
            _wait_for_bootstrap(c, display=display)
        return
    except (SocketError, AuthenticationFailure, ControllerError, OSError):
        pass

    proc = launch_tor_browser(display=display)
    if proc is None:
        raise TorControllerError(
            f'Tor Browser is not running on {toraddress}:{torport} and could not be found automatically. '
            'Open Tor Browser, click Connect, and try again.'
        )

    if display:
        print(
            '  [' + Fore.GREEN + '+' + Style.RESET_ALL
            + f'] Waiting for Tor Browser to connect on {toraddress}:{torport} (click Connect if prompted)...'
        )
    deadline = monotonic() + timeout
    while monotonic() < deadline:
        try:
            with Controller.from_port(address=toraddress, port=torport) as c:
                c.authenticate(password=torpassword)
                remaining = max(5.0, deadline - monotonic())
                _wait_for_bootstrap(c, display=display, timeout=remaining)
                return
        except (SocketError, AuthenticationFailure, ControllerError, OSError):
            sleep(1.0)

    raise TorControllerError(
        f'Timed out waiting for Tor Browser ControlPort on {toraddress}:{torport}. '
        'Make sure you clicked Connect inside Tor Browser.'
    )


def _connect_controller(allow_fallback=True):
    # Try the configured ControlPort first; if the default standalone Tor port
    # (9051) refuses connection and fallback is enabled, also check Tor Browser (9151).
    try:
        return Controller.from_port(address=toraddress, port=torport)
    except (SocketError, OSError) as first_exc:
        if allow_fallback and torport == 9051 and torsocksport == 9050:
            try:
                controller = Controller.from_port(address=toraddress, port=9151)
                _configure_ports(control_port=9151, socks_port=9150)
                return controller
            except (SocketError, OSError):
                pass
        raise first_exc


def _wait_for_bootstrap(controller, display=True, timeout=60):
    deadline = monotonic() + timeout
    last_progress = -1
    while monotonic() < deadline:
        try:
            phase = controller.get_info('status/bootstrap-phase')
        except ControllerError:
            sleep(0.5)
            continue
        match = re.search(r'PROGRESS=(\d+)', phase)
        progress = int(match.group(1)) if match else 0
        if display and progress != last_progress:
            print(
                '\r  [' + Fore.GREEN + '+' + Style.RESET_ALL
                + f'] Bootstrapping Tor: {progress}%',
                end='',
                flush=True,
            )
            last_progress = progress
        if progress >= 100:
            if display and last_progress >= 0:
                print()
            return
        sleep(0.5)
    raise TorControllerError(f'Tor did not finish bootstrapping within {timeout} seconds.')


def start_tor(display=True, timeout=60):
    tor_exe = find_tor_executable()
    if tor_exe is None:
        raise TorControllerError(
            'Could not find tor executable (expected tor/tor/tor.exe or tor on PATH).'
        )

    data_dir = RUNTIME_DIR / 'tor' / 'runtime-data'
    data_dir.mkdir(parents=True, exist_ok=True)

    cmd = [
        str(tor_exe),
        '--SocksPort', f'{toraddress}:{torsocksport}',
        '--ControlPort', f'{toraddress}:{torport}',
        '--CookieAuthentication', '1',
        '--DataDirectory', str(data_dir),
    ]
    geoip = BASE_DIR / 'tor' / 'data' / 'geoip'
    geoip6 = BASE_DIR / 'tor' / 'data' / 'geoip6'
    if geoip.is_file():
        cmd.extend(['--GeoIPFile', str(geoip)])
    if geoip6.is_file():
        cmd.extend(['--GeoIPv6File', str(geoip6)])

    popen_kwargs = {
        'stdout': subprocess.DEVNULL,
        'stderr': subprocess.DEVNULL,
        'stdin': subprocess.DEVNULL,
    }
    if sys.platform == 'win32':
        popen_kwargs['creationflags'] = (
            getattr(subprocess, 'CREATE_NO_WINDOW', 0)
            | getattr(subprocess, 'CREATE_NEW_PROCESS_GROUP', 0)
            | getattr(subprocess, 'DETACHED_PROCESS', 0)
        )
    else:
        popen_kwargs['start_new_session'] = True

    if display:
        print(
            '  [' + Fore.GREEN + '+' + Style.RESET_ALL
            + f'] Starting local Tor ({tor_exe.name}) on SOCKS {torsocksport} / Control {torport}...'
        )
    proc = subprocess.Popen(cmd, **popen_kwargs)

    deadline = monotonic() + timeout
    while monotonic() < deadline:
        if proc.poll() is not None:
            raise TorControllerError(
                f'Tor exited unexpectedly with status code {proc.returncode}.'
            )
        try:
            with Controller.from_port(address=toraddress, port=torport) as c:
                c.authenticate(password=torpassword)
                remaining = max(5.0, deadline - monotonic())
                _wait_for_bootstrap(c, display=display, timeout=remaining)
                return
        except (SocketError, AuthenticationFailure, ControllerError, OSError):
            sleep(0.5)

    raise TorControllerError(
        f'Timed out waiting for Tor ControlPort on {toraddress}:{torport}.'
    )


def stop_tor(display=True):
    try:
        with _connect_controller() as c:
            c.authenticate(password=torpassword)
            c.signal(Signal.SHUTDOWN)
        if display:
            print(
                '  [' + Fore.GREEN + '+' + Style.RESET_ALL
                + f'] Stopped Tor on {toraddress}:{torport}'
            )
        return True
    except (SocketError, AuthenticationFailure, ControllerError, OSError) as exc:
        if display:
            print(
                '  [' + Fore.RED + '!' + Style.RESET_ALL
                + f'] No running Tor found on {toraddress}:{torport}: {exc}'
            )
        return False


def launch_chrome(url='https://check.torproject.org', profile_dir=None, display=True):
    chrome_exe = find_chrome_executable()
    if chrome_exe is None:
        raise RuntimeError(
            'Google Chrome was not found. Install Chrome or start it manually with:\n'
            f'  chrome.exe --proxy-server="socks5://{toraddress}:{torsocksport}" '
            '--host-resolver-rules="MAP * ~NOTFOUND , EXCLUDE 127.0.0.1" '
            f'--user-data-dir="{BASE_DIR / "chrome-tor-profile"}"'
        )

    profile_path = Path(profile_dir) if profile_dir else (RUNTIME_DIR / 'chrome-tor-profile')
    profile_path.mkdir(parents=True, exist_ok=True)

    cmd = [
        str(chrome_exe),
        f'--proxy-server=socks5://{toraddress}:{torsocksport}',
        '--host-resolver-rules=MAP * ~NOTFOUND , EXCLUDE 127.0.0.1',
        f'--user-data-dir={profile_path}',
        '--no-first-run',
        '--no-default-browser-check',
        url,
    ]
    popen_kwargs = {
        'stdout': subprocess.DEVNULL,
        'stderr': subprocess.DEVNULL,
    }
    if sys.platform == 'win32':
        popen_kwargs['creationflags'] = getattr(subprocess, 'DETACHED_PROCESS', 0)
    else:
        popen_kwargs['start_new_session'] = True

    proc = subprocess.Popen(cmd, **popen_kwargs)
    if display:
        print(
            '  [' + Fore.GREEN + '+' + Style.RESET_ALL
            + f'] Launched Chrome routed through Tor (socks5://{toraddress}:{torsocksport})'
        )
    return proc


def _get_headers():
    try:
        return {'User-Agent': UserAgent().random}
    except Exception:
        return {'User-Agent': 'Mozilla/5.0'}


def _fetch_ip(headers, timeout=15):
    response = requests.get(
        IPCheckURL,
        proxies=proxies,
        headers=headers,
        timeout=timeout,
    )
    response.raise_for_status()
    ip_text = response.text.strip()
    ipaddress.ip_address(ip_text)
    return ip_text


def banner():
    os.system('cls' if os.name == 'nt' else 'clear')
    data = '''


      ::::::::::: :::::::::           
         :+:     :+:    :+:        
        +:+     +:+    +:+        
       +#+     +#++:++#+         
      +#+     +#+               
     #+#     #+#               
########### ###                 
         ::::::::  :::    :::     :::     ::::    :::  ::::::::  :::::::::: :::::::::
       :+:    :+: :+:    :+:   :+: :+:   :+:+:   :+: :+:    :+: :+:        :+:    :+: 
      +:+        +:+    +:+  +:+   +:+  :+:+:+  +:+ +:+        +:+        +:+    +:+  
     +#+        +#++:++#++ +#++:++#++: +#+ +:+ +#+ :#:        +#++:++#   +#++:++#:  
    +#+        +#+    +#+ +#+     +#+ +#+  +#+#+# +#+   +#+# +#+        +#+    +#+  
   #+#    #+# #+#    #+# #+#     #+# #+#   #+#+# #+#    #+# #+#        #+#    #+# 
   ########  ###    ### ###     ### ###    ####  ########  ########## ###    ###          
                                                        ...use it for things...
'''
    print(data)


def _pause_if_frozen():
    if IS_FROZEN:
        try:
            input('\n  Press Enter to exit...')
        except (EOFError, KeyboardInterrupt):
            pass


def validateEnv(auto_start=True, browser=None):
    # Make sure the environment and local Tor ControlPort are ready before starting
    print(
        '  [' + Fore.GREEN + '+' + Style.RESET_ALL + '] OS Check: '
        + Fore.GREEN + sys.platform + Style.RESET_ALL
    )
    if browser == 'tor':
        try:
            _wait_for_tor_browser(display=True)
            print(
                '  [' + Fore.GREEN + '+' + Style.RESET_ALL + '] Tor Browser: '
                + Fore.GREEN + f'Responding ({toraddress}:{torport}, SOCKS {torsocksport})'
                + Style.RESET_ALL
            )
            return
        except TorControllerError as exc:
            print('  [' + Fore.RED + '!' + Style.RESET_ALL + f'] {exc}')
            _pause_if_frozen()
            sys.exit(1)

    allow_fallback = browser != 'chrome'
    try:
        with _connect_controller(allow_fallback=allow_fallback) as c:
            c.authenticate(password=torpassword)
            _wait_for_bootstrap(c, display=True)
        print(
            '  [' + Fore.GREEN + '+' + Style.RESET_ALL + '] TOR Proxy: '
            + Fore.GREEN + f'Responding ({toraddress}:{torport}, SOCKS {torsocksport})'
            + Style.RESET_ALL
        )
        return
    except (SocketError, AuthenticationFailure, ControllerError, OSError) as exc:
        if auto_start and find_tor_executable() is not None:
            try:
                start_tor(display=True)
                print(
                    '  [' + Fore.GREEN + '+' + Style.RESET_ALL + '] TOR Proxy: '
                    + Fore.GREEN + f'Responding ({toraddress}:{torport}, SOCKS {torsocksport})'
                    + Style.RESET_ALL
                )
                return
            except TorControllerError as start_exc:
                exc = start_exc

        print(
            '  [' + Fore.RED + '!' + Style.RESET_ALL
            + f'] Local TOR control port ({toraddress}:{torport}) not responding: {exc}'
        )
        print('  [+] Make sure Tor is running with ControlPort enabled (e.g. ControlPort 9051 or Tor Browser on 9151).')
        print('  [+] See README.md for TOR Proxy Configuration Instructions')
        _pause_if_frozen()
        sys.exit(1)


def doIPAddressStuff():
    # Connects to the local TOR control port and requests a new TOR exit node.
    # Respects Tor's 10-second NEWNYM rate limit between consecutive requests.
    global _last_newnym
    if _last_newnym > 0:
        wait_time = (_last_newnym + NEWNYM_WAIT_SECONDS) - monotonic()
        if wait_time > 0:
            sleep(wait_time)
    try:
        with _connect_controller() as c:
            c.authenticate(password=torpassword)
            c.signal(Signal.NEWNYM)
            _last_newnym = monotonic()
    except (SocketError, AuthenticationFailure, ControllerError, OSError) as exc:
        raise TorControllerError(
            f'Local TOR control port ({toraddress}:{torport}) not responding: {exc}. '
            'See README.md for TOR Proxy Configuration Instructions.'
        ) from exc


def getNewIP(display=False, timeout=15, max_retries=None):
    # Uses 'IPCheckURL' over the local Tor SOCKS5 proxy to determine our current
    # IP address and requests new Tor circuits until a different exit IP is returned.
    headers = _get_headers()
    count = 1
    errors = 0
    oldIPaddy = None

    while True:
        try:
            if oldIPaddy is None:
                oldIPaddy = _fetch_ip(headers, timeout=timeout)
            currentIP = oldIPaddy
            while currentIP == oldIPaddy:
                if max_retries is not None and count > max_retries:
                    raise RuntimeError(
                        f'Failed to obtain a new IP address after {max_retries} attempts'
                    )
                if display:
                    print(
                        '\r  [' + Fore.GREEN + '+' + Style.RESET_ALL
                        + f'] [Getting new IP: {count}]',
                        end='',
                        flush=True,
                    )
                count += 1
                doIPAddressStuff()
                currentIP = _fetch_ip(headers, timeout=timeout)
            if display:
                print(
                    '\n  [' + Fore.GREEN + '+' + Style.RESET_ALL
                    + '] Obtained new IP Address: '
                    + Style.BRIGHT + Fore.GREEN + currentIP + Style.RESET_ALL
                )
            return oldIPaddy, currentIP
        except requests.exceptions.InvalidSchema as exc:
            raise RuntimeError(
                'Missing SOCKS proxy dependencies. Run: pip install -r requirements.txt'
            ) from exc
        except (requests.exceptions.RequestException, ValueError) as exc:
            errors += 1
            if max_retries is not None and errors >= max_retries:
                raise RuntimeError(
                    f'Connection error to {IPCheckURL} after {errors} retries: {exc}'
                ) from exc
            if display:
                print(
                    '\r  [' + Fore.RED + '!' + Style.RESET_ALL
                    + f'] Connection Error to {IPCheckURL}, retrying',
                    end='',
                    flush=True,
                )
            sleep(3)


def run_rotation_loop(interval=DEFAULT_INTERVAL_SECONDS, browser='chrome'):
    browser_label = 'Tor Browser' if browser == 'tor' else 'Google Chrome'
    if interval is not None:
        wait_seconds = max(NEWNYM_WAIT_SECONDS, float(interval))
        print(
            '\n  [' + Fore.GREEN + '+' + Style.RESET_ALL
            + f'] Auto-rotating {browser_label} IP every {int(wait_seconds)}s. Press CTRL-C to stop.',
            flush=True,
        )
        while True:
            sleep(wait_seconds)
            oldip, newip = getNewIP(display=True)
            timestamp = datetime.now().strftime('%H:%M:%S')
            print(
                f'  [{timestamp}] Changed {browser_label} IP: {oldip} -> '
                + Style.BRIGHT + Fore.GREEN + newip + Style.RESET_ALL,
                flush=True,
            )
    else:
        print(
            '\n  [' + Fore.GREEN + '+' + Style.RESET_ALL
            + f'] {browser_label} is active. Press [Enter] anytime to change IP (or type q + Enter to quit).',
            flush=True,
        )
        print(
            '  [' + Fore.GREEN + '+' + Style.RESET_ALL
            + '] Tip: Refresh the page or open a new tab after rotating to see the new IP.',
            flush=True,
        )
        while True:
            try:
                cmd = input('\n  [Press Enter for new IP | q to quit] > ').strip().lower()
            except EOFError:
                break
            if cmd in ('q', 'quit', 'exit'):
                break
            oldip, newip = getNewIP(display=True)
            timestamp = datetime.now().strftime('%H:%M:%S')
            print(
                f'  [{timestamp}] Changed {browser_label} IP: {oldip} -> '
                + Style.BRIGHT + Fore.GREEN + newip + Style.RESET_ALL,
                flush=True,
            )


def handler(signal_received, frame):
    # Catches CTRL-C // Handle any cleanup here
    print('\n  [!] CTRL-C detected. Exiting gracefully\n', flush=True)
    sys.exit(0)


def _parse_args(argv=None):
    parser = argparse.ArgumentParser(
        description='Choose Chrome or Tor Browser and auto-rotate its IP every minute.'
    )
    parser.add_argument(
        '-b',
        '--browser',
        choices=('chrome', 'tor'),
        default=None,
        help='Browser to change IP for: "chrome" (Google Chrome via bundled Tor) or "tor" (Tor Browser). Prompts if omitted.',
    )
    parser.add_argument(
        '--chrome',
        action='store_true',
        help='Shortcut for --browser chrome',
    )
    parser.add_argument(
        '--no-chrome',
        action='store_true',
        help='Do not launch a browser window (rotate standalone Tor IP only)',
    )
    parser.add_argument(
        '--once',
        action='store_true',
        help='Change IP once and exit (does not launch a browser)',
    )
    parser.add_argument(
        '--manual',
        action='store_true',
        help='Rotate IP manually by pressing Enter instead of automatically on a timer',
    )
    parser.add_argument(
        '-i',
        '--interval',
        type=float,
        default=DEFAULT_INTERVAL_SECONDS,
        help=f'Automatically rotate IP every N seconds (default: {int(DEFAULT_INTERVAL_SECONDS)}s, minimum 10s)',
    )
    parser.add_argument(
        '--url',
        default='https://check.torproject.org',
        help='Initial URL to open when launching Chrome',
    )
    parser.add_argument(
        '--stop-tor',
        action='store_true',
        help='Stop the running local Tor instance and exit',
    )
    parser.add_argument(
        '--no-auto-start',
        action='store_true',
        help='Do not automatically start bundled Tor if ControlPort is not responding',
    )
    parser.add_argument(
        '--control-port',
        type=int,
        default=None,
        help='Tor ControlPort (default: 9051 for Chrome / standalone Tor, 9151 for Tor Browser)',
    )
    parser.add_argument(
        '--socks-port',
        type=int,
        default=None,
        help='Tor SOCKS5 proxy port (default: 9050 for Chrome / standalone Tor, 9150 for Tor Browser)',
    )
    parser.add_argument(
        '--password',
        default=torpassword,
        help='Tor ControlPort password (default: empty / cookie auth)',
    )
    return parser.parse_args(argv)


if __name__ == '__main__':
    args = _parse_args()
    torpassword = args.password
    signal(SIGINT, handler)

    if args.stop_tor:
        if args.control_port is not None or args.socks_port is not None:
            _configure_ports(
                control_port=args.control_port or torport,
                socks_port=args.socks_port or torsocksport,
            )
        sys.exit(0 if stop_tor(display=True) else 1)

    banner()
    try:
        selected_browser = args.browser or ('chrome' if args.chrome else None)
        if not args.once and not args.no_chrome and selected_browser is None:
            selected_browser = choose_browser()

        if selected_browser == 'tor':
            _configure_ports(
                control_port=args.control_port if args.control_port is not None else 9151,
                socks_port=args.socks_port if args.socks_port is not None else 9150,
            )
        else:
            _configure_ports(
                control_port=args.control_port if args.control_port is not None else 9051,
                socks_port=args.socks_port if args.socks_port is not None else 9050,
            )

        validateEnv(auto_start=not args.no_auto_start, browser=selected_browser)

        if args.once:
            oldip, newip = getNewIP(display=True)
            print(f'\nOld IP address: {oldip}')
            print(f'New IP address: {newip}')
            print(
                f'\n  [+] Tor proxy is active on socks5://{toraddress}:{torsocksport}'
                '\n  [+] Run "python IPChanger.py" to choose Chrome or Tor Browser and auto-rotate IP every minute.'
            )
        else:
            current_ip = _fetch_ip(_get_headers())
            print(
                '  [' + Fore.GREEN + '+' + Style.RESET_ALL + '] Current Tor IP: '
                + Style.BRIGHT + Fore.GREEN + current_ip + Style.RESET_ALL,
                flush=True,
            )
            if selected_browser == 'chrome' and not args.no_chrome:
                launch_chrome(url=args.url, display=True)
            rotation_interval = None if args.manual else args.interval
            run_rotation_loop(
                interval=rotation_interval,
                browser=selected_browser or 'chrome',
            )
    except (TorControllerError, RuntimeError) as exc:
        print('\n  [' + Fore.RED + '!' + Style.RESET_ALL + f'] {exc}', flush=True)
        if IS_FROZEN:
            try:
                input('\n  Press Enter to exit...')
            except (EOFError, KeyboardInterrupt):
                pass
        sys.exit(1)
