# -*- coding: utf-8 -*-
"""Мини-словарь RU→EN для интерфейса и отчёта.

Перевод плоский: точные фразы + регулярные правила для чисел и единиц.
Так не нужно переписывать весь HTML на data-i18n, а непереведённые строки
остаются на русском (безопасный fallback).
"""

from __future__ import annotations

import json
import re

EN: dict[str, str] = {
    # --- шапка и вкладки ---
    "локальный сервер": "local server",
    "нет связи с сервером": "server offline",
    "Как это работает": "How it works",
    "Выход": "Exit",
    "Остановить программу": "Stop program",
    "Остановить локальный сервер Photo Sorter": "Stop the local Photo Sorter server",
    "1. Анализ": "1. Analyze",
    "2. Отчёт": "2. Report",
    "3. Карантин": "3. Quarantine",
    "4. Сортировка": "4. Sort",
    "5. Отмена": "5. Undo",
    # --- анализ ---
    "Анализ фотоархива": "Analyze photo archive",
    "Анализ архива": "Archive analysis",
    "Папка отчёта": "Report folder",
    "Выберите папку с фотографиями. Photo Sorter найдёт дубли, серии, размытые и повреждённые кадры, старые скриншоты и превью. Ничего не удаляется: выбранное можно перенести в карантин и вернуть обратно.":
        "Choose a folder with photos. Photo Sorter will find duplicates, bursts, blurry and corrupted shots, old screenshots and previews. Nothing is deleted: selected files can be moved to quarantine and restored.",
    "Папка с фотографиями": "Photos folder",
    "Обзор…": "Browse…",
    "Папка для отчёта": "Report folder",
    "Отчёт и миниатюры будут сохранены здесь. Папка отчёта не должна находиться внутри папки с фотографиями.":
        "The report and thumbnails will be saved here. The report folder must not be inside the photos folder.",
    "Отчёт и миниатюры сохраняются здесь. Папка отчёта подставляется автоматически как «имя папки с фото» + _отчет, рядом с папкой фотографий; её можно изменить. Внутри папки с фотографиями отчёт хранить нельзя.":
        "The report and thumbnails are stored here. The report folder is filled automatically as the photo folder name + _report, next to the photo folder; you can change it. The report must not be inside the photos folder.",
    "Дополнительные настройки": "Advanced settings",
    "Все фотографии анализируются полностью. Эти настройки влияют только на то, какие кадры попадут в список кандидатов.":
        "All photos are analyzed. These settings only affect which shots become candidates.",
    "Похожесть снимков": "Photo similarity",
    "Насколько похожими должны быть кадры, чтобы считаться серией.":
        "How similar shots must be to be treated as a burst.",
    "Размытые снимки": "Blurry photos",
    "Порог резкости. «Авто» подходит большинству архивов.":
        "Sharpness threshold. “Auto” works for most archives.",
    "Миниатюры и превью": "Thumbnails and previews",
    "Маленькие картинки-превью не несут ценности для фотоархива.":
        "Tiny preview images are usually not valuable in a photo archive.",
    "Старые скриншоты": "Old screenshots",
    "Скриншоты старше выбранного срока попадут в кандидаты.":
        "Screenshots older than the chosen age become candidates.",
    "Фото из мессенджеров": "Messenger photos",
    "Фото, пересланные в WhatsApp/Telegram и т. п.":
        "Photos forwarded via WhatsApp/Telegram, etc.",
    "Превью в отчёте": "Report thumbnails",
    "Больше превью — удобнее смотреть, но дольше анализ.":
        "Larger thumbnails are easier to review but take longer to build.",
    "Скорость анализа": "Analysis speed",
    "Для обычного диска оставьте «Авто».":
        "Keep “Auto” for a regular hard drive.",
    "Осторожная — меньше совпадений": "Cautious — fewer matches",
    "Стандартная": "Standard",
    "Агрессивная — больше совпадений": "Aggressive — more matches",
    "Максимальная": "Maximum",
    "Авто (рекомендуется)": "Auto (recommended)",
    "Строгая — только явно размытые": "Strict — only clearly blurry",
    "Чувствительная — больше кадров": "Sensitive — more shots",
    "Не предлагать": "Do not suggest",
    "Меньше 320 px": "Smaller than 320 px",
    "Меньше 480 px": "Smaller than 480 px",
    "Меньше 800 px": "Smaller than 800 px",
    "Старше года": "Older than a year",
    "Старше 2 лет": "Older than 2 years",
    "Старше 3 лет": "Older than 3 years",
    "Без превью": "No thumbnails",
    "Быстро — 240 px": "Fast — 240 px",
    "Обычное — 400 px": "Normal — 400 px",
    "Высокое — 600 px": "High — 600 px",
    "Экономно — 4 потока": "Economy — 4 threads",
    "Авто — 8 потоков": "Auto — 8 threads",
    "Быстро — 16 потоков (SSD)": "Fast — 16 threads (SSD)",
    "Другое": "Other",
    "Проанализировать папку": "Analyze folder",
    "Открыть отчёт": "Open report",
    "Открыть папку отчёта": "Open report folder",
    # --- отчёт (вкладка) ---
    "Отчёт": "Report",
    "Обновить": "Refresh",
    "Открыть в новой вкладке": "Open in a new tab",
    "Отметьте лишнее в отчёте и нажмите": "Mark unwanted shots in the report and press",
    "«Передать выбор в карантин»": "“Send selection to quarantine”",
    "в его верхней панели. В группах дублей можно оставить любой кадр или выбрать всю серию. У каждого раздела есть свои кнопки «Выбрать всё / Выбрать надёжные / Инвертировать / Снять всё» — они действуют только на этот раздел. Отметки сохраняются автоматически: можно закрыть вкладку и продолжить позже. Загрузить ранее сохранённый список можно кнопкой «Загрузить список (TXT)» в отчёте.":
        "in the report toolbar. In duplicate groups you can keep any shot or the whole burst. Every section has its own “Select all / Select reliable / Invert / Clear” buttons that affect only that section. Marks are saved automatically, so you can close the tab and continue later. Use “Load list (TXT)” to restore a saved list.",
    "Отчёт ещё не создан. Перейдите в раздел «1. Анализ» и проанализируйте папку.":
        "The report has not been created yet. Go to “1. Analyze” and analyze a folder.",
    # --- карантин ---
    "Карантин": "Quarantine",
    "Выбранные файлы не удаляются, а переносятся в отдельную папку с сохранением структуры. Позже их можно вернуть в разделе «Отмена».":
        "Selected files are moved to a separate folder with their structure preserved. You can restore them later in “Undo”.",
    "Куда перенести (карантин)": "Move to (quarantine)",
    "Что переносить": "What to move",
    "Выбранное в отчёте": "Selection from the report",
    "Надёжные и средние": "Reliable and medium",
    "Все кандидаты с надёжностью high и medium":
        "All candidates with high and medium confidence",
    "Только надёжные": "Reliable only",
    "Кандидаты, в которых эвристика уверена (high)":
        "Candidates the heuristics are confident about (high)",
    "Все кандидаты": "All candidates",
    "Включая low — проверьте список перед переносом":
        "Including low — review the list before moving",
    "Список из файла": "List from a file",
    "TXT или CSV с путями, например delete_list.txt":
        "TXT or CSV with paths, e.g. delete_list.txt",
    "Выбрать файл…": "Choose file…",
    "Проверить, что попадёт": "Preview what will be moved",
    "Перенести в карантин": "Move to quarantine",
    "Сначала нажмите «Проверить» — кнопка переноса включится только после проверки с этими же настройками.":
        "Press “Preview” first — moving is enabled only after a preview with the same settings.",
    "Очистка карантина": "Clean quarantine",
    "Когда всё нужное возвращено из карантина, его можно очистить навсегда. Это освобождает место, но отменить очистку уже нельзя.":
        "When everything needed is restored, the quarantine can be deleted permanently. This frees space but cannot be undone.",
    "Сначала проверьте содержимое. Кнопка удаления включится только после проверки и ввода слова":
        "Preview the contents first. Permanent deletion is enabled only after preview and typing the word",
    "УДАЛИТЬ": "DELETE",
    "Проверить карантин": "Preview quarantine",
    "Удалить навсегда": "Delete permanently",
    "объём": "size",
    "манифестов": "manifests",
    "Это окончательное удаление: вернуть файлы будет нельзя. Убедитесь, что всё нужное уже восстановлено в разделе «Отмена».":
        "This is permanent deletion: files cannot be restored. Make sure everything needed is already restored in “Undo”.",
    "Папка:": "Folder:",
    # --- сортировка ---
    "Сортировка по категориям и годам": "Sort by category and year",
    "Файлы раскладываются по папкам: тип (Фото, Видео, Скриншоты, Мессенджеры, Документы), год и месяц. По умолчанию файлы копируются — оригиналы остаются на месте.":
        "Files are arranged into folders by type (Photos, Videos, Screenshots, Messengers, Documents), year and month. By default files are copied; originals stay in place.",
    "Откуда": "From",
    "Куда": "To",
    "Режим": "Mode",
    "Копировать": "Copy",
    "Безопасно: исходные файлы остаются":
        "Safe: original files stay in place",
    "Переместить": "Move",
    "Исходные файлы будут перенесены в новую структуру (откат — в разделе «Отмена»)":
        "Original files will be moved into the new structure (undo in “Undo”)",
    "Проверить план": "Preview plan",
    "Разложить файлы": "Sort files",
    "Кнопка запуска включится после проверки плана.":
        "Sorting is enabled after the plan is previewed.",
    # --- отмена ---
    "Отмена операции": "Undo operation",
    "Верните файлы из карантина или отмените копирование/перемещение по манифесту операции. Сначала выполняется проверка, затем откат.":
        "Restore files from quarantine or undo a copy/move using the operation manifest. A preview runs first, then the undo.",
    "Манифест (JSON)": "Manifest (JSON)",
    "Последние манифесты появятся здесь после операций.":
        "Recent manifests will appear here after operations.",
    "Проверить откат": "Preview undo",
    "Выполнить отмену": "Run undo",
    "Кнопка отмены включится после проверки выбранного манифеста.":
        "Undo is enabled after the selected manifest is previewed.",
    # --- выбор папки ---
    "Выбор папки": "Choose folder",
    "Выбор файла": "Choose file",
    "Перейти": "Go",
    "Отмена": "Cancel",
    "Выбрать эту папку": "Use this folder",
    "Наверх": "Up",
    "Пусто": "Empty",
    # --- динамика главного окна ---
    "Анализ запущен.": "Analysis started.",
    "Анализ завершён": "Analysis complete",
    "Анализ завершён. Проверьте отчёт и отметьте лишнее.":
        "Analysis complete. Review the report and mark unwanted shots.",
    "Проверка карантина": "Quarantine preview",
    "Перенос в карантин": "Move to quarantine",
    "Проверка сортировки": "Sort preview",
    "Сортировка файлов": "Sort files",
    "Отмена операции": "Undo operation",
    "Проверка отмены": "Undo preview",
    "Удаление из карантина": "Delete from quarantine",
    "Подготовка…": "Preparing…",
    "Готово": "Done",
    "Ошибка": "Error",
    "Поиск файлов": "Finding files",
    "Анализ файлов": "Analyzing files",
    "Поиск дублей и серий": "Finding duplicates and bursts",
    "Создание миниатюр": "Creating thumbnails",
    "Формирование отчёта": "Building report",
    "Подготовка списка": "Preparing list",
    "Перенос пустых папок": "Moving empty folders",
    "Проверка плана": "Checking plan",
    "Чтение дат": "Reading dates",
    "Копирование файлов": "Copying files",
    "Перемещение файлов": "Moving files",
    "Удаление карантина": "Deleting quarantine",
    "Журнал операции": "Operation log",
    "Проверка": "Preview",
    "проверено": "previewed",
    "Проверить список": "Preview list",
    "План сортировки": "Sort plan",
    "Сортировка выполнена": "Sorting complete",
    "Проверка отмены": "Undo preview",
    "Отмена выполнена": "Undo complete",
    "Причина": "Reason",
    "Файлов": "Files",
    "Объём": "Size",
    "Первые файлы списка:": "First files:",
    "Папка карантина:": "Quarantine folder:",
    "Манифест для отмены:": "Undo manifest:",
    "Манифест:": "Manifest:",
    "Назначение:": "Destination:",
    "Карантин:": "Quarantine:",
    "Тип операции:": "Operation type:",
    "Будет удалено копий": "Copies to delete",
    "Удалено копий": "Copies deleted",
    "будет возвращено": "will be restored",
    "возвращено": "restored",
    "файлов": "files",
    "файла": "files",
    "файл": "file",
    "общий объём": "total size",
    "групп дублей/серий": "duplicate/burst groups",
    "лишних копий": "extra copies",
    "кандидатов": "candidates",
    "кандидатов на удаление": "candidates for removal",
    "можно освободить": "can be freed",
    "файлов просканировано": "files scanned",
    "перенесено": "moved",
    "пропущено (уже есть)": "skipped (already present)",
    "не найдено": "not found",
    "ошибок": "errors",
    "пустых папок": "empty folders",
    "удалено": "deleted",
    "освобождено": "freed",
    "будет возвращено": "will be restored",
    "возвращено": "restored",
    "конфликтов": "conflicts",
    "нет файлов": "no files",
    "Тип операции": "Operation type",
    "Карантин": "Quarantine",
    "Назначение": "Destination",
    "Отмена": "Cancel",
    "Перейти к отмене": "Go to undo",
    "Перейти к отмене": "Go to undo",
    "Проверка готова: ": "Preview ready: ",
    "Проверка отката готова.": "Undo preview ready.",
    "Отмена выполнена.": "Undo complete.",
    "Файлы в карантине. Вернуть их можно в разделе «Отмена».":
        "Files are in quarantine. Restore them in “Undo”.",
    "Карантин очищен навсегда.": "Quarantine deleted permanently.",
    "Проверка готова. Введите УДАЛИТЬ, чтобы очистить карантин.":
        "Preview ready. Type DELETE to clean the quarantine.",
    "В карантине нет файлов.": "There are no files in quarantine.",
    "Сначала нажмите «Проверить, что попадёт».":
        "Press “Preview what will be moved” first.",
    "Сначала нажмите «Проверить план».":
        "Press “Preview plan” first.",
    "Сначала нажмите «Проверить откат».":
        "Press “Preview undo” first.",
    "Сначала нажмите «Проверить карантин».":
        "Press “Preview quarantine” first.",
    "Введите слово УДАЛИТЬ для подтверждения.":
        "Type DELETE to confirm.",
    "Укажите папку с фото и папку отчёта.":
        "Choose the photos folder and the report folder.",
    "Укажите папку отчёта и папку карантина.":
        "Choose the report folder and the quarantine folder.",
    "Укажите откуда и куда.": "Choose the source and destination.",
    "Укажите манифест операции.": "Choose the operation manifest.",
    "Укажите папку карантина.": "Choose the quarantine folder.",
    "Укажите папку отчёта.": "Choose the report folder.",
    "Сервер остановлен. Закройте вкладку.": "Server stopped. You can close the tab.",
    "Photo Sorter остановлен": "Photo Sorter stopped",
    "Вкладку можно закрыть.": "You can close the tab.",
    # --- отчёт: статика ---
    "Разбор фотоархива": "Photo archive review",
    "Передать выбор в карантин": "Send selection to quarantine",
    "Скачать список (TXT)": "Download list (TXT)",
    "Загрузить список (TXT)": "Load list (TXT)",
    "Скачать CSV": "Download CSV",
    "Прогресс сохраняется автоматически": "Progress is saved automatically",
    "Группы дублей и серий": "Duplicate and burst groups",
    "зелёная рамка — файл остаётся": "green border — file stays",
    "красная рамка — попадёт в карантин": "red border — will go to quarantine",
    "«рекомендуем» — выбор скрипта": "“recommended” — script choice",
    "жёлтый бейдж «рекомендуем» — выбор скрипта":
        "yellow “recommended” badge — the script’s choice",
    "Здесь собраны похожие кадры. Скрипт предлагает оставить лучший, но вы можете нажать «Оставить» на любом другом кадре или на всей серии сразу. Кнопка «Удалить» только помечает файл: он попадёт в карантин, и его можно будет вернуть.":
        "Similar shots are grouped here. The script suggests keeping the best one, but you can press “Keep” on any other shot or the whole burst. “Delete” only marks a file: it goes to quarantine and can be restored.",
    "Все группы:": "All groups:",
    "Все файлы:": "All files:",
    "Галочка отправляет файл в карантин, «Улучшить» создаёт рядом улучшенную копию с мягкой общей коррекцией. Для RAW и видео улучшение недоступно.":
        "The checkbox sends the file to quarantine; “Improve” creates an improved copy next to it with gentle overall correction. Enhancement is unavailable for RAW and video.",
    "Выбрать всё": "Select all",
    "Выбрать надёжные": "Select reliable",
    "Инвертировать": "Invert",
    "Снять всё": "Clear all",
    "Ничего не выбрано": "Nothing selected",
    "Оставить все": "Keep all",
    "Удалить все": "Delete all",
    "Улучшить все": "Improve all",
    "Улучшить всё": "Improve all",
    "Улучшить все кадры этого раздела. Оригиналы будут отмечены в карантин.":
        "Improve all shots in this section. Originals will be marked for quarantine.",
    "«Улучшить» создаёт отдельную копию рядом с оригиналом. Если оригинал не отмечен в карантин, останутся оба файла; «Отменить» удалит улучшенную копию и оставит оригинал.":
        "“Improve” creates a separate copy next to the original. If the original is not marked for quarantine, both files remain; “Cancel” deletes the improved copy and keeps the original.",
    "Оригинал отмечен в карантин — останется улучшенная копия.":
        "Original marked for quarantine — the improved copy will remain.",
    "Оригинал остаётся, улучшенная копия тоже сохранится — будут оба файла. Чтобы оставить только оригинал, нажмите «Отменить».":
        "The original stays and the improved copy is saved too — both files remain. To keep only the original, press “Cancel”.",
    "Оригинал будет отправлен в карантин — останется только улучшенная копия.":
        "The original will be sent to quarantine — only the improved copy remains.",
    "Оригинал останется вместе с улучшенной копией — будут оба файла. Поставьте галочку слева, чтобы убрать оригинал в карантин.":
        "The original stays next to the improved copy — both files remain. Tick the checkbox on the left to move the original to quarantine.",
    "Оригинал останется вместе с улучшенной копией — будут оба файла. Нажмите «Удалить» под кадром, чтобы убрать оригинал в карантин.":
        "The original stays next to the improved copy — both files remain. Press “Delete” under the shot to move the original to quarantine.",
    "Автокоррекция": "Auto-correct",
    "Отменить": "Cancel",
    "Оригинал оставлен.": "Original kept.",
    "Улучшенный снимок сохранён; оригинал оставлен.":
        "Improved copy saved; original kept.",
    "Не удалось отменить улучшение: ": "Could not cancel improvement: ",
    "Не удалось отменить улучшение:": "Could not cancel improvement:",
    "Улучшено кадров: ": "Improved frames: ",
    "Улучшено кадров:": "Improved frames:",
    "ошибок: ": "errors: ",
    "ошибок:": "errors:",
    "рекомендуем оставить": "recommended to keep",
    "Оставить": "Keep",
    "Удалить": "Delete",
    "Другие кандидаты на удаление": "Other removal candidates",
    "Дубли и серии показаны выше, в первом разделе. Здесь — размытые, тёмные и повреждённые файлы, старые скриншоты и превью. «Надёжность» — уверенность эвристики, а не оценка ценности снимка. У каждого раздела свои кнопки выбора.":
        "Duplicates and bursts are in the first section. Here you see blurry, dark and corrupted files, old screenshots and previews. “Confidence” is the heuristic’s certainty, not the photo’s value. Every section has its own selection buttons.",
    "Превью": "Preview",
    "нет превью": "no preview",
    "Файл": "File",
    "Дата": "Date",
    "Размер": "Size",
    "Размер кадра": "Dimensions",
    "Надёжность": "Confidence",
    "Оставить вместо него": "Keep instead",
    "Улучшение": "Improve",
    "Улучшить": "Improve",
    "Осветлить": "Brighten",
    "Исправить": "Fix",
    "Улучшено": "Improved",
    "Улучшаю…": "Improving…",
    "Улучшенный:": "Improved:",
    "Улучшенный снимок сохранён:": "Improved photo saved:",
    "Не удалось:": "Failed:",
    "Не удалось прочитать файл:": "Could not read the file:",
    "Оригинал отмечен в карантин.": "Original marked for quarantine.",
    "Распределение по годам": "Distribution by year",
    "У части файлов нет EXIF и даты в имени — использована дата изменения файла":
        "Some files have no EXIF date or date in the name — the file modification date was used",
    "Как перенести выбранное в карантин": "How to move the selection to quarantine",
    "Отметьте лишнее кнопками «Удалить» в группах и галочками в списке кандидатов. Кнопки «Выбрать всё / Выбрать надёжные / Инвертировать / Снять всё» работают отдельно в каждом разделе и не затрагивают рекомендованные кадры.":
        "Mark unwanted shots with “Delete” in groups and checkboxes in the candidate list. The “Select all / Select reliable / Invert / Clear” buttons work per section and do not touch recommended shots.",
    "Нажмите «Передать выбор в карантин» в верхней панели. Если отчёт открыт отдельным файлом без приложения, скачайте список (TXT) и укажите его в шаге 3.":
        "Press “Send selection to quarantine” in the toolbar. If the report is opened without the app, download the list (TXT) and use it in step 3.",
    "В разделе «Карантин» проверьте, что попадёт, и нажмите «Перенести в карантин».":
        "In “Quarantine”, preview what will be moved and press “Move to quarantine”.",
    "Вернуть файлы можно в разделе «Отмена» по манифесту операции.":
        "Restore files in “Undo” using the operation manifest.",
    "Скрипт": "The script",
    "ничего не удаляет сам": "never deletes anything itself",
    ": выбранное только переносится в отдельную папку карантина. Окончательно удаляйте её вручную и только после проверки.":
        ": selected files are only moved to a separate quarantine folder. Delete it permanently only after reviewing.",
    "Для запуска без интерфейса:": "To run without the UI:",
    "Самые большие файлы (стоит глянуть вручную)":
        "Largest files (worth a manual look)",
    "Самые большие фото и документы (стоит глянуть вручную)":
        "Largest photos and documents (worth a manual look)",
    "Остальные фото": "Other photos",
    "Здесь собраны все фото, которые не попали в другие разделы, отсортированные по размеру от большего к меньшему. Галочка отправляет файл в карантин, «Улучшить» создаёт рядом улучшенную копию с мягкой общей коррекцией. Для RAW улучшение недоступно.":
        "All photos that did not land in other sections, sorted by size from largest to smallest. The checkbox sends a file to quarantine; “Improve” creates an improved copy next to it with gentle overall correction. Enhancement is unavailable for RAW.",
    "Все фото:": "All photos:",
    "Показывать:": "Show:",
    "Показать ещё": "Show more",
    "Назад": "Back",
    "Вперёд": "Next",
    "‹ Назад": "‹ Back",
    "Вперёд ›": "Next ›",
    "Показано {n} из {total}": "Showing {n} of {total}",
    "Сравнение:": "Compare:",
    "Оставить улучшенную": "Keep improved",
    "Отменить улучшение": "Cancel enhancement",
    "Оригинал будет отправлен в карантин — останется улучшенная копия.":
        "The original will be sent to quarantine — the improved copy stays.",
    "Удалить улучшенную копию и оставить оригинал.":
        "Delete the improved copy and keep the original.",
    "Отменить улучшение и оставить оригинал? Улучшенная копия будет удалена.":
        "Cancel the enhancement and keep the original? The improved copy will be deleted.",
    "Оригинал оставлен.": "Original kept.",
    "Все": "All",
    "Улучшить:": "Improve:",
    "Предыдущее фото": "Previous photo",
    "Следующее фото": "Next photo",
    "К удалению": "To quarantine",
    "Переделать копию:": "Redo copy:",
    "Переделать улучшенную копию с этим фильтром.":
        "Redo the improved copy with this filter.",
    "Улучшить фото (E).": "Improve photo (E).",
    "Файл будет отправлен в карантин.": "The file will be sent to quarantine.",
    "Пометка снята — файл останется.": "Mark removed — the file will stay.",
    "Улучшенная копия переделана.": "The improved copy was redone.",
    "Улучшенная копия создана — оригинал отмечен к удалению.":
        "Improved copy created — the original is marked for quarantine.",
    "Фото повёрнуто по часовой стрелке.": "Photo rotated clockwise.",
    "Фото повёрнуто против часовой стрелки.": "Photo rotated counterclockwise.",
    "Не удалось повернуть: ": "Could not rotate: ",
    "← → — переключение · D — к удалению": "← → — switch · D — to quarantine",
    "← → — фото · E — улучшить/отменить · R / Shift+R — поворот · D — к удалению":
        "← → — photo · E — improve/cancel · R / Shift+R — rotate · D — to quarantine",
    "Обычное": "Normal",
    "Усилить": "Stronger",
    "Улучшить всё (обычно)": "Improve all (normal)",
    "Усилить всё": "Strengthen all",
    "Обычное улучшение для снимков с небольшими дефектами":
        "Normal enhancement for photos with minor defects",
    "Более агрессивная резкость для сильно размытых снимков":
        "Stronger sharpening for very blurry photos",
    "Обычное улучшение для снимков с небольшими дефектами. Оригиналы будут отмечены в карантин.":
        "Normal enhancement for photos with minor defects. Originals will be marked for quarantine.",
    "Более агрессивная резкость для сильно размытых снимков. Оригиналы будут отмечены в карантин.":
        "Stronger sharpening for very blurry photos. Originals will be marked for quarantine.",
    "Видео файлы": "Video files",
    "Нажмите на превью или имя файла, чтобы открыть видео в браузере. Если браузер не умеет воспроизводить формат, приложение автоматически готовит совместимую копию для просмотра. Галочка отправляет видео в карантин. Точные копии видео отмечены галочкой и помечены бейджем «точная копия».":
        "Click the preview or file name to play the video in the browser. If the browser cannot play the format, the app automatically prepares a compatible copy for playback. The checkbox sends the video to quarantine. Exact video copies are pre-checked and marked with the “exact copy” badge.",
    "Нажмите на превью или имя файла, чтобы открыть видео в браузере. Если браузер не умеет воспроизводить формат, приложение автоматически готовит совместимую копию для просмотра. Галочка отправляет видео в карантин.":
        "Click the preview or file name to play the video in the browser. If the browser cannot play the format, the app automatically prepares a compatible copy for playback. The checkbox sends the video to quarantine.",
    "точная копия": "exact copy",
    "оригинал": "original",
    "Формат не поддерживается браузером — готовлю совместимую копию для просмотра…":
        "The browser does not support this format — preparing a compatible copy for playback…",
    "Браузер не может воспроизвести этот файл. Нажмите «Открыть в проигрывателе» →":
        "The browser cannot play this file. Press “Open in the media player” →",
    "Оригинал и улучшенная копия рядом": "Original and improved copy side by side",
    "Оригинал": "Original",
    "Улучшенная копия": "Improved copy",
    "Клик по миниатюре открывает оригинал; если улучшенная копия уже создана, она показана рядом.":
        "Clicking a thumbnail opens the original; if an improved copy already exists, it is shown side by side.",
    "Открыть оригинал": "Open original",
    "Открыть улучшенную": "Open improved",
    "Все видео:": "All videos:",
    "Смотреть": "Play",
    "Видео": "Video",
    "Закрыть": "Close",
    "Открыть в новой вкладке": "Open in a new tab",
    "Открыть в проигрывателе": "Open in the media player",
    "Браузер не может воспроизвести этот формат. Откройте файл в проигрывателе.":
        "The browser cannot play this format. Open the file in the media player.",
    "Браузер не может воспроизвести этот файл. Откройте его в проигрывателе.":
        "The browser cannot play this file. Open it in the media player.",
    "Кадр": "Frame",
    "Тип": "Type",
    "Категории и источники дат": "Categories and date sources",
    "Категория": "Category",
    "Файлов": "Files",
    "Объём": "Size",
    "Откуда взята дата": "Where the date came from",
    "Дата изменения файла": "File modification date",
    "Имя файла": "File name",
    "EXIF (дата съёмки)": "EXIF (capture date)",
    "Фото": "Photos",
    "Видео": "Videos",
    "Скриншоты": "Screenshots",
    "Мессенджеры": "Messengers",
    "Документы и текст": "Documents & text",
    "Арт / обои": "Artwork",
    "Документы": "Documents",
    "Картинка / арт / обои": "Artwork / wallpaper",
    "Фото текста / документ": "Text / document photo",
    "Точная копия файла": "Exact duplicate",
    "Почти копия / серия": "Near duplicate / burst",
    "Размытый снимок": "Blurry photo",
    "Маленький файл / превью": "Tiny file / preview",
    "Повреждённый файл": "Corrupted file",
    "Слишком тёмный кадр": "Too dark",
    "Пересвеченный кадр": "Overexposed",
    "Старый скриншот": "Old screenshot",
    "Старое фото из мессенджера": "Old messenger photo",
    "Не удалось: ": "Failed: ",
    "Не удалось сохранить прогресс": "Could not save progress",
    "Не удалось прочитать файл: ": "Could not read the file: ",
    "Не удалось подключиться к локальному серверу: ":
        "Could not connect to the local server: ",
    "Локальный сервер недоступен — скачан delete_list.txt.":
        "Local server is unavailable — delete_list.txt downloaded.",
    "Фото Sorter": "Photo Sorter",
    "Photo Sorter · отчёт можно открыть в любом браузере. При запуске через приложение изображения и превью отдаёт локальный сервер; при открытии файла напрямую — браузер.":
        "Photo Sorter · the report can be opened in any browser. When launched via the app, images and thumbnails are served by the local server; when opened as a file — by the browser.",
}

