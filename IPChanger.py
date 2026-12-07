# IPChanger.py
# Copyright (C) 2026 yahongie2014 <a.saeed@null.net>
# Modified from original IPChanger (https://github.com/hevnsnt/IPChanger)
# Released under GNU General Public License v3.0 (see LICENSE)
#
# Usage:
#   python IPChanger.py                 # Choose Chrome or Tor Browser, auto-change IP every 60s
#   python IPChanger.py --browser chrome
#   python IPChanger.py --browser chrome --block-media --block-ads
#   python IPChanger.py --browser tor --block-media --block-ads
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
import json
import os
from pathlib import Path
import re
import select
import shutil
from signal import SIGINT, signal
import socket
import subprocess
import sys
import tempfile
import threading
from time import monotonic, sleep

if sys.platform == 'win32':
    import ctypes
    from ctypes import wintypes
    import winreg
else:
    ctypes = None
    wintypes = None
    winreg = None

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
MEDIA_BLOCK_MARKER = '.ipchanger-media-blocked'
ADS_BLOCK_MARKER = '.ipchanger-ads-blocked'
CHROME_POLICY_STATE_FILE = '.ipchanger-chrome-policy.json'
TOR_POLICY_STATE_FILE = '.ipchanger-tor-policy.json'
TOR_AD_POLICY_STATE_FILE = '.ipchanger-tor-ad-policy.json'
ADBLOCK_CUSTOM_LIST_FILENAME = 'adblock-domains.txt'
CHROME_WIN_POLICY_SUBKEY = r'Software\Policies\Google\Chrome'
CHROME_MEDIA_POLICY_NAMES = ('VideoCaptureAllowed', 'AudioCaptureAllowed')
LINUX_CHROME_POLICY_FILENAME = 'ipchanger-media-block.json'
TOR_MEDIA_BLOCK_START = '// BEGIN IPChanger media block'
TOR_MEDIA_BLOCK_END = '// END IPChanger media block'
TOR_MEDIA_BLOCK_PREFS = (
    'permissions.default.camera',
    'permissions.default.microphone',
    'media.navigator.enabled',
)
FIREFOX_WEBSITE_FILTER_LIMIT = 1000
DEFAULT_AD_BLOCK_DOMAINS = frozenset((
    # Google / YouTube ad endpoints (safe: does not block Google Search or YouTube playback)
    'doubleclick.net',
    'googlesyndication.com',
    'googleadservices.com',
    'adservice.google.com',
    'adsense.google.com',
    'ads.youtube.com',
    'googleads.g.doubleclick.net',
    'pagead2.googlesyndication.com',
    'tpc.googlesyndication.com',
    'fundingchoicesmessages.google.com',
    '2mdn.net',
    'imasdk.googleapis.com',
    # Major ad exchanges / DSPs / SSPs
    'adnxs.com',
    'adnxs.net',
    'adsrvr.org',
    'advertising.com',
    'adform.net',
    'adroll.com',
    'adcolony.com',
    'admob.com',
    'adsafeprotected.com',
    'adtech.de',
    'adtechus.com',
    'amazon-adsystem.com',
    'appnexus.com',
    'bidswitch.net',
    'casalemedia.com',
    'contextweb.com',
    'criteo.com',
    'criteo.net',
    'criteo.io',
    'demdex.net',
    'doubleverify.com',
    'everesttech.net',
    'flashtalking.com',
    'gumgum.com',
    'indexww.com',
    'innovid.com',
    'integralads.com',
    'ipredictive.com',
    'lijit.com',
    'liadm.com',
    'liveintent.com',
    'mathtag.com',
    'media.net',
    'mediavine.com',
    'moatads.com',
    'mookie1.com',
    'openx.net',
    'pubmatic.com',
    'quantserve.com',
    'rfihub.com',
    'rlcdn.com',
    'rubiconproject.com',
    'serving-sys.com',
    'sharethrough.com',
    'simpli.fi',
    'sizmek.com',
    'smartadserver.com',
    'sonobi.com',
    'spotxchange.com',
    'spotx.tv',
    'springserve.com',
    'stickyadstv.com',
    'tapad.com',
    'teads.tv',
    'thetradedesk.com',
    'tremorhub.com',
    'triplelift.com',
    'turn.com',
    'undertone.com',
    'yieldmo.com',
    'zedo.com',
    '33across.com',
    '3lift.com',
    'ezoic.net',
    'adthrive.com',
    'raptive.com',
    'freestar.com',
    'snigelweb.com',
    'publift.com',
    'setupad.com',
    'monetizer101.com',
    'sovrn.com',
    'kargo.com',
    'nativo.com',
    'connatix.com',
    'primis.tech',
    'vidazoo.com',
    'aniview.com',
    # Native ads / clickbait widgets
    'taboola.com',
    'outbrain.com',
    'mgid.com',
    'revcontent.com',
    'zergnet.com',
    'content.ad',
    'dianomi.com',
    'adblade.com',
    'zemanta.com',
    'plista.com',
    'ligatus.com',
    # Popunder / malvertising / aggressive ad networks
    'popads.net',
    'popcash.net',
    'propellerads.com',
    'propellerclick.com',
    'exoclick.com',
    'exosrv.com',
    'juicyads.com',
    'trafficjunky.net',
    'trafficfactory.biz',
    'trafficstars.com',
    'hilltopads.net',
    'adsterra.com',
    'adsterratools.com',
    'monetag.com',
    'richads.com',
    'clickadu.com',
    'clickadilla.com',
    'adcash.com',
    'admaven.com',
    'pushground.com',
    'evadav.com',
    'galaksion.com',
    'zeropark.com',
    'adspyglass.com',
    'tsyndicate.com',
    'realsrv.com',
    'a-ads.com',
    'coinzilla.com',
    'bitmedia.io',
    'mellowads.com',
    'betterbanner.org',
    'popmyads.com',
    'bidvertiser.com',
    'infolinks.com',
    'chitika.net',
    'viglink.com',
    'skimresources.com',
    'skimlinks.com',
    'sh.st',
    'adf.ly',
    # Platform ad-only subdomains
    'ads.twitter.com',
    'ads-api.twitter.com',
    'ads.x.com',
    'analytics.twitter.com',
    'ads.linkedin.com',
    'px.ads.linkedin.com',
    'ads.tiktok.com',
    'analytics.tiktok.com',
    'ads.pinterest.com',
    'ads.reddit.com',
    'events.redditmedia.com',
    'ads.yahoo.com',
    'advertising.yahoo.com',
    'gemini.yahoo.com',
    'ads.msn.com',
    'bat.bing.com',
    'ads.bing.com',
    'ads.facebook.com',
    'an.facebook.com',
    'ads.instagram.com',
    'ads.snapchat.com',
    'sc-static.net',
    # Ad trackers & analytics beacons
    'google-analytics.com',
    'scorecardresearch.com',
    'omtrdc.net',
    '2o7.net',
    'krxd.net',
    'bluekai.com',
    'exelator.com',
    'crwdcntrl.net',
    'agkn.com',
    'eyeota.net',
    'pippio.com',
    'intentiq.com',
    'id5-sync.com',
    'branch.io',
    'adjust.com',
    'appsflyer.com',
    'kochava.com',
    'singular.net',
    'chartbeat.net',
    'parsely.com',
    'hotjar.com',
    'mouseflow.com',
    'crazyegg.com',
    'fullstory.com',
    'luckyorange.com',
    'clarity.ms',
    'mc.yandex.ru',
    'an.yandex.ru',
))
##############################################################################

_last_newnym = 0.0
_adblock_proxy = None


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


def _atomic_write_text(path, content):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = None
    try:
        with tempfile.NamedTemporaryFile(
            mode='w',
            encoding='utf-8',
            dir=str(path.parent),
            delete=False,
        ) as tmp_file:
            tmp_file.write(content)
            tmp_path = Path(tmp_file.name)
        os.replace(tmp_path, path)
    except Exception:
        if tmp_path is not None and tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass
        raise


