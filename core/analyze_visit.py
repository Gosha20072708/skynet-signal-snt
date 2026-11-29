from __future__ import annotations

import json

from pydantic import ValidationError

from core.data import load_catalog, load_script
from core.models import Visit, VisitAnalysis
from core.validate import validate_analysis
from llm.client import AIStudioClient, AIStudioError


# Типы визита, которые консультацией не являются: зашли поговорить либо это
# вообще не разговор с посетителем.
OFFTOPIC_TYPES = ("small_talk", "not_a_visit")


def _expand_applies_to(applies_to: list[str], visit_types: list[str]) -> list[str]:
    """Разворачивает служебные слова скрипта в явный список типов визита.

    Модель не должна догадываться, что значит «all». Пока она догадывалась,
    она требовала номер заявки и адрес подключения у женщины, которая зашла
    рассказать про дорогу и прямо сказала, что ей ничего не нужно.
    """
    if "all" in applies_to:
        return list(visit_types)
    if "all_business" in applies_to:
        return [name for name in visit_types if name not in OFFTOPIC_TYPES]
    return list(applies_to)


def _compact_script(script: dict) -> list[dict]:
    visit_types = list(script["visit_types"])
    return [
        {
            "id": stage["id"],
            "name": stage["name"],
            "must": stage["must"],
            "applies_to": _expand_applies_to(stage["applies_to"], visit_types),
        }
        for stage in script["stages"]
    ]


