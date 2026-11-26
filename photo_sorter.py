#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Photo Sorter — командная строка (для тех, кто предпочитает кнопкам).

Браузерный интерфейс: «Запустить Photo Sorter.bat»
(запускает photo_sorter_web.py и открывает страницу в браузере).

  scan        анализ папки + HTML-отчёт + кандидаты на удаление
  apply       копирование/перемещение в структуру по категориям и годам
  quarantine  перенос выбранных файлов в карантин (ничего не удаляет)
  undo        откат copy / move / quarantine по манифесту
"""

from __future__ import annotations

import argparse
import os
import sys

from ps_actions import (
    APP_NAME,
    APP_VERSION,
    apply_archive,
    quarantine_files,
    scan_archive,
    undo_operation,
)


def setup_console() -> None:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass


def die(message: str, code: int = 2):
    print(f"\nОшибка: {message}", file=sys.stderr)
    raise SystemExit(code)


def progress_printer(label: str):
    def progress(done: int, total: int) -> None:
        print(f"\r  {label} {done}/{total}…", end="", flush=True)
        if done >= total:
            print()

    return progress


def cmd_scan(args) -> int:
    try:
        result = scan_archive(
            args.root,
            args.out,
            jobs=args.jobs,
            limit=args.limit,
            near_dup_distance=args.near_dup_distance,
            blur_threshold=args.blur_threshold,
            tiny_side=args.tiny_side,
            tiny_kb=args.tiny_kb,
            screenshot_days=args.screenshot_days,
            messenger_days=args.messenger_days,
            thumbnails=args.thumbnails,
            progress=progress_printer("анализ"),
        )
    except ValueError as exc:
        die(str(exc))
    print(f"\nОткройте отчёт в браузере:\n  {result['report']}")
    print("\nДальше:")
    print("  1) отметьте лишнее в отчёте и скачайте delete_list.txt")
    print(f'  2) python photo_sorter.py apply "{result["root"]}" --dest "D:\\Фото_отсортировано"')
    print(f'  3) python photo_sorter.py quarantine --report-dir "{result["out"]}" '
          f'--dest "D:\\Фото_карантин" --list delete_list.txt --apply')
    return 0


def cmd_apply(args) -> int:
    try:
        apply_archive(
            args.root,
            args.dest,
            move=args.move,
            dry_run=args.dry_run,
            jobs=args.jobs,
            progress=progress_printer("чтение дат"),
        )
    except ValueError as exc:
        die(str(exc))
    if args.dry_run:
        print("\nУберите --dry-run, чтобы выполнить сортировку.")
    return 0


def cmd_quarantine(args) -> int:
    try:
        result = quarantine_files(
            args.report_dir,
            args.dest,
            list_path=args.list,
            only=None if args.only.lower() == "all" else
            {x.strip() for x in args.only.split(",") if x.strip()},
            confidence={x.strip() for x in args.confidence.split(",") if x.strip()},
            apply=args.apply,
        )
    except ValueError as exc:
        die(str(exc))
    if not args.apply:
        print("\nЭто проверка. Добавьте --apply, чтобы перенести файлы в карантин.")
        print("Ничего не удаляется безвозвратно: файлы можно вернуть командой undo.")
    return 0


def cmd_undo(args) -> int:
    try:
        undo_operation(args.manifest, apply=args.apply)
    except ValueError as exc:
        die(str(exc))
    if not args.apply:
        print("\nЭто проверка. Добавьте --apply, чтобы выполнить откат.")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="photo_sorter.py",
        description="Разбор фотоархива: категории, дубли, отчёт и карантин вместо удаления. "
                    "Для работы кнопками запустите «Запустить Photo Sorter.bat»",
    )
    parser.add_argument("--version", action="version", version=f"{APP_NAME} {APP_VERSION}")
    sub = parser.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("scan", help="проанализировать папку и построить HTML-отчёт")
    s.add_argument("root", help="папка с фото")
    s.add_argument("--out", default="photo_report", help="папка для отчёта")
    s.add_argument("--jobs", type=int, default=min(8, os.cpu_count() or 4), help="потоков анализа")
    s.add_argument("--limit", type=int, default=0, help="обработать только N файлов (для теста)")
    s.add_argument("--near-dup-distance", type=int, default=6,
                   help="порог dHash для почти-дублей, 0..16 (по умолчанию 6)")
    s.add_argument("--blur-threshold", type=float, default=None,
                   help="порог резкости (по умолчанию 30 для numpy / 130 без numpy)")
    s.add_argument("--tiny-side", type=int, default=480, help="минимальная длинная сторона кадра, px")
    s.add_argument("--tiny-kb", type=int, default=0, help="минимальный размер файла, КБ (0 = не отсекать)")
    s.add_argument("--screenshot-days", type=int, default=365,
                   help="скриншоты старше N дней — в кандидаты; 0 = не предлагать")
    s.add_argument("--messenger-days", type=int, default=0,
                   help="фото из мессенджеров старше N дней — в кандидаты; 0 = выкл")
    s.add_argument("--thumbnails", type=int, default=400,
                   help="размер миниатюр отчёта, px; 0 = без миниатюр")
    s.set_defaults(func=cmd_scan)

    a = sub.add_parser("apply", help="разложить файлы по категориям и годам")
    a.add_argument("root", help="папка с фото")
    a.add_argument("--dest", required=True, help="куда раскладывать")
    a.add_argument("--move", action="store_true", help="перемещать (по умолчанию копировать)")
    a.add_argument("--dry-run", action="store_true", help="только показать план")
    a.add_argument("--jobs", type=int, default=min(8, os.cpu_count() or 4), help="потоков чтения")
    a.set_defaults(func=cmd_apply)

    q = sub.add_parser("quarantine", help="перенести выбранное в карантин")
    q.add_argument("--report-dir", required=True, help="папка отчёта из scan")
    q.add_argument("--dest", required=True, help="папка карантина")
    q.add_argument("--list", help="TXT/CSV со списком путей (из отчёта)")
    q.add_argument("--only", default="all", help="причины через запятую или all")
    q.add_argument("--confidence", default="high,medium", help="high,medium / high / medium,low")
    q.add_argument("--apply", action="store_true", help="выполнить перенос (иначе только просмотр)")
    q.set_defaults(func=cmd_quarantine)

    u = sub.add_parser("undo", help="откатить copy / move / quarantine")
    u.add_argument("--manifest", required=True, help="JSON-манифест операции")
    u.add_argument("--apply", action="store_true", help="выполнить откат (иначе только просмотр)")
    u.set_defaults(func=cmd_undo)
    return parser


def main(argv=None) -> int:
    setup_console()
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args) or 0)
    except KeyboardInterrupt:
        print("\nПрервано пользователем.")
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
