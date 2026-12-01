#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Ядро Photo Sorter: метаданные файлов, категории, поиск дублей и кандидатов на удаление."""

from __future__ import annotations

import hashlib
import os
import re
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from pathlib import Path

try:
    from PIL import Image, ImageFilter, ImageOps, ImageStat

    PIL_OK = True
except Exception:
    PIL_OK = False

try:
    import pillow_heif

    pillow_heif.register_heif_opener()
    HEIF_OK = True
except Exception:
    try:
        # В ALT Linux пакет называется python3-module-pi-heif.
        import pi_heif

        pi_heif.register_heif_opener()
        HEIF_OK = True
    except Exception:
        HEIF_OK = False

try:
    import numpy as np
except Exception:
    np = None

if PIL_OK:
    Image.MAX_IMAGE_PIXELS = 400_000_000

CACHE_VERSION = 6
DATA_VERSION = 2

IMAGE_EXT = {
    ".jpg", ".jpeg", ".jpe", ".png", ".heic", ".heif", ".webp", ".gif",
    ".bmp", ".tif", ".tiff", ".avif", ".jxl",
}
RAW_EXT = {".dng", ".cr2", ".cr3", ".nef", ".arw", ".orf", ".rw2", ".raf", ".pef", ".srw"}
VIDEO_EXT = {".mp4", ".mov", ".m4v", ".3gp", ".3g2", ".avi", ".mkv", ".wmv", ".webm", ".mpg", ".mpeg"}

RE_SCREENSHOT = re.compile(r"screenshot|screen[ _-]?shot|скриншот|снимок экрана", re.I)
RE_MESSENGER = re.compile(
    r"img-\d{8}-wa\d+|^photo_\d{4}-\d{2}-\d{2}|^video_\d{4}-\d{2}-\d{2}"
    r"|^signal-\d{4}-\d{2}-\d{2}|^telegram|^viber|whatsapp",
    re.I,
)
RE_DOCUMENT = re.compile(
    r"(^|[_\-\s.])(scan|скан|receipt|чек|invoice|сч[её]т|doc|документ|document"
    r"|справк|passport|паспорт|contract|договор|ticket|билет)([_\-\s.]|$)",
    re.I,
)
RE_BURST = re.compile(r"burst", re.I)
RE_ART = re.compile(
    r"(^|[_\-\s.])(wallpaper|wallpapers|обои|desktop|artwork|fanart"
    r"|concept[ _-]?art|illustration|render|digital[ _-]?art|artstation"
    r"|deviantart|аниме)([_\-\s.]|$)",
    re.I,
)
RE_TEXT_NAME = re.compile(
    r"(^|[_\-\s.])(text|текст|note|заметк|receipt|чек|invoice|сч[её]т"
    r"|document|документ|scan|скан|passport|паспорт|contract|договор"
    r"|ticket|билет)([_\-\s.]|$)",
    re.I,
)
RE_DATE_TIME = re.compile(
    r"(19\d{2}|20\d{2})[-_.]?(\d{2})[-_.]?(\d{2})[T _-](\d{2})[-_.:]?(\d{2})[-_.:]?(\d{2})"
)
RE_DATE_ONLY = re.compile(r"(19\d{2}|20\d{2})[-_.]?(\d{2})[-_.]?(\d{2})")
CAMERA_TAGS = (271, 272, 42036, 34853, 36867, 36868, 306)

REASON_LABELS = {
    "exact_duplicate": "Точная копия файла",
    "near_duplicate": "Почти копия / серия",
    "blurry": "Размытый снимок",
    "tiny": "Маленький файл / превью",
    "corrupted": "Повреждённый файл",
    "dark": "Слишком тёмный кадр",
    "overexposed": "Пересвеченный кадр",
    "screenshot_old": "Старый скриншот",
    "messenger_old": "Старое фото из мессенджера",
    "artwork": "Картинка / арт / обои",
    "text_photo": "Фото текста / документ",
}
REASON_ORDER = list(REASON_LABELS)
CONFIDENCE_WEIGHT = {"high": 3, "medium": 2, "low": 1}
KIND_LABELS = {
    "photo": "Фото",
    "video": "Видео",
    "screenshot": "Скриншоты",
    "messenger": "Мессенджеры",
    "document": "Документы и текст",
    "artwork": "Арт / обои",
}
KIND_DIRS = {
    "photo": "Photos",
    "video": "Videos",
    "screenshot": "Screenshots",
    "messenger": "Messengers",
    "document": "Documents",
    "artwork": "Artwork",
}


