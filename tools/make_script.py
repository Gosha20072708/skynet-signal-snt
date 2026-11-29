# -*- coding: utf-8 -*-
"""Собирает PDF со сценарием защиты на три минуты.

Это не пересказ презентации, а то, что говорят вслух: пять слайдов,
остальные пропускаются и сжимаются в одну фразу. Числа подставляются из
датасета и разборов, поэтому после прогона сценарий не разойдётся со
слайдами.

Запуск: python tools/make_script.py
Результат: presentation/SkyNet_Signal_script.pdf
"""

from __future__ import annotations

import sys
from pathlib import Path

from reportlab.lib.pagesizes import A4
from reportlab.lib.utils import simpleSplit
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from tools.make_presentation import gather, plural   # noqa: E402

OUT = ROOT / "presentation" / "SkyNet_Signal_script.pdf"

# Те же фирменные цвета, что и в презентации
GREEN = (0x36 / 255, 0x76 / 255, 0x15 / 255)
LIME = (0x5B / 255, 0xBB / 255, 0x24 / 255)
INK = (0x2A / 255, 0x2F / 255, 0x34 / 255)
MUTED = (0x51 / 255, 0x5B / 255, 0x5E / 255)
PALE = (0xD9 / 255, 0xDC / 255, 0xD3 / 255)
ALARM = (0xB3 / 255, 0x43 / 255, 0x2C / 255)

W, H = A4
M = 46          # поля
LEAD = 13.0     # межстрочный интервал основного текста


def register_fonts() -> tuple[str, str]:
    base = Path("C:/Windows/Fonts")
    try:
        pdfmetrics.registerFont(TTFont("ArialRu", str(base / "arial.ttf")))
        pdfmetrics.registerFont(TTFont("ArialRu-Bold", str(base / "arialbd.ttf")))
        return "ArialRu", "ArialRu-Bold"
    except Exception:
        return "Helvetica", "Helvetica-Bold"


REG, BOLD = register_fonts()


class Page:
    """Простой поток сверху вниз: без фреймов, зато видно, где что стоит."""

    def __init__(self, c: canvas.Canvas, title: str, subtitle: str = ""):
        self.c = c
        self.y = H - M
        self.c.setFillColorRGB(*INK)
        self.c.setFont(BOLD, 19)
        self.c.drawString(M, self.y, title)
        self.y -= 16
        if subtitle:
            self.c.setFont(REG, 10)
            self.c.setFillColorRGB(*MUTED)
            self.c.drawString(M, self.y, subtitle)
            self.y -= 12
        self.rule(LIME, 1.6)
        self.y -= 14

    def rule(self, color=PALE, width=0.8):
        self.c.setStrokeColorRGB(*color)
        self.c.setLineWidth(width)
        self.c.line(M, self.y, W - M, self.y)

    def space(self, points: float):
        self.y -= points

    def para(self, text: str, size=10.5, color=INK, font=None, x=M, width=None,
             lead=LEAD):
        font = font or REG
        width = width or (W - 2 * M - (x - M))
        self.c.setFont(font, size)
        self.c.setFillColorRGB(*color)
        for line in simpleSplit(text, font, size, width):
            self.c.drawString(x, self.y, line)
            self.y -= lead
        return self

    def block(self, slide: str, timing: str, title: str, lines: list[str]):
        """Один слайд сценария: плашка слева, реплики справа."""
        top = self.y
        self.c.setFillColorRGB(*GREEN)
        self.c.setFont(BOLD, 10)
        self.c.drawString(M, top - 1, slide)
        self.c.setFont(REG, 9.5)
        self.c.setFillColorRGB(*MUTED)
        self.c.drawString(M, top - 14, timing)

        left = M + 76
        self.y = top
        self.para(title, size=12, font=BOLD, x=left, lead=16)
        self.space(2)
        for line in lines:
            self.para(line, x=left, lead=LEAD)
            self.space(4)
        self.space(4)
        self.rule()
        self.space(11)


