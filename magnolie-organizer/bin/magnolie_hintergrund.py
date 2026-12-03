#!/usr/bin/env python3
"""Private background-service foundation for Magnolie Organizer."""

import base64
import copy
import secrets
import binascii
import gettext
import fcntl
import errno
import hashlib
import json
import logging
import os
import re
import select
import shutil
import signal
import socket
import stat
import struct
import subprocess
import sys
import tempfile
import threading
import time
import unicodedata
from collections import deque
from dataclasses import dataclass, field, replace
from logging.handlers import RotatingFileHandler
from typing import Optional

from magnolie_kdeconnect import (DEVICE_ID, create_backend, ProtocolError,
                                 local_device_name)
from magnolie_setup_state import classify_and_adopt, services_allowed
from magnolie_phone_region import enrich_call


PROGRAM_NAME = "magnolie-organizer"
SETTINGS_NAME = "background-settings.json"
SOCKET_NAME = "background.sock"
DIAGNOSTICS_NAME = "background-events.log"
FRESHNESS_NAME = "background-freshness.json"
AUTOSTART_NAME = "io.gitlab.maik3531.MagnolieOrganizer.Background.desktop"
MAX_IPC_MESSAGE = 64 * 1024
MAX_TIME_CONTROL_IPC = 192 * 1024 + 4096
TIME_CONTROL_ACTIONS = ("time_control_source", "time_control_query", "time_control_cancel")
CALL_ACTOR_ACTIONS = ("call_actor_create", "call_actor_start", "call_actor_status", "call_actor_cancel")
MAX_PHONE_ARGUMENTS = 2 * 1024 * 1024
MAX_PHONE_MESSAGE = 72 * 1024 * 1024
MAX_CONTACT_MESSAGE = 8 * 1024 * 1024
MAX_EVENTS = 256
MAX_IPC_HANDLERS = 8
MAX_CONNECTION_OFFERS = 16
SMS_REPLY_LIFETIME_MS = 10 * 60 * 1000
SMS_REPLY_FIELDS = {"v", "source", "device_id", "number", "message_id",
                    "issued_ms", "expires_ms", "nonce"}
SMS_REPLY_REQUEST_PREFIX = ".sms-reply-"
IPC_READ_TIMEOUT = 5
LARGE_IPC_OPERATIONS = {
    "phone_send_personal_sync_run", "phone_index_local_attachments", "phone_actor_reply",
}
POLICIES = ("notify_then_unlock", "keyring", "pause_when_locked")
PERMISSIONS = (
    "kde_pairing",
    "kde_incoming_files",
    "sms_phone_notifications",
    "magnolienbaum_change_offers",
    "phone_monitor",
    "phone_sms_notifications",
    "phone_selected_notifications",
    "phone_call_notifications",
    "phone_personal_sync_offers",
    "phone_pairing_decisions",
)
DEFAULT_SETTINGS = {
    "enabled": False,
    "autostart": False,
    "encryption_policy": "notify_then_unlock",
    "permissions": {name: False for name in PERMISSIONS},
    "kde_device_id": "",
    "kde_download_directory": "",
    "kde_clipboard_enabled": False,
    "kde_clipboard_mode": "confirm",
    "kde_file_enabled": False,
    "kde_choose_directory": False,
    "kde_legacy_migrated": False,
    "kde_receive_managed": False,
}

_ = gettext.gettext


class IPCError(RuntimeError):
    pass


class AlreadyRunning(IPCError):
    pass


class DaemonConnectionSaveRejected(IPCError):
    """A received daemon rejection before any primary replacement."""


class FileLease:
    """Persistent inode, lifetime flock. Never unlink a lock file on release."""
    def __init__(self, path):
        self.fd = None
        self.pid = os.getpid()
        os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
        fd = os.open(path, os.O_RDWR | os.O_CREAT | os.O_CLOEXEC | os.O_NOFOLLOW, 0o600)
        try:
            info = os.fstat(fd)
            if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid():
                raise IPCError("invalid service lease")
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            current = os.lstat(path)
            if (current.st_dev, current.st_ino) != (info.st_dev, info.st_ino):
                raise IPCError("service lease inode changed")
            os.fchmod(fd, 0o600)
            self.fd = fd
        except BlockingIOError as error:
            os.close(fd)
            raise AlreadyRunning("service lease is already held") from error
        except BaseException:
            os.close(fd)
            raise

    def close(self):
        if self.fd is not None:
            os.close(self.fd)
            self.fd = None


def data_directory():
    base = os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share")
    path = os.path.join(base, PROGRAM_NAME)
    os.makedirs(path, mode=0o700, exist_ok=True)
    os.chmod(path, 0o700)
    return path


def state_directory():
    base = os.environ.get("XDG_STATE_HOME") or os.path.expanduser("~/.local/state")
    path = os.path.join(base, PROGRAM_NAME)
    os.makedirs(path, mode=0o700, exist_ok=True)
    os.chmod(path, 0o700)
    return path


def settings_path(directory=None):
    return os.path.join(directory or data_directory(), SETTINGS_NAME)


def normalize_settings(value):
    value = value if isinstance(value, dict) else {}
    permissions = value.get("permissions")
    permissions = permissions if isinstance(permissions, dict) else {}
    policy = value.get("encryption_policy")
    device_id = value.get("kde_device_id")
    device_id = device_id if isinstance(device_id, str) and DEVICE_ID.fullmatch(
        device_id) else ""
    directory = value.get("kde_download_directory")
    if (not isinstance(directory, str) or not directory or len(directory) > 4096
            or not os.path.isabs(directory) or "\0" in directory
            or any(unicodedata.category(char).startswith("C") for char in directory)):
        directory = ""
    else:
        directory = os.path.realpath(directory)
    clipboard = value.get("kde_clipboard_enabled") is True and bool(device_id)
    files = (value.get("kde_file_enabled") is True and bool(device_id)
             and bool(directory))
    return {
        "enabled": value.get("enabled") is True,
        "autostart": value.get("autostart") is True,
        "phone_setup_services": list(dict.fromkeys(t for t in value.get("phone_setup_services", [])
            if isinstance(t, str) and t in ("wifi", "bluetooth", "kdeconnect"))) if isinstance(value.get("phone_setup_services", []), list) else [],
        "encryption_policy": (policy if policy == "notify_then_unlock"
                              else "notify_then_unlock"),
        "permissions": {name: permissions.get(name) is True for name in PERMISSIONS},
        "kde_device_id": device_id,
        "kde_download_directory": directory,
        "kde_clipboard_enabled": clipboard,
        "kde_clipboard_mode": ("automatic" if clipboard and
            value.get("kde_clipboard_mode") == "automatic" else "confirm"),
        "kde_file_enabled": files,
        "kde_choose_directory": files and value.get("kde_choose_directory") is True,
        "kde_legacy_migrated": value.get("kde_legacy_migrated") is True,
        "kde_receive_managed": value.get("kde_receive_managed") is True,
    }


def _locale_directory():
    script = os.path.dirname(os.path.realpath(__file__))
    for candidate in (os.environ.get("MAGNOLIE_LOCALE_DIR"),
            os.path.join(script, "..", "..", "locale"),
            os.path.join(script, "..", "share", "locale"),
            os.path.join(script, "..", "locale"), os.path.join(script, "locale"),
            "/usr/share/locale"):
        if candidate and os.path.isdir(os.path.abspath(candidate)):
            return os.path.abspath(candidate)
    return "/usr/share/locale"


def initialize_translation(arguments=None):
    global _
    arguments = list(arguments or ())
    language = None
    selected = None
    for index, argument in enumerate(arguments):
        if argument in ("--sprache", "--language") and index + 1 < len(arguments):
            selected = arguments[index + 1].strip().replace("-", "_")
            break
    if selected is None:
        config_base = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
        try:
            with open(os.path.join(config_base, PROGRAM_NAME, "locale.json"),
                      encoding="utf-8") as source:
                selected = str(json.load(source).get("language") or "system").replace("-", "_")
        except (OSError, TypeError, ValueError, AttributeError):
            selected = "system"
    if selected != "system" and re.fullmatch(
            r"[A-Za-z]{2,3}(?:_[A-Za-z0-9]{2,8})?", selected or ""):
        language = [selected]
    translation = gettext.translation(PROGRAM_NAME, localedir=_locale_directory(),
                                      languages=language, fallback=True)
    _ = translation.gettext
    return translation


def read_settings(path=None):
    try:
        with open(path or settings_path(), "r", encoding="utf-8") as source:
            return normalize_settings(json.load(source))
    except (OSError, TypeError, ValueError):
        return normalize_settings({})


def _atomic_text(path, text, mode=0o600):
    directory = os.path.dirname(os.path.abspath(path))
    os.makedirs(directory, mode=0o700, exist_ok=True)
    os.chmod(directory, 0o700)
    descriptor, temporary = tempfile.mkstemp(prefix=".background-", dir=directory)
    try:
        os.fchmod(descriptor, mode)
        with os.fdopen(descriptor, "w", encoding="utf-8") as target:
            descriptor = -1
            target.write(text)
            target.flush()
            os.fsync(target.fileno())
        os.replace(temporary, path)
        os.chmod(path, mode)
    finally:
        if descriptor >= 0:
            os.close(descriptor)
        if os.path.exists(temporary):
            os.unlink(temporary)


def keyring_supported():
    """Encrypted organizer data is not available to the background service."""
    return False


def settings_status(settings=None):
    value = normalize_settings(settings if settings is not None else read_settings())
    value["encryption_policy_supported"] = value["encryption_policy"] == "notify_then_unlock"
    value["keyring_available"] = False
    return value


def write_settings(value, path=None, update_autostart=None, executable=None):
    clean = normalize_settings(value)
    _atomic_text(path or settings_path(), json.dumps(
        clean, ensure_ascii=False, sort_keys=True, indent=2) + "\n")
    if update_autostart is None:
        update_autostart = path is None
    if update_autostart:
        configure_autostart(clean, executable=executable)
    return settings_status(clean)


def automatic_services_supported(executable=None):
    if os.name != "posix":
        return False
    program = service_executable(executable)
    if not os.path.isfile(program) or not os.access(program, os.X_OK):
        return False
    try:
        from gi.repository import GLib
        return GLib is not None
    except ImportError:
        return False


def ensure_automatic_services(executable=None, language=None):
    """Provision transport ownership after setup, without enabling content features."""
    if not services_allowed(classify_and_adopt()) or not automatic_services_supported(executable):
        return False
    path = settings_path()
    raw = {}
    if os.path.lexists(path):
        with open(path, encoding="utf-8") as source:
            raw = json.load(source)
        if (not isinstance(raw, dict) or any(key in raw and not isinstance(raw[key], bool)
                for key in ("enabled", "autostart", "kde_clipboard_enabled", "kde_file_enabled", "kde_choose_directory")) or
                "permissions" in raw and (not isinstance(raw["permissions"], dict) or
                    any(not isinstance(value, bool) for value in raw["permissions"].values()))):
            raise ValueError("invalid background settings")
    previous = normalize_settings(raw)
    settings = normalize_settings(previous)
    settings["enabled"] = settings["autostart"] = True
    # These permit a listener and an explicit pairing decision, never automatic
    # acceptance, message/file reception or activation of the Magnolienbaum.
    for name in ("kde_pairing", "phone_monitor", "phone_pairing_decisions"):
        settings["permissions"][name] = True
    if daemon_available():
        if settings != previous:
            ipc_request("set_settings", {"settings": settings})
        configure_autostart(settings, executable=executable)
        return True
    write_settings(settings, executable=executable)
    return start_service(executable, language)


def autostart_path():
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.expanduser("~/.config")
    return os.path.join(base, "autostart", AUTOSTART_NAME)


def service_executable(executable=None):
    appimage = os.environ.get("APPIMAGE")
    if appimage and os.path.isabs(appimage):
        return appimage
    candidate = executable or sys.argv[0]
    directory = os.path.dirname(os.path.abspath(candidate))
    if os.path.basename(directory) == 'python' and os.path.basename(os.path.dirname(directory)) == PROGRAM_NAME:
        wrapper = os.path.abspath(os.path.join(directory, '..', '..', '..', 'bin', PROGRAM_NAME))
        if os.path.isfile(wrapper): candidate = wrapper
    if os.path.sep not in candidate:
        resolved = shutil.which(candidate)
        if resolved:
            candidate = resolved
    return os.path.abspath(candidate)


def _json_unique_pairs(pairs):
    value = {}
    for key, item in pairs:
        if key in value:
            raise ValueError("duplicate JSON member")
        value[key] = item
    return value


def _sms_reply_number_valid(number):
    return (isinstance(number, str) and 6 <= len(number) <= 40 and
            re.fullmatch(r"[+0-9 ()/.-]+", number) is not None and
            6 <= len(re.sub(r"\D", "", number)) <= 20)


def sms_reply_intent_encode(payload, now_ms=None):
    now_ms = int(time.time() * 1000) if now_ms is None else int(now_ms)
    number = str(payload.get("from") or "")
    device_id = str(payload.get("device_id") or "")
    message_id = str(payload.get("sms_id") or "")
    if (not _sms_reply_number_valid(number) or
            not DEVICE_ID.fullmatch(device_id) or not message_id or
            len(message_id) > 160 or any(ord(char) < 32 for char in message_id)):
        return ""
    intent = {"v": 1, "source": "kde", "device_id": device_id,
              "number": number, "message_id": message_id,
              "issued_ms": now_ms, "expires_ms": now_ms + SMS_REPLY_LIFETIME_MS,
              "nonce": os.urandom(16).hex()}
    raw = json.dumps(intent, ensure_ascii=True, separators=(",", ":"),
                     sort_keys=True).encode("ascii")
    return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")


def sms_reply_intent_decode(encoded, now_ms=None):
    if (not isinstance(encoded, str) or not encoded or len(encoded) > 1400 or
            not re.fullmatch(r"[A-Za-z0-9_-]+", encoded)):
        raise ValueError("invalid SMS reply intent")
    try:
        raw = base64.urlsafe_b64decode(encoded + "=" * (-len(encoded) % 4))
        if len(raw) > 1024:
            raise ValueError("oversize SMS reply intent")
        value = json.loads(raw.decode("utf-8"), object_pairs_hook=_json_unique_pairs)
    except (binascii.Error, UnicodeError, json.JSONDecodeError, TypeError) as error:
        raise ValueError("invalid SMS reply intent") from error
    now_ms = int(time.time() * 1000) if now_ms is None else int(now_ms)
    if (not isinstance(value, dict) or set(value) != SMS_REPLY_FIELDS or
            value.get("v") != 1 or value.get("source") != "kde" or
            not DEVICE_ID.fullmatch(str(value.get("device_id") or "")) or
            not _sms_reply_number_valid(value.get("number")) or
            not isinstance(value.get("message_id"), str) or
            not value["message_id"] or len(value["message_id"]) > 160 or
            any(ord(char) < 32 for char in value["message_id"]) or
            not re.fullmatch(r"[0-9a-f]{32}", str(value.get("nonce") or "")) or
            isinstance(value.get("issued_ms"), bool) or
            not isinstance(value.get("issued_ms"), int) or
            isinstance(value.get("expires_ms"), bool) or
            not isinstance(value.get("expires_ms"), int) or
            value["expires_ms"] < value["issued_ms"] or
            value["expires_ms"] - value["issued_ms"] > SMS_REPLY_LIFETIME_MS or
            value["issued_ms"] > now_ms + 60000 or now_ms > value["expires_ms"]):
        raise ValueError("invalid SMS reply intent")
    return value


def sms_reply_request_write(encoded):
    sms_reply_intent_decode(encoded)
    directory = runtime_directory()
    descriptor, path = tempfile.mkstemp(prefix=SMS_REPLY_REQUEST_PREFIX,
                                        dir=directory)
    try:
        os.fchmod(descriptor, 0o600)
        with os.fdopen(descriptor, "w", encoding="ascii") as output:
            output.write(encoded)
            output.flush()
            os.fsync(output.fileno())
        return path
    except Exception:
        try:
            os.close(descriptor)
        except OSError:
            pass
        try:
            os.unlink(path)
        except OSError:
            pass
        raise


def sms_reply_request_read(path):
    directory = os.path.realpath(runtime_directory())
    if (not isinstance(path, str) or os.path.dirname(os.path.realpath(path)) != directory or
            not re.fullmatch(r"\.sms-reply-[A-Za-z0-9_-]+", os.path.basename(path))):
        raise ValueError("invalid SMS reply request")
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
    descriptor = os.open(path, flags)
    try:
        info = os.fstat(descriptor)
        if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or
                stat.S_IMODE(info.st_mode) & 0o077 or info.st_size > 1400):
            raise ValueError("invalid SMS reply request")
        with os.fdopen(descriptor, "r", encoding="ascii") as source:
            descriptor = -1
            encoded = source.read(1401)
    finally:
        if descriptor >= 0:
            os.close(descriptor)
        try:
            os.unlink(path)
        except OSError:
            pass
    sms_reply_intent_decode(encoded)
    return encoded


def _desktop_exec_argument(value):
    if not isinstance(value, str) or not value or "\0" in value or "\n" in value or "\r" in value:
        raise ValueError("invalid desktop Exec argument")
    value = value.replace("%", "%%")
    value = value.replace("\\", "\\\\\\\\").replace('"', '\\\\"')
    value = value.replace("`", "\\\\`").replace("$", "\\\\$")
    return '"%s"' % value


def autostart_contents(executable=None):
    import magnolie_appimage_lifecycle as appimage_lifecycle
    flatpak_id = os.environ.get("FLATPAK_ID", "")
    if re.fullmatch(r"[A-Za-z0-9_.-]{1,255}", flatpak_id):
        command = " ".join(_desktop_exec_argument(value) for value in
                           ("/usr/bin/flatpak", "run", flatpak_id))
    else:
        command = _desktop_exec_argument(appimage_lifecycle.launcher(service_executable(executable)))
    marker = '' if flatpak_id else appimage_lifecycle.marker(service_executable(executable))
    return marker + ("[Desktop Entry]\nType=Application\nVersion=1.0\n"
            "Name=%s\nComment=%s\n"
            "Exec=%s --hintergrunddienst\nTerminal=false\n"
            "NoDisplay=true\nX-GNOME-Autostart-enabled=true\n" % (
                _("Magnolie Organizer Background Service"),
                _("Run approved Magnolie background functions"), command))


def configure_autostart(settings=None, executable=None, path=None, integration_runner=None):
    value = normalize_settings(settings if settings is not None else read_settings())
    target = path or autostart_path()
    if value["enabled"] and value["autostart"]:
        if not os.environ.get('FLATPAK_ID'):
            import magnolie_appimage_lifecycle as appimage_lifecycle
            appimage_lifecycle.ensure_installed(service_executable(executable), runner=integration_runner)
        _atomic_text(target, autostart_contents(executable), 0o600)
        return True
    try:
        os.unlink(target)
    except FileNotFoundError:
        pass
    return False


def runtime_directory():
    base = os.environ.get("XDG_RUNTIME_DIR")
    if base and os.path.isabs(base):
        path = os.path.join(base, PROGRAM_NAME)
    else:
        path = os.path.join(data_directory(), "runtime")
    os.makedirs(path, mode=0o700, exist_ok=True)
    os.chmod(path, 0o700)
    return path


def socket_path():
    return os.path.join(runtime_directory(), SOCKET_NAME)


def start_service(executable=None, language=None, wait=3.0):
    command = [service_executable(executable), "--hintergrunddienst"]
    if language:
        command.extend(("--language", str(language)))
    process = subprocess.Popen(command, start_new_session=True, stdin=subprocess.DEVNULL,
                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    deadline = time.monotonic() + max(0, float(wait))
    while time.monotonic() < deadline:
        if daemon_available():
            return True
        time.sleep(0.05)
    if daemon_available():
        return True
    if process.poll() is None:
        process.terminate()
        try: process.wait(timeout=2)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=2)
    return False


def receive_configuration(settings):
    value = normalize_settings(settings)
    enabled = value["enabled"] and bool(value["kde_device_id"])
    return {
        "clipboard_enabled": enabled and value["kde_clipboard_enabled"],
        "file_enabled": (enabled and value["kde_file_enabled"] and
                         value["permissions"]["kde_incoming_files"]),
        "device_id": value["kde_device_id"] if enabled and (
            value["kde_clipboard_enabled"] or value["kde_file_enabled"]) else None,
        "clipboard_mode": value["kde_clipboard_mode"],
        "file_mode": "confirm",
        "download_directory": (value["kde_download_directory"]
                               if enabled and value["kde_file_enabled"] else None),
    }


def _safe_text(value, limit):
    text = "".join(" " if unicodedata.category(char).startswith("C") else char
                   for char in str(value or ""))
    return " ".join(text.split())[:limit]


def _event_is_fresh(payload, since_ms, *timestamp_fields):
    """Treat undated live events normally, but never notify dated history."""
    for field in timestamp_fields:
        value = payload.get(field)
        if isinstance(value, int) and not isinstance(value, bool) and value > 0:
            return value >= since_ms
    return True


class BackgroundFreshness:
    """Persist bounded, content-free event identities across daemon restarts."""
    MAX_SEEN = 10000
    MAX_AGE_MS = 90 * 24 * 60 * 60 * 1000
    ID_FIELDS = ("id", "message_id", "messageId", "notification_id",
                 "notification_key", "call_ref", "client_ref")

    def __init__(self, path=None, now_ms=None):
        self.path = path or os.path.join(state_directory(), FRESHNESS_NAME)
        now = now_ms if isinstance(now_ms, int) else int(time.time() * 1000)
        self._lock = threading.Lock()
        seen = []
        try:
            with open(self.path, "r", encoding="ascii") as source:
                value = json.load(source)
            if isinstance(value, dict) and value.get("version") == 1:
                seen = value.get("seen", [])
        except (OSError, TypeError, ValueError):
            pass
        self.notification_cutoff_ms = now
        self._wall_ms = now
        self._monotonic = time.monotonic()
        minimum = self.notification_cutoff_ms - self.MAX_AGE_MS
        self._seen = {}
        for item in seen if isinstance(seen, list) else ():
            if not isinstance(item, list) or len(item) != 2:
                continue
            digest, occurred = item
            if (isinstance(digest, str) and re.fullmatch(r"[0-9a-f]{64}", digest)
                    and isinstance(occurred, int) and not isinstance(occurred, bool)
                    and occurred >= minimum):
                self._seen[digest] = occurred
        self._trim()
        self._save()

    @classmethod
    def _identity(cls, source, event, payload):
        identifier = next((payload.get(field) for field in cls.ID_FIELDS
                           if isinstance(payload.get(field), (str, int))
                           and not isinstance(payload.get(field), bool)), None)
        if identifier is None:
            return None
        subtype = payload.get("event") if event == "selected_notification" else ""
        device = payload.get("device_id") or payload.get("kennung") or ""
        raw = json.dumps([source, event, subtype, device, identifier], ensure_ascii=True,
                         separators=(",", ":"))
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()

    def _trim(self):
        if len(self._seen) > self.MAX_SEEN:
            newest = sorted(self._seen.items(), key=lambda item: item[1], reverse=True)
            self._seen = dict(newest[:self.MAX_SEEN])

    def _save(self):
        _atomic_text(self.path, json.dumps({
            "version": 1,
            "notification_cutoff_ms": self.notification_cutoff_ms,
            "seen": sorted(self._seen.items(), key=lambda item: item[1]),
        }, ensure_ascii=True, sort_keys=True, separators=(",", ":")) + "\n")

    def is_fresh(self, source, event, payload, *timestamp_fields):
        digest = self._identity(source, event, payload)
        now = int(time.time() * 1000)
        occurred = next((payload.get(field) for field in timestamp_fields
                          if isinstance(payload.get(field), int)
                          and not isinstance(payload.get(field), bool)
                          and payload.get(field) > 0), None)
        with self._lock:
            monotonic = time.monotonic()
            # A new wall-clock epoch starts at correction time, not at old history.
            if now < self._wall_ms + (monotonic - self._monotonic) * 1000 - 1000:
                self.notification_cutoff_ms = now
                self._save()
            self._wall_ms, self._monotonic = now, monotonic
            dated_fresh = occurred is None or self.notification_cutoff_ms <= occurred <= now + 60000
            if digest is None:
                return dated_fresh
            unseen = digest not in self._seen
            self._seen[digest] = occurred if occurred is not None else now
            self._trim()
            self._save()
        return dated_fresh and unseen


class BackgroundDiagnostics:
    """Bounded event metadata log that never records payload content."""
    def __init__(self, path=None):
        self.path = path or os.path.join(state_directory(), DIAGNOSTICS_NAME)
        os.makedirs(os.path.dirname(self.path), mode=0o700, exist_ok=True)
        handler = RotatingFileHandler(self.path, maxBytes=1024 * 1024,
                                      backupCount=2, encoding="utf-8")
        os.chmod(self.path, 0o600)
        handler.setFormatter(logging.Formatter("%(message)s"))
        self.logger = logging.getLogger("magnolie-organizer.background-events.%s" % id(self))
        self.logger.handlers.clear()
        self.logger.setLevel(logging.INFO)
        self.logger.propagate = False
        self.logger.addHandler(handler)

    @staticmethod
    def _device(payload):
        value = payload.get("device_id") or payload.get("kennung") or ""
        if not isinstance(value, str) or not value:
            return "none"
        return hashlib.sha256(value.encode("utf-8", "replace")).hexdigest()[:12]

    def record(self, source, event, payload, freshness, outcome):
        direction = payload.get("direction")
        if direction not in ("received", "sent"):
            direction = "sent" if payload.get("incoming") is False else "received"
        text_bytes = sum(len(str(payload.get(field) or "").encode("utf-8", "replace"))
                         for field in ("text", "body", "title"))
        value = {
            "at_ms": int(time.time() * 1000),
            "source": source,
            "event": event,
            "direction": direction,
            "freshness": freshness,
            "outcome": outcome,
            "device": self._device(payload),
            "items": 1,
            "payload_text_bytes": text_bytes,
            "notify_requested": payload.get("notify") is True,
            "read": payload.get("read") is True,
        }
        self.logger.info(json.dumps(value, ensure_ascii=True, sort_keys=True,
                                    separators=(",", ":")))

    def storage_snapshot(self, directory):
        def regular_size(path):
            try:
                value = os.lstat(path)
                return value.st_size if stat.S_ISREG(value.st_mode) else 0
            except OSError:
                return 0
        return {
            "event_log_bytes": sum(regular_size(self.path + suffix)
                                   for suffix in ("", ".1", ".2")),
            "phone_store_bytes": regular_size(os.path.join(directory, "telefon", "phone.db")),
            "kde_state_bytes": sum(regular_size(os.path.join(directory, "kdeconnect", name))
                                   for name in ("identity.json", "peers.json")),
            "freshness_state_bytes": regular_size(os.path.join(
                os.path.dirname(self.path), FRESHNESS_NAME)),
        }

    def close(self):
        for handler in list(self.logger.handlers):
            handler.close()
            self.logger.removeHandler(handler)


