# -*- coding: utf-8 -*-
"""Собирает eval/answers.md — ответы по каждому разговору датасета.

Файл нужен человеку: руководителю демо, тому кто проверяет агента руками,
тому кто готовит презентацию. Агент этот файл не читает (см. AGENTS.md).

Запуск: python tools/make_answers.py
"""
import json
import re
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
GT = ROOT / "data" / "ground_truth"
OUT = ROOT / "eval" / "answers.md"
SCRIPT = ROOT / "config" / "script.yaml"


def read_script():
    """Названия шагов и отклонений — из эталонного скрипта, чтобы не расходились."""
    text = SCRIPT.read_text(encoding="utf-8")
    stages = dict(re.findall(r"- id: (\w+)\n\s+name: (.+)", text))
    dev_block = text.split("deviations:")[1]
    devs = dict(re.findall(r"^  (\w+): (.+)$", dev_block, re.M))
    return stages, devs


STAGES, DEVIATIONS = read_script()

VISIT_TYPES = {
    "new_connection": "новое подключение",
    "referral_incoming": "пришёл по рекомендации",
    "referral_outgoing": "рекомендует соседа",
    "complaint_no_show": "монтажник не приехал",
    "complaint_works_badly": "работает плохо",
    "complaint_no_master": "мастера не прислали",
    "billing_question": "вопрос по списаниям",
    "equipment_question": "вопрос по оборудованию",
    "moved_in": "переехал",
    "cancel_threat": "хочет отключиться",
    "small_talk": "зашёл поговорить",
}
OUTCOMES = {
    "application": "оформлена заявка",
    "ticket": "обращение зарегистрировано",
    "resolved_onsite": "решено на месте",
    "promised_callback": "обещали перезвонить",
    "thinking": "ушёл подумать",
    "rejected": "не подошли условия",
    "churn_risk": "ушёл недовольным",
    "no_business": "не по делу, ничего не оформляли",
    "not_a_visit": "это не консультация",
}


def load_cards():
    cards = []
    for path in sorted(GT.glob("*.json")):
        cards.extend(json.loads(path.read_text(encoding="utf-8"))["cards"])
    return cards


def problems(card):
    """Что в этом визите не так: пропуски шагов и фактические ошибки."""
    out = []
    for step_id, data in card["expected_steps"].items():
        if data["status"] == "missed":
            out.append(("пропущен", STAGES.get(step_id, step_id), ""))
        elif data["status"] == "partial":
            where = ", ".join(str(i) for i in data["evidence"])
            out.append(("частично", STAGES.get(step_id, step_id),
                        "реплика %s" % where if where else ""))
    for err in card["planted_errors"]:
        out.append(("ошибка", DEVIATIONS.get(err["kind"], err["kind"]),
                    "реплика %d: %s" % (err["turn_idx"], err["truth"])))
    return out


def main():
    cards = load_cards()
    clean = [c for c in cards if not problems(c)]
    skipped = Counter(kind for c in cards for tag, kind, _ in problems(c)
                      if tag != "ошибка")
    mistakes = Counter(kind for c in cards for tag, kind, _ in problems(c)
                       if tag == "ошибка")

    lines = []
    w = lines.append
    w("# Ответы по датасету")
    w("")
    w("Для человека, а не для агента. Здесь написано, что именно не так в каждом")
    w("разговоре: какие шаги скрипта менеджер пропустил и какие фактические ошибки")
    w("допустил. Нужно, чтобы руками проверить вывод агента и чтобы на демо знать,")
    w("правильно ли он ответил.")
    w("")
    w("**Код агента и его промпты этот файл и `data/ground_truth/` не видят.**")
    w("Почему и как это обеспечить — в [AGENTS.md](../AGENTS.md).")
    w("")
    w("Собирается из разметки: `python tools/make_answers.py`. Руками не правим.")
    w("")
    w("## Коротко")
    w("")
    w("| | |")
    w("|---|---|")
    w("| Разговоров | %d |" % len(cards))
    w("| Без единой ошибки | %d |" % len(clean))
    w("| С ошибками | %d |" % (len(cards) - len(clean)))
    w("")
    w("Шаги скрипта, которые чаще всего пропускают или проходят наполовину:")
    w("")
    w("| Шаг | В скольких разговорах |")
    w("|---|---|")
    for kind, n in skipped.most_common():
        w("| %s | %d |" % (kind, n))
    w("")
    w("Фактические ошибки — их видно по каталогу и по регламенту, а не по скрипту:")
    w("")
    w("| Ошибка | В скольких разговорах |")
    w("|---|---|")
    for kind, n in mistakes.most_common():
        w("| %s | %d |" % (kind, n))
    w("")
    w("## Идеальные разговоры")
    w("")
    w("Здесь менеджер прошёл весь применимый скрипт и ничего не переврал. Агент")
    w("не должен находить тут замечаний: если находит — у него ложные срабатывания,")
    w("и руководитель перестанет ему верить быстрее, чем от пропусков.")
    w("")
    for c in clean:
        w("- `%s` — %s, %s, итог: %s" % (
            c["visit_id"], c["manager"], VISIT_TYPES.get(c["visit_type"], c["visit_type"]),
            OUTCOMES.get(c["expected_outcome"], c["expected_outcome"])))
    w("")
    w("## По смене")
    w("")

    shifts = {}
    for c in cards:
        shifts.setdefault(c["shift_id"], []).append(c)

    for shift_id, group in shifts.items():
        head = group[0]
        w("### %s, %s" % (head["village"], head["date"]))
        w("")
        w("Смена `%s`, визитов: %d. Вход: `data/shifts/%s.json`."
          % (shift_id, len(group), shift_id))
        w("")
        for c in group:
            probs = problems(c)
            extra = []
            if c.get("smalltalk_style"):
                extra.append({"polite_exit": "вежливо свернул",
                              "engaged": "поддержал и предложил услугу",
                              "brushoff": "отшил"}[c["smalltalk_style"]])
            if c.get("had_referral_hint"):
                extra.append("в разговоре названа зацепка на соседа")
            if c.get("companion_role"):
                extra.append("пришли вдвоём: %s, третий голос на записи" % c["companion_role"])
            if c.get("queue_waiting"):
                extra.append("в очереди люди")
            w("**`%s`** — %s, %s, %s (%s). Итог: %s.%s"
              % (c["visit_id"], c["manager"], c["visitor_name"],
                 VISIT_TYPES.get(c["visit_type"], c["visit_type"]),
                 "ул. %s, уч. %d" % (c["street"], c["plot"]),
                 OUTCOMES.get(c["expected_outcome"], c["expected_outcome"]),
                 (" " + "; ".join(extra) + ".") if extra else ""))
            w("")
            if not probs:
                w("- всё по скрипту, замечаний нет")
            for tag, what, where in probs:
                w("- %s: %s%s" % (tag, what, " — " + where if where else ""))
            w("")

    OUT.parent.mkdir(exist_ok=True)
    OUT.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("%s: %d visits, %d clean" % (OUT.relative_to(ROOT), len(cards), len(clean)))


if __name__ == "__main__":
    main()