def build() -> None:
    d = gather()
    agent = d["agent_buckets"]
    failed = agent.get("failed", 0)
    business = d["analyzed"] - agent.get("noise", 0)
    loss = round(100 * failed / business) if business else 0
    villages = d["by_village"]
    worst = max(villages.items(), key=lambda kv: kv[1].get("failed", 0))
    best = min(villages.items(), key=lambda kv: kv[1].get("failed", 0))

    OUT.parent.mkdir(parents=True, exist_ok=True)
    c = canvas.Canvas(str(OUT), pagesize=A4)
    c.setTitle("SkyNet Signal — сценарий защиты")

    # ----------------------------------------------------------------- стр. 1
    p = Page(c, "SkyNet Signal — что говорить, 3 минуты",
             "Показываем пять слайдов: 01 · 03 · 06 · 09 · 14 · 15. "
             "Остальные пролистываем, они закрыты одной фразой в тексте.")

    p.block("Слайд 01", "0:00 — 0:12", "Представиться и сразу к делу", [
        "Команда «52 оттенка вайбкодинга», задача 06 — аудиоаналитика живых "
        "консультаций. Наш агент называется SkyNet Signal.",
    ])

    p.block("Слайд 03", "0:12 — 0:45", "Проблема одним числом", [
        "В мобильный офис за смену заходит два десятка человек. Заявку "
        "оформляют единицы, и почему — не знает никто: записи нет, отчёта нет, "
        "память менеджера избирательна.",
        "Мы прогнали через агента %d разговоров. Вот главное число: %d%% "
        "обращений теряются прямо в разговоре — %s пришли с делом и ушли ни с "
        "чем. И половина визитов вообще не про продажу: порвали кабель, мастер "
        "не приехал, зашли поговорить. Их сегодня не считает никто."
        % (d["analyzed"], loss,
           plural(failed, "человек", "человека", "человек")),
    ])

    p.block("Слайд 06", "0:45 — 1:25", "Как это работает", [
        "Агент берёт запись смены целиком — двенадцать часов. Отрезает тишину "
        "по уровню фона этого файла, разделяет голоса и режет запись на визиты. "
        "Менеджера искать не надо: это единственный голос, который звучит весь "
        "день, он находится сам.",
        "Дальше каждый разговор: зачем человек пришёл, что сделал менеджер по "
        "пятнадцати шагам скрипта, чем кончилось и с каким настроением человек "
        "ушёл. Отдельно — что менеджер сделал лишнего: навязал услугу, обвинил "
        "клиента, пообещал нереальный срок.",
        "Главное: агент не цитирует разговор, он называет номер реплики. "
        "Выдумать цитату нельзя — номера проверяет валидатор, ответ без ссылки "
        "он не принимает.",
    ])

    p.block("Слайд 09", "1:25 — 2:10", "Панель и честные цифры", [
        "Вот что видит руководитель: шесть чисел смены, чем закончились визиты, "
        "активность по дням недели, сравнение посёлков. Любое замечание "
        "раскрывается в реплику — клик, и видно то самое место в расшифровке.",
        "Живых записей у нас не было ни одной, датасет мы построили сами: %s, "
        "%d смен, три посёлка с характером. Разметка пишется в момент сборки "
        "диалога и разойтись с текстом не может."
        % (plural(d["visits"], "разговор", "разговора", "разговоров"),
           d["shifts"]),
        "На всех %d визитах: тип визита — %d%%, итог визита — %d%%, точность "
        "замечаний %.2f, выводов без ссылки на реплику — ноль."
        % (d["analyzed"], d["type"], d["outcome"], d["precision"]),
        "И вывод, которого мы не ждали: самый денежный посёлок теряет %d "
        "обращений, самый бедный — %d. Выручка выше там, где работают хуже."
        % (worst[1].get("failed", 0), best[1].get("failed", 0)),
    ])

    p.block("Слайд 14", "2:10 — 2:45", "Что это даёт SkyNet", [
        "Потери перестают быть фразой «конверсия упала»: это список визитов с "
        "фамилией менеджера и номером реплики, на которой всё сломалось.",
        "Промах видно как привычку — за смену случайность, за месяц система. "
        "И %s, после которых человек ушёл раздражённее, чем пришёл: это будущие "
        "отключения."
        % plural(d["worsened"], "визит", "визита", "визитов"),
        "Пилот: два вагончика, четыре недели, петличный микрофон на менеджере и "
        "микрофон на столе. Запись — персональные данные: информирование и "
        "обезличивание решаем до первого включения микрофона.",
    ])

    p.block("Слайд 15", "2:45 — 3:00", "Закрыть", [
        "Код открыт, ссылка на слайде. Спасибо — готовы к вопросам.",
    ])

    c.showPage()

    # ----------------------------------------------------------------- стр. 2
    p = Page(c, "Шпаргалка", "Цифры под рукой и ответы на то, что спросят")

    p.para("Цифры", size=12, font=BOLD, color=GREEN)
    p.space(6)
    numbers = [
        ("Разобрано визитов", "%d из %d смен" % (d["analyzed"], d["shifts"])),
        ("Потеряно обращений", "%d, это %d%% деловых визитов" % (failed, loss)),
        ("Тип визита / итог / корзина",
         "%d%% / %d%% / %d%%" % (d["type"], d["outcome"], d["bucket"])),
        ("Замечания", "точность %.2f, полнота %.2f"
         % (d["precision"], d["recall"])),
        ("Выводов без ссылки на реплику", "%d%%" % d["ungrounded"]),
        ("Ушли хуже, чем пришли", "%d визитов" % d["worsened"]),
        ("Менеджер сделал лишнее", "%d визитов" % d["overreach"]),
        ("Потери по посёлкам",
         "%s — %d, %s — %d"
         % (worst[0], worst[1].get("failed", 0), best[0], best[1].get("failed", 0))),
        ("Речи в записи смены", "около %d%% от двенадцати часов"
         % round(d["speech_share"])),
    ]
    for caption, value in numbers:
        y = p.y
        c.setFont(REG, 10)
        c.setFillColorRGB(*MUTED)
        c.drawString(M, y, caption)
        c.setFont(BOLD, 10)
        c.setFillColorRGB(*INK)
        c.drawRightString(W - M, y, value)
        p.space(9)
        p.rule()
        p.space(9)

    p.space(8)
    p.para("Если спросят", size=12, font=BOLD, color=GREEN)
    p.space(8)
    qa = [
        ("Почему данные синтетические?",
         "Живых записей консультаций нам никто не дал, а выдумывать диалоги "
         "руками — значит выдумать и ответы. Мы написали генератор: сначала "
         "план визита, потом текст по плану, разметка пишется в тот же момент. "
         "Цены и условия настоящие, с сайта SkyNet."),
        ("Как режете запись без обучения на голосах?",
         "Энергетический порог от уровня фона этого файла плюс спектральные "
         "портреты голосов. Границу визита задаёт смена голоса посетителя: "
         "пауза внутри разговора доходит до минуты, а следующий человек заходит "
         "через двадцать секунд, по тишине резать нельзя."),
        ("Где агент ошибается?",
         "Он строже нашей разметки на деловых визитах и не умеет признавать "
         "неуверенность: поле для этого есть, но он всегда ставит «уверен». "
         "Мы это знаем и написали прямо в презентации."),
        ("Почему верить выводам?",
         "Каждый вывод привязан к номеру реплики, ответ без ссылки валидатор "
         "не принимает. Руководитель проверяет вывод за три секунды, не "
         "переслушивая запись."),
    ]
    for question, answer in qa:
        p.para(question, size=10.5, font=BOLD)
        p.space(1)
        p.para(answer, size=10, color=MUTED)
        p.space(9)

    p.space(4)
    p.rule()
    p.space(14)
    p.para("Если показываете видео (слайд 08)", size=12, font=BOLD, color=GREEN)
    p.space(8)
    p.para("Запись идёт минуту — это треть выступления. Включайте её на словах "
           "«вот что видит руководитель» и останавливайте через 35–40 секунд, "
           "сняв при этом второй и третий абзацы слайда 09: цифры назовёте "
           "уже на слайде 14.", size=10, color=INK)
    p.space(12)
    p.para("Запасной вариант: если видео не запустится, слайд 09 — тот же "
           "экран скриншотом, рассказ не меняется.", size=10, color=MUTED)

    c.showPage()
    c.save()
    print("сценарий -> %s" % OUT)


if __name__ == "__main__":
    build()