def find_tor_browser_profile(tb_exe=None):
    exe = Path(tb_exe) if tb_exe else find_tor_browser_executable()
    candidates = []
    if exe is not None:
        candidates.append(exe.parent / 'TorBrowser' / 'Data' / 'Browser' / 'profile.default')
        if sys.platform == 'darwin':
            candidates.append(
                Path.home() / 'Library' / 'Application Support' / 'TorBrowser-Data' / 'Browser' / 'profile.default'
            )
            candidates.append(
                exe.parent.parent / 'Resources' / 'TorBrowser' / 'TorBrowser' / 'Data' / 'Browser' / 'profile.default'
            )

    home = Path.home()
    if sys.platform == 'win32':
        candidates.extend([
            home / 'Desktop' / 'Tor Browser' / 'Browser' / 'TorBrowser' / 'Data' / 'Browser' / 'profile.default',
            home / 'Tor Browser' / 'Browser' / 'TorBrowser' / 'Data' / 'Browser' / 'profile.default',
        ])
        for env_var in ('LOCALAPPDATA', 'PROGRAMFILES', 'PROGRAMFILES(X86)'):
            root = os.environ.get(env_var)
            if root:
                candidates.append(
                    Path(root) / 'Tor Browser' / 'Browser' / 'TorBrowser' / 'Data' / 'Browser' / 'profile.default'
                )
    elif sys.platform == 'darwin':
        candidates.extend([
            home / 'Library' / 'Application Support' / 'TorBrowser-Data' / 'Browser' / 'profile.default',
            Path('/Applications/Tor Browser.app/Contents/Resources/TorBrowser/TorBrowser/Data/Browser/profile.default'),
        ])
    else:
        candidates.append(
            home / 'tor-browser' / 'Browser' / 'TorBrowser' / 'Data' / 'Browser' / 'profile.default'
        )
        tbb_root = home / '.local' / 'share' / 'torbrowser' / 'tbb'
        if tbb_root.is_dir():
            candidates.extend(
                sorted(tbb_root.glob('*/tor-browser*/Browser/TorBrowser/Data/Browser/profile.default'))
            )

    seen = set()
    for path in candidates:
        key = str(path)
        if key in seen:
            continue
        seen.add(key)
        if path.is_dir():
            return path
    return None


def find_tor_browser_distribution_dir(tb_exe=None, profile_dir=None):
    exe = Path(tb_exe) if tb_exe else find_tor_browser_executable()
    if exe is not None:
        if sys.platform == 'darwin':
            return exe.parent.parent / 'Resources' / 'distribution'
        return exe.parent / 'distribution'

    profile_path = Path(profile_dir) if profile_dir else find_tor_browser_profile()
    if profile_path is not None and len(profile_path.parents) >= 4:
        if profile_path.parent.name == 'Browser' and profile_path.parents[2].name == 'TorBrowser':
            return profile_path.parents[3] / 'distribution'
    return None


def _winreg_hive_from_name(hive_name):
    if winreg is None:
        return None
    return {
        'HKLM': winreg.HKEY_LOCAL_MACHINE,
        'HKCU': winreg.HKEY_CURRENT_USER,
    }.get(hive_name)


def _read_winreg_entries(hive_name, subkey, names):
    hive = _winreg_hive_from_name(hive_name)
    record = {name: {'existed': False} for name in names}
    if hive is None:
        return record
    try:
        with winreg.OpenKey(hive, subkey, 0, winreg.KEY_READ) as key:
            for name in names:
                try:
                    val, reg_type = winreg.QueryValueEx(key, name)
                    record[name] = {
                        'existed': True,
                        'value': val,
                        'type': reg_type,
                    }
                except FileNotFoundError:
                    record[name] = {'existed': False}
    except OSError:
        pass
    return record


def _build_reg_file_content(hive_entries, subkey=CHROME_WIN_POLICY_SUBKEY):
    hive_full_names = {
        'HKLM': 'HKEY_LOCAL_MACHINE',
        'HKCU': 'HKEY_CURRENT_USER',
    }
    lines = ['Windows Registry Editor Version 5.00', '']
    for hive_name, actions in hive_entries.items():
        full_hive = hive_full_names.get(hive_name)
        if not full_hive or not actions:
            continue
        lines.append(f'[{full_hive}\\{subkey}]')
        for name, action in actions.items():
            escaped_name = name.replace('\\', '\\\\').replace('"', '\\"')
            if action.get('delete'):
                lines.append(f'"{escaped_name}"=-')
            elif 'dword' in action:
                lines.append(f'"{escaped_name}"=dword:{int(action["dword"]) & 0xFFFFFFFF:08x}')
            elif 'str' in action:
                escaped_val = str(action['str']).replace('\\', '\\\\').replace('"', '\\"')
                lines.append(f'"{escaped_name}"="{escaped_val}"')
        lines.append('')
    return '\r\n'.join(lines)


def _apply_winreg_elevated(hive_entries, subkey=CHROME_WIN_POLICY_SUBKEY, timeout_ms=30000):
    if sys.platform != 'win32' or ctypes is None or wintypes is None:
        return False, 'Windows UAC elevation is unavailable on this platform.'

    reg_content = _build_reg_file_content(hive_entries, subkey=subkey)
    tmp_path = None
    try:
        with tempfile.NamedTemporaryFile(
            mode='w',
            encoding='utf-16',
            suffix='.reg',
            delete=False,
        ) as tmp_file:
            tmp_file.write(reg_content)
            tmp_path = Path(tmp_file.name)

        class _SHELLEXECUTEINFO(ctypes.Structure):
            _fields_ = [
                ('cbSize', wintypes.DWORD),
                ('fMask', wintypes.ULONG),
                ('hwnd', wintypes.HWND),
                ('lpVerb', wintypes.LPCWSTR),
                ('lpFile', wintypes.LPCWSTR),
                ('lpParameters', wintypes.LPCWSTR),
                ('lpDirectory', wintypes.LPCWSTR),
                ('nShow', ctypes.c_int),
                ('hInstApp', wintypes.HINSTANCE),
                ('lpIDList', ctypes.c_void_p),
                ('lpClass', wintypes.LPCWSTR),
                ('hkeyClass', wintypes.HKEY),
                ('dwHotKey', wintypes.DWORD),
                ('hIconOrMonitor', wintypes.HANDLE),
                ('hProcess', wintypes.HANDLE),
            ]

        shell32 = ctypes.WinDLL('shell32', use_last_error=True)
        kernel32 = ctypes.WinDLL('kernel32', use_last_error=True)
        shell32.ShellExecuteExW.argtypes = [ctypes.POINTER(_SHELLEXECUTEINFO)]
        shell32.ShellExecuteExW.restype = wintypes.BOOL
        kernel32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
        kernel32.WaitForSingleObject.restype = wintypes.DWORD
        kernel32.GetExitCodeProcess.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
        kernel32.GetExitCodeProcess.restype = wintypes.BOOL
        kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
        kernel32.CloseHandle.restype = wintypes.BOOL

        sei = _SHELLEXECUTEINFO()
        sei.cbSize = ctypes.sizeof(_SHELLEXECUTEINFO)
        sei.fMask = 0x00000040  # SEE_MASK_NOCLOSEPROCESS
        sei.lpVerb = 'runas'
        sei.lpFile = 'reg.exe'
        sei.lpParameters = f'import "{tmp_path}"'
        sei.nShow = 0  # SW_HIDE

        if not shell32.ShellExecuteExW(ctypes.byref(sei)):
            err = ctypes.get_last_error()
            if err == 1223:
                return False, 'UAC administrator prompt was cancelled'
            return False, f'ShellExecuteExW failed (error {err})'

        try:
            if sei.hProcess:
                wait_res = kernel32.WaitForSingleObject(sei.hProcess, timeout_ms)
                if wait_res != 0:
                    return False, 'Timed out waiting for elevated reg.exe'
                exit_code = wintypes.DWORD(1)
                kernel32.GetExitCodeProcess(sei.hProcess, ctypes.byref(exit_code))
                if exit_code.value != 0:
                    return False, f'reg.exe exited with code {exit_code.value}'
        finally:
            if sei.hProcess:
                kernel32.CloseHandle(sei.hProcess)
        return True, None
    except OSError as exc:
        return False, str(exc)
    finally:
        if tmp_path is not None:
            try:
                tmp_path.unlink(missing_ok=True)
            except OSError:
                pass