def build_visit_prompt(visit: Visit, script: dict, catalog: dict) -> str:
    transcript = [turn.model_dump(exclude_none=True) for turn in visit.turns]
    refusal_codes = [
        "price_total",
        "price",
        "think_later",
        "timing",
        "trust",
        "competitor",
        "no_clear_next_step",
        "unknown",
    ]
    return (
        "Разбери одну очную консультацию в мобильном офисе SkyNet.\n\n"

        "ШАГ 1. Определи тип визита из VISIT_TYPES и верни его в поле visit_type. "
        "Делай это первым, до любых оценок: от типа зависит, какие этапы "
        "сценария вообще применимы. Отдельно различай два типа. small_talk — "
        "человек пришёл не за услугой, а поговорить: про погоду, урожай, дорогу, "
        "соседей, здоровье, внуков. Даже если менеджер по ходу попробовал "
        "предложить интернет, тип остаётся small_talk: важно, зачем пришёл "
        "посетитель, а не что сделал менеджер. not_a_visit — это вообще не "
        "консультация: радио в вагончике, разговор двух сотрудников между собой "
        "или звонок менеджера в офис.\n"
        "Вместе с типом верни visit_type_confidence. Ставь low, когда визит "
        "лежит на границе двух типов: равно подходят equipment_question и "
        "service_request, или complaint_works_badly и service_request. "
        "Признать неуверенность честнее, чем подогнать ответ: руководитель "
        "увидит пометку и посмотрит сам.\n"
        "Частые границы. Посетитель упомянул соседа или знакомого как источник "
        "и хочет подключиться сам — это referral_incoming, не new_connection. "
        "Он сам абонент и рекомендует соседа — referral_outgoing, не "
        "small_talk. Жалуется, что мастер не приехал по уже оформленной "
        "заявке — complaint_no_show; звонил в поддержку и мастера не "
        "прислали — complaint_no_master.\n\n"

        "ШАГ 2. Для каждого этапа посмотри его applies_to. Если твоего типа "
        "визита там нет — статус строго not_applicable, evidence пустой, "
        "по существу этап не разбирается. Это механическое правило, а не "
        "оценочное суждение. Требовать имя, адрес подключения, номер заявки, "
        "телефон или проговорённый итог у человека, который зашёл поговорить, — "
        "грубая ошибка: руководитель увидит выдуманные замечания и перестанет "
        "доверять разбору целиком.\n\n"

        "ШАГ 2.5. Два правила, без которых разбор превращается в придирки.\n"
        "Первое: оценивай то, что менеджер СДЕЛАЛ, а не то, что он не "
        "проговорил вслух. Если он запросил телефон или адрес для поиска в "
        "базе и получил их — account_check выполнен: подтверждать вслух «нашёл» "
        "регламент не требует. Если задан хотя бы один вопрос по существу "
        "проблемы и получен ответ — problem выполнен. Если названы улица и "
        "участок — address выполнен, площадь дома и этажность не нужны.\n"
        "Второе: ticket выполнен только если прозвучали И номер обращения, И "
        "срок следующего шага. Номер — это цифры; «оформляю», «зарегистрирую», "
        "«передам мастеру» без цифрового номера это намерение, а не "
        "выполненный шаг. Номер без срока или срок без номера — partial. "
        "Ни того, ни другого — missed, что бы менеджер ни обещал.\n"
        "Третье: не превращай разбор в придирки. problem выполнен, если задан "
        "один уточняющий вопрос по существу и на него ответили, — второго "
        "вопроса регламент не требует. offer выполнен, если прозвучало "
        "конкретное решение: название тарифа, абонемента или оформление вызова "
        "мастера. cost_clarity выполнен, если месячная плата и подключение "
        "названы отдельными числами; перечислять оборудование, о котором не "
        "спрашивали, не обязательно. Отсутствие подробностей, которых никто не "
        "просил, не делает шаг выполненным наполовину.\n\n"

        "ШАГ 3. Применимые этапы оцени по полю must. done — must выполнен "
        "полностью. partial — часть must выполнена, а часть нет, и в comment ты "
        "обязан назвать именно ту часть, которой не хватило. missed — из must не "
        "сделано ничего. unknown — в расшифровке нет оснований судить, и тогда "
        "этот step_id уходит ещё и в insufficient. partial — это не способ уйти "
        "от решения: если колеблешься между done и missed, выбирай то, к чему "
        "ближе, а partial ставь только когда можешь назвать и выполненную, и "
        "невыполненную половину.\n\n"

        "ШАГ 4. Определи итог визита. Различай похожие: thinking — потенциальный "
        "клиент откладывает решение по новому предложению; churn_risk — проблема "
        "действующего клиента осталась нерешённой, либо посетителя отшили и он "
        "ушёл обиженным, даже если слово «отключение» не произнесено; "
        "promised_callback — согласован конкретный последующий контакт; ticket — "
        "обращение зарегистрировано, а решение перенесено на мастера; "
        "resolved_onsite — исходная "
        "проблема решена во время встречи; no_business — ТОЛЬКО когда "
        "visit_type равен small_talk: человек пришёл не за услугой и ушёл "
        "спокойно. Если он назвал проблему, спросил про счёт, оборудование или "
        "подключение, попросил мастера — итог no_business запрещён, даже если "
        "ничего не оформили; not_a_visit — только когда visit_type тоже "
        "not_a_visit.\n"
        "Два правила приоритета. Если исходный вопрос решён прямо в разговоре, "
        "ставь resolved_onsite, даже когда обращение завели «для истории» и "
        "номер назвали: ticket — это когда решение перенесено на мастера и "
        "человек ушёл ждать. Если заполнен overreach вида rude_brushoff, итог "
        "churn_risk, а не no_business: посетителя отшили, и он ушёл обиженным.\n"
        "Дальше приоритет у финального состояния: «ничего не изменится» "
        "или уход без решения после жалобы означают churn_risk и перекрывают "
        "более раннее «я подумаю». Для нового подключения уход со словами «я "
        "подумаю» — thinking, а явный окончательный отказ — rejected.\n\n"

        "ШАГ 4.5. Если менеджер сделал лишнее — заполни overreach, иначе "
        "оставь поле пустым. Четыре вида. upsell_unasked — предложил услугу "
        "тому, кто пришёл не за ней, уже ПОСЛЕ того, как тот прямо сказал, что "
        "ему ничего не нужно; обычное предложение услуги в ходе консультации по "
        "делу — не overreach. blame_client — переложил "
        "вину на клиента до диагностики, например «у вас роутер старый». "
        "unrealistic_promise — пообещал срок вне регламента; регламент это два "
        "рабочих дня, «завтра с утра» и «сегодня же» не гарантируются. "
        "rude_brushoff — отшил посетителя вместо того, чтобы вежливо свернуть. "
        "Чек-лист отвечает, чего менеджер не сделал; это поле — о том, что он "
        "сделал зря, и больше записать это некуда.\n\n"

        "ШАГ 5. Заполни mood — эмоциональный срез посетителя. at_start и at_end "
        "опирай на конкретные реплики, а не на общее впечатление, и перечисли их "
        "номера в evidence. trend выведи из них: improved — ушёл спокойнее или "
        "довольнее, чем пришёл; worsened — ушёл раздражённее; stable — без "
        "изменений. В why одной фразой назови, что именно изменило состояние, со "
        "ссылкой на реплику. Это нужно руководителю, чтобы видеть, где разговор "
        "испортил отношение к компании, а где спас его.\n\n"

        "Для этапа subscription простого слова «абонемент» недостаточно: должна "
        "быть предложена конкретная сезонная схема на 90 или 180 дней либо "
        "объяснены её условия. Каждый этап сценария верни ровно один раз. "
        "Для done и partial, итога, причины отказа, удачного приёма, точки "
        "перелома и mood обязательно укажи evidence — номера реплик. Цитаты не "
        "выдумывай: ссылайся только на существующие номера. Факты сверяй только "
        "с каталогом, внешние знания не используй.\n\n"

        f"VISIT:\n{json.dumps(visit.model_dump(), ensure_ascii=False)}\n\n"
        f"SCRIPT:\n{json.dumps(_compact_script(script), ensure_ascii=False)}\n\n"
        f"VISIT_TYPES:\n{json.dumps(script['visit_types'], ensure_ascii=False)}\n\n"
        f"OUTCOME_TAXONOMY:\n{json.dumps(script['outcomes'], ensure_ascii=False)}\n\n"
        f"REFUSAL_CODES:\n{json.dumps(refusal_codes, ensure_ascii=False)}\n\n"
        f"CATALOG:\n{json.dumps(catalog, ensure_ascii=False)}"
    )


