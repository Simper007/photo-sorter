#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Совместимый запуск Photo Sorter.

Раньше здесь был интерфейс на Tkinter. Теперь весь интерфейс работает в браузере,
поэтому этот файл просто открывает photo_sorter_web.py — старые ярлыки продолжают
работать.
"""

from __future__ import annotations

from photo_sorter_web import main

if __name__ == "__main__":
    raise SystemExit(main())
