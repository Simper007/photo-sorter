#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Photo Sorter Web — весь разбор фотоархива в одном окне браузера.

Запуск:  python photo_sorter_web.py
Лаунчер: «Запустить Photo Sorter.bat»

Скрипт поднимает локальный сервер только на 127.0.0.1 и открывает страницу
в браузере. Ничего не удаляется безвозвратно: выбранное переносится в карантин.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import mimetypes
import os
import shutil
import string
import subprocess
import sys
import threading
import time
import traceback
import webbrowser
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, quote, unquote, urlparse

from ps_actions import (
    APP_NAME,
    APP_VERSION,
    apply_archive,
    collect_quarantine_selection,
    human_size,
    quarantine_files,
    quarantine_purge,
    quarantine_stats,
    scan_archive,
    undo_operation,
)
from ps_analyze import REASON_LABELS, VIDEO_EXT
from ps_enhance import enhance_image, rotate_image
from ps_i18n import I18N_JS

def _app_data_dir() -> Path:
    local = os.environ.get("LOCALAPPDATA")
    if local:
        return Path(local) / "PhotoSorter"
    xdg = os.environ.get("XDG_DATA_HOME")
    if xdg:
        return Path(xdg) / "PhotoSorter"
    if os.name != "nt":
        return Path.home() / ".local" / "share" / "PhotoSorter"
    return Path.home() / "PhotoSorter"


APP_DIR = _app_data_dir()
SETTINGS_PATH = APP_DIR / "settings.json"
SELECTION_PATH = APP_DIR / "selection.json"
LOG_PATH = APP_DIR / "web.log"

DEFAULTS = {
    "source": "",
    "report_dir": "",
    "quarantine_dir": "",
    "sort_dest": "",
    "jobs": min(8, os.cpu_count() or 4),
    "near_dup_distance": 6,
    "blur_threshold": "",
    "tiny_side": 480,
    "tiny_kb": 0,
    "screenshot_days": 365,
    "messenger_days": 0,
    "thumbnails": 400,
    "move": False,
    "lang": "ru",
}

ALLOWED_IMAGE = {
    ".jpg", ".jpeg", ".jpe", ".png", ".gif", ".bmp", ".webp", ".tif", ".tiff",
    ".heic", ".heif", ".avif", ".jxl",
}
VIDEO_TYPES = {
    ".mp4": "video/mp4", ".mov": "video/quicktime", ".m4v": "video/mp4",
    ".3gp": "video/3gpp", ".3g2": "video/3gpp2", ".avi": "video/x-msvideo",
    ".mkv": "video/x-matroska", ".wmv": "video/x-ms-wmv",
    ".webm": "video/webm", ".mpg": "video/mpeg", ".mpeg": "video/mpeg",
}
VIDEO_CACHE_DIR = APP_DIR / "video_cache"


def console(message: str = "") -> None:
    """Печать без падения под pythonw, где sys.stdout может быть None."""
    try:
        if sys.stdout is not None:
            print(message)
            sys.stdout.flush()
    except Exception:
        pass


def media_url(kind: str, path) -> str:
    """URL для /image или /video с прямыми слэшами (иначе media-элементы ломаются)."""
    normalized = str(path).replace("\\", "/")
    return f"/{kind}?path=" + quote(normalized, safe="")


# ---------------------------------------------------------------------------
# Вспомогательные функции
# ---------------------------------------------------------------------------

def jsonable(value):
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, set):
        return sorted(jsonable(v) for v in value)
    if isinstance(value, datetime):
        return value.isoformat(timespec="seconds")
    if isinstance(value, dict):
        return {str(k): jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [jsonable(v) for v in value]
    return value


def load_json(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def save_json(path: Path, data) -> None:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(path.suffix + ".tmp")
        tmp.write_text(json.dumps(jsonable(data), ensure_ascii=False, indent=1),
                       encoding="utf-8")
        os.replace(tmp, path)
    except Exception:
        pass


def _windows_pictures_dir() -> str:
    """Стандартная папка изображений Windows (учитывает локализацию и OneDrive)."""
    try:
        import ctypes
        import uuid

        class _GUID(ctypes.Structure):
            _fields_ = [
                ("Data1", ctypes.c_uint32),
                ("Data2", ctypes.c_uint16),
                ("Data3", ctypes.c_uint16),
                ("Data4", ctypes.c_ubyte * 8),
            ]

        # FOLDERID_Pictures
        guid = _GUID.from_buffer_copy(
            uuid.UUID("33e28130-4e1e-4676-835a-98395c3bc3bb").bytes_le
        )
        ptr = ctypes.c_void_p()
        shell32 = ctypes.windll.shell32
        shell32.SHGetKnownFolderPath.argtypes = [
            ctypes.POINTER(_GUID), ctypes.c_uint32,
            ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p),
        ]
        shell32.SHGetKnownFolderPath.restype = ctypes.c_long
        if shell32.SHGetKnownFolderPath(
            ctypes.byref(guid), 0, None, ctypes.byref(ptr)
        ) == 0 and ptr.value:
            try:
                value = ctypes.wstring_at(ptr.value)
            finally:
                ole32 = ctypes.windll.ole32
                ole32.CoTaskMemFree.argtypes = [ctypes.c_void_p]
                ole32.CoTaskMemFree.restype = None
                ole32.CoTaskMemFree(ptr)
            if value:
                return value
    except Exception:
        pass
    try:
        import winreg

        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders",
        ) as key:
            value, _ = winreg.QueryValueEx(key, "My Pictures")
        if value:
            return os.path.expandvars(str(value))
    except Exception:
        pass
    return ""


def _xdg_pictures_dir() -> str:
    """Папка изображений из XDG (Linux): $XDG_PICTURES_DIR или user-dirs.dirs."""
    raw = os.environ.get("XDG_PICTURES_DIR")
    if raw:
        return raw
    config_home = os.environ.get("XDG_CONFIG_HOME")
    base = Path(config_home) if config_home else Path.home() / ".config"
    try:
        lines = (base / "user-dirs.dirs").read_text(
            encoding="utf-8", errors="replace"
        ).splitlines()
    except OSError:
        return ""
    for line in lines:
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        if key.strip() != "XDG_PICTURES_DIR":
            continue
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "'\"":
            value = value[1:-1]
        home = str(Path.home())
        value = value.replace("${HOME}", home).replace("$HOME", home)
        return os.path.expandvars(value)
    return ""


def default_pictures_dir() -> str:
    """Стандартная папка изображений пользователя, если она существует."""
    candidates: list[str] = []
    if os.name == "nt":
        candidates.append(_windows_pictures_dir())
    else:
        candidates.append(_xdg_pictures_dir())
        candidates.append(str(Path.home() / "Pictures"))
        candidates.append(str(Path.home() / "Изображения"))
    home = Path.home().resolve()
    for raw in candidates:
        if not raw:
            continue
        try:
            path = Path(os.path.expandvars(raw)).expanduser().resolve()
            if path.is_dir() and path != home:
                return str(path)
        except OSError:
            continue
    return ""


def load_settings() -> dict:
    data = load_json(SETTINGS_PATH, {})
    result = dict(DEFAULTS)
    if isinstance(data, dict):
        for key in DEFAULTS:
            if key in data:
                result[key] = data[key]
    if not result.get("source"):
        # Первый запуск (или пустое значение): подставляем стандартную
        # папку изображений пользователя — Windows Pictures / Linux XDG.
        pictures = default_pictures_dir()
        if pictures:
            result["source"] = pictures
    return result


def save_settings(data: dict) -> None:
    save_json(SETTINGS_PATH, data)


def app_log(message: str) -> None:
    try:
        LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
        with LOG_PATH.open("a", encoding="utf-8") as fh:
            fh.write(f"{datetime.now():%Y-%m-%d %H:%M:%S}  {message}\n")
    except Exception:
        pass


def enrich_stats(stats: dict) -> dict:
    out = dict(stats)
    out["reasons"] = [
        {
            "reason": reason,
            "label": REASON_LABELS.get(reason, "Выбрано вручную"),
            "count": info["count"],
            "bytes": info["bytes"],
        }
        for reason, info in sorted(
            stats.get("by_reason", {}).items(),
            key=lambda kv: (-kv[1]["count"], kv[0]),
        )
    ]
    return out


def open_in_os(target) -> None:
    path = Path(target).expanduser()
    if not path.exists():
        raise ValueError(f"Путь не найден:\n{path}")
    if os.name == "nt":
        os.startfile(str(path))  # type: ignore[attr-defined]
    elif path.is_dir():
        subprocess.Popen(["xdg-open", str(path)])
    else:
        webbrowser.open(path.as_uri())


def folder_suffix(lang: str, ru: str, en: str) -> str:
    return en if str(lang or "").lower().startswith("en") else ru


def default_report_dir(root, lang: str = "ru") -> str:
    """Отчёт по умолчанию — рядом с архивом: <архив>_отчет (EN: _report)."""
    path = Path(root).expanduser().resolve()
    suffix = folder_suffix(lang, "_отчет", "_report")
    if path.name:
        return str(path.with_name(path.name + suffix))
    return str(path / suffix)


def auto_quarantine_dir(root, lang: str = "ru") -> str:
    """Карантин по умолчанию — рядом с архивом: <архив>_карантин (EN: _quarantine)."""
    path = Path(root).expanduser().resolve()
    suffix = folder_suffix(lang, "_карантин", "_quarantine")
    if path.parent == path:
        return str(path / suffix)
    return str(path.parent / f"{path.name}{suffix}")


def is_auto_quarantine_dir(value, root) -> bool:
    """Похоже ли значение на автоматически подставленный карантин (любой язык)."""
    if not value or not root:
        return False
    current = os.path.normcase(str(Path(value).expanduser()))
    return any(
        current == os.path.normcase(auto_quarantine_dir(root, lang))
        for lang in ("ru", "en")
    )


# ---------------------------------------------------------------------------
# Состояние приложения и фоновые задачи
# ---------------------------------------------------------------------------

class App:
    def __init__(self) -> None:
        self.lock = threading.RLock()
        self.enhance_lock = threading.Lock()
        self.settings = load_settings()
        self.logs: list[str] = []
        self.task = self._idle()
        self.selection_rows: list[dict] = []
        self.selection_report = ""
        self.selection_rev = 0
        self.selection_bytes = 0
        self.active_report_dir = ""
        self.active_report_root = ""
        self.last_manifest = ""
        self._manifests_cache: tuple[float, list[dict]] = (0.0, [])

        saved = load_json(SELECTION_PATH, {})
        if isinstance(saved, dict) and isinstance(saved.get("rows"), list):
            self.selection_rows = [r for r in saved["rows"] if isinstance(r, dict)]
            self.selection_report = str(saved.get("report_dir") or "")
            self.selection_bytes = sum(int(r.get("size") or 0)
                                       for r in self.selection_rows)
            if self.selection_rows:
                self.selection_rev = 1

        candidate = str(self.settings.get("report_dir") or "")
        if candidate and (Path(candidate) / "_report" / "report.html").is_file():
            self.active_report_dir = candidate
            self.active_report_root = self._read_report_root(candidate)

    @staticmethod
    def _read_report_root(directory: str) -> str:
        try:
            data = load_json(Path(directory) / "_report" / "data.json", {})
            return str(data.get("root") or "") if isinstance(data, dict) else ""
        except Exception:
            return ""

    # --- состояние -------------------------------------------------------

    @staticmethod
    def _idle() -> dict:
        return {
            "running": False, "kind": None, "label": "", "preview": False,
            "stage": "", "done": 0, "total": 0, "error": None, "result": None,
            "started": 0, "finished": 0,
        }

    def _clear_task(self) -> None:
        with self.lock:
            self.task = self._idle()
            self.logs = []

    def log(self, message) -> None:
        text = str(message)
        with self.lock:
            self.logs.append(text)
            del self.logs[:-500]

    def on_stage(self, stage: str) -> None:
        with self.lock:
            self.task["stage"] = str(stage)
            self.task["done"] = 0
            self.task["total"] = 0

    def progress(self, done: int, total: int) -> None:
        with self.lock:
            self.task["done"] = int(done)
            self.task["total"] = int(total)

    def run(self, kind: str, label: str, fn, *, preview: bool = False) -> None:
        with self.lock:
            if self.task.get("running"):
                raise RuntimeError("Дождитесь завершения текущей операции.")
            self.logs = []
            self.task = {
                "running": True, "kind": kind, "label": label, "preview": preview,
                "stage": "Подготовка…", "done": 0, "total": 0,
                "error": None, "result": None,
                "started": time.time(), "finished": 0,
            }
            self.last_manifest = ""

        def worker() -> None:
            try:
                result = fn()
            except Exception as exc:  # noqa: BLE001
                message = str(exc) or f"{type(exc).__name__}: {exc}"
                app_log(f"[{kind}] ошибка: {message}\n{traceback.format_exc()}")
                with self.lock:
                    self.task["error"] = message
                    self.logs.append("Ошибка: " + message)
            else:
                with self.lock:
                    self.task["result"] = jsonable(result)
            finally:
                with self.lock:
                    self.task["running"] = False
                    self.task["finished"] = time.time()
                    self._manifests_cache = (0.0, [])
                    if self.task.get("error"):
                        self.task["stage"] = "Ошибка"
                    else:
                        self.task["stage"] = "Готово"
                        if self.task.get("total"):
                            self.task["done"] = self.task["total"]

        threading.Thread(target=worker, daemon=True).start()

    # --- отчёт -----------------------------------------------------------

    def report_info(self) -> dict:
        directory = self.active_report_dir or str(self.settings.get("report_dir") or "")
        html = Path(directory) / "_report" / "report.html" if directory else None
        exists = bool(html and html.is_file())
        return {"dir": str(directory) if directory else "", "exists": exists,
                "url": "/report/" if exists else ""}

    def activate_report(self, directory: str) -> dict:
        path = Path(directory).expanduser()
        if not (path / "_report" / "report.html").is_file():
            raise ValueError(
                "В этой папке нет отчёта.\n"
                "Выберите папку, в которой есть подпапка _report/report.html."
            )
        resolved = str(path.resolve())
        with self.lock:
            self.active_report_dir = resolved
            self.active_report_root = self._read_report_root(resolved)
            self.settings["report_dir"] = resolved
            save_settings(self.settings)
        return self.report_info()

    # --- улучшенные копии -------------------------------------------------

    def enhancements_path(self) -> Path | None:
        with self.lock:
            directory = self.active_report_dir
        if not directory:
            return None
        return Path(directory) / "_report" / "enhancements.json"

    def load_enhancements(self) -> dict:
        path = self.enhancements_path()
        if not path:
            return {}
        data = load_json(path, {})
        return data if isinstance(data, dict) else {}

    def save_enhancements(self, data: dict) -> None:
        path = self.enhancements_path()
        if path:
            save_json(path, data)

    # --- выбор из отчёта --------------------------------------------------

    def set_selection(self, rows: list[dict], report_dir: str = "") -> dict:
        cleaned = []
        seen = set()
        for row in rows or []:
            if not isinstance(row, dict):
                continue
            path = str(row.get("path") or "").strip()
            if not path or path in seen:
                continue
            seen.add(path)
            cleaned.append({
                "path": path,
                "reason": str(row.get("reason") or "manual"),
                "size": int(row.get("size") or 0),
            })
        directory = report_dir or self.active_report_dir or str(self.settings.get("report_dir") or "")
        with self.lock:
            changed = (cleaned != self.selection_rows
                       or directory != self.selection_report)
            self.selection_rows = cleaned
            self.selection_report = directory
            self.selection_bytes = sum(int(r.get("size") or 0) for r in cleaned)
            if changed:
                self.selection_rev += 1
            save_json(SELECTION_PATH, {"report_dir": directory, "rows": cleaned})
        return self.selection_info()

    def selection_info(self) -> dict:
        with self.lock:
            return {
                "count": len(self.selection_rows),
                "bytes": self.selection_bytes,
                "report_dir": self.selection_report,
                "rev": self.selection_rev,
            }

    def clear_selection(self, report_dir: str = "") -> None:
        """Сбрасывает выбор. Если передан отчёт, запоминаем, что в нём снято всё:
        так отчёт после перезагрузки не вернёт отметки по умолчанию."""
        with self.lock:
            self.selection_rows = []
            self.selection_report = str(report_dir or "")
            self.selection_bytes = 0
            self.selection_rev += 1
            save_json(SELECTION_PATH,
                      {"report_dir": self.selection_report, "rows": []})

    # --- прочее -----------------------------------------------------------

    def recent_manifests(self) -> list[dict]:
        now = time.time()
        with self.lock:
            cached_at, cached = self._manifests_cache
            if now - cached_at < 3.0:
                return list(cached)
        found: list[tuple[float, dict]] = []
        dirs = [self.settings.get("quarantine_dir"), self.settings.get("sort_dest")]
        for raw in dirs:
            if not raw:
                continue
            try:
                folder = Path(str(raw)).expanduser()
                if not folder.is_dir():
                    continue
                for item in folder.glob("*.json"):
                    if not (item.name.startswith("undo_") or item.name.startswith("manifest_")):
                        continue
                    try:
                        st = item.stat()
                    except OSError:
                        continue
                    found.append((st.st_mtime, {
                        "path": str(item),
                        "name": item.name,
                        "size": st.st_size,
                        "mtime": datetime.fromtimestamp(st.st_mtime).strftime("%d.%m.%Y %H:%M"),
                    }))
            except Exception:
                continue
        found.sort(key=lambda pair: pair[0], reverse=True)
        result = [item for _, item in found[:12]]
        with self.lock:
            self._manifests_cache = (time.time(), result)
        return list(result)

    def snapshot(self) -> dict:
        with self.lock:
            return jsonable({
                "version": APP_VERSION,
                "settings": self.settings,
                "task": self.task,
                "log": self.logs[-200:],
                "selection": self.selection_info(),
                "active_report": self.report_info(),
                "recent_manifests": self.recent_manifests(),
                "last_manifest": self.last_manifest,
                "app_dir": str(APP_DIR),
            })


