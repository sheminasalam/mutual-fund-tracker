"""Remote/manual NAV endpoint configuration for Mutual Fund Tracker.

Only the AMFI latest-NAV and AMFI historical-reference endpoints are managed
here. MFAPI historical graph/transaction/SIP operations remain independent.
"""
from __future__ import annotations

import json
import threading
import time
from datetime import datetime, timezone
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import HTTPRedirectHandler, Request, build_opener

REMOTE_CONFIG_URL = (
    "https://raw.githubusercontent.com/sheminasalam/mutual-fund-tracker/"
    "main/mutual-fund-tracker-src/data/nav_sources.json"
)
REMOTE_CONFIG_CHECK_SECONDS = 6 * 60 * 60
HISTORY_REQUEST_MIN_INTERVAL_SECONDS = 60 * 60
# Backwards-compatible name for tests or installations importing the old constant.
HISTORY_FAILURE_COOLDOWN_SECONDS = HISTORY_REQUEST_MIN_INTERVAL_SECONDS
MAX_CONFIG_BYTES = 32 * 1024
MAX_URLS_PER_SOURCE = 2
_HISTORY_ATTEMPT_LOCK = threading.Lock()


class _RemoteConfigRedirectGuard(HTTPRedirectHandler):
    """Only follow HTTPS redirects within GitHub's raw-content hosts."""

    _allowed_hosts = frozenset(("raw.githubusercontent.com", "githubusercontent.com"))

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        parsed = urlparse(newurl)
        if parsed.scheme != "https" or parsed.hostname not in self._allowed_hosts:
            raise URLError("Remote NAV configuration redirected to an unapproved host")
        return super().redirect_request(req, fp, code, msg, headers, newurl)

DEFAULT_CONFIG = {
    "schema_version": 1,
    "revision": 1,
    "latest_nav_urls": [
        "https://portal.amfiindia.com/spages/NAVAll.txt",
    ],
    "historical_nav_urls": [
        "https://portal.amfiindia.com/DownloadNAVHistoryReport_Po.aspx?frmdt={date}",
    ],
}


def _setting(db, key: str, default: str = "") -> str:
    value = db.get_setting(key, default)
    return str(value if value is not None else default)


def _default_config() -> dict:
    return json.loads(json.dumps(DEFAULT_CONFIG))


def _validate_endpoint(value: object, *, historical: bool) -> str:
    if not isinstance(value, str):
        raise ValueError("NAV source URL must be text")
    url = value.strip()
    if not url or len(url) > 2048:
        raise ValueError("NAV source URL is empty or too long")
    parsed = urlparse(url)
    if parsed.scheme != "https" or parsed.hostname != "portal.amfiindia.com":
        raise ValueError("NAV URLs must use HTTPS on portal.amfiindia.com")
    if parsed.username or parsed.password or parsed.fragment:
        raise ValueError("NAV URL must not contain credentials or a fragment")
    if parsed.port not in (None, 443):
        raise ValueError("NAV URL must use the standard HTTPS port")
    if any(ch in url for ch in "\r\n\t"):
        raise ValueError("NAV URL contains invalid whitespace")
    if historical:
        # AMFI's supported history report is a single-date request. Do not let
        # remote/manual configuration silently introduce range parameters such
        # as todt/tp or any alternate date-range query format.
        if parsed.query != "frmdt={date}":
            raise ValueError(
                "Historical NAV URL must use only the single-date frmdt={date} parameter"
            )
        if url.count("{date}") != 1:
            raise ValueError("Historical NAV URL must contain exactly one {date} placeholder")
        if "{" in url.replace("{date}", "") or "}" in url.replace("{date}", ""):
            raise ValueError("Historical NAV URL contains an unsupported placeholder")
    elif "{" in url or "}" in url:
        raise ValueError("Latest NAV URL must not contain placeholders")
    return url


def validate_config(payload: object) -> dict:
    if not isinstance(payload, dict):
        raise ValueError("Remote NAV configuration must be a JSON object")
    if payload.get("schema_version") != 1:
        raise ValueError("Unsupported NAV configuration schema version")
    revision = payload.get("revision")
    if isinstance(revision, bool) or not isinstance(revision, int) or revision < 1:
        raise ValueError("NAV configuration revision must be a positive integer")

    result = {"schema_version": 1, "revision": revision}
    for key, historical in (("latest_nav_urls", False), ("historical_nav_urls", True)):
        values = payload.get(key)
        if not isinstance(values, list) or not values or len(values) > MAX_URLS_PER_SOURCE:
            raise ValueError(f"{key} must contain one or two URLs")
        clean = []
        for value in values:
            url = _validate_endpoint(value, historical=historical)
            if url not in clean:
                clean.append(url)
        if not clean:
            raise ValueError(f"{key} contains no usable URLs")
        result[key] = clean
    return result