def human_size(n: float) -> str:
    n = float(n or 0)
    for unit in ("Б", "КБ", "МБ", "ГБ", "ТБ"):
        if n < 1024 or unit == "ТБ":
            return f"{n:.0f} {unit}" if unit == "Б" else f"{n:.1f} {unit}"
        n /= 1024
    return f"{n:.1f} ТБ"


def parse_date_from_name(name: str) -> datetime | None:
    for rx, has_time in ((RE_DATE_TIME, True), (RE_DATE_ONLY, False)):
        m = rx.search(name)
        if not m:
            continue
        parts = [int(x) for x in m.groups()]
        try:
            if has_time:
                dt = datetime(*parts)
            else:
                dt = datetime(parts[0], parts[1], parts[2])
        except ValueError:
            continue
        if 1990 <= dt.year <= datetime.now().year + 1:
            return dt
    return None


def read_exif_date(img: "Image.Image") -> datetime | None:
    """Дата съёмки: DateTimeOriginal -> DateTimeDigitized -> DateTime."""
    try:
        exif = img.getexif()
    except Exception:
        return None
    if not exif:
        return None
    tags = []
    try:
        tags.append(exif.get_ifd(0x8769) or {})
    except Exception:
        pass
    tags.append(exif)
    for block in tags:
        for tag in (36867, 36868, 306):
            value = block.get(tag)
            if not value:
                continue
            if isinstance(value, bytes):
                value = value.decode("utf-8", "ignore")
            value = str(value).strip().strip("\x00")
            for fmt in ("%Y:%m:%d %H:%M:%S", "%Y-%m-%d %H:%M:%S", "%Y:%m:%d %H:%M", "%Y-%m-%dT%H:%M:%S"):
                try:
                    dt = datetime.strptime(value[:19], fmt)
                except ValueError:
                    continue
                if 1990 <= dt.year <= datetime.now().year + 1:
                    return dt
    return None


def is_edited_name(name: str) -> bool:
    n = name.lower()
    if "-edited" in n or "_edited" in n:
        return True
    if re.search(r"img_e\d", n):
        return True
    if re.search(r"\(\d+\)(\.[a-z0-9]+)?$", n):
        return True
    if re.search(r"~[0-9]+(\.[a-z0-9]+)?$", n):
        return True
    return False


def sha256_file(path: Path, chunk: int = 1024 * 1024) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        while True:
            block = fh.read(chunk)
            if not block:
                break
            h.update(block)
    return h.hexdigest()


def dhash_from_gray(gray: "Image.Image") -> int:
    small = gray.resize((9, 8), Image.Resampling.LANCZOS)
    px = list(small.getdata())
    bits = 0
    for row in range(8):
        base = row * 9
        for col in range(8):
            bits = (bits << 1) | (1 if px[base + col] > px[base + col + 1] else 0)
    return bits