# ---------------------------------------------------------------------------
# HTTP-сервер
# ---------------------------------------------------------------------------

def _ffmpeg_exe() -> str | None:
    """Ищет ffmpeg в системе или в пакете imageio-ffmpeg."""
    exe = shutil.which("ffmpeg")
    if exe:
        return exe
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return None


_transcode_guard = threading.Lock()
_transcode_locks: dict[str, threading.Lock] = {}


def _video_cache_path(path: Path) -> Path:
    try:
        st = path.stat()
        key_src = f"{path}|{st.st_size}|{st.st_mtime_ns}"
    except OSError:
        key_src = str(path)
    key = hashlib.sha1(key_src.encode("utf-8", "ignore")).hexdigest()
    return VIDEO_CACHE_DIR / f"{key}.mp4"


def transcode_video(path: Path) -> Path | None:
    """Готовит совместимый MP4 (H.264/AAC) для форматов, которые браузер не играет."""
    exe = _ffmpeg_exe()
    if not exe:
        app_log("ffmpeg не найден: конвертация видео недоступна.")
        return None
    dest = _video_cache_path(path)
    if dest.is_file() and dest.stat().st_size > 0:
        return dest
    with _transcode_guard:
        lock = _transcode_locks.setdefault(str(dest), threading.Lock())
    with lock:
        if dest.is_file() and dest.stat().st_size > 0:
            return dest
        try:
            dest.parent.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            app_log(f"Не удалось создать папку кэша видео: {exc}")
            return None
        temp = dest.with_name(dest.name + f".{os.getpid()}.{threading.get_ident()}.tmp.mp4")
        cmd = [
            exe, "-hide_banner", "-loglevel", "error", "-y",
            "-i", str(path),
            "-map", "0:v:0?", "-map", "0:a:0?",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", "23",
            "-pix_fmt", "yuv420p",
            "-vf", "scale=trunc(iw/2)*2:trunc(ih/2)*2",
            "-c:a", "aac", "-b:a", "128k",
            "-movflags", "+faststart",
            str(temp),
        ]
        try:
            proc = subprocess.run(
                cmd,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.PIPE,
                timeout=3600,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
            if proc.returncode != 0 or not temp.is_file() or temp.stat().st_size == 0:
                err = (proc.stderr or b"").decode("utf-8", "ignore")[-800:]
                app_log(f"ffmpeg не смог конвертировать {path}: {err}")
                return None
            os.replace(temp, dest)
            return dest
        except Exception as exc:  # noqa: BLE001
            app_log(f"Ошибка конвертации видео {path}: {exc}")
            return None
        finally:
            try:
                if temp.is_file():
                    temp.unlink()
            except OSError:
                pass


class QuietThreadingHTTPServer(ThreadingHTTPServer):
    """Сервер, который не печатает шум от закрытых вкладок браузера."""

    daemon_threads = True

    def handle_error(self, request, client_address) -> None:
        exc = sys.exc_info()[1]
        if isinstance(exc, (ConnectionResetError, ConnectionAbortedError,
                            BrokenPipeError)):
            return
        super().handle_error(request, client_address)


class Handler(BaseHTTPRequestHandler):
    app: App
    server_version = f"PhotoSorter/{APP_VERSION}"
    protocol_version = "HTTP/1.1"

    # --- служебное -------------------------------------------------------

    def log_message(self, fmt, *args):  # noqa: A003
        return

    def _send(self, status: int, body: bytes, content_type: str,
              extra_headers: dict | None = None) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        for key, value in (extra_headers or {}).items():
            self.send_header(key, value)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _json(self, data, status: int = 200) -> None:
        body = json.dumps(jsonable(data), ensure_ascii=False).encode("utf-8")
        self._send(status, body, "application/json; charset=utf-8")

    def _error(self, message: str, status: int = 400) -> None:
        self._json({"error": str(message)}, status)

    def _body(self) -> dict:
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            length = 0
        if length <= 0:
            return {}
        raw = self.rfile.read(min(length, 8 * 1024 * 1024))
        try:
            data = json.loads(raw.decode("utf-8"))
        except Exception:
            raise ValueError("Некорректный запрос.")
        return data if isinstance(data, dict) else {}

    def _local_request(self) -> bool:
        """Отсекаем запросы с чужим Host/Origin (CSRF и DNS rebinding)."""
        try:
            port = self.server.server_address[1]
        except Exception:
            return True
        allowed_hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}
        host = (self.headers.get("Host") or "").strip().lower()
        if host and host not in allowed_hosts:
            return False
        origin = (self.headers.get("Origin") or "").strip()
        if not origin:
            return True
        try:
            parsed = urlparse(origin)
            return (
                parsed.scheme == "http"
                and parsed.hostname in ("127.0.0.1", "localhost")
                and parsed.port == port
            )
        except ValueError:
            return False

    # --- GET -------------------------------------------------------------

    def do_GET(self):  # noqa: N802
        if not self._local_request():
            self._error("Доступ запрещён.", 403)
            return
        parsed = urlparse(self.path)
        path = unquote(parsed.path)
        try:
            if path in ("/", "/index.html"):
                html = (HTML.replace("__VERSION__", APP_VERSION)
                            .replace("__I18N_JS__", I18N_JS)).encode("utf-8")
                self._send(200, html, "text/html; charset=utf-8")
            elif path == "/api/state":
                self._json(self.app.snapshot())
            elif path == "/api/enhancements":
                self._api_enhancements({})
            elif path == "/api/selection":
                with self.app.lock:
                    data = {
                        "report_dir": self.app.selection_report,
                        "rows": list(self.app.selection_rows),
                    }
                    data.update(self.app.selection_info())
                self._json(data)
            elif path == "/favicon.ico":
                self._send(204, b"", "image/x-icon")
            elif path == "/image":
                self._serve_image(parse_qs(parsed.query).get("path", [""])[0])
            elif path == "/video":
                query = parse_qs(parsed.query)
                self._serve_video(
                    query.get("path", [""])[0],
                    query.get("transcode", [""])[0].lower() in ("1", "true", "yes"),
                )
            elif path.startswith("/report"):
                self._serve_report(path)
            else:
                self._error("Не найдено", 404)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            pass
        except Exception as exc:  # noqa: BLE001
            app_log(f"GET {self.path}: {exc}\n{traceback.format_exc()}")
            self._error(f"Внутренняя ошибка: {exc}", 500)

    def _serve_image(self, raw_path: str) -> None:
        if not raw_path:
            self._error("Не указан путь", 400)
            return
        path = Path(raw_path)
        if not path.is_absolute():
            self._error("Нужен абсолютный путь к файлу", 400)
            return
        if not path.is_file():
            self._error("Файл не найден", 404)
            return
        if path.suffix.lower() not in ALLOWED_IMAGE:
            self._error("Тип файла не разрешён", 403)
            return
        content_type = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        try:
            body = path.read_bytes()
        except OSError as exc:
            self._error(f"Не удалось прочитать файл: {exc}", 404)
            return
        self._send(200, body, content_type, {"Cache-Control": "max-age=600"})

    def _serve_video(self, raw_path: str, transcode: bool = False) -> None:
        """Отдаёт видео с поддержкой Range, чтобы браузер мог его проигрывать."""
        if not raw_path:
            self._error("Не указан путь", 400)
            return
        path = Path(raw_path)
        if not path.is_absolute():
            self._error("Нужен абсолютный путь к файлу", 400)
            return
        if not path.is_file():
            self._error("Файл не найден", 404)
            return
        ext = path.suffix.lower()
        if ext not in VIDEO_EXT:
            self._error("Тип файла не разрешён", 403)
            return
        display_name = path.name
        if transcode:
            converted = transcode_video(path)
            if not converted:
                self._error(
                    "Не удалось подготовить видео для браузера. "
                    "Установите ffmpeg или откройте файл в системном проигрывателе.",
                    503,
                )
                return
            path = converted
            ext = ".mp4"
        try:
            size = path.stat().st_size
        except OSError as exc:
            self._error(f"Не удалось прочитать файл: {exc}", 404)
            return
        start, end = 0, max(0, size - 1)
        partial = False
        range_header = self.headers.get("Range") or ""
        if range_header.startswith("bytes=") and size > 0:
            spec = range_header[6:].split(",", 1)[0].strip()
            if "-" in spec:
                first, last = spec.split("-", 1)
                try:
                    if first == "":
                        length = int(last)
                        start = max(0, size - length)
                        end = size - 1
                    else:
                        start = int(first)
                        end = int(last) if last else size - 1
                except ValueError:
                    start, end = 0, size - 1
                else:
                    if start >= size or start > end:
                        self.send_response(416)
                        self.send_header("Content-Range", f"bytes */{size}")
                        self.send_header("Content-Length", "0")
                        self.end_headers()
                        return
                    end = min(end, size - 1)
                    partial = True
        length = max(0, end - start + 1)
        self.send_response(206 if partial else 200)
        self.send_header("Content-Type", VIDEO_TYPES.get(ext, "application/octet-stream"))
        self.send_header("Content-Length", str(length))
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Cache-Control", "max-age=600")
        self.send_header("Content-Disposition", "inline; filename*=UTF-8''" + quote(display_name))
        if partial:
            self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
        self.end_headers()
        if self.command == "HEAD" or length <= 0:
            return
        try:
            with path.open("rb") as fh:
                fh.seek(start)
                remaining = length
                while remaining > 0:
                    chunk = fh.read(min(256 * 1024, remaining))
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    remaining -= len(chunk)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            pass

    def _serve_report(self, request_path: str) -> None:
        info = self.app.report_info()
        if not info["exists"]:
            self._error("Отчёт ещё не создан. Сначала выполните анализ.", 404)
            return
        base = (Path(info["dir"]) / "_report").resolve()
        rel = request_path[len("/report"):].lstrip("/")
        if not rel:
            rel = "report.html"
        target = (base / rel).resolve()
        try:
            target.relative_to(base)
        except ValueError:
            self._error("Недопустимый путь", 403)
            return
        if not target.is_file():
            self._error("Файл отчёта не найден", 404)
            return
        content_type = mimetypes.guess_type(target.name)[0] or "application/octet-stream"
        try:
            body = target.read_bytes()
        except OSError as exc:
            self._error(f"Не удалось прочитать: {exc}", 500)
            return
        if content_type.startswith("text/html") or content_type.startswith("text/css"):
            content_type += "; charset=utf-8"
        self._send(200, body, content_type)

    # --- POST ------------------------------------------------------------

    def do_HEAD(self):  # noqa: N802
        self.do_GET()

    def do_POST(self):  # noqa: N802
        if not self._local_request():
            self._error("Доступ запрещён.", 403)
            return
        path = urlparse(self.path).path
        try:
            data = self._body()
            routes = {
                "/api/scan": self._api_scan,
                "/api/quarantine": self._api_quarantine,
                "/api/quarantine/purge": self._api_quarantine_purge,
                "/api/sort": self._api_sort,
                "/api/undo": self._api_undo,
                "/api/selection": self._api_selection,
                "/api/browse": self._api_browse,
                "/api/open": self._api_open,
                "/api/enhance": self._api_enhance,
                "/api/enhance/cancel": self._api_enhance_cancel,
                "/api/rotate": self._api_rotate,
                "/api/report/activate": self._api_report_activate,
                "/api/settings": self._api_settings,
                "/api/shutdown": self._api_shutdown,
            }
            handler = routes.get(path)
            if not handler:
                self._error("Неизвестная команда", 404)
                return
            handler(data)
        except ValueError as exc:
            self._error(str(exc), 400)
        except RuntimeError as exc:
            self._error(str(exc), 409)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            pass
        except Exception as exc:  # noqa: BLE001
            app_log(f"POST {self.path}: {exc}\n{traceback.format_exc()}")
            self._error(f"Внутренняя ошибка: {exc}", 500)

    # --- API: настройки и файлы ------------------------------------------

    def _api_settings(self, data: dict) -> None:
        with self.app.lock:
            for key in DEFAULTS:
                if key in data and data[key] is not None:
                    self.app.settings[key] = data[key]
            save_settings(self.app.settings)
        self._json({"settings": self.app.settings})

    def _api_browse(self, data: dict) -> None:
        mode = str(data.get("mode") or "dir")
        raw = str(data.get("path") or "").strip()
        if not raw:
            current = Path.home()
        else:
            current = Path(raw).expanduser()
        if current.is_file():
            current = current.parent
        if not current.is_dir():
            while current.parent != current and not current.is_dir():
                current = current.parent
            if not current.is_dir():
                current = Path.home()

        try:
            entries = list(current.iterdir())
        except OSError:
            entries = []

        skip = {"$recycle.bin", "system volume information", "recovery",
                "config.msi", "windows", "windows.old", "program files",
                "program files (x86)", "programdata"}
        dirs, files = [], []
        for entry in entries:
            name = entry.name
            if name.startswith(".") or name.startswith("$"):
                continue
            try:
                if entry.is_dir():
                    if name.lower() in skip:
                        continue
                    dirs.append({"name": name, "path": str(entry)})
                elif mode == "file" and entry.is_file():
                    try:
                        size = entry.stat().st_size
                    except OSError:
                        size = 0
                    files.append({"name": name, "path": str(entry), "size": size})
            except OSError:
                continue

        dirs.sort(key=lambda item: item["name"].lower())
        files.sort(key=lambda item: item["name"].lower())
        drives = []
        if os.name == "nt":
            for letter in string.ascii_uppercase:
                drive = f"{letter}:\\"
                if Path(drive).exists():
                    drives.append(drive)
        else:
            drives = ["/"]

        parent = str(current.parent) if current.parent != current else ""
        self._json({
            "path": str(current),
            "parent": parent,
            "dirs": dirs[:800],
            "files": files[:800],
            "drives": drives,
            "mode": mode,
        })

    def _api_open(self, data: dict) -> None:
        open_in_os(data.get("path") or "")
        self._json({"ok": True})

    def _api_enhance(self, data: dict) -> None:
        raw = str(data.get("path") or "").strip()
        if not raw:
            raise ValueError("Не указан файл для улучшения.")
        root = (self.app.active_report_root
                or str(self.app.settings.get("source") or "")).strip()
        if not root:
            raise ValueError("Сначала откройте отчёт или выполните анализ.")
        source = Path(raw).expanduser().resolve()
        base = Path(root).expanduser().resolve()
        if not source.is_relative_to(base):
            raise ValueError("Улучшать можно только файлы из папки активного отчёта.")
        key = os.path.normcase(str(source))
        replace = bool(data.get("replace"))
        with self.app.enhance_lock:
            state = self.app.load_enhancements()
            existing = state.get(key)
            if isinstance(existing, dict) and not replace:
                improved = Path(str(existing.get("improved") or ""))
                if improved.is_file():
                    result = {
                        "source": str(source),
                        "path": str(improved),
                        "name": improved.name,
                        "mode": existing.get("mode") or "auto",
                        "cached": True,
                    }
                    result["url"] = media_url("image", improved)
                    self._json(result)
                    return
            if replace:
                # Переделываем копию: удаляем прежнюю, чтобы новое имя было
                # тем же <имя>_improved.jpg, а не _improved_2.
                candidates: list[Path] = []
                if isinstance(existing, dict):
                    candidates.append(Path(str(existing.get("improved") or "")))
                try:
                    candidates.extend(source.parent.glob(source.stem + "_improved*.jpg"))
                except OSError:
                    pass
                seen: set[str] = set()
                for cand in candidates:
                    try:
                        resolved = cand.resolve()
                    except OSError:
                        continue
                    if str(resolved).lower() in seen:
                        continue
                    seen.add(str(resolved).lower())
                    try:
                        if (resolved.is_file()
                                and resolved.parent == source.parent
                                and "_improved" in cand.stem):
                            cand.unlink()
                    except OSError as exc:
                        app_log(f"Не удалось удалить прежнюю улучшенную копию {cand}: {exc}")
                if isinstance(existing, dict):
                    state.pop(key, None)
            elif isinstance(existing, dict):
                improved = Path(str(existing.get("improved") or ""))
                if not improved.is_file():
                    state.pop(key, None)
            result = enhance_image(source, str(data.get("mode") or "auto"))
            state[key] = {
                "source": str(source),
                "improved": result["path"],
                "name": result["name"],
                "mode": result["mode"],
                "created": datetime.now().isoformat(timespec="seconds"),
            }
            self.app.save_enhancements(state)
        result["url"] = media_url("image", result["path"])
        result["cached"] = False
        self._json(result)

    def _api_enhance_cancel(self, data: dict) -> None:
        raw = str(data.get("path") or "").strip()
        if not raw:
            raise ValueError("Не указан файл для отмены улучшения.")
        root = (self.app.active_report_root
                or str(self.app.settings.get("source") or "")).strip()
        source = Path(raw).expanduser().resolve()
        if root and not source.is_relative_to(Path(root).expanduser().resolve()):
            raise ValueError("Файл вне папки активного отчёта.")
        key = os.path.normcase(str(source))
        deleted = False
        with self.app.enhance_lock:
            state = self.app.load_enhancements()
            record = state.pop(key, None)
            if record:
                self.app.save_enhancements(state)
        if not isinstance(record, dict):
            # Отчёт мог быть пересоздан: state пуст, но копия лежит рядом.
            try:
                candidates = sorted(
                    source.parent.glob(source.stem + "_improved*.jpg"),
                    key=lambda p: p.stat().st_mtime,
                    reverse=True,
                )
                if candidates:
                    record = {"source": str(source), "improved": str(candidates[0])}
            except OSError:
                pass
        if isinstance(record, dict):
            improved = Path(str(record.get("improved") or ""))
            try:
                if (improved.is_file()
                        and improved.parent.resolve() == source.parent.resolve()
                        and "_improved" in improved.stem):
                    improved.unlink()
                    deleted = True
            except OSError as exc:
                app_log(f"Не удалось удалить улучшенную копию {improved}: {exc}")
        self._json({"cancelled": bool(record), "path": str(source), "deleted": deleted})

    def _api_rotate(self, data: dict) -> None:
        raw = str(data.get("path") or "").strip()
        if not raw:
            raise ValueError("Не указан файл для поворота.")
        root = (self.app.active_report_root
                or str(self.app.settings.get("source") or "")).strip()
        source = Path(raw).expanduser().resolve()
        if root and not source.is_relative_to(Path(root).expanduser().resolve()):
            raise ValueError("Файл вне папки активного отчёта.")
        clockwise = str(data.get("direction") or "cw").lower() != "ccw"
        key = os.path.normcase(str(source))
        improved_path = ""
        with self.app.enhance_lock:
            result = rotate_image(source, clockwise)
            state = self.app.load_enhancements()
            candidates: list[Path] = []
            record = state.get(key)
            if isinstance(record, dict):
                improved = Path(str(record.get("improved") or ""))
                if improved.is_file():
                    candidates.append(improved)
            if not candidates:
                try:
                    found = sorted(
                        source.parent.glob(source.stem + "_improved*.jpg"),
                        key=lambda p: p.stat().st_mtime,
                        reverse=True,
                    )
                    candidates.extend(found[:1])
                except OSError:
                    pass
            for improved in candidates:
                try:
                    if (improved.is_file()
                            and improved.parent.resolve() == source.parent.resolve()):
                        rotate_image(improved, clockwise)
                        improved_path = str(improved)
                        break
                except (OSError, ValueError) as exc:
                    app_log(f"Не удалось повернуть улучшенную копию {improved}: {exc}")
        result["improved"] = improved_path
        result["improved_url"] = (
            media_url("image", Path(improved_path)) if improved_path else ""
        )
        self._json(result)

    def _api_enhancements(self, data: dict) -> None:
        with self.app.enhance_lock:
            state = self.app.load_enhancements()
            items = []
            stale = []
            for key, record in state.items():
                if not isinstance(record, dict):
                    stale.append(key)
                    continue
                improved = Path(str(record.get("improved") or ""))
                if not improved.is_file():
                    stale.append(key)
                    continue
                items.append({
                    "source": record.get("source") or "",
                    "improved": str(improved),
                    "name": improved.name,
                    "url": media_url("image", improved),
                    "mode": record.get("mode") or "auto",
                })
            if stale:
                for key in stale:
                    state.pop(key, None)
                self.app.save_enhancements(state)
            # Если отчёт пересоздали, state мог потеряться, хотя улучшенные копии
            # лежат рядом с оригиналами. Находим их по имени файла.
            try:
                known = {os.path.normcase(str(item.get("source") or "")) for item in items}
                report_dir = str(self.app.active_report_dir or "")
                data_file = Path(report_dir) / "_report" / "data.json"
                if report_dir and data_file.is_file():
                    payload = json.loads(data_file.read_text(encoding="utf-8"))
                    records = [
                        rec for rec in (payload.get("records") or [])
                        if rec.get("kind") != "video" and rec.get("path")
                    ]
                    by_dir: dict[Path, list[dict]] = {}
                    for rec in records:
                        by_dir.setdefault(Path(rec["path"]).parent, []).append(rec)
                    import re as _re
                    for folder, folder_records in by_dir.items():
                        improved_map: dict[str, Path] = {}
                        try:
                            for cand in folder.glob("*_improved*.jpg"):
                                base = _re.sub(r"_improved(?:_\d+)?$", "", cand.stem)
                                current = improved_map.get(base)
                                if current is None or cand.stat().st_mtime > current.stat().st_mtime:
                                    improved_map[base] = cand
                        except OSError:
                            continue
                        if not improved_map:
                            continue
                        for rec in folder_records:
                            src = Path(rec["path"])
                            key = os.path.normcase(str(src))
                            if key in known:
                                continue
                            improved = improved_map.get(src.stem)
                            if not improved or not improved.is_file():
                                continue
                            items.append({
                                "source": str(src),
                                "improved": str(improved),
                                "name": improved.name,
                                "url": media_url("image", improved),
                                "mode": "auto",
                                "inferred": True,
                            })
                            known.add(key)
            except Exception:  # noqa: BLE001
                pass
        self._json({"report_dir": self.app.active_report_dir, "items": items})

    def _api_report_activate(self, data: dict) -> None:
        info = self.app.activate_report(str(data.get("report_dir") or ""))
        self._json({"report": info})

    def _api_shutdown(self, data: dict) -> None:
        self._json({"ok": True})
        threading.Thread(target=self.server.shutdown, daemon=True).start()

    # --- API: выбор из отчёта --------------------------------------------

    def _api_selection(self, data: dict) -> None:
        rows = data.get("rows")
        if not isinstance(rows, list):
            raise ValueError("Некорректный список выбранных файлов.")
        info = self.app.set_selection(rows, str(data.get("report_dir") or ""))
        self._json(info)

    # --- API: анализ ------------------------------------------------------

    def _api_scan(self, data: dict) -> None:
        root = str(data.get("root") or "").strip()
        out = str(data.get("out") or "").strip()
        if not root:
            raise ValueError("Укажите папку с фотографиями.")
        if not out:
            # Как и в интерфейсе: отчёт рядом с папкой фото, <имя>_отчет
            # (для английского интерфейса — <имя>_report).
            out = default_report_dir(root, self.app.settings.get("lang") or "ru")

        def int_value(key, fallback):
            try:
                return int(data.get(key, fallback))
            except (TypeError, ValueError):
                return fallback

        blur = data.get("blur_threshold")
        try:
            blur = float(blur) if blur not in (None, "") else None
        except (TypeError, ValueError):
            blur = None

        jobs = max(1, min(32, int_value("jobs", self.app.settings["jobs"])))
        params = {
            "root": root,
            "out": out,
            "jobs": jobs,
            "near_dup_distance": int_value("near_dup_distance", 6),
            "blur_threshold": blur,
            "tiny_side": int_value("tiny_side", 480),
            "tiny_kb": max(0, int_value("tiny_kb", 0)),
            "screenshot_days": int_value("screenshot_days", 365),
            "messenger_days": int_value("messenger_days", 0),
            "thumbnails": max(0, int_value("thumbnails", 400)),
        }

        with self.app.lock:
            lang = self.app.settings.get("lang") or "ru"
            old_source = str(self.app.settings.get("source") or "")
            current_q = str(self.app.settings.get("quarantine_dir") or "")
            old_auto = bool(old_source) and is_auto_quarantine_dir(current_q, old_source)
            auto_q = auto_quarantine_dir(root, lang)
            if not current_q or old_auto:
                new_q = auto_q
            else:
                new_q = current_q
            self.app.settings.update({
                "source": root,
                "report_dir": out,
                "quarantine_dir": new_q,
                "jobs": jobs,
                "near_dup_distance": params["near_dup_distance"],
                "blur_threshold": "" if blur is None else blur,
                "tiny_side": params["tiny_side"],
                "tiny_kb": params["tiny_kb"],
                "screenshot_days": params["screenshot_days"],
                "messenger_days": params["messenger_days"],
                "thumbnails": params["thumbnails"],
            })
            save_settings(self.app.settings)

        def job():
            result = scan_archive(
                params["root"],
                params["out"],
                jobs=params["jobs"],
                near_dup_distance=params["near_dup_distance"],
                blur_threshold=params["blur_threshold"],
                tiny_side=params["tiny_side"],
                tiny_kb=params["tiny_kb"],
                screenshot_days=params["screenshot_days"],
                messenger_days=params["messenger_days"],
                thumbnails=params["thumbnails"],
                progress=self.app.progress,
                thumb_progress=self.app.progress,
                on_stage=self.app.on_stage,
                log=self.app.log,
            )
            with self.app.lock:
                self.app.active_report_dir = str(result["out"])
                self.app.active_report_root = str(result["root"])
                self.app.settings["report_dir"] = str(result["out"])
                save_settings(self.app.settings)
            self.app.clear_selection()
            return {
                "report": str(result["report"]),
                "out": str(result["out"]),
                "root": str(result["root"]),
                "summary": result["summary"],
                "quarantine": self.app.settings.get("quarantine_dir") or "",
            }

        self.app.run("scan", "Анализ архива", job)
        self._json({"started": True}, 202)

    # --- API: карантин ----------------------------------------------------

    def _quarantine_kwargs(self, data: dict) -> dict:
        mode = str(data.get("mode") or "selection")
        report_dir = str(data.get("report_dir") or "").strip()
        if not report_dir:
            report_dir = str(self.app.settings.get("report_dir") or "")
        if not report_dir:
            raise ValueError("Укажите папку отчёта.")
        mode = mode if mode in {"selection", "safe", "high", "all", "list"} else "selection"

        kwargs: dict = {"report_dir": report_dir}
        if mode == "selection":
            with self.app.lock:
                rows = list(self.app.selection_rows)
                selected_report = self.app.selection_report
                selection_rev = self.app.selection_rev
            if not rows:
                raise ValueError(
                    "В отчёте ничего не выбрано.\n"
                    "Откройте отчёт, отметьте файлы и нажмите «Передать выбор в карантин»."
                )
            if selected_report and Path(selected_report) != Path(report_dir):
                raise ValueError(
                    "Выбор сделан для другого отчёта.\n"
                    f"Выбор: {selected_report}\nУказан: {report_dir}"
                )
            kwargs["rows"] = rows
            kwargs["selection_rev"] = selection_rev
        elif mode == "list":
            list_path = str(data.get("list_path") or "").strip()
            if not list_path:
                raise ValueError("Укажите файл со списком путей (TXT или CSV).")
            kwargs["list_path"] = list_path
        elif mode == "high":
            kwargs["confidence"] = ("high",)
        elif mode == "all":
            kwargs["confidence"] = ("high", "medium", "low")
        else:
            kwargs["confidence"] = ("high", "medium")

        return kwargs, mode

    def _api_quarantine(self, data: dict) -> None:
        apply = bool(data.get("apply"))
        dest = str(data.get("dest") or "").strip()
        if not dest:
            raise ValueError("Укажите папку карантина.")
        kwargs, mode = self._quarantine_kwargs(data)

        with self.app.lock:
            self.app.settings["quarantine_dir"] = dest
            save_settings(self.app.settings)

        if not apply:
            def preview():
                selected = collect_quarantine_selection(
                    kwargs["report_dir"],
                    list_path=kwargs.get("list_path"),
                    rows=kwargs.get("rows"),
                    confidence=kwargs.get("confidence", ("high", "medium")),
                )
                stats = enrich_stats(quarantine_stats(selected))
                samples = [
                    {
                        "name": Path(item["path"]).name,
                        "path": item["path"],
                        "rel": item.get("rel") or "",
                        "reason": item.get("reason") or "manual",
                        "label": REASON_LABELS.get(item.get("reason"), "Выбрано вручную"),
                        "size": int(item.get("size") or 0),
                    }
                    for item in selected[:60]
                ]
                return {"preview": True, "mode": mode, "dest": dest,
                        "stats": stats, "samples": samples,
                        "selection_rev": kwargs.get("selection_rev")}
            self.app.run("quarantine_preview", "Проверка карантина", preview, preview=True)
            self._json({"started": True}, 202)
            return

        if mode == "selection":
            with self.app.lock:
                current_rev = self.app.selection_rev
            preview_rev = data.get("selection_rev")
            if preview_rev is None:
                raise RuntimeError(
                    "Сначала выполните проверку карантина: без неё перенос не запускается."
                )
            if int(preview_rev) != current_rev:
                raise RuntimeError(
                    "Выбор изменился после проверки. Нажмите «Проверить, что попадёт» ещё раз."
                )

        def job():
            result = quarantine_files(
                kwargs["report_dir"],
                dest,
                list_path=kwargs.get("list_path"),
                rows=kwargs.get("rows"),
                confidence=kwargs.get("confidence", ("high", "medium")),
                apply=True,
                progress=self.app.progress,
                on_stage=self.app.on_stage,
                log=self.app.log,
            )
            with self.app.lock:
                self.app.last_manifest = str(result.get("manifest") or "")
            self.app.clear_selection(kwargs["report_dir"])
            return {
                "preview": False,
                "moved": result["moved"],
                "skipped": result["skipped"],
                "missing": result["missing"],
                "errors": result["errors"],
                "empty_dirs": result.get("empty_dirs", 0),
                "manifest": str(result.get("manifest") or ""),
                "dest": str(result["dest"]),
                "stats": enrich_stats(result["stats"]),
            }

        self.app.run("quarantine_apply", "Перенос в карантин", job)
        self._json({"started": True}, 202)

    def _api_quarantine_purge(self, data: dict) -> None:
        apply = bool(data.get("apply"))
        configured = str(self.app.settings.get("quarantine_dir") or "").strip()
        if not configured:
            raise ValueError("Сначала укажите папку карантина и выполните анализ.")
        dest = str(data.get("dest") or configured).strip()
        if Path(dest).expanduser().resolve() != Path(configured).expanduser().resolve():
            raise ValueError(
                "Очистить можно только текущую папку карантина из настроек.\n"
                f"Настроена: {configured}"
            )
        confirm = str(data.get("confirm") or "")
        expected_count = data.get("expected_count")
        expected_bytes = data.get("expected_bytes")

        def job():
            result = quarantine_purge(
                configured,
                apply=apply,
                confirm=confirm,
                expected_count=expected_count,
                expected_bytes=expected_bytes,
                progress=self.app.progress,
                on_stage=self.app.on_stage,
                log=self.app.log,
            )
            if apply:
                with self.app.lock:
                    self.app.last_manifest = ""
                self.app.clear_selection(self.app.active_report_dir)
            return result

        self.app.run("quarantine_purge" if apply else "quarantine_purge_preview",
                     "Удаление из карантина" if apply else "Проверка карантина",
                     job, preview=not apply)
        self._json({"started": True}, 202)

    # --- API: сортировка --------------------------------------------------

    def _api_sort(self, data: dict) -> None:
        root = str(data.get("root") or "").strip()
        dest = str(data.get("dest") or "").strip()
        if not root or not dest:
            raise ValueError("Укажите исходную папку и папку назначения.")
        move = bool(data.get("move"))
        apply = bool(data.get("apply"))

        with self.app.lock:
            self.app.settings["source"] = root
            self.app.settings["sort_dest"] = dest
            self.app.settings["move"] = move
            save_settings(self.app.settings)

        def job():
            result = apply_archive(
                root, dest, move=move, dry_run=not apply, jobs=8,
                progress=self.app.progress, on_stage=self.app.on_stage,
                log=self.app.log,
            )
            counts = result["counts"]
            payload = {
                "preview": not apply,
                "move": move,
                "dest": str(result["dest"]),
                "done": counts["done"],
                "skip": counts["skip"],
                "error": counts["error"],
                "manifest": str(result.get("manifest") or ""),
            }
            with self.app.lock:
                self.app.last_manifest = payload["manifest"]
            return payload

        self.app.run("sort_apply" if apply else "sort_preview",
                     "Сортировка файлов" if apply else "Проверка сортировки", job,
                     preview=not apply)
        self._json({"started": True}, 202)

    # --- API: отмена ------------------------------------------------------

    def _api_undo(self, data: dict) -> None:
        manifest = str(data.get("manifest") or "").strip()
        if not manifest:
            raise ValueError("Укажите файл манифеста (JSON).")
        apply = bool(data.get("apply"))

        def job():
            result = undo_operation(
                manifest, apply=apply, progress=self.app.progress,
                on_stage=self.app.on_stage, log=self.app.log,
            )
            return {
                "preview": not apply,
                "action": result.get("action"),
                "restored": result.get("restored", 0),
                "removed": result.get("removed", 0),
                "conflicts": result.get("conflicts", 0),
                "missing": result.get("missing", 0),
                "errors": result.get("errors", 0),
                "restored_dirs": result.get("restored_dirs", 0),
                "manifest": manifest,
            }

        self.app.run("undo_apply" if apply else "undo_preview",
                     "Отмена операции" if apply else "Проверка отмены", job,
                     preview=not apply)
        self._json({"started": True}, 202)


