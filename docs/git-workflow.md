# Git: ветка, push и Pull Request

Для всего MVP достаточно одной ветки `feature/mvp`. Дополнительные ветки нужны
только если несколько участников одновременно делают независимые изменения.

## Что нельзя коммитить

В `.gitignore` уже добавлены:

- `.env` с ключом AI Studio;
- `.venv/`;
- `.presentation-build/`;
- `cache/`;
- `store.sqlite`;
- `__pycache__/`, `*.pyc` и логи.

Перед каждым commit проверяйте, что `.env` не попал в staged files.

## Текущий репозиторий

Сейчас `main` совпадает с `origin/main`, а MVP находится в незакоммиченных
изменениях. Поэтому сначала создайте ветку прямо из текущего состояния:

```powershell
git switch -c feature/mvp
```

Никакой `git stash` перед этой командой не нужен: незакоммиченные изменения
останутся в рабочей папке и перейдут вместе с вами в новую ветку.

## Подготовка коммита

Добавляйте файлы осознанно, не через слепой `git add .`:

```powershell
git add .gitignore README.md .env.example requirements.txt
git add app audio core demo docs llm out tests tools
git add eval/run_eval.py
git add presentation/SkyNet_Signal_pitch_v2.pptx
git add skynet-signal-presentation-template.pptx
```

Проверьте состав:

```powershell
git status
git diff --cached --stat
git diff --cached --check
git diff --cached --name-only
```

В списке не должно быть `.env`, `.venv`, `cache` или `.presentation-build`.

## Проверки перед commit

```powershell
.\.venv\Scripts\Activate.ps1
python -m unittest discover -s tests -v
python tools\check_isolation.py
python eval\run_eval.py
```

После успешных проверок:

```powershell
git commit -m "feat: add SkyNet Signal MVP"
git push -u origin feature/mvp
```

Флаг `-u` связывает локальную ветку с удалённой. Дальше в этой ветке достаточно
обычного `git push`.

## Создание Pull Request

После push GitHub обычно показывает кнопку `Compare & pull request`. Если её нет:

1. Откройте репозиторий `eeioan/skynet-signal-snt` на GitHub.
2. Перейдите в `Pull requests` и нажмите `New pull request`.
3. Укажите `base: main` и `compare: feature/mvp`.
4. Заголовок: `SkyNet Signal MVP`.
5. Проверьте вкладки `Files changed` и `Checks`.
6. Создайте PR. Не нажимайте merge, пока команда не просмотрит изменения.

Рекомендуемое описание PR:

```markdown
## Что сделано

- анализ консультаций через GigaChat 4;
- обработка аудио через SaluteSpeech;
- проверяемые evidence по индексам реплик;
- сводка смены и план действий;
- Streamlit-интерфейс и офлайн-демо;
- документация по запуску и архитектуре.

## Проверка

- `python -m unittest discover -s tests -v`
- `python tools/check_isolation.py`
- `python eval/run_eval.py`

## Демо

`python -m streamlit run app/streamlit_app.py`, затем открыть смену
`kukuevo-2026-06-11` без принудительного перезапуска анализа.
```

## После merge

Обновите локальный `main` и удалите рабочую ветку:

```powershell
git switch main
git pull --ff-only origin main
git branch -d feature/mvp
```

Удалить ветку на GitHub можно кнопкой `Delete branch` в закрытом PR.