def _metrics(path: Path) -> dict:
    """Размеры, dHash, резкость, яркость, доля белого. Возвращает {} если файл не открылся."""
    out: dict = {}
    if not PIL_OK:
        return out
    ext = path.suffix.lower()
    if ext in RAW_EXT:
        return out
    try:
        with Image.open(path) as im:
            out["format"] = im.format
            width, height = im.size
            try:
                exif = im.getexif()
                orientation = exif.get(274, 1)
                out["exif_present"] = bool(exif)
                # Make/Model/Lens/GPS/даты съёмки — признаки реальной камеры.
                out["camera_info"] = bool(any(
                    exif.get(tag) for tag in CAMERA_TAGS
                ))
            except Exception:
                orientation = 1
                out["exif_present"] = False
                out["camera_info"] = False
            if orientation in (5, 6, 7, 8):
                width, height = height, width
            out["width"], out["height"] = width, height
            out["exif_date"] = read_exif_date(im)

            img = ImageOps.exif_transpose(im)
            img.thumbnail((1100, 1100), Image.Resampling.LANCZOS)
            gray = img.convert("L")

            out["brightness"] = float(ImageStat.Stat(gray).mean[0])
            hist = gray.histogram()
            total = max(1, sum(hist))
            out["white_ratio"] = sum(hist[235:]) / total
            out["dhash"] = dhash_from_gray(gray)

            # Доля «краёв» — помогает отличить текст/скан от обычного снимка.
            edges = gray.filter(ImageFilter.FIND_EDGES)
            edge_hist = edges.histogram()
            out["edge_ratio"] = sum(edge_hist[32:]) / max(1, sum(edge_hist))

            # Резкость: дисперсия лапласиана (numpy) либо дисперсия границ (Pillow).
            if np is not None:
                arr = np.asarray(gray, dtype=np.float32)
                if arr.shape[0] > 2 and arr.shape[1] > 2:
                    lap = (
                        4 * arr[1:-1, 1:-1]
                        - arr[:-2, 1:-1] - arr[2:, 1:-1]
                        - arr[1:-1, :-2] - arr[1:-1, 2:]
                    )
                    out["sharpness"] = float(lap.var())
                else:
                    out["sharpness"] = 0.0
                out["metric"] = "lap"
            else:
                out["sharpness"] = float(ImageStat.Stat(edges).var[0])
                out["metric"] = "edge"

            try:
                rgb = img.convert("RGB")
                out["colorfulness"] = float(sum(ImageStat.Stat(rgb).stddev) / 3)
                out["saturation"] = float(ImageStat.Stat(rgb.convert("HSV")).mean[1])
            except Exception:
                out["colorfulness"] = 0.0
                out["saturation"] = 0.0
            out["_load_error"] = None
    except Exception as exc:  # noqa: BLE001
        out["_load_error"] = f"{type(exc).__name__}: {exc}"
    return out


def analyze_file(path_str: str, root_str: str, cache: dict, light: bool = False) -> dict | None:
    path = Path(path_str)
    try:
        st = path.stat()
    except OSError:
        return None
    ext = path.suffix.lower()
    key = f"{path}|{st.st_size}|{st.st_mtime_ns}"
    rec = {
        "path": str(path),
        "rel": str(path.relative_to(Path(root_str))) if path.is_relative_to(Path(root_str)) else path.name,
        "name": path.name,
        "ext": ext,
        "size": st.st_size,
        "mtime": datetime.fromtimestamp(st.st_mtime).isoformat(timespec="seconds"),
        "date": None,
        "date_source": None,
        "kind": "video" if ext in VIDEO_EXT else "photo",
        "is_edited": is_edited_name(path.name),
        "is_burst": bool(RE_BURST.search(path.name)),
        "width": None,
        "height": None,
        "sha": None,
        "dhash": None,
        "sharpness": None,
        "brightness": None,
        "white_ratio": None,
        "colorfulness": None,
        "saturation": None,
        "edge_ratio": None,
        "exif_present": None,
        "camera_info": None,
        "metric": None,
        "status": "ok",
        "error": None,
    }

    cached = cache.get(key)
    if cached and not light:
        rec.update(cached)
    elif light and ext in IMAGE_EXT and ext not in RAW_EXT:
        # Быстрый режим: только EXIF-дата и размеры, без хэшей и метрик.
        if PIL_OK:
            try:
                with Image.open(path) as im:
                    width, height = im.size
                    try:
                        exif = im.getexif()
                        orientation = exif.get(274, 1)
                        rec["exif_present"] = bool(exif)
                        rec["camera_info"] = bool(any(
                            exif.get(tag) for tag in CAMERA_TAGS
                        ))
                    except Exception:
                        orientation = 1
                        rec["exif_present"] = False
                        rec["camera_info"] = False
                    if orientation in (5, 6, 7, 8):
                        width, height = height, width
                    rec["width"], rec["height"] = width, height
                    exif_dt = read_exif_date(im)
                    if exif_dt:
                        rec["_exif_date"] = exif_dt.isoformat(sep=" ")
            except Exception:
                pass
    elif ext in IMAGE_EXT:
        m = _metrics(path)
        rec["error"] = m.pop("_load_error", None)
        if m:
            exif_dt = m.pop("exif_date", None)
            rec.update({k: v for k, v in m.items() if k in rec})
            rec["_exif_date"] = exif_dt.isoformat(sep=" ") if exif_dt else None
        if rec["error"] and not rec.get("width"):
            if ext in RAW_EXT or (ext in {".heic", ".heif", ".avif"} and not HEIF_OK):
                rec["status"] = "unsupported"
            else:
                rec["status"] = "corrupted"

    dt = None
    source = None
    exif_iso = rec.get("_exif_date")
    if exif_iso:
        try:
            dt = datetime.fromisoformat(exif_iso)
            source = "exif"
        except ValueError:
            dt = None
    if dt is None:
        dt = parse_date_from_name(path.name)
        if dt:
            source = "filename"
    if dt is None:
        dt = datetime.fromtimestamp(st.st_mtime)
        source = "file"
    rec["date"] = dt.isoformat(sep=" ") if dt else None
    rec["date_source"] = source
    rec["year"] = dt.year if dt else None
    rec["month"] = dt.month if dt else None

    if not light and ext not in RAW_EXT:
        if rec["sha"] is None:
            try:
                rec["sha"] = sha256_file(path)
            except OSError:
                rec["sha"] = None

    rec["kind"] = classify(rec, path)
    return rec


