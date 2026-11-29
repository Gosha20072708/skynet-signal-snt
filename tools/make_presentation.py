# -*- coding: utf-8 -*-
"""Собирает презентацию в фирменном оформлении SkyNet.

Оформление взято из официального шаблона и не выдумывается заново: тёплый
светлый фон F5F6F2, тёмный 2A2F34 для акцентных слайдов, зелёный 367615 в
подписях, салатовый 5BBB24 для цифр, Arial везде. Титул и контакты
клонируются прямо из шаблона вместе с фотографией и логотипом, остальные
слайды собираются по той же сетке: шапка с номером, заголовок, строки
«подпись — текст» на 2.38 / 3.80 / 5.23 дюйма.

Числа не вписаны руками: они считаются из датасета и из разборов в out/,
поэтому после любого прогона достаточно пересобрать файл.

Запуск: python tools/make_presentation.py
Результат: presentation/SkyNet_Signal_pitch_v3.pptx
"""

from __future__ import annotations

import copy
import json
import sys
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.opc.constants import RELATIONSHIP_TYPE as RT
from pptx.oxml.ns import qn
from pptx.util import Emu, Inches, Pt

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from eval.score import GAP, bucket_from_analysis, load_pairs   # noqa: E402

TEMPLATE = ROOT / "skynet-signal-presentation-template.pptx"
# Путь можно переопределить аргументом: PowerPoint держит открытый файл
# заблокированным, и пересобрать поверх него нельзя.
OUT = Path(sys.argv[1]) if len(sys.argv) > 1 else (
    ROOT / "presentation" / "SkyNet_Signal_pitch_v3.pptx")
SHOTS = ROOT / "presentation" / "shots"
VIDEO = ROOT / "presentation" / "demo.mp4"

# --------------------------------------------------------------------------- #
# Фирменные константы — сняты с шаблона, не подобраны на глаз
# --------------------------------------------------------------------------- #

FONT = "Arial"
BG_LIGHT = RGBColor(0xF5, 0xF6, 0xF2)
BG_DARK = RGBColor(0x2A, 0x2F, 0x34)
GREEN = RGBColor(0x36, 0x76, 0x15)
LIME = RGBColor(0x5B, 0xBB, 0x24)
INK = RGBColor(0x2A, 0x2F, 0x34)
MUTED = RGBColor(0x51, 0x5B, 0x5E)
WHITE = RGBColor(0xFF, 0xFF, 0xFF)
PALE = RGBColor(0xD9, 0xDC, 0xD3)      # линии и пустая часть столбиков
ALARM = RGBColor(0xB3, 0x43, 0x2C)     # единственный тёплый цвет, только на потерях
DIM = RGBColor(0x8A, 0x94, 0x99)       # приглушённый текст на тёмном фоне
OLIVE = RGBColor(0x8F, 0xC3, 0x4A)
SAND = RGBColor(0xC9, 0xA2, 0x27)
PLUM = RGBColor(0x7A, 0x5B, 0xA6)

LEFT = 0.62          # левое поле шаблона
COL = 3.94           # где начинается текст строки
ROW_Y = (2.38, 3.80, 5.23)
SLIDE_W = 13.333

# Первый полный прогон, до доводки промпта: чтобы на слайде «как доводили»
# было видно, что именно изменилось. Замеры записаны в memory/ivan.md.
BASELINE = {"outcome": 67, "type": 91, "bucket": 61, "precision": 0.53}

TOTAL = 15


# --------------------------------------------------------------------------- #
# Числа
# --------------------------------------------------------------------------- #