ATTR_EN: dict[str, str] = {
    "Отчёт Photo Sorter": "Photo Sorter report",
    "C:\\Users\\...\\Фото_отчет": "C:\\Users\\...\\Photo_report",
    "Остановить локальный сервер Photo Sorter": "Stop the local Photo Sorter server",
    "Введите УДАЛИТЬ": "Type DELETE",
    "Передать отмеченные файлы в раздел «Карантин» приложения":
        "Send marked files to the app’s Quarantine",
    "Скачать список путей для командной строки":
        "Download a list of paths for the command line",
    "Отметить фотографии из сохранённого ранее TXT/CSV":
        "Mark photos from a previously saved TXT/CSV",
    "Отметить все кадры, кроме рекомендованных к сохранению":
        "Mark all shots except recommended ones",
    "Отметить надёжных кандидатов, кроме рекомендованных кадров":
        "Mark reliable candidates except recommended shots",
    "Инвертировать выбор, не затрагивая рекомендованные кадры":
        "Invert selection without touching recommended shots",
    "Улучшить рекомендованный кадр и оставить его вместо остальных":
        "Improve the recommended shot and keep it instead of the rest",
    "Создать улучшенные копии для всех кадров серии; выбор оригинала или улучшенного — под каждым кадром":
        "Create improved copies for every shot in the burst; choose original or improved under each shot",
    "Улучшить все кадры этого раздела. Оригиналы будут отмечены в карантин.":
        "Improve all shots in this section. Originals will be marked for quarantine.",
    "Оставить все кадры этой серии": "Keep all shots in this burst",
    "Пометить на удаление все кадры серии, включая рекомендованный":
        "Mark all shots in the burst for removal, including the recommended one",
    "Отметить всех кандидатов этого раздела":
        "Mark all candidates in this section",
    "Отметить только надёжных кандидатов этого раздела":
        "Mark only reliable candidates in this section",
    "Инвертировать выбор в этом разделе": "Invert selection in this section",
    "Снять все отметки в этом разделе": "Clear all marks in this section",
    "Отметить все файлы этого раздела": "Mark all files in this section",
    "Улучшить все поддерживаемые файлы этого раздела. Оригиналы будут отмечены в карантин.":
        "Improve all supported files in this section. Originals will be marked for quarantine.",
    "Отметить все видео": "Select all videos",
    "Инвертировать выбор видео": "Invert video selection",
    "Снять все отметки видео": "Clear all video marks",
    "Предыдущее фото (←)": "Previous photo (←)",
    "Следующее фото (→)": "Next photo (→)",
    "Повернуть против часовой (Shift+R)": "Rotate counterclockwise (Shift+R)",
    "Повернуть по часовой (R)": "Rotate clockwise (R)",
    "Предыдущее видео (←)": "Previous video (←)",
    "Следующее видео (→)": "Next video (→)",
    "Создать улучшенную копию, оригинал отметить в карантин":
        "Create an improved copy and mark the original for quarantine",
    "Обычное улучшение для снимков с небольшими дефектами. Оригиналы будут отмечены в карантин.":
        "Normal enhancement for photos with minor defects. Originals will be marked for quarantine.",
    "Более агрессивная резкость для сильно размытых снимков. Оригиналы будут отмечены в карантин.":
        "Stronger sharpening for very blurry photos. Originals will be marked for quarantine.",
    "Обычное улучшение для снимков с небольшими дефектами":
        "Normal enhancement for photos with minor defects",
    "Более агрессивная резкость для сильно размытых снимков":
        "Stronger sharpening for very blurry photos",
    "Предыдущее фото": "Previous photo",
    "Следующее фото": "Next photo",
    "Предыдущая страница": "Previous page",
    "Следующая страница": "Next page",
    "Сколько фото показывать в этом разделе за раз":
        "How many photos to show in this section at a time",
    "Отчёт ещё не создан. Сначала выполните анализ.":
        "The report has not been created yet. Run an analysis first.",
    "Сначала выполните анализ.": "Run an analysis first.",
    "Сервер недоступен": "Server unavailable",
}