def _read_json_setting(db, key: str, fallback):
    try:
        value = json.loads(_setting(db, key, ""))
        return value
    except (TypeError, ValueError, json.JSONDecodeError):
        return fallback


def _manual_urls(db, source: str) -> list[str]:
    historical = source == "historical_nav_urls"
    prefix = "nav_manual_historical" if historical else "nav_manual_latest"
    primary = _setting(db, f"{prefix}_primary", "").strip()
    backup = _setting(db, f"{prefix}_backup", "").strip()
    defaults = DEFAULT_CONFIG[source]
    if not primary:
        primary = defaults[0]
    urls = [_validate_endpoint(primary, historical=historical)]
    if backup:
        checked = _validate_endpoint(backup, historical=historical)
        if checked not in urls:
            urls.append(checked)
    return urls


def update_settings(db, data: dict) -> None:
    """Persist mode and manual URLs without touching financial data."""
    mode = str(data.get("nav_source_mode", _setting(db, "nav_source_mode", "remote"))).strip().lower()
    if mode not in ("remote", "manual"):
        raise ValueError("NAV source mode must be remote or manual")

    fields = (
        ("latest_nav_primary", "nav_manual_latest_primary", False),
        ("latest_nav_backup", "nav_manual_latest_backup", False),
        ("historical_nav_primary", "nav_manual_historical_primary", True),
        ("historical_nav_backup", "nav_manual_historical_backup", True),
    )
    # Validate values supplied by the UI before persisting any of them.
    validated = []
    for input_key, setting_key, historical in fields:
        if input_key in data:
            value = str(data.get(input_key) or "").strip()
            if value:
                value = _validate_endpoint(value, historical=historical)
            validated.append((setting_key, value))

    for setting_key, value in validated:
        db.set_setting(setting_key, value)
    db.set_setting("nav_source_mode", mode)


def _fetch_remote_config() -> dict:
    request = Request(
        REMOTE_CONFIG_URL,
        headers={
            "User-Agent": "HomeAssistant-MutualFundTracker/1.0",
            "Accept": "application/json,text/plain;q=0.9,*/*;q=0.1",
            "Cache-Control": "no-cache",
        },
    )
    opener = build_opener(_RemoteConfigRedirectGuard())
    with opener.open(request, timeout=12) as response:
        final_url = urlparse(response.geturl())
        if final_url.scheme != "https" or final_url.hostname not in (
            "raw.githubusercontent.com",
            "githubusercontent.com",
        ):
            raise ValueError("Remote NAV configuration redirected to an untrusted host")
        raw = response.read(MAX_CONFIG_BYTES + 1)
    if len(raw) > MAX_CONFIG_BYTES:
        raise ValueError("Remote NAV configuration exceeds the size limit")
    if not raw.strip():
        raise ValueError("Remote NAV configuration is empty")
    payload = json.loads(raw.decode("utf-8-sig"))
    return validate_config(payload)


def get_config(db, *, force: bool = False, check_remote: bool = True) -> dict:
    """Return effective URL lists; refresh remote config at most every six hours."""
    mode = _setting(db, "nav_source_mode", "remote").strip().lower()
    if mode == "manual":
        return {
            "schema_version": 1,
            "revision": 0,
            "latest_nav_urls": _manual_urls(db, "latest_nav_urls"),
            "historical_nav_urls": _manual_urls(db, "historical_nav_urls"),
        }

    if mode != "remote":
        # Recover from an unrecognised/corrupted preference without breaking NAV.
        mode = "remote"
        db.set_setting("nav_source_mode", mode)

    cached = _read_json_setting(db, "nav_remote_config_cache", None)
    try:
        cached = validate_config(cached) if cached is not None else None
    except ValueError:
        cached = None

    now = time.time()
    try:
        last_checked = float(_setting(db, "nav_remote_config_last_check", "0") or 0)
        if not 0 <= last_checked <= now:
            last_checked = 0.0
    except (TypeError, ValueError, OverflowError):
        last_checked = 0.0
    due = check_remote and (force or (now - last_checked) >= REMOTE_CONFIG_CHECK_SECONDS)

    if due:
        try:
            remote = _fetch_remote_config()
            db.set_setting("nav_remote_config_cache", json.dumps(remote, separators=(",", ":")))
            db.set_setting("nav_remote_config_last_success", datetime.now(timezone.utc).isoformat())
            db.set_setting("nav_remote_config_error", "")
            cached = remote
        except Exception as exc:  # keep the last-known-good configuration
            db.set_setting("nav_remote_config_error", str(exc)[:500])
        finally:
            db.set_setting("nav_remote_config_last_check", str(now))

    return cached or _default_config()