# ---------------------------------------------------------------------------
# Страница интерфейса
# ---------------------------------------------------------------------------

HTML = r"""<!doctype html>
<html lang="ru">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Photo Sorter — разбор фотоархива</title>
<style>
:root{--bg:#12151a;--panel:#1a1f27;--panel2:#212834;--line:#2d3644;--text:#e8edf5;
--muted:#94a3b8;--accent:#5eead4;--danger:#fb7185;--warn:#fbbf24;--ok:#34d399}
*{box-sizing:border-box}
html,body{height:100%}
body{margin:0;background:var(--bg);color:var(--text);
font:14px/1.45 "Segoe UI",Roboto,Arial,sans-serif}
a{color:var(--accent)}
a:hover{text-decoration:underline}
button{background:var(--panel2);color:var(--text);border:1px solid var(--line);
border-radius:8px;padding:8px 13px;cursor:pointer;font:inherit;white-space:nowrap}
button:hover{border-color:var(--accent)}
button:disabled{opacity:.45;cursor:not-allowed}
button.primary{background:var(--accent);color:#08211d;border-color:var(--accent);font-weight:650}
button.primary:hover{filter:brightness(1.06)}
button.ghost{background:transparent}
button.danger{border-color:#7f1d1d;color:#fecdd3;background:#3f1118}
button.danger:hover{border-color:var(--danger)}
button.tiny{padding:5px 9px;font-size:12px}
input[type=text],input[type=number],select{background:#0b0e12;color:var(--text);
border:1px solid var(--line);border-radius:8px;padding:8px 10px;font:inherit;width:100%}
input:focus,select:focus{outline:none;border-color:var(--accent)}
input[type=radio],input[type=checkbox]{accent-color:var(--accent)}
code{font-family:Consolas,"Cascadia Mono",monospace;background:#0d1117;
border:1px solid var(--line);border-radius:5px;padding:1px 5px;font-size:12.5px}
.muted{color:var(--muted)}
.small{font-size:12px;color:var(--muted)}
.hidden{display:none !important}

.app-header{position:sticky;top:0;z-index:30;background:rgba(18,21,26,.97);
border-bottom:1px solid var(--line);backdrop-filter:blur(6px)}
.app-header .inner{max-width:1500px;margin:0 auto;padding:12px 22px;
display:flex;align-items:center;gap:18px;flex-wrap:wrap}
.brand{display:flex;align-items:baseline;gap:9px;font-size:18px;font-weight:650}
.brand .dot{width:9px;height:9px;border-radius:50%;background:var(--ok);
box-shadow:0 0 8px rgba(52,211,153,.8);align-self:center}
.brand .ver{font-size:11px;color:var(--muted);font-weight:500}
.badge{font-size:12px;color:var(--muted);border:1px solid var(--line);
border-radius:999px;padding:3px 10px;background:var(--panel2)}
.badge.ok{color:#a7f3d0;border-color:#065f46;background:#052e24}
.header-actions{margin-left:auto;display:flex;gap:8px;align-items:center}
select.lang-select{width:auto;padding:6px 8px;font-size:12.5px;border-radius:8px}
nav.tabs{max-width:1500px;margin:0 auto;padding:0 22px 10px;display:flex;
gap:6px;flex-wrap:wrap}
nav.tabs button{background:transparent;border:1px solid transparent;border-radius:8px;
color:var(--muted);padding:7px 13px;font-size:13px}
nav.tabs button:hover{color:var(--text);border-color:var(--line)}
nav.tabs button.active{color:var(--text);background:var(--panel2);
border-color:var(--line);font-weight:600}
main{max-width:1500px;margin:0 auto;padding:20px 22px 70px}
.view{display:none;animation:fade .15s ease}
.view.active{display:block}
@keyframes fade{from{opacity:.4}to{opacity:1}}
h1,h2,h3{margin:0}
h2{font-size:20px;margin-bottom:6px}
h3{font-size:14px;color:var(--accent);margin:16px 0 8px}
.lead{color:var(--muted);margin:0 0 18px;max-width:900px}
.card{background:var(--panel);border:1px solid var(--line);border-radius:14px;
padding:18px 20px;margin-bottom:16px}
.form-grid{display:grid;grid-template-columns:190px 1fr;gap:10px 14px;align-items:center}
.form-grid label{color:var(--muted);font-size:13px}
.path-row{display:flex;gap:8px}
.path-row input{flex:1}
.grid-2{display:grid;grid-template-columns:1fr 1fr;gap:14px}
.grid-3{display:grid;grid-template-columns:repeat(3,1fr);gap:14px}
.field label{display:block;color:var(--muted);font-size:12px;margin-bottom:4px}
.hint{font-size:12px;color:var(--muted)}
.hint.warn{color:var(--warn)}
details.advanced{margin-top:14px;border:1px solid var(--line);border-radius:10px;
background:var(--panel2);padding:0 14px}
details.advanced summary{cursor:pointer;padding:10px 0;color:var(--muted);font-size:13px}
details.advanced[open]{padding-bottom:14px}
.actions{display:flex;gap:9px;flex-wrap:wrap;align-items:center;margin-top:16px}
.actions .spacer{flex:1}
.radio-cards{display:grid;gap:9px;margin:10px 0 4px}
.radio-card{display:flex;gap:10px;align-items:flex-start;border:1px solid var(--line);
border-radius:10px;background:var(--panel2);padding:10px 12px;cursor:pointer}
.radio-card:hover{border-color:#3b4a5f}
.radio-card input{margin-top:3px}
.radio-card b{font-weight:600;font-size:13.5px}
.radio-card .small{display:block;margin-top:2px}
.radio-card.disabled{opacity:.5;cursor:not-allowed}
.radio-card:has(input:checked){border-color:var(--accent);
box-shadow:0 0 0 1px rgba(94,234,212,.25)}
.progress-card{background:var(--panel);border:1px solid var(--line);border-radius:12px;
padding:12px 16px;margin-bottom:16px;position:sticky;top:118px;z-index:20}
.progress-top{display:flex;gap:12px;align-items:center;font-size:13px;margin-bottom:8px;
flex-wrap:wrap}
.progress-top .label{font-weight:600}
.progress-top .count{margin-left:auto;color:var(--muted);font-variant-numeric:tabular-nums}
.track{height:9px;background:#0b0e12;border-radius:999px;overflow:hidden}
.fill{height:100%;width:0;background:linear-gradient(90deg,#2dd4bf,#38bdf8);
border-radius:999px;transition:width .18s ease}
.progress-card.indeterminate .fill{width:35% !important;animation:slide 1.15s infinite ease-in-out}
@keyframes slide{0%{margin-left:-35%}100%{margin-left:100%}}
.progress-card.error{border-color:#7f1d1d}
.progress-card.error .fill{background:var(--danger);width:100% !important;animation:none}
.progress-card.done .fill{background:var(--ok)}
.progress-card details{margin-top:9px}
.progress-card summary{cursor:pointer;color:var(--muted);font-size:12px}
pre.log{max-height:230px;overflow:auto;margin:8px 0 0;background:#0b0e12;
border:1px solid var(--line);border-radius:8px;padding:10px;font-size:11.5px;
color:#cbd5e1;white-space:pre-wrap}
.result{border:1px solid var(--line);border-radius:12px;background:var(--panel2);
padding:14px 16px;margin-top:16px}
.result.ok{border-color:#065f46}
.result.bad{border-color:#7f1d1d}
.result.warn{border-color:#78350f}
.result h3{margin:0 0 10px}
.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:10px;
margin:12px 0}
.stat{background:#0b0e12;border:1px solid var(--line);border-radius:10px;padding:11px 13px}
.stat .v{font-size:20px;font-weight:700}
.stat .l{font-size:11.5px;color:var(--muted);margin-top:2px}
table{width:100%;border-collapse:collapse;font-size:13px}
th,td{text-align:left;padding:7px 9px;border-bottom:1px solid var(--line);
vertical-align:top}
th{color:var(--muted);font-weight:600;font-size:12px}
td.num{text-align:right;white-space:nowrap}
.table-wrap{max-height:320px;overflow:auto;border:1px solid var(--line);
border-radius:9px;margin-top:10px}
.report-frame{width:100%;height:calc(100vh - 265px);min-height:560px;
border:1px solid var(--line);border-radius:12px;background:var(--panel);display:block}
.report-head{display:flex;gap:12px;align-items:center;flex-wrap:wrap;margin-bottom:12px}
.report-head h2{margin:0}
.report-head .actions{margin:0;margin-left:auto}
.empty{border:1px dashed var(--line);border-radius:12px;padding:34px;
text-align:center;color:var(--muted)}
.notice{border-left:3px solid var(--accent);background:rgba(94,234,212,.07);
padding:10px 14px;border-radius:8px;color:#cbd5e1;margin:12px 0}
.notice.warn{border-left-color:var(--warn);background:rgba(251,191,36,.07)}
.manifest-list{display:grid;gap:6px;margin-top:8px}
.manifest-list button{text-align:left;background:#0b0e12;border-color:var(--line);
font-size:12px;padding:7px 10px;overflow:hidden;text-overflow:ellipsis}
.manifest-list button span{color:var(--muted);margin-left:8px}
/* модальное окно выбора папки */
.modal{position:fixed;inset:0;z-index:100;background:rgba(0,0,0,.62);
display:flex;align-items:center;justify-content:center;padding:20px}
.modal-card{width:min(760px,100%);max-height:82vh;background:var(--panel);
border:1px solid var(--line);border-radius:14px;display:flex;flex-direction:column;
padding:18px;box-shadow:0 24px 70px rgba(0,0,0,.55)}
.modal-card h3{margin:0 0 12px;color:var(--text);font-size:16px}
.picker-path{display:flex;gap:8px;margin-bottom:10px}
.picker-path input{flex:1}
.picker-drives{display:flex;gap:6px;flex-wrap:wrap;margin-bottom:10px}
.picker-drives button{padding:4px 10px;font-size:12px}
.picker-list{flex:1;overflow:auto;border:1px solid var(--line);border-radius:10px;
background:#0b0e12;min-height:220px;max-height:46vh}
.picker-row{display:flex;gap:10px;align-items:center;padding:8px 12px;cursor:pointer;
border-bottom:1px solid rgba(45,54,68,.55);font-size:13px}
.picker-row:hover{background:rgba(94,234,212,.08)}
.picker-row .ico{width:18px;text-align:center;opacity:.8}
.picker-row .grow{flex:1;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.picker-row .sz{color:var(--muted);font-size:11.5px}
.modal-actions{display:flex;gap:9px;justify-content:flex-end;margin-top:14px}
/* уведомления */
#toasts{position:fixed;right:18px;bottom:18px;z-index:200;display:flex;
flex-direction:column;gap:8px;max-width:420px}
.toast{background:var(--panel2);border:1px solid var(--line);border-left:3px solid var(--ok);
border-radius:9px;padding:11px 14px;font-size:13px;box-shadow:0 10px 30px rgba(0,0,0,.4);
animation:fade .15s ease}
.toast.err{border-left-color:var(--danger)}
@media(max-width:900px){
  .form-grid{grid-template-columns:1fr}
  .grid-2,.grid-3{grid-template-columns:1fr}
  .app-header .inner{padding:10px 14px}
  nav.tabs,main{padding-left:14px;padding-right:14px}
  .progress-card{position:static}
  .report-frame{height:74vh}
}
</style>
</head>
<body>
<div id="toasts"></div>

<header class="app-header">
  <div class="inner">
    <div class="brand"><span class="dot"></span><span>Photo Sorter</span>
      <span class="ver">v__VERSION__</span></div>
    <span class="badge" id="serverBadge">локальный сервер</span>
    <div class="header-actions">
      <select id="langSelect" class="lang-select" title="Language / Язык">
        <option value="ru">Русский</option>
        <option value="en">English</option>
      </select>
      <button class="ghost" id="btnHelp">Как это работает</button>
      <button class="ghost danger" id="btnExit" title="Остановить локальный сервер Photo Sorter">Остановить программу</button>
    </div>
  </div>
  <nav class="tabs">
    <button data-step="scan" class="active">1. Анализ</button>
    <button data-step="report">2. Отчёт</button>
    <button data-step="quarantine">3. Карантин</button>
    <button data-step="sort">4. Сортировка</button>
    <button data-step="undo">5. Отмена</button>
  </nav>
</header>

<main>
  <div class="progress-card hidden" id="taskCard">
    <div class="progress-top">
      <span class="label" id="taskLabel">Операция</span>
      <span class="muted" id="taskStage"></span>
      <span class="count" id="taskCount"></span>
    </div>
    <div class="track"><div class="fill" id="taskFill"></div></div>
    <details>
      <summary>Журнал операции</summary>
      <pre class="log" id="taskLog"></pre>
    </details>
  </div>

  <section class="view active" id="view-scan">
    <div class="card">
      <h2>Анализ фотоархива</h2>
      <p class="lead">Выберите папку с фотографиями. Photo Sorter найдёт дубли, серии,
      размытые и повреждённые кадры, старые скриншоты и превью. Ничего не удаляется:
      выбранное можно перенести в карантин и вернуть обратно.</p>
      <div class="form-grid">
        <label for="scanRoot">Папка с фотографиями</label>
        <div class="path-row">
          <input type="text" id="scanRoot" placeholder="C:\Users\...\Pictures" autocomplete="off">
          <button type="button" data-pick="scanRoot" data-mode="dir">Обзор…</button>
        </div>
        <label for="scanOut">Папка для отчёта</label>
        <div class="path-row">
          <input type="text" id="scanOut" placeholder="C:\Users\...\Фото_отчет" autocomplete="off">
          <button type="button" data-pick="scanOut" data-mode="dir">Обзор…</button>
        </div>
        <span></span>
        <span class="hint">Отчёт и миниатюры сохраняются здесь. Папка отчёта
        подставляется автоматически как «имя папки с фото» + _отчет, рядом
        с папкой фотографий; её можно изменить. Внутри папки с фотографиями
        отчёт хранить нельзя.</span>
      </div>

      <details class="advanced">
        <summary>Дополнительные настройки</summary>
        <div class="note" style="margin-top:0">Все фотографии анализируются полностью.
        Эти настройки влияют только на то, какие кадры попадут в список кандидатов.</div>
        <div class="grid-3">
          <div class="field"><label for="scanNear">Похожесть снимков</label>
            <select id="scanNear">
              <option value="4">Осторожная — меньше совпадений</option>
              <option value="6" selected>Стандартная</option>
              <option value="10">Агрессивная — больше совпадений</option>
              <option value="14">Максимальная</option>
            </select>
            <span class="hint">Насколько похожими должны быть кадры, чтобы считаться серией.</span>
          </div>
          <div class="field"><label for="scanBlur">Размытые снимки</label>
            <select id="scanBlur">
              <option value="" selected>Авто (рекомендуется)</option>
              <option value="15">Строгая — только явно размытые</option>
              <option value="30">Стандартная</option>
              <option value="50">Чувствительная — больше кадров</option>
            </select>
            <span class="hint">Порог резкости. «Авто» подходит большинству архивов.</span>
          </div>
          <div class="field"><label for="scanTinySide">Миниатюры и превью</label>
            <select id="scanTinySide">
              <option value="0">Не предлагать</option>
              <option value="320">Меньше 320 px</option>
              <option value="480" selected>Меньше 480 px</option>
              <option value="800">Меньше 800 px</option>
            </select>
            <span class="hint">Маленькие картинки-превью не несут ценности для фотоархива.</span>
          </div>
          <div class="field"><label for="scanShots">Старые скриншоты</label>
            <select id="scanShots">
              <option value="0">Не предлагать</option>
              <option value="365" selected>Старше года</option>
              <option value="730">Старше 2 лет</option>
              <option value="1095">Старше 3 лет</option>
            </select>
            <span class="hint">Скриншоты старше выбранного срока попадут в кандидаты.</span>
          </div>
          <div class="field"><label for="scanMsg">Фото из мессенджеров</label>
            <select id="scanMsg">
              <option value="0" selected>Не предлагать</option>
              <option value="365">Старше года</option>
              <option value="730">Старше 2 лет</option>
            </select>
            <span class="hint">Фото, пересланные в WhatsApp/Telegram и т. п.</span>
          </div>
          <div class="field"><label for="scanThumbs">Превью в отчёте</label>
            <select id="scanThumbs">
              <option value="0">Без превью</option>
              <option value="240">Быстро — 240 px</option>
              <option value="400" selected>Обычное — 400 px</option>
              <option value="600">Высокое — 600 px</option>
            </select>
            <span class="hint">Больше превью — удобнее смотреть, но дольше анализ.</span>
          </div>
          <div class="field"><label for="scanJobs">Скорость анализа</label>
            <select id="scanJobs">
              <option value="4">Экономно — 4 потока</option>
              <option value="8" selected>Авто — 8 потоков</option>
              <option value="16">Быстро — 16 потоков (SSD)</option>
            </select>
            <span class="hint">Для обычного диска оставьте «Авто».</span>
          </div>
        </div>
        <input type="hidden" id="scanTinyKb" value="0">
      </details>

      <div class="actions">
        <button type="button" class="primary" id="btnScan" data-run>Проанализировать папку</button>
        <button type="button" class="ghost" id="btnOpenScanReport" disabled>Открыть отчёт</button>
        <button type="button" class="ghost" id="btnOpenScanFolder" disabled>Открыть папку отчёта</button>
      </div>
      <div id="scanResult" class="result hidden"></div>
    </div>
  </section>

  <section class="view" id="view-report">
    <div class="report-head">
      <h2>Отчёт</h2>
      <div class="actions">
        <button type="button" id="btnReportReload">Обновить</button>
        <button type="button" id="btnReportTab">Открыть в новой вкладке</button>
        <button type="button" id="btnReportFolder">Открыть папку отчёта</button>
      </div>
    </div>
    <div class="notice">
      Отметьте лишнее в отчёте и нажмите <b>«Передать выбор в карантин»</b> в его
      верхней панели. В группах дублей можно оставить любой кадр или выбрать всю серию.
      У каждого раздела есть свои кнопки «Выбрать всё / Выбрать надёжные / Инвертировать /
      Снять всё» — они действуют только на этот раздел. Отметки сохраняются
      автоматически: можно закрыть вкладку и продолжить позже. Загрузить ранее
      сохранённый список можно кнопкой «Загрузить список (TXT)» в отчёте.
    </div>
    <div class="empty" id="reportEmpty">Отчёт ещё не создан. Перейдите в раздел
      «1. Анализ» и проанализируйте папку.</div>
    <iframe id="reportFrame" class="report-frame hidden" title="Отчёт Photo Sorter"></iframe>
  </section>

  <section class="view" id="view-quarantine">
    <div class="card">
      <h2>Карантин</h2>
      <p class="lead">Выбранные файлы не удаляются, а переносятся в отдельную папку
      с сохранением структуры. Позже их можно вернуть в разделе «Отмена».</p>
      <div class="form-grid">
        <label for="qReport">Папка отчёта</label>
        <div class="path-row">
          <input type="text" id="qReport" autocomplete="off">
          <button type="button" data-pick="qReport" data-mode="dir">Обзор…</button>
        </div>
        <label for="qDest">Куда перенести (карантин)</label>
        <div class="path-row">
          <input type="text" id="qDest" placeholder="D:\Фото_карантин" autocomplete="off">
          <button type="button" data-pick="qDest" data-mode="dir">Обзор…</button>
        </div>
      </div>

      <h3>Что переносить</h3>
      <div class="radio-cards" id="qModes">
        <label class="radio-card" id="qModeSelectionCard">
          <input type="radio" name="qMode" value="selection" checked>
          <span><b>Выбранное в отчёте</b>
            <span class="small" id="qSelectionNote">Сейчас выбрано: 0 файлов</span></span>
        </label>
        <label class="radio-card">
          <input type="radio" name="qMode" value="safe">
          <span><b>Надёжные и средние</b>
            <span class="small">Все кандидаты с надёжностью high и medium</span></span>
        </label>
        <label class="radio-card">
          <input type="radio" name="qMode" value="high">
          <span><b>Только надёжные</b>
            <span class="small">Кандидаты, в которых эвристика уверена (high)</span></span>
        </label>
        <label class="radio-card">
          <input type="radio" name="qMode" value="all">
          <span><b>Все кандидаты</b>
            <span class="small">Включая low — проверьте список перед переносом</span></span>
        </label>
        <label class="radio-card">
          <input type="radio" name="qMode" value="list">
          <span><b>Список из файла</b>
            <span class="small">TXT или CSV с путями, например delete_list.txt</span></span>
        </label>
      </div>
      <div class="path-row hidden" id="qListRow" style="margin-top:8px">
        <input type="text" id="qList" placeholder="C:\Users\...\delete_list.txt" autocomplete="off">
        <button type="button" data-pick="qList" data-mode="file">Выбрать файл…</button>
      </div>

      <div class="actions">
        <button type="button" class="primary" id="btnQPreview" data-run>Проверить, что попадёт</button>
        <button type="button" class="danger" id="btnQApply" disabled>Перенести в карантин</button>
      </div>
      <div class="hint" style="margin-top:9px">Сначала нажмите «Проверить» — кнопка
      переноса включится только после проверки с этими же настройками.</div>
      <div id="qResult" class="result hidden"></div>
    </div>

    <div class="card" id="purgeCard">
      <h2>Очистка карантина</h2>
      <p class="lead">Когда всё нужное возвращено из карантина, его можно
      очистить навсегда. Это освобождает место, но отменить очистку уже нельзя.</p>
      <div class="hint warn">Сначала проверьте содержимое. Кнопка удаления включится
      только после проверки и ввода слова <b>УДАЛИТЬ</b>.</div>
      <div class="actions">
        <button type="button" class="danger" id="btnPurgePreview" data-run>Проверить карантин</button>
        <button type="button" class="danger" id="btnPurgeApply" disabled>Удалить навсегда</button>
      </div>
      <div class="path-row hidden" id="purgeConfirmRow" style="margin-top:10px">
        <input type="text" id="purgeConfirm" placeholder="Введите УДАЛИТЬ" autocomplete="off">
      </div>
      <div id="purgeResult" class="result hidden"></div>
    </div>
  </section>

  <section class="view" id="view-sort">
    <div class="card">
      <h2>Сортировка по категориям и годам</h2>
      <p class="lead">Файлы раскладываются по папкам: тип (Фото, Видео, Скриншоты,
      Мессенджеры, Документы), год и месяц. По умолчанию файлы копируются —
      оригиналы остаются на месте.</p>
      <div class="form-grid">
        <label for="sortRoot">Откуда</label>
        <div class="path-row">
          <input type="text" id="sortRoot" autocomplete="off">
          <button type="button" data-pick="sortRoot" data-mode="dir">Обзор…</button>
        </div>
        <label for="sortDest">Куда</label>
        <div class="path-row">
          <input type="text" id="sortDest" placeholder="D:\Фото_отсортировано" autocomplete="off">
          <button type="button" data-pick="sortDest" data-mode="dir">Обзор…</button>
        </div>
      </div>
      <h3>Режим</h3>
      <div class="radio-cards">
        <label class="radio-card">
          <input type="radio" name="sortMode" value="copy" checked>
          <span><b>Копировать</b><span class="small">Безопасно: исходные файлы остаются</span></span>
        </label>
        <label class="radio-card">
          <input type="radio" name="sortMode" value="move">
          <span><b>Переместить</b><span class="small">Исходные файлы будут перенесены
          в новую структуру (откат — в разделе «Отмена»)</span></span>
        </label>
      </div>
      <div class="actions">
        <button type="button" class="primary" id="btnSortPreview" data-run>Проверить план</button>
        <button type="button" id="btnSortApply" disabled>Разложить файлы</button>
      </div>
      <div class="hint" style="margin-top:9px">Кнопка запуска включится после проверки плана.</div>
      <div id="sortResult" class="result hidden"></div>
    </div>
  </section>

  <section class="view" id="view-undo">
    <div class="card">
      <h2>Отмена операции</h2>
      <p class="lead">Верните файлы из карантина или отмените копирование/перемещение
      по манифесту операции. Сначала выполняется проверка, затем откат.</p>
      <div class="form-grid">
        <label for="undoManifest">Манифест (JSON)</label>
        <div class="path-row">
          <input type="text" id="undoManifest" placeholder="D:\Фото_карантин\undo_....json" autocomplete="off">
          <button type="button" data-pick="undoManifest" data-mode="file">Выбрать файл…</button>
        </div>
      </div>
      <div id="recentManifests" class="manifest-list"></div>
      <div class="actions">
        <button type="button" class="primary" id="btnUndoPreview" data-run>Проверить откат</button>
        <button type="button" id="btnUndoApply" disabled>Выполнить отмену</button>
      </div>
      <div class="hint" style="margin-top:9px">Кнопка отмены включится после проверки
      выбранного манифеста.</div>
      <div id="undoResult" class="result hidden"></div>
    </div>
  </section>
</main>

<!-- выбор папки/файла -->
<div class="modal hidden" id="picker">
  <div class="modal-card">
    <h3 id="pickerTitle">Выбор папки</h3>
    <div class="picker-path">
      <input type="text" id="pickPath" autocomplete="off">
      <button type="button" id="pickGo">Перейти</button>
    </div>
    <div class="picker-drives" id="pickDrives"></div>
    <div class="picker-list" id="pickList"></div>
    <div class="modal-actions">
      <button type="button" id="pickCancel">Отмена</button>
      <button type="button" class="primary" id="pickChoose">Выбрать эту папку</button>
    </div>
  </div>
</div>

<script>
__I18N_JS__
const $ = s => document.querySelector(s);
const $$ = s => [...document.querySelectorAll(s)];
const fmtBytes = n => {
  n = Number(n||0);
  if(n < 1024) return n + ' Б';
  const units = ['КБ','МБ','ГБ','ТБ'];
  let v = n/1024, i = 0;
  while(v >= 1024 && i < units.length-1){ v /= 1024; i++; }
  return String(v >= 10 ? Math.round(v) : v.toFixed(1)).replace('.', ',') + ' ' + units[i];
};
const esc = v => String(v==null?'':v).replace(/[&<>"']/g, c => (
  {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const num = id => {
  const v = $('#'+id).value.trim();
  return v === '' ? 0 : Number(v);
};
const PAGE_VERSION = ((document.querySelector('.brand .ver') || {}).textContent || '')
  .replace(/^v/, '').trim();

let LANG = (localStorage.getItem('ps_lang') === 'en') ? 'en' : 'ru';
PS_I18N_ENABLED = (LANG === 'en');
function translateUI(){
  PS_I18N_ENABLED = (LANG === 'en');
  if(LANG === 'en') psTranslateTree(document.body);
}
function setLang(lang){
  LANG = lang === 'en' ? 'en' : 'ru';
  localStorage.setItem('ps_lang', LANG);
  document.documentElement.lang = LANG;
  try {
    api('/api/settings', {lang: LANG}).catch(() => {}).finally(() => location.reload());
  } catch(e) { location.reload(); }
}

let ST = null;
let firstState = true;
let handledKey = null;
let qPreviewFor = null;
let qPreviewSelectionRev = null;
let purgePreviewFor = null;
let purgePreviewData = null;
let sPreviewFor = null;
let uPreviewFor = null;
let reportLoadedFor = '';
let pickerTarget = null;
let pickerMode = 'dir';
let pickerCurrent = '';
let lastLogText = '';

function toast(message, isError){
  const el = document.createElement('div');
  el.className = 'toast' + (isError ? ' err' : '');
  el.textContent = psTranslate(message);
  $('#toasts').appendChild(el);
  setTimeout(()=>el.remove(), 6000);
}

async function api(path, body){
  const res = await fetch(path, {
    method: 'POST',
    headers: {'Content-Type': 'application/json'},
    body: JSON.stringify(body || {})
  });
  const text = await res.text();
  let data = null;
  try { data = text ? JSON.parse(text) : null; } catch(e) { data = null; }
  if(!res.ok) throw new Error((data && data.error) || text || ('HTTP ' + res.status));
  return data;
}

async function fetchState(){
  const res = await fetch('/api/state', {cache: 'no-store'});
  if(!res.ok) throw new Error('Сервер недоступен');
  return res.json();
}

/* ---------- навигация ---------- */
function navigate(step){
  $$('nav.tabs button').forEach(b => b.classList.toggle('active', b.dataset.step === step));
  $$('.view').forEach(v => v.classList.toggle('active', v.id === 'view-' + step));
  if(step === 'report') ensureReportFrame();
  window.scrollTo({top: 0, behavior: 'smooth'});
}

/* ---------- заполнение форм ---------- */
function setSelectNumber(id, value){
  const el = $('#' + id);
  if(!el) return;
  const raw = value == null ? '' : String(value);
  if([...el.options].some(o => o.value === raw)){ el.value = raw; return; }
  const wanted = Number(value);
  if(!Number.isFinite(wanted)){ el.selectedIndex = 0; return; }
  let best = null, bestDiff = Infinity;
  [...el.options].forEach(o => {
    const n = Number(o.value);
    if(!Number.isFinite(n)) return;
    const diff = Math.abs(n - wanted);
    if(diff < bestDiff){ best = o.value; bestDiff = diff; }
  });
  if(raw !== '' && ![...el.options].some(o => o.value === raw)){
    const custom = document.createElement('option');
    custom.value = raw;
    custom.textContent = (LANG === 'en' ? 'Other' : 'Другое') + ' (' + raw + ')';
    el.appendChild(custom);
    el.value = raw;
  } else if(best !== null) el.value = best;
}

function reportSuffix(){
  return LANG === 'en' ? '_report' : '_отчет';
}
function defaultReportDir(source){
  const src=String(source||'').trim().replace(/[\\\/]+$/,'');
  if(!src) return '';
  const match=src.match(/^(.*)[\\\/]([^\\\/]+)$/);
  if(!match) return '';
  const sep=src.lastIndexOf('/')>src.lastIndexOf('\\')?'/':'\\';
  return match[1]+sep+match[2]+reportSuffix();
}
function isAutoReport(source, report){
  const s=String(source||'').trim().replace(/[\\\/]+$/,'');
  const r=String(report||'').trim().replace(/[\\\/]+$/,'');
  if(!s||!r) return false;
  if(r===defaultReportDir(s)) return true;
  const ms=s.match(/^(.*)[\\\/]([^\\\/]+)$/);
  const mr=r.match(/^(.*)[\\\/]([^\\\/]+)$/);
  if(!ms||!mr||mr[1]!==ms[1]||mr[2].indexOf(ms[2])!==0) return false;
  const tail=mr[2].slice(ms[2].length).toLowerCase();
  return ['_отчет','_отчёт','_отчеты','_разбор','_report'].includes(tail);
}
function autoFillReportDir(){
  const rootEl=$('#scanRoot');
  const outEl=$('#scanOut');
  if(!rootEl||!outEl) return;
  const auto=outEl.dataset.auto==='1';
  if(outEl.value.trim() && !auto) return;
  const value=defaultReportDir(rootEl.value);
  if(value){
    outEl.value=value;
    outEl.dataset.auto='1';
  }else if(auto){
    outEl.value='';
    delete outEl.dataset.auto;
  }
}
function fillForm(s){
  if(!s) return;
  if(!localStorage.getItem('ps_lang') && s.lang){
    LANG = s.lang === 'en' ? 'en' : 'ru';
  }
  PS_I18N_ENABLED = (LANG === 'en');
  $('#langSelect').value = LANG;
  document.documentElement.lang = LANG;
  $('#scanRoot').value = s.source || '';
  $('#scanOut').value = s.report_dir || '';
  if(s.report_dir && isAutoReport(s.source, s.report_dir)){
    $('#scanOut').dataset.auto = '1';
  }else{
    delete $('#scanOut').dataset.auto;
  }
  setSelectNumber('scanJobs', s.jobs ?? 8);
  setSelectNumber('scanNear', s.near_dup_distance ?? 6);
  setSelectNumber('scanBlur', s.blur_threshold ?? '');
  setSelectNumber('scanTinySide', s.tiny_side ?? 480);
  setSelectNumber('scanShots', s.screenshot_days ?? 365);
  setSelectNumber('scanMsg', s.messenger_days ?? 0);
  setSelectNumber('scanThumbs', s.thumbnails ?? 400);
  $('#scanTinyKb').value = 0;
  $('#qReport').value = s.report_dir || '';
  $('#qDest').value = s.quarantine_dir || '';
  $('#sortRoot').value = s.source || '';
  $('#sortDest').value = s.sort_dest || '';
  const move = !!s.move;
  $$('input[name=sortMode]').forEach(r => r.checked = (r.value === 'move') === move);
}

/* ---------- состояние сервера и задача ---------- */
function setServer(ok){
  const el = $('#serverBadge');
  el.textContent = ok ? 'локальный сервер' : 'нет связи с сервером';
  el.classList.toggle('ok', ok);
}

function taskKey(t){
  return t && t.started ? (t.kind + '|' + t.started) : '';
}

function renderTask(t){
  const card = $('#taskCard');
  if(!t || (!t.started && !t.running)){
    card.classList.add('hidden');
    return;
  }
  card.classList.remove('hidden', 'error', 'done', 'indeterminate');
  const running = !!t.running;
  const pct = t.total > 0 ? Math.min(100, Math.round(t.done / t.total * 100)) : 0;
  $('#taskLabel').textContent = t.label || 'Операция';
  $('#taskStage').textContent = t.stage || (running ? 'выполняется…' : '');
  $('#taskCount').textContent = t.total > 0
    ? `${t.done} / ${t.total} (${pct}%)`
    : (running ? '' : '');
  const fill = $('#taskFill');
  if(t.error){
    card.classList.add('error');
    fill.style.width = '100%';
  } else if(running){
    if(t.total > 0){
      fill.style.width = pct + '%';
    } else {
      card.classList.add('indeterminate');
    }
  } else {
    card.classList.add('done');
    fill.style.width = '100%';
  }
  $$('[data-run]').forEach(b => { b.disabled = running; });
  if(!running) updateApplyGates();
}

function renderLogs(lines){
  const text = (lines || []).slice(-120).join('\n');
  if(text === lastLogText) return;
  lastLogText = text;
  const box = $('#taskLog');
  box.textContent = text;
  box.scrollTop = box.scrollHeight;
}

function updateSelectionUI(selection){
  const count = selection ? Number(selection.count || 0) : 0;
  if(ST && selection){
    ST.selection = {
      count: count,
      bytes: Number(selection.bytes || 0),
      rev: selection.rev != null
        ? Number(selection.rev)
        : Number((ST.selection && ST.selection.rev) || 0)
    };
  }
  $('#qSelectionNote').textContent = count
    ? `Сейчас выбрано: ${count} файл(ов), ${fmtBytes(selection.bytes)}`
    : 'Пока ничего не выбрано — отметьте файлы в отчёте';
  const card = $('#qModeSelectionCard');
  card.classList.toggle('disabled', count === 0);
  updateApplyGates();
  translateUI();
}

function updateRecentManifests(items){
  const box = $('#recentManifests');
  if(!items || !items.length){
    box.innerHTML = '<div class="small">Последние манифесты появятся здесь после операций.</div>';
    return;
  }
  box.innerHTML = items.map(item => (
    `<button type="button" data-manifest="${esc(item.path)}">${esc(item.name)}` +
    `<span>${esc(item.mtime)} · ${fmtBytes(item.size)}</span></button>`
  )).join('');
}

function applyReport(info, force){
  if(!info || !info.exists){
    $('#reportFrame').classList.add('hidden');
    $('#reportEmpty').classList.remove('hidden');
    $('#btnOpenScanReport').disabled = true;
    reportLoadedFor = '';
    return;
  }
  $('#reportEmpty').classList.add('hidden');
  const frame = $('#reportFrame');
  frame.classList.remove('hidden');
  $('#btnOpenScanReport').disabled = false;
  if(force || reportLoadedFor !== info.dir){
    reportLoadedFor = info.dir;
    frame.src = '/report/?t=' + Date.now() + '&lang=' + LANG;
  }
}

function ensureReportFrame(){
  if(ST && ST.active_report && ST.active_report.exists){
    applyReport(ST.active_report, false);
  }
}

async function poll(initial){
  let st;
  try {
    st = await fetchState();
  } catch(e) {
    setServer(false);
    return;
  }
  setServer(true);
  const previous = ST;
  ST = st;
  if(st.version && PAGE_VERSION && st.version !== PAGE_VERSION){
    const key = 'ps_reloaded_' + st.version;
    if(!sessionStorage.getItem(key)){
      sessionStorage.setItem(key, '1');
      location.reload();
      return;
    }
  }
  renderTask(st.task);
  renderLogs(st.log);
  updateSelectionUI(st.selection);
  updateApplyGates();

  if(initial){
    fillForm(st.settings);
    autoFillReportDir();
    applyReport(st.active_report, false);
    updateRecentManifests(st.recent_manifests);
    if(st.settings && st.settings.report_dir){
      $('#qReport').value = st.settings.report_dir;
    }
  } else if(previous && previous.active_report &&
            previous.active_report.dir !== (st.active_report || {}).dir){
    applyReport(st.active_report, true);
  }

  if(!initial){
    updateRecentManifests(st.recent_manifests);
  }

  if(st.task && !st.task.running && st.task.finished){
    const key = taskKey(st.task);
    if(key && key !== handledKey){
      handledKey = key;
      if(!initial) handleFinished(st.task);
      else renderPersisted(st.task);
    }
  }
  if(initial) firstState = false;
  translateUI();
}

/* ---------- результаты операций ---------- */
function statCards(items){
  return '<div class="cards">' + items.map(([v,l]) => (
    `<div class="stat"><div class="v">${esc(v)}</div><div class="l">${esc(l)}</div></div>`
  )).join('') + '</div>';
}

function renderPersisted(t){
  if(t.error) return;
  if(!t.result) return;
  routeResult(t, true);
}

function handleFinished(t){
  if(t.error){
    toast(t.error, true);
    const target = mapKindToResult(t.kind);
    if(target) showResult(target, `<h3>Не удалось выполнить</h3>` +
      `<div class="notice warn">${esc(t.error)}</div>`, 'bad');
    return;
  }
  if(t.result) routeResult(t, false);
  poll(false);
}

function mapKindToResult(kind){
  if(kind === 'scan') return 'scanResult';
  if(kind && kind.startsWith('quarantine_purge')) return 'purgeResult';
  if(kind && kind.startsWith('quarantine')) return 'qResult';
  if(kind && kind.startsWith('sort')) return 'sortResult';
  if(kind && kind.startsWith('undo')) return 'undoResult';
  return null;
}

function showResult(id, html, kind){
  const box = $('#' + id);
  if(!box) return;
  box.className = 'result' + (kind ? ' ' + kind : '');
  box.innerHTML = html;
  box.classList.remove('hidden');
  translateUI();
}

function routeResult(t, silent){
  const r = t.result;
  if(t.kind === 'scan') return renderScan(r, silent);
  if(t.kind === 'quarantine_preview') return renderQuarantinePreview(r);
  if(t.kind === 'quarantine_apply'){ const out = renderQuarantineApply(r); reloadReport(); return out; }
  if(t.kind === 'quarantine_purge_preview') return renderPurgePreview(r);
  if(t.kind === 'quarantine_purge'){ const out = renderPurgeApply(r); reloadReport(); return out; }
  if(t.kind === 'sort_preview') return renderSort(r, true);
  if(t.kind === 'sort_apply') return renderSort(r, false);
  if(t.kind === 'undo_preview') return renderUndo(r, true);
  if(t.kind === 'undo_apply'){ const out = renderUndo(r, false); reloadReport(); return out; }
}

function reloadReport(){
  const frame = $('#reportFrame');
  if(frame && !frame.classList.contains('hidden')){
    frame.src = '/report/?t=' + Date.now() + '&lang=' + LANG;
  }
}

function renderScan(r, silent){
  const s = r.summary || {};
  const html =
    `<h3>Анализ завершён</h3>` +
    statCards([
      [s.total ?? 0, 'файлов'],
      [fmtBytes(s.bytes), 'общий объём'],
      [s.dup_groups ?? 0, 'групп дублей/серий'],
      [s.dup_extra ?? 0, 'лишних копий'],
      [s.suggestions ?? 0, 'кандидатов'],
      [fmtBytes(s.savings), 'можно освободить'],
    ]) +
    `<div class="small">Отчёт: <code>${esc(r.report)}</code></div>`;
  showResult('scanResult', html, 'ok');
  $('#btnOpenScanFolder').disabled = false;
  $('#scanOut').value = r.out || $('#scanOut').value;
  $('#qReport').value = r.out || $('#qReport').value;
  if(r.quarantine) $('#qDest').value = r.quarantine;
  if(!silent){
    loadReport(r.out);
    navigate('report');
    toast('Анализ завершён. Проверьте отчёт и отметьте лишнее.');
  }
}

async function loadReport(dir){
  try {
    const res = await api('/api/report/activate', {report_dir: dir});
    if(ST) ST.active_report = res.report;
    applyReport(res.report, true);
  } catch(e) {
    toast(e.message, true);
  }
}

function renderQuarantinePreview(r){
  const s = r.stats || {};
  const rows = (s.reasons || []).map(x => (
    `<tr><td>${esc(x.label)}</td><td class="num">${x.count}</td>` +
    `<td class="num">${fmtBytes(x.bytes)}</td></tr>`
  )).join('');
  const samples = (r.samples || []).map(x => (
    `<tr><td>${esc(x.rel || x.name)}</td><td>${esc(x.label)}</td>` +
    `<td class="num">${fmtBytes(x.size)}</td></tr>`
  )).join('');
  let html = `<h3>Проверка: будет перенесено ${s.total || 0} файл(ов), ${fmtBytes(s.bytes)}</h3>`;
  if(!s.total){
    html += `<div class="notice warn">Ничего не найдено по выбранному условию.
      Проверьте папку отчёта или выберите другой вариант.</div>`;
  } else {
    html += `<table><tr><th>Причина</th><th class="num">Файлов</th>` +
      `<th class="num">Объём</th></tr>${rows}</table>`;
    if(samples){
      html += `<div class="small" style="margin-top:12px">Первые файлы списка:</div>` +
        `<div class="table-wrap"><table><tr><th>Файл</th><th>Причина</th>` +
        `<th class="num">Размер</th></tr>${samples}</table></div>`;
    }
    html += `<div class="small" style="margin-top:10px">Папка карантина:
      <code>${esc(r.dest)}</code></div>`;
  }
  showResult('qResult', html, s.total ? 'ok' : 'bad');
  if(s.total){
    qPreviewSelectionRev = r.selection_rev != null ? Number(r.selection_rev) : null;
    if(qPreviewSelectionRev != null && ST && ST.selection){
      ST.selection.rev = qPreviewSelectionRev;
    }
    qPreviewFor = qSig(qPreviewSelectionRev != null ? qPreviewSelectionRev : undefined);
    toast('Проверка готова: ' + s.total + ' файл(ов). Можно переносить.');
  } else {
    qPreviewFor = null;
    qPreviewSelectionRev = null;
  }
  updateApplyGates();
}

function renderQuarantineApply(r){
  const html =
    `<h3>Готово: перенесено в карантин ${r.moved || 0} файл(ов)</h3>` +
    statCards([
      [r.moved || 0, 'перенесено'],
      [r.skipped || 0, 'пропущено (уже есть)'],
      [r.missing || 0, 'не найдено'],
      [r.errors || 0, 'ошибок'],
      [r.empty_dirs || 0, 'пустых папок'],
    ]) +
    `<div class="small">Карантин: <code>${esc(r.dest)}</code></div>` +
    (r.manifest
      ? `<div class="small" style="margin-top:6px">Манифест для отмены:
         <code>${esc(r.manifest)}</code></div>` +
        `<div class="actions"><button type="button" class="ghost" id="btnQToUndo">Перейти к отмене</button></div>`
      : '');
  showResult('qResult', html, 'ok');
  if(r.manifest){
    $('#undoManifest').value = r.manifest;
    const btn = $('#btnQToUndo');
    if(btn) btn.onclick = () => { navigate('undo'); uPreviewFor = null; updateApplyGates(); };
  }
  qPreviewFor = null;
  qPreviewSelectionRev = null;
  updateApplyGates();
  if(r.manifest) toast('Файлы в карантине. Вернуть их можно в разделе «Отмена».');
}

function renderPurgePreview(r){
  const total = Number(r.total || 0);
  const bytes = Number(r.bytes || 0);
  const html =
    `<h3>В карантине: ${total} файл(ов), ${fmtBytes(bytes)}</h3>` +
    statCards([
      [total, 'файлов'],
      [fmtBytes(bytes), 'объём'],
      [r.manifests || 0, 'манифестов'],
    ]) +
    `<div class="notice warn">Это окончательное удаление: вернуть файлы будет нельзя.
     Убедитесь, что всё нужное уже восстановлено в разделе «Отмена».</div>` +
    `<div class="small">Папка: <code>${esc(r.dest)}</code></div>`;
  showResult('purgeResult', html, total ? 'warn' : 'bad');
  purgePreviewData = {total, bytes, dest: r.dest};
  purgePreviewFor = total ? pSig() : null;
  $('#purgeConfirmRow').classList.toggle('hidden', !total);
  $('#purgeConfirm').value = '';
  updateApplyGates();
  if(total){
    toast('Проверка готова. Введите УДАЛИТЬ, чтобы очистить карантин.');
  } else {
    toast('В карантине нет файлов.', true);
  }
}

function renderPurgeApply(r){
  const html =
    `<h3>Карантин очищен: удалено ${r.deleted || 0} файл(ов)</h3>` +
    statCards([
      [r.deleted || 0, 'удалено'],
      [r.errors || 0, 'ошибок'],
      [fmtBytes(r.bytes), 'освобождено'],
    ]) +
    `<div class="small">Папка: <code>${esc(r.dest)}</code></div>` +
    `<div class="small" style="margin-top:6px">Отмена этой операции невозможна.</div>`;
  showResult('purgeResult', html, r.errors ? 'bad' : 'ok');
  purgePreviewFor = null;
  purgePreviewData = null;
  $('#purgeConfirmRow').classList.add('hidden');
  $('#purgeConfirm').value = '';
  updateApplyGates();
  toast('Карантин очищен навсегда.');
}

function renderSort(r, preview){
  const html =
    `<h3>${preview ? 'План сортировки' : 'Сортировка выполнена'}</h3>` +
    statCards([
      [r.done || 0, preview ? 'будет обработано' : 'обработано'],
      [r.skip || 0, 'пропущено (уже есть)'],
      [r.error || 0, 'ошибок'],
      [r.move ? 'перемещение' : 'копирование', 'режим'],
    ]) +
    `<div class="small">Назначение: <code>${esc(r.dest)}</code></div>` +
    (r.manifest
      ? `<div class="small" style="margin-top:6px">Манифест: <code>${esc(r.manifest)}</code></div>` +
        `<div class="actions"><button type="button" class="ghost" id="btnSortToUndo">Перейти к отмене</button></div>`
      : '');
  showResult('sortResult', html, 'ok');
  if(preview){
    sPreviewFor = sSig();
    toast('План готов: ' + (r.done || 0) + ' файл(ов).');
  } else {
    sPreviewFor = null;
    if(r.manifest){
      $('#undoManifest').value = r.manifest;
      const btn = $('#btnSortToUndo');
      if(btn) btn.onclick = () => { navigate('undo'); uPreviewFor = null; updateApplyGates(); };
    }
    toast('Сортировка завершена.');
  }
  updateApplyGates();
}

function renderUndo(r, preview){
  const action = r.action || '';
  const isCopy = action === 'copy';
  const mainValue = isCopy ? (r.removed || 0) : (r.restored || 0);
  const mainLabel = isCopy
    ? (preview ? 'будет удалено копий' : 'удалено копий')
    : (preview ? 'будет возвращено' : 'возвращено');
  const html =
    `<h3>${preview ? 'Проверка отмены' : 'Отмена выполнена'}</h3>` +
    statCards([
      [mainValue, mainLabel],
      [r.conflicts || 0, 'конфликтов'],
      [r.missing || 0, 'нет файлов'],
      [r.errors || 0, 'ошибок'],
    ]) +
    `<div class="small">Тип операции: <code>${esc(action)}</code></div>` +
    `<div class="small" style="margin-top:6px">Манифест: <code>${esc(r.manifest)}</code></div>`;
  showResult('undoResult', html, 'ok');
  if(preview){
    uPreviewFor = uSig();
    toast('Проверка отката готова.');
  } else {
    uPreviewFor = null;
    toast('Отмена выполнена.');
  }
  updateApplyGates();
}

/* ---------- подписи настроек для гейтов ---------- */
function qMode(){
  const el = $('input[name=qMode]:checked');
  return el ? el.value : 'selection';
}
function qSig(revOverride){
  const selRev = revOverride != null
    ? Number(revOverride)
    : ((ST && ST.selection && ST.selection.rev) || 0);
  return JSON.stringify([$('#qReport').value.trim(), $('#qDest').value.trim(),
    qMode(), $('#qList').value.trim(), qMode() === 'selection' ? selRev : 0]);
}
function sSig(){
  const mode = $('input[name=sortMode]:checked');
  return JSON.stringify([$('#sortRoot').value.trim(), $('#sortDest').value.trim(),
    mode ? mode.value : 'copy']);
}
function pSig(data){
  const d = data || purgePreviewData || {};
  return JSON.stringify([$('#qDest').value.trim(), d.total ?? null, d.bytes ?? null]);
}
function uSig(){
  return $('#undoManifest').value.trim();
}
function updateApplyGates(){
  const running = !!(ST && ST.task && ST.task.running);
  $('#btnQApply').disabled = running || !qPreviewFor || qPreviewFor !== qSig();
  $('#btnSortApply').disabled = running || !sPreviewFor || sPreviewFor !== sSig();
  $('#btnUndoApply').disabled = running || !uPreviewFor || uPreviewFor !== uSig();
  const purgeToken = ($('#purgeConfirm').value || '').trim().toUpperCase();
  const purgeReady = !!(purgePreviewFor && purgePreviewFor === pSig()
    && purgePreviewData && purgePreviewData.total > 0
    && purgeToken === 'УДАЛИТЬ');
  $('#btnPurgeApply').disabled = running || !purgeReady;
  const qSel = $('#qModeSelectionCard');
  const selCount = ST && ST.selection ? Number(ST.selection.count || 0) : 0;
  qSel.classList.toggle('disabled', selCount === 0);
}

function invalidatePreviews(){
  qPreviewFor = null;
  qPreviewSelectionRev = null;
  purgePreviewFor = null;
  purgePreviewData = null;
  sPreviewFor = null;
  uPreviewFor = null;
  updateApplyGates();
}

/* ---------- действия ---------- */
async function startScan(){
  const root = $('#scanRoot').value.trim();
  const out = $('#scanOut').value.trim();
  if(!root || !out){ toast('Укажите папку с фото и папку отчёта.', true); return; }
  try {
    await api('/api/scan', {
      root, out,
      jobs: num('scanJobs') || 8,
      near_dup_distance: num('scanNear'),
      blur_threshold: $('#scanBlur').value.trim(),
      tiny_side: num('scanTinySide'),
      tiny_kb: num('scanTinyKb'),
      screenshot_days: num('scanShots'),
      messenger_days: num('scanMsg'),
      thumbnails: num('scanThumbs'),
    });
    toast('Анализ запущен.');
    qPreviewFor = null;
    poll(false);
  } catch(e) { toast(e.message, true); }
}

async function runQuarantine(apply){
  const dest = $('#qDest').value.trim();
  const report = $('#qReport').value.trim();
  if(!report || !dest){ toast('Укажите папку отчёта и папку карантина.', true); return; }
  if(apply && (!qPreviewFor || qPreviewFor !== qSig())){
    toast('Сначала нажмите «Проверить, что попадёт».', true);
    return;
  }
  try {
    await api('/api/quarantine', {
      report_dir: report, dest, mode: qMode(),
      list_path: $('#qList').value.trim(), apply,
      selection_rev: qPreviewSelectionRev,
    });
    poll(false);
  } catch(e) { toast(e.message, true); }
}

async function runPurge(apply){
  const dest = $('#qDest').value.trim();
  if(!dest){ toast('Укажите папку карантина.', true); return; }
  if(apply){
    const token = ($('#purgeConfirm').value || '').trim().toUpperCase();
    if(!purgePreviewFor || purgePreviewFor !== pSig() || !purgePreviewData){
      toast('Сначала нажмите «Проверить карантин».', true);
      return;
    }
    if(token !== 'УДАЛИТЬ'){
      toast('Введите слово УДАЛИТЬ для подтверждения.', true);
      return;
    }
  }
  try {
    await api('/api/quarantine/purge', {
      dest, apply, confirm: ($('#purgeConfirm').value || '').trim(),
      expected_count: purgePreviewData ? purgePreviewData.total : null,
      expected_bytes: purgePreviewData ? purgePreviewData.bytes : null,
    });
    poll(false);
  } catch(e) { toast(e.message, true); }
}

async function runSort(apply){
  const root = $('#sortRoot').value.trim();
  const dest = $('#sortDest').value.trim();
  if(!root || !dest){ toast('Укажите откуда и куда.', true); return; }
  if(apply && (!sPreviewFor || sPreviewFor !== sSig())){
    toast('Сначала нажмите «Проверить план».', true);
    return;
  }
  const mode = $('input[name=sortMode]:checked');
  try {
    await api('/api/sort', {root, dest, move: mode && mode.value === 'move', apply});
    poll(false);
  } catch(e) { toast(e.message, true); }
}

async function runUndo(apply){
  const manifest = $('#undoManifest').value.trim();
  if(!manifest){ toast('Укажите манифест операции.', true); return; }
  if(apply && (!uPreviewFor || uPreviewFor !== uSig())){
    toast('Сначала нажмите «Проверить откат».', true);
    return;
  }
  try {
    await api('/api/undo', {manifest, apply});
    poll(false);
  } catch(e) { toast(e.message, true); }
}

/* ---------- выбор папки ---------- */
function openPicker(inputId, mode){
  pickerTarget = inputId;
  pickerMode = mode || 'dir';
  $('#pickerTitle').textContent = pickerMode === 'file' ? 'Выбор файла' : 'Выбор папки';
  $('#pickChoose').classList.toggle('hidden', pickerMode === 'file');
  $('#picker').classList.remove('hidden');
  loadPicker($('#' + inputId).value.trim());
  translateUI();
}

async function loadPicker(path){
  try {
    const data = await api('/api/browse', {path, mode: pickerMode});
    pickerCurrent = data.path;
    $('#pickPath').value = data.path;
    $('#pickDrives').innerHTML = (data.drives || []).map(d => (
      `<button type="button" data-drive="${esc(d)}">${esc(d)}</button>`
    )).join('');
    const rows = [];
    if(data.parent){
      rows.push(`<div class="picker-row" data-dir="${esc(data.parent)}">` +
        `<span class="ico">↑</span><span class="grow">Наверх</span></div>`);
    }
    (data.dirs || []).forEach(d => {
      rows.push(`<div class="picker-row" data-dir="${esc(d.path)}">` +
        `<span class="ico">📁</span><span class="grow">${esc(d.name)}</span></div>`);
    });
    (data.files || []).forEach(f => {
      rows.push(`<div class="picker-row" data-file="${esc(f.path)}">` +
        `<span class="ico">📄</span><span class="grow">${esc(f.name)}</span>` +
        `<span class="sz">${fmtBytes(f.size)}</span></div>`);
    });
    if(!rows.length){
      rows.push('<div class="picker-row"><span class="grow muted">Пусто</span></div>');
    }
    $('#pickList').innerHTML = rows.join('');
    translateUI();
  } catch(e) { toast(e.message, true); }
}

function closePicker(){
  $('#picker').classList.add('hidden');
  pickerTarget = null;
}

/* ---------- инициализация ---------- */
function updateQModeUI(){
  $('#qListRow').classList.toggle('hidden', qMode() !== 'list');
  $('#btnQPreview').textContent = qMode() === 'list'
    ? 'Проверить список' : 'Проверить, что попадёт';
  invalidatePreviews();
  translateUI();
}

function wire(){
  $$('nav.tabs button').forEach(b => b.onclick = () => navigate(b.dataset.step));
  $('#langSelect').onchange = () => setLang($('#langSelect').value);
  $$('[data-pick]').forEach(b => b.onclick = () => openPicker(b.dataset.pick, b.dataset.mode));
  $$('input[name=qMode]').forEach(r => r.onchange = updateQModeUI);
  $$('input[name=sortMode]').forEach(r => r.onchange = invalidatePreviews);

  ['qReport', 'qDest', 'qList'].forEach(id => {
    const el = $('#' + id);
    if(el) el.addEventListener('input', invalidatePreviews);
  });
  const scanRootEl = $('#scanRoot');
  if(scanRootEl) scanRootEl.addEventListener('input', autoFillReportDir);
  const scanOutEl = $('#scanOut');
  if(scanOutEl){
    scanOutEl.addEventListener('input', () => { delete scanOutEl.dataset.auto; });
  }
  ['sortRoot', 'sortDest'].forEach(id => {
    const el = $('#' + id);
    if(el) el.addEventListener('input', invalidatePreviews);
  });
  const undoEl = $('#undoManifest');
  if(undoEl) undoEl.addEventListener('input', invalidatePreviews);

  $('#btnScan').onclick = startScan;
  $('#btnQPreview').onclick = () => runQuarantine(false);
  $('#btnQApply').onclick = () => runQuarantine(true);
  $('#btnPurgePreview').onclick = () => runPurge(false);
  $('#btnPurgeApply').onclick = () => runPurge(true);
  $('#purgeConfirm').addEventListener('input', () => updateApplyGates());
  $('#btnSortPreview').onclick = () => runSort(false);
  $('#btnSortApply').onclick = () => runSort(true);
  $('#btnUndoPreview').onclick = () => runUndo(false);
  $('#btnUndoApply').onclick = () => runUndo(true);

  $('#btnReportReload').onclick = () => { applyReport(ST && ST.active_report, true); };
  $('#btnReportTab').onclick = () => {
    if(ST && ST.active_report && ST.active_report.exists){
      window.open('/report/?t=' + Date.now() + '&lang=' + LANG, '_blank');
    } else toast('Отчёт ещё не создан.', true);
  };
  $('#btnReportFolder').onclick = () => openPath((ST && ST.settings && ST.settings.report_dir) || '');
  $('#btnOpenScanReport').onclick = () => {
    if(ST && ST.active_report && ST.active_report.exists){ navigate('report'); }
    else if($('#scanOut').value.trim()){ loadReport($('#scanOut').value.trim()).then(() => navigate('report')); }
    else toast('Сначала выполните анализ.', true);
  };
  $('#btnOpenScanFolder').onclick = () => openPath($('#scanOut').value.trim());

  $('#btnHelp').onclick = () => {
    toast('Выберите папку → анализ → отметьте лишнее в отчёте → передайте выбор в карантин → проверьте и перенесите.');
  };
  $('#btnExit').onclick = async () => {
    try { await api('/api/shutdown', {}); } catch(e) {}
    $('#taskCard').classList.remove('hidden');
    $('#taskLabel').textContent = 'Photo Sorter остановлен';
    $('#taskStage').textContent = 'Вкладку можно закрыть.';
    $('#taskFill').style.width = '100%';
    $$('button').forEach(b => b.disabled = true);
    toast('Сервер остановлен. Закройте вкладку.');
    translateUI();
  };

  $('#pickGo').onclick = () => loadPicker($('#pickPath').value.trim());
  $('#pickPath').addEventListener('keydown', e => {
    if(e.key === 'Enter'){ e.preventDefault(); loadPicker($('#pickPath').value.trim()); }
  });
  $('#pickCancel').onclick = closePicker;
  $('#pickChoose').onclick = () => {
    if(!pickerTarget) return;
    const target = pickerTarget;
    $('#' + target).value = pickerCurrent;
    closePicker();
    if(target === 'scanRoot') autoFillReportDir();
    if(target === 'scanOut') delete $('#scanOut').dataset.auto;
    invalidatePreviews();
  };
  $('#pickList').addEventListener('click', e => {
    const fileRow = e.target.closest('[data-file]');
    if(fileRow && pickerMode === 'file'){
      if(pickerTarget) $('#' + pickerTarget).value = fileRow.dataset.file;
      closePicker();
      invalidatePreviews();
      return;
    }
    const row = e.target.closest('[data-dir]');
    if(row){ loadPicker(row.dataset.dir); }
  });
  $('#pickDrives').addEventListener('click', e => {
    const btn = e.target.closest('[data-drive]');
    if(btn) loadPicker(btn.dataset.drive);
  });
  $('#recentManifests').addEventListener('click', e => {
    const btn = e.target.closest('[data-manifest]');
    if(btn){
      $('#undoManifest').value = btn.dataset.manifest;
      invalidatePreviews();
      navigate('undo');
    }
  });

  window.addEventListener('message', e => {
    if(e.data && e.data.type === 'ps-selection'){
      updateSelectionUI({count: e.data.count, bytes: e.data.bytes, rev: e.data.rev});
      toast('Выбор передан: ' + e.data.count + ' файл(ов).');
      navigate('quarantine');
      poll(false);
    } else if(e.data && e.data.type === 'ps-progress'){
      updateSelectionUI({count: e.data.count, bytes: e.data.bytes, rev: e.data.rev});
    }
  });
}

async function openPath(path){
  if(!path){ toast('Путь не указан.', true); return; }
  try { await api('/api/open', {path}); }
  catch(e) { toast(e.message, true); }
}

(async function init(){
  wire();
  try {
    const st = await fetchState();
    ST = st;
    fillForm(st.settings);
    autoFillReportDir();
    updateSelectionUI(st.selection);
    updateRecentManifests(st.recent_manifests);
    applyReport(st.active_report, false);
    updateQModeUI();
    renderTask(st.task);
    renderLogs(st.log);
    handledKey = taskKey(st.task);
    if(st.task && !st.task.running && st.task.finished && st.task.result){
      routeResult(st.task, true);
    }
    firstState = false;
  } catch(e) {
    setServer(false);
    toast('Не удалось подключиться к локальному серверу: ' + e.message, true);
  }
  translateUI();
  setInterval(() => poll(false), 850);
})();
</script>
</body>
</html>
"""