# Глобальные замены для чисел/единиц/динамических фраз.
RULES: list[tuple[str, str]] = [
    (r"^Источник: (.+)$", r"Source: \1"),
    (r"^Отчёт создан: (.+)$", r"Report created: \1"),
    (r"^Диапазон дат: (.+)$", r"Date range: \1"),
    (r"^У части файлов нет EXIF и даты в имени — использована дата изменения файла \((\d+) шт\.\)\. Она может совпадать с датой копирования, поэтому такие снимки стоит проверить вручную\.$",
     r"Some files have no EXIF or date in the name — the file modification date was used (\1 pcs). It may be the copy date, so review these shots manually."),
    (r"^Файлов без даты \(попали в NoDate\): (\d+)\. Повреждённых: (\d+)\. Без поддержки формата: (\d+)\.$",
     r"Files without a date (NoDate): \1. Corrupted: \2. Unsupported format: \3."),
    (r"^Выбор: (\d+)$", r"Selection: \1"),
    (r"^Проверка: будет перенесено (\d+) файл(?:\(ов\)|ов|а)?, (.+)$",
     r"Preview: \1 file(s) will be moved, \2"),
    (r"^Готово: перенесено в карантин (\d+) файл(?:\(ов\)|ов|а)?$",
     r"Done: \1 file(s) moved to quarantine"),
    (r"^Карантин очищен: удалено (\d+) файл(?:\(ов\)|ов|а)?$",
     r"Quarantine cleaned: \1 file(s) deleted"),
    (r"^Выбрано к карантину: (\d+)$", r"Selected for quarantine: \1"),
    (r"^Сейчас выбрано: (\d+) файл(?:\(ов\)|ов|а)?(?:, (.+))?$",
     r"Selected: \1 file(s)\2"),
    (r"^К удалению: (\d+) из (\d+)$", r"To quarantine: \1 of \2"),
    (r"^Вся серия остаётся$", "The whole burst is kept"),
    (r"^Прогресс сохранён: (\d+) файл(?:\(ов\)|ов|а)?$", r"Progress saved: \1 file(s)"),
    (r"^Восстановлено отметок: (\d+)$", r"Restored marks: \1"),
    (r"^Загружено из файла: (\d+) отметок(.*)$", r"Loaded from file: \1 marks\2"),
    (r"· не найдено в отчёте: (\d+)", r"· not found in report: \1"),
    (r"^Улучшенный снимок сохранён: (.+)$", r"Improved photo saved: \1"),
    (r"^Улучшенный: (.+)$", r"Improved: \1"),
    (r"^Не удалось: (.+)$", r"Failed: \1"),
    (r"^Выбор передан в Photo Sorter: (\d+) файл(?:\(ов\)|ов|а)?\.$",
     r"Selection sent to Photo Sorter: \1 file(s)."),
    (r"^В карантине: (\d+) файл(?:\(ов\)|ов|а)?, (.+?)\. Это проверка\. Ничего не удалено\.$",
     r"In quarantine: \1 file(s), \2. Preview only. Nothing deleted."),
    (r"^В карантине: (\d+) файл(?:\(ов\)|ов|а)?, (.+)$", r"In quarantine: \1 file(s), \2"),
    (r"^Выбрано файлов: (\d+) \((.+)\)$", r"Files selected: \1 (\2)"),
    (r"^Кандидатов на удаление: (\d+) \(потенциально (.+)\)$",
     r"Candidates for removal: \1 (potentially \2)"),
    (r"^Файлов: (\d+) \((.+)\)$", r"Files: \1 (\2)"),
    (r"^Групп дублей/серий: (\d+), лишних копий: (\d+)$",
     r"Duplicate/burst groups: \1, extra copies: \2"),
    (r"^Перенесено в карантин: (\d+), пропущено: (\d+), не найдено: (\d+), ошибок: (\d+)$",
     r"Moved to quarantine: \1, skipped: \2, not found: \3, errors: \4"),
    (r"^Удалено навсегда: (\d+) файл(?:\(ов\)|ов|а)?, ошибок: (\d+)\.$",
     r"Deleted permanently: \1 file(s), errors: \2."),
    (r"^В карантине: (\d+) файл\(ов\)", r"In quarantine: \1 file(s)"),
    (r"^(\d+) файл\(ов\)$", r"\1 file(s)"),
    (r"^В карантине: (\d+) файл(?:\(ов\)|ов|а)?, (.+?)\. Это проверка\. Ничего не удалено\.$",
     r"In quarantine: \1 file(s), \2. Preview only. Nothing deleted."),
    (r"^Проверка готова: (\d+) файл(?:\(ов\)|ов|а)?\. Можно переносить\.$",
     r"Preview ready: \1 file(s). You can move them."),
    (r"^(\d+) файл(?:\(ов\)|ов|а)?$", r"\1 file(s)"),
    (r"(\d+) файл\(ов\)", r"\1 file(s)"),
    (r"(\d+) файл(?:\(ов\)|ов|а)?", r"\1 file(s)"),
    (r"(\d+) шт\.", r"\1 pcs."),
    (r"(\d+[.,]\d+) Б", r"\1 B"),
    (r"(\d+[.,]\d+) КБ", r"\1 KB"),
    (r"(\d+[.,]\d+) МБ", r"\1 MB"),
    (r"(\d+[.,]\d+) ГБ", r"\1 GB"),
    (r"(\d+[.,]\d+) ТБ", r"\1 TB"),
    (r"(\d+) Б", r"\1 B"),
    (r"(\d+) КБ", r"\1 KB"),
    (r"(\d+) МБ", r"\1 MB"),
    (r"(\d+) ГБ", r"\1 GB"),
    (r"(\d+) ТБ", r"\1 TB"),
    (r"^— (\d+) файл(?:\(ов\)|ов|а)? · (.+)$", r"— \1 file(s) · \2"),
    (r"^— (\d+) шт\. · (.+)$", r"— \1 pcs · \2"),
    (r"^Показано (\d+)[–-](\d+) из (\d+)$", r"Showing \1–\2 of \3"),
    (r"^Показано (\d+) из (\d+)$", r"Showing \1 of \2"),
    (r"^(\d+) из (\d+)$", r"\1 of \2"),
]


