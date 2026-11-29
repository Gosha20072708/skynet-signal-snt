# Контакты команды 
| Имя | тг |
|---|---|
|Чумаков Иван | @eeioan |
|Рахмалёв Георгий | @gosharakhm|
|Линчевский Георгий | @gl1nks| 
 # SkyNet Signal

MVP ИИ-агента для анализа живых консультаций в мобильном офисе SkyNet. Агент
принимает аудиозаписи или готовые расшифровки, проверяет разговор по эталонному
скрипту, находит точки потери клиента и собирает план следующей смены.

## Что умеет MVP

- распознаёт русскую речь через `SaluteSpeech-Recognition`;
- разбирает консультации моделью `GigaChat-4-708B-A41B`;
- сверяет разговор с 13 шагами скрипта и каталогом услуг SkyNet;
- привязывает каждый вывод к существующей реплике в расшифровке;
- показывает итоги консультаций и повторяющиеся проблемы за смену;
- работает в демонстрационном режиме без ключа и без доступа в интернет.

## Быстрый запуск
| Часть | Состояние |
|---|---|
| Дизайн решения, контракты данных, план работ | [docs/design.md](docs/design.md) |
| Что делать дальше и правило изоляции агента | [AGENTS.md](AGENTS.md) |
| Память команды: кто чем занят и где остановился | [memory/](memory/README.md) |
| Эталонный скрипт консультации, таксономии | [config/script.yaml](config/script.yaml) |
| Каталог тарифов и оборудования с сайта SkyNet | [data/catalog/skynet_catalog.json](data/catalog/skynet_catalog.json) |
| Учебный датасет: 3 посёлка × 10 дней, 139 разговоров с разметкой | [data/README.md](data/README.md) |
| Расшифровки с ошибками распознавания и ложными визитами | `data/shifts_asr/` |
| Таймлайн записи смены: 12 часов, шум, тишина, звонки менеджера | `data/ground_truth_audio/` |
| Нарезка записи на визиты и разделение голосов | [docs/audio.md](docs/audio.md), [audio/pipeline.py](audio/pipeline.py) |
| Ядро агента: разбор визита, сводка смены | в работе |
| Интерфейс руководителя | в работе |

Требуются Git и Python 3.10 или новее.

```powershell
git clone https://github.com/eeioan/skynet-signal-snt.git
cd skynet-signal-snt
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m streamlit run app\streamlit_app.py
```

После запуска откройте <http://localhost:8501>. Для первого знакомства выберите
`Демо-смена` и нажмите `Открыть демо-аналитику`. Ключ AI Studio для этого не нужен.

Подробная инструкция, включая настройку `.env` и работу с собственным аудио:
[docs/quickstart.md](docs/quickstart.md).

## Документация

- [Индекс документации](docs/README.md)
- [Запуск и использование](docs/quickstart.md)
- [Архитектура MVP](docs/architecture.md)
- [Работа с Git и Pull Request](docs/git-workflow.md)
- [Исходный дизайн решения](docs/design.md)

## Проверка

```powershell
python -m unittest discover -s tests -v
python tools\check_isolation.py
python eval\run_eval.py
```
Для датасета — только Python 3.10 или новее, внешних зависимостей нет:

```
python tools/generate_dataset.py      # разговоры, разметка, таймлайн записи
python tools/make_asr_variant.py      # вариант с ошибками распознавания
python tools/make_answers.py          # ответы по каждому разговору, для человека
```

Результат: `data/shifts/` — вход для агента, `data/shifts_asr/` — он же после
распознавания, `data/ground_truth/` и `data/ground_truth_audio/` — разметка,
`data/index.json` — список смен и статистика. Генератор детерминированный,
`SEED = 20261128`.

Ядро агента и интерфейс: `pip install -r requirements.txt`.
Звуковой слой отдельно: `pip install -r requirements-audio.txt`. Распознавание
(`faster-whisper`) можно не ставить — нарезка и разделение голосов работают без
него, только текст реплик останется пустым. Проверить без настоящих записей:

```
python tools/make_fake_recording.py --shift kukuevo-2026-06-08
python audio/pipeline.py --audio audio/fake/kukuevo-2026-06-08.wav --shift-id kukuevo-2026-06-08 --out out/asr/kukuevo-2026-06-08.json --no-asr
python eval/run_eval_audio.py --pred out/asr/kukuevo-2026-06-08.json --map audio/fake/kukuevo-2026-06-08.map.json --shift data/shifts/kukuevo-2026-06-08.json
```

## Панель руководителя

Две панели, намеренно разные.

`site/` — на настоящих данных: берёт разборы из `out/` и расшифровки из
`data/shifts/`, показывает срезы по дню, неделе и месяцу, корзины визитов,
ритм недели, сравнение посёлков и раскрытие любого визита с подсветкой тех
реплик, на которые ссылается агент. Открывается двойным щелчком по
`site/index.html`, сервер не нужен.

```
python tools/export_site_data.py
```

`web/` — панель от btn на выдуманных иллюстративных кейсах; оставлена как есть
для сравнения подходов.

### Выложено для жюри

<http://217.147.15.75/> — та же `site/`, статикой через nginx. Обновить после
пересчёта данных:

```
python tools/export_site_data.py
python tools/deploy_site.py 217.147.15.75
```

Аутентификация — ключом SSH: на сервере `PasswordAuthentication no`. QR-код на
этот адрес и лист с карточками для печати:

```
python tools/make_qr.py
```

## Как мерить качество

```
python eval/score.py --by-village
```

Одна команда: совпадение итога визита, типа визита и корзины, точность и
полнота по точкам роста, доля выводов без ссылки на реплику. Разметка берётся
из `data/ground_truth/`, которую код агента не видит.

## Презентация

```
python tools/make_presentation.py
```

Собирает `presentation/SkyNet_Signal_pitch_v3.pptx` на официальном шаблоне.
Числа считаются из данных, поэтому после прогона файл достаточно пересобрать.

## Как проверяется качество

Последняя команда оценивает уже сохранённый разбор против закрытой разметки.
Код агента в `core/`, `llm/`, `audio/` и `app/` эту разметку не читает.

## Данные

Цены и условия услуг взяты с открытого сайта SkyNet. Посёлки, адреса, имена,
телефоны и разговоры в репозитории учебные и выдуманные. Датасет содержит
98 консультаций из 30 смен в трёх СНТ.