def get_settings(db) -> dict:
    """Settings payload for the existing web UI; no network request is made."""
    mode = _setting(db, "nav_source_mode", "remote").strip().lower()
    if mode not in ("remote", "manual"):
        mode = "remote"
    cached = _read_json_setting(db, "nav_remote_config_cache", {})
    revision = cached.get("revision", 0) if isinstance(cached, dict) else 0
    raw_check = _setting(db, "nav_remote_config_last_check", "")
    try:
        check_stamp = datetime.fromtimestamp(float(raw_check), timezone.utc).isoformat() if raw_check else ""
    except (TypeError, ValueError, OverflowError):
        check_stamp = raw_check
    return {
        "mode": mode,
        "latest_nav_primary": _setting(db, "nav_manual_latest_primary", DEFAULT_CONFIG["latest_nav_urls"][0]),
        "latest_nav_backup": _setting(db, "nav_manual_latest_backup", ""),
        "historical_nav_primary": _setting(db, "nav_manual_historical_primary", DEFAULT_CONFIG["historical_nav_urls"][0]),
        "historical_nav_backup": _setting(db, "nav_manual_historical_backup", ""),
        "remote_last_check": check_stamp,
        "remote_last_success": _setting(db, "nav_remote_config_last_success", ""),
        "remote_error": _setting(db, "nav_remote_config_error", ""),
        "remote_revision": revision,
    }


def mark_history_attempt(db, date_key: str) -> None:
    """Persist an attempt timestamp before calling AMFI to enforce the cooldown."""
    if not isinstance(date_key, str):
        raise ValueError("Historical NAV date key must use YYYY-MM-DD")
    try:
        parsed_date = datetime.strptime(date_key, "%Y-%m-%d").date()
    except ValueError as exc:
        raise ValueError("Historical NAV date key must use YYYY-MM-DD") from exc
    if parsed_date.isoformat() != date_key:
        raise ValueError("Historical NAV date key must use YYYY-MM-DD")
    # The attempts map is one SQLite setting. Serialize read/modify/write so two
    # different dates requested concurrently cannot overwrite one another.
    with _HISTORY_ATTEMPT_LOCK:
        attempts = _read_json_setting(db, "amfi_history_attempts", {})
        if not isinstance(attempts, dict):
            attempts = {}
        now = time.time()
        # Retain only recent dates to prevent unbounded growth.
        recent = {}
        for key, value in attempts.items():
            key_text = str(key)
            if len(key_text) == 10 and key_text >= "2000-01-01" and _is_recent_timestamp(value, now):
                try:
                    recent[key_text] = float(value)
                except (TypeError, ValueError, OverflowError):
                    continue
        recent[date_key] = now
        db.set_setting("amfi_history_attempts", json.dumps(recent, separators=(",", ":")))


def _is_recent_timestamp(value, now: float) -> bool:
    try:
        stamp = float(value)
        return 0 <= stamp <= now and now - stamp < 30 * 24 * 60 * 60
    except (TypeError, ValueError):
        return False


def history_cooldown_remaining(db, date_key: str) -> int:
    attempts = _read_json_setting(db, "amfi_history_attempts", {})
    if not isinstance(attempts, dict):
        return 0
    try:
        now = time.time()
        stamp = float(attempts.get(date_key, 0))
        if not 0 <= stamp <= now:
            return 0
        elapsed = now - stamp
    except (TypeError, ValueError):
        return 0
    return min(HISTORY_REQUEST_MIN_INTERVAL_SECONDS, max(0, int(HISTORY_REQUEST_MIN_INTERVAL_SECONDS - elapsed + 0.999)))


def clear_history_attempt(db, date_key: str) -> None:
    """Explicit administrative reset; normal successful downloads must not call this."""
    attempts = _read_json_setting(db, "amfi_history_attempts", {})
    if not isinstance(attempts, dict) or date_key not in attempts:
        return
    attempts.pop(date_key, None)
    db.set_setting("amfi_history_attempts", json.dumps(attempts, separators=(",", ":")))