def classify(rec: dict, path: Path) -> str:
    name = rec["name"]
    ext = rec["ext"]
    if ext in VIDEO_EXT:
        return "video"
    if RE_SCREENSHOT.search(name):
        return "screenshot"
    if RE_DOCUMENT.search(name) or RE_TEXT_NAME.search(name):
        return "document"
    if RE_MESSENGER.search(name):
        return "messenger"
    width, height = rec.get("width"), rec.get("height")
    if width and height:
        longest = max(width, height)
        ratio = longest / max(1, min(width, height))
        camera = rec.get("camera_info")
        if camera is None:
            # Старые записи без нового поля: любой EXIF считаем признаком камеры.
            has_camera = bool(rec.get("exif_present"))
        else:
            has_camera = bool(camera)
        no_camera = not has_camera
        wallpaper_sizes = {
            (1920, 1080), (2560, 1440), (3840, 2160), (1366, 768),
            (1600, 900), (2880, 1800), (3440, 1440), (1080, 1920),
            (1440, 2560), (2160, 3840),
        }
        # Явное имя арта/обоев — только если нет данных камеры/места съёмки.
        if no_camera and RE_ART.search(name):
            return "artwork"
        if ext == ".png" and rec.get("date_source") != "exif" and longest >= 700 and ratio >= 1.6:
            return "screenshot"
        white = rec.get("white_ratio") or 0
        bright = rec.get("brightness") or 0
        if white > 0.72 and bright > 205 and height > width:
            return "document"
        if no_camera and (width, height) in wallpaper_sizes:
            return "artwork"
        # Фотография текста/документа: много мелких контуров, мало цвета,
        # светлый или ровный фон.
        edges = rec.get("edge_ratio") or 0
        sat = rec.get("saturation") or 0
        if longest >= 700 and edges > 0.105 and sat < 48 and white > 0.28:
            return "document"
    return "photo"


def collect_files(root: Path, exclude: list[Path], limit: int = 0) -> list[Path]:
    exts = IMAGE_EXT | VIDEO_EXT | RAW_EXT
    skip_dirs = {"_report", "_quarantine", "System Volume Information", "$RECYCLE.BIN", ".git"}
    root_res = root.resolve()
    exclude_res = [p.resolve() for p in exclude]
    found: list[Path] = []
    for dirpath, dirnames, filenames in os.walk(root):
        current = Path(dirpath)
        keep = []
        for d in dirnames:
            if d in skip_dirs or d.startswith("."):
                continue
            child = (current / d).resolve()
            if any(child == e or child.is_relative_to(e) for e in exclude_res):
                continue
            keep.append(d)
        dirnames[:] = keep
        if any(current.resolve() == e or current.resolve().is_relative_to(e) for e in exclude_res):
            continue
        for fn in filenames:
            p = current / fn
            if p.suffix.lower() in exts:
                found.append(p)
                if limit and len(found) >= limit:
                    return found
    found.sort(key=lambda p: str(p).lower())
    return found