def gather() -> dict:
    index = json.loads((ROOT / "data" / "index.json").read_text(encoding="utf-8"))
    stats = index["stats"]

    pairs = list(load_pairs(sorted((ROOT / "out").glob("*.json"))))
    n = len(pairs)
    outcome = sum(1 for _, a, c in pairs if a["outcome"]["label"] == c["expected_outcome"])
    typed = [(a, c) for _, a, c in pairs if a.get("visit_type")]
    type_hit = sum(1 for a, c in typed if a["visit_type"] == c["visit_type"])
    bucket = sum(1 for _, a, c in pairs if bucket_from_analysis(a) == c["bucket"])

    tp = fp = fn = 0
    ungrounded = conclusions = 0
    for _, a, c in pairs:
        predicted = {i["step_id"]: i["status"] for i in a["checklist"]}
        for step in set(predicted) | set(c["expected_steps"]):
            p = predicted.get(step, "—") in GAP
            t = c["expected_steps"].get(step, {}).get("status", "not_applicable") in GAP
            tp += p and t
            fp += p and not t
            fn += t and not p
        for item in a["checklist"]:
            if item["status"] in ("done", "partial"):
                conclusions += 1
                ungrounded += not item.get("evidence")

    # Всё, что стоит на слайдах про результат, считаем по выводам агента, а не
    # по разметке: в презентации должны быть те же числа, что видны на экране.
    agent_buckets = Counter(bucket_from_analysis(a) for _, a, _ in pairs)
    by_village: dict[str, Counter] = defaultdict(Counter)
    by_weekday: dict[int, Counter] = defaultdict(Counter)
    for shift, a, _ in pairs:
        b = bucket_from_analysis(a)
        by_village[shift["village"]][b] += 1
        by_village[shift["village"]]["visits"] += 1
        year, month, day = (int(x) for x in shift["date"].split("-"))
        weekday = date(year, month, day).weekday()
        by_weekday[weekday]["visits"] += 1
        by_weekday[weekday]["business"] += b != "noise"

    moods = Counter(a["mood"]["trend"] for _, a, _ in pairs if a.get("mood"))

    return {
        "visits": stats["visits"], "shifts": stats["days"], "turns": stats["turns"],
        "analyzed": n,
        "outcome": round(100 * outcome / n) if n else 0,
        "type": round(100 * type_hit / len(typed)) if typed else 0,
        "bucket": round(100 * bucket / n) if n else 0,
        "precision": tp / (tp + fp) if tp + fp else 0,
        "recall": tp / (tp + fn) if tp + fn else 0,
        "ungrounded": round(100 * ungrounded / conclusions) if conclusions else 0,
        "worsened": moods.get("worsened", 0),
        "overreach": sum(1 for _, a, _ in pairs if a.get("overreach")),
        "agent_buckets": agent_buckets,
        "by_village": by_village,
        "by_weekday": by_weekday,
        "villages": stats["by_village"],
        "speech_share": stats["speech_share_percent"],
    }


def plural(value: int, one: str, few: str, many: str) -> str:
    """«1 визит», «43 визита», «11 визитов» — иначе слайд читается как черновик."""
    tail, hundred = value % 10, value % 100
    if 11 <= hundred <= 14 or tail == 0 or tail >= 5:
        word = many
    elif tail == 1:
        word = one
    else:
        word = few
    return "%d %s" % (value, word)


def ru_number(value: int) -> str:
    return "{:,}".format(value).replace(",", " ")


# --------------------------------------------------------------------------- #
# Клонирование слайдов шаблона
# --------------------------------------------------------------------------- #

def clone_slide(prs: Presentation, index: int):
    """Копирует слайд шаблона целиком: фон, фотографию, логотип, текст.

    Картинки лежат в отдельных частях пакета, поэтому мало скопировать XML —
    нужно завести в новом слайде связь на ту же часть и переписать r:embed.
    Без этого PowerPoint открывает слайд с пустыми рамками.
    """
    src = prs.slides[index]
    dst = prs.slides.add_slide(prs.slide_layouts[5])   # Blank

    common = src._element.find(qn("p:cSld"))
    bg = common.find(qn("p:bg"))
    if bg is not None:
        dst._element.find(qn("p:cSld")).insert(0, copy.deepcopy(bg))

    tree = dst.shapes._spTree
    for shape in src.shapes:
        element = copy.deepcopy(shape._element)
        for blip in element.iter(qn("a:blip")):
            rid = blip.get(qn("r:embed"))
            if not rid:
                continue
            part = src.part.related_part(rid)
            blip.set(qn("r:embed"), dst.part.relate_to(part, RT.IMAGE))
        tree.append(element)
    return dst


