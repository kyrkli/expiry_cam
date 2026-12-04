"""HTTP client for the main station (Pi 5 server).

The server may have several addresses (config.SERVER_URLS): at home the local one, away from
home the Tailscale one. The client uses whichever answers, preferring the first.
"""
import logging
import threading
import time
from pathlib import Path

import requests
from urllib3.exceptions import NewConnectionError

import config

log = logging.getLogger("client")

# (connect, read) timeouts in seconds. OCR alone can take up to ~10 s on the Pi 5,
# and the first photo after a server restart also waits for the model to load.
IMAGE_TIMEOUT = (5, 45)
BARCODE_TIMEOUT = (5, 15)
HEALTH_TIMEOUT = (2, 3)
OFFLINE_AFTER_FAILS = 2     # health checks in a row, so one Wi-Fi hiccup does not flicker
PREFER_EVERY = 6            # on a fallback address: try the preferred one every 6th check

# No requests.Session on purpose: a fresh connection per request avoids reusing
# keep-alive sockets that the server already closed. Scans are seconds apart anyway.


class ServerError(Exception):
    """Short message, it is shown on the OLED as is."""


# --- connection status -----------------------------------------------------------
_status_lock = threading.Lock()
_online = None          # None = not checked yet, then True / False
_on_change = None       # callback(online: bool), set by start_monitor()
_active = 0             # index in _urls() of the address that answered last


def _urls() -> list:
    """Server addresses in order of preference (old configs have a single SERVER_URL)."""
    urls = getattr(config, "SERVER_URLS", None) or [config.SERVER_URL]
    return [u.rstrip("/") for u in urls]


def _order(prefer_first: bool = False) -> list:
    """Indexes of the addresses to try: the active one first, then the rest in order.
    prefer_first: the preferred (first) address first, e.g. to notice being back home."""
    n = len(_urls())
    first = 0 if prefer_first else min(_active, n - 1)
    return [first] + [i for i in range(n) if i != first]


def _use(i: int) -> None:
    """Remember the address that answered; log when it changes."""
    global _active
    with _status_lock:
        changed = i != _active
        _active = i
    if changed:
        log.info("server reachable via %s", _urls()[i])


def is_online():
    return _online


def _report(online: bool) -> None:
    """Remember the server state; call the callback only when it changes."""
    global _online
    with _status_lock:
        if online == _online:
            return
        _online = online
    log.info("server %s", "online" if online else "OFFLINE")
    if _on_change:
        _on_change(online)


def check_health(url: str) -> bool:
    try:
        r = requests.get(url + "/health", timeout=HEALTH_TIMEOUT)
        return r.status_code == 200 and r.json().get("status") == "ok"
    except (requests.RequestException, ValueError):
        return False


def _probe(prefer_first: bool = False) -> bool:
    """Find an address that answers; it becomes the active one."""
    urls = _urls()
    for i in _order(prefer_first):
        if check_health(urls[i]):
            _use(i)
            return True
    return False


def start_monitor(on_change) -> None:
    """Background thread: ping /health, faster while the server is offline."""
    global _on_change
    _on_change = on_change
    interval = getattr(config, "SERVER_CHECK_S", 10)

    def loop():
        fails = 0
        checks = 0
        while True:
            checks += 1
            # Online through a fallback address: look for the preferred one now and then
            if _probe(prefer_first=_active != 0 and checks % PREFER_EVERY == 0):
                fails = 0
                _report(True)
            else:
                fails += 1
                if fails >= OFFLINE_AFTER_FAILS or _online is None:
                    _report(False)
            if 0 < fails < OFFLINE_AFTER_FAILS:
                time.sleep(2)          # confirm a failure quickly
            elif _online:
                time.sleep(interval)
            else:
                time.sleep(min(interval, 5))   # offline: notice the server coming back soon

    threading.Thread(target=loop, daemon=True, name="server-monitor").start()


# --- requests ----------------------------------------------------------------------
def _not_sent(e: requests.ConnectionError) -> bool:
    """True if the connection was never made (name not found, refused, connect timeout):
    the request did not reach the server, so it is safe to send it to another address.
    A connection lost in the middle may have reached it: that one is never sent twice."""
    if isinstance(e, requests.ConnectTimeout):
        return True
    reason = getattr(e.args[0], "reason", None) if e.args else None
    return isinstance(reason, NewConnectionError)


def _post(path: str, timeout, rewind=None, **kwargs) -> dict:
    """POST to the active address; if it cannot be reached, to the others.
    rewind: called before another attempt (an upload must start from the beginning)."""
    urls = _urls()
    order = _order()
    for n, i in enumerate(order):
        url = urls[i] + path
        try:
            r = requests.post(url, timeout=timeout, **kwargs)
        except requests.ConnectionError as e:
            log.warning("POST %s: %s", url, e)
            if _not_sent(e) and n + 1 < len(order):
                if rewind:
                    rewind()
                continue                    # try the next address
            _report(False)
            raise ServerError("No server") from e
        except requests.Timeout as e:
            log.warning("POST %s: timeout", url)
            raise ServerError("Server timeout") from e
        _use(i)
        break
    _report(True)       # any HTTP answer means the server is reachable
    if r.status_code != 200:
        log.warning("POST %s: HTTP %d %s", url, r.status_code, r.text[:200])
        raise ServerError(f"Server error {r.status_code}")
    try:
        return r.json()
    except ValueError as e:
        raise ServerError("Bad server reply") from e


def send_image(path: Path) -> dict:
    """Upload a photo of the expiry date.

    Returns {"scan_id", "expiry", "expiry_display", "expires_on", "days_left",
             "expired", "raw_text", "ocr_seconds"}; scan_id is None if no date was found.
    The local file is deleted after a successful upload unless KEEP_LOCAL_PHOTOS is set;
    on any error it stays in captures/.
    """
    path = Path(path)
    with path.open("rb") as f:
        res = _post("/image", IMAGE_TIMEOUT, rewind=lambda: f.seek(0),
                    files={"file": (path.name, f, "image/jpeg")})
    log.info("image %s -> scan %s, expiry %s, text %r",
             path.name, res.get("scan_id"), res.get("expiry"), res.get("raw_text"))
    if not getattr(config, "KEEP_LOCAL_PHOTOS", False):
        path.unlink(missing_ok=True)
    return res


def send_barcode(code: str, scan_id, no_date: bool = False) -> dict:
    """Send a barcode; scan_id links it to the last photo (None = no photo).
    no_date = the last photo found no date: save the product without one.

    Returns {"barcode", "product", "brand", "quantity", "scan_id", "expiry_display",
             "count", "saved"}.
    """
    body = {"barcode": code, "scan_id": scan_id}
    if no_date:
        body["no_date"] = True
    res = _post("/barcode", BARCODE_TIMEOUT, json=body)
    log.info("barcode %s (scan %s) -> %s", code, scan_id, res.get("product"))
    return res