def _json_safe(value):
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    if isinstance(value, dict):
        return {str(key): _json_safe(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe(item) for item in value]
    identity = getattr(value, "identity", None)
    if isinstance(identity, dict):
        return {"device_id": identity.get("deviceId", ""),
                "device_name": identity.get("deviceName", "")}
    raise TypeError("operation returned a non-JSON value")


def _read_message(connection, maximum=MAX_IPC_MESSAGE, dynamic_request=False):
    data = bytearray()
    limit = maximum
    while len(data) <= limit:
        part = connection.recv(min(65536, limit + 1 - len(data)))
        if not part:
            raise IPCError("incomplete IPC request")
        data.extend(part)
        if dynamic_request and limit == MAX_IPC_MESSAGE and len(data) <= MAX_IPC_MESSAGE:
            match = re.match(br'^\{"op":"([a-z_]+)","args":', data)
            if match:
                operation = match.group(1).decode("ascii")
                if operation in LARGE_IPC_OPERATIONS:
                    limit = MAX_PHONE_MESSAGE
                elif operation.startswith("phone_"):
                    limit = MAX_PHONE_ARGUMENTS
        if b"\n" in part:
            break
    if len(data) > limit or not data.endswith(b"\n") or b"\n" in data[:-1]:
        raise IPCError("invalid IPC framing")
    try:
        def unique_object(pairs):
            result = {}
            for key, item in pairs:
                if key in result:
                    raise IPCError("duplicate IPC JSON member")
                result[key] = item
            return result
        value = json.loads(data[:-1].decode("utf-8"),
                           object_pairs_hook=unique_object,
                           parse_constant=lambda _value: (_ for _ in ()).throw(
                               IPCError("non-finite IPC number")))
    except (UnicodeDecodeError, ValueError) as error:
        raise IPCError("invalid IPC JSON") from error
    if not isinstance(value, dict):
        raise IPCError("IPC request must be an object")
    return value


def _write_message(connection, value, maximum=MAX_IPC_MESSAGE):
    raw = json.dumps(value, ensure_ascii=False, separators=(",", ":"),
                     allow_nan=False).encode("utf-8") + b"\n"
    if len(raw) > maximum:
        raise IPCError("IPC response exceeds size limit")
    connection.sendall(raw)


def _status_query_id(value):
    return isinstance(value, str) and re.fullmatch(r"[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}", value) is not None


def _connection_book_witness_supported():
    from magnolie_personal_sync import AUTO_CONNECTION_VERSION, CONNECTION_CONTENT_VERSION
    from magnolie_telefon import desktop_capabilities

    items = desktop_capabilities()["items"]
    return any(items.get(name, {}).get("available") is True and
               {AUTO_CONNECTION_VERSION, CONNECTION_CONTENT_VERSION} <= set(items[name].get("versions", ()))
               for name in ("personal_notes_sync", "personal_tasks_sync"))


def _request_shape(operation, arguments):
    if not isinstance(arguments, dict):
        raise IPCError("operation arguments must be an object")
    allowed = {
        "ping": set(), "status": {"timeout"}, "tray_connection_state": set(), "discover": {"timeout"},
        "get_settings": set(), "set_settings": {"settings"},
        "event_cursor": set(), "poll_events": {"after", "timeout", "subscriber", "book_witness"},
        "gui_subscribe": {"subscriber"}, "gui_unsubscribe": {"subscriber"},
        "gui_visibility": {"subscriber", "visible"},
        "gui_readiness": {"subscriber", "ready"},
        "gui_actor_book_source": {"subscriber", "source"},
        "gui_connection_book_witness": {"subscriber", "book_source", "sequence", "sha256", "primary_sha256"},
        "send_sms": {"destination", "message", "device_id"},
        "contact_uids": {"device_id"}, "contact_vcards": {"uids", "device_id"},
        "media_devices": set(), "media_status": {"device_id"},
        "local_media_settings": set(), "configure_media_player": {"application", "slot"},
        "local_media_tracks": {"slot", "track", "token"}, "open_media_file": {"slot", "path", "application"},
        "filesystem_status": set(), "open_filesystem": {"device_id", "token"},
        "mcp_status": set(), "mcp_refresh": {"expected_revision"}, "mcp_action": {"request"},
        "media_command": {"device_id", "token", "player", "action", "value"},
        "input_status": set(), "configure_input": {"enabled", "device_id"},
        "input_send": {"device_id", "token", "body"},
        "set_digitizer_target": {"device_id", "token", "enabled", "subscriber"},
        "begin_pairing": {"device_id", "replace_stored"},
        "complete_pairing": {"device_id"}, "confirm_pairing": {"code_matches"},
        "configure_receive": {"clipboard_enabled", "file_enabled", "device_id",
            "clipboard_mode", "file_mode", "download_directory"},
        "accept_receive": {"receive_id", "directory"}, "reject_receive": {"receive_id"},
        "phone_report": set(), "phone_tray_report": set(), "phone_tray_sync_activity": set(), "phone_mcp_status": set(), "phone_mcp_action": {"request"}, "phone_mcp_device_status_result": {"request_id"}, "phone_set_enabled": {"enabled"},
        "phone_photo_sync_action": {"peer_id", "fingerprint", "request"},
        "phone_photo_sync_destination_choice": {"peer_id", "fingerprint", "destination_action", "media_type", "selection", "path", "witness", "book_version", "book_witness"},
        "phone_photo_sync_backup_locations": {"peer_id", "fingerprint", "media_type", "backup_action", "version", "book_version", "path"},
        "phone_photo_sync_sending_consent": {"peer_id", "fingerprint", "consent_action", "photos", "videos", "selection", "version"},
        "phone_photo_sync_collection_choice": {"peer_id", "fingerprint", "collection_action", "media_type", "selection", "path", "witness", "version"},
        "phone_actor_source": {"peer_id", "fingerprint", "subscriber", "book_source"},
        "phone_actor_scope": {"peer_id", "fingerprint", "subscriber", "book_source", "expected_source", "offset", "limit"},
        "phone_actor_producer": {"subscriber", "book_source", "request"},
        "phone_actor_observer": {"subscriber", "book_source", "request"},
        "phone_actor_historical_review": {"subscriber", "book_source", "request"},
        "phone_actor_historical_prepare": {"subscriber", "book_source", "request"},
        "phone_actor_registry": {"subscriber", "book_source", "request"},
        "phone_actor_reply": {"subscriber", "book_source", "actor_id", "owner_token", "claim_token", "batches", "sources", "native_saved_book"},
        "phone_actor_start": {"subscriber", "book_source", "actor_id", "owner_token"},
        "phone_actor_cancel": {"subscriber", "book_source", "actor_id", "owner_token"},
        "phone_connection_content_offer": {"subscriber", "ticket"},
        "phone_open_pairing": set(), "phone_resume_connection": set(), "phone_cancel_pairing": set(),
        "phone_confirm_pairing": {"attempt_id", "accepted"},
        "phone_remove": {"peer_id"},
        "phone_set_bluetooth": {"peer_id", "enabled", "address"},
        "phone_set_call_audio": {"peer_id", "prefer_pc", "address", "echo_cancel"},
        "phone_request_status": {"peer_id", "request_id"},
        "phone_read_developer_diagnostics": {"peer_id"},
        "phone_webcam_status": set(),
        "phone_webcam_action": {"request"},
        "phone_read_contacts": {"peer_id", "uids"},
        "phone_contact_groups": {"peer_id", "fingerprint", "request"},
        "phone_contact_values": {"peer_id", "fingerprint", "request"},
        "phone_contact_group_title": {"peer_id", "fingerprint", "request"},
        "phone_read_time_zone": set(),
        "phone_read_own_profile": {"peer_id"},
        "phone_contact_source_current": {"peer_id", "fingerprint"},
        "phone_current_identifier_event": {"payload"},
        "phone_set_grant": {"peer_id", "name", "enabled"},
        "phone_set_personal_sync": {"peer_id", "own_device", "auto_wifi"},
        "phone_set_personal_sync_mode": {"peer_id", "auto_wifi", "skip_deletions"},
        "phone_set_desktop_features": {"custom_tab", "tree"},
        "phone_set_note_mode": {"peer_id", "mode"},
        "phone_initialize_common_preferences": {"peer_id", "fingerprint", "initial"},
        "phone_start_common_sync": {"peer_id", "fingerprint", "initial"},
        "phone_change_common_preference": {"peer_id", "fingerprint", "field", "value", "initial"},
        "phone_send_personal_sync": {"peer_id", "kind", "body", "trigger"},
        "phone_send_personal_sync_run": {"peer_id", "request", "batches", "sources",
            "trigger", "report"},
        "phone_commit_personal_sync": {"peer_id", "message_id", "token", "success"},
        "phone_index_local_attachments": {"peer_id", "run_id", "reply",
            "aggregate_hash", "sources"},
        "phone_request_dial": {"peer_id", "destination", "client_ref"},
        "phone_request_answer": {"peer_id", "call_ref", "command_ref"},
        "phone_call_action_tokens": {"peer_id", "call_ref", "revision"},
        "phone_call_action": {"token"},
        "phone_call_is_current": {"peer_id", "call_ref", "revision"},
        "phone_call_event_current": {"peer_id", "call_ref", "revision", "state"},
        "phone_call_alert": {"token", "state"},
        "phone_request_end_call": {"peer_id", "call_ref", "revision", "command_ref"},
        "phone_replay_personal_sync": set(), "phone_take_event": {"ticket"},
        "phone_setup_begin": set(), "phone_setup_list": {"session"},
        "phone_setup_status": {"session"}, "phone_setup_cancel": {"session"},
        "phone_setup_connect": {"session", "transport"},
        "phone_setup_confirm": {"session", "prompt", "answer"},
        "phone_setup_commit": {"session", "transports"},
    }
    if operation not in allowed or set(arguments) - allowed[operation]:
        raise IPCError("operation is not allowed")
    encoded = json.dumps(arguments, ensure_ascii=False, allow_nan=False)
    if operation == "phone_photo_sync_destination_choice":
        action=arguments.get("destination_action")
        if (set(arguments)!={"peer_id","fingerprint","destination_action","media_type","selection","path","witness","book_version","book_witness"} or
                action not in ("prepare","commit","cancel") or arguments.get("media_type") not in ("images","video") or
                not _status_query_id(arguments.get("peer_id")) or type(arguments.get("fingerprint")) is not str or
                not re.fullmatch(r"[a-fA-F0-9]{4}(?:-[a-fA-F0-9]{4}){3}",arguments["fingerprint"]) or len(encoded.encode("utf-8"))>16384):
            raise IPCError("invalid original destination choice")
        if (action=="prepare" and (any(arguments[key] is not None for key in ("selection","path","witness")) or
                    type(arguments["book_version"]) is not str or not re.fullmatch(r"[a-f0-9]{64}",arguments["book_version"]) or
                    type(arguments["book_witness"]) is not list or len(arguments["book_witness"])!=9 or
                    any(type(number) is not int or number<0 for number in arguments["book_witness"])) or
                action!="prepare" and (arguments["book_version"] is not None or arguments["book_witness"] is not None) or
                action!="prepare" and (type(arguments["selection"]) is not str or not re.fullmatch(r"[a-f0-9]{64}",arguments["selection"])) or
                action=="cancel" and (arguments["path"] is not None or arguments["witness"] is not None) or
                action=="commit" and (type(arguments["path"]) is not str or not 1<=len(arguments["path"])<=4096 or type(arguments["witness"]) is not dict)):
            raise IPCError("invalid original destination choice")
    if operation == "phone_webcam_action":
        from magnolie_telefon import PhoneService
        try:
            if set(arguments) != {"request"} or len(encoded.encode("utf-8")) > 1024:
                raise ValueError("invalid webcam action")
            PhoneService.validate_webcam_action(arguments["request"])
        except (ValueError, TypeError, KeyError) as error:
            raise IPCError("invalid webcam action") from error
    if operation == "mcp_refresh" and (not isinstance(arguments.get("expected_revision", ""), str) or not re.fullmatch(r"(?:[a-f0-9]{64})?", arguments.get("expected_revision", ""))):
        raise IPCError("invalid KDE control revision")
    if operation == "mcp_action":
        request = arguments.get("request")
        if set(arguments) != {"request"} or not isinstance(request, dict) or len(encoded.encode("utf-8")) > 8192 or set(request) - {"action", "expectedRevision", "candidateId", "sourceToken", "replacementId", "replacementFingerprint", "peerId", "fingerprint", "attemptId", "accept"}:
            raise IPCError("invalid KDE lifecycle request")
        if request.get("action") not in ("pairing_begin", "pairing_complete", "pairing_renew", "pairing_confirm", "pairing_cancel", "remove") or not isinstance(request.get("expectedRevision"), str) or not re.fullmatch(r"[a-f0-9]{64}", request["expectedRevision"]):
            raise IPCError("invalid KDE lifecycle request")
    if operation == "phone_mcp_action":
        request = arguments.get("request")
        if isinstance(request, dict) and request.get("action") in CALL_ACTOR_ACTIONS:
            fields = {"action", "peerId", "fingerprint"} | ({"sourceRevision", "operationId", "command", "destination", "callRef", "callRevision"}
                if request["action"] == "call_actor_create" else {"actorId", "ownerToken"})
            if (set(arguments) != {"request"} or set(request) != fields or len(encoded.encode("utf-8")) > 8192 or
                    not _status_query_id(request.get("peerId")) or not isinstance(request.get("fingerprint"), str) or
                    not re.fullmatch(r"[a-fA-F0-9]{4}(?:-[a-fA-F0-9]{4}){3}", request["fingerprint"])):
                raise IPCError("invalid private call owner request")
            if request["action"] == "call_actor_create":
                if (request["command"] not in ("dial", "answer", "end") or not _status_query_id(request["operationId"]) or
                        not isinstance(request["sourceRevision"], str) or not re.fullmatch(r"[a-f0-9]{64}", request["sourceRevision"]) or
                        not all(isinstance(request[field], str) for field in ("destination", "callRef", "callRevision")) or
                        (request["command"] == "dial" and (not re.fullmatch(r"\+[0-9]{3,15}", request["destination"]) or request["callRef"] or request["callRevision"])) or
                        (request["command"] != "dial" and (request["destination"] or not _status_query_id(request["callRef"]) or not re.fullmatch(r"[1-9][0-9]{0,18}", request["callRevision"])) )):
                    raise IPCError("invalid private call command")
            elif not _status_query_id(request["actorId"]) or not isinstance(request["ownerToken"], str) or not re.fullmatch(r"[a-f0-9]{64}", request["ownerToken"]):
                raise IPCError("invalid private call owner handle")
        elif isinstance(request, dict) and request.get("action") == "call_context_read":
            if (set(arguments) != {"request"} or set(request) != {"action", "peerId", "fingerprint"} or len(encoded.encode("utf-8")) > 8192 or
                    not _status_query_id(request.get("peerId")) or not isinstance(request.get("fingerprint"), str) or
                    not re.fullmatch(r"[a-fA-F0-9]{4}(?:-[a-fA-F0-9]{4}){3}", request["fingerprint"])):
                raise IPCError("invalid phone call-context request")
        elif isinstance(request, dict) and request.get("action") in TIME_CONTROL_ACTIONS:
            action = request["action"]
            fields = {"action", "peerId", "fingerprint"} | ({"timerAction"} if action == "time_control_source" else
                {"sourceRevision", "body"} if action == "time_control_query" else {"requestId"})
            if (set(arguments) != {"request"} or set(request) != fields or len(encoded.encode("utf-8")) > MAX_TIME_CONTROL_IPC or
                    not _status_query_id(request.get("peerId")) or not isinstance(request.get("fingerprint"), str) or
                    not re.fullmatch(r"[a-fA-F0-9]{4}(?:-[a-fA-F0-9]{4}){3}", request["fingerprint"])):
                raise IPCError("invalid phone timer-control request")
            if action == "time_control_source" and request["timerAction"] not in ("read", "start", "pause", "resume", "finish"):
                raise IPCError("invalid phone timer action")
            if action == "time_control_cancel" and not _status_query_id(request["requestId"]):
                raise IPCError("invalid phone timer cancellation")
            if action == "time_control_query":
                if not isinstance(request["sourceRevision"], str) or not re.fullmatch(r"[a-f0-9]{64}", request["sourceRevision"]):
                    raise IPCError("invalid phone timer source")
                from magnolie_time_control import validate_request
                try:
                    validate_request(request["body"])
                except (ValueError, TypeError, KeyError) as error:
                    raise IPCError("invalid phone timer command") from error
        elif isinstance(request, dict) and request.get("action") == "media_status_read":
            if (set(arguments) != {"request"} or set(request) != {"action", "peerId", "fingerprint", "expectedRevision"}
                    or len(encoded.encode("utf-8")) > 8192 or not isinstance(request.get("peerId"), str) or not 1 <= len(request["peerId"]) <= 256
                    or not isinstance(request.get("fingerprint"), str) or not re.fullmatch(r"[a-fA-F0-9]{4}(?:-[a-fA-F0-9]{4}){3}", request["fingerprint"])
                    or not isinstance(request.get("expectedRevision"), str) or not re.fullmatch(r"[a-f0-9]{64}", request["expectedRevision"])):
                raise IPCError("invalid media status request")
        elif set(arguments) != {"request"} or not isinstance(request, dict) or len(encoded.encode("utf-8")) > 8192 or set(request) - {"action", "expectedRevision", "peerId", "fingerprint", "enabled", "name", "address", "attemptId", "accept", "queryId", "includeIdentifiers", "field", "value", "initial", "skipDeletions", "mode"}:
            raise IPCError("invalid phone control request")
        elif request.get("action") not in ("settings", "pairing_begin", "pairing_confirm", "pairing_cancel", "remove", "grant", "bluetooth", "device_status_query", "device_status_cancel", "notes_settings_read", "notes_settings_update", "notes_ownership", "notes_legacy_mode", "notes_note_direction", "notes_legacy_policy") or (request.get("action") != "notes_settings_read" and (not isinstance(request.get("expectedRevision"), str) or not re.fullmatch(r"[a-f0-9]{64}", request["expectedRevision"]))):
            raise IPCError("invalid phone control request")
        if request.get("action") in ("device_status_query", "device_status_cancel") and (
                not _status_query_id(request.get("queryId")) or not isinstance(request.get("peerId"), str) or
                not isinstance(request.get("fingerprint"), str) or not re.fullmatch(r"[a-fA-F0-9]{4}(?:-[a-fA-F0-9]{4}){3}", request["fingerprint"]) or
                "includeIdentifiers" in request and type(request["includeIdentifiers"]) is not bool):
            raise IPCError("invalid phone device-status request")
    if operation == "phone_mcp_device_status_result" and (set(arguments) != {"request_id"} or not _status_query_id(arguments.get("request_id"))):
        raise IPCError("invalid phone device-status result")
    if operation.startswith("phone_setup_"):
        if set(arguments) != allowed[operation] or len(encoded.encode("utf-8")) > 4096:
            raise IPCError("invalid phone setup request")
        if operation != "phone_setup_begin" and (not isinstance(arguments["session"], str) or not re.fullmatch(r"[a-f0-9]{64}", arguments["session"])):
            raise IPCError("invalid phone setup session")
        if operation == "phone_setup_connect" and arguments["transport"] not in ("wifi", "bluetooth", "kdeconnect"):
            raise IPCError("invalid phone setup transport")
        if operation == "phone_setup_confirm" and (not isinstance(arguments["prompt"], str) or not re.fullmatch(r"[a-f0-9]{32}", arguments["prompt"]) or
                arguments["answer"] is not None and (not isinstance(arguments["answer"], str) or len(arguments["answer"]) > 256)):
            raise IPCError("invalid phone setup answer")
        if operation == "phone_setup_commit":
            values = arguments["transports"]
            if not isinstance(values, list) or len(values) > 3 or any(not isinstance(t, str) or t not in ("wifi", "bluetooth", "kdeconnect") for t in values) or len(set(values)) != len(values):
                raise IPCError("invalid phone setup startup services")
    maximum = (MAX_PHONE_MESSAGE if operation in LARGE_IPC_OPERATIONS else
               MAX_PHONE_ARGUMENTS if operation.startswith("phone_") else 32 * 1024)
    if len(encoded.encode("utf-8")) > maximum:
        raise IPCError("operation arguments exceed size limit")
    if operation == "phone_set_note_mode" and (
            set(arguments) != allowed[operation] or not isinstance(arguments.get("peer_id"), str)
            or not re.fullmatch(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", arguments["peer_id"])
            or arguments.get("mode") not in ("two_way", "phone_import")):
        raise IPCError("invalid note direction")
    if operation in ("phone_initialize_common_preferences", "phone_change_common_preference", "phone_start_common_sync"):
        if (set(arguments) != allowed[operation] or len(encoded.encode("utf-8")) > 4096 or
                not isinstance(arguments.get("peer_id"), str) or
                not re.fullmatch(r"[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}", arguments["peer_id"]) or
                not isinstance(arguments.get("fingerprint"), str) or not 1 <= len(arguments["fingerprint"]) <= 128):
            raise IPCError("invalid common preference request")
        try:
            import magnolie_shared_sync as shared
            initial = arguments["initial"]
            if not isinstance(initial, dict) or set(initial) != set(shared.DEFAULTS):
                raise ValueError("incomplete initial preferences")
            shared.create(arguments["peer_id"], initial)
            if operation == "phone_change_common_preference":
                shared.create(arguments["peer_id"], {arguments["field"]: arguments["value"]})
        except (ValueError, TypeError, KeyError) as error:
            raise IPCError("invalid common preference values") from error
    if operation == "phone_set_personal_sync_mode" and (
            set(arguments) != allowed[operation] or type(arguments.get("auto_wifi")) is not bool
            or type(arguments.get("skip_deletions")) is not bool or not isinstance(arguments.get("peer_id"), str)
            or not re.fullmatch(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}", arguments["peer_id"])):
        raise IPCError("invalid synchronization mode")
    if operation == "phone_set_desktop_features" and (
            set(arguments) != allowed[operation] or type(arguments.get("custom_tab")) is not bool or type(arguments.get("tree")) is not bool):
        raise IPCError("invalid desktop features")
    if operation in ("status", "discover"):
        timeout = arguments.get("timeout", 0.25 if operation == "status" else 0.7)
        if isinstance(timeout, bool) or not isinstance(timeout, (int, float)) or not 0 <= timeout <= 5:
            raise IPCError("invalid timeout")
    if operation == "set_settings" and not isinstance(arguments.get("settings"), dict):
        raise IPCError("settings must be an object")
    if operation in ('media_status', 'media_command'):
        if not isinstance(arguments.get('device_id'), str) or not re.fullmatch(
                r'[A-Za-z0-9_-]{32,38}', arguments['device_id']):
            raise IPCError('invalid media device')
        if operation == 'media_command':
            from magnolie_kde_media import command_body
            if not isinstance(arguments.get('token'), str) or not re.fullmatch(r'[a-f0-9]{32}', arguments['token']):
                raise IPCError('invalid media context')
            try:
                command_body(arguments.get('player'), arguments.get('action'), arguments.get('value'))
            except (ValueError, TypeError) as error:
                raise IPCError('invalid media command') from error
    if operation == 'configure_input':
        if type(arguments.get('enabled')) is not bool or not isinstance(arguments.get('device_id', ''), str) or \
                arguments.get('device_id') and not re.fullmatch(r'[A-Za-z0-9_-]{32,38}', arguments['device_id']):
            raise IPCError('invalid input setting')
    if operation == 'configure_media_player':
        if arguments.get('slot') not in ('music', 'video'):
            raise IPCError('invalid media slot')
        value = arguments.get('application')
        if not isinstance(value, str) or value and not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,240}\.desktop', value):
            raise IPCError('invalid media application')
    if operation in ('local_media_tracks', 'open_media_file'):
        if arguments.get('slot') not in ('music', 'video'):
            raise IPCError('invalid media slot')
        if operation == 'open_media_file':
            path, application = arguments.get('path'), arguments.get('application')
            if (not isinstance(path, str) or not os.path.isabs(path) or len(path) > 4096 or '\x00' in path or
                    not isinstance(application, str) or not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,240}\.desktop', application)):
                raise IPCError('invalid media file')
        elif arguments.get('track') is not None and (not isinstance(arguments['track'], str) or
                not re.fullmatch(r'/[A-Za-z0-9_/]{1,500}', arguments['track']) or not isinstance(arguments.get('token'), str) or
                not re.fullmatch(r'[a-f0-9]{64}', arguments['token'])):
            raise IPCError('invalid media track')
    if operation == 'input_send':
        if (not isinstance(arguments.get('device_id'), str) or not re.fullmatch(r'[A-Za-z0-9_-]{32,38}', arguments['device_id']) or
                not isinstance(arguments.get('token'), str) or not re.fullmatch(r'[a-f0-9]{32}', arguments['token'])):
            raise IPCError('invalid input context')
        from magnolie_kde_input import input_body
        try:
            input_body(arguments.get('body'))
        except (ValueError, TypeError) as error:
            raise IPCError('invalid input packet') from error
    if operation == 'open_filesystem':
        if (set(arguments) != {'device_id', 'token'} or not isinstance(arguments.get('device_id'), str) or
                not re.fullmatch(r'[A-Za-z0-9_-]{32,38}', arguments['device_id']) or
                not isinstance(arguments.get('token'), str) or not re.fullmatch(r'[a-f0-9]{32}', arguments['token'])):
            raise IPCError('invalid filesystem request')
    if operation == "poll_events":
        after = arguments.get("after")
        timeout = arguments.get("timeout", 20)
        if (not isinstance(after, int) or isinstance(after, bool) or after < 0
                or isinstance(timeout, bool) or not isinstance(timeout, (int, float))
                or not 0 <= timeout <= 25
                or "book_witness" in arguments and (type(arguments["book_witness"]) is not bool or not arguments.get("subscriber"))):
            raise IPCError("invalid event poll")
    if operation in ("gui_subscribe", "gui_unsubscribe", "gui_visibility", "gui_connection_book_witness", "phone_connection_content_offer",
                      "gui_readiness", "gui_actor_book_source", "phone_actor_source", "phone_actor_scope", "phone_actor_producer", "phone_actor_observer", "phone_actor_historical_review", "phone_actor_historical_prepare", "phone_actor_registry", "phone_actor_start", "phone_actor_cancel", "phone_actor_reply", "set_digitizer_target") or operation == "poll_events" \
            and "subscriber" in arguments:
        subscriber = arguments.get("subscriber")
        if not isinstance(subscriber, str) or not re.fullmatch(r"[a-f0-9]{32}", subscriber):
            raise IPCError("invalid GUI subscriber")
    if operation == "gui_visibility" and not isinstance(arguments.get("visible"), bool):
        raise IPCError("invalid GUI visibility")
    if operation == "gui_readiness" and not isinstance(arguments.get("ready"), bool):
        raise IPCError("invalid GUI readiness")
    if operation == "gui_actor_book_source" and arguments.get("source") is not None and (
            not isinstance(arguments["source"], str) or re.fullmatch(r"[0-9a-f]{64}", arguments["source"]) is None):
        raise IPCError("invalid native book source")
    if operation == "gui_connection_book_witness" and (
            type(arguments.get("sequence")) is not int or not 1 <= arguments["sequence"] < 2**63 or
            any(not isinstance(arguments.get(key), str) or re.fullmatch(r"[0-9a-f]{64}", arguments[key]) is None
                for key in ("book_source", "sha256", "primary_sha256"))):
        raise IPCError("invalid native connection book witness")
    if operation == "phone_connection_content_offer" and (
            not isinstance(arguments.get("ticket"), str) or re.fullmatch(r"[0-9a-f]{64}", arguments["ticket"]) is None):
        raise IPCError("invalid native connection content offer")
    if operation in ("phone_actor_source", "phone_actor_scope") and (not _status_query_id(arguments.get("peer_id")) or
            not isinstance(arguments.get("fingerprint"), str) or
            re.fullmatch(r"[0-9A-Fa-f]{4}(?:-[0-9A-Fa-f]{4}){3}", arguments["fingerprint"]) is None or
            not isinstance(arguments.get("book_source"), str) or re.fullmatch(r"[0-9a-f]{64}", arguments["book_source"]) is None):
        raise IPCError("invalid native actor source selection")
    if operation == "phone_actor_scope" and (
            not isinstance(arguments.get("expected_source"), str) or re.fullmatch(r"[0-9a-f]{64}", arguments["expected_source"]) is None or
            type(arguments.get("offset")) is not int or not 0 <= arguments["offset"] <= 50000 or
            type(arguments.get("limit")) is not int or not 1 <= arguments["limit"] <= 128):
        raise IPCError("invalid native actor scope page")
    if operation in ("phone_actor_producer", "phone_actor_observer", "phone_actor_historical_review", "phone_actor_historical_prepare"):
        request = arguments.get('request')
        observation = operation == 'phone_actor_observer'
        historical = operation == 'phone_actor_historical_review'
        historical_prepare = operation == 'phone_actor_historical_prepare'
        hex64 = lambda value: isinstance(value, str) and re.fullmatch(r'[a-f0-9]{64}', value) is not None
        if (not hex64(arguments.get('book_source')) or not isinstance(request, dict) or
                request.get('action') not in ('begin', 'chunk', 'commit', 'abort', 'dispatch')):
            raise IPCError('invalid native producer operation')
        fields = {'action', 'actor_id', 'owner_token'}
        if request['action'] == 'begin': fields |= {'source_revision', 'native_saved_book', 'content_sha256', 'total_bytes'}
        elif request['action'] == 'dispatch': fields.add('native_saved_book')
        else: fields.add('projection_token')
        if request['action'] == 'chunk': fields |= {'offset', 'data_base64'}
        if observation:
            if request['action'] == 'dispatch': raise IPCError('Target observation cannot dispatch producer frames')
            if request['action'] == 'begin': fields.add('targets')
        if historical or historical_prepare:
            if request['action'] == 'dispatch': raise IPCError('Historical review cannot dispatch frames')
            if request['action'] == 'begin': fields |= {'review_revision', 'choices'}
        if historical_prepare:
            if request['action'] == 'begin': fields |= {'candidate_sha256', 'candidate_bytes'}
            if request['action'] == 'chunk': fields.add('channel')
        if (set(request) != fields or not _status_query_id(request.get('actor_id')) or not hex64(request.get('owner_token')) or
                request['action'] not in ('begin', 'dispatch') and not hex64(request.get('projection_token'))):
            raise IPCError('invalid native producer ownership')
        if request['action'] == 'begin':
            if historical or historical_prepare:
                revision, choices = request['review_revision'], request['choices']
                if ((revision is None) != (choices is None) or revision is not None and not hex64(revision) or
                        choices is not None and (not isinstance(choices, list) or not 1 <= len(choices) <= 256) or
                        historical_prepare and choices is None):
                    raise IPCError('invalid historical review choices')
                if choices is not None:
                    from magnolie_personal_sync import validate_body
                    try:
                        for choice in choices:
                            if (not isinstance(choice, dict) or set(choice) != {'proposal_id', 'decision', 'expected_clock', 'confirm_conflict'} or
                                    type(choice['confirm_conflict']) is not bool):
                                raise ValueError('invalid historical choice shape')
                            # This is a bounded native review group, not one
                            # wire packet (which remains limited to 32 choices).
                            validate_body('personal_sync.deletion_decision', {'format': 1, 'run_id': request['actor_id'], 'decision_id': request['actor_id'],
                                'decisions': [{key: choice[key] for key in ('proposal_id', 'decision', 'expected_clock')}]})
                    except (ValueError, TypeError, KeyError) as error:
                        raise IPCError('invalid historical review choices') from error
            if historical_prepare and (not hex64(request['candidate_sha256']) or type(request['candidate_bytes']) is not int or
                    not 2 <= request['candidate_bytes'] <= 256 * 1024 * 1024):
                raise IPCError('invalid historical candidate projection capacity')
            book = request['native_saved_book']
            if (not hex64(request['source_revision']) or not hex64(request['content_sha256']) or
                    type(request['total_bytes']) is not int or not 2 <= request['total_bytes'] <= 256 * 1024 * 1024 or
                    not isinstance(book, dict) or set(book) != {'book_source', 'sequence', 'sha256'} or
                    book['book_source'] != arguments['book_source'] or type(book['sequence']) is not int or book['sequence'] <= 0 or not hex64(book['sha256'])):
                raise IPCError('invalid native producer writer observation')
            if observation:
                targets = request['targets']
                if not isinstance(targets, list) or not 1 <= len(targets) <= 256:
                    raise IPCError('invalid native target observation capacity')
                from magnolie_personal_sync import validate_body
                try:
                    for target in targets:
                        if not isinstance(target, dict) or set(target) != {'proposal_id', 'kind', 'id', 'parent_id', 'prior_hash', 'clock'}:
                            raise ValueError('invalid target shape')
                        validate_body('personal_sync.deletion_proposals', {'format': 1, 'run_id': request['actor_id'],
                            'proposal_batch_id': request['actor_id'], 'sequence': 0, 'last': True,
                            'proposals': [dict(target, deleted_ms=0, label='')]})
                except (ValueError, TypeError, KeyError) as error:
                    raise IPCError('invalid native target observation') from error
        if request['action'] == 'dispatch':
            book = request['native_saved_book']
            if (not isinstance(book, dict) or set(book) != {'book_source', 'sequence', 'sha256'} or
                    book['book_source'] != arguments['book_source'] or type(book['sequence']) is not int or book['sequence'] <= 0 or not hex64(book['sha256'])):
                raise IPCError('invalid native producer dispatch writer')
        if request['action'] == 'chunk' and (
                type(request['offset']) is not int or not 0 <= request['offset'] < 256 * 1024 * 1024 or
                not isinstance(request['data_base64'], str) or not 1 <= len(request['data_base64']) <= 43692):
            raise IPCError('invalid native producer chunk')
        if historical_prepare and request['action'] == 'chunk' and request['channel'] not in ('book', 'candidate'):
            raise IPCError('invalid historical projection channel')
    if operation == "phone_actor_registry":
        request = arguments.get("request")
        if (not isinstance(arguments.get("book_source"), str) or re.fullmatch(r"[0-9a-f]{64}", arguments["book_source"]) is None or
                not isinstance(request, dict) or request.get("action") not in ("create", "status", "read", "staging", "prepare_commit", "commit", "cancel", "begin_completion", "advance_completion", "late_review", "late_prepare", "late_confirm")):
            raise IPCError("invalid native actor registry request")
        if request["action"] == "create":
            fields = {"action", "peer_id", "fingerprint"} | ({"expected_source"} if "expected_source" in request else set())
            if (set(request) != fields or not _status_query_id(request["peer_id"]) or
                    not isinstance(request["fingerprint"], str) or re.fullmatch(r"[0-9A-Fa-f]{4}(?:-[0-9A-Fa-f]{4}){3}", request["fingerprint"]) is None):
                raise IPCError("invalid native actor creation")
            if "expected_source" in request and (not isinstance(request["expected_source"], str) or re.fullmatch(r"[0-9a-f]{64}", request["expected_source"]) is None):
                raise IPCError("invalid native actor source revision")
        else:
            fields = {"action", "actor_id", "owner_token"} | ({"message_id"} if request["action"] == "read" else set())
            if request["action"] == "staging": fields |= {"offset", "limit", "expected_revision"}
            if request['action'] == 'late_review': fields |= {'offset', 'limit', 'expected_revision', 'native_saved_book'}
            if request['action'] == 'late_prepare': fields |= {'review_revision', 'after_sha256', 'native_saved_book'}
            if request['action'] == 'late_confirm': fields |= {'claim_token', 'native_saved_book'}
            if request["action"] == "staging" and "attachment_sha256" in request: fields.add("attachment_sha256")
            if request["action"] == "prepare_commit": fields |= {"view_revision", "after_sha256", "native_saved_book"}
            if request["action"] == "prepare_commit" and "deletion_plan" in request:
                fields.add("deletion_plan")
                plan = request["deletion_plan"]
                if (not isinstance(plan, dict) or set(plan) != {"choices", "intents"} or
                        any(not isinstance(plan[name], list) or len(plan[name]) > 256 for name in ("choices", "intents"))):
                    raise IPCError("invalid native actor deletion review")
            if request["action"] == "commit": fields |= {"claim_token", "native_saved_book"}
            if request["action"] == "begin_completion": fields |= {"claim_token", "native_saved_book"}
            if request["action"] == "advance_completion": fields.add("native_saved_book")
            if (set(request) != fields or not _status_query_id(request["actor_id"]) or
                    not isinstance(request["owner_token"], str) or re.fullmatch(r"[0-9a-f]{64}", request["owner_token"]) is None or
                    request["action"] == "read" and not _status_query_id(request["message_id"])):
                raise IPCError("invalid native actor ownership")
            if request["action"] in ("staging", "late_review") and (type(request["offset"]) is not int or request["offset"] < 0 or
                    type(request["limit"]) is not int or not 1 <= request["limit"] <= 65536 or
                    not isinstance(request["expected_revision"], str) or
                    request["expected_revision"] != "" and re.fullmatch(r"[0-9a-f]{64}", request["expected_revision"]) is None or
                    request["offset"] != 0 and request["expected_revision"] == ""):
                raise IPCError("invalid native actor staging read")
            if request["action"] == "staging" and "attachment_sha256" in request and (
                    not isinstance(request["attachment_sha256"], str) or re.fullmatch(r"[0-9a-f]{64}", request["attachment_sha256"]) is None or
                    request["expected_revision"] == ""):
                raise IPCError("invalid native actor attachment read")
            if request["action"] in ("prepare_commit", "commit", "begin_completion", "advance_completion", "late_review", "late_prepare", "late_confirm"):
                book = request["native_saved_book"]
                hashes = (request['review_revision'], request['after_sha256']) if request['action'] == 'late_prepare' else (request["view_revision"], request["after_sha256"]) if request["action"] == "prepare_commit" else (
                    () if request["action"] in ("advance_completion", "late_review") else (request["claim_token"],))
                if (any(not isinstance(value, str) or re.fullmatch(r"[0-9a-f]{64}", value) is None for value in hashes) or
                        not isinstance(book, dict) or set(book) != {"book_source", "sequence", "sha256"} or
                        book["book_source"] != arguments["book_source"] or type(book["sequence"]) is not int or book["sequence"] <= 0 or
                        not isinstance(book["sha256"], str) or re.fullmatch(r"[0-9a-f]{64}", book["sha256"]) is None):
                    raise IPCError("invalid native actor saved-book proof")
    if operation in ("phone_actor_start", "phone_actor_cancel"):
        _request_shape("phone_actor_registry", {"subscriber": arguments.get("subscriber"), "book_source": arguments.get("book_source"),
            "request": {"action": "status", "actor_id": arguments.get("actor_id"), "owner_token": arguments.get("owner_token")}})
    if operation == "phone_actor_reply":
        _request_shape("phone_actor_registry", {"subscriber": arguments["subscriber"], "book_source": arguments["book_source"],
            "request": {"action": "commit", "actor_id": arguments["actor_id"], "owner_token": arguments["owner_token"],
                "claim_token": arguments["claim_token"], "native_saved_book": arguments["native_saved_book"]}})
        if (not isinstance(arguments["batches"], list) or not 1 <= len(arguments["batches"]) <= 4096 or
                not isinstance(arguments["sources"], list) or len(arguments["sources"]) > 256):
            raise IPCError("invalid native actor reply")
    if operation == "set_digitizer_target":
        if (type(arguments.get('enabled')) is not bool or not isinstance(arguments.get('token'), str) or
                not re.fullmatch(r'[0-9a-fA-F-]{36}', arguments['token']) or
                not isinstance(arguments.get('device_id'), str) or len(arguments['device_id']) > 200):
            raise IPCError('invalid digitizer target')
    if operation == "accept_receive" and (not isinstance(arguments.get("directory", ""), str)
            or len(arguments.get("directory", "").encode("utf-8")) > 4096):
        raise IPCError("invalid receive destination")
    if operation == "confirm_pairing" and not isinstance(
            arguments.get("code_matches"), bool):
        raise IPCError("pairing decision must be boolean")
    if operation == "begin_pairing" and not isinstance(
            arguments.get("replace_stored", False), bool):
        raise IPCError("pairing replacement flag must be boolean")
    return allowed


@dataclass(frozen=True)
class _GuiSubscriberLease:
    pid: int
    deadline: float
    visible: bool = False
    ready: bool = False


@dataclass(frozen=True)
class _GuiConnectionBookWitness:
    sequence: int
    sha256: str
    primary_sha256: str
    primary_identity: tuple
    token: str = field(repr=False)


@dataclass(frozen=True)
class _GuiBookLease:
    source: str
    generation: str
    pidfd: Optional[int]
    connection_book: Optional[_GuiConnectionBookWitness] = None


@dataclass(frozen=True)
class _DaemonConnectionOffer:
    phone: object
    subscriber: str
    owner: _GuiBookLease
    kind: str
    peer_id: str
    reader_nonce: bytes
    message_id: str
    token: str = field(repr=False)
    deadline: int
    saved_book: dict


class IPCServer:
    # Keep outside the public operation table; independent of general phone IPC.
    _native_screen_view_checked = False

    def _native_screen_supported(self):
        if not self._native_screen_view_checked:
            return False
        from magnolie_phone_screen_local import peer_pidfd_available
        return peer_pidfd_available()

    def __init__(self, backend, path=None, settings_getter=None,
                 settings_setter=None, shutdown_callback=None,
                 operation_callback=None, phone_backend=None,
                 phone_event_getter=None):
        self._backend = None
        self.path = path or socket_path()
        self.listener = None
        self.thread = None
        self.stopped = threading.Event()
        self.status_extra = None
        self.settings_getter = settings_getter or read_settings
        self.settings_setter = settings_setter or write_settings
        self.shutdown_callback = shutdown_callback
        self.operation_callback = operation_callback
        self.phone_backend = phone_backend
        self.phone_event_getter = phone_event_getter
        self.phone_alert_handler = None
        self._events = deque(maxlen=MAX_EVENTS)
        self._event_sequence = 0
        self._event_condition = threading.Condition()
        self._gui_subscribers = {}
        self._gui_actor_books = {}
        self._connection_offers = {}
        self._phone_actor_epoch = os.urandom(32).hex()
        self._phone_actor_registries = {}
        self._phone_actor_owners = {}
        self._phone_actor_handles = {}
        self._phone_actor_book_probes = {}
        self._phone_actor_historical_probes = {}  # Only live metadata, never a book snapshot/provider cache.
        self._phone_actor_projections = {}
        self.backend = backend
        self.lifecycle = "ready"
        self._handlers = threading.BoundedSemaphore(MAX_IPC_HANDLERS)
        self._screen_setup = threading.BoundedSemaphore(1)
        self._screen_lock = threading.Lock()
        self._connection_write = threading.BoundedSemaphore(1)
        self._screen_worker = None
        self._screen_owner = None
        self.screen_view_drained = True
        self._mutation_lock = threading.RLock()
        self.settings_revision = 0
        self.phone_provider = None
        self._owner_uid = os.getuid()
        self._lease = None
        from magnolie_setup_state import PhoneSetupSessions
        self.setup_sessions = PhoneSetupSessions(self._setup_phone, lambda: self.backend,
            data_directory, local_device_name, startup=self._setup_startup)

    @property
    def backend(self):
        return self._backend

    @backend.setter
    def backend(self, value):
        self._backend = value
        if value is not None and not getattr(value, 'native', False) and callable(getattr(type(value), 'configure_input', None)):
            value.configure_input(permitted=self.gui_input_ready)

    def _setup_phone(self, create):
        if self.phone_provider is not None:
            return self.phone_provider(create)
        return self.phone_backend

    def _setup_startup(self, adapter, transports):
        with self._mutation_lock:
            adapter._commit_startup_local(transports, self.settings_getter, self.settings_setter, start_service=False)
            if transports: self.settings_revision += 1

    def gui_present(self):
        now = time.monotonic()
        with self._event_condition:
            self._gui_subscribers = {key: value for key, value in
                self._gui_subscribers.items() if value.deadline > now}
            return any(value.visible for value in self._gui_subscribers.values())

    def gui_personal_ready(self):
        now = time.monotonic()
        with self._event_condition:
            self._gui_subscribers = {key: value for key, value in
                self._gui_subscribers.items() if value.deadline > now}
            return any(value.visible and value.ready
                       for value in self._gui_subscribers.values())

    def _gui_lease_for_peer(self, subscriber, pid):
        """Check the socket process while the caller holds the event condition."""
        lease = self._gui_subscribers.get(subscriber)
        if pid is None or pid <= 0 or (lease is not None and lease.pid != pid):
            raise IPCError("GUI subscriber belongs to a different IPC process")
        return lease

    def _drop_gui_book(self, subscriber):
        # All changes and uses of the process descriptor share the event lock.
        book = self._gui_actor_books.pop(subscriber, None)
        if book is not None and book.pidfd is not None:
            os.close(book.pidfd)
        return book is not None

    def _live_gui_book(self, subscriber, now):
        from magnolie_phone_screen_local import unix_peer_pidfd_is_live

        book = self._gui_actor_books.get(subscriber)
        lease = self._gui_subscribers.get(subscriber)
        if book is None:
            return None
        if (lease is None or lease.deadline <= now or
                (book.pidfd is not None and not unix_peer_pidfd_is_live(book.pidfd))):
            self._drop_gui_book(subscriber)
            return None
        return book

    def gui_actor_book_source(self, subscriber, expected_source, *, peer_pid=None):
        """Exact native GUI owner lease, not the aggregate any-GUI readiness predicate."""
        with self._event_condition:
            lease = self._gui_subscribers.get(subscriber)
            book = self._live_gui_book(subscriber, time.monotonic())
            if not lease or not lease.visible or not lease.ready:
                self._drop_gui_book(subscriber)
                return None
            if not book or book.source != expected_source or peer_pid is not None and lease.pid != peer_pid:
                return None
            return hashlib.sha256((subscriber + ":" + book.source + ":" + book.generation).encode("ascii")).hexdigest()

    def _connection_book_lease(self, subscriber, source, pid):
        # Caller holds the event condition. Even a live numeric PID alone
        # cannot establish or reuse this protected connection book witness.
        lease = self._gui_lease_for_peer(subscriber, pid)
        book = self._live_gui_book(subscriber, time.monotonic())
        if (self.lifecycle != "ready" or self.stopped.is_set() or self.phone_backend is None or
                lease is None or not lease.visible or not lease.ready or book is None or
                book.source != source or book.pidfd is None):
            raise IPCError("The exact native connection book owner is unavailable")
        return book

    def _bind_connection_book(self, subscriber, book_source, sequence, sha256, primary_sha256, pid):
        from magnolie_connection_book_file import observe_connection_primary

        with self._event_condition:
            original = self._connection_book_lease(subscriber, book_source, pid)
        identity = observe_connection_primary(data_directory(), primary_sha256)
        with self._event_condition:
            current = self._connection_book_lease(subscriber, book_source, pid)
            if current is not original:
                raise IPCError("The native connection book owner changed")
            existing = current.connection_book
            if existing is not None and sequence <= existing.sequence:
                if (sequence, sha256, primary_sha256, identity) != (
                        existing.sequence, existing.sha256, existing.primary_sha256, existing.primary_identity):
                    raise IPCError("The native connection book witness changed")
                return {"token": existing.token}
            if existing is not None and identity == existing.primary_identity:
                raise IPCError("The native connection book sequence requires a new file")
            witness = _GuiConnectionBookWitness(sequence, sha256, primary_sha256, identity, secrets.token_hex(32))
            self._gui_actor_books[subscriber] = replace(current, connection_book=witness)
            return {"token": witness.token}

    def _current_connection_book_owners(self, phone):
        # Caller holds the event condition; no GUI RPC is made under phone.lock.
        if self.lifecycle != "ready" or self.stopped.is_set() or self.phone_backend is not phone:
            return []
        owners = []
        now = time.monotonic()
        for subscriber in list(self._gui_actor_books):
            book = self._live_gui_book(subscriber, now)
            lease = self._gui_subscribers.get(subscriber)
            if book is not None and book.pidfd is not None and book.connection_book is not None and lease.visible and lease.ready:
                owners.append((subscriber, book))
        return owners

    def connection_saved_book(self, phone):
        from magnolie_connection_book_file import connection_primary_identity

        with self._event_condition:
            owners = self._current_connection_book_owners(phone)
            if len(owners) != 1:
                return None
            _, book = owners[0]
            try:
                if connection_primary_identity(data_directory()) != book.connection_book.primary_identity:
                    return None
            except OSError:
                return None
            if self._current_connection_book_owners(phone) != owners:
                return None
            return {"book_source": book.source, "sequence": book.connection_book.sequence,
                    "sha256": book.connection_book.sha256}

    def _connection_book_required(self, subscriber, pid):
        from magnolie_connection_book_file import connection_primary_identity

        if (self.lifecycle != "ready" or self.stopped.is_set() or self.phone_backend is None or
                not _connection_book_witness_supported()):
            return False
        with self._event_condition:
            lease = self._gui_lease_for_peer(subscriber, pid)
            if lease is None or lease.deadline <= time.monotonic() or not lease.visible or not lease.ready:
                return False
            book = self._live_gui_book(subscriber, time.monotonic())
            if book is None:
                return True
            if book.pidfd is None:
                return False
            if book.connection_book is None:
                return True
            try:
                return connection_primary_identity(data_directory()) != book.connection_book.primary_identity
            except OSError:
                return False  # Locked/recovering/missing profiles cannot supply a witness.

    def configure_connection_content(self, phone):
        phone.native_connection_saved_book = lambda: self.connection_saved_book(phone)
        phone.native_connection_content_offer_ready = lambda *offer: self._queue_connection_content_offer(phone, *offer)

    def _reap_connection_offers(self, now):
        for ticket, offer in list(self._connection_offers.items()):
            if (offer.deadline <= now or self.phone_backend is not offer.phone or
                    self._gui_actor_books.get(offer.subscriber) is not offer.owner):
                self._connection_offers.pop(ticket, None)

    def _queue_connection_content_offer(self, phone, kind, peer_id, reader_nonce, message_id, token, deadline, saved_book):
        from magnolie_telefon import now_ms

        with phone.lock, self._event_condition:
            now = now_ms()
            owners = self._current_connection_book_owners(phone)
            self._reap_connection_offers(now)
            if (deadline <= now or len(owners) != 1 or self.connection_saved_book(phone) != saved_book or
                    len(self._connection_offers) >= MAX_CONNECTION_OFFERS):
                return
            subscriber, owner = owners[0]
            offer = _DaemonConnectionOffer(phone, subscriber, owner, kind, peer_id, reader_nonce, message_id,
                                           token, deadline, dict(saved_book))
            if offer in self._connection_offers.values():
                return
            ticket = secrets.token_hex(32)
            self._connection_offers[ticket] = offer
            if not self.publish_event("connection_content_offer", {"ticket": ticket}):
                self._connection_offers.pop(ticket, None)

    def _take_connection_content_offer(self, phone, subscriber, ticket, peer_pid):
        from magnolie_telefon import now_ms

        def current(offer):
            return (offer.phone is phone and offer.subscriber == subscriber and offer.deadline > now_ms() and
                    self._connection_book_lease(subscriber, offer.owner.source, peer_pid) is offer.owner and
                    self.connection_saved_book(phone) == offer.saved_book)

        with phone.lock:
            with self._event_condition:
                self._reap_connection_offers(now_ms())
                offer = self._connection_offers.get(ticket)
                if offer is None or not current(offer):
                    raise IPCError("The native connection content offer is unavailable.")
                self._connection_offers.pop(ticket)
            payload = phone.read_gui_connection_content_offer(offer.kind, offer.peer_id, offer.reader_nonce, offer.message_id,
                                                              offer.token, offer.saved_book)
            with self._event_condition:
                if not current(offer):
                    raise IPCError("The native connection content offer is unavailable.")
            event = "personal_sync_connection_initial" if offer.kind == "initial" else "personal_sync"
            return {"event": event, "payload": payload}

    def _phone_actor_registry(self, subscriber, book_source):
        from magnolie_personal_actor_store import ActorStore
        phone = self.phone_backend
        if phone is None:
            raise IPCError("Native phone service is unavailable")
        with phone.lock:
            key = (subscriber, book_source)
            registry = self._phone_actor_registries.get(key)
            if registry is None:
                if len(self._phone_actor_registries) >= 32:
                    raise IPCError("Native actor owner capacity exceeded")
                registry = ActorStore(phone.store, lambda peer, fingerprint: phone.current_actor_source(peer, fingerprint,
                    lambda: self.gui_actor_book_source(subscriber, book_source)), epoch=self._phone_actor_epoch, source_guard=phone.lock,
                    source_owned=lambda actor_id: self._phone_actor_owners.get(actor_id) == key,
                    completion_source=lambda peer, fingerprint: phone.current_actor_completion_authority(peer, fingerprint,
                        lambda: self.gui_actor_book_source(subscriber, book_source)))
                self._phone_actor_registries[key] = registry
            return registry

    def _live_actor_saved_book(self, actor_id, subscriber, book_source):
        from magnolie_personal_actor_completion import NativeBookProofPending
        with self.phone_backend.lock:
            owner = (subscriber, book_source)
            if self._phone_actor_owners.get(actor_id) != owner or self.gui_actor_book_source(*owner) is None:
                return None
            probe = self._phone_actor_book_probes.get(actor_id)
            if probe is None or probe[0] != owner or probe[2] <= time.monotonic():
                raise NativeBookProofPending("Fresh native GUI writer observation required")
            return json.loads(json.dumps(probe[1]))

    def _live_actor_historical_witness(self, actor_id, subscriber, book_source, operation, claim_token):
        with self.phone_backend.lock:
            owner = (subscriber, book_source)
            if self.stopped.is_set() or self._phone_actor_owners.get(actor_id) != owner or self.gui_actor_book_source(*owner) is None:
                return None
            probe = self._phone_actor_historical_probes.get(actor_id)
            if probe is None or probe['owner'] != owner or probe['expires'] <= time.monotonic():
                return None
            if probe['purpose'] != 'prepare' or operation not in ('begin', 'save'):
                return None
            if not isinstance(claim_token, str) or re.fullmatch(r'[a-f0-9]{64}', claim_token) is None:
                return None
            # Only the native controller can produce this first claim token,
            # synchronously inside this exact protected Prepare operation.
            if probe['claim_token'] is None: probe['claim_token'] = claim_token
            if not secrets.compare_digest(probe['claim_token'], claim_token):
                return None
            return probe['witness']

    def _phone_actor_historical_prepare_operation(self, arguments):
        from magnolie_personal_actor_store import ActorHandle, NativeSavedBookContentWitness
        from magnolie_personal_actor_projection import NativeHistoricalPrepareProjection
        phone = self.phone_backend; request = arguments['request']
        actor_id = request['actor_id']; owner = (arguments['subscriber'], arguments['book_source'])
        handle = ActorHandle(actor_id, request['owner_token'])
        with phone.lock:
            self._reap_actor_projections()
            if self._phone_actor_owners.get(actor_id) != owner or self.gui_actor_book_source(*owner) is None:
                raise IPCError('Native historical writer owner is unavailable')
            registry = self._phone_actor_registry(*owner); registry.require_current(handle)
            if request['action'] == 'begin':
                if self._phone_actor_projections or actor_id in self._phone_actor_book_probes or actor_id in self._phone_actor_historical_probes:
                    raise IPCError('Native historical writer projection is already in use')
                expires = time.monotonic() + 30
                saved = copy.deepcopy(request['native_saved_book'])
                def owned():
                    if (self.stopped.is_set() or time.monotonic() >= expires or self._phone_actor_owners.get(actor_id) != owner or
                            self.gui_actor_book_source(*owner) is None):
                        return False
                    registry.require_current(handle)
                    return True
                status = registry.status(handle)
                receiver = NativeHistoricalPrepareProjection(saved, request['content_sha256'], request['total_bytes'],
                    request['candidate_sha256'], request['candidate_bytes'], request['source_revision'], current_owner=owned,
                    current_source=lambda: registry.current_source(status['peer_id'], status['fingerprint']), current_saved_book=lambda: saved if owned() else None)
                self._phone_actor_projections[actor_id] = {'receiver': receiver, 'owner': owner, 'handle': handle, 'saved': saved,
                    'expires': expires, 'purpose': 'historical_prepare', 'review_revision': request['review_revision'], 'choices': copy.deepcopy(request['choices'])}
                return {'projection_token': receiver.token, 'received_bytes': receiver.received_bytes}
            slot = self._phone_actor_projections.get(actor_id)
            if (slot is None or slot['owner'] != owner or slot['handle'] != handle or slot['purpose'] != 'historical_prepare' or
                    not secrets.compare_digest(request['projection_token'], slot['receiver'].token)):
                raise IPCError('Native historical writer projection is unavailable')
            receiver = slot['receiver']
            try:
                if request['action'] == 'abort': receiver.close(); return {'aborted': True}
                if request['action'] == 'chunk':
                    return {'received_bytes': receiver.append(receiver.token, request['channel'], request['offset'], request['data_base64'])}
                snapshot, candidate = receiver.finish(receiver.token)
                status = registry.status(handle)
                if actor_id in self._phone_actor_historical_probes or actor_id in self._phone_actor_book_probes:
                    raise IPCError('Native historical proof is already in use')
                token = object()
                probe = {'owner': owner, 'handle': handle, 'purpose': 'prepare', 'claim_token': None,
                    'witness': NativeSavedBookContentWitness.from_snapshot(snapshot), 'expires': slot['expires'], 'operation_token': token}
                self._phone_actor_historical_probes[actor_id] = probe
                try:
                    result = phone.prepare_personal_actor_historical_restore_save(registry, handle, slot['review_revision'], slot['choices'], candidate,
                        native_book_source=lambda: owner[1] if self.gui_actor_book_source(*owner) is not None else None,
                        native_saved_book=lambda: slot['saved'], native_producer_book=lambda: snapshot,
                        native_book_witness=lambda operation, claim: self._live_actor_historical_witness(actor_id, *owner, operation, claim),
                        native_completion_saved_book=lambda: self._live_actor_saved_book(actor_id, *owner),
                        native_completion_authority=lambda: phone.current_actor_completion_authority(status['peer_id'], status['fingerprint'], lambda: self.gui_actor_book_source(*owner)))
                    if probe['claim_token'] != result['claim_token']:
                        registry.cancel(handle)
                        raise IPCError('Native historical writer claim changed')
                    return result
                finally:
                    if self._phone_actor_historical_probes.get(actor_id, {}).get('operation_token') is token:
                        self._phone_actor_historical_probes.pop(actor_id, None)
            finally:
                if receiver.closed:
                    receiver.close(); self._phone_actor_projections.pop(actor_id, None)

    def _phone_actor_producer_operation(self, arguments, *, observation=False, historical_review=False):
        from magnolie_personal_actor_store import ActorHandle
        from magnolie_personal_actor_projection import NativeBookProjection
        phone = self.phone_backend; request = arguments['request']
        purpose = (observation, historical_review)
        if observation and historical_review:
            raise IPCError('Invalid native projection purpose')
        if (observation or historical_review) and request['action'] == 'dispatch':
            raise IPCError('Target observation cannot dispatch producer frames')
        if request['action'] == 'dispatch' and not observation and not historical_review:
            return self._phone_actor_producer_dispatch(arguments)
        actor_id = request['actor_id']; owner = (arguments['subscriber'], arguments['book_source'])
        handle = ActorHandle(actor_id, request['owner_token'])
        with phone.lock:
            # Reap before allocating; there is only ONE operation-local buffer
            # globally, not one unbounded book cache per GUI/run/subscriber.
            self._reap_actor_projections()
            if self._phone_actor_owners.get(actor_id) != owner or self.gui_actor_book_source(*owner) is None:
                raise IPCError('Native producer owner is unavailable')
            registry = self._phone_actor_registry(*owner); registry.require_current(handle)
            expires = time.monotonic() + 30
            def owned():
                if (self.stopped.is_set() or time.monotonic() >= expires or
                        self._phone_actor_owners.get(actor_id) != owner or self.gui_actor_book_source(*owner) is None):
                    return False
                registry.require_current(handle)
                return True
            status = registry.status(handle)
            current_source = lambda: registry.current_source(status['peer_id'], status['fingerprint'])
            if request['action'] == 'begin':
                if self._phone_actor_projections:
                    raise IPCError('Native producer projection capacity exceeded')
                saved = json.loads(json.dumps(request['native_saved_book']))
                receiver = NativeBookProjection(saved, request['content_sha256'], request['total_bytes'], request['source_revision'],
                    current_owner=owned, current_source=current_source,
                    current_saved_book=lambda: saved if owned() else None)
                self._phone_actor_projections[actor_id] = {'receiver': receiver, 'owner': owner, 'handle': handle,
                    'saved': saved, 'expires': expires, 'purpose': purpose,
                    'targets': copy.deepcopy(request['targets']) if observation else None,
                    'historical_review': {'revision': request['review_revision'], 'choices': copy.deepcopy(request['choices'])} if historical_review else None}
                return {'projection_token': receiver.token, 'received_bytes': 0}
            slot = self._phone_actor_projections.get(actor_id)
            if (slot is None or slot['owner'] != owner or slot['handle'] != handle or slot['purpose'] != purpose or
                    not secrets.compare_digest(request['projection_token'], slot['receiver'].token)):
                # A foreign handle/token must never abort the legitimate slot.
                raise IPCError('Native producer projection is unavailable')
            receiver = slot['receiver']
            expires = slot['expires']
            try:
                if request['action'] == 'abort':
                    receiver.close(); return {'aborted': True}
                if request['action'] == 'chunk':
                    return {'received_bytes': receiver.append(receiver.token, request['offset'], request['data_base64'])}
                snapshot = receiver.finish(receiver.token)
                # No callback is installed on the daemon service. The immutable
                # projection exists only on this stack during the native call.
                if historical_review:
                    providers = {'native_book_source': lambda: owner[1] if owned() else None,
                        'native_saved_book': lambda: slot['saved'] if owned() else None,
                        'native_producer_book': lambda: snapshot if owned() else None}
                    selection = slot['historical_review']
                    if selection['choices'] is None:
                        return phone.review_personal_actor_incoming_targets(registry, handle, **providers)
                    return phone.review_personal_actor_historical_restore(registry, handle, selection['revision'], selection['choices'], **providers)
                if observation:
                    return {'observations': phone.observe_personal_actor_incoming_targets(registry, handle, slot['targets'],
                        native_book_source=lambda: owner[1] if owned() else None,
                        native_saved_book=lambda: slot['saved'] if owned() else None,
                        native_producer_book=lambda: snapshot if owned() else None)}
                return phone.produce_personal_actor_proposals(registry, handle,
                    native_book_source=lambda: owner[1] if owned() else None,
                    native_saved_book=lambda: slot['saved'] if owned() else None,
                    native_producer_book=lambda: snapshot if owned() else None)
            finally:
                if receiver.closed:
                    receiver.close(); self._phone_actor_projections.pop(actor_id, None)

    def _phone_actor_producer_dispatch(self, arguments):
        from magnolie_personal_actor_store import ActorHandle
        phone = self.phone_backend; request = arguments['request']
        actor_id = request['actor_id']; owner = (arguments['subscriber'], arguments['book_source']); token = object()
        with phone.lock:
            if self._phone_actor_owners.get(actor_id) != owner or self.gui_actor_book_source(*owner) is None:
                raise IPCError('Native producer owner is unavailable')
            if actor_id in self._phone_actor_book_probes or actor_id in self._phone_actor_projections:
                raise IPCError('Native producer writer observation is already in use')
            registry = self._phone_actor_registry(*owner); handle = ActorHandle(actor_id, request['owner_token'])
            registry.require_current(handle)
            self._phone_actor_book_probes[actor_id] = (owner, json.loads(json.dumps(request['native_saved_book'])), time.monotonic() + 1, token)
        try:
            # GUI caller holds the actual writer lock throughout this RPC; no
            # phone/SQLite guard is held across encrypted channel I/O.
            return phone.dispatch_personal_actor_proposals(registry, handle,
                native_saved_book=lambda: self._live_actor_saved_book(actor_id, *owner))
        finally:
            with phone.lock:
                probe = self._phone_actor_book_probes.get(actor_id)
                if probe is not None and probe[3] is token:
                    self._phone_actor_book_probes.pop(actor_id, None)

    def _reap_actor_projections(self):
        # Caller owns phone.lock. Reaping is also run by ordinary owner lifecycle
        # maintenance, so abandoned chunks do not retain plaintext indefinitely.
        for actor_id, slot in list(self._phone_actor_projections.items()):
            invalid = (slot['expires'] <= time.monotonic() or self.stopped.is_set() or
                self._phone_actor_owners.get(actor_id) != slot['owner'] or self.gui_actor_book_source(*slot['owner']) is None)
            if not invalid:
                try:
                    slot['receiver']._require(slot['receiver'].token)
                except (PermissionError, ValueError, IPCError):
                    invalid = True
            if invalid:
                slot['receiver'].close(); self._phone_actor_projections.pop(actor_id, None)

    def _phone_actor_completion_operation(self, arguments):
        """Explicit synchronous GUI-owner step, never a cached writer provider.

        The native proxy requires its GUI owner thread to remain in this RPC.
        Proofs expire conservatively and are erased in finally; between calls
        terminal controls may wait, but cannot acquire data or dispatch rights.
        """
        from magnolie_personal_actor_store import ActorHandle
        phone = self.phone_backend
        request = arguments["request"]
        actor_id, subscriber, book_source = request["actor_id"], arguments["subscriber"], arguments["book_source"]
        owner = (subscriber, book_source)
        token = object()
        with phone.lock:
            if self._phone_actor_owners.get(actor_id) != owner or self.gui_actor_book_source(*owner) is None:
                raise IPCError("Native actor owner is unavailable")
            if actor_id in self._phone_actor_book_probes:
                raise IPCError("Native actor writer proof is already in use")
            registry = self._phone_actor_registry(*owner)
            handle = ActorHandle(actor_id, request["owner_token"])
            fingerprint = registry.status(handle)["fingerprint"]
            admission = phone.personal_actor_admissions.get(actor_id)
            if admission is None or admission["registry"] is not registry or admission["handle"] != handle:
                raise IPCError("Native actor admission is unavailable")
            peer_id = admission["peer"]
            self._phone_actor_book_probes[actor_id] = (owner, json.loads(json.dumps(request["native_saved_book"])), time.monotonic() + 1, token)
        try:
            if request['action'] == 'late_review':
                return phone.read_personal_actor_late_review(registry, handle, offset=request['offset'], limit=request['limit'],
                    expected_revision=request['expected_revision'], native_saved_book=lambda: self._live_actor_saved_book(actor_id, subscriber, book_source))
            if request['action'] == 'late_prepare':
                return phone.prepare_personal_actor_late_save(registry, handle, request['review_revision'], request['after_sha256'],
                    native_saved_book=lambda: self._live_actor_saved_book(actor_id, subscriber, book_source))
            if request['action'] == 'late_confirm':
                return phone.confirm_personal_actor_late_save(registry, handle, request['claim_token'],
                    native_saved_book=lambda: self._live_actor_saved_book(actor_id, subscriber, book_source))
            if request["action"] == "begin_completion":
                phone.begin_personal_actor_completion(registry, handle, request["claim_token"],
                    native_saved_book=lambda: self._live_actor_saved_book(actor_id, subscriber, book_source),
                    native_completion_authority=lambda: phone.current_actor_completion_authority(peer_id, fingerprint,
                        lambda: self.gui_actor_book_source(subscriber, book_source)), defer_native_book=True)
            # Authority is claimed in the native methods, not by this caller
            # holding the phone guard across actual channel I/O.
            return phone.advance_personal_actor_completion(registry, handle)
        finally:
            with phone.lock:
                probe = self._phone_actor_book_probes.get(actor_id)
                if probe is not None and probe[3] is token:
                    self._phone_actor_book_probes.pop(actor_id, None)

    def _retire_inactive_phone_actors(self):
        phone = self.phone_backend
        if phone is None:
            return
        with phone.lock:
            self._reap_actor_projections()
            for registry in list(self._phone_actor_registries.values()):
                registry.reap()
            for actor_id, owner in list(self._phone_actor_owners.items()):
                handle = self._phone_actor_handles[actor_id]
                registry = self._phone_actor_registry(*owner)
                try:
                    status = registry.status(handle)
                except PermissionError:
                    admission = phone.personal_actor_admissions.get(actor_id)
                    if admission is not None and admission["registry"] is registry and admission["handle"] == handle:
                        phone.personal_actor_admissions.pop(actor_id, None)
                    self._phone_actor_owners.pop(actor_id, None)
                    self._phone_actor_handles.pop(actor_id, None)
                    continue
                if status["phase"] == "cancelled":
                    continue
                try:
                    registry.require_current(handle)
                except PermissionError:
                    registry.cancel(handle)
            active_owners = set(self._phone_actor_owners.values())
            for key in list(self._phone_actor_registries):
                if key not in active_owners:
                    self._phone_actor_registries.pop(key, None)

    def gui_input_ready(self):
        """A live unlocked Organizer may control input while hidden in its tray."""
        return self.gui_notification_ready()

    def gui_connected(self):
        now = time.monotonic()
        with self._event_condition:
            self._gui_subscribers = {key: value for key, value in
                self._gui_subscribers.items() if value.deadline > now}
            return bool(self._gui_subscribers)

    def gui_notification_ready(self):
        now = time.monotonic()
        with self._event_condition:
            self._gui_subscribers = {key: value for key, value in
                self._gui_subscribers.items() if value.deadline > now}
            return any(value.ready for value in self._gui_subscribers.values())

    def publish_event(self, event, payload):
        if not isinstance(event, str) or not event or len(event) > 80:
            return False
        value = {"event": event, "payload": _json_safe(payload)}
        raw = json.dumps(value, ensure_ascii=False, allow_nan=False).encode("utf-8")
        if len(raw) > 24 * 1024:
            return False
        with self._event_condition:
            self._event_sequence += 1
            value["sequence"] = self._event_sequence
            self._events.append(value)
            self._event_condition.notify_all()
        return True

    def _poll_events(self, after, timeout):
        deadline = time.monotonic() + timeout
        with self._event_condition:
            while self._event_sequence <= after and not self.stopped.is_set():
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    break
                self._event_condition.wait(remaining)
            events = []
            size = 0
            for item in self._events:
                if item["sequence"] <= after:
                    continue
                item_size = len(json.dumps(item, ensure_ascii=False,
                    separators=(",", ":")).encode("utf-8"))
                if events and size + item_size > 48 * 1024:
                    break
                events.append(dict(item))
                size += item_size
            cursor = events[-1]["sequence"] if events else self._event_sequence
            return {"cursor": cursor, "events": events}

    def start(self):
        if self._lease is not None:
            return self
        os.makedirs(os.path.dirname(self.path), mode=0o700, exist_ok=True)
        os.chmod(os.path.dirname(self.path), 0o700)
        self._lease = FileLease(self.path + ".lock")
        try:
            return self._start_owned()
        except BaseException:
            self._lease.close()
            self._lease = None
            raise

    def _start_owned(self):
        if os.path.lexists(self.path):
            details = os.lstat(self.path)
            if not stat.S_ISSOCK(details.st_mode):
                raise IPCError("background IPC path is not a socket")
            probe = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            probe.settimeout(0.3)
            try:
                probe.connect(self.path)
            except OSError as error:
                if error.errno not in (errno.ECONNREFUSED, errno.ENOENT):
                    raise AlreadyRunning("background socket may still be live") from error
                try:
                    current = os.lstat(self.path)
                    if (current.st_dev, current.st_ino) != (details.st_dev, details.st_ino):
                        raise IPCError("background socket inode changed")
                    os.unlink(self.path)
                except FileNotFoundError:
                    pass
            else:
                raise AlreadyRunning("background service is already running")
            finally:
                probe.close()
        listener = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        try:
            listener.bind(self.path)
            os.chmod(self.path, 0o600)
            listener.listen(8)
            listener.settimeout(0.5)
        except Exception:
            listener.close()
            raise
        self.listener = listener
        details = os.lstat(self.path)
        self._socket_identity = (details.st_dev, details.st_ino)
        self.stopped.clear()
        self.thread = threading.Thread(target=self._serve, daemon=True,
                                       name="magnolie-background-ipc")
        self.thread.start()
        return self

    def _serve(self):
        while not self.stopped.is_set():
            try:
                connection, _address = self.listener.accept()
            except socket.timeout:
                with self._event_condition:
                    now = time.monotonic()
                    for subscriber in list(self._gui_actor_books):
                        self._live_gui_book(subscriber, now)
                if self._phone_actor_projections:
                    with self.phone_backend.lock:
                        self._reap_actor_projections()
                continue
            except OSError:
                break
            connection.settimeout(IPC_READ_TIMEOUT)
            if not self._handlers.acquire(blocking=False):
                connection.close()
                continue
            threading.Thread(target=self._handle, args=(connection,), daemon=True).start()

    def _handle(self, connection):
        try:
            with connection:
                from magnolie_connection_book_file import CONNECTION_WRITE_PREFIX
                from magnolie_phone_screen_local import DAEMON_REQUEST_PREFIX
                try:
                    prefix = connection.recv(1, socket.MSG_PEEK)
                except OSError as error:
                    try:
                        _write_message(connection, {"ok": False, "error": _safe_text(error, 300) or type(error).__name__})
                    except OSError:
                        pass
                    return
                if prefix == DAEMON_REQUEST_PREFIX:
                    self._admit_screen_setup(connection)
                elif prefix == CONNECTION_WRITE_PREFIX:
                    self._handle_connection_write(connection)
                elif prefix:
                    self._handle_request(connection)
        finally:
            self._handlers.release()

    def _handle_connection_write(self, connection):
        import sqlite3
        from magnolie_connection_book_file import receive_connection_documents
        from magnolie_phone_screen_local import local_peer

        if not self._connection_write.acquire(blocking=False):
            return
        try:
            try:
                pid, uid = local_peer(connection)
                if uid != self._owner_uid:
                    raise PermissionError("The native writer has a different user.")
                with receive_connection_documents(connection) as documents:
                    request = _read_message(connection)
                    action = request.pop("action", "replace")
                    if (action not in ("replace", "reply", "initial") or set(request) != {"subscriber", "book_source", "witness", "claim"} or
                            not isinstance(request["subscriber"], str) or re.fullmatch(r"[0-9a-f]{32}", request["subscriber"]) is None or
                            any(not isinstance(request[key], str) or re.fullmatch(r"[0-9a-f]{64}", request[key]) is None
                                for key in ("book_source", "witness"))):
                        raise PermissionError("Invalid native connection write request.")
                    result = self._commit_connection_write(connection, pid, documents, action=action, **request)
                response = {"ok": True, "result": result}
            except (OSError, ValueError, RuntimeError, sqlite3.Error):
                response = {"ok": False, "error": "The native connection save was rejected."}
            try:
                _write_message(connection, response)
            except OSError:
                pass  # A lost reply cannot be converted to a pre-write rejection.
        finally:
            self._connection_write.release()

    def _commit_connection_write(self, connection, pid, documents, subscriber, book_source, witness, claim, action):
        import sqlite3
        from magnolie_connection_book_file import (
            PrimaryBookReplacedError, read_connection_documents, require_connection_key_envelope,
            write_connection_primary)
        from magnolie_native_book_json import parse_book
        from magnolie_telefon import PhoneService

        phone = self.phone_backend
        if not isinstance(phone, PhoneService):
            raise PermissionError("The native connection reader is unavailable.")
        poll = select.poll()
        poll.register(connection.fileno(), select.POLLHUP | select.POLLERR | getattr(select, "POLLRDHUP", 0))
        written = None

        def require_gui_current():
            current = self._connection_book_lease(subscriber, book_source, pid)
            if (current is not original or self.phone_backend is not phone or poll.poll(0) or
                    self._current_connection_book_owners(phone) != [(subscriber, original)]):
                raise PermissionError("The native connection writer has retired.")

        with phone.lock:
            with self._event_condition:
                original = self._connection_book_lease(subscriber, book_source, pid)
                before = original.connection_book
                if before is None or before.sequence >= 2**63 - 1 or not secrets.compare_digest(before.token, witness):
                    raise PermissionError("The native connection book witness changed.")
                require_gui_current()
            if action != "replace":
                text, projected = read_connection_documents(documents, count=2)
                with self._event_condition:
                    require_gui_current()
                    self._stage_daemon_connection_projection(phone, book_source, before, claim, text, projected, action)
                return {"queued": True}
            old_text, candidate_text, stored = read_connection_documents(documents)
            if hashlib.sha256(old_text.encode("utf-8")).hexdigest() != before.sha256:
                raise PermissionError("The previous GUI book does not match the durable book.")
            previous, candidate = parse_book(old_text), parse_book(candidate_text)
            if previous.get("syncEpoch") != candidate.get("syncEpoch"):
                raise PermissionError("The native connection restore epoch changed.")
            if before.primary_sha256 == before.sha256:
                if stored != candidate_text:
                    raise PermissionError("The connection save changed the primary storage format.")
            else:
                envelope = json.loads(stored)
                if (not isinstance(envelope, dict) or envelope.get("magnolie") != "magnolie-verschluesselt" or
                        envelope.get("fassung") != 2 or envelope.get("verfahren") != "AES-256-GCM+DEK/PBKDF2-SHA256" or
                        any(not isinstance(envelope.get(key), str) or not envelope[key]
                            for key in ("dekKennung", "dekDaten", "dekNonce", "salz", "datenNonce", "daten"))):
                    raise PermissionError("The connection save did not preserve encrypted primary storage.")
                require_connection_key_envelope(data_directory(), before.primary_identity, envelope)
            job = phone.prepare_connection_batch_save(claim, candidate_text, book_source)
            if job.content_frame is None:
                raise PermissionError("A scoped book cannot use the daemon Full/Import writer.")
            primary_sha256 = hashlib.sha256(stored.encode("utf-8")).hexdigest()

            def writer(_text, *, before_replace):
                nonlocal written
                with self._event_condition:
                    require_gui_current()

                    def commit_guard():
                        require_gui_current()
                        before_replace()

                    identity = write_connection_primary(data_directory(), stored, commit_guard,
                                                        expected_identity=before.primary_identity)
                    written = {"book_source": book_source, "sequence": before.sequence + 1, "sha256": job.candidate_hash}
                    after = _GuiConnectionBookWitness(written["sequence"], written["sha256"],
                                                      primary_sha256, identity, secrets.token_hex(32))
                    self._gui_actor_books[subscriber] = replace(original, connection_book=after)

            try:
                phone.write_connection_batch_save(job, book_source, before.sha256, previous, candidate, candidate_text, writer)
            except PrimaryBookReplacedError:
                return {"committed": None, "receipt": False}
            except (OSError, ValueError, RuntimeError, sqlite3.Error):
                if written is None:
                    raise
                return {"committed": True, "receipt": False, "saved_book": written}
            return {"committed": True, "receipt": True, "saved_book": written}

    @staticmethod
    def _stage_daemon_connection_projection(phone, book_source, before, claim, text, projected, action):
        from magnolie_native_book_json import book_hash, parse_book
        from magnolie_personal_actor_store import NativeProducerBookSnapshot

        if (not isinstance(claim, dict) or set(claim) != {"peer", "messageId", "token", "before"} or
                claim["before"] != before.sha256 or hashlib.sha256(text.encode("utf-8")).hexdigest() != before.sha256):
            raise PermissionError("The native connection projection does not match its saved book.")
        projection = parse_book(projected)
        fields = {"batches", "sources"}
        if action == "reply":
            fields |= {"conflicts", "oversized"}
        if set(projection) != fields:
            raise ValueError("Invalid native connection projection.")
        snapshot = NativeProducerBookSnapshot(book_source, before.sequence, before.sha256, book_hash(parse_book(text)), text)
        queue_projection = (phone.queue_gui_connection_content_reply if action == "reply" else
                            phone.queue_gui_connection_content_initial)
        queue_projection(claim["peer"], claim["messageId"], claim["token"], before.sha256,
                         native_snapshot=snapshot, **projection)

    def _admit_screen_setup(self, connection):
        if (not self._native_screen_supported() or self.lifecycle != 'ready' or self.stopped.is_set() or
                not self._screen_setup.acquire(blocking=False)):
            return
        from magnolie_phone_screen_local import serve_daemon_screen
        phone = self.phone_backend

        def current():
            if (self.lifecycle != 'ready' or self.stopped.is_set() or self.phone_backend is not phone or
                    not self._native_screen_view_checked):
                raise PermissionError('screen_original_daemon_retired')

        def serve(original):
            try:
                owner = serve_daemon_screen(original, phone, expected_uid=self._owner_uid, require_daemon=current)
                with self._screen_lock:
                    self._screen_owner = owner
                # The viewer now owns this socket and closes it on drain.
            except (OSError, EOFError, ValueError, RuntimeError):
                original.close()
            finally:
                self._screen_setup.release()

        original = None
        try:
            original = connection.dup()
            worker = threading.Thread(target=serve, args=(original,), daemon=True, name='magnolie-screen-native-setup')
            with self._screen_lock:
                current()
                if self._screen_owner is not None and not self._screen_owner.is_drained():
                    raise PermissionError('screen_original_daemon_view_busy')
                self._screen_worker = worker, original
                worker.start()
        except (OSError, RuntimeError):
            if original is not None:
                original.close()
            self._screen_setup.release()

    def _stop_screen_view(self):
        with self._screen_lock:
            worker = self._screen_worker
        deadline = time.monotonic() + 3
        if worker is not None and worker[0].is_alive():
            # Wake the original setup read, never the general IPC or phone socket.
            try:
                worker[1].shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            if worker[0] is not threading.current_thread():
                worker[0].join(max(0, deadline - time.monotonic()))
        with self._screen_lock:
            owner = self._screen_owner
        if owner is not None:
            owner.stop()
            while not owner.is_drained() and time.monotonic() < deadline:
                time.sleep(.01)
        return (worker is None or not worker[0].is_alive()) and (owner is None or owner.is_drained())

    def _handle_request(self, connection):
            try:
                # The private runtime directory, mode 0600 socket and SO_PEERCRED
                # deliberately define the current same-UID authorization boundary.
                uid = pid = None
                if hasattr(socket, "SO_PEERCRED"):
                    credentials = connection.getsockopt(
                        socket.SOL_SOCKET, socket.SO_PEERCRED, struct.calcsize("3i"))
                    pid, uid, _gid = struct.unpack("3i", credentials)
                    if uid != self._owner_uid:
                        raise IPCError("IPC peer has a different user")
                request = _read_message(connection, MAX_IPC_MESSAGE, dynamic_request=True)
                if set(request) != {"op", "args"} or not isinstance(request["op"], str):
                    raise IPCError("invalid IPC request")
                operation, arguments = request["op"], request["args"]
                _request_shape(operation, arguments)
                if operation == "ping":
                    result = {"running": True, "lifecycle": self.lifecycle, "phone_setup": True}
                elif operation.startswith("phone_setup_"):
                    if uid is None or pid is None or self.lifecycle != "ready":
                        raise IPCError("Phone setup is unavailable in this background service. Restart the background service and try again.")
                    if operation in ("phone_setup_status", "phone_setup_list"):
                        result = self.setup_sessions.operation((uid, pid), operation, arguments)
                    else:
                        with self._mutation_lock:
                            result = (self.setup_sessions.begin((uid, pid)) if operation == "phone_setup_begin" else
                                      self.setup_sessions.operation((uid, pid), operation, arguments))
                            if operation == "phone_setup_cancel":
                                result["released"] = self.setup_sessions.wait_closed()
                elif operation == "get_settings":
                    result = settings_status(self.settings_getter())
                    if isinstance(self.status_extra, dict):
                        result.update(self.status_extra)
                    result.update(lifecycle=self.lifecycle,
                                  settings_revision=self.settings_revision,
                                  gui_connected=self.gui_connected(),
                                  gui_notification_ready=self.gui_notification_ready(),
                                  gui_personal_ready=self.gui_personal_ready())
                elif operation == "set_settings":
                    with self._mutation_lock:
                        result = self.settings_setter(arguments["settings"])
                        self.settings_revision += 1
                        result.update(lifecycle=self.lifecycle,
                                      settings_revision=self.settings_revision)
                        if not result["enabled"] and self.shutdown_callback:
                            self.shutdown_callback()
                elif operation == "event_cursor":
                    with self._event_condition:
                        oldest = (self._events[0]["sequence"] if self._events
                                  else self._event_sequence + 1)
                        result = {"cursor": self._event_sequence, "oldest": oldest}
                elif operation == "poll_events":
                    subscriber = arguments.get("subscriber")
                    if subscriber:
                        with self._event_condition:
                            previous = self._gui_lease_for_peer(subscriber, pid)
                            now = time.monotonic()
                            if previous is None or previous.deadline <= now:
                                self._drop_gui_book(subscriber)
                            self._gui_subscribers[subscriber] = (
                                _GuiSubscriberLease(pid, now + 35, previous.visible, previous.ready)
                                if previous else _GuiSubscriberLease(pid, now + 35))
                    result = self._poll_events(arguments["after"],
                                                float(arguments.get("timeout", 20)))
                    if arguments.get("book_witness") is True:
                        result["connection_book_required"] = self._connection_book_required(subscriber, pid)
                elif operation == "gui_subscribe":
                    subscriber = arguments["subscriber"]
                    with self._event_condition:
                        self._gui_lease_for_peer(subscriber, pid)
                        self._drop_gui_book(subscriber)
                        self._gui_subscribers[subscriber] = _GuiSubscriberLease(pid, time.monotonic() + 35)
                        result = {"subscribed": True, "cursor": self._event_sequence}
                elif operation == "gui_visibility":
                    was_personal_ready = self.gui_personal_ready()
                    subscriber = arguments["subscriber"]
                    with self._event_condition:
                        previous = self._gui_lease_for_peer(subscriber, pid)
                        if previous is None:
                            raise IPCError("GUI subscriber is not registered")
                        now = time.monotonic()
                        if not arguments["visible"] or previous.deadline <= now:
                            self._drop_gui_book(subscriber)
                        self._gui_subscribers[subscriber] = _GuiSubscriberLease(
                            pid, now + 35, arguments["visible"], previous.ready)
                    result = {"visible": arguments["visible"]}
                    if not was_personal_ready and self.gui_personal_ready():
                        resume = getattr(self.phone_backend, "resume_common_preferences", None)
                        if callable(resume): resume()
                elif operation == "gui_readiness":
                    was_personal_ready = self.gui_personal_ready()
                    subscriber = arguments["subscriber"]
                    with self._event_condition:
                        previous = self._gui_lease_for_peer(subscriber, pid)
                        if previous is None:
                            raise IPCError("GUI subscriber is not registered")
                        now = time.monotonic()
                        if not arguments["ready"] or previous.deadline <= now:
                            self._drop_gui_book(subscriber)
                        self._gui_subscribers[subscriber] = _GuiSubscriberLease(
                            pid, now + 35, previous.visible, arguments["ready"])
                    result = {"ready": arguments["ready"]}
                    if not was_personal_ready and self.gui_personal_ready():
                        resume = getattr(self.phone_backend, "resume_common_preferences", None)
                        if callable(resume): resume()
                elif operation == "gui_actor_book_source":
                    from magnolie_phone_screen_local import open_unix_peer_pidfd, unix_peer_pidfd_is_live

                    subscriber = arguments["subscriber"]
                    with self._event_condition:
                        now = time.monotonic()
                        for key in list(self._gui_actor_books):
                            self._live_gui_book(key, now)
                        lease = self._gui_lease_for_peer(subscriber, pid)
                        if self.stopped.is_set() or not lease or lease.deadline <= now:
                            raise IPCError("Native GUI owner lease is unavailable")
                        source = arguments.get("source")
                        previous = self._gui_actor_books.get(subscriber)
                        if source is None:
                            changed = self._drop_gui_book(subscriber)
                        elif previous is None or previous.source != source:
                            if previous is None and len(self._gui_actor_books) >= 128:
                                raise IPCError("Native GUI owner capacity exceeded")
                            generation = os.urandom(32).hex()
                            try:
                                pidfd = open_unix_peer_pidfd(connection)
                            except OSError as error:
                                if error.errno not in (None, errno.ENOPROTOOPT, errno.EOPNOTSUPP):
                                    raise
                                # Keep existing IPC behavior on older kernels.
                                pidfd = None
                            if pidfd is not None and not unix_peer_pidfd_is_live(pidfd):
                                os.close(pidfd)
                                raise IPCError("Native GUI process has ended")
                            self._drop_gui_book(subscriber)
                            self._gui_actor_books[subscriber] = _GuiBookLease(source, generation, pidfd)
                            changed = True
                        else:
                            changed = False
                    if changed:
                        self._retire_inactive_phone_actors()
                    result = {"registered": source is not None}
                elif operation == "gui_connection_book_witness":
                    result = self._bind_connection_book(**arguments, pid=pid)
                elif operation == "gui_unsubscribe":
                    subscriber = arguments["subscriber"]
                    with self._event_condition:
                        self._gui_lease_for_peer(subscriber, pid)
                        self._gui_subscribers.pop(subscriber, None)
                        self._drop_gui_book(subscriber)
                    self._retire_inactive_phone_actors()
                    result = {"subscribed": False}
                elif operation == "set_digitizer_target":
                    subscriber = arguments['subscriber']
                    def permitted(subscriber=subscriber):
                        with self._event_condition:
                            lease = self._gui_subscribers.get(subscriber)
                            return (lease is not None and lease.pid == pid and
                                lease.deadline > time.monotonic() and lease.visible and lease.ready)
                    if arguments['enabled'] and not permitted():
                        raise IPCError('digitizer requires a visible ready GUI')
                    if self.backend is None or not hasattr(self.backend, 'set_digitizer_target'):
                        raise IPCError('digitizer unavailable')
                    result = self.backend.set_digitizer_target(arguments['device_id'], arguments['token'],
                                                               arguments['enabled'], permitted=permitted)
                elif operation.startswith("phone_"):
                    if operation.startswith("phone_actor_"):
                        with self._event_condition:
                            lease = self._gui_lease_for_peer(arguments["subscriber"], pid)
                            if lease is None or lease.deadline <= time.monotonic():
                                raise IPCError("Native GUI owner lease is unavailable")
                    if operation in ("phone_open_pairing", "phone_cancel_pairing", "phone_confirm_pairing", "phone_remove", "phone_set_enabled", "phone_set_bluetooth") or (
                            operation == "phone_mcp_action" and arguments["request"].get("action") not in ("device_status_query", "device_status_cancel", "media_status_read", "call_context_read", *TIME_CONTROL_ACTIONS, *CALL_ACTOR_ACTIONS)):
                        with self._mutation_lock:
                            result = self._phone_operation(operation, arguments)
                    else:
                        result = self._phone_operation(operation, arguments, peer_pid=pid)
                else:
                    if operation == "configure_receive":
                        arguments = dict(arguments, file_mode="confirm")
                    if self.backend is None:
                        if operation == 'tray_connection_state':
                            result = {'connected': False, 'count': 0}
                        elif operation != "status":
                            raise IPCError(_("KDE Connect is unavailable; other background services remain active."))
                        else:
                            result = {"available": False, "listening": False,
                                      "reason": "transport_unavailable"}
                    elif operation in ("begin_pairing", "complete_pairing", "confirm_pairing", "mcp_action"):
                        with self._mutation_lock:
                            if self.setup_sessions.connecting_transport == "kdeconnect":
                                raise IPCError("Another phone setup session is active.")
                            result = getattr(self.backend, operation)(**arguments)
                    else:
                        result = getattr(self.backend, operation)(**arguments)
                    if self.operation_callback is not None:
                        self.operation_callback(operation, result)
                    if operation == "status" and isinstance(result, dict) and \
                            isinstance(self.status_extra, dict):
                        background = dict(self.status_extra)
                        background.update(lifecycle=self.lifecycle,
                                          settings_revision=self.settings_revision)
                        result = dict(result, background=background)
                maximum = (MAX_PHONE_MESSAGE if operation.startswith("phone_") else
                    MAX_CONTACT_MESSAGE if operation in ("contact_uids", "contact_vcards") else MAX_IPC_MESSAGE)
                _write_message(connection, {"ok": True, "result": _json_safe(result)}, maximum)
            except Exception as error:
                try:
                    _write_message(connection, {"ok": False,
                        "error": _safe_text(error, 300) or type(error).__name__})
                except Exception:
                    pass

    def _phone_operation(self, operation, arguments, *, peer_pid=None):
        if operation == "phone_call_event_current":
            return bool(self.phone_backend and self.phone_backend.call_event_current(**arguments))
        if operation == "phone_call_alert":
            return bool(self.phone_alert_handler and self.phone_alert_handler(
                arguments.get("token"), arguments.get("state")))
        if (operation in ("phone_call_action", "phone_call_action_tokens") and not self.gui_notification_ready()
                and not normalize_settings(self.settings_getter())["permissions"]["phone_call_notifications"]):
            raise IPCError("call notifications are not permitted")
        if (operation in ("phone_open_pairing", "phone_cancel_pairing", "phone_confirm_pairing", "phone_remove", "phone_set_enabled", "phone_set_bluetooth") or
                operation == "phone_mcp_action" and arguments["request"].get("action") not in ("device_status_cancel", "time_control_cancel", "media_status_read", "call_context_read", "call_actor_status", "call_actor_cancel")) and \
                self.setup_sessions.connecting_transport in ("wifi", "bluetooth"):
            raise IPCError("Another phone setup session is active.")
        if operation == "phone_take_event":
            if self.phone_event_getter is None:
                raise IPCError("phone event is unavailable")
            return self.phone_event_getter(arguments["ticket"])
        phone = self.phone_backend
        if operation == 'phone_tray_sync_activity':
            return phone.tray_sync_activity() if phone is not None else {'synchronizing': False}
        if phone is None:
            raise IPCError("phone service is not owned by the background service")
        if operation == "phone_connection_content_offer":
            return self._take_connection_content_offer(phone, **arguments, peer_pid=peer_pid)
        if operation == 'phone_report' and getattr(phone, 'native_screen_included', False) and self._native_screen_supported():
            # Discovery metadata only; neither a probe, approval nor a secret
            # passes through the JSON control path.
            result = dict(phone.report())
            result['screen_view'] = {'peers': [p['device_id'] for p in result.get('peers', ())
                                             if phone.native_screen_available(p['device_id'])]}
            return result
        if operation == "phone_actor_source":
            return phone.current_actor_source(arguments["peer_id"], arguments["fingerprint"],
                lambda: self.gui_actor_book_source(arguments["subscriber"], arguments["book_source"], peer_pid=peer_pid))
        if operation == "phone_actor_scope":
            return phone.read_personal_actor_scope(arguments["peer_id"], arguments["fingerprint"], arguments["expected_source"],
                arguments["offset"], arguments["limit"],
                native_book_source=lambda: self.gui_actor_book_source(arguments["subscriber"], arguments["book_source"], peer_pid=peer_pid))
        if operation == 'phone_actor_producer':
            return self._phone_actor_producer_operation(arguments)
        if operation == 'phone_actor_observer':
            return self._phone_actor_producer_operation(arguments, observation=True)
        if operation == 'phone_actor_historical_review':
            return self._phone_actor_producer_operation(arguments, historical_review=True)
        if operation == 'phone_actor_historical_prepare':
            return self._phone_actor_historical_prepare_operation(arguments)
        if operation == "phone_actor_reply":
            from magnolie_personal_actor_store import ActorHandle
            with phone.lock:
                if self._phone_actor_owners.get(arguments["actor_id"]) != (arguments["subscriber"], arguments["book_source"]):
                    raise IPCError("Native actor owner is unavailable")
                registry = self._phone_actor_registry(arguments["subscriber"], arguments["book_source"])
                return phone.queue_personal_actor_reply(registry, ActorHandle(arguments["actor_id"], arguments["owner_token"]),
                    arguments["claim_token"], arguments["batches"], arguments["sources"], arguments["native_saved_book"], arguments["book_source"])
        if operation in ("phone_actor_start", "phone_actor_cancel"):
            from magnolie_personal_actor_store import ActorHandle
            with phone.lock:
                if self._phone_actor_owners.get(arguments["actor_id"]) != (arguments["subscriber"], arguments["book_source"]):
                    raise IPCError("Native actor owner is unavailable")
                registry = self._phone_actor_registry(arguments["subscriber"], arguments["book_source"])
                handle = ActorHandle(arguments["actor_id"], arguments["owner_token"])
            # The service claims authority before I/O, without this caller holding its guard.
            if operation == "phone_actor_start": return phone.start_personal_actor(registry, handle)
            return phone.cancel_personal_actor(registry, handle)
        if operation == "phone_actor_registry":
            from magnolie_personal_actor_store import ActorHandle
            request = arguments["request"]
            if request["action"] in ("begin_completion", "advance_completion", "late_review", "late_prepare", "late_confirm"):
                return self._phone_actor_completion_operation(arguments)
            with phone.lock:
                if request["action"] == "create":
                    source = phone.current_actor_source(request["peer_id"], request["fingerprint"],
                        lambda: self.gui_actor_book_source(arguments["subscriber"], arguments["book_source"], peer_pid=peer_pid))
                    if source is None or request.get("expected_source", source) != source:
                        raise IPCError("Native actor source changed")
                    self._retire_inactive_phone_actors()
                    registry = self._phone_actor_registry(arguments["subscriber"], arguments["book_source"])
                    handle = registry.create(request["peer_id"], request["fingerprint"], source)
                    self._phone_actor_owners[handle.actor_id] = (arguments["subscriber"], arguments["book_source"])
                    self._phone_actor_handles[handle.actor_id] = handle
                    return {"actor_id": handle.actor_id, "owner_token": handle.owner_token}
                if self._phone_actor_owners.get(request["actor_id"]) != (arguments["subscriber"], arguments["book_source"]):
                    raise IPCError("Native actor owner is unavailable")
                registry = self._phone_actor_registry(arguments["subscriber"], arguments["book_source"])
                handle = ActorHandle(request["actor_id"], request["owner_token"])
                if request["action"] == "status": return phone.personal_actor_status(registry, handle)
                if request["action"] == "read": return registry.read(handle, request["message_id"])
                if request["action"] == "staging": return phone.read_personal_actor_staging(registry, handle,
                    offset=request["offset"], limit=request["limit"], expected_revision=request["expected_revision"],
                    attachment_sha256=request.get("attachment_sha256", ""))
                if request["action"] == "prepare_commit": return phone.prepare_personal_actor_commit(registry, handle,
                    request["view_revision"], request["after_sha256"], request["native_saved_book"], arguments["book_source"], request.get("deletion_plan"))
                if request["action"] == "commit": return phone.commit_personal_actor(registry, handle,
                    request["claim_token"], request["native_saved_book"], arguments["book_source"])
                return registry.cancel(handle)
        if operation == "phone_request_status":
            return phone.request_status(arguments["peer_id"], request_id=arguments.get("request_id"))
        if operation == "phone_read_own_profile":
            return phone.read_own_profile(arguments["peer_id"])
        if operation == "phone_read_developer_diagnostics":
            return phone.read_developer_diagnostics(arguments["peer_id"])
        if operation == "phone_webcam_status":
            return phone.webcam_status()
        if operation == "phone_webcam_action":
            return phone.webcam_action(arguments["request"])
        if operation == "phone_mcp_device_status_result":
            return phone.mcp_device_status_result(arguments["request_id"])
        if operation == "phone_read_contacts":
            return phone.read_contacts(arguments["peer_id"], arguments.get("uids"))
        if operation == "phone_contact_source_current":
            return phone.contact_source_current(arguments["peer_id"], arguments["fingerprint"])
        if operation == "phone_set_call_audio":
            return phone.set_call_audio(arguments["peer_id"], arguments["prefer_pc"], arguments.get("address"), arguments.get("echo_cancel"))
        calls = {
            "phone_report": ("report", ()),
            "phone_tray_report": ("tray_report", ()),
            "phone_photo_sync_action": ("photo_sync_action", ("peer_id", "fingerprint", "request")),
            "phone_photo_sync_destination_choice": ("photo_sync_destination_choice", ("peer_id", "fingerprint", "destination_action", "media_type", "selection", "path", "witness", "book_version", "book_witness")),
            "phone_photo_sync_backup_locations": ("photo_sync_backup_locations", ("peer_id", "fingerprint", "media_type", "backup_action", "version", "book_version", "path")),
            "phone_photo_sync_sending_consent": ("photo_sync_sending_consent", ("peer_id", "fingerprint", "consent_action", "photos", "videos", "selection", "version")),
            "phone_photo_sync_collection_choice": ("photo_sync_collection_choice", ("peer_id", "fingerprint", "collection_action", "media_type", "selection", "path", "witness", "version")),
            "phone_contact_groups": ("contact_groups", ("peer_id", "fingerprint", "request")),
            "phone_contact_values": ("contact_values", ("peer_id", "fingerprint", "request")),
            "phone_contact_group_title": ("contact_group_title", ("peer_id", "fingerprint", "request")),
            "phone_read_time_zone": ("read_own_time_zone", ()),
            "phone_mcp_status": ("mcp_status", ()),
            "phone_mcp_action": ("mcp_action", ("request",)),
            "phone_set_enabled": ("set_enabled", ("enabled",)),
            "phone_open_pairing": ("open_pairing", ()),
            "phone_resume_connection": ("resume_connection", ()),
            "phone_cancel_pairing": ("cancel_pairing", ()),
            "phone_confirm_pairing": ("confirm_pairing", ("attempt_id", "accepted")),
            "phone_remove": ("remove", ("peer_id",)),
            "phone_set_bluetooth": ("set_bluetooth", ("peer_id", "enabled", "address")),
            "phone_set_call_audio": ("set_call_audio", ("peer_id", "prefer_pc")),
            "phone_current_identifier_event": ("current_identifier_event", ("payload",)),
            "phone_set_grant": ("set_grant", ("peer_id", "name", "enabled")),
            "phone_set_personal_sync": ("set_personal_sync", ("peer_id", "own_device", "auto_wifi")),
            "phone_set_personal_sync_mode": ("set_personal_sync_mode", ("peer_id", "auto_wifi", "skip_deletions")),
            "phone_set_desktop_features": ("set_desktop_features", ("custom_tab", "tree")),
            "phone_set_note_mode": ("set_note_mode", ("peer_id", "mode")),
            "phone_initialize_common_preferences": ("initialize_common_preferences", ("peer_id", "fingerprint", "initial")),
            "phone_start_common_sync": ("start_common_sync", ("peer_id", "fingerprint", "initial")),
            "phone_change_common_preference": ("change_common_preference", ("peer_id", "fingerprint", "field", "value", "initial")),
            "phone_send_personal_sync": ("send_personal_sync", ("peer_id", "kind", "body", "trigger")),
            "phone_send_personal_sync_run": ("send_personal_sync_run",
                ("peer_id", "request", "batches", "sources", "trigger", "report")),
            "phone_commit_personal_sync": ("commit_personal_sync",
                ("peer_id", "message_id", "token", "success")),
            "phone_index_local_attachments": ("index_local_attachments",
                ("peer_id", "run_id", "reply", "aggregate_hash", "sources")),
            "phone_request_dial": ("request_dial", ("peer_id", "destination", "client_ref")),
            "phone_request_answer": ("request_answer", ("peer_id", "call_ref", "command_ref")),
            "phone_call_action_tokens": ("call_action_tokens", ("peer_id", "call_ref", "revision")),
            "phone_call_action": ("call_action", ("token",)),
            "phone_call_is_current": ("call_is_current", ("peer_id", "call_ref", "revision")),
            "phone_request_end_call": ("request_end_call",
                ("peer_id", "call_ref", "revision", "command_ref")),
            "phone_replay_personal_sync": ("replay_personal_sync", ()),
        }
        if operation not in calls:
            raise IPCError("phone operation is not allowed")
        method, names = calls[operation]
        return getattr(phone, method)(*(arguments[name] for name in names))

    def close(self):
        self.lifecycle = "stopping"
        self.setup_sessions.close()
        self.stopped.set()
        self.screen_view_drained = self._stop_screen_view()
        if self._phone_actor_projections:
            with self.phone_backend.lock:
                self._reap_actor_projections()
        with self._event_condition:
            for subscriber in list(self._gui_actor_books):
                self._drop_gui_book(subscriber)
            self._connection_offers.clear()
            self._event_condition.notify_all()
        if self.listener is not None:
            self.listener.close()
        if self.thread is not None and self.thread is not threading.current_thread():
            self.thread.join(2)
        self.setup_sessions.wait_closed()
        try:
            details = os.lstat(self.path)
            identity = (details.st_dev, details.st_ino)
            if (self._lease is not None and self._lease.pid == os.getpid()
                    and stat.S_ISSOCK(details.st_mode) and identity == getattr(
                    self, "_socket_identity", None)):
                os.unlink(self.path)
        except FileNotFoundError:
            pass
        finally:
            if self._lease is not None:
                self._lease.close()
                self._lease = None


def ipc_request(operation, arguments=None, path=None, timeout=6):
    _request_shape(operation, arguments or {})
    connection = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    connection.settimeout(timeout)
    try:
        connection.connect(path or socket_path())
        if operation.startswith("phone_setup_"):
            if not hasattr(socket, "SO_PEERCRED"):
                raise IPCError("phone setup requires peer credentials")
            _pid, uid, _gid = struct.unpack("3i", connection.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, struct.calcsize("3i")))
            if uid != os.getuid():
                raise IPCError("IPC server has a different user")
        _write_message(connection, {"op": operation, "args": arguments or {}},
            MAX_PHONE_MESSAGE if operation in LARGE_IPC_OPERATIONS else
            MAX_PHONE_ARGUMENTS if operation in ("phone_actor_observer", "phone_actor_historical_review", "phone_actor_historical_prepare") else
            MAX_TIME_CONTROL_IPC if operation == "phone_mcp_action" and (arguments or {}).get("request", {}).get("action") in TIME_CONTROL_ACTIONS else MAX_IPC_MESSAGE)
        response = _read_message(connection, MAX_PHONE_MESSAGE if operation.startswith("phone_")
                                 else MAX_CONTACT_MESSAGE if operation in ("contact_uids", "contact_vcards")
                                 else MAX_IPC_MESSAGE)
    finally:
        connection.close()
    if set(response) != {"ok", "result"} and set(response) != {"ok", "error"}:
        raise IPCError("invalid IPC response")
    if response.get("ok") is not True:
        raise IPCError(str(response.get("error") or "background operation failed"))
    return response["result"]


def daemon_status(path=None):
    path = path or socket_path()
    try:
        result = ipc_request("ping", path=path, timeout=0.3)
        if result.get("running") is True:
            return str(result.get("lifecycle") or "starting")
    except Exception:
        pass
    if os.path.lexists(path + ".lock"):
        try:
            lease = FileLease(path + ".lock")
        except (AlreadyRunning, OSError, IPCError):
            # A busy/unresponsive owner is not permission to start local transports.
            return "starting"
        else:
            lease.close()
    return "stopped"


def daemon_available(path=None):
    # Readiness is a protocol reply, not a lease-ownership probe. A status
    # probe briefly acquires the exclusive lease when no daemon is ready;
    # racing a new owner would then make its non-blocking start fail.
    try:
        result = ipc_request("ping", path=path, timeout=0.3)
        return result.get("running") is True and result.get("lifecycle") == "ready"
    except Exception:
        return False


def wait_for_daemon_release(path=None, timeout=6):
    deadline = time.monotonic() + max(0, float(timeout))
    while time.monotonic() < deadline:
        if daemon_status(path) == "stopped":
            return True
        time.sleep(0.05)
    return daemon_status(path) == "stopped"


class KDEConnectProxy:
    """The GUI-facing KDE Connect API while the daemon owns the transport."""
    def __init__(self, path=None, callback=None):
        self.path = path or socket_path()
        self.callback = callback
        self._event_stop = threading.Event()
        self._event_thread = None
        self._subscriber = os.urandom(16).hex()
        self._cursor = 0
        self._visible = None
        self._ready = None

    def start(self):
        available = daemon_available(self.path)
        if available and self.callback is not None and (
                self._event_thread is None or not self._event_thread.is_alive()):
            subscription = ipc_request("gui_subscribe",
                {"subscriber": self._subscriber}, self.path)
            self._cursor = max(0, int(subscription.get("cursor", 0)))
            self._visible = None
            self._ready = None
            self._event_stop.clear()
            self._event_thread = threading.Thread(target=self._event_loop, daemon=True,
                                                  name="magnolie-background-events")
            self._event_thread.start()
        return available

    def stop(self):
        # Transport lifetime belongs to the background service, not the GUI.
        self._event_stop.set()
        try:
            ipc_request("gui_unsubscribe", {"subscriber": self._subscriber}, self.path,
                        timeout=1)
        except Exception:
            pass
        return None

    def set_visible(self, visible):
        visible = bool(visible)
        if self._visible is visible:
            return visible
        try:
            result = ipc_request("gui_visibility", {"subscriber": self._subscriber,
                "visible": visible}, self.path, timeout=1)
            if result.get("visible") is visible:
                self._visible = visible
                return visible
            return False
        except Exception:
            return False

    def set_ready(self, ready):
        ready = bool(ready)
        if self._ready is ready:
            return ready
        try:
            result = ipc_request("gui_readiness", {"subscriber": self._subscriber,
                "ready": ready}, self.path, timeout=1)
            if result.get("ready") is ready:
                self._ready = ready
                return ready
            return False
        except Exception:
            return False

    def _event_loop(self):
        cursor = self._cursor
        while not self._event_stop.is_set():
            try:
                result = ipc_request("poll_events", {"after": cursor, "timeout": 1,
                                     "subscriber": self._subscriber},
                                     self.path, timeout=2)
                # A restarted service begins a new sequence and loses the GUI
                # readiness lease. Refresh it even when the local value did not
                # change; a cached acknowledgement belongs to the old service.
                cursor = max(0, int(result.get("cursor", cursor)))
                for operation, field, value in (
                        ("gui_visibility", "visible", self._visible),
                        ("gui_readiness", "ready", self._ready)):
                    if value is not None:
                        ipc_request(operation, {"subscriber": self._subscriber,
                            field: value}, self.path, timeout=1)
                for item in result.get("events", ()):
                    callback = self.callback
                    if callback is not None:
                        callback(item.get("event"), item.get("payload") or {})
            except Exception:
                if not daemon_available(self.path):
                    # A configured service can be absent briefly during a normal
                    # restart. Keep the GUI owner alive without starting a daemon.
                    self._event_stop.wait(0.25)

    def get_settings(self):
        return self._call("get_settings")

    def set_settings(self, settings):
        return self._call("set_settings", settings=settings)

    def _call(self, operation, **arguments):
        return ipc_request(operation, arguments, self.path)

    def mcp_status(self): return self._call("mcp_status")
    def mcp_refresh(self, expected_revision=""): return self._call("mcp_refresh", expected_revision=expected_revision)
    def mcp_action(self, request): return ipc_request("mcp_action", {"request": request}, self.path, timeout=30)

    def status(self, timeout=0.25):
        return self._call("status", timeout=timeout)

    def tray_connection_state(self):
        return ipc_request('tray_connection_state', {}, self.path, timeout=1)

    def discover(self, timeout=0.7):
        return self._call("discover", timeout=timeout)

    def send_sms(self, destination, message, device_id=None):
        arguments = {"destination": destination, "message": message}
        if device_id is not None:
            arguments["device_id"] = device_id
        return self._call("send_sms", **arguments)

    def contact_uids(self, device_id=None):
        return ipc_request("contact_uids", {"device_id": device_id}, self.path, timeout=8)

    def media_status(self, device_id):
        return self._call('media_status', device_id=device_id)

    def media_devices(self):
        return self._call('media_devices')

    def input_status(self):
        return self._call('input_status')

    def local_media_settings(self):
        return self._call('local_media_settings')

    def filesystem_status(self):
        return self._call('filesystem_status')

    def open_filesystem(self, device_id, token):
        return ipc_request('open_filesystem', {'device_id': device_id, 'token': token}, self.path, timeout=30)

    def configure_media_player(self, application, slot='music'):
        return self._call('configure_media_player', application=application, slot=slot)

    def local_media_tracks(self, slot, track=None, token=None):
        return self._call('local_media_tracks', slot=slot, track=track, token=token)

    def open_media_file(self, slot, path, application):
        return self._call('open_media_file', slot=slot, path=path, application=application)

    def configure_input(self, enabled=None, device_id=None, permitted=None):
        return self._call('configure_input', enabled=enabled, device_id=device_id or '')

    def input_send(self, device_id, token, body):
        return self._call('input_send', device_id=device_id, token=token, body=body)

    def media_command(self, device_id, token, player, action, value=None):
        return self._call('media_command', device_id=device_id, token=token,
                          player=player, action=action, value=value)

    def contact_vcards(self, uids, device_id=None):
        return ipc_request("contact_vcards", {"uids": uids, "device_id": device_id}, self.path, timeout=8)

    def set_digitizer_target(self, device_id, token, enabled, permitted=None):
        return self._call('set_digitizer_target', device_id=device_id, token=token,
                          enabled=enabled, subscriber=self._subscriber)

    def begin_pairing(self, device_id=None, replace_stored=False):
        return self._call("begin_pairing", device_id=device_id,
                          replace_stored=replace_stored)

    def complete_pairing(self, device_id):
        return self._call("complete_pairing", device_id=device_id)

    def confirm_pairing(self, code_matches):
        return self._call("confirm_pairing", code_matches=code_matches)

    def configure_receive(self, **arguments):
        return self._call("configure_receive", **arguments)

    def accept_receive(self, receive_id, directory=""):
        return self._call("accept_receive", receive_id=receive_id, directory=directory)

    def reject_receive(self, receive_id):
        return self._call("reject_receive", receive_id=receive_id)


@dataclass(frozen=True)
class NativePhoneActorHandle:
    actor_id: str
    owner_token: str = field(repr=False)
    book_source: str = field(repr=False)


@dataclass(frozen=True)
class NativeDaemonConnectionBatchSave:
    phone: object = field(repr=False)
    saved_book: dict = field(repr=False)
    claim: dict = field(repr=False)


class PhoneServiceProxy:
    """Explicit GUI API for the daemon-owned Magnolie Notes listener."""
    def __init__(self, path=None, callback=None):
        self.path = path or socket_path()
        self.callback = callback or (lambda _event, _payload: None)
        self._event_stop = threading.Event()
        self._event_thread = None
        self._subscriber = os.urandom(16).hex()
        self._cursor = 0
        self._visible = None
        self._ready = None
        self._state_lock = threading.RLock()
        self.native_actor_book_source = None
        self.native_actor_saved_book = None
        self.native_connection_primary = None
        self._connection_book_pidfd = None
        self._connection_book_worker = False
        self._connection_book_retry = 0
        self.native_actor_producer_book = None
        self.native_actor_producer_guard = None
        self._actor_book_source_active = False

    def _call(self, operation, **arguments):
        setup = operation == "webcam_action" and type(arguments.get("request")) is dict and arguments["request"].get("action") == "prepare"
        installation = operation == "webcam_action" and type(arguments.get("request")) is dict and arguments["request"].get("action") == "install_driver"
        return ipc_request("phone_" + operation, arguments, self.path, timeout=780 if installation else 150 if setup else 30)

    def start(self):
        if not daemon_available(self.path):
            return False
        if self._event_thread is None or not self._event_thread.is_alive():
            subscription = ipc_request("gui_subscribe",
                {"subscriber": self._subscriber}, self.path)
            self._cursor = max(0, int(subscription.get("cursor", 0)))
            self._visible = None
            self._event_stop.clear()
            self._event_thread = threading.Thread(target=self._event_loop, daemon=True,
                                                  name="magnolie-phone-events")
            self._event_thread.start()
            self._call("replay_personal_sync")
        return bool(self.report().get("listening"))

    def stop(self):
        self._event_stop.set()
        try:
            ipc_request("gui_unsubscribe", {"subscriber": self._subscriber}, self.path,
                        timeout=1)
        except Exception:
            pass

    def set_visible(self, visible):
        with self._state_lock:
            return self._set_visible(visible)

    def _set_visible(self, visible):
        visible = bool(visible)
        if self._visible is visible:
            return visible
        try:
            result = ipc_request("gui_visibility", {"subscriber": self._subscriber,
                "visible": visible}, self.path, timeout=1)
            if result.get("visible") is visible:
                self._visible = visible
                return visible
            return False
        except Exception:
            return False

    def _event_loop(self):
        cursor = self._cursor
        while not self._event_stop.is_set():
            try:
                arguments = {"after": cursor, "timeout": 1, "subscriber": self._subscriber}
                if self._connection_book_poll_enabled():
                    arguments["book_witness"] = True
                try:
                    result = ipc_request("poll_events", arguments, self.path, timeout=2)
                except IPCError:
                    if not arguments.pop("book_witness", False):
                        raise
                    result = ipc_request("poll_events", arguments, self.path, timeout=2)
                if self._event_stop.is_set():
                    return
                cursor = max(0, int(result.get("cursor", cursor)))
                # Notes-only GUIs own the same readiness lease as KDE GUIs.
                # Reapply it after a daemon restart, without enabling new grants.
                with self._state_lock:
                    for operation, field, value in (("gui_visibility", "visible", self._visible), ("gui_readiness", "ready", self._ready)):
                        if value is not None:
                            ipc_request(operation, {"subscriber": self._subscriber, field: value}, self.path, timeout=1)
                    if self._actor_book_source_active:
                        try:
                            self._publish_actor_book_source()
                        except (IPCError, OSError, ValueError, TypeError):
                            pass  # An older daemon must not suppress ordinary phone events.
                if result.get("connection_book_required") is True:
                    self._schedule_connection_book_witness()
                for item in result.get("events", ()):
                    if item.get("event") == "connection_content_offer":
                        try:
                            self._dispatch_connection_content_offer(item["payload"]["ticket"])
                        except (IPCError, OSError, KeyError, TypeError):
                            pass
                        continue
                    if item.get("event") != "phone_event":
                        continue
                    payload = item.get("payload") or {}
                    ticket = payload.get("ticket")
                    delivered = self._call("take_event", ticket=ticket) if ticket else None
                    if isinstance(delivered, dict):
                        self.callback(delivered.get("event"), delivered.get("payload") or {})
            except Exception:
                if not daemon_available(self.path):
                    # Preserve the native GUI lease across a service restart;
                    # shutdown still interrupts this bounded backoff immediately.
                    self._event_stop.wait(0.25)

    def _dispatch_connection_content_offer(self, ticket):
        offer = self._call("connection_content_offer", subscriber=self._subscriber, ticket=ticket)
        if (not self._event_stop.is_set() and isinstance(offer, dict) and
                offer.get("event") in ("personal_sync", "personal_sync_connection_initial") and
                isinstance(offer.get("payload"), dict)):
            self.callback(offer["event"], offer["payload"])

    def _connection_book_poll_enabled(self):
        if (not self._visible or not self._ready or not callable(self.native_connection_primary) or
                not _connection_book_witness_supported()):
            return False
        if self._connection_book_pidfd is None:
            from magnolie_phone_screen_local import peer_pidfd_available
            self._connection_book_pidfd = peer_pidfd_available()
        return self._connection_book_pidfd

    def _schedule_connection_book_witness(self):
        with self._state_lock:
            if self._connection_book_worker or self._connection_book_retry > time.monotonic() or self._event_stop.is_set():
                return
            self._connection_book_worker = True

        def publish():
            try:
                self.prove_connection_book()
            except (IPCError, OSError, RuntimeError, ValueError, TypeError):
                pass  # No permission changes or ordinary saves while the book is unavailable.
            finally:
                with self._state_lock:
                    self._connection_book_retry = time.monotonic() + 2
                    self._connection_book_worker = False

        try:
            threading.Thread(target=publish, daemon=True, name="magnolie-connection-book-witness").start()
        except RuntimeError:
            with self._state_lock:
                self._connection_book_worker = False

    def set_ready(self, ready):
        with self._state_lock:
            return self._set_ready(ready)

    def _publish_actor_book_source(self):
        try:
            source = self.native_actor_book_source() if callable(self.native_actor_book_source) else None
        except Exception:
            source = None
        if not isinstance(source, str) or re.fullmatch(r"[0-9a-f]{64}", source) is None:
            source = None
        result = ipc_request("gui_actor_book_source", {"subscriber": self._subscriber, "source": source}, self.path, timeout=1)
        return source if result.get("registered") else None

    def prove_connection_book(self):
        """Native-only, encrypted primary witness; not a Replace permit."""
        if not callable(self.native_actor_producer_guard) or not callable(self.native_connection_primary):
            raise IPCError("The native connection book writer is unavailable")
        with self.native_actor_producer_guard():
            book = self.native_connection_primary()
            return self.publish_connection_book_witness(book)

    def publish_connection_book_witness(self, book):
        with self._state_lock:
            if (self._event_stop.is_set() or not self._visible or not self._ready or
                    self._publish_actor_book_source() != book["book_source"]):
                raise IPCError("The native connection book owner changed")
            reply = ipc_request("gui_connection_book_witness",
                {"subscriber": self._subscriber, **book}, self.path, timeout=5)
            token = reply.get("token")
            if not isinstance(token, str) or re.fullmatch(r"[0-9a-f]{64}", token) is None:
                raise IPCError("Invalid native connection book witness")
            return token

    def write_connection_book(self, book_source, witness, claim, previous_text, candidate_text, stored):
        """Submit the protected native writer input on the private daemon socket."""
        return self._connection_document_request(book_source, witness, claim, "replace", previous_text, candidate_text, stored)

    def queue_daemon_connection_content_projection(self, book, claim, text, projection, *, initial=False):
        witness = self.publish_connection_book_witness(book)
        result = self._connection_document_request(book["book_source"], witness, claim, "initial" if initial else "reply",
                                                   text, json.dumps(projection, ensure_ascii=False, allow_nan=False))
        if result.get("queued") is not True:
            raise IPCError("The native connection projection was not queued.")

    def _connection_document_request(self, book_source, witness, claim, action, *texts):
        from magnolie_connection_book_file import seal_connection_documents, send_connection_documents

        with seal_connection_documents(*texts) as fd, \
                socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as connection:
            connection.settimeout(18)
            connection.connect(self.path)
            send_connection_documents(connection, fd)
            _write_message(connection, {"subscriber": self._subscriber, "book_source": book_source,
                                        "witness": witness, "claim": claim, "action": action})
            reply = _read_message(connection)
        if reply.get("ok") is False:
            raise DaemonConnectionSaveRejected("The native connection save was rejected.")
        if reply.get("ok") is not True or not isinstance(reply.get("result"), dict):
            raise IPCError("The native connection save outcome is unknown.")
        return reply["result"]

    def current_actor_source(self, peer_id, fingerprint):
        # This callback is configured by the native host, never deserialized from MCP arguments.
        with self._state_lock:
            if self._event_stop.is_set() or self._event_thread is None or not self._event_thread.is_alive():
                return None
            try:
                book = self._publish_actor_book_source()
                if book is None:
                    return None
                self._actor_book_source_active = True
                result = self._call("actor_source", peer_id=peer_id, fingerprint=fingerprint,
                    subscriber=self._subscriber, book_source=book)
                return result if self.native_actor_book_source() == book else None
            except (IPCError, OSError, ValueError, TypeError):
                return None

    def read_personal_actor_scope(self, peer_id, fingerprint, expected_source, offset=0, limit=128):
        with self._state_lock:
            if self.current_actor_source(peer_id, fingerprint) != expected_source:
                raise IPCError("Native actor source changed")
            book = self.native_actor_book_source()
            page = self._call("actor_scope", peer_id=peer_id, fingerprint=fingerprint, expected_source=expected_source,
                offset=offset, limit=limit, subscriber=self._subscriber, book_source=book)
            if self.native_actor_book_source() != book:
                raise IPCError("Native actor book owner changed")
            return page

    def create_personal_actor(self, peer_id, fingerprint, expected_source=""):
        """Private native IPC only; the owner token must never enter public MCP results."""
        with self._state_lock:
            source = self.current_actor_source(peer_id, fingerprint)
            if source is None or expected_source and expected_source != source:
                raise IPCError("Native actor source changed")
            book = self.native_actor_book_source()
            request = {"action": "create", "peer_id": peer_id, "fingerprint": fingerprint}
            if expected_source: request["expected_source"] = expected_source
            handle = self._call("actor_registry", subscriber=self._subscriber, book_source=book,
                request=request)
            native_handle = NativePhoneActorHandle(handle["actor_id"], handle["owner_token"], book)
            try:
                current_book = self.native_actor_book_source()
            except Exception:
                current_book = None
            if current_book != book:
                self.cancel_personal_actor(native_handle)
                raise IPCError("Native actor book owner changed")
            return native_handle

    def personal_actor_status(self, handle):
        return self._call("actor_registry", subscriber=self._subscriber, book_source=handle.book_source,
            request={"action": "status", "actor_id": handle.actor_id, "owner_token": handle.owner_token})

    def start_personal_actor(self, handle):
        with self._state_lock:
            if not callable(self.native_actor_book_source) or self.native_actor_book_source() != handle.book_source:
                raise IPCError("Native actor book owner changed")
            result = self._call("actor_start", subscriber=self._subscriber, book_source=handle.book_source,
                actor_id=handle.actor_id, owner_token=handle.owner_token)
            if self.native_actor_book_source() != handle.book_source:
                raise IPCError("Native actor dispatch outcome is unknown after book owner change")
            return result

    def read_personal_actor_wire(self, handle, message_id):
        with self._state_lock:
            if not callable(self.native_actor_book_source) or self.native_actor_book_source() != handle.book_source:
                raise IPCError("Native actor book owner changed")
            result = self._call("actor_registry", subscriber=self._subscriber, book_source=handle.book_source,
                request={"action": "read", "actor_id": handle.actor_id, "owner_token": handle.owner_token, "message_id": message_id})
            if self.native_actor_book_source() != handle.book_source:
                raise IPCError("Native actor book owner changed")
            return result

    def read_personal_actor_staging(self, handle, *, offset=0, limit=65536, expected_revision="", attachment_sha256=""):
        with self._state_lock:
            if not callable(self.native_actor_book_source) or self.native_actor_book_source() != handle.book_source:
                raise IPCError("Native actor book owner changed")
            request = {"action": "staging", "actor_id": handle.actor_id, "owner_token": handle.owner_token,
                "offset": offset, "limit": limit, "expected_revision": expected_revision}
            if attachment_sha256: request["attachment_sha256"] = attachment_sha256
            result = self._call("actor_registry", subscriber=self._subscriber, book_source=handle.book_source, request=request)
            if self.native_actor_book_source() != handle.book_source:
                raise IPCError("Native actor book owner changed")
            return result

    def _actor_book_request(self, handle, request):
        with self._state_lock:
            if not callable(self.native_actor_book_source) or self.native_actor_book_source() != handle.book_source:
                raise IPCError("Native actor book owner changed")
            result = self._call("actor_registry", subscriber=self._subscriber, book_source=handle.book_source,
                request={"actor_id": handle.actor_id, "owner_token": handle.owner_token, **request})
            if self.native_actor_book_source() != handle.book_source:
                raise IPCError("Native actor book owner changed")
            return result

    def prepare_personal_actor_commit(self, handle, view_revision, after_hash, native_saved_book, deletion_plan=None):
        return self._actor_book_request(handle, {"action": "prepare_commit", "view_revision": view_revision,
            "after_sha256": after_hash, "native_saved_book": native_saved_book,
            **({"deletion_plan": deletion_plan} if deletion_plan is not None else {})})

    def commit_personal_actor(self, handle, claim_token, native_saved_book):
        return self._actor_book_request(handle, {"action": "commit", "claim_token": claim_token, "native_saved_book": native_saved_book})

    def queue_personal_actor_reply(self, handle, claim_token, batches, sources, native_saved_book):
        with self._state_lock:
            if not callable(self.native_actor_book_source) or self.native_actor_book_source() != handle.book_source:
                raise IPCError("Native actor book owner changed")
            result = self._call("actor_reply", subscriber=self._subscriber, book_source=handle.book_source,
                actor_id=handle.actor_id, owner_token=handle.owner_token, claim_token=claim_token, batches=batches,
                sources=sources, native_saved_book=native_saved_book)
            if self.native_actor_book_source() != handle.book_source:
                raise IPCError("Native actor book owner changed")
            return result

    def cancel_personal_actor(self, handle):
        return self._call("actor_cancel", subscriber=self._subscriber, book_source=handle.book_source,
            actor_id=handle.actor_id, owner_token=handle.owner_token)

    def produce_personal_actor_proposals(self, handle):
        return self._project_personal_actor_book(handle)

    def observe_personal_actor_incoming_targets(self, handle, targets):
        if not isinstance(targets, list) or not 1 <= len(targets) <= 256:
            raise IPCError('Invalid native target observation capacity')
        result = self._project_personal_actor_book(handle, observation_targets=copy.deepcopy(targets))
        if not isinstance(result, dict) or set(result) != {'observations'} or not isinstance(result['observations'], list) or len(result['observations']) != len(targets):
            raise IPCError('Invalid native target observation response')
        return result['observations']

    def prepare_personal_actor_historical_restore_save(self, handle, expected_revision, choices, candidate_text):
        """Native-only Prepare under the actual GUI document guard.

        Upload checksums never substitute for the daemon's independent exact
        delta validation. This only closes data and returns a private writer
        plan: no writer invocation or successful SaveACK is created here.
        """
        from magnolie_personal_actor_store import NativeProducerBookSnapshot
        from magnolie_personal_actor_projection import CHUNK_BYTES, MAX_BYTES
        if (threading.current_thread() is not threading.main_thread() or not callable(self.native_actor_producer_guard) or
                not isinstance(expected_revision, str) or re.fullmatch(r'[a-f0-9]{64}', expected_revision) is None or
                not isinstance(choices, list) or not 1 <= len(choices) <= 256 or not isinstance(candidate_text, str) or len(candidate_text) > MAX_BYTES):
            raise IPCError('Native historical preparation requires explicit GUI-owner input')
        candidate = candidate_text.encode('utf-8')
        if not 2 <= len(candidate) <= MAX_BYTES:
            raise IPCError('Native historical candidate is too large')
        copied = copy.deepcopy(choices)
        with self.native_actor_producer_guard(), self._state_lock:
            if (self._publish_actor_book_source() != handle.book_source or not callable(self.native_actor_saved_book) or
                    not callable(self.native_actor_producer_book)):
                raise IPCError('Native historical writer is unavailable')
            snapshot = self.native_actor_producer_book()
            if not isinstance(snapshot, NativeProducerBookSnapshot) or snapshot.book_source != handle.book_source:
                raise IPCError('Native historical saved content is unavailable')
            def guard():
                if (self._event_stop.is_set() or self.native_actor_book_source() != handle.book_source or self.native_actor_saved_book() != snapshot.saved_book):
                    raise IPCError('Native historical prepare outcome is unknown after writer change')
            status = self.personal_actor_status(handle)
            source = self.current_actor_source(status['peer_id'], status['fingerprint'])
            if source is None: raise IPCError('Native historical source is unavailable')
            token = None; digest = hashlib.sha256(candidate).hexdigest()
            def call(action, **fields):
                guard()
                result = self._call('actor_historical_prepare', subscriber=self._subscriber, book_source=handle.book_source,
                    request={'action': action, 'actor_id': handle.actor_id, 'owner_token': handle.owner_token, **fields})
                guard()
                return result
            try:
                before = snapshot.text.encode('utf-8')
                started = call('begin', source_revision=source, native_saved_book=snapshot.saved_book, content_sha256=snapshot.content_sha256,
                    total_bytes=len(before), candidate_sha256=digest, candidate_bytes=len(candidate), review_revision=expected_revision, choices=copied)
                token = started.get('projection_token')
                if not isinstance(token, str) or re.fullmatch(r'[a-f0-9]{64}', token) is None or started.get('received_bytes') != {'book': 0, 'candidate': 0}:
                    raise IPCError('Native historical projection was not admitted')
                for channel, payload in (('book', before), ('candidate', candidate)):
                    for offset in range(0, len(payload), CHUNK_BYTES):
                        raw = payload[offset:offset + CHUNK_BYTES]
                        page = call('chunk', projection_token=token, channel=channel, offset=offset, data_base64=base64.b64encode(raw).decode('ascii'))
                        if page.get('received_bytes') != offset + len(raw):
                            raise IPCError('Native historical projection continuation changed')
                result = call('commit', projection_token=token)
                if (not isinstance(result, dict) or set(result) != {'claim_token', 'after_sha256', 'before_sequence', 'book_source', 'data_closed', 'book_persisted', 'phone_persisted'} or
                        not isinstance(result['claim_token'], str) or re.fullmatch(r'[a-f0-9]{64}', result['claim_token']) is None or
                        result['after_sha256'] != digest or result['before_sequence'] != snapshot.sequence or result['book_source'] != snapshot.book_source or
                        result['data_closed'] is not True or result['book_persisted'] is not False or result['phone_persisted'] is not False):
                    raise IPCError('Invalid native historical writer plan')
                return result
            finally:
                if token is not None:
                    try:
                        self._call('actor_historical_prepare', subscriber=self._subscriber, book_source=handle.book_source,
                            request={'action': 'abort', 'actor_id': handle.actor_id, 'owner_token': handle.owner_token, 'projection_token': token})
                    except (IPCError, OSError, ValueError, TypeError):
                        pass

    def review_personal_actor_incoming_targets(self, handle):
        result = self._project_personal_actor_book(handle, historical_review={'revision': None, 'choices': None})
        if (not isinstance(result, dict) or set(result) != {'revision', 'targets', 'observations', 'content_scope', 'action_authorized'} or result['action_authorized'] is not False):
            raise IPCError('Invalid native historical review response')
        return result

    def review_personal_actor_historical_restore(self, handle, expected_revision, choices):
        if (not isinstance(expected_revision, str) or re.fullmatch(r'[a-f0-9]{64}', expected_revision) is None or
                not isinstance(choices, list) or not 1 <= len(choices) <= 256):
            raise IPCError('Historical source review requires explicit choices and revision')
        result = self._project_personal_actor_book(handle, historical_review={'revision': expected_revision, 'choices': copy.deepcopy(choices)})
        if (not isinstance(result, dict) or set(result) != {'review_revision', 'decisions', 'conflicts_explicitly_confirmed', 'content_scope',
                'action_authorized', 'choice_revision', 'local_restore_sources', 'restore_source_revision'} or result['action_authorized'] is not False):
            raise IPCError('Invalid native historical source review response')
        return result

    def _project_personal_actor_book(self, handle, *, observation_targets=None, historical_review=None):
        from magnolie_personal_actor_store import NativeProducerBookSnapshot
        from magnolie_personal_actor_projection import CHUNK_BYTES
        if observation_targets is not None and historical_review is not None:
            raise IPCError('Native book projection purpose changed')
        operation = 'actor_historical_review' if historical_review is not None else 'actor_observer' if observation_targets is not None else 'actor_producer'
        if threading.current_thread() is not threading.main_thread():
            raise IPCError('Native producer requires the GUI owner thread')
        if not callable(self.native_actor_producer_guard):
            raise IPCError('Native producer book writer guard is unavailable')
        # Native data/restore lock precedes proxy/service guards. In particular,
        # no save worker can replace the actual book during the final IPC commit.
        with self.native_actor_producer_guard(), self._state_lock:
            if (self._publish_actor_book_source() != handle.book_source or not callable(self.native_actor_saved_book) or
                    not callable(self.native_actor_producer_book)):
                raise IPCError('Native producer writer is unavailable')
            snapshot = self.native_actor_producer_book()
            if not isinstance(snapshot, NativeProducerBookSnapshot) or snapshot.book_source != handle.book_source:
                raise IPCError('Native producer saved content is unavailable')
            def guard():
                if (self._event_stop.is_set() or self.native_actor_book_source() != handle.book_source or
                        self.native_actor_saved_book() != snapshot.saved_book):
                    raise IPCError('Native producer outcome is unknown after owner/writer change')
            status = self.personal_actor_status(handle)
            source = self.current_actor_source(status['peer_id'], status['fingerprint'])
            if source is None:
                raise IPCError('Native producer source is unavailable')
            token = None
            def call(action, **fields):
                guard()
                result = self._call(operation, subscriber=self._subscriber, book_source=handle.book_source,
                    request={'action': action, 'actor_id': handle.actor_id, 'owner_token': handle.owner_token, **fields})
                guard()
                return result
            try:
                encoded = snapshot.text.encode('utf-8')
                started = call('begin', source_revision=source, native_saved_book=snapshot.saved_book,
                    content_sha256=snapshot.content_sha256, total_bytes=len(encoded),
                    **({'targets': observation_targets} if observation_targets is not None else {}),
                    **({'review_revision': historical_review['revision'], 'choices': historical_review['choices']} if historical_review is not None else {}))
                token = started.get('projection_token')
                if not isinstance(token, str) or re.fullmatch(r'[a-f0-9]{64}', token) is None or started.get('received_bytes') != 0:
                    raise IPCError('Native producer projection was not admitted')
                for offset in range(0, len(encoded), CHUNK_BYTES):
                    raw = encoded[offset:offset + CHUNK_BYTES]
                    page = call('chunk', projection_token=token, offset=offset, data_base64=base64.b64encode(raw).decode('ascii'))
                    if page.get('received_bytes') != offset + len(raw):
                        raise IPCError('Native producer projection continuation changed')
                return call('commit', projection_token=token)
            finally:
                if token is not None:
                    try:
                        self._call(operation, subscriber=self._subscriber, book_source=handle.book_source,
                            request={'action': 'abort', 'actor_id': handle.actor_id, 'owner_token': handle.owner_token, 'projection_token': token})
                    except (IPCError, OSError, ValueError, TypeError):
                        pass

    def dispatch_personal_actor_proposals(self, handle):
        if threading.current_thread() is not threading.main_thread() or not callable(self.native_actor_producer_guard):
            raise IPCError('Native producer dispatch requires the GUI writer owner')
        with self.native_actor_producer_guard(), self._state_lock:
            if self._publish_actor_book_source() != handle.book_source or not callable(self.native_actor_saved_book):
                raise IPCError('Native producer writer is unavailable')
            saved = self.native_actor_saved_book()
            result = self._call('actor_producer', subscriber=self._subscriber, book_source=handle.book_source,
                request={'action': 'dispatch', 'actor_id': handle.actor_id, 'owner_token': handle.owner_token, 'native_saved_book': saved})
            if self.native_actor_book_source() != handle.book_source or self.native_actor_saved_book() != saved:
                raise IPCError('Native producer dispatch outcome is unknown after writer change')
            return result

    def _actor_completion_request(self, handle, action, **fields):
        if threading.current_thread() is not threading.main_thread():
            raise IPCError("Native actor completion requires the GUI owner thread")
        if not callable(self.native_actor_producer_guard):
            raise IPCError('Native actor metadata operation requires the GUI writer guard')
        with self.native_actor_producer_guard(), self._state_lock:
            if self._publish_actor_book_source() != handle.book_source or not callable(self.native_actor_saved_book):
                raise IPCError("Native actor writer is unavailable")
            observed = json.loads(json.dumps(self.native_actor_saved_book()))
            result = self._actor_book_request(handle, {"action": action, "native_saved_book": observed, **fields})
            if self.native_actor_saved_book() != observed:
                raise IPCError("Native actor completion outcome is unknown after book change")
            return result

    def read_personal_actor_late_review(self, handle, *, offset=0, limit=65536, expected_revision=''):
        if not callable(self.native_actor_producer_guard):
            raise IPCError('Native late review requires the GUI writer guard')
        with self.native_actor_producer_guard():
            return self._actor_completion_request(handle, 'late_review', offset=offset, limit=limit, expected_revision=expected_revision)

    def prepare_personal_actor_late_save(self, handle, review_revision, after_sha256):
        return self._actor_completion_request(handle, 'late_prepare', review_revision=review_revision, after_sha256=after_sha256)

    def confirm_personal_actor_late_save(self, handle, claim_token):
        return self._actor_completion_request(handle, 'late_confirm', claim_token=claim_token)

    def begin_personal_actor_completion(self, handle, claim_token):
        return self._actor_completion_request(handle, "begin_completion", claim_token=claim_token)

    def advance_personal_actor_completion(self, handle):
        return self._actor_completion_request(handle, "advance_completion")

    def _set_ready(self, ready):
        ready = bool(ready)
        if self._ready is ready:
            return ready
        try:
            result = ipc_request("gui_readiness", {"subscriber": self._subscriber,
                "ready": ready}, self.path, timeout=1)
            if result.get("ready") is ready:
                self._ready = ready
                return ready
        except Exception:
            pass
        return False

    @property
    def enabled(self):
        return bool(self.report().get("enabled"))

    def report(self): return self._call("report")

    def screen_view_report(self):
        return ipc_request('phone_report', path=self.path, timeout=2)
    def tray_report(self):
        return ipc_request('phone_tray_report', {}, self.path, timeout=1)

    def tray_sync_activity(self):
        return ipc_request('phone_tray_sync_activity', {}, self.path, timeout=1)

    def photo_sync_action(self, peer_id, fingerprint, request):
        return self._call("photo_sync_action", peer_id=peer_id, fingerprint=fingerprint, request=request)
    def photo_sync_destination_choice(self,peer_id,fingerprint,operation,media_type,selection=None,path=None,witness=None,book_version=None,book_witness=None):
        return self._call("photo_sync_destination_choice",peer_id=peer_id,fingerprint=fingerprint,destination_action=operation,
            media_type=media_type,selection=selection,path=path,witness=witness,book_version=book_version,book_witness=book_witness)

    def photo_sync_sending_consent(self,peer_id,fingerprint,operation,photos=None,videos=None,selection=None,version=None):
        return self._call("photo_sync_sending_consent",peer_id=peer_id,fingerprint=fingerprint,consent_action=operation,
            photos=photos,videos=videos,selection=selection,version=version)

    def photo_sync_collection_choice(self,peer_id,fingerprint,operation,media_type,selection=None,path=None,witness=None,version=None):
        return self._call("photo_sync_collection_choice",peer_id=peer_id,fingerprint=fingerprint,collection_action=operation,
            media_type=media_type,selection=selection,path=path,witness=witness,version=version)

    def photo_sync_backup_locations(self,peer_id,fingerprint,media_type,operation,version=None,book_version=None,path=None):
        return self._call("photo_sync_backup_locations",peer_id=peer_id,fingerprint=fingerprint,media_type=media_type,
            backup_action=operation,version=version,book_version=book_version,path=path)
    def mcp_status(self): return self._call("mcp_status")
    def mcp_action(self, request): return self._call("mcp_action", request=request)
    def mcp_device_status_result(self, request_id):
        return ipc_request("phone_mcp_device_status_result", {"request_id": request_id}, self.path, timeout=1)
    def call_event_current(self, peer_id, call_ref, revision, state):
        try:
            return ipc_request("phone_call_event_current", {"peer_id": peer_id, "call_ref": call_ref,
                "revision": revision, "state": state}, self.path, timeout=1)
        except Exception:
            return False
    def call_is_current(self, peer_id, call_ref, revision):
        try:
            return ipc_request("phone_call_is_current", {"peer_id": peer_id, "call_ref": call_ref, "revision": revision}, self.path, timeout=1)
        except Exception:
            return False
    def call_alert(self, token, state):
        try:
            return ipc_request("phone_call_alert", {"token": token, "state": state}, self.path, timeout=1)
        except Exception:
            return False
    def set_enabled(self, enabled): return self._call("set_enabled", enabled=bool(enabled))
    def open_pairing(self): return self._call("open_pairing")
    def resume_connection(self): return self._call("resume_connection")
    def cancel_pairing(self): return self._call("cancel_pairing")
    def confirm_pairing(self, attempt_id, accepted):
        return self._call("confirm_pairing", attempt_id=attempt_id, accepted=bool(accepted))
    def remove(self, peer_id): return self._call("remove", peer_id=peer_id)
    def set_bluetooth(self, peer_id, enabled, address=""):
        return self._call("set_bluetooth", peer_id=peer_id, enabled=bool(enabled), address=address)
    def set_call_audio(self, peer_id, prefer_pc, address=None, echo_cancel=None):
        arguments = dict(peer_id=peer_id, prefer_pc=prefer_pc)
        if address is not None:
            arguments["address"] = address
        if echo_cancel is not None:
            arguments["echo_cancel"] = echo_cancel
        return self._call("set_call_audio", **arguments)
    def request_status(self, peer_id, request_id=None):
        return self._call("request_status", peer_id=peer_id, request_id=request_id)

    def read_own_profile(self, peer_id):
        return self._call("read_own_profile", peer_id=peer_id)

    def read_own_time_zone(self):
        return self._call("read_time_zone")

    def read_developer_diagnostics(self, peer_id):
        return self._call("read_developer_diagnostics", peer_id=peer_id)

    def webcam_status(self):
        return self._call("webcam_status")

    def webcam_action(self, request):
        return self._call("webcam_action", request=request)

    def read_contacts(self, peer_id, uids=None):
        return self._call("read_contacts", peer_id=peer_id, uids=uids)

    def contact_groups(self, peer_id, fingerprint, request):
        return self._call("contact_groups", peer_id=peer_id, fingerprint=fingerprint, request=request)

    def contact_values(self, peer_id, fingerprint, request):
        return self._call("contact_values", peer_id=peer_id, fingerprint=fingerprint, request=request)

    def contact_group_title(self, peer_id, fingerprint, request):
        return self._call("contact_group_title", peer_id=peer_id, fingerprint=fingerprint, request=request)

    def contact_source_current(self, peer_id, fingerprint):
        return self._call("contact_source_current", peer_id=peer_id, fingerprint=fingerprint)
    def current_identifier_event(self, payload):
        return self._call("current_identifier_event", payload=payload)
    def set_grant(self, peer_id, name, enabled):
        return self._call("set_grant", peer_id=peer_id, name=name, enabled=bool(enabled))
    def set_personal_sync(self, peer_id, own_device, auto_wifi=False):
        return self._call("set_personal_sync", peer_id=peer_id,
                          own_device=bool(own_device), auto_wifi=bool(auto_wifi))
    def set_note_mode(self, peer_id, mode):
        return self._call("set_note_mode", peer_id=peer_id, mode=mode)

    def initialize_common_preferences(self, peer_id, fingerprint, initial):
        return self._call("initialize_common_preferences", peer_id=peer_id, fingerprint=fingerprint, initial=initial)

    def start_common_sync(self, peer_id, fingerprint, initial):
        return self._call("start_common_sync", peer_id=peer_id, fingerprint=fingerprint, initial=initial)

    def change_common_preference(self, peer_id, fingerprint, field, value, initial):
        return self._call("change_common_preference", peer_id=peer_id, fingerprint=fingerprint, field=field, value=value, initial=initial)
    def set_personal_sync_mode(self, peer_id, auto_wifi, skip_deletions):
        return self._call("set_personal_sync_mode", peer_id=peer_id, auto_wifi=auto_wifi, skip_deletions=skip_deletions)
    def set_desktop_features(self, custom_tab, tree):
        return self._call("set_desktop_features", custom_tab=custom_tab, tree=tree)
    def send_personal_sync(self, peer_id, kind, body, trigger="manual"):
        return self._call("send_personal_sync", peer_id=peer_id, kind=kind,
                          body=body, trigger=trigger)
    def send_personal_sync_run(self, peer_id, request, batches, sources,
                               trigger="manual", report=None):
        return self._call("send_personal_sync_run", peer_id=peer_id, request=request,
            batches=batches, sources=sources, trigger=trigger, report=report)
    def commit_personal_sync(self, peer_id, message_id, token, success):
        return self._call("commit_personal_sync", peer_id=peer_id,
            message_id=message_id, token=token, success=bool(success))
    def index_local_attachments(self, peer_id, run_id, reply, aggregate_hash, sources):
        return self._call("index_local_attachments", peer_id=peer_id, run_id=run_id,
            reply=bool(reply), aggregate_hash=aggregate_hash, sources=sources)
    def replay_personal_sync(self): return self._call("replay_personal_sync")
    def request_dial(self, peer_id, destination, client_ref):
        return self._call("request_dial", peer_id=peer_id, destination=destination,
                          client_ref=client_ref)
    def request_answer(self, peer_id, call_ref, command_ref):
        return self._call("request_answer", peer_id=peer_id, call_ref=call_ref,
                         command_ref=command_ref)

    def call_action_tokens(self, peer_id, call_ref, revision):
        return self._call("call_action_tokens", peer_id=peer_id, call_ref=call_ref, revision=revision)

    def call_action(self, token):
        return self._call("call_action", token=token)
    def request_end_call(self, peer_id, call_ref, revision, command_ref):
        return self._call("request_end_call", peer_id=peer_id, call_ref=call_ref,
            revision=revision, command_ref=command_ref)


_NOTIFICATION_ACTIVATION = threading.local()


def notification_activation_token():
    return getattr(_NOTIFICATION_ACTIVATION, 'token', '')


def notification_launch_environment():
    env = dict(os.environ)
    env.pop('XDG_ACTIVATION_TOKEN', None)
    env.pop('DESKTOP_STARTUP_ID', None)
    token = notification_activation_token()
    if token:
        env['XDG_ACTIVATION_TOKEN'] = token
        # GTK3 (including the AppImage baseline) consumes the legacy variable.
        env['DESKTOP_STARTUP_ID'] = token
    return env


class NotificationActivation:
    """One-shot compositor token, scoped to the matching server/notification/action."""
    def __init__(self, notification):
        self.notification = notification
        self.proxy = None
        self.handler = 0
        self.token = ''
        self.owner = ''
        self.server_owner = ''
        self.invoked = False
        try:
            from gi.repository import Gio
            self.proxy = Gio.DBusProxy.new_for_bus_sync(Gio.BusType.SESSION,
                Gio.DBusProxyFlags.DO_NOT_AUTO_START | Gio.DBusProxyFlags.DO_NOT_LOAD_PROPERTIES,
                None, 'org.freedesktop.Notifications', '/org/freedesktop/Notifications',
                'org.freedesktop.Notifications', None)
            self.server_owner = self.proxy.get_name_owner()
            self.handler = self.proxy.connect('g-signal', self._signal)
            notification.connect('closed', self.close)
        except Exception:
            self.close()

    def _signal(self, proxy, sender, signal_name, parameters):
        if (signal_name != 'ActivationToken' or sender != self.server_owner or
                sender != proxy.get_name_owner() or
                parameters.get_type_string() != '(us)'):
            return
        ident, token = parameters.unpack()
        if ident == self.notification.get_property('id') and 0 < len(token) <= 4096 and '\0' not in token:
            self.token, self.owner = token, sender

    def invoke(self, callback):
        if self.invoked:
            return
        self.invoked = True
        token = self.token if self.proxy is not None and self.owner == self.server_owner == self.proxy.get_name_owner() else ''
        # New libnotify exposes its token directly; the subscription also covers
        # the shipped Jammy libnotify without replacing it with host libraries.
        getter = getattr(self.notification, 'get_activation_token', None)
        if getter is not None and self.handler and self.proxy is not None and self.proxy.get_name_owner() == self.server_owner:
            try:
                token = getter() or token
            except Exception:
                pass
        if not isinstance(token, str) or len(token) > 4096 or '\0' in token:
            token = ''
        self.token = ''
        previous = notification_activation_token()
        _NOTIFICATION_ACTIVATION.token = token
        try:
            callback()
        finally:
            _NOTIFICATION_ACTIVATION.token = previous
            self.close()

    def close(self, *_unused):
        if self.proxy is not None and self.handler:
            self.proxy.disconnect(self.handler)
        self.handler = 0
        self.token = ''


def call_action_main(arguments):
    """Consume in the live owner, then launch the GUI without forwarding a call request."""
    if (len(arguments) != 2 or arguments[0] != "--call-action" or
            not re.fullmatch(r"[0-9a-f]{64}", arguments[1]) or os.geteuid() == 0):
        return 2
    try:
        if not ipc_request("phone_call_action", {"token": arguments[1]}):
            return 1
        # Validate before GUI startup can change ownership/readiness. Never retry
        # the action on startup or store it for a later/reconnected phone call.
        subprocess.Popen([service_executable()], env=notification_launch_environment(),
            start_new_session=True, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL)
        return 0
    except Exception:
        return 1


class NativeNotifications:
    def __init__(self, glib, executable=None):
        self.glib = glib
        self.executable = service_executable(executable)
        self.notifications = set()
        self.keyed_notifications = {}
        self.available = False
        self.actions_supported = False
        try:
            import gi
            gi.require_version("Notify", "0.7")
            from gi.repository import Notify
            self.Notify = Notify
            self.available = bool(Notify.init(_("Magnolie Organizer")))
            capabilities = set(Notify.get_server_caps() or ()) if self.available else set()
            self.actions_supported = "actions" in capabilities
        except Exception:
            self.Notify = None
            self.available = False
            self.actions_supported = False
        self.supported = self.actions_supported

    def show(self, title, body, actions=(), on_close=None, key=None):
        """Return service acceptance, never a visibility or delivery guarantee."""
        actions = tuple(actions)[:2]
        if not self.available or actions and not self.actions_supported:
            return False
        activation = None
        try:
            notification = self.Notify.Notification.new(
                _safe_text(title, 160), _safe_text(body, 500), PROGRAM_NAME)
            notification.set_hint('desktop-entry', self.glib.Variant('s',
                                  'io.gitlab.maik3531.MagnolieOrganizer'))
            self.notifications.add(notification)
            if key:
                previous = self.keyed_notifications.pop(key, None)
                if previous is not None:
                    previous.close()
                self.keyed_notifications[key] = notification
            decided = {"value": False}
            activation = NotificationActivation(notification)

            def close(*_unused):
                self.notifications.discard(notification)
                if key and self.keyed_notifications.get(key) is notification:
                    self.keyed_notifications.pop(key, None)
                if not decided["value"] and on_close is not None:
                    decided["value"] = True
                    try:
                        on_close()
                    except Exception:
                        pass

            notification.connect("closed", close)
            for action_id, label, callback in actions:
                def activate(_notification, _action, _data=None, callback=callback):
                    if decided["value"]:
                        return
                    decided["value"] = True
                    try:
                        activation.invoke(callback)
                    except Exception:
                        pass
                    finally:
                        close()
                notification.add_action(action_id, _safe_text(label, 60), activate)
            if not notification.show():
                activation.close()
                close()
                return False
            return True
        except Exception:
            if activation is not None:
                activation.close()
            return False

    def withdraw(self, key):
        notification = self.keyed_notifications.pop(key, None)
        if notification is None:
            return False
        try:
            notification.close()
        except Exception:
            pass
        return True

    def open_organizer(self, reply_intent=None):
        command = [self.executable]
        request_path = ""
        if reply_intent is not None:
            request_path = sms_reply_request_write(reply_intent)
            command.extend(("--sms-reply-file", request_path))
        try:
            subprocess.Popen(command, env=notification_launch_environment(), start_new_session=True,
                             stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL)
        except Exception:
            if request_path:
                try:
                    os.unlink(request_path)
                except OSError:
                    pass
            raise

    def choose_directory(self):
        """Small native destination chooser; never starts the Organizer UI."""
        try:
            import gi
            gi.require_version("Gtk", "3.0")
            from gi.repository import Gtk
            initialized = Gtk.init_check([])
            if not (initialized[0] if isinstance(initialized, tuple) else initialized):
                return ""
            dialog = Gtk.FileChooserDialog(title=_("Choose folder …"),
                action=Gtk.FileChooserAction.SELECT_FOLDER)
            dialog.add_buttons(_("Cancel"), Gtk.ResponseType.CANCEL,
                               _("Accept"), Gtk.ResponseType.OK)
            try:
                return (dialog.get_filename() or "") if dialog.run() == Gtk.ResponseType.OK else ""
            finally:
                dialog.destroy()
        except Exception:
            return ""

    def open_call_action(self, token):
        if not isinstance(token, str) or not re.fullmatch(r"[0-9a-f]{64}", token):
            return
        subprocess.Popen([self.executable, "--call-action", token],
            env=notification_launch_environment(), start_new_session=True,
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def native_clipboard_set(text):
    """Set the session clipboard without opening an Organizer window."""
    try:
        import gi
        gi.require_version("Gtk", "3.0")
        from gi.repository import Gdk, Gtk
        initialized = Gtk.init_check([])
        if not (initialized[0] if isinstance(initialized, tuple) else initialized):
            return False
        clipboard = Gtk.Clipboard.get(Gdk.SELECTION_CLIPBOARD)
        clipboard.set_text(str(text), -1)
        clipboard.store()
        return True
    except Exception:
        return False


class DaemonEvents:
    def __init__(self, backend_getter, settings, notifications, glib,
                   event_publisher=None, gui_present=None, clipboard_setter=None,
                   notification_since_ms=0, diagnostics=None, freshness=None,
                   gui_connected=None):
        self.backend_getter = backend_getter
        self.settings = normalize_settings(settings)
        self.notifications = notifications
        self.glib = glib
        self.event_publisher = event_publisher or (lambda _event, _payload: None)
        self.gui_present = gui_present or (lambda: False)
        self.gui_connected = gui_connected or self.gui_present
        self.clipboard_setter = clipboard_setter or native_clipboard_set
        self.notification_since_ms = notification_since_ms
        self.diagnostics = diagnostics
        self.freshness = freshness

    def _fresh(self, event, payload, *timestamp_fields):
        if self.freshness is not None:
            return self.freshness.is_fresh("kde_connect", event, payload,
                                           *timestamp_fields)
        return _event_is_fresh(payload, self.notification_since_ms, *timestamp_fields)

    def __call__(self, event, payload):
        self.glib.idle_add(self._handle, event, dict(payload or {}))

    @staticmethod
    def _decision(callback):
        lock = threading.Lock()
        decided = {"value": False}

        def decide(value):
            with lock:
                if decided["value"]:
                    return False
                decided["value"] = True
            try:
                callback(value)
            except Exception:
                pass
            return True
        return decide

    def _handle(self, event, payload):
        permissions = self.settings["permissions"]
        backend = self.backend_getter()
        forward_decision = False
        if event == "receive_expired":
            withdraw = getattr(self.notifications, "withdraw", None)
            if withdraw is not None:
                withdraw(str(payload.get("id") or ""))
            return False
        if event == "pairing":
            if not permissions["kde_pairing"]:
                backend.confirm_pairing(False)
                return False
            name = _safe_text(payload.get("device_name"), 80) or _("KDE Connect device")
            code = _safe_text(payload.get("code"), 16)
            decide = self._decision(backend.confirm_pairing)
            title, body = _("KDE Connect pairing"), "%s: %s" % (name, code)
            shown = self.notifications.show(title, body, (
                     ("accept", _("Accept"), lambda: decide(True)),
                     ("reject", _("Reject"), lambda: decide(False))),
                on_close=lambda: decide(False))
            if not shown:
                if self.gui_present():
                    self.notifications.show(title, body)
                    forward_decision = True
                else:
                    self.notifications.show(title, "%s - %s" % (body, _("Reject")))
                    decide(False)
        elif event == "file_proposal":
            receive_id = str(payload.get("id") or "")
            if not permissions["kde_incoming_files"]:
                backend.reject_receive(receive_id)
                return False
            name = _safe_text(payload.get("name"), 180) or _("File")
            size = payload.get("size") if isinstance(payload.get("size"), int) else 0
            title, body = _("Incoming KDE Connect file"), "%s (%d bytes)" % (name, size)
            if isinstance(payload.get("files"), list) and payload["files"]:
                title = _("Receive files")
                body = "\n".join("%s (%d bytes)" % (
                    _safe_text(member.get("name"), 255), member.get("size", 0))
                    for member in payload["files"])
            choose_directory = self.settings.get("kde_choose_directory") is True
            def accept_file(accepted):
                if not accepted:
                    return backend.reject_receive(receive_id)
                if choose_directory:
                    directory = self.notifications.choose_directory()
                    if not directory:
                        return backend.reject_receive(receive_id)
                    return backend.accept_receive(receive_id, directory)
                return backend.accept_receive(receive_id)
            decide = self._decision(accept_file)
            shown = self.notifications.show(title, body, (
                     ("accept", _("Accept"), lambda: decide(True)),
                     ("reject", _("Reject"), lambda: decide(False))),
                on_close=lambda: decide(False), key=receive_id)
            if not shown:
                if self.gui_present():
                    self.notifications.show(title, body, key=receive_id)
                    forward_decision = True
                else:
                    self.notifications.show(title, "%s - %s" % (body, _("Reject")),
                        key=receive_id)
                    decide(False)
        elif event == "clipboard_proposal":
            receive_id = str(payload.get("id") or "")
            fresh = self._fresh(event, payload, "timestamp_ms")
            if not fresh:
                backend.reject_receive(receive_id)
                if self.diagnostics is not None:
                    self.diagnostics.record("kde_connect", event, payload,
                                            "historical", "suppressed")
                return False
            text = str(payload.get("text") or "")
            decide = self._decision(lambda accepted: (
                backend.accept_receive(receive_id) if accepted else
                backend.reject_receive(receive_id)))
            title = _("Copy this KDE Connect text to the clipboard?")
            shown = self.notifications.show(title, _safe_text(text, 300), (
                     ("accept", _("Accept"), lambda: decide(True)),
                     ("reject", _("Reject"), lambda: decide(False))),
                on_close=lambda: decide(False), key=receive_id)
            if not shown:
                if self.gui_present():
                    self.notifications.show(title, _safe_text(text, 300), key=receive_id)
                    forward_decision = True
                else:
                    self.notifications.show(title, "%s - %s" % (
                        _safe_text(text, 300), _("Reject")), key=receive_id)
                    decide(False)
        elif event == "clipboard_apply":
            fresh = self._fresh(event, payload, "timestamp_ms")
            if not fresh:
                if self.diagnostics is not None:
                    self.diagnostics.record("kde_connect", event, payload,
                                            "historical", "suppressed")
                return False
            if self.clipboard_setter(str(payload.get("text") or "")):
                self.notifications.show(_("Magnolie Organizer"),
                                        _("Text copied to the clipboard."))
            else:
                self.notifications.show(_("Magnolie Organizer"),
                                        _("KDE Connect reception failed."))
        elif event == "file_ready":
            name = _safe_text(payload.get("name"), 180) or _("Unknown file")
            self.notifications.show(_("Magnolie Organizer"),
                _("File saved: %(name)s") % {"name": name})
        elif event == "receive_error":
            self.notifications.show(_("Magnolie Organizer"),
                                    _("KDE Connect reception failed."))
        elif event == "sms":
            fresh = self._fresh(event, payload, "timestamp_ms", "occurred_ms")
            gui_connected = self.gui_connected()
            notify = bool(not gui_connected and payload.get("notify") and fresh and
                          permissions["sms_phone_notifications"])
            if notify:
                sender = _safe_text(payload.get("from"), 80) or _("Phone")
                text = _safe_text(payload.get("text"), 300)
                intent = sms_reply_intent_encode(payload)
                actions = (("reply", _("Reply"), lambda intent=intent:
                    self.notifications.open_organizer(intent)),) if intent else ()
                if not self.notifications.show(_("SMS from %s") % sender, text, actions):
                    self.notifications.show(_("SMS from %s") % sender, text)
            if self.diagnostics is not None:
                self.diagnostics.record("kde_connect", "sms", payload,
                    "fresh" if fresh else "historical",
                    "notified" if notify else "forwarded" if gui_connected and payload.get("notify") and fresh else "suppressed")
        if forward_decision or event not in ("pairing", "file_proposal", "clipboard_proposal"):
            forwarded = dict(payload)
            if event == "sms":
                # A connected Organizer (including tray mode) owns its alerts.
                # The separate background opt-in governs daemon-only alerts;
                # enabling the service must not disable the Organizer's SMS UI.
                forwarded["notify"] = bool(gui_connected and payload.get("notify") and
                    fresh)
            self.event_publisher(event, forwarded)
        return False


class PhoneDaemonEvents:
    """Keep phone data opaque, notify natively, and mirror it to an attached GUI."""
    def __init__(self, backend_getter, settings, notifications, glib,
                  event_publisher, gui_present, notification_since_ms=0,
                  diagnostics=None, freshness=None, call_gui_ready=None):
        self.backend_getter = backend_getter
        self.settings = normalize_settings(settings)
        self.notifications = notifications
        self.glib = glib
        self.event_publisher = event_publisher
        self.gui_present = gui_present
        self.call_gui_ready = call_gui_ready or gui_present
        self.notification_since_ms = notification_since_ms
        self.diagnostics = diagnostics
        self.freshness = freshness
        self._pending = {}
        self._pending_size = 0
        self._lock = threading.Lock()
        self._call_generation = 0
        self._call_alert = None

    def _fresh(self, event, payload, *timestamp_fields):
        if self.freshness is not None:
            return self.freshness.is_fresh("magnolie_notes", event, payload,
                                           *timestamp_fields)
        return _event_is_fresh(payload, self.notification_since_ms, *timestamp_fields)

    def __call__(self, event, payload):
        if event == "device_status":
            payload = dict(payload, status={k: v for k, v in payload.get("status", {}).items() if k != "identifiers"})
        generation = None
        if event == "incoming_call":
            with self._lock:
                backend = self.backend_getter()
                if not backend or not backend.call_event_current(payload.get("device_id"),
                        payload.get("call_ref"), payload.get("revision"), payload.get("state")):
                    return
                self._call_generation += 1
                generation = self._call_generation
                self._call_alert = None
        self.glib.idle_add(self._handle, event, dict(payload or {}), generation)

    def call_alert(self, token, state):
        if not isinstance(token, str) or state not in ("claim", "shown", "failed", "current"):
            return False
        with self._lock:
            item = self._call_alert
            if not item or item["token"] != token or item["deadline"] <= time.monotonic():
                return False
            if state == "current":
                return item["state"] in ("claimed", "shown")
            if state == "claim" and item["state"] == "pending":
                item["state"] = "claimed"
                return True
            if state in ("shown", "failed") and item["state"] == "claimed":
                item["state"] = state
                if state == "shown":
                    item["deadline"] = time.monotonic() + 60
                return True
            return False

    def _call_notice(self, payload, generation):
        backend = self.backend_getter()
        if (generation != self._call_generation or not backend or not backend.call_is_current(
                payload.get("device_id"), payload.get("call_ref"), payload.get("revision"))):
            return False
        caller = _safe_text(payload.get("number"), 120) or _("Unknown caller")
        hint = _safe_text(payload.get("phone_display_hint"), 160)
        if hint:
            caller += "\n" + hint
        tokens = backend.call_action_tokens(payload.get("device_id"), payload.get("call_ref"), payload.get("revision"))
        actions = tuple((action, _("Answer") if action == "answer" else _("Reject"),
            lambda token=token: self.notifications.open_call_action(token)) for action, token in tokens.items())
        if len(tokens) < 2:
            caller += "\n" + _("Call controls unavailable. Check Android call permission; no dialer role is requested automatically.")
        if not self.notifications.show(_("Incoming call"), caller, actions, key="phone-call"):
            self.notifications.show(_("Incoming call"), caller, key="phone-call")
        deadline = time.monotonic() + 60
        def withdraw():
            if generation != self._call_generation:
                return False
            if self.settings["permissions"]["phone_call_notifications"] and time.monotonic() < deadline and backend.call_is_current(
                    payload.get("device_id"), payload.get("call_ref"), payload.get("revision")):
                return True
            self.notifications.withdraw("phone-call")
            return False
        self.glib.timeout_add(300, withdraw)
        return False

    def take(self, ticket):
        if not isinstance(ticket, str):
            raise IPCError("invalid phone event ticket")
        with self._lock:
            item = self._pending.pop(ticket, None)
            if item is not None:
                self._pending_size -= item[1]
        if item is None:
            raise IPCError("phone event is no longer available")
        value = item[0]
        if value.get("event") == "call_audio":
            backend = self.backend_getter()
            value = dict(value, payload=backend.call_audio_status() if backend is not None else {
                "state": "unavailable", "available": False, "active": False,
                "route": {"state": "inactive", "active": False}})
        if value.get("event") == "device_status":
            backend = self.backend_getter()
            if backend is not None and hasattr(backend, "current_identifier_event"):
                value = dict(value, payload=backend.current_identifier_event(value["payload"]))
        return value

    def _forward(self, event, payload):
        if event == "device_status":
            # The IPC queue retains only a reference; identifiers stay in the consent-fenced map.
            payload = dict(payload, status={k: v for k, v in payload.get("status", {}).items() if k != "identifiers"})
        value = {"event": event, "payload": _json_safe(payload)}
        size = len(json.dumps(value, ensure_ascii=False, allow_nan=False).encode("utf-8"))
        if size > MAX_PHONE_MESSAGE:
            return False
        ticket = os.urandom(16).hex()
        with self._lock:
            while self._pending and self._pending_size + size > MAX_PHONE_MESSAGE:
                oldest = next(iter(self._pending))
                self._pending_size -= self._pending.pop(oldest)[1]
            self._pending[ticket] = (value, size)
            self._pending_size += size
        if not self.event_publisher("phone_event", {"ticket": ticket}):
            with self._lock:
                removed = self._pending.pop(ticket, None)
                if removed:
                    self._pending_size -= removed[1]
            return False
        return True

    def _open_action(self):
        return (("open", _("Start Organizer"), self.notifications.open_organizer),)

    def _handle(self, event, payload, generation=None):
        if event == "incoming_call":
            if generation != self._call_generation:
                return False
            self.notifications.withdraw("phone-call")
            payload = enrich_call(payload)
        backend = self.backend_getter()
        permissions = self.settings["permissions"]
        gui_present = (self.call_gui_ready() if event in ("incoming_call", "answer_status", "end_status")
                       else self.gui_present())
        diagnostic = None
        if event == "selected_notification":
            fresh = self._fresh(event, payload, "posted_ms", "created_ms")
            notify = bool(payload.get("event") == "posted" and fresh and
                          permissions["phone_selected_notifications"])
            diagnostic = (fresh, notify)
        elif event == "incoming_call":
            fresh = self._fresh(event, payload, "occurred_ms", "started_ms")
            notify = bool(payload.get("direction") == "incoming" and payload.get("state") == "ringing" and fresh and
                          permissions["phone_call_notifications"])
            # Foreground/tray consent lives in the GUI call settings, not the background opt-in.
            payload["notify"] = bool(fresh and payload.get("direction") == "incoming" and
                payload.get("state") == "ringing" and (gui_present or notify))
            if not notify:
                self.notifications.withdraw("phone-call")
            diagnostic = (fresh, notify)
            if payload["notify"]:
                if not backend or not backend.call_is_current(payload.get("device_id"), payload.get("call_ref"), payload.get("revision")):
                    payload["notify"] = notify = False
                elif gui_present:
                    token = os.urandom(32).hex()
                    with self._lock:
                        self._call_alert = {"token": token, "state": "pending", "deadline": time.monotonic() + 2}
                    payload["call_delivery"] = token
                    def fallback():
                        with self._lock:
                            item = self._call_alert
                            if not item or item["token"] != token or item["state"] == "shown":
                                return False
                            if not self.settings["permissions"]["phone_call_notifications"]:
                                item["state"] = "pending"
                                item["deadline"] = time.monotonic() + 58
                                return False
                            item["state"] = "fallback"
                        if self.settings["permissions"]["phone_call_notifications"]:
                            self._call_notice(payload, generation)
                        return False
                    self.glib.timeout_add(2000, fallback)
        elif event == "sms":
            fresh = self._fresh(event, payload, "timestamp_ms", "occurred_ms",
                                "created_ms")
            notify = bool(not payload.get("read") and fresh and
                          permissions["phone_sms_notifications"])
            diagnostic = (fresh, notify)
        if event in ("personal_sync", "personal_sync_offer"):
            token = payload.get("commit_token")
            if backend is not None and isinstance(token, str):
                with backend.lock:
                    backend.personal_dispatched.discard(token)
            if gui_present:
                self._forward(event, payload)
                return False
        elif event == "pairing_code":
            attempt = str(payload.get("attempt_id") or "")
            code = _safe_text(payload.get("code"), 16)
            if not permissions["phone_pairing_decisions"]:
                if backend is not None:
                    backend.confirm_pairing(attempt, False)
            elif not self.notifications.show(_("Magnolie Notes pairing"), code, (
                    ("accept", _("Accept"), lambda: backend.confirm_pairing(attempt, True)),
                    ("reject", _("Reject"), lambda: backend.confirm_pairing(attempt, False)))):
                self.notifications.show(_("Magnolie Notes pairing"), code)
                if gui_present:
                    self._forward(event, payload)
                else:
                    backend.confirm_pairing(attempt, False)
        elif (event == "selected_notification" and payload.get("event") == "posted" and
              fresh and
              permissions["phone_selected_notifications"]):
            title = _safe_text(payload.get("app_label") or payload.get("title"), 100) or _("Phone notification")
            body = _safe_text(payload.get("text") or payload.get("body"), 400)
            if not self.notifications.show(title, body, self._open_action()):
                self.notifications.show(title, body)
        elif event == "incoming_call" and notify and not gui_present:
            self._call_notice(payload, generation)
        elif (event in ("answer_status", "end_status") and payload.get("state") == "failed"
              and not gui_present and permissions["phone_call_notifications"]):
            self.notifications.show(_("Phone"),
                _("Call controls unavailable. Check Android call permission; no dialer role is requested automatically."))
        elif (event == "sms" and not payload.get("read") and fresh and
              permissions["phone_sms_notifications"]):
            sender = _safe_text(payload.get("from"), 80) or _("Phone")
            title = _("SMS from %s") % sender
            body = _safe_text(payload.get("text"), 300)
            if not self.notifications.show(title, body, (
                    ("reply", _("Reply"), self.notifications.open_organizer),)):
                self.notifications.show(title, body)
        if gui_present and event != "pairing_code":
            self._forward(event, payload)
        if diagnostic is not None and self.diagnostics is not None:
            fresh, notify = diagnostic
            self.diagnostics.record("magnolie_notes", event, payload,
                "fresh" if fresh else "historical",
                "notified" if notify else "forwarded" if gui_present else "suppressed")
        return False


def daemon_main(_arguments=None, backend_factory=create_backend,
                 glib=None, notifications_factory=NativeNotifications,
                 phone_factory=None):
    """Run without importing Gtk, WebKit, AppIndicator, or creating a window."""
    if not services_allowed(classify_and_adopt()):
        return 0
    initialize_translation(_arguments)
    settings = read_settings()
    if not settings["enabled"]:
        configure_autostart(settings)
        return 0
    if glib is None:
        try:
            import gi
            from gi.repository import GLib as glib
        except Exception as error:
            sys.stderr.write(_("Magnolie background service requires GLib: %s") % error + "\n")
            return 1
    holder = {"backend": None, "phone": None, "loop": None, "kde_error": ""}
    notification_since_ms = int(time.time() * 1000)
    freshness = diagnostics = None
    notifications = notifications_factory(glib)
    server = None
    loop = glib.MainLoop()
    holder["loop"] = loop

    def make_phone():
        selected = phone_factory
        options = {}
        if selected is None:
            from magnolie_telefon import PhoneService
            selected = PhoneService
            options['native_screen_ui'] = server._native_screen_supported()
        def route(event, payload):
            if not server.setup_sessions.phone_event(event, payload): phone_events(event, payload)
        phone = selected(os.path.join(data_directory(), "telefon"),
                         local_device_name(), callback=route, **options)
        if phone_factory is None:
            server.configure_connection_content(phone)
        return phone

    def setup_phone(create):
        if holder["phone"] is None and create:
            holder["phone"] = server.phone_backend = make_phone()
            holder["phone"].personal_sync_available = server.gui_personal_ready
            holder["phone"].contact_access_available = server.gui_notification_ready
        return holder["phone"]

    def apply_settings(value):
        clean = write_settings(value)
        if not clean["enabled"] or (phone_events.settings["permissions"]["phone_monitor"] and not clean["permissions"]["phone_monitor"]):
            server.setup_sessions.close()
        events.settings = normalize_settings(clean)
        phone_events.settings = normalize_settings(clean)
        if holder["phone"] is not None:
            with holder["phone"].lock:
                holder["phone"].call_action_tickets.clear()
        receive_error = ""
        if holder["backend"] is not None and clean["enabled"]:
            try:
                if getattr(holder["backend"], "native", False):
                    holder["backend"].configure_receive()
                else:
                    holder["backend"].configure_receive(**receive_configuration(clean))
            except Exception:
                receive_error = "receive_configuration_unavailable"
                holder["backend"].configure_receive()
        if holder["phone"] is None and clean["enabled"] and clean[
                "permissions"]["phone_monitor"]:
            holder["phone"] = server.phone_backend = make_phone()
            holder["phone"].personal_sync_available = server.gui_personal_ready
            holder["phone"].contact_access_available = server.gui_notification_ready
        if holder["phone"] is not None:
            if clean["enabled"] and clean["permissions"]["phone_monitor"] and holder["phone"].store.settings()["enabled"]:
                holder["phone"].enabled = True
                server.setup_sessions.adopt_phone_owner()
            if clean["enabled"] and (clean["permissions"]["phone_monitor"] or server.setup_sessions.phone_lease) and \
                    holder["phone"].enabled:
                holder["phone"].start()
            else:
                holder["phone"].stop()
        extra = settings_status(clean)
        extra.update(native_notifications_supported=bool(
            getattr(notifications, "available", False)),
            native_actions_supported=bool(
                getattr(notifications, "actions_supported",
                        getattr(notifications, "supported", False))),
            receive_configuration_error=receive_error,
            native_kde_backend=bool(getattr(holder["backend"], "native", False)),
            kde_transport_error=holder["kde_error"],
            background_storage=(diagnostics.storage_snapshot(data_directory())
                                if diagnostics is not None else {}))
        if server is not None:
            server.status_extra = extra
        if not clean["enabled"] and holder["loop"] is not None:
            server.lifecycle = "stopping"
            glib.idle_add(lambda: (holder["loop"].quit(), False)[1])
        return extra

    server = IPCServer(None, settings_getter=read_settings,
                       settings_setter=apply_settings,
                       shutdown_callback=lambda: None)
    server.phone_provider = setup_phone
    server.lifecycle = "starting"
    events = DaemonEvents(lambda: holder["backend"], settings, notifications, glib,
                           server.publish_event, server.gui_present,
                           notification_since_ms=notification_since_ms,
                           diagnostics=diagnostics, freshness=freshness,
                           gui_connected=server.gui_notification_ready)
    phone_events = PhoneDaemonEvents(lambda: holder["phone"], settings, notifications,
                                     glib, server.publish_event, server.gui_present,
                                     notification_since_ms=notification_since_ms,
                                     diagnostics=diagnostics, freshness=freshness,
                                     call_gui_ready=server.gui_notification_ready)
    server.phone_event_getter = phone_events.take
    server.phone_alert_handler = phone_events.call_alert
    server.operation_callback = lambda operation, result: (
        events("pairing", result) if operation in ("begin_pairing", "complete_pairing")
        and isinstance(result, dict) and result.get("state") == "requested" else None)
    server.status_extra = settings_status(settings)
    server.status_extra.update(native_notifications_supported=bool(
        getattr(notifications, "available", False)),
        native_actions_supported=bool(getattr(
            notifications, "actions_supported", getattr(notifications, "supported", False))),
        receive_configuration_error="",
        background_storage=(diagnostics.storage_snapshot(data_directory())
                            if diagnostics is not None else {}))
    exit_status = 0
    try:
        # Claim ownership before constructing the transport backend.
        server.start()
        try:
            freshness = BackgroundFreshness(now_ms=notification_since_ms)
        except OSError:
            pass
        try:
            diagnostics = BackgroundDiagnostics()
        except OSError:
            pass
        events.freshness = phone_events.freshness = freshness
        events.diagnostics = phone_events.diagnostics = diagnostics
        if settings["permissions"]["phone_monitor"]:
            phone = make_phone()
            phone.personal_sync_available = server.gui_personal_ready
            phone.contact_access_available = server.gui_notification_ready
            holder["phone"] = server.phone_backend = phone
            if phone.enabled:
                deadline = time.monotonic() + 3
                while not phone.start() and time.monotonic() < deadline:
                    time.sleep(0.05)
                if not phone.server:
                    raise OSError("Magnolie Notes phone listener is unavailable")
        def kde_route(event, payload):
            if not server.setup_sessions.kde_event(event, payload): events(event, payload)
        try:
            backend = backend_factory(os.path.join(data_directory(), "kdeconnect"),
                                      device_name=local_device_name(), callback=kde_route)
            holder["backend"] = server.backend = backend
            if not backend.start():
                holder["kde_error"] = "transport_unavailable"
        except Exception:
            holder["kde_error"] = "transport_unavailable"
        if holder["kde_error"]:
            sys.stderr.write(_("KDE Connect is unavailable; other background services remain active.") + "\n")
        current_settings = read_settings()
        apply_settings(current_settings)
        if current_settings["enabled"]:
            server.lifecycle = "ready"
            if hasattr(glib, "unix_signal_add"):
                for signum in (signal.SIGTERM, signal.SIGINT):
                    glib.unix_signal_add(glib.PRIORITY_DEFAULT, signum,
                                         lambda: (loop.quit(), False)[1])
            loop.run()
    except (AlreadyRunning, KeyboardInterrupt):
        pass
    except (OSError, ProtocolError) as error:
        sys.stderr.write(_("Magnolie background service could not start: %s") % error + "\n")
        exit_status = 1
    finally:
        server.lifecycle = "stopping"
        server.setup_sessions.close()
        server.setup_sessions.wait_closed()
        if holder["backend"] is not None:
            holder["backend"].stop()
        phone_drained = True
        if holder["phone"] is not None:
            phone_drained = holder["phone"].stop() is not False
        server.close()
        if diagnostics is not None:
            diagnostics.close()
        if not phone_drained:
            sys.stderr.write(_("The phone service did not finish stopping.") + "\n")
    return exit_status if phone_drained else 1
