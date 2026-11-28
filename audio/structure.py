from __future__ import annotations

import hashlib
import json
from typing import Literal

from pydantic import BaseModel, Field

from core.models import Turn
from llm.client import AIStudioClient


class RoleTurn(BaseModel):
    speaker: Literal["manager", "visitor"]
    text: str = Field(min_length=1)


class RoleTranscript(BaseModel):
    turns: list[RoleTurn] = Field(min_length=2)


def structure_transcription(
    transcription: dict,
    *,
    client: AIStudioClient,
    force: bool = False,
) -> list[Turn]:
    """Split an ASR transcript into grounded manager/visitor turns."""
    text = str(transcription.get("text", "")).strip()
    segments = transcription.get("segments") or []
    prompt = (
        "Раздели расшифровку очной консультации на последовательные реплики "
        "менеджера SkyNet и посетителя. Восстанови роли по смыслу вопросов и "
        "ответов, а не механическим чередованием. Один ASR-сегмент может содержать "
        "несколько участников — разделяй его в месте смены смысла. Обычно посетитель "
        "описывает, что хочет подключить, как живёт и сколько людей пользуется "
        "интернетом; менеджер спрашивает адрес и потребности, предлагает тариф, "
        "называет цену и условия. Вопрос «сколько стоит?» задаёт посетитель, ответ "
        "с ценой даёт менеджер; фраза «дорого» снова относится к посетителю. "
        "Никогда не оставляй в одной реплике рассказ посетителя о проживании и "
        "следующую за ним рекомендацию менеджера: фраза вида «тогда вам подойдёт "
        "тариф или абонемент» должна начинать новую реплику manager. "
        "Не добавляй новых фактов, имён, цен или обещаний. Сохраняй "
        "исходные слова максимально близко; разрешены только пунктуация и "
        "исправление очевидных ошибок распознавания. Каждая фраза должна попасть "
        "ровно в одну реплику.\n\n"
        f"FULL_TEXT:\n{text}\n\n"
        f"ASR_SEGMENTS:\n{json.dumps(segments, ensure_ascii=False)}"
    )
    digest = hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]
    raw = client.complete_json(
        prompt,
        RoleTranscript.model_json_schema(),
        cache_key=f"audio-role-structure-{digest}",
        force=force,
    )
    structured = RoleTranscript.model_validate(raw)
    return [
        Turn(idx=index, speaker=item.speaker, text=item.text)
        for index, item in enumerate(structured.turns)
    ]
