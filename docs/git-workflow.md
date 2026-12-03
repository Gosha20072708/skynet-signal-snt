# Git-процесс SkyNet Signal

## Актуальное правило

Законченные изменения не остаются только локально. После реализации, тестов и
обновления документации выполните commit и push.

- По умолчанию для последовательной работы владельца проекта используется `main`.
- При параллельной работе, эксперименте или рискованном изменении создайте ветку
  `<ник>/<короткая-задача>` и PR в `main`.
- Не перезаписывайте и не удаляйте чужие незакоммиченные изменения.

## Перед началом

```powershell
git status --short
git pull --ff-only
git log -5 --oneline
gh pr list --state open
```

Сначала прочитайте `PROJECT_STATE.md`. Старые ветки, PR и файлы `memory/` не
являются доказательством, что задача всё ещё актуальна.

## Перед commit

```powershell
git status --short
git diff --check
python -m pytest -q
python tools\check_isolation.py
python tools\check_docs.py
```

Запускайте релевантное подмножество, если полный набор не относится к изменению,
и перечислите фактически выполненные проверки.

Добавляйте файлы осознанно:

```powershell
git add README.md PROJECT_STATE.md AGENTS.md docs tools tests
git diff --cached --stat
git diff --cached
```

Нельзя коммитить:

- `.env` и API-ключи;
- `.venv/`, `__pycache__/`, `*.pyc`;
- `store.sqlite`;
- локальный `cache/`;
- случайные логи, временные файлы и несогласованные медиа.

## Прямой push

```powershell
git commit -m "docs: synchronize project handoff"
git push origin main
```

## Ветка и PR

```powershell
git checkout -b <ник>/<задача>
git push -u origin <ник>/<задача>
gh pr create --fill --base main
```

В описании PR укажите:

- что изменено;
- как воспроизвести;
- какие проверки запускались;
- какие документы обновлены;
- известные ограничения.

## После push

```powershell
git status --short
git log -1 --oneline
```

В итоговом сообщении дайте SHA commit. Если push не выполнен, нельзя писать, что
задача полностью завершена.
