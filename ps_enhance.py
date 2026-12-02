#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Улучшение снимков: резкость, тёмные/пересвеченные кадры, автокоррекция.

Оригинал никогда не изменяется: рядом создаётся файл `<имя>_improved.jpg`.
"""

from __future__ import annotations

import os
from pathlib import Path

try:
    from PIL import Image, ImageEnhance, ImageFilter, ImageOps
    PIL_OK = True
except Exception:  # pragma: no cover - зависит от окружения
    Image = None  # type: ignore[assignment]
    ImageEnhance = ImageFilter = ImageOps = None  # type: ignore[assignment]
    PIL_OK = False

MODES = {"sharpen", "dark", "overexposed", "auto", "mild"}


def _unique_dest(folder: Path, stem: str) -> Path:
    dest = folder / f"{stem}_improved.jpg"
    index = 2
    while dest.exists():
        dest = folder / f"{stem}_improved_{index}.jpg"
        index += 1
    return dest


def _sharpen(img):
    # Две шкалы unsharp mask: мелкие детали + средние контуры.
    # Обычный однократный UnsharpMask на сильно размытых снимках почти незаметен.
    img = ImageOps.autocontrast(img, cutoff=0.5)
    img = ImageEnhance.Contrast(img).enhance(1.08)
    img = img.filter(ImageFilter.UnsharpMask(radius=1.1, percent=140, threshold=1))
    img = img.filter(ImageFilter.UnsharpMask(radius=3.2, percent=240, threshold=2))
    return ImageEnhance.Sharpness(img).enhance(1.4)


def _dark(img):
    img = ImageOps.autocontrast(img, cutoff=0.5)
    img = ImageEnhance.Brightness(img).enhance(1.22)
    img = ImageEnhance.Contrast(img).enhance(1.12)
    img = ImageEnhance.Color(img).enhance(1.05)
    img = img.filter(ImageFilter.UnsharpMask(radius=2.0, percent=200, threshold=2))
    return ImageEnhance.Sharpness(img).enhance(1.3)


def _overexposed(img):
    img = ImageEnhance.Brightness(img).enhance(0.82)
    img = ImageOps.autocontrast(img, cutoff=1.0)
    img = ImageEnhance.Contrast(img).enhance(1.08)
    img = img.filter(ImageFilter.UnsharpMask(radius=2.0, percent=180, threshold=2))
    return ImageEnhance.Sharpness(img).enhance(1.25)


def _auto_white_balance(img):
    """Мягкий баланс белого по средним значениям каналов (gray-world)."""
    try:
        from PIL import ImageStat
        means = ImageStat.Stat(img).mean
        avg = sum(means) / 3.0
        gains = []
        for value in means:
            if not value:
                gains.append(1.0)
            else:
                gains.append(max(0.82, min(1.18, avg / value)))
        channels = []
        for channel, gain in zip(img.split(), gains):
            channels.append(channel.point(
                lambda v, g=gain: max(0, min(255, int(v * g)))
            ))
        return Image.merge("RGB", channels)
    except Exception:
        return img


def _mild(img):
    """Очень мягкая коррекция: баланс белого, цвет, лёгкая чёткость.

    Используется для обычных (неискажённых) снимков серий и для
    сгенерированных картинок/арта, где агрессивная обработка только вредит.
    """
    img = _auto_white_balance(img)
    img = ImageOps.autocontrast(img, cutoff=0.25)
    img = ImageEnhance.Color(img).enhance(1.04)
    img = ImageEnhance.Contrast(img).enhance(1.02)
    img = img.filter(ImageFilter.UnsharpMask(radius=1.0, percent=70, threshold=4))
    return ImageEnhance.Sharpness(img).enhance(1.05)


def _auto(img):
    """Общая автокоррекция для нормальных снимков: чуть заметнее, чем mild."""
    img = _auto_white_balance(img)
    img = ImageOps.autocontrast(img, cutoff=0.5)
    img = ImageEnhance.Color(img).enhance(1.06)
    img = ImageEnhance.Contrast(img).enhance(1.04)
    img = img.filter(ImageFilter.UnsharpMask(radius=1.2, percent=100, threshold=3))
    return ImageEnhance.Sharpness(img).enhance(1.08)


_ROTATE_FORMATS = {
    ".jpg": "JPEG",
    ".jpeg": "JPEG",
    ".jpe": "JPEG",
    ".png": "PNG",
    ".webp": "WEBP",
    ".bmp": "BMP",
    ".tif": "TIFF",
    ".tiff": "TIFF",
}


def rotate_image(src, clockwise: bool = True) -> dict:
    """Поворачивает сам файл на 90° по/против часовой стрелки."""
    if not PIL_OK:
        raise ValueError(
            "Для поворота снимков нужен Pillow.\n"
            "Установите: py -m pip install pillow"
        )
    src = Path(src).expanduser().resolve()
    if not src.is_file():
        raise ValueError(f"Файл не найден:\n{src}")
    fmt = _ROTATE_FORMATS.get(src.suffix.lower())
    if not fmt:
        raise ValueError("Этот формат не поддерживается для поворота.")

    with Image.open(src) as im:
        exif = im.getexif()
        icc = im.info.get("icc_profile")
        img = ImageOps.exif_transpose(im)
        if img.mode not in {"RGB", "RGBA", "L"}:
            img = img.convert("RGB")
        img = img.rotate(-90 if clockwise else 90, expand=True)

        temp = src.with_name(src.name + ".rot.tmp")
        save_kwargs: dict = {}
        if fmt in {"JPEG", "WEBP"}:
            save_kwargs["quality"] = 95
            save_kwargs["optimize"] = True
        if fmt == "JPEG":
            save_kwargs["progressive"] = True
            try:
                exif[274] = 1  # пиксели уже повёрнуты
                if exif:
                    save_kwargs["exif"] = exif.tobytes()
            except Exception:
                pass
        if icc:
            save_kwargs["icc_profile"] = icc
        try:
            img.save(temp, fmt, **save_kwargs)
            os.replace(temp, src)
        except Exception:
            try:
                temp.unlink()
            except OSError:
                pass
            raise

    try:
        size = src.stat().st_size
    except OSError:
        size = 0
    return {
        "source": str(src),
        "path": str(src),
        "name": src.name,
        "clockwise": bool(clockwise),
        "width": img.width,
        "height": img.height,
        "bytes": size,
    }


def enhance_image(src, mode: str = "auto") -> dict:
    """Создаёт улучшенную копию и возвращает сведения о ней."""
    if not PIL_OK:
        raise ValueError(
            "Для улучшения снимков нужен Pillow.\n"
            "Установите: py -m pip install pillow"
        )
    src = Path(src).expanduser().resolve()
    if not src.is_file():
        raise ValueError(f"Файл не найден:\n{src}")
    if "_improved" in src.stem:
        raise ValueError("Это уже улучшенная копия — выберите оригинал.")
    if src.suffix.lower() not in {
        ".jpg", ".jpeg", ".jpe", ".png", ".webp", ".bmp", ".tif", ".tiff",
        ".heic", ".heif", ".avif",
    }:
        raise ValueError("Этот формат не поддерживается для улучшения.")
    mode = mode if mode in MODES else "auto"

    with Image.open(src) as im:
        exif = im.getexif()
        icc = im.info.get("icc_profile")
        img = ImageOps.exif_transpose(im).convert("RGB")
        if mode == "sharpen":
            img = _sharpen(img)
        elif mode == "dark":
            img = _dark(img)
        elif mode == "overexposed":
            img = _overexposed(img)
        elif mode == "mild":
            img = _mild(img)
        else:
            img = _auto(img)

        dest = _unique_dest(src.parent, src.stem)
        temp = dest.with_name(dest.name + ".tmp")
        exif[274] = 1  # после exif_transpose ориентация уже нормальная
        save_kwargs = {
            "quality": 92,
            "optimize": True,
            "progressive": True,
        }
        try:
            if exif:
                save_kwargs["exif"] = exif.tobytes()
        except Exception:
            pass
        if icc:
            save_kwargs["icc_profile"] = icc
        try:
            img.save(temp, "JPEG", **save_kwargs)
            os.replace(temp, dest)
        except Exception:
            try:
                temp.unlink()
            except OSError:
                pass
            raise

    try:
        size = dest.stat().st_size
    except OSError:
        size = 0
    return {
        "source": str(src),
        "path": str(dest),
        "name": dest.name,
        "mode": mode,
        "width": img.width,
        "height": img.height,
        "bytes": size,
    }