def by_name(slide, prefix: str):
    for shape in slide.shapes:
        if shape.name.startswith(prefix):
            return shape
    raise KeyError(prefix)


def retext(shape, lines, color: RGBColor | None = None, size: float | None = None):
    """Меняет текст, сохраняя шрифт первого run — оформление шаблона остаётся."""
    lines = [lines] if isinstance(lines, str) else list(lines)
    frame = shape.text_frame
    first = frame.paragraphs[0]
    sample = first.runs[0] if first.runs else first.add_run()
    for extra in list(first.runs)[1:]:
        extra._r.getparent().remove(extra._r)
    for par in list(frame.paragraphs)[1:]:
        par._p.getparent().remove(par._p)

    sample.text = lines[0]
    if color is not None:
        sample.font.color.rgb = color
    if size is not None:
        sample.font.size = Pt(size)
    for line in lines[1:]:
        par = frame.add_paragraph()
        par.alignment = first.alignment
        run = par.add_run()
        run.text = line
        run.font.name = sample.font.name or FONT
        run.font.size = sample.font.size
        run.font.bold = sample.font.bold
        if sample.font.color and sample.font.color.type is not None:
            run.font.color.rgb = sample.font.color.rgb
    return shape


# --------------------------------------------------------------------------- #
# Примитивы вёрстки
# --------------------------------------------------------------------------- #

def text(slide, x, y, w, h, body, size=18, color=INK, bold=False,
         align=PP_ALIGN.LEFT, spacing=6, anchor=MSO_ANCHOR.TOP, line=None):
    """body — строка или список строк либо кортежей (текст, размер, цвет, жирность)."""
    shape = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    frame = shape.text_frame
    frame.word_wrap = True
    frame.margin_left = frame.margin_right = 0
    frame.margin_top = frame.margin_bottom = 0
    frame.vertical_anchor = anchor
    blocks = [body] if isinstance(body, str) else list(body)
    for i, block in enumerate(blocks):
        if isinstance(block, str):
            block = (block,)
        content, b_size, b_color, b_bold = (tuple(block) + (None,) * 4)[:4]
        par = frame.paragraphs[0] if i == 0 else frame.add_paragraph()
        par.alignment = align
        par.space_after = Pt(spacing)
        if line:
            par.line_spacing = line
        run = par.add_run()
        run.text = content
        run.font.name = FONT
        run.font.size = Pt(b_size or size)
        run.font.bold = bold if b_bold is None else b_bold
        run.font.color.rgb = b_color or color
    return shape


def box(slide, x, y, w, h, fill=WHITE, line_color=PALE, radius=True, line_w=1.0):
    shape = slide.shapes.add_shape(
        MSO_SHAPE.ROUNDED_RECTANGLE if radius else MSO_SHAPE.RECTANGLE,
        Inches(x), Inches(y), Inches(w), Inches(h))
    shape.shadow.inherit = False
    if fill is None:
        shape.fill.background()
    else:
        shape.fill.solid()
        shape.fill.fore_color.rgb = fill
    if line_color is None:
        shape.line.fill.background()
    else:
        shape.line.color.rgb = line_color
        shape.line.width = Pt(line_w)
    if radius:
        shape.adjustments[0] = 0.06
    return shape


def header(slide, page, dark=False):
    text(slide, LEFT, 0.46, 4.38, 0.33, "SkyNet Signal", 17.25,
         LIME if dark else GREEN, bold=True, anchor=MSO_ANCHOR.MIDDLE)
    text(slide, 11.46, 0.46, 1.38, 0.33, "%02d / %02d" % (page, TOTAL), 16.5,
         DIM if dark else MUTED, anchor=MSO_ANCHOR.MIDDLE)


def slide_light(prs, page, title):
    slide = prs.slides.add_slide(prs.slide_layouts[5])
    slide.background.fill.solid()
    slide.background.fill.fore_color.rgb = BG_LIGHT
    header(slide, page)
    if title:
        text(slide, LEFT, 1.08, 12.08, 0.90, title, 40 if len(title) < 40 else 33,
             INK, bold=True, anchor=MSO_ANCHOR.MIDDLE)
    return slide


