from __future__ import annotations

import hashlib
import json
import os
import re
import time
from pathlib import Path
from typing import Any

import requests
from jsonschema import ValidationError as JsonSchemaError
from jsonschema import validate as validate_json_schema


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_BASE_URL = "https://api.aistudio.giga.chat/v1"
DEFAULT_MODEL = "GigaChat-4-708B-A41B"


class AIStudioError(RuntimeError):
    pass


def _load_dotenv(path: Path | None = None) -> None:
    env_path = path or ROOT / ".env"
    if not env_path.exists():
        return
    for raw_line in env_path.read_text(encoding="utf-8-sig").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        name, value = line.split("=", 1)
        os.environ.setdefault(name.strip(), value.strip().strip('"').strip("'"))


def get_api_key() -> str:
    _load_dotenv()
    key = os.getenv("GIGACHAT_API_KEY", "").strip()
    if not key:
        raise AIStudioError(
            "В .env не задан GIGACHAT_API_KEY. Добавьте ключ AI Studio и повторите запуск."
        )
    return key


def _extract_json(text: str) -> dict[str, Any]:
    stripped = text.strip()
    fenced = re.search(r"```(?:json)?\s*(\{.*\})\s*```", stripped, re.DOTALL)
    if fenced:
        stripped = fenced.group(1)
    else:
        start = stripped.find("{")
        end = stripped.rfind("}")
        if start >= 0 and end > start:
            stripped = stripped[start : end + 1]
    try:
        value = json.loads(stripped)
    except json.JSONDecodeError as exc:
        raise AIStudioError(f"Модель вернула невалидный JSON: {exc}") from exc
    if not isinstance(value, dict):
        raise AIStudioError("Модель должна вернуть JSON-объект.")
    return value


class AIStudioClient:
    def __init__(
        self,
        *,
        api_key: str | None = None,
        model: str = DEFAULT_MODEL,
        base_url: str = DEFAULT_BASE_URL,
        cache_dir: Path | None = None,
        timeout: int = 180,
    ) -> None:
        _load_dotenv()
        self.provider = os.getenv("LLM_PROVIDER", "aistudio").strip().lower()
        self.api_key = api_key or ("" if self.provider == "mock" else get_api_key())
        self.model = model
        self.base_url = base_url.rstrip("/")
        self.cache_dir = cache_dir or ROOT / "cache"
        self.timeout = timeout

    def complete_json(
        self,
        prompt: str,
        schema: dict[str, Any],
        *,
        cache_key: str,
        temperature: float = 0.0,
        force: bool = False,
    ) -> dict[str, Any]:
        cache_path = self._cache_path(cache_key, prompt, schema)
        if cache_path.exists() and not force:
            return json.loads(cache_path.read_text(encoding="utf-8"))["result"]
        if self.provider == "mock":
            raise AIStudioError(
                "Для LLM_PROVIDER=mock нет подходящего кеша. Откройте встроенную "
                "демо-смену или один раз выполните анализ через AI Studio."
            )

        schema_text = json.dumps(schema, ensure_ascii=False, separators=(",", ":"))
        system = (
            "Ты аналитический агент SkyNet. Возвращай только один JSON-объект без "
            "Markdown и пояснений. Не придумывай факты и цитаты. Evidence содержит "
            "только индексы реально существующих реплик. Если данных недостаточно, "
            "используй unknown и insufficient. JSON должен соответствовать схеме: "
            + schema_text
        )
        last_error = ""
        result: dict[str, Any] | None = None
        for attempt in range(3):
            repair = (
                "\n\nПредыдущий ответ не прошёл JSON Schema. Исправь ошибку и "
                f"верни полный объект заново: {last_error}"
                if last_error
                else ""
            )
            payload = {
                "model": self.model,
                "messages": [
                    {"role": "system", "content": system},
                    {"role": "user", "content": prompt + repair},
                ],
                "temperature": temperature,
                "max_completion_tokens": 9000,
            }
            try:
                response = requests.post(
                    f"{self.base_url}/chat/completions",
                    headers={
                        "Authorization": f"Bearer {self.api_key}",
                        "Content-Type": "application/json",
                    },
                    json=payload,
                    timeout=self.timeout,
                )
            except requests.RequestException as exc:
                raise AIStudioError(
                    "Не удалось подключиться к AI Studio. Проверьте интернет и "
                    "разрешён ли Python доступ к api.aistudio.giga.chat. Для "
                    "встроенного демо снимите галочку «Перезапустить анализ без "
                    "кеша»."
                ) from exc
            if not response.ok:
                detail = response.text[:1000]
                if response.status_code in {429, 500, 502, 503, 504} and attempt < 2:
                    time.sleep(min(2 ** attempt, 4))
                    last_error = f"HTTP {response.status_code}: {detail}"
                    continue
                raise AIStudioError(
                    f"AI Studio вернул HTTP {response.status_code}: {detail}"
                )
            try:
                content = response.json()["choices"][0]["message"]["content"]
                candidate = _extract_json(content)
                validate_json_schema(candidate, schema)
            except (
                ValueError,
                KeyError,
                IndexError,
                TypeError,
                AIStudioError,
                JsonSchemaError,
            ) as exc:
                last_error = str(exc)
                continue
            result = candidate
            break
        if result is None:
            raise AIStudioError(
                "GigaChat трижды вернул ответ вне JSON Schema: " + last_error
            )
        cache_path.parent.mkdir(parents=True, exist_ok=True)
        cache_path.write_text(
            json.dumps(
                {"model": self.model, "cache_key": cache_key, "result": result},
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
        return result

    def _cache_path(
        self, cache_key: str, prompt: str, schema: dict[str, Any]
    ) -> Path:
        digest = hashlib.sha256(
            (self.model + prompt + json.dumps(schema, sort_keys=True)).encode("utf-8")
        ).hexdigest()[:16]
        safe_key = re.sub(r"[^a-zA-Z0-9_.-]+", "_", cache_key)
        return self.cache_dir / f"{safe_key}-{digest}.json"