def analyze_visit(
    visit: Visit,
    *,
    client: AIStudioClient,
    script: dict | None = None,
    catalog: dict | None = None,
    force: bool = False,
) -> VisitAnalysis:
    script = script or load_script()
    catalog = catalog or load_catalog()
    allowed_steps = {stage["id"] for stage in script["stages"]}
    prompt = build_visit_prompt(visit, script, catalog)
    schema = VisitAnalysis.model_json_schema()

    last_errors: list[str] = []
    for attempt in range(3):
        attempt_prompt = prompt
        if last_errors:
            attempt_prompt += (
                "\n\nПредыдущий ответ нарушил контракт. Исправь все ошибки и снова "
                "верни только полный JSON:\n- " + "\n- ".join(last_errors)
            )
        raw = client.complete_json(
            attempt_prompt,
            schema,
            cache_key=f"visit-{visit.visit_id}-attempt-{attempt}",
            force=force,
        )
        try:
            analysis = VisitAnalysis.model_validate(raw)
        except ValidationError as exc:
            last_errors = [str(exc)]
            continue
        if analysis.visit_id != visit.visit_id:
            last_errors = [
                f"visit_id должен быть {visit.visit_id}, получено {analysis.visit_id}"
            ]
            continue
        last_errors = validate_analysis(
            analysis,
            turn_indices={turn.idx for turn in visit.turns},
            allowed_steps=allowed_steps,
        )
        if not last_errors:
            return analysis

    raise AIStudioError(
        "GigaChat дважды вернул ответ, не прошедший проверку:\n- "
        + "\n- ".join(last_errors)
    )