def _js() -> str:
    data = json.dumps(EN, ensure_ascii=False)
    attrs = json.dumps(ATTR_EN, ensure_ascii=False)
    js_rules = [
        (pattern, re.sub(r"\\(\d+)", r"$\1", replacement))
        for pattern, replacement in RULES
    ]
    rules = json.dumps(js_rules, ensure_ascii=False)
    return f"""
const PS_I18N = {data};
const PS_ATTR = {attrs};
const PS_RULE_DATA = {rules};
const PS_RULES = PS_RULE_DATA.map(([p, r]) => [new RegExp(p), r]);
let PS_I18N_ENABLED = false;
function psTranslate(value) {{
  if (!PS_I18N_ENABLED) return value;
  if (value == null) return value;
  const s = String(value);
  const collapsed = s.replace(/\\s+/g, " ").trim();
  if (!collapsed) return s;
  const lead = (s.match(/^\\s*/) || [""])[0];
  const trail = (s.match(/\\s*$/) || [""])[0];
  let out = PS_I18N[collapsed];
  if (out === undefined && collapsed.endsWith(":")) {{
    const base = PS_I18N[collapsed.slice(0, -1)];
    if (base !== undefined) out = base + ":";
  }}
  if (out === undefined) {{
    out = collapsed;
    for (const [re, dst] of PS_RULES) out = out.replace(re, dst);
  }}
  if (out === collapsed) return s;
  return lead + out + trail;
}}
function psTranslateTree(root) {{
  if (!root) return;
  const nodes = [];
  const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
  let node;
  while ((node = walker.nextNode())) nodes.push(node);
  nodes.forEach((item) => {{
    const parent = item.parentElement;
    if (!parent) return;
    if (["SCRIPT", "STYLE", "TEXTAREA", "PRE"].includes(parent.tagName)) return;
    const translated = psTranslate(item.nodeValue);
    if (translated !== item.nodeValue) item.nodeValue = translated;
  }});
  root.querySelectorAll("[placeholder],[title]").forEach((el) => {{
    if (el.placeholder && PS_ATTR[el.placeholder]) el.placeholder = PS_ATTR[el.placeholder];
    if (el.title && PS_ATTR[el.title]) el.title = PS_ATTR[el.title];
  }});
}}
"""


I18N_JS = _js()