def scan_files(files: list[Path], root: Path, jobs: int, cache: dict, light: bool = False,
               progress=None) -> list[dict]:
    results: list[dict] = []
    total = len(files)
    with ThreadPoolExecutor(max_workers=max(1, jobs)) as pool:
        futures = [pool.submit(analyze_file, str(p), str(root), cache, light) for p in files]
        for i, fut in enumerate(futures, 1):
            rec = fut.result()
            if rec:
                results.append(rec)
            if progress and (i % 200 == 0 or i == total):
                progress(i, total)
    return results


# ---------------------------------------------------------------------------
# Дубли и эвристики удаления
# ---------------------------------------------------------------------------

def hamming(a: int, b: int) -> int:
    return (a ^ b).bit_count()


class BKTree:
    """Дерево БК для быстрого поиска похожих dHash (расстояние Хэмминга)."""

    __slots__ = ("root",)

    def __init__(self) -> None:
        self.root = None

    def add(self, key: int, idx: int) -> None:
        if self.root is None:
            self.root = [key, [idx], {}]
            return
        node = self.root
        while True:
            dist = hamming(key, node[0])
            if dist == 0:
                node[1].append(idx)
                return
            child = node[2].get(dist)
            if child is None:
                node[2][dist] = [key, [idx], {}]
                return
            node = child

    def search(self, key: int, radius: int) -> list[int]:
        if self.root is None:
            return []
        found: list[int] = []
        stack = [self.root]
        while stack:
            node = stack.pop()
            dist = hamming(key, node[0])
            if dist <= radius:
                found.extend(node[1])
            low, high = dist - radius, dist + radius
            for d, child in node[2].items():
                if low <= d <= high:
                    stack.append(child)
        return found


def choose_best(members: list[dict]) -> dict:
    def score(rec: dict) -> tuple:
        px = (rec.get("width") or 0) * (rec.get("height") or 0)
        if rec.get("kind") == "video":
            px = rec.get("size") or 0
        sharp = rec.get("sharpness") or 0
        sharp_factor = 1.0 + min(sharp, 3000.0) / 3000.0 * 0.4
        exif_bonus = 1.0 if rec.get("date_source") == "exif" else 0.0
        edited_penalty = -1 if rec.get("is_edited") else 0
        kind_penalty = -1 if rec.get("kind") in ("messenger", "screenshot") else 0
        return (exif_bonus + edited_penalty + kind_penalty, px * sharp_factor, rec.get("size") or 0)

    return max(members, key=score)


def _add_suggestion(suggestions: list[dict], rec: dict, reason: str, confidence: str,
                    group: str | None = None, keep: dict | None = None) -> None:
    suggestions.append({
        "path": rec["path"],
        "rel": rec.get("rel"),
        "name": rec["name"],
        "date": rec.get("date"),
        "size": rec.get("size") or 0,
        "width": rec.get("width"),
        "height": rec.get("height"),
        "kind": rec.get("kind"),
        "reason": reason,
        "label": REASON_LABELS[reason],
        "confidence": confidence,
        "group": group,
        "keep_name": keep["name"] if keep else None,
        "keep_path": keep["path"] if keep else None,
    })


def _compatible(a: dict, b: dict) -> bool:
    wa, ha = a.get("width"), a.get("height")
    wb, hb = b.get("width"), b.get("height")
    if not all((wa, ha, wb, hb)):
        return True
    ra, rb = wa / ha, wb / hb
    return abs(ra - rb) / max(ra, rb) <= 0.03


def _days_apart(a: dict, b: dict) -> float:
    try:
        da = datetime.fromisoformat(a["date"])
        db = datetime.fromisoformat(b["date"])
        return abs((da - db).total_seconds()) / 86400
    except Exception:
        return 0.0