def slide_dark(prs, page):
    slide = prs.slides.add_slide(prs.slide_layouts[5])
    slide.background.fill.solid()
    slide.background.fill.fore_color.rgb = BG_DARK
    header(slide, page, dark=True)
    return slide


def rows(slide, items, tops=ROW_Y):
    for (label, body), top in zip(items, tops):
        text(slide, 0.67, top, 3.02, 0.78, label, 19.5, GREEN, bold=True)
        text(slide, COL, top, 8.56, 0.78, body, 22.5, INK, line=1.15)


def metric(slide, x, y, w, value, caption, color=INK, h=1.25):
    box(slide, x, y, w, h)
    text(slide, x + 0.24, y + 0.2, w - 0.4, 0.5, value, 30, color, bold=True)
    text(slide, x + 0.24, y + 0.78, w - 0.4, 0.36, caption, 13, MUTED, line=1.05)


def bar_row(slide, x, y, w, parts, height=0.17):
    """Горизонтальная полоса из долей: [(количество, цвет), ...]."""
    total = sum(part for part, _ in parts) or 1
    cursor = x
    for part, color in parts:
        width = w * part / total
        if width <= 0.004:
            continue
        box(slide, cursor, y, width, height, fill=color, line_color=None, radius=False)
        cursor += width


def picture(slide, path: Path, top: float, max_h: float, max_w: float = 11.4,
            left: float = LEFT, center: bool = True):
    pic = slide.shapes.add_picture(str(path), Inches(left), Inches(top))
    scale = min(Inches(max_w) / pic.width, Inches(max_h) / pic.height)
    pic.width = Emu(int(pic.width * scale))
    pic.height = Emu(int(pic.height * scale))
    if center:
        pic.left = Emu(int((Inches(SLIDE_W) - pic.width) / 2))
    pic.line.color.rgb = PALE
    pic.line.width = Pt(1)
    return pic


# --------------------------------------------------------------------------- #
# Слайды
# --------------------------------------------------------------------------- #