# ---------------------------------------------------------------------------
# Запуск
# ---------------------------------------------------------------------------

def make_server(app: App, port: int) -> ThreadingHTTPServer:
    handler = type("BoundHandler", (Handler,), {"app": app})
    return QuietThreadingHTTPServer(("127.0.0.1", port), handler)


def already_running(port: int) -> bool:
    try:
        import urllib.request
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/state", timeout=1.2) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        if not isinstance(data, dict) or "task" not in data or "settings" not in data:
            return False
        # Не переиспользуем старый сервер другой версии: иначе браузер
        # откроет устаревший интерфейс.
        return str(data.get("version") or "") == APP_VERSION
    except Exception:
        return False


def browser_url(port: int) -> str:
    """URL с версией в query — браузер не переиспользует старую вкладку."""
    return f"http://127.0.0.1:{port}/?v={APP_VERSION}"


def run(port: int = 0, open_browser: bool = True) -> int:
    app = App()

    server = None
    if port:
        try:
            server = make_server(app, port)
        except OSError:
            if already_running(port):
                url = f"http://127.0.0.1:{port}/"
                open_url = browser_url(port)
                app_log(f"Открываю уже запущенный сервер: {url}")
                if open_browser:
                    webbrowser.open(open_url)
                return 0
            server = make_server(app, 0)
    else:
        for candidate in (8765, 8766, 8767, 8768, 8769):
            try:
                server = make_server(app, candidate)
                break
            except OSError:
                if already_running(candidate):
                    url = f"http://127.0.0.1:{candidate}/"
                    open_url = browser_url(candidate)
                    app_log(f"Открываю уже запущенный сервер: {url}")
                    if open_browser:
                        webbrowser.open(open_url)
                    return 0
                continue
        if server is None:
            server = make_server(app, 0)

    actual_port = server.server_address[1]
    url = f"http://127.0.0.1:{actual_port}/"
    open_url = browser_url(actual_port)
    app_log(f"Сервер запущен: {url}")
    console(f"{APP_NAME} {APP_VERSION}")
    console(f"Откройте в браузере: {url}")
    console("Для остановки закройте это окно или нажмите «Остановить программу» на странице.")

    if open_browser:
        threading.Timer(0.6, lambda: webbrowser.open(open_url)).start()
    try:
        server.serve_forever(poll_interval=0.35)
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        app_log("Сервер остановлен.")
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        prog="photo_sorter_web.py",
        description="Photo Sorter: локальный браузерный интерфейс для разбора фотоархива.",
    )
    parser.add_argument("--port", type=int, default=8765,
                        help="порт (по умолчанию 8765; 0 — выбрать свободный)")
    parser.add_argument("--no-browser", action="store_true",
                        help="не открывать браузер автоматически")
    parser.add_argument("--version", action="version", version=f"{APP_NAME} {APP_VERSION}")
    args = parser.parse_args(argv)

    try:
        return run(port=max(0, args.port), open_browser=not args.no_browser)
    except Exception as exc:  # noqa: BLE001
        app_log(f"Критическая ошибка: {exc}\n{traceback.format_exc()}")
        if sys.stderr is not None:
            print(f"Ошибка: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