def build_analysis(records: list[dict], args) -> dict:
    suggestions: list[dict] = []
    already: set[str] = set()
    groups: list[dict] = []
    now = datetime.now()

    # --- точные дубликаты по SHA-256 ---
    by_sha: dict[str, list[dict]] = defaultdict(list)
    for rec in records:
        if rec.get("sha") and rec.get("status") != "corrupted":
            by_sha[rec["sha"]].append(rec)
    gid = 0
    for members in by_sha.values():
        if len(members) < 2:
            continue
        best = choose_best(members)
        group_id = f"E{gid:04d}"
        gid += 1
        groups.append({
            "id": group_id, "reason": "exact_duplicate", "best": best["path"],
            "members": [m["path"] for m in members],
        })
        for m in members:
            if m["path"] == best["path"]:
                continue
            _add_suggestion(suggestions, m, "exact_duplicate", "high", group_id, best)
            already.add(m["path"])

    # --- почти дубликаты: dHash + BK-tree ---
    pool = [
        r for r in records
        if r.get("dhash") is not None and r.get("kind") in ("photo", "messenger")
        and r.get("status") == "ok" and not r.get("is_edited")
    ]
    tree = BKTree()
    for idx, rec in enumerate(pool):
        tree.add(rec["dhash"], idx)

    radius = args.near_dup_distance
    parent = list(range(len(pool)))

    def find(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(x: int, y: int) -> None:
        rx, ry = find(x), find(y)
        if rx != ry:
            parent[ry] = rx

    seen_pairs: set[tuple[int, int]] = set()
    for i, rec in enumerate(pool):
        for j in tree.search(rec["dhash"], radius):
            if j <= i:
                continue
            if (i, j) in seen_pairs:
                continue
            seen_pairs.add((i, j))
            other = pool[j]
            if not _compatible(rec, other):
                continue
            dist = hamming(rec["dhash"], other["dhash"])
            limit = 4 if (rec["kind"] == "messenger" or other["kind"] == "messenger") else radius
            if dist > limit:
                continue
            same_shape = (
                rec.get("width") == other.get("width") and rec.get("height") == other.get("height")
            )
            if dist > 2 and not same_shape and _days_apart(rec, other) > 3:
                continue  # похожие кадры разных лет не считаем копиями
            union(i, j)

    clusters: dict[int, list[dict]] = defaultdict(list)
    for i, rec in enumerate(pool):
        clusters[find(i)].append(rec)
    exact_members = {
        p for g in groups if g["reason"] == "exact_duplicate" for p in g["members"]
    }
    for members in clusters.values():
        if len(members) < 2:
            continue
        fresh = [
            m for m in members
            if m["path"] not in already and m["path"] not in exact_members
        ]
        if len(fresh) < 2:
            continue
        best = choose_best(fresh)
        group_id = f"N{gid:04d}"
        gid += 1
        groups.append({
            "id": group_id, "reason": "near_duplicate", "best": best["path"],
            "members": [m["path"] for m in fresh],
        })
        for m in fresh:
            if m["path"] == best["path"]:
                continue
            dist = hamming(m["dhash"], best["dhash"])
            same_shape = m.get("width") == best.get("width") and m.get("height") == best.get("height")
            confidence = "high" if dist <= 2 and same_shape else "medium"
            _add_suggestion(suggestions, m, "near_duplicate", confidence, group_id, best)
            already.add(m["path"])

    # Файлы, рекомендованные к сохранению в группах, не предлагаем удалять по качеству
    already.update(g["best"] for g in groups)

    # --- арт/обои и фото текста/документов: отдельные разделы отчёта ---
    for rec in records:
        if rec["path"] in already or rec.get("status") != "ok":
            continue
        kind = rec.get("kind")
        if kind == "artwork":
            confidence = "high" if RE_ART.search(rec["name"]) else "medium"
            _add_suggestion(suggestions, rec, "artwork", confidence)
            already.add(rec["path"])
            continue
        if kind == "document":
            by_name = bool(RE_DOCUMENT.search(rec["name"]) or RE_TEXT_NAME.search(rec["name"]))
            _add_suggestion(suggestions, rec, "text_photo", "medium" if by_name else "low")
            already.add(rec["path"])
            continue

    # --- качество / мусор ---
    blur_lap = args.blur_threshold if args.blur_threshold is not None else 30.0
    blur_edge = (args.blur_threshold * 4.33) if args.blur_threshold is not None else 130.0
    for rec in records:
        if rec["path"] in already:
            continue
        if rec.get("status") == "corrupted":
            _add_suggestion(suggestions, rec, "corrupted", "medium")
            already.add(rec["path"])
            continue
        size = rec.get("size") or 0
        width, height = rec.get("width") or 0, rec.get("height") or 0
        longest = max(width, height)

        if rec.get("kind") in ("photo", "video", "messenger") and (
            (longest and longest < args.tiny_side) or (size and size < args.tiny_kb * 1024)
        ) and rec.get("kind") != "document":
            _add_suggestion(suggestions, rec, "tiny", "medium")
            already.add(rec["path"])
            continue

        if rec.get("kind") == "screenshot" and args.screenshot_days > 0 and rec.get("date"):
            try:
                if datetime.fromisoformat(rec["date"]) < now - timedelta(days=args.screenshot_days):
                    _add_suggestion(suggestions, rec, "screenshot_old", "medium")
                    already.add(rec["path"])
                    continue
            except ValueError:
                pass

        if rec.get("kind") == "messenger" and args.messenger_days > 0 and rec.get("date"):
            try:
                if datetime.fromisoformat(rec["date"]) < now - timedelta(days=args.messenger_days):
                    _add_suggestion(suggestions, rec, "messenger_old", "medium")
                    already.add(rec["path"])
                    continue
            except ValueError:
                pass

        if rec.get("kind") == "photo" and rec.get("status") == "ok":
            sharp = rec.get("sharpness")
            metric = rec.get("metric")
            threshold = blur_edge if metric == "edge" else blur_lap
            if sharp is not None and longest >= 1000 and sharp < threshold:
                _add_suggestion(suggestions, rec, "blurry", "medium")
                already.add(rec["path"])
                continue
            bright = rec.get("brightness")
            if bright is not None and longest >= 800:
                if bright < 25:
                    _add_suggestion(suggestions, rec, "dark", "low")
                    already.add(rec["path"])
                    continue
                if bright > 245:
                    _add_suggestion(suggestions, rec, "overexposed", "low")
                    already.add(rec["path"])
                    continue

    suggestions.sort(key=lambda s: (REASON_ORDER.index(s["reason"]), -CONFIDENCE_WEIGHT[s["confidence"]], -s["size"]))
    keep_paths = {g["best"] for g in groups}
    return {
        "suggestions": suggestions,
        "groups": groups,
        "keep_paths": sorted(keep_paths),
    }


def summarize(records: list[dict], analysis: dict) -> dict:
    by_kind = Counter(r["kind"] for r in records)
    by_year = Counter(r["year"] for r in records if r.get("year"))
    by_source = Counter(r.get("date_source") for r in records)
    by_status = Counter(r.get("status") for r in records)
    savings = sum(s["size"] for s in analysis["suggestions"])
    dup_extra = sum(1 for s in analysis["suggestions"] if s["reason"] in ("exact_duplicate", "near_duplicate"))
    by_reason = Counter(s["reason"] for s in analysis["suggestions"])
    dates = [r["date"] for r in records if r.get("date")]
    return {
        "total": len(records),
        "bytes": sum(r.get("size") or 0 for r in records),
        "by_kind": dict(by_kind),
        "by_year": dict(sorted(by_year.items())),
        "by_source": dict(by_source),
        "by_status": dict(by_status),
        "by_reason": dict(by_reason),
        "suggestions": len(analysis["suggestions"]),
        "savings": savings,
        "dup_groups": len(analysis["groups"]),
        "dup_extra": dup_extra,
        "date_min": min(dates) if dates else None,
        "date_max": max(dates) if dates else None,
        "keep_paths": len(analysis["keep_paths"]),
    }
