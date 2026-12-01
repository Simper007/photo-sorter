#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Действия Photo Sorter, общие для командной строки и графического интерфейса."""

from __future__ import annotations

import csv
import json
import os
import shutil
import time
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

from ps_analyze import (
    CACHE_VERSION,
    DATA_VERSION,
    KIND_DIRS,
    REASON_LABELS,
    build_analysis,
    collect_files,
    human_size,
    scan_files,
    summarize,
)
from ps_report import write_report

APP_NAME = "Photo Sorter"
APP_VERSION = "1.1.3"
MANIFEST_VERSION = 2


# ---------------------------------------------------------------------------
# Общие помощники
# ---------------------------------------------------------------------------

def _noop_progress(done: int, total: int) -> None:
    return None


def _load_json(path: Path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def _save_json(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")


def _load_cache(path: Path) -> dict:
    data = _load_json(path, {})
    if isinstance(data, dict) and data.get("version") == CACHE_VERSION:
        entries = data.get("entries")
        if isinstance(entries, dict):
            return entries
    return {}


def _save_cache(path: Path, records: list[dict]) -> None:
    keys = (
        "width", "height", "dhash", "sharpness", "brightness", "white_ratio",
        "colorfulness", "metric", "status", "error", "sha", "_exif_date", "format",
    )
    cache = {}
    for rec in records:
        try:
            st = Path(rec["path"]).stat()
        except OSError:
            continue
        key = f"{rec['path']}|{st.st_size}|{st.st_mtime_ns}"
        cache[key] = {k: rec.get(k) for k in keys if k in rec}
    _save_json(path, {"version": CACHE_VERSION, "entries": cache})


def _ts_name(prefix: str) -> str:
    return f"{prefix}_{datetime.now():%Y%m%d_%H%M%S}"


def _unique_manifest_path(dest: Path, prefix: str) -> Path:
    base = _ts_name(prefix)
    path = dest / f"{base}.json"
    i = 2
    while path.exists():
        path = dest / f"{base}_{i}.json"
        i += 1
    return path


def _unique_target(target: Path, size: int) -> tuple[Path | None, bool]:
    """(куда положить, уже_есть_такой_же). None = пропустить."""
    if not target.exists():
        return target, False
    try:
        if target.stat().st_size == size:
            return None, True
    except OSError:
        pass
    stem, suffix = target.stem, target.suffix
    i = 1
    while True:
        candidate = target.with_name(f"{stem}~{i}{suffix}")
        if not candidate.exists():
            return candidate, False
        i += 1


def _sanitize_rel(rel: str | None) -> Path:
    parts = []
    for part in Path(rel or "").parts:
        if part in ("", ".", "..", "/", "\\"):
            continue
        if part.endswith(":"):
            continue
        parts.append(part)
    return Path(*parts) if parts else Path("unknown")


def _load_scan_data(report_dir: Path) -> dict:
    for candidate in (report_dir / "_report" / "data.json", report_dir / "data.json"):
        if candidate.is_file():
            data = _load_json(candidate, {})
            if data:
                return data
    raise ValueError(
        "Не найден data.json. Сначала выполните анализ папки и укажите папку отчёта."
    )


# ---------------------------------------------------------------------------
# Анализ
# ---------------------------------------------------------------------------

def scan_archive(
    root,
    out,
    *,
    jobs: int = 8,
    limit: int = 0,
    near_dup_distance: int = 6,
    blur_threshold: float | None = None,
    tiny_side: int = 480,
    tiny_kb: int = 0,
    screenshot_days: int = 365,
    messenger_days: int = 0,
    thumbnails: int = 400,
    progress=None,
    thumb_progress=None,
    on_stage=None,
    log=print,
) -> dict:
    root = Path(root).expanduser()
    if not root.is_dir():
        raise ValueError(f"Папка с фото не найдена:\n{root}")
    root = root.resolve()
    out = Path(out).expanduser().resolve()
    if out == root or root.is_relative_to(out):
        raise ValueError(
            "Папка для отчёта не должна совпадать с папкой фото или быть её родителем.\n"
            "Выберите отдельную папку, например «Фото_разбор» рядом с архивом."
        )
    out.mkdir(parents=True, exist_ok=True)
    progress = progress or _noop_progress
    on_stage = on_stage or (lambda stage: None)

    log(f"Источник: {root}")
    log(f"Папка отчёта: {out}")
    on_stage("Поиск файлов")
    files = collect_files(root, [out], limit)
    if not files:
        raise ValueError(
            "В выбранной папке не найдено изображений или видео.\n"
            "Проверьте путь и подпапки."
        )
    log(f"Найдено файлов: {len(files)}")

    started = time.time()
    cache = _load_cache(out / "_photo_cache.json")
    on_stage("Анализ файлов")
    records = scan_files(files, root, jobs, cache, light=False, progress=progress)
    log(f"Проанализировано: {len(records)} за {time.time() - started:.1f} c")

    args = SimpleNamespace(
        near_dup_distance=near_dup_distance,
        blur_threshold=blur_threshold,
        tiny_side=tiny_side,
        tiny_kb=tiny_kb,
        screenshot_days=screenshot_days,
        messenger_days=messenger_days,
    )
    log("Ищу дубли, серии и неудачные кадры…")
    on_stage("Поиск дублей и серий")
    analysis = build_analysis(records, args)
    summary = summarize(records, analysis)
    _save_cache(out / "_photo_cache.json", records)

    if thumbnails > 0:
        on_stage("Создание миниатюр")
    else:
        on_stage("Формирование отчёта")
    report_args = SimpleNamespace(out=str(out), version=APP_VERSION)
    report = write_report(out, root, records, analysis, summary, report_args,
                          thumbnails, log=log, progress=thumb_progress, jobs=jobs)

    log("")
    log(f"Файлов: {summary['total']} ({human_size(summary['bytes'])})")
    log(f"Групп дублей/серий: {summary['dup_groups']}, лишних копий: {summary['dup_extra']}")
    log(f"Кандидатов на удаление: {summary['suggestions']} "
        f"(потенциально {human_size(summary['savings'])})")
    for reason, count in sorted(
        summary["by_reason"].items(), key=lambda kv: list(REASON_LABELS).index(kv[0])
    ):
        log(f"  • {REASON_LABELS.get(reason, reason)}: {count}")
    if summary["by_status"].get("corrupted"):
        log(f"  • Повреждённых файлов: {summary['by_status']['corrupted']}")
    log("")
    log(f"Готово. Отчёт: {report}")

    return {
        "root": root,
        "out": out,
        "report": report,
        "summary": summary,
        "records": records,
        "analysis": analysis,
        "duration": time.time() - started,
    }


# ---------------------------------------------------------------------------
# Сортировка
# ---------------------------------------------------------------------------

def apply_archive(
    root,
    dest,
    *,
    move: bool = False,
    dry_run: bool = False,
    jobs: int = 8,
    progress=None,
    on_stage=None,
    log=print,
) -> dict:
    root = Path(root).expanduser()
    if not root.is_dir():
        raise ValueError(f"Папка с фото не найдена:\n{root}")
    root = root.resolve()
    dest = Path(dest).expanduser().resolve()
    if dest == root:
        raise ValueError("Папка назначения совпадает с исходной папкой.")
    if root.is_relative_to(dest):
        raise ValueError(
            "Папка назначения не должна быть родителем исходной папки.\n"
            "Выберите отдельную папку, например «Фото_отсортировано»."
        )
    progress = progress or _noop_progress
    on_stage = on_stage or (lambda stage: None)

    on_stage("Поиск файлов")
    files = collect_files(root, [dest], 0)
    if not files:
        raise ValueError("В исходной папке не найдено изображений или видео.")

    mode = "перемещение" if move else "копирование"
    if dry_run:
        mode += " (проверка, без изменений)"
    log(f"Источник: {root}")
    log(f"Назначение: {dest}")
    log(f"Файлов: {len(files)}, режим: {mode}")

    on_stage("Чтение дат")
    records = scan_files(files, root, jobs, {}, light=True, progress=progress)
    counts = {"done": 0, "skip": 0, "error": 0}
    manifest: list[dict] = []
    started = time.time()

    on_stage("Проверка плана" if dry_run else ("Перемещение файлов" if move else "Копирование файлов"))
    total = len(records)
    for index, rec in enumerate(records, 1):
        year, month = rec.get("year"), rec.get("month")
        category = KIND_DIRS.get(rec.get("kind", "photo"), "Photos")
        if year:
            target_dir = dest / category / f"{year:04d}" / f"{year:04d}-{month:02d}"
        else:
            target_dir = dest / category / "NoDate"
        src = Path(rec["path"])
        target, exists = _unique_target(target_dir / src.name, rec.get("size") or 0)
        if exists or target is None:
            counts["skip"] += 1
            progress(index, total)
            continue
        if dry_run:
            if counts["done"] < 12:
                log(f"  {src.name}  →  {target.relative_to(dest)}")
            counts["done"] += 1
            progress(index, total)
            continue
        try:
            target_dir.mkdir(parents=True, exist_ok=True)
            if move:
                shutil.move(str(src), str(target))
            else:
                shutil.copy2(src, target)
            counts["done"] += 1
            manifest.append({"src": str(src), "dst": str(target), "size": rec.get("size")})
        except Exception as exc:  # noqa: BLE001
            counts["error"] += 1
            log(f"  ! Ошибка с {src.name}: {type(exc).__name__}: {exc}")
        progress(index, total)

    result = {
        "applied": not dry_run,
        "dest": dest,
        "counts": counts,
        "manifest": None,
        "duration": time.time() - started,
    }
    if dry_run:
        log("")
        log(f"Проверка: будет обработано {counts['done']}, "
            f"пропущено (уже есть) {counts['skip']}.")
        return result

    action = "move" if move else "copy"
    if manifest:
        manifest_path = _unique_manifest_path(dest, f"manifest_{action}")
        _save_json(manifest_path, {
            "version": MANIFEST_VERSION,
            "action": action,
            "created": datetime.now().isoformat(timespec="seconds"),
            "source": str(root),
            "entries": manifest,
        })
        result["manifest"] = manifest_path
        log("")
        log(f"Готово: {'перемещено' if move else 'скопировано'} {counts['done']}, "
            f"пропущено {counts['skip']}, ошибок {counts['error']} "
            f"за {result['duration']:.1f} c")
        log(f"Манифест для отмены: {manifest_path}")
    else:
        log("Новых файлов нет — все уже на месте.")
    return result


# ---------------------------------------------------------------------------
# Карантин
# ---------------------------------------------------------------------------

def collect_quarantine_selection(
    report_dir,
    *,
    list_path=None,
    rows=None,
    only=None,
    confidence=("high", "medium"),
) -> list[dict]:
    report_dir = Path(report_dir).expanduser().resolve()
    data = _load_scan_data(report_dir)
    records = data.get("records") or []
    rec_by_path = {r["path"]: r for r in records}
    root = Path(data.get("root") or ".")
    selected: list[dict] = []

    if rows is not None:
        for row in rows:
            raw = str((row or {}).get("path") or "").strip()
            if not raw or raw.startswith("#"):
                continue
            reason = (row or {}).get("reason") or "manual"
            if reason not in REASON_LABELS:
                reason = "manual"
            p = Path(raw)
            rec = rec_by_path.get(str(p)) or rec_by_path.get(str(p.expanduser()))
            if rec:
                rel = rec.get("rel")
                size = rec.get("size") or 0
            else:
                try:
                    size = p.stat().st_size
                except OSError:
                    size = int((row or {}).get("size") or 0)
                try:
                    rel = str(p.relative_to(root))
                except ValueError:
                    rel = p.name
            selected.append({"path": str(p), "rel": rel, "reason": reason, "size": size})
        return selected

    if list_path:
        list_path = Path(list_path).expanduser()
        if not list_path.is_file():
            raise ValueError(f"Файл со списком не найден:\n{list_path}")
        if list_path.suffix.lower() == ".csv":
            with list_path.open("r", encoding="utf-8-sig", newline="") as fh:
                rows = list(csv.DictReader(fh))
            entries = [(row.get("path") or "", row.get("reason") or "manual") for row in rows]
        else:
            text = list_path.read_text(encoding="utf-8-sig")
            entries = [(line, "manual") for line in text.splitlines()]
        for raw, reason in entries:
            raw = (raw or "").strip().strip('"').strip()
            if not raw or raw.startswith("#"):
                continue
            p = Path(raw)
            if reason not in REASON_LABELS:
                reason = "manual"
            rec = rec_by_path.get(str(p)) or rec_by_path.get(str(p.resolve()))
            if rec:
                rel = rec.get("rel")
                size = rec.get("size") or 0
            else:
                try:
                    size = p.stat().st_size
                except OSError:
                    size = 0
                try:
                    rel = str(p.relative_to(root))
                except ValueError:
                    rel = p.name
            selected.append({"path": str(p), "rel": rel, "reason": reason, "size": size})
        return selected

    only_set = set(only) if only else None
    conf_set = set(confidence)
    for sug in data.get("suggestions") or []:
        if only_set and sug["reason"] not in only_set:
            continue
        if sug["confidence"] not in conf_set:
            continue
        selected.append(sug)
    return selected


def quarantine_stats(selected: list[dict]) -> dict:
    by_reason: dict[str, dict] = {}
    for item in selected:
        entry = by_reason.setdefault(item["reason"], {"count": 0, "bytes": 0})
        entry["count"] += 1
        entry["bytes"] += int(item.get("size") or 0)
    return {
        "total": len(selected),
        "bytes": sum(int(i.get("size") or 0) for i in selected),
        "by_reason": by_reason,
    }


def quarantine_files(
    report_dir,
    dest,
    *,
    list_path=None,
    rows=None,
    only=None,
    confidence=("high", "medium"),
    apply: bool = False,
    progress=None,
    on_stage=None,
    log=print,
) -> dict:
    report_dir = Path(report_dir).expanduser().resolve()
    data = _load_scan_data(report_dir)
    root = Path(data.get("root") or ".")
    progress = progress or _noop_progress
    on_stage = on_stage or (lambda stage: None)
    on_stage("Подготовка списка")
    selected = collect_quarantine_selection(
        report_dir, list_path=list_path, rows=rows, only=only, confidence=confidence
    )
    if not selected:
        raise ValueError(
            "Ничего не выбрано для карантина.\n"
            "Проверьте настройки: возможно, таких кандидатов нет."
        )
    stats = quarantine_stats(selected)
    dest = Path(dest).expanduser().resolve()
    root = Path(root).expanduser().resolve()
    if dest == root or dest.is_relative_to(root) or root.is_relative_to(dest):
        raise ValueError(
            "Папка карантина не должна совпадать с архивом, находиться внутри него "
            "или содержать его. Выберите отдельную папку рядом с архивом."
        )

    log(f"Выбрано файлов: {stats['total']} ({human_size(stats['bytes'])})")
    for reason, info in sorted(stats["by_reason"].items()):
        label = REASON_LABELS.get(reason, "Выбранные вручную")
        log(f"  • {label}: {info['count']} шт., {human_size(info['bytes'])}")
    log("")

    result = {
        "applied": bool(apply),
        "dest": dest,
        "stats": stats,
        "moved": 0,
        "skipped": 0,
        "missing": 0,
        "errors": 0,
        "manifest": None,
    }
    if not apply:
        log("Это проверка. Файлы не изменялись.")
        return result

    manifest: list[dict] = []
    touched_dirs: set[Path] = set()
    on_stage("Перенос в карантин")
    total = len(selected)
    for index, item in enumerate(selected, 1):
        src = Path(item["path"])
        if not src.is_file():
            result["missing"] += 1
            progress(index, total)
            continue
        rel = _sanitize_rel(item.get("rel") or src.name)
        target = dest / item["reason"] / rel
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            if target.exists():
                if target.stat().st_size == src.stat().st_size:
                    result["skipped"] += 1
                    progress(index, total)
                    continue
                target = target.with_name(f"{target.stem}~{int(time.time())}{target.suffix}")
            shutil.move(str(src), str(target))
            result["moved"] += 1
            manifest.append({"src": str(src), "dst": str(target),
                             "size": item.get("size") or 0})
            parent = src.parent
            while parent != root and parent.is_relative_to(root):
                touched_dirs.add(parent)
                parent = parent.parent
        except Exception as exc:  # noqa: BLE001
            result["errors"] += 1
            log(f"  ! Ошибка с {src.name}: {type(exc).__name__}: {exc}")
        progress(index, total)

    # Если после переноса папка опустела — переносим и её, чтобы не оставлять
    # пустую структуру в архиве. Глубокие папки обрабатываем первыми.
    moved_dirs: list[dict] = []
    if touched_dirs:
        on_stage("Перенос пустых папок")
        empty_root = dest / "_empty_dirs"
        for folder in sorted(touched_dirs, key=lambda p: len(p.parts), reverse=True):
            try:
                if not folder.is_dir() or any(folder.iterdir()):
                    continue
                rel_dir = folder.relative_to(root)
                target_dir = empty_root / rel_dir
                if target_dir.exists():
                    if target_dir.is_dir() and not any(target_dir.iterdir()):
                        target_dir.rmdir()
                    elif target_dir.is_dir():
                        # В карантине уже лежит эта папка с вложенными пустыми
                        # подпапками — исходная уже пуста, просто убираем её.
                        folder.rmdir()
                        moved_dirs.append({"src": str(folder), "dst": str(target_dir)})
                        continue
                    else:
                        target_dir = target_dir.with_name(
                            f"{target_dir.name}~{int(time.time())}"
                        )
                target_dir.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(folder), str(target_dir))
                moved_dirs.append({"src": str(folder), "dst": str(target_dir)})
            except Exception as exc:  # noqa: BLE001
                log(f"  ! Не удалось перенести пустую папку {folder.name}: "
                    f"{type(exc).__name__}: {exc}")
        if moved_dirs:
            log(f"Перенесено пустых папок: {len(moved_dirs)}")

    result["empty_dirs"] = len(moved_dirs)
    dest.mkdir(parents=True, exist_ok=True)
    if manifest or moved_dirs:
        manifest_path = _unique_manifest_path(dest, "undo")
        _save_json(manifest_path, {
            "version": MANIFEST_VERSION,
            "action": "quarantine",
            "created": datetime.now().isoformat(timespec="seconds"),
            "source": str(root),
            "entries": manifest,
            "dirs": moved_dirs,
        })
        result["manifest"] = manifest_path
    log("")
    log(f"Перенесено в карантин: {result['moved']}, пропущено: {result['skipped']}, "
        f"не найдено: {result['missing']}, ошибок: {result['errors']}")
    if result["manifest"]:
        log(f"Манифест для отмены: {result['manifest']}")
    return result


def quarantine_purge(
    dest,
    *,
    apply: bool = False,
    confirm: str = "",
    expected_count=None,
    expected_bytes=None,
    progress=None,
    on_stage=None,
    log=print,
) -> dict:
    """Окончательно удаляет содержимое карантина. Только по явному подтверждению."""
    dest = Path(dest).expanduser().resolve()
    if not dest.is_dir():
        raise ValueError(f"Папка карантина не найдена:\n{dest}")
    if dest.parent == dest:
        raise ValueError("Нельзя очистить корень диска.")
    progress = progress or _noop_progress
    on_stage = on_stage or (lambda stage: None)
    on_stage("Проверка карантина" if not apply else "Удаление карантина")

    files: list[Path] = []
    for dirpath, _dirnames, filenames in os.walk(dest):
        for name in filenames:
            files.append(Path(dirpath) / name)
    total = len(files)
    total_bytes = 0
    for item in files:
        try:
            total_bytes += item.stat().st_size
        except OSError:
            pass
    manifests = [
        f for f in files
        if f.suffix.lower() == ".json" and f.name.startswith(("undo_", "manifest_"))
    ]
    name_ok = any(word in dest.name.lower() for word in ("карантин", "quarantine"))
    if not (name_ok or manifests):
        raise ValueError(
            "Это не похоже на папку карантина.\n"
            "Очищать можно только папку с «карантин/quarantine» в названии "
            "или с манифестом undo_*.json."
        )

    result = {
        "preview": not apply,
        "dest": str(dest),
        "total": total,
        "bytes": total_bytes,
        "manifests": len(manifests),
        "deleted": 0,
        "errors": 0,
    }
    if not apply:
        log(f"В карантине: {total} файл(ов), {human_size(total_bytes)}.")
        log("Это проверка. Ничего не удалено.")
        return result
    if not total:
        raise ValueError("В карантине нет файлов — удалять нечего.")
    if str(confirm).strip().upper() not in ("УДАЛИТЬ", "DELETE"):
        raise ValueError("Введите слово УДАЛИТЬ, чтобы подтвердить окончательное удаление.")
    if expected_count is not None and int(expected_count) != total:
        raise ValueError(
            "Содержимое карантина изменилось после проверки. "
            "Проверьте его ещё раз."
        )
    if expected_bytes is not None and int(expected_bytes) != total_bytes:
        raise ValueError(
            "Содержимое карантина изменилось после проверки. "
            "Проверьте его ещё раз."
        )

    for index, item in enumerate(files, 1):
        try:
            item.unlink()
            result["deleted"] += 1
        except OSError as exc:
            result["errors"] += 1
            log(f"  ! {item.name}: {exc}")
        progress(index, total)
    for dirpath, _dirnames, _filenames in os.walk(dest, topdown=False):
        folder = Path(dirpath)
        if folder == dest:
            continue
        try:
            folder.rmdir()
        except OSError:
            pass
    log(f"Удалено навсегда: {result['deleted']} файл(ов), "
        f"ошибок: {result['errors']}.")
    return result


# ---------------------------------------------------------------------------
# Отмена
# ---------------------------------------------------------------------------

def undo_operation(manifest, *, apply: bool = False, progress=None,
                   on_stage=None, log=print) -> dict:
    manifest = Path(manifest).expanduser()
    if not manifest.is_file():
        raise ValueError(f"Файл манифеста не найден:\n{manifest}")
    data = _load_json(manifest, {})
    entries = data.get("entries") or []
    if not entries:
        raise ValueError("В манифесте нет записей — отменять нечего.")
    action = data.get("action")
    progress = progress or _noop_progress
    on_stage = on_stage or (lambda stage: None)
    log(f"Манифест: {manifest}")
    log(f"Действие: {action}, записей: {len(entries)}")
    log("")

    result = {
        "applied": bool(apply),
        "action": action,
        "restored": 0,
        "removed": 0,
        "conflicts": 0,
        "missing": 0,
        "errors": 0,
        "restored_dirs": 0,
    }
    on_stage("Отмена операции" if apply else "Проверка отмены")
    ordered = list(reversed(entries))
    total = len(ordered)
    for index, entry in enumerate(ordered, 1):
        src, dst = Path(entry["src"]), Path(entry["dst"])
        if not dst.exists():
            result["missing"] += 1
            progress(index, total)
            continue
        if action == "copy":
            if not src.exists():
                result["conflicts"] += 1
                progress(index, total)
                continue
            expected = entry.get("size") or 0
            try:
                if expected and dst.stat().st_size != expected:
                    result["conflicts"] += 1
                    progress(index, total)
                    continue
            except OSError:
                result["missing"] += 1
                progress(index, total)
                continue
            if apply:
                try:
                    dst.unlink()
                    result["removed"] += 1
                except OSError as exc:
                    result["errors"] += 1
                    log(f"  ! {dst}: {exc}")
            else:
                result["removed"] += 1
            progress(index, total)
            continue
        if src.exists():
            result["conflicts"] += 1
            progress(index, total)
            continue
        if apply:
            try:
                src.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(dst), str(src))
                result["restored"] += 1
            except OSError as exc:
                result["errors"] += 1
                log(f"  ! {dst}: {exc}")
        else:
            result["restored"] += 1
        progress(index, total)

    # Возвращаем пустые папки, которые уехали в карантин вместе с файлами.
    dir_entries = data.get("dirs") or []
    for entry in dir_entries:
        src_dir = Path(entry.get("src") or "")
        dst_dir = Path(entry.get("dst") or "")
        if not str(src_dir) or not str(dst_dir):
            continue
        if apply:
            try:
                src_dir.mkdir(parents=True, exist_ok=True)
                if dst_dir.is_dir() and not any(dst_dir.iterdir()):
                    dst_dir.rmdir()
                result["restored_dirs"] += 1
            except OSError as exc:
                result["errors"] += 1
                log(f"  ! Папка {src_dir}: {exc}")
        else:
            result["restored_dirs"] += 1

    if apply and action == "quarantine":
        # Убираем опустевшие папки внутри карантина, чтобы не копить пустую структуру.
        qroot = manifest.parent
        for dirpath, _dirnames, _filenames in os.walk(qroot, topdown=False):
            folder = Path(dirpath)
            if folder == qroot:
                continue
            try:
                folder.rmdir()
            except OSError:
                pass

    if action == "copy":
        verb = "Удалено копий" if apply else "Будет удалено копий"
        log(f"{verb}: {result['removed']}, пропущено: {result['conflicts']}, "
            f"нет файла: {result['missing']}, ошибок: {result['errors']}")
    else:
        verb = "Возвращено" if apply else "Будет возвращено"
        log(f"{verb}: {result['restored']}, конфликтов: {result['conflicts']}, "
            f"нет в карантине: {result['missing']}, ошибок: {result['errors']}, "
            f"папок: {result['restored_dirs']}")
    if not apply:
        log("Это проверка. Ничего не изменялось.")
    return result