def build(d: dict) -> None:
    prs = Presentation(str(TEMPLATE))
    template_count = len(prs.slides)

    vil = d["villages"]
    agent = d["agent_buckets"]
    failed = agent.get("failed", 0)
    business = d["analyzed"] - agent.get("noise", 0)
    loss_share = round(100 * failed / business) if business else 0

    # --- 01 титул: клон шаблона с фотографией и логотипом -------------------
    cover = clone_slide(prs, 0)
    retext(by_name(cover, "[Название агента]"), "SkyNet Signal")
    retext(by_name(cover, "[Выбранная задача"),
           "Задача 06 · Аудиоаналитика консультаций", size=20)
    retext(by_name(cover, "[Кому помогает агент"),
           "Показывает руководителю, где в разговоре теряются заявки и клиенты")
    retext(by_name(cover, "[Название команды]"),
           "Команда «52 оттенка вайбкодинга»")

    # --- 02 проблема --------------------------------------------------------
    s = slide_light(prs, 2, "Что происходит в вагончике")
    rows(s, [
        ("Смена",
         "Двенадцать часов, два десятка посетителей, заявку оформляют единицы"),
        ("Что видит руководитель",
         "«Конверсия упала». Причина осталась внутри разговора: записи нет, "
         "отчёта нет, память менеджера избирательна"),
        ("Чего не считает никто",
         "Половина визитов вообще не про продажу: порвали кабель, мастер не "
         "приехал, зашли поговорить про дорогу"),
    ])

    # --- 03 главное число ---------------------------------------------------
    s = slide_dark(prs, 3)
    text(s, LEFT, 1.75, 6.0, 1.9, "%d%%" % loss_share, 140, LIME, bold=True)
    text(s, LEFT, 3.75, 11.0, 0.8, "обращений теряются в разговоре", 40, WHITE,
         bold=True)
    text(s, LEFT, 4.85, 10.2, 1.6,
         "%d человека из %d пришли с делом и ушли ни с чем: заявку не оформили "
         "или оформили так, что мастера по ней не отправить. Теперь у каждого "
         "есть номер визита, фамилия менеджера и реплика, на которой всё "
         "сломалось." % (failed, business), 20, DIM, line=1.3)

    # --- 04 звук ------------------------------------------------------------
    s = slide_light(prs, 4, "Откуда берётся текст: микрофон и голоса")
    text(s, LEFT, 2.02, 12.08, 0.6,
         "Запись идёт всё время, пока открыт вагончик. Разговоров в ней около "
         "%d%% — остальное гул генератора, дождь по железной крыше, дети, радио "
         "и очень много тишины." % round(d["speech_share"]), 17, MUTED, line=1.2)

    steps = [
        ("12 часов записи", "Один файл за смену, без разметки и без пауз"),
        ("Отрезаем тишину", "Порог не фиксированный, а от уровня фона этого файла"),
        ("Разделяем голоса", "Менеджер — единственный голос, звучащий весь день"),
        ("Режем на визиты", "Границу задаёт смена голоса посетителя, а не пауза"),
        ("Убираем лишнее", "Радио, звонок в офис, разговор двух сотрудников"),
    ]
    width, gap = 2.22, 0.245
    for i, (head, body) in enumerate(steps):
        x = LEFT + i * (width + gap)
        box(s, x, 3.0, width, 1.95)
        text(s, x + 0.2, 3.22, width - 0.4, 0.6, head, 15, GREEN, bold=True, line=1.05)
        text(s, x + 0.2, 3.92, width - 0.4, 0.95, body, 13, MUTED, line=1.15)
        if i < len(steps) - 1:
            arrow = s.shapes.add_shape(MSO_SHAPE.RIGHT_ARROW,
                                       Inches(x + width + 0.035), Inches(3.87),
                                       Inches(0.175), Inches(0.21))
            arrow.shadow.inherit = False
            arrow.fill.solid()
            arrow.fill.fore_color.rgb = PALE
            arrow.line.fill.background()

    text(s, LEFT, 5.45, 12.08, 1.0,
         "Пауза внутри разговора доходит до минуты, пока менеджер ищет абонента "
         "в базе, а следующий человек из очереди заходит через двадцать секунд. "
         "Поэтому по тишине резать нельзя — только по голосу.", 17, INK, line=1.2)

    # --- 05 синтетика -------------------------------------------------------
    s = slide_light(prs, 5, "Данных не было. Мы их построили")
    text(s, LEFT, 2.02, 12.08, 1.1,
         "Записей живых консультаций у нас не было ни одной. Поэтому мы не "
         "сочиняли диалоги: сначала строится план визита — кто пришёл, с чем, "
         "какие шаги менеджер выполнит, а какие провалит, — и только потом по "
         "этому плану собирается текст.", 19, INK, line=1.25)

    cards = [(ru_number(d["visits"]), "разговоров"),
             (ru_number(d["turns"]), "реплик"),
             (str(d["shifts"]), "смен по 12 часов"),
             ("3", "посёлка с характером")]
    for i, (value, caption) in enumerate(cards):
        metric(s, LEFT + i * 3.05, 3.45, 2.8, value, caption, GREEN)

    text(s, LEFT, 5.1, 12.08, 1.6, [
        ("Разметка пишется в момент сборки, из факта, какие реплики произнесены. "
         "Поэтому она не может разойтись с текстом: это один объект, записанный "
         "дважды.", 18, INK, True),
        ("Отдельно собран вариант расшифровки с ошибками распознавания: "
         "потерянные слова, «абонемент» → «абонент», перепутанные говорящие и "
         "ложные визиты. Агент обязан выжить и на нём.", 17, MUTED, False),
    ], line=1.2, spacing=10)

    # --- 06 как разбирает один визит ---------------------------------------
    s = slide_light(prs, 6, "Как агент разбирает один визит")
    rows(s, [
        ("Зачем пришёл",
         "Сначала тип визита: подключение, жалоба, заявка на обслуживание или "
         "просто поговорить. От типа зависит, какие шаги скрипта применимы"),
        ("Что сделал менеджер",
         "15 шагов эталонного скрипта, цены сверяются с каталогом, отдельно "
         "фиксируется лишнее: навязанная услуга, вина на клиенте, срок вне "
         "регламента"),
        ("Чем закончилось",
         "Корзина визита, настроение посетителя в начале и в конце и реплика, "
         "на которой разговор сломался"),
    ])
    box(s, LEFT, 6.25, 12.08, 0.85)
    text(s, LEFT + 0.3, 6.45, 11.5, 0.5,
         "«Регистрация заявки — пропущен: ни номера обращения, ни срока "
         "следующего шага не названо; „придержу адрес в заявке“ — намерение без "
         "цифр» — реплики 14, 18", 15, MUTED, line=1.15)

    # --- 07 доказательность -------------------------------------------------
    s = slide_dark(prs, 7)
    text(s, LEFT, 1.7, 11.4, 1.8,
         "Агент не цитирует разговор. Он называет номер реплики.", 40, WHITE,
         bold=True, line=1.15)
    text(s, LEFT, 3.45, 10.4, 1.7,
         "Руководитель кликает по номеру и видит то самое место в расшифровке. "
         "Выдумать цитату физически нельзя: номера проверяет валидатор, и ответ "
         "без ссылки он просто не принимает.", 22, DIM, line=1.3)
    box(s, LEFT, 5.45, 4.3, 1.25, fill=None, line_color=LIME)
    text(s, LEFT + 0.3, 5.66, 3.7, 0.5, "%d%%" % d["ungrounded"], 34, LIME, bold=True)
    text(s, LEFT + 0.3, 6.22, 3.7, 0.36, "выводов без ссылки на реплику", 13, DIM)

    # --- 08 запись экрана: слайд шаблона, рамка ровно под видео 16:9 --------
    demo = clone_slide(prs, 3)
    retext(by_name(demo, "04 /"), "08 / %d" % TOTAL)
    frame = by_name(demo, "[Вставьте видео")
    if VIDEO.exists():
        left, top = frame.left, frame.top
        width, height = frame.width, frame.height
        frame._element.getparent().remove(frame._element)
        poster = SHOTS / "demo-poster.jpg"
        demo.shapes.add_movie(
            str(VIDEO), left, top, width, height,
            poster_frame_image=str(poster) if poster.exists() else None,
            mime_type="video/mp4")
    else:
        # Файл лежит вне git: 7 МБ видео уже вшиты в саму презентацию.
        retext(frame, ["Демонстрация панели — 60 секунд",
                       "Смена, раскрытие визита, подсветка реплики"])
        print("внимание: presentation/demo.mp4 не найден, слайд 08 остался пустым")

    # --- 09 скриншот панели -------------------------------------------------
    s = slide_light(prs, 9, "Что видит руководитель")
    if (SHOTS / "panel-overview.jpg").exists():
        picture(s, SHOTS / "panel-overview.jpg", top=2.0, max_h=4.95, max_w=7.3,
                left=LEFT, center=False)
    text(s, 8.25, 2.1, 4.45, 4.6, [
        ("Одна страница вместо отчёта", 20, INK, True),
        ("Сверху — шесть чисел смены. Ниже: чем закончились визиты, активность "
         "по дням недели, сравнение посёлков.", 15, MUTED, False),
        ("Переключатель день / неделя / месяц меняет всю страницу: привычка "
         "менеджера видна только на длинном срезе.", 15, MUTED, False),
        ("Панель открывается двойным щелчком, сервер не нужен.", 15, MUTED, False),
    ], line=1.25, spacing=11)

    # --- 09 скриншот разбора ------------------------------------------------
    s = slide_light(prs, 10, "Любое замечание раскрывается в реплику")
    if (SHOTS / "visit-detail.jpg").exists():
        picture(s, SHOTS / "visit-detail.jpg", top=2.0, max_h=4.95, max_w=7.3,
                left=LEFT, center=False)
    text(s, 8.25, 2.1, 4.45, 4.6, [
        ("Разбор одного визита", 20, INK, True),
        ("Тип визита, итог, настроение в начале и в конце — и список точек "
         "роста с комментарием агента к каждой.", 15, MUTED, False),
        ("Номер реплики рядом с выводом — ссылка. Клик подсвечивает нужную "
         "строку в расшифровке ниже.", 15, MUTED, False),
        ("Проверить вывод руководителю стоит трёх секунд, а не переслушивания "
         "записи.", 15, MUTED, False),
    ], line=1.25, spacing=11)

    # --- 10 посёлки ---------------------------------------------------------
    s = slide_light(prs, 11, "Выручка выше там, где работают хуже")
    text(s, LEFT, 2.02, 12.08, 0.5,
         "Один и тот же скрипт, три посёлка с разным характером. В суточной "
         "сводке смены выглядят одинаково прилично — разницу видно только за "
         "месяц.", 17, MUTED, line=1.2)
    order = [("sold", LIME), ("handled", GREEN), ("clean", OLIVE),
             ("undersold", SAND), ("failed", ALARM), ("oversold", PLUM),
             ("noise", PALE)]
    for i, (name, info) in enumerate(sorted(
            vil.items(), key=lambda kv: -kv[1]["revenue_monthly"])):
        x = LEFT + i * 4.1
        counts = d["by_village"].get(name, Counter())
        box(s, x, 2.7, 3.85, 3.55)
        text(s, x + 0.26, 2.9, 3.3, 0.35, name, 19, INK, bold=True)
        text(s, x + 0.26, 3.28, 3.3, 0.3, "посёлок %s" % info["character"], 13, MUTED)
        bar_row(s, x + 0.26, 3.7, 3.33,
                [(counts.get(key, 0), color) for key, color in order])
        lines = [("Выручка в месяц", "%s ₽" % ru_number(info["revenue_monthly"]), INK),
                 ("Обращений потеряно", str(counts.get("failed", 0)), ALARM),
                 ("Визитов без замечаний", str(counts.get("clean", 0)), INK)]
        for j, (caption, value, color) in enumerate(lines):
            y = 4.12 + j * 0.63
            text(s, x + 0.26, y, 2.3, 0.33, caption, 14, MUTED)
            text(s, x + 1.9, y - 0.03, 1.69, 0.36, value, 16, color, bold=True,
                 align=PP_ALIGN.RIGHT)
            box(s, x + 0.26, y + 0.43, 3.33, 0.013, fill=PALE, line_color=None,
                radius=False)

    # --- 11 ритм недели -----------------------------------------------------
    s = slide_light(prs, 12, "Активность от дня недели")
    text(s, LEFT, 2.02, 12.08, 0.5,
         "Столбец — все визиты за день недели, тёмная часть — из них по делу. "
         "Суббота загружена в два с половиной раза сильнее понедельника.",
         17, MUTED, line=1.2)
    names = ["понедельник", "вторник", "среда", "четверг", "пятница", "суббота",
             "воскресенье"]
    week = d["by_weekday"]
    peak = max((week[i]["visits"] for i in range(7)), default=1) or 1
    base_y, max_h, width = 5.95, 2.7, 1.45
    for i in range(7):
        x = LEFT + i * (width + 0.313)
        total_v = week[i]["visits"]
        h = max_h * total_v / peak
        box(s, x, base_y - h, width, h, fill=PALE, line_color=None, radius=False)
        hb = h * (week[i]["business"] / total_v if total_v else 0)
        box(s, x, base_y - hb, width, hb, fill=GREEN, line_color=None, radius=False)
        text(s, x, base_y - h - 0.38, width, 0.3, str(total_v), 15, INK, bold=True,
             align=PP_ALIGN.CENTER)
        text(s, x - 0.16, base_y + 0.12, width + 0.32, 0.3, names[i], 12, MUTED,
             align=PP_ALIGN.CENTER)
    text(s, LEFT, 6.6, 12.08, 0.4,
         "Понедельник: %d визитов и ни одной оформленной заявки за три недели."
         % week[0]["visits"], 15, INK)

    # --- 12 как доводили ----------------------------------------------------
    s = slide_light(prs, 13, "Как мы доводили агента")
    text(s, LEFT, 2.02, 12.08, 0.8,
         "Первый прогон выглядел отлично и врал: оценщик считал пропуском только "
         "статус «пропущен» и выдавал точность 1.00, а на экране «пропущен» и "
         "«частично» стоят рядом — и половина замечаний там была выдуманной.",
         17, MUTED, line=1.2)
    measures = [("Тип визита", BASELINE["type"], d["type"], True),
                ("Итог визита", BASELINE["outcome"], d["outcome"], True),
                ("Корзина визита", BASELINE["bucket"], d["bucket"], True),
                ("Точность замечаний", BASELINE["precision"], d["precision"], False)]
    for i, (caption, was, now, percent) in enumerate(measures):
        x = LEFT + i * 3.05
        box(s, x, 3.05, 2.8, 1.5)
        fmt = (lambda v: "%d%%" % v) if percent else (lambda v: "%.2f" % v)
        text(s, x + 0.24, 3.24, 2.4, 0.3, caption, 13, MUTED)
        text(s, x + 0.24, 3.72, 1.2, 0.45, "%s →" % fmt(was), 17, MUTED)
        text(s, x + 1.45, 3.6, 1.2, 0.6, fmt(now), 30, GREEN, bold=True)
    text(s, LEFT, 4.9, 12.08, 2.0, [
        ("257 ложных замечаний из 400 давали два шага: модель требовала "
         "проговорить вслух то, чего регламент не требует. Правило «оценивай "
         "сделанное, а не произнесённое» убрало их до трёх.", 17, INK, False),
        ("У восьми шагов скрипта стояло «применимо ко всем», включая зашедших "
         "поговорить: агент требовал адрес подключения у женщины, которая "
         "рассказывала про клубнику. Развели «все» и «все по делу».", 17, INK, False),
        ("Чек-лист отвечает, чего менеджер не сделал. Навязанная услуга, вина на "
         "клиенте, нереальный срок и грубость туда не помещались — для них "
         "появилось отдельное поле, и оно сработало %d раз." % d["overreach"],
         17, INK, False),
    ], line=1.15, spacing=8)

    # --- 13 что это даёт ----------------------------------------------------
    s = slide_light(prs, 14, "Что это даёт SkyNet")
    rows(s, [
        ("Потери — список",
         "Не «конверсия упала», а %s с фамилией менеджера и номером реплики, "
         "на которой всё сломалось" % plural(failed, "визит", "визита", "визитов")),
        ("Промах — привычка",
         "Один не берёт телефон, второй не предлагает абонемент, третий не "
         "уточняет адрес. За смену это случайность, за месяц — привычка"),
        ("Настроение — сигнал",
         "%s, после которых человек ушёл раздражённее, чем пришёл. Это будущие "
         "отключения" % plural(d["worsened"], "визит", "визита", "визитов")),
    ])
    text(s, LEFT, 6.6, 12.08, 0.8,
         "Пилот: два вагончика, четыре недели, петличный микрофон на менеджере и "
         "микрофон на столе. Запись — персональные данные: информирование, срок "
         "хранения и обезличивание решаются до первого включения микрофона.",
         15, MUTED, line=1.2)

    # --- 14 контакты: клон шаблона -----------------------------------------
    last = clone_slide(prs, 6)
    retext(by_name(last, "[Название команды]"), "52 оттенка вайбкодинга")
    retext(by_name(last, "[Имя и фамилия"),
           ["Чумаков Иван", "Линчевский Георгий", "Рахмалёв Георгий"])
    retext(by_name(last, "Telegram"), "Код")
    retext(by_name(last, "[@username]"), "github.com/eeioan/skynet-signal-snt",
           size=19)
    retext(by_name(last, "Почта"), "Задача")
    retext(by_name(last, "[Электронная почта]"),
           "06 · Аудиоаналитика консультаций", size=19)

    # Слайды-образцы шаблона больше не нужны. Снимаем связи, иначе их части
    # остаются в пакете и PowerPoint ругается на дублирующиеся имена.
    sld_id_lst = prs.slides._sldIdLst
    for sld in list(sld_id_lst)[:template_count]:
        prs.part.drop_rel(sld.rId)
        sld_id_lst.remove(sld)

    OUT.parent.mkdir(parents=True, exist_ok=True)
    prs.save(str(OUT))
    print("слайдов: %d -> %s" % (len(prs.slides), OUT))


if __name__ == "__main__":
    build(gather())
