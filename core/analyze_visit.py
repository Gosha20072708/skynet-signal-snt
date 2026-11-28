from __future__ import annotations

import json

from pydantic import ValidationError

from core.data import load_catalog, load_script
from core.models import Visit, VisitAnalysis
from core.validate import validate_analysis
from llm.client import AIStudioClient, AIStudioError


def _compact_script(script: dict) -> list[dict]:
    return [
        {
            "id": stage["id"],
            "name": stage["name"],
            "must": stage["must"],
            "applies_to": stage["applies_to"],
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
        "Разбери одну очную консультацию. Определи итог только по репликам. "
        "Различай похожие итоги: thinking — потенциальный клиент откладывает "
        "решение по новому предложению; churn_risk — проблема действующего клиента "
        "осталась нерешённой, клиент недоволен или может уйти, даже если слово "
        "«отключение» не произнесено; promised_callback — согласован конкретный "
        "последующий контакт; ticket — обращение действительно зарегистрировано; "
        "resolved_onsite — исходная проблема решена во время встречи. При выборе "
        "итога приоритет имеет финальное состояние: фразы вроде «ничего не "
        "изменится», «всё бесполезно» или уход без решения после жалобы означают "
        "churn_risk и перекрывают более раннее «я подумаю». Для этапа subscription "
        "Но churn_risk допустим только для действующего клиента: в тексте должны "
        "быть признаки уже подключённой услуги, договора, списаний, неисправности "
        "или намерения отключиться. Для нового подключения уход со словами «я "
        "подумаю» — thinking, а явный окончательный отказ — rejected. Для этапа subscription "
        "простого слова «абонемент» недостаточно: должна быть предложена конкретная "
        "сезонная схема на 90 или 180 дней либо объяснены её условия. "
        "Проверь каждый этап сценария и верни его ровно один раз; неприменимые "
        "этапы пометь not_applicable. Для done/partial, итога, причины отказа, "
        "удачного приёма и точки перелома обязательно укажи evidence. "
        "Для фактов сверяйся только с каталогом. Не используй внешние знания.\n\n"
        f"VISIT:\n{json.dumps(visit.model_dump(), ensure_ascii=False)}\n\n"
        f"SCRIPT:\n{json.dumps(_compact_script(script), ensure_ascii=False)}\n\n"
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