def configure_chrome_media_policy(block_media=True, state_dir=None):
    state_path = (Path(state_dir) if state_dir else RUNTIME_DIR) / CHROME_POLICY_STATE_FILE

    if sys.platform == 'win32' and winreg is not None:
        if not block_media:
            if not state_path.is_file():
                return {'applied': False, 'scope': None, 'warning': None}
            try:
                state = json.loads(state_path.read_text(encoding='utf-8'))
            except (OSError, ValueError):
                state = {}

            restored = []
            warnings = []
            elevated_needed = {}
            hives_data = state.get('hives', {}) if isinstance(state, dict) else {}
            for hive_name, entries in hives_data.items():
                hive = _winreg_hive_from_name(hive_name)
                if hive is None or not isinstance(entries, dict):
                    continue
                try:
                    with winreg.OpenKey(
                        hive,
                        CHROME_WIN_POLICY_SUBKEY,
                        0,
                        winreg.KEY_SET_VALUE,
                    ) as key:
                        for name, orig in entries.items():
                            if isinstance(orig, dict) and orig.get('existed'):
                                winreg.SetValueEx(
                                    key,
                                    name,
                                    0,
                                    orig['type'],
                                    orig['value'],
                                )
                            else:
                                try:
                                    winreg.DeleteValue(key, name)
                                except FileNotFoundError:
                                    pass
                    restored.append(f'{hive_name}\\{CHROME_WIN_POLICY_SUBKEY}')
                except FileNotFoundError:
                    restored.append(f'{hive_name}\\{CHROME_WIN_POLICY_SUBKEY}')
                except PermissionError:
                    actions = {}
                    for name, orig in entries.items():
                        if isinstance(orig, dict) and orig.get('existed'):
                            if orig.get('type') == winreg.REG_DWORD:
                                actions[name] = {'dword': orig['value']}
                            else:
                                actions[name] = {'str': orig['value']}
                        else:
                            actions[name] = {'delete': True}
                    elevated_needed[hive_name] = actions
                except OSError as exc:
                    warnings.append(f'Could not unlock Chrome policy in {hive_name}: {exc}')

            if elevated_needed:
                ok, err = _apply_winreg_elevated(elevated_needed, subkey=CHROME_WIN_POLICY_SUBKEY)
                if ok:
                    for hive_name in elevated_needed:
                        restored.append(f'{hive_name}\\{CHROME_WIN_POLICY_SUBKEY}')
                else:
                    warnings.append(
                        f'Could not unlock Chrome policy ({err}). Run as Administrator to unlock.'
                    )

            if not warnings:
                state_path.unlink(missing_ok=True)
            return {
                'applied': bool(restored),
                'scope': ', '.join(restored) if restored else None,
                'warning': '; '.join(warnings) if warnings else None,
            }

        existing_state = {}
        if state_path.is_file():
            try:
                loaded = json.loads(state_path.read_text(encoding='utf-8'))
                if isinstance(loaded, dict):
                    existing_state = loaded
            except (OSError, ValueError):
                existing_state = {}

        saved_hives = existing_state.get('hives')
        if not isinstance(saved_hives, dict):
            saved_hives = {}

        applied_hive = None
        last_error = None
        permission_denied = False
        for hive_name in ('HKLM', 'HKCU'):
            hive = _winreg_hive_from_name(hive_name)
            try:
                with winreg.CreateKeyEx(
                    hive,
                    CHROME_WIN_POLICY_SUBKEY,
                    0,
                    winreg.KEY_READ | winreg.KEY_SET_VALUE,
                ) as key:
                    hive_record = saved_hives.get(hive_name)
                    if not isinstance(hive_record, dict):
                        hive_record = {}
                        for name in CHROME_MEDIA_POLICY_NAMES:
                            try:
                                val, reg_type = winreg.QueryValueEx(key, name)
                                hive_record[name] = {
                                    'existed': True,
                                    'value': val,
                                    'type': reg_type,
                                }
                            except FileNotFoundError:
                                hive_record[name] = {'existed': False}
                        saved_hives[hive_name] = hive_record

                    for name in CHROME_MEDIA_POLICY_NAMES:
                        winreg.SetValueEx(key, name, 0, winreg.REG_DWORD, 0)
                applied_hive = hive_name
                break
            except PermissionError as exc:
                permission_denied = True
                last_error = exc
            except OSError as exc:
                last_error = exc

        if applied_hive is None and permission_denied:
            if 'HKLM' not in saved_hives or not isinstance(saved_hives.get('HKLM'), dict):
                saved_hives['HKLM'] = _read_winreg_entries(
                    'HKLM',
                    CHROME_WIN_POLICY_SUBKEY,
                    CHROME_MEDIA_POLICY_NAMES,
                )
            ok, err = _apply_winreg_elevated(
                {
                    'HKLM': {
                        name: {'dword': 0}
                        for name in CHROME_MEDIA_POLICY_NAMES
                    }
                },
                subkey=CHROME_WIN_POLICY_SUBKEY,
            )
            if ok:
                applied_hive = 'HKLM'
            else:
                return {
                    'applied': False,
                    'scope': None,
                    'warning': (
                        f'Could not lock Chrome Settings UI policy ({err}). '
                        'Approve the Administrator prompt or run IPChanger as Administrator to lock Chrome settings '
                        '(profile-level camera/microphone blocking is still active).'
                    ),
                }

        if applied_hive is None:
            return {
                'applied': False,
                'scope': None,
                'warning': f'Could not lock Chrome policy in Windows Registry: {last_error}',
            }

        _atomic_write_text(
            state_path,
            json.dumps({'platform': 'win32', 'hives': saved_hives}, indent=2),
        )
        return {
            'applied': True,
            'scope': f'{applied_hive}\\{CHROME_WIN_POLICY_SUBKEY}',
            'warning': None,
        }

    if sys.platform == 'darwin':
        if not block_media:
            if not state_path.is_file():
                return {'applied': False, 'scope': None, 'warning': None}
            try:
                state = json.loads(state_path.read_text(encoding='utf-8'))
            except (OSError, ValueError):
                state = {}
            entries = state.get('defaults', {}) if isinstance(state, dict) else {}
            for name in CHROME_MEDIA_POLICY_NAMES:
                orig = entries.get(name, {})
                if orig.get('existed') and orig.get('value') in ('0', '1'):
                    val_str = 'true' if orig['value'] == '1' else 'false'
                    subprocess.run(
                        ['defaults', 'write', 'com.google.Chrome', name, '-bool', val_str],
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                        check=False,
                    )
                else:
                    subprocess.run(
                        ['defaults', 'delete', 'com.google.Chrome', name],
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL,
                        check=False,
                    )
            state_path.unlink(missing_ok=True)
            return {'applied': True, 'scope': 'com.google.Chrome defaults', 'warning': None}

        existing_state = {}
        if state_path.is_file():
            try:
                loaded = json.loads(state_path.read_text(encoding='utf-8'))
                if isinstance(loaded, dict):
                    existing_state = loaded
            except (OSError, ValueError):
                existing_state = {}

        entries = existing_state.get('defaults')
        if not isinstance(entries, dict):
            entries = {}
            for name in CHROME_MEDIA_POLICY_NAMES:
                res = subprocess.run(
                    ['defaults', 'read', 'com.google.Chrome', name],
                    capture_output=True,
                    text=True,
                    check=False,
                )
                if res.returncode == 0:
                    entries[name] = {'existed': True, 'value': res.stdout.strip()}
                else:
                    entries[name] = {'existed': False}

        for name in CHROME_MEDIA_POLICY_NAMES:
            res = subprocess.run(
                ['defaults', 'write', 'com.google.Chrome', name, '-bool', 'false'],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                check=False,
            )
            if res.returncode != 0:
                return {
                    'applied': False,
                    'scope': None,
                    'warning': f'Could not set macOS Chrome policy for {name}.',
                }

        _atomic_write_text(
            state_path,
            json.dumps({'platform': 'darwin', 'defaults': entries}, indent=2),
        )
        return {'applied': True, 'scope': 'com.google.Chrome defaults', 'warning': None}

    # Linux managed Chrome policies
    policy_dirs = [Path('/etc/opt/chrome/policies/managed')]
    if Path('/etc/chromium').is_dir():
        policy_dirs.append(Path('/etc/chromium/policies/managed'))

    if not block_media:
        if not state_path.is_file():
            return {'applied': False, 'scope': None, 'warning': None}
        try:
            state = json.loads(state_path.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            state = {}
        removed = []
        warnings = []
        for raw_path in state.get('files', []) if isinstance(state, dict) else []:
            path = Path(raw_path)
            try:
                path.unlink(missing_ok=True)
                removed.append(str(path))
            except OSError as exc:
                warnings.append(f'Could not remove {path}: {exc}')
        if not warnings:
            state_path.unlink(missing_ok=True)
        return {
            'applied': bool(removed),
            'scope': ', '.join(removed) if removed else None,
            'warning': '; '.join(warnings) if warnings else None,
        }

    written = []
    last_error = None
    policy_payload = json.dumps(
        {'VideoCaptureAllowed': False, 'AudioCaptureAllowed': False},
        indent=2,
    ) + '\n'
    for policy_dir in policy_dirs:
        target = policy_dir / LINUX_CHROME_POLICY_FILENAME
        try:
            _atomic_write_text(target, policy_payload)
            written.append(str(target))
        except OSError as exc:
            last_error = exc

    if not written:
        return {
            'applied': False,
            'scope': None,
            'warning': (
                'Could not lock Chrome system policy (requires root write access to '
                f'/etc/opt/chrome/policies/managed/): {last_error}'
            ),
        }

    _atomic_write_text(
        state_path,
        json.dumps({'platform': 'linux', 'files': written}, indent=2),
    )
    return {'applied': True, 'scope': ', '.join(written), 'warning': None}


def configure_tor_browser_media_policy(
    tb_exe=None,
    profile_dir=None,
    distribution_dir=None,
    block_media=True,
):
    dist_dir = (
        Path(distribution_dir)
        if distribution_dir
        else find_tor_browser_distribution_dir(tb_exe=tb_exe, profile_dir=profile_dir)
    )
    if dist_dir is None:
        return {
            'applied': False,
            'path': None,
            'warning': (
                'Could not locate Tor Browser distribution directory to lock camera/microphone policy.'
                if block_media
                else None
            ),
        }

    policy_path = dist_dir / 'policies.json'
    state_path = dist_dir / TOR_POLICY_STATE_FILE

    if not block_media:
        if not state_path.is_file():
            return {'applied': False, 'path': policy_path, 'warning': None}
        try:
            state = json.loads(state_path.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            state = {}

        try:
            if policy_path.is_file():
                try:
                    data = json.loads(policy_path.read_text(encoding='utf-8'))
                except (OSError, ValueError):
                    data = {}
                if not isinstance(data, dict):
                    data = {}

                policies = data.get('policies')
                if isinstance(policies, dict):
                    permissions = policies.get('Permissions')
                    if isinstance(permissions, dict):
                        orig_perms = state.get('original_permissions', {})
                        for perm_key in ('Camera', 'Microphone'):
                            orig = orig_perms.get(perm_key, {})
                            if orig.get('present'):
                                permissions[perm_key] = orig.get('value')
                            else:
                                permissions.pop(perm_key, None)
                        if not permissions:
                            policies.pop('Permissions', None)

                    preferences = policies.get('Preferences')
                    if isinstance(preferences, dict):
                        orig_nav = state.get('original_media_navigator', {})
                        if orig_nav.get('present'):
                            preferences['media.navigator.enabled'] = orig_nav.get('value')
                        else:
                            preferences.pop('media.navigator.enabled', None)
                        if not preferences:
                            policies.pop('Preferences', None)

                    if not policies:
                        data.pop('policies', None)

                if not state.get('existed') and not data:
                    policy_path.unlink(missing_ok=True)
                else:
                    _atomic_write_text(policy_path, json.dumps(data, indent=2) + '\n')

            state_path.unlink(missing_ok=True)
            if state.get('created_dir'):
                try:
                    dist_dir.rmdir()
                except OSError:
                    pass
            return {'applied': True, 'path': policy_path, 'warning': None}
        except OSError as exc:
            return {
                'applied': False,
                'path': policy_path,
                'warning': f'Could not unlock Tor Browser policy ({policy_path}): {exc}',
            }

    created_dir = not dist_dir.exists()
    existed = policy_path.is_file()
    data = {}
    if existed:
        try:
            loaded = json.loads(policy_path.read_text(encoding='utf-8'))
            if isinstance(loaded, dict):
                data = loaded
        except (OSError, ValueError):
            try:
                shutil.copy2(policy_path, policy_path.with_suffix('.json.bak'))
            except OSError:
                pass
            data = {}

    policies = data.get('policies')
    if not isinstance(policies, dict):
        policies = {}
        data['policies'] = policies

    permissions = policies.get('Permissions')
    if not isinstance(permissions, dict):
        permissions = {}
        policies['Permissions'] = permissions

    preferences = policies.get('Preferences')
    if not isinstance(preferences, dict):
        preferences = {}
        policies['Preferences'] = preferences

    if not state_path.is_file():
        other_state = {}
        other_state_path = dist_dir / TOR_AD_POLICY_STATE_FILE
        if other_state_path.is_file():
            try:
                loaded_other = json.loads(other_state_path.read_text(encoding='utf-8'))
                if isinstance(loaded_other, dict):
                    other_state = loaded_other
            except (OSError, ValueError):
                other_state = {}
        state = {
            'existed': other_state.get('existed', existed),
            'created_dir': other_state.get('created_dir', created_dir),
            'original_permissions': {
                'Camera': {
                    'present': 'Camera' in permissions,
                    'value': permissions.get('Camera'),
                },
                'Microphone': {
                    'present': 'Microphone' in permissions,
                    'value': permissions.get('Microphone'),
                },
            },
            'original_media_navigator': {
                'present': 'media.navigator.enabled' in preferences,
                'value': preferences.get('media.navigator.enabled'),
            },
        }
    else:
        state = None

    permissions['Camera'] = {
        'Allow': [],
        'BlockNewRequests': True,
        'Locked': True,
    }
    permissions['Microphone'] = {
        'Allow': [],
        'BlockNewRequests': True,
        'Locked': True,
    }
    preferences['media.navigator.enabled'] = {
        'Value': False,
        'Status': 'locked',
    }

    try:
        _atomic_write_text(policy_path, json.dumps(data, indent=2) + '\n')
        if state is not None:
            _atomic_write_text(state_path, json.dumps(state, indent=2) + '\n')
        return {'applied': True, 'path': policy_path, 'warning': None}
    except OSError as exc:
        return {
            'applied': False,
            'path': policy_path,
            'warning': (
                f'Could not lock Tor Browser policy ({policy_path}): {exc}. '
                'Run as Administrator if Tor Browser is installed in Program Files.'
            ),
        }


def load_ad_block_domains(custom_list_path=None):
    domains = set(DEFAULT_AD_BLOCK_DOMAINS)
    candidates = []
    if custom_list_path:
        candidates.append(Path(custom_list_path))
    else:
        candidates.append(BASE_DIR / ADBLOCK_CUSTOM_LIST_FILENAME)
        if RUNTIME_DIR != BASE_DIR:
            candidates.append(RUNTIME_DIR / ADBLOCK_CUSTOM_LIST_FILENAME)

    for path in candidates:
        if not path.is_file():
            continue
        try:
            for raw_line in path.read_text(encoding='utf-8', errors='ignore').splitlines():
                line = raw_line.split('#', 1)[0].strip().lower()
                if not line:
                    continue
                # Support hosts-file syntax ("0.0.0.0 ads.example.com") or plain domain lines
                parts = line.split()
                host = parts[-1] if len(parts) >= 2 and parts[0] in ('0.0.0.0', '127.0.0.1', '::', '::1') else parts[0]
                host = host.lstrip('*.').rstrip('.')
                if host and '.' in host and ' ' not in host:
                    domains.add(host)
        except OSError:
            pass
    return frozenset(domains)


def is_ad_domain(hostname, blocked_domains=None):
    if not hostname:
        return False
    domains = blocked_domains if blocked_domains is not None else DEFAULT_AD_BLOCK_DOMAINS
    host = hostname.strip().lower().rstrip('.')
    if not host:
        return False
    while True:
        if host in domains:
            return True
        dot = host.find('.')
        if dot == -1:
            return False
        host = host[dot + 1:]


def _recv_exact(sock, count):
    buf = bytearray()
    while len(buf) < count:
        chunk = sock.recv(count - len(buf))
        if not chunk:
            raise EOFError('Connection closed while reading SOCKS5 frame')
        buf.extend(chunk)
    return bytes(buf)


def _relay_bidirectional(sock_a, sock_b):
    sockets = [sock_a, sock_b]
    while sockets:
        try:
            readable, _, _ = select.select(sockets, [], [], 30.0)
        except (OSError, ValueError):
            break
        if not readable:
            continue
        for src in readable:
            dst = sock_b if src is sock_a else sock_a
            try:
                data = src.recv(65536)
            except OSError:
                return
            if not data:
                sockets.remove(src)
                try:
                    dst.shutdown(socket.SHUT_WR)
                except OSError:
                    pass
                continue
            try:
                dst.sendall(data)
            except OSError:
                return


class AdBlockSocksProxy:
    """Local SOCKS5 proxy that blocks ad/tracker domains and forwards everything else to Tor."""

    def __init__(self, upstream_host, upstream_port, domains=None, listen_host='127.0.0.1', listen_port=0):
        self.upstream_host = upstream_host
        self.upstream_port = int(upstream_port)
        self.domains = domains if domains is not None else load_ad_block_domains()
        self.listen_host = listen_host
        self.listen_port = int(listen_port)
        self._server_sock = None
        self._thread = None
        self._stop_event = threading.Event()
        self._lock = threading.Lock()
        self.blocked_count = 0
        self.port = None

    def start(self):
        srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        srv.bind((self.listen_host, self.listen_port))
        srv.listen(128)
        srv.settimeout(0.5)
        self._server_sock = srv
        self.port = srv.getsockname()[1]
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._accept_loop, daemon=True)
        self._thread.start()
        return self.port

    def stop(self):
        self._stop_event.set()
        if self._server_sock is not None:
            try:
                self._server_sock.close()
            except OSError:
                pass
            self._server_sock = None
        if self._thread is not None:
            self._thread.join(timeout=2.0)
            self._thread = None

    def _accept_loop(self):
        while not self._stop_event.is_set():
            try:
                client_sock, _ = self._server_sock.accept()
            except socket.timeout:
                continue
            except OSError:
                break
            worker = threading.Thread(target=self._handle_client, args=(client_sock,), daemon=True)
            worker.start()

    def _handle_client(self, client_sock):
        upstream_sock = None
        try:
            client_sock.settimeout(15.0)
            header = _recv_exact(client_sock, 2)
            if header[0] != 0x05:
                return
            nmethods = header[1]
            methods = _recv_exact(client_sock, nmethods)
            if 0x00 not in methods:
                client_sock.sendall(b'\x05\xff')
                return
            client_sock.sendall(b'\x05\x00')

            req_hdr = _recv_exact(client_sock, 4)
            ver, cmd, _rsv, atyp = req_hdr
            if ver != 0x05:
                return
            if cmd != 0x01:
                client_sock.sendall(b'\x05\x07\x00\x01\x00\x00\x00\x00\x00\x00')
                return

            target_domain = None
            if atyp == 0x01:
                raw_addr = _recv_exact(client_sock, 4)
            elif atyp == 0x03:
                dlen = _recv_exact(client_sock, 1)[0]
                host_bytes = _recv_exact(client_sock, dlen)
                raw_addr = bytes([dlen]) + host_bytes
                target_domain = host_bytes.decode('utf-8', errors='ignore')
            elif atyp == 0x04:
                raw_addr = _recv_exact(client_sock, 16)
            else:
                client_sock.sendall(b'\x05\x08\x00\x01\x00\x00\x00\x00\x00\x00')
                return
            port_bytes = _recv_exact(client_sock, 2)

            if target_domain and is_ad_domain(target_domain, self.domains):
                with self._lock:
                    self.blocked_count += 1
                client_sock.sendall(b'\x05\x02\x00\x01\x00\x00\x00\x00\x00\x00')
                return

            upstream_sock = socket.create_connection(
                (self.upstream_host, self.upstream_port),
                timeout=30.0,
            )
            upstream_sock.sendall(b'\x05\x01\x00')
            up_auth = _recv_exact(upstream_sock, 2)
            if up_auth != b'\x05\x00':
                client_sock.sendall(b'\x05\x01\x00\x01\x00\x00\x00\x00\x00\x00')
                return

            upstream_sock.sendall(bytes([0x05, 0x01, 0x00, atyp]) + raw_addr + port_bytes)
            up_rep_hdr = _recv_exact(upstream_sock, 4)
            rep_atyp = up_rep_hdr[3]
            if rep_atyp == 0x01:
                up_rep_addr = _recv_exact(upstream_sock, 4)
            elif rep_atyp == 0x03:
                rlen = _recv_exact(upstream_sock, 1)[0]
                up_rep_addr = bytes([rlen]) + _recv_exact(upstream_sock, rlen)
            elif rep_atyp == 0x04:
                up_rep_addr = _recv_exact(upstream_sock, 16)
            else:
                client_sock.sendall(b'\x05\x01\x00\x01\x00\x00\x00\x00\x00\x00')
                return
            up_rep_port = _recv_exact(upstream_sock, 2)
            client_sock.sendall(up_rep_hdr + up_rep_addr + up_rep_port)

            if up_rep_hdr[1] != 0x00:
                return

            client_sock.settimeout(None)
            upstream_sock.settimeout(None)
            _relay_bidirectional(client_sock, upstream_sock)
        except (EOFError, OSError):
            pass
        finally:
            try:
                client_sock.close()
            except OSError:
                pass
            if upstream_sock is not None:
                try:
                    upstream_sock.close()
                except OSError:
                    pass


def start_adblock_proxy(upstream_host=None, upstream_port=None, domains=None):
    global _adblock_proxy
    stop_adblock_proxy()
    proxy = AdBlockSocksProxy(
        upstream_host=upstream_host or toraddress,
        upstream_port=upstream_port if upstream_port is not None else torsocksport,
        domains=domains,
    )
    proxy.start()
    _adblock_proxy = proxy
    return proxy


def stop_adblock_proxy():
    global _adblock_proxy
    if _adblock_proxy is not None:
        _adblock_proxy.stop()
        _adblock_proxy = None


def configure_chrome_ad_blocking(profile_dir, block_ads=True):
    profile_path = Path(profile_dir)
    prefs_path = profile_path / 'Default' / 'Preferences'
    marker_path = profile_path / ADS_BLOCK_MARKER

    if not block_ads:
        if not marker_path.is_file():
            return False
        if prefs_path.is_file():
            try:
                prefs = json.loads(prefs_path.read_text(encoding='utf-8'))
            except (OSError, ValueError):
                prefs = None
            if isinstance(prefs, dict):
                profile_cfg = prefs.get('profile')
                if isinstance(profile_cfg, dict):
                    defaults = profile_cfg.get('default_content_setting_values')
                    if isinstance(defaults, dict):
                        for key in ('ads', 'popups'):
                            if defaults.get(key) == 2:
                                defaults.pop(key, None)
                    _atomic_write_text(prefs_path, json.dumps(prefs, indent=2))
        marker_path.unlink(missing_ok=True)
        return True

    prefs = {}
    if prefs_path.is_file():
        try:
            loaded = json.loads(prefs_path.read_text(encoding='utf-8'))
            if isinstance(loaded, dict):
                prefs = loaded
        except (OSError, ValueError):
            backup_path = prefs_path.with_suffix('.bak')
            try:
                shutil.copy2(prefs_path, backup_path)
            except OSError:
                pass
            prefs = {}

    profile_cfg = prefs.get('profile')
    if not isinstance(profile_cfg, dict):
        profile_cfg = {}
        prefs['profile'] = profile_cfg

    defaults = profile_cfg.get('default_content_setting_values')
    if not isinstance(defaults, dict):
        defaults = {}
        profile_cfg['default_content_setting_values'] = defaults

    defaults['ads'] = 2
    defaults['popups'] = 2

    _atomic_write_text(prefs_path, json.dumps(prefs, indent=2))
    _atomic_write_text(marker_path, 'blocked\n')
    return True


def configure_tor_browser_ad_policy(
    tb_exe=None,
    profile_dir=None,
    distribution_dir=None,
    block_ads=True,
    domains=None,
):
    dist_dir = (
        Path(distribution_dir)
        if distribution_dir
        else find_tor_browser_distribution_dir(tb_exe=tb_exe, profile_dir=profile_dir)
    )
    if dist_dir is None:
        return {
            'applied': False,
            'path': None,
            'rule_count': 0,
            'warning': (
                'Could not locate Tor Browser distribution directory to configure ad blocking.'
                if block_ads
                else None
            ),
        }

    policy_path = dist_dir / 'policies.json'
    state_path = dist_dir / TOR_AD_POLICY_STATE_FILE

    if not block_ads:
        if not state_path.is_file():
            return {'applied': False, 'path': policy_path, 'rule_count': 0, 'warning': None}
        try:
            state = json.loads(state_path.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            state = {}

        try:
            if policy_path.is_file():
                try:
                    data = json.loads(policy_path.read_text(encoding='utf-8'))
                except (OSError, ValueError):
                    data = {}
                if not isinstance(data, dict):
                    data = {}

                policies = data.get('policies')
                if isinstance(policies, dict):
                    for key in ('WebsiteFilter', 'EnableTrackingProtection', 'PopupBlocking'):
                        orig = state.get('originals', {}).get(key, {})
                        if orig.get('present'):
                            policies[key] = orig.get('value')
                        else:
                            policies.pop(key, None)
                    if not policies:
                        data.pop('policies', None)

                if not state.get('existed') and not data:
                    policy_path.unlink(missing_ok=True)
                else:
                    _atomic_write_text(policy_path, json.dumps(data, indent=2) + '\n')

            state_path.unlink(missing_ok=True)
            if state.get('created_dir'):
                try:
                    dist_dir.rmdir()
                except OSError:
                    pass
            return {'applied': True, 'path': policy_path, 'rule_count': 0, 'warning': None}
        except OSError as exc:
            return {
                'applied': False,
                'path': policy_path,
                'rule_count': 0,
                'warning': f'Could not remove Tor Browser ad-blocking policy ({policy_path}): {exc}',
            }

    ad_domains = sorted(domains if domains is not None else load_ad_block_domains())
    patterns = [f'*://*.{domain}/*' for domain in ad_domains[:FIREFOX_WEBSITE_FILTER_LIMIT]]

    created_dir = not dist_dir.exists()
    existed = policy_path.is_file()
    data = {}
    if existed:
        try:
            loaded = json.loads(policy_path.read_text(encoding='utf-8'))
            if isinstance(loaded, dict):
                data = loaded
        except (OSError, ValueError):
            try:
                shutil.copy2(policy_path, policy_path.with_suffix('.json.bak'))
            except OSError:
                pass
            data = {}

    policies = data.get('policies')
    if not isinstance(policies, dict):
        policies = {}
        data['policies'] = policies

    if not state_path.is_file():
        other_state = {}
        other_state_path = dist_dir / TOR_POLICY_STATE_FILE
        if other_state_path.is_file():
            try:
                loaded_other = json.loads(other_state_path.read_text(encoding='utf-8'))
                if isinstance(loaded_other, dict):
                    other_state = loaded_other
            except (OSError, ValueError):
                other_state = {}
        state = {
            'existed': other_state.get('existed', existed),
            'created_dir': other_state.get('created_dir', created_dir),
            'originals': {
                key: {
                    'present': key in policies,
                    'value': policies.get(key),
                }
                for key in ('WebsiteFilter', 'EnableTrackingProtection', 'PopupBlocking')
            },
        }
    else:
        state = None

    existing_wf = policies.get('WebsiteFilter')
    wf = dict(existing_wf) if isinstance(existing_wf, dict) else {}
    existing_blocks = wf.get('Block') if isinstance(wf.get('Block'), list) else []
    merged_blocks = []
    seen_blocks = set()
    for item in list(existing_blocks) + patterns:
        if item not in seen_blocks and len(merged_blocks) < FIREFOX_WEBSITE_FILTER_LIMIT:
            seen_blocks.add(item)
            merged_blocks.append(item)
    wf['Block'] = merged_blocks
    policies['WebsiteFilter'] = wf

    policies['EnableTrackingProtection'] = {
        'Value': True,
        'Locked': True,
        'Cryptomining': True,
        'Fingerprinting': True,
    }
    policies['PopupBlocking'] = {
        'Default': True,
        'Locked': True,
    }

    try:
        _atomic_write_text(policy_path, json.dumps(data, indent=2) + '\n')
        if state is not None:
            _atomic_write_text(state_path, json.dumps(state, indent=2) + '\n')
        return {
            'applied': True,
            'path': policy_path,
            'rule_count': len(merged_blocks),
            'warning': None,
        }
    except OSError as exc:
        return {
            'applied': False,
            'path': policy_path,
            'rule_count': 0,
            'warning': (
                f'Could not configure Tor Browser ad-blocking policy ({policy_path}): {exc}. '
                'Run as Administrator if Tor Browser is installed in Program Files.'
            ),
        }


def configure_chrome_media_blocking(profile_dir, block_media=True):
    profile_path = Path(profile_dir)
    prefs_path = profile_path / 'Default' / 'Preferences'
    marker_path = profile_path / MEDIA_BLOCK_MARKER

    if not block_media:
        if not marker_path.is_file():
            return False
        if prefs_path.is_file():
            try:
                prefs = json.loads(prefs_path.read_text(encoding='utf-8'))
            except (OSError, ValueError):
                prefs = None
            if isinstance(prefs, dict):
                profile_cfg = prefs.get('profile')
                if isinstance(profile_cfg, dict):
                    defaults = profile_cfg.get('default_content_setting_values')
                    if isinstance(defaults, dict):
                        for key in ('media_stream_camera', 'media_stream_mic'):
                            if defaults.get(key) == 2:
                                defaults.pop(key, None)
                    _atomic_write_text(prefs_path, json.dumps(prefs, indent=2))
        marker_path.unlink(missing_ok=True)
        return True

    prefs = {}
    if prefs_path.is_file():
        try:
            loaded = json.loads(prefs_path.read_text(encoding='utf-8'))
            if isinstance(loaded, dict):
                prefs = loaded
        except (OSError, ValueError):
            backup_path = prefs_path.with_suffix('.bak')
            try:
                shutil.copy2(prefs_path, backup_path)
            except OSError:
                pass
            prefs = {}

    profile_cfg = prefs.get('profile')
    if not isinstance(profile_cfg, dict):
        profile_cfg = {}
        prefs['profile'] = profile_cfg

    defaults = profile_cfg.get('default_content_setting_values')
    if not isinstance(defaults, dict):
        defaults = {}
        profile_cfg['default_content_setting_values'] = defaults

    defaults['media_stream_camera'] = 2
    defaults['media_stream_mic'] = 2

    content_settings = profile_cfg.get('content_settings')
    if isinstance(content_settings, dict):
        exceptions = content_settings.get('exceptions')
        if isinstance(exceptions, dict):
            for key in ('media_stream_camera', 'media_stream_mic'):
                site_rules = exceptions.get(key)
                if isinstance(site_rules, dict):
                    for origin in list(site_rules.keys()):
                        rule = site_rules.get(origin)
                        if isinstance(rule, dict) and rule.get('setting') == 1:
                            site_rules.pop(origin, None)

    _atomic_write_text(prefs_path, json.dumps(prefs, indent=2))
    _atomic_write_text(marker_path, 'blocked\n')
    return True


def _strip_tor_media_block(text):
    pattern = re.compile(
        r'\n?'
        + re.escape(TOR_MEDIA_BLOCK_START)
        + r'.*?'
        + re.escape(TOR_MEDIA_BLOCK_END)
        + r'\n?',
        flags=re.DOTALL,
    )
    cleaned = pattern.sub('\n', text)
    cleaned = cleaned.strip()
    return (cleaned + '\n') if cleaned else ''


def configure_tor_browser_media_blocking(profile_dir=None, block_media=True, tb_exe=None):
    profile_path = Path(profile_dir) if profile_dir else find_tor_browser_profile(tb_exe=tb_exe)
    if profile_path is None or not profile_path.is_dir():
        return None, False

    user_js = profile_path / 'user.js'
    prefs_js = profile_path / 'prefs.js'
    marker_path = profile_path / MEDIA_BLOCK_MARKER

    existing_user_js = ''
    if user_js.is_file():
        existing_user_js = user_js.read_text(encoding='utf-8', errors='replace')

    if not block_media:
        has_managed_block = marker_path.is_file() or (TOR_MEDIA_BLOCK_START in existing_user_js)
        if not has_managed_block:
            return profile_path, False

        cleaned_user_js = _strip_tor_media_block(existing_user_js)
        if cleaned_user_js:
            _atomic_write_text(user_js, cleaned_user_js)
        elif user_js.is_file():
            user_js.unlink()

        if prefs_js.is_file():
            pref_names = '|'.join(re.escape(name) for name in TOR_MEDIA_BLOCK_PREFS)
            pref_line_re = re.compile(
                rf'^\s*user_pref\(\s*"(?:{pref_names})"\s*,.*\);\s*$'
            )
            prefs_lines = prefs_js.read_text(encoding='utf-8', errors='replace').splitlines(keepends=True)
            filtered_lines = [line for line in prefs_lines if not pref_line_re.match(line)]
            if len(filtered_lines) != len(prefs_lines):
                _atomic_write_text(prefs_js, ''.join(filtered_lines))

        marker_path.unlink(missing_ok=True)
        return profile_path, True

    block_lines = [
        TOR_MEDIA_BLOCK_START,
        'user_pref("permissions.default.camera", 2);',
        'user_pref("permissions.default.microphone", 2);',
        'user_pref("media.navigator.enabled", false);',
        TOR_MEDIA_BLOCK_END,
    ]
    cleaned_user_js = _strip_tor_media_block(existing_user_js)
    new_user_js = (cleaned_user_js + '\n' if cleaned_user_js else '') + '\n'.join(block_lines) + '\n'
    _atomic_write_text(user_js, new_user_js)
    _atomic_write_text(marker_path, 'blocked\n')
    return profile_path, True


def launch_tor_browser(display=True, block_media=False, block_ads=False):
    tb_exe = find_tor_browser_executable()
    if tb_exe is None:
        return None

    profile_path, changed = configure_tor_browser_media_blocking(
        block_media=block_media,
        tb_exe=tb_exe,
    )
    policy_res = configure_tor_browser_media_policy(
        tb_exe=tb_exe,
        profile_dir=profile_path,
        block_media=block_media,
    )
    ad_policy_res = configure_tor_browser_ad_policy(
        tb_exe=tb_exe,
        profile_dir=profile_path,
        block_ads=block_ads,
    )
    if display:
        if block_media:
            if profile_path is not None:
                print(
                    '  [' + Fore.GREEN + '+' + Style.RESET_ALL
                    + f'] Camera and microphone access blocked in Tor Browser profile ({profile_path})'
                )
            else:
                print(
                    '  [' + Fore.RED + '!' + Style.RESET_ALL
                    + '] Could not locate Tor Browser profile directory to block camera and microphone.'
                )
            if policy_res['applied']:
                print(
                    '  [' + Fore.GREEN + '+' + Style.RESET_ALL
                    + f'] Locked camera and microphone policy in Tor Browser ({policy_res["path"]}) — user cannot allow in settings'
                )
            elif policy_res['warning']:
                print('  [' + Fore.YELLOW + '!' + Style.RESET_ALL + f'] {policy_res["warning"]}')
        else:
            if changed or policy_res['applied']:
                print(
                    '  [' + Fore.GREEN + '+' + Style.RESET_ALL
                    + '] Unlocked and restored default camera and microphone settings in Tor Browser'
                )
            if policy_res['warning']:
                print('  [' + Fore.YELLOW + '!' + Style.RESET_ALL + f'] {policy_res["warning"]}')

        if block_ads:
            if ad_policy_res['applied']:
                print(
                    '  [' + Fore.GREEN + '+' + Style.RESET_ALL
                    + f'] Ad & tracker blocking enabled in Tor Browser ({ad_policy_res["rule_count"]} domain rules + tracking/popup protection)'
                )
            elif ad_policy_res['warning']:
                print('  [' + Fore.YELLOW + '!' + Style.RESET_ALL + f'] {ad_policy_res["warning"]}')
        else:
            if ad_policy_res['applied']:
                print(
                    '  [' + Fore.GREEN + '+' + Style.RESET_ALL
                    + '] Removed ad-blocking policy from Tor Browser'
                )
            if ad_policy_res['warning']:
                print('  [' + Fore.YELLOW + '!' + Style.RESET_ALL + f'] {ad_policy_res["warning"]}')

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


def choose_block_media(browser='chrome'):
    browser_label = 'Tor Browser' if browser == 'tor' else 'Google Chrome'
    while True:
        try:
            choice = input(
                f'\n  Block camera and microphone access in {browser_label}? [y/N]: '
            ).strip().lower()
        except EOFError:
            return False
        if choice in ('', 'n', 'no'):
            return False
        if choice in ('y', 'yes'):
            return True
        print(
            '  [' + Fore.RED + '!' + Style.RESET_ALL
            + '] Invalid choice. Enter y (yes) or n (no).'
        )


def choose_block_ads(browser='chrome'):
    browser_label = 'Tor Browser' if browser == 'tor' else 'Google Chrome'
    while True:
        try:
            choice = input(
                f'\n  Block ads and trackers in {browser_label}? [y/N]: '
            ).strip().lower()
        except EOFError:
            return False
        if choice in ('', 'n', 'no'):
            return False
        if choice in ('y', 'yes'):
            return True
        print(
            '  [' + Fore.RED + '!' + Style.RESET_ALL
            + '] Invalid choice. Enter y (yes) or n (no).'
        )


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


def _wait_for_tor_browser(display=True, timeout=120, block_media=False, block_ads=False):
    try:
        with Controller.from_port(address=toraddress, port=torport) as c:
            c.authenticate(password=torpassword)
            _wait_for_bootstrap(c, display=display)
        profile_path, changed = configure_tor_browser_media_blocking(block_media=block_media)
        policy_res = configure_tor_browser_media_policy(
            profile_dir=profile_path,
            block_media=block_media,
        )
        ad_policy_res = configure_tor_browser_ad_policy(
            profile_dir=profile_path,
            block_ads=block_ads,
        )
        if display:
            needs_restart = False
            if block_media:
                if profile_path is not None:
                    print(
                        '  [' + Fore.GREEN + '+' + Style.RESET_ALL
                        + f'] Configured camera and microphone blocking in Tor Browser profile ({profile_path})'
                    )
                    needs_restart = True
                else:
                    print(
                        '  [' + Fore.RED + '!' + Style.RESET_ALL
                        + '] Could not locate Tor Browser profile directory to block camera and microphone.'
                    )
                if policy_res['applied']:
                    print(
                        '  [' + Fore.GREEN + '+' + Style.RESET_ALL
                        + f'] Locked camera and microphone policy in Tor Browser ({policy_res["path"]}) — user cannot allow in settings'
                    )
                    needs_restart = True
                elif policy_res['warning']:
                    print('  [' + Fore.YELLOW + '!' + Style.RESET_ALL + f'] {policy_res["warning"]}')
            else:
                if changed or policy_res['applied']:
                    print(
                        '  [' + Fore.GREEN + '+' + Style.RESET_ALL
                        + '] Unlocked and restored default camera and microphone settings in Tor Browser.'
                    )
                    needs_restart = True
                if policy_res['warning']:
                    print('  [' + Fore.YELLOW + '!' + Style.RESET_ALL + f'] {policy_res["warning"]}')

            if block_ads:
                if ad_policy_res['applied']:
                    print(
                        '  [' + Fore.GREEN + '+' + Style.RESET_ALL
                        + f'] Ad & tracker blocking enabled in Tor Browser ({ad_policy_res["rule_count"]} domain rules + tracking/popup protection)'
                    )
                    needs_restart = True
                elif ad_policy_res['warning']:
                    print('  [' + Fore.YELLOW + '!' + Style.RESET_ALL + f'] {ad_policy_res["warning"]}')
            else:
                if ad_policy_res['applied']:
                    print(
                        '  [' + Fore.GREEN + '+' + Style.RESET_ALL
                        + '] Removed ad-blocking policy from Tor Browser.'
                    )
                    needs_restart = True
                if ad_policy_res['warning']:
                    print('  [' + Fore.YELLOW + '!' + Style.RESET_ALL + f'] {ad_policy_res["warning"]}')

            if needs_restart:
                print(
                    '  [' + Fore.YELLOW + '!' + Style.RESET_ALL
                    + '] Tor Browser is already running. Restart Tor Browser for policy changes to take effect.'
                )
        return
    except (SocketError, AuthenticationFailure, ControllerError, OSError):
        pass

    proc = launch_tor_browser(display=display, block_media=block_media, block_ads=block_ads)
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


def launch_chrome(
    url='https://check.torproject.org',
    profile_dir=None,
    display=True,
    block_media=False,
    block_ads=False,
):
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
    media_changed = configure_chrome_media_blocking(profile_path, block_media=block_media)
    policy_res = configure_chrome_media_policy(block_media=block_media)
    ads_changed = configure_chrome_ad_blocking(profile_path, block_ads=block_ads)

    proxy_host = toraddress
    proxy_port = torsocksport
    ad_domain_count = 0
    if block_ads:
        ad_domains = load_ad_block_domains()
        ad_domain_count = len(ad_domains)
        ad_proxy = start_adblock_proxy(
            upstream_host=toraddress,
            upstream_port=torsocksport,
            domains=ad_domains,
        )
        proxy_host = ad_proxy.listen_host
        proxy_port = ad_proxy.port
    else:
        stop_adblock_proxy()

    cmd = [
        str(chrome_exe),
        f'--proxy-server=socks5://{proxy_host}:{proxy_port}',
        '--host-resolver-rules=MAP * ~NOTFOUND , EXCLUDE 127.0.0.1',
        f'--user-data-dir={profile_path}',
        '--no-first-run',
        '--no-default-browser-check',
    ]
    if block_media:
        cmd.append('--deny-permission-prompts')
    cmd.append(url)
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
        if block_ads:
            print(
                '  [' + Fore.GREEN + '+' + Style.RESET_ALL
                + f'] Launched Chrome routed through Ad-Blocking Tor proxy (socks5://{proxy_host}:{proxy_port} -> Tor {torsocksport})'
            )
            print(
                '  [' + Fore.GREEN + '+' + Style.RESET_ALL
                + f'] Ad & tracker blocking active ({ad_domain_count} domains + Chrome intrusive ad/popup blocking)'
            )
        else:
            print(
                '  [' + Fore.GREEN + '+' + Style.RESET_ALL
                + f'] Launched Chrome routed through Tor (socks5://{toraddress}:{torsocksport})'
            )
            if ads_changed:
                print(
                    '  [' + Fore.GREEN + '+' + Style.RESET_ALL
                    + '] Restored default ad/popup settings for Chrome profile'
                )
        if block_media:
            print(
                '  [' + Fore.GREEN + '+' + Style.RESET_ALL
                + '] Camera and microphone access blocked for Chrome profile'
            )
            if policy_res['applied']:
                print(
                    '  [' + Fore.GREEN + '+' + Style.RESET_ALL
                    + f'] Locked Chrome camera and microphone policy ({policy_res["scope"]}) — user cannot allow in settings'
                )
            elif policy_res['warning']:
                print('  [' + Fore.YELLOW + '!' + Style.RESET_ALL + f'] {policy_res["warning"]}')
        else:
            if media_changed or policy_res['applied']:
                print(
                    '  [' + Fore.GREEN + '+' + Style.RESET_ALL
                    + '] Unlocked and restored default camera and microphone settings for Chrome'
                )
            if policy_res['warning']:
                print('  [' + Fore.YELLOW + '!' + Style.RESET_ALL + f'] {policy_res["warning"]}')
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


def validateEnv(auto_start=True, browser=None, block_media=False, block_ads=False):
    # Make sure the environment and local Tor ControlPort are ready before starting
    print(
        '  [' + Fore.GREEN + '+' + Style.RESET_ALL + '] OS Check: '
        + Fore.GREEN + sys.platform + Style.RESET_ALL
    )
    if browser == 'tor':
        try:
            _wait_for_tor_browser(display=True, block_media=block_media, block_ads=block_ads)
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
    stop_adblock_proxy()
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
    media_group = parser.add_mutually_exclusive_group()
    media_group.add_argument(
        '--block-media',
        action='store_true',
        help='Block and lock camera and microphone access in the launched browser (Chrome or Tor Browser)',
    )
    media_group.add_argument(
        '--allow-media',
        action='store_true',
        help='Allow default camera and microphone behavior without prompting',
    )
    ads_group = parser.add_mutually_exclusive_group()
    ads_group.add_argument(
        '--block-ads',
        action='store_true',
        help='Block ads, trackers, and pop-ups in the launched browser (Chrome or Tor Browser)',
    )
    ads_group.add_argument(
        '--allow-ads',
        action='store_true',
        help='Allow default ad behavior without prompting',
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
        interactive_selection = False
        if not args.once and not args.no_chrome and selected_browser is None:
            selected_browser = choose_browser()
            interactive_selection = True

        if args.block_media:
            block_media = True
        elif args.allow_media:
            block_media = False
        elif interactive_selection:
            block_media = choose_block_media(browser=selected_browser)
        else:
            block_media = False

        if args.block_ads:
            block_ads = True
        elif args.allow_ads:
            block_ads = False
        elif interactive_selection:
            block_ads = choose_block_ads(browser=selected_browser)
        else:
            block_ads = False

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

        validateEnv(
            auto_start=not args.no_auto_start,
            browser=selected_browser,
            block_media=block_media,
            block_ads=block_ads,
        )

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
                launch_chrome(
                    url=args.url,
                    display=True,
                    block_media=block_media,
                    block_ads=block_ads,
                )
            rotation_interval = None if args.manual else args.interval
            run_rotation_loop(
                interval=rotation_interval,
                browser=selected_browser or 'chrome',
            )
            stop_adblock_proxy()
    except (TorControllerError, RuntimeError) as exc:
        print('\n  [' + Fore.RED + '!' + Style.RESET_ALL + f'] {exc}', flush=True)
        if IS_FROZEN:
            try:
                input('\n  Press Enter to exit...')
            except (EOFError, KeyboardInterrupt):
                pass
        sys.exit(1)
