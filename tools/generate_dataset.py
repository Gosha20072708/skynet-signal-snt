# -*- coding: utf-8 -*-
"""
Генератор учебного датасета: три посёлка, по 10 дней работы мобильного офиса,
1-5 разговоров в день.

Принцип, на котором держится честность разметки: сначала собирается план визита
(кто пришёл, с чем, какие шаги скрипта менеджер выполнит, а какие провалит),
потом по этому плану СОБИРАЕТСЯ текст диалога, и разметка берётся из факта
сборки — какие реплики реально были произнесены. Поэтому ground truth не может
расходиться с текстом: это один и тот же объект, записанный дважды.

Запуск:  python tools/generate_dataset.py
"""

import json
import random
import sys
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import pools_smalltalk as st   # noqa: E402

ROOT = Path(__file__).resolve().parents[1]
SEED = 20261128

# Запись идёт всё время, пока работает вагончик
SHIFT_OPENS = 9 * 3600          # 09:00 — включили запись
SHIFT_HOURS = 12                # 12 часов
SHIFT_SECONDS = SHIFT_HOURS * 3600

# --------------------------------------------------------------------------- #
# Посёлки, улицы, менеджеры
# --------------------------------------------------------------------------- #

# Посёлки с характером. Это не декорация: от профиля зависит, кто приходит,
# что покупают и как работают менеджеры. Смысл в том, чтобы сводка за месяц
# показывала разную картину там, где посуточная выглядит похоже.
VILLAGES = [
    {
        "id": "kukuevo",
        "name": "СНТ Кукуево",
        "start": date(2026, 6, 8),
        "days": 21,
        "streets": ["Сосновая", "Полевая", "Малиновая", "Тихий проезд", "Ветеранская"],
        "coverage": "full",
        "profile": {
            "character": "денежный",
            "base_visits": 5,
            "wealth": "high",
            # Покупают охотно и дорого, жалоб мало
            "weights": {
                "new_connection": 24, "referral_incoming": 14, "referral_outgoing": 10,
                "moved_in": 9, "equipment_question": 8, "billing_question": 6,
                "service_request": 9, "complaint_works_badly": 7,
                "complaint_no_show": 6, "complaint_no_master": 5, "cancel_threat": 2,
            },
            "smalltalk_per_day": (0, 2),
            # Менеджеры тут расслаблены: деньги идут сами, и на хвостах они халтурят
            "staff_bias": {"ticket": 0.25, "summary": 0.2, "subscription": 0.25,
                           "contact": 0.15, "cost_clarity": 0.15},
        },
    },
    {
        "id": "duplino",
        "name": "СНТ Дуплино",
        "start": date(2026, 6, 29),
        "days": 21,
        "streets": ["Центральная", "Озёрная", "Берёзовая", "Дачная", "Грибная"],
        "coverage": "partial",
        "profile": {
            "character": "жалобный",
            "base_visits": 4,
            "wealth": "low",
            # Заходят поговорить и пожаловаться, покупает редко кто
            "weights": {
                "complaint_works_badly": 20, "complaint_no_master": 16,
                "complaint_no_show": 14, "billing_question": 12, "cancel_threat": 8,
                "service_request": 12, "equipment_question": 6,
                "new_connection": 6, "referral_incoming": 3, "referral_outgoing": 2,
                "moved_in": 1,
            },
            "smalltalk_per_day": (1, 4),
            # Зато чинят безупречно: заявки регистрируют и сроки называют
            "staff_bias": {"ticket": -0.35, "problem": -0.2, "account_check": -0.25,
                           "contact": -0.15},
        },
    },
    {
        "id": "burmaldeevka",
        "name": "СНТ Бурмалдеевка",
        "start": date(2026, 7, 20),
        "days": 21,
        "streets": ["Луговая", "Садовая", "Еловая", "Пасечная", "Заречная"],
        "coverage": "vyborgsky",
        "profile": {
            "character": "ровный",
            "base_visits": 4,
            "wealth": "mid",
            "weights": None,          # общее распределение
            "smalltalk_per_day": (0, 3),
            # Ровный посёлок: между расхлябанным Кукуевом и дотошным Дуплином
            "staff_bias": {"ticket": -0.14, "summary": -0.08},
        },
    },
]

# Будни и выходные. По понедельникам посёлок пустой: горожане уехали в город,
# местные на работе. Наплыв — утро субботы и воскресенья.
WEEKDAY_FACTOR = {0: 0.45, 1: 0.75, 2: 0.9, 3: 0.9, 4: 1.15, 5: 1.7, 6: 1.5}

# Паттерны ошибок менеджеров. Это и есть «точки роста», которые агент должен найти.
MANAGERS = {
    "Орлов": {
        "exp": "опытный",
        "first": "Игорь",
        "prone": {"referral_capture": 0.75, "contact": 0.35, "summary": 0.4,
                  "upsell_pressure": 0.15},
        # как ведёт себя, когда зашли просто поговорить
        "smalltalk": {"polite_exit": 0.6, "engaged": 0.25, "brushoff": 0.15},
    },
    "Зотова": {
        "exp": "средний",
        "first": "Алина",
        "prone": {"cost_clarity": 0.8, "subscription": 0.7, "needs": 0.3,
                  "upsell_pressure": 0.5},
        "smalltalk": {"polite_exit": 0.3, "engaged": 0.55, "brushoff": 0.15},
    },
    "Мамедов": {
        "exp": "новичок",
        "first": "Тимур",
        "prone": {
            "identify": 0.6, "address": 0.45, "account_check": 0.7,
            "problem": 0.5, "ticket": 0.4, "promise_unrealistic": 0.5,
            "blame_client": 0.25, "off_script_improvise": 0.4,
            "upsell_pressure": 0.3,
        },
        "smalltalk": {"polite_exit": 0.2, "engaged": 0.4, "brushoff": 0.4},
    },
}

VILLAGE_STAFF = {
    "kukuevo": ["Орлов", "Зотова"],
    "duplino": ["Зотова", "Мамедов"],
    "burmaldeevka": ["Мамедов", "Орлов"],
}

VISITORS = [
    ("Галина Петровна", "ж", 64), ("Сергей", "м", 41), ("Людмила", "ж", 58),
    ("Антон", "м", 33), ("Нина Фёдоровна", "ж", 71), ("Марина", "ж", 45),
    ("Валерий", "м", 55), ("Олег", "м", 38), ("Татьяна", "ж", 49),
    ("Пётр Семёнович", "м", 67), ("Ирина", "ж", 36), ("Дмитрий", "м", 44),
    ("Зоя Ивановна", "ж", 69), ("Руслан", "м", 29), ("Елена", "ж", 52),
    ("Борис", "м", 61), ("Светлана", "ж", 43), ("Михаил", "м", 50),
    ("Вера Николаевна", "ж", 66), ("Кирилл", "м", 31),
]

# Распределение типов визитов: смещено в жалобы, как и просил заказчик датасета
VISIT_WEIGHTS = {
    "complaint_no_show": 14,
    "complaint_works_badly": 16,
    "complaint_no_master": 12,
    "new_connection": 14,
    "referral_incoming": 9,
    "referral_outgoing": 8,
    "billing_question": 10,
    "equipment_question": 8,
    "moved_in": 5,
    "cancel_threat": 4,
    "service_request": 11,
}

STAGES_FOR_TYPE = {
    "new_connection": ["greeting", "identify", "address", "needs", "offer", "cost_clarity", "subscription", "objection", "ticket", "contact", "referral_capture", "summary"],
    "referral_incoming": ["greeting", "identify", "address", "needs", "offer", "cost_clarity", "subscription", "objection", "ticket", "contact", "referral_capture", "summary"],
    "referral_outgoing": ["greeting", "identify", "address", "offer", "contact", "referral_capture", "summary"],
    "complaint_no_show": ["greeting", "identify", "address", "account_check", "problem", "offer", "objection", "ticket", "contact", "summary"],
    "complaint_works_badly": ["greeting", "identify", "address", "account_check", "problem", "offer", "objection", "ticket", "contact", "referral_capture", "summary"],
    "complaint_no_master": ["greeting", "identify", "address", "account_check", "problem", "offer", "objection", "ticket", "contact", "summary"],
    "billing_question": ["greeting", "identify", "address", "account_check", "problem", "needs", "offer", "cost_clarity", "subscription", "objection", "ticket", "contact", "summary"],
    "equipment_question": ["greeting", "identify", "address", "account_check", "problem", "offer", "cost_clarity", "objection", "ticket", "contact", "summary"],
    "moved_in": ["greeting", "identify", "address", "needs", "offer", "cost_clarity", "subscription", "objection", "ticket", "contact", "summary"],
    "cancel_threat": ["greeting", "identify", "address", "account_check", "problem", "needs", "offer", "subscription", "objection", "ticket", "contact", "summary"],
    # Техзаявка довольного абонента: ни потребностей, ни цены, ни абонемента —
    # продавать нечего, он сам это сказал.
    "service_request": ["greeting", "identify", "address", "account_check", "problem", "offer", "ticket", "contact", "summary"],
    # Зашли поговорить. Судить тут почти нечего — и это главная проверка агента
    # на ложные срабатывания: требовать адрес и номер заявки здесь не надо.
    "small_talk": ["greeting", "wrap_offtopic", "referral_capture"],
}

# --------------------------------------------------------------------------- #
# Речевые пулы
# --------------------------------------------------------------------------- #

M_GREETING = [
    "Здравствуйте! Меня зовут {m}, я менеджер SkyNet. Проходите.",
    "Добрый день! SkyNet, меня зовут {m}. Слушаю вас.",
    "Здравствуйте, {m}, SkyNet. Присаживайтесь, чем помочь?",
    "Доброе утро! Я {m}, менеджер SkyNet. Вы к нам по какому вопросу?",
]
M_GREETING_WEAK = ["Да?", "Слушаю.", "Проходите, что у вас?"]

M_IDENTIFY = [
    "Подскажите, как к вам обращаться?",
    "Как вас зовут?",
    "Как к вам обращаться, чтобы я записал?",
]
V_IDENTIFY = ["{v}.", "{v}, можно просто по имени.", "Зовите {v}."]

M_ADDRESS = [
    "Назовите, пожалуйста, улицу и номер участка.",
    "Вы по какому адресу? Улица, участок?",
    "Где у вас дом — какая улица, какой участок?",
]
V_ADDRESS = [
    "{street}, участок {plot}.",
    "Улица {street}, дом {plot}.",
    "{street}, {plot}-й участок, последний от колодца.",
]

M_ACCOUNT = [
    "Сейчас найду вас в базе. Телефон, на который оформлен договор?",
    "Давайте посмотрю историю по вашему лицевому счёту.",
    "Проверю, что у вас в системе. Номер договора или телефон помните?",
]
V_ACCOUNT = [
    "Телефон {phone}, договор на меня.",
    "{phone}, оформляли в мае.",
    "Договора не помню, телефон {phone}.",
]

PROBLEM = {
    "complaint_no_show": {
        "v_open": [
            "Я у вас две недели назад заявку оформлял, сказали мастер приедет. Никто не приехал и не позвонил.",
            "Мне обещали подключение в прошлый вторник. Я весь день дома просидел, никого.",
            "Заявку оформили, денег не взяли, и тишина. Я уже не знаю, подключают меня или нет.",
        ],
        "m_probe": [
            "Кто вам называл дату и как он представился?",
            "Вам звонили перед выездом? И на какой номер?",
            "Давайте уточню: дату визита называли точную или «в течение недели»?",
        ],
        "v_probe": [
            "Девушка в офисе сказала, во вторник после обеда. Больше никто не звонил.",
            "Никто не звонил. Я сам два раза набирал, там «ждите».",
            "Сказали «на той неделе», а какой день — не уточнили.",
        ],
    },
    "complaint_works_badly": {
        "v_open": [
            "Подключили в мае, а вечером ничего не работает. Кино не посмотреть.",
            "Интернет есть, но скорость как по телефону. Я за 250 мегабит плачу.",
            "Работает через день. То есть, то нет, и никто не приезжает смотреть.",
        ],
        "m_probe": [
            "Пропадает на всех устройствах или только по Wi-Fi?",
            "Когда это началось и бывает ли в определённые часы?",
            "А по кабелю, если напрямую в ноутбук, скорость какая?",
        ],
        "v_probe": [
            "По Wi-Fi плохо, кабелем вроде нормально. Роутер у меня свой, старый.",
            "Каждый вечер часов с восьми. Днём нормально.",
            "По кабелю не пробовал, у меня всё по Wi-Fi.",
        ],
    },
    "complaint_no_master": {
        "v_open": [
            "Я в поддержку звонил, обещали мастера. Третий день жду.",
            "Мне сказали «заявка создана, ожидайте». Неделя прошла.",
            "Звоню в поддержку, каждый раз всё заново рассказываю и ничего не меняется.",
        ],
        "m_probe": [
            "Вам номер обращения называли?",
            "Когда звонили последний раз и что именно ответили?",
            "Давайте проверю, зарегистрировано ли ваше обращение вообще.",
        ],
        "v_probe": [
            "Номер не называли. Сказали «записал».",
            "В пятницу звонил. Сказали, передадут в техотдел.",
            "Да я уже четыре раза звонил, и всё по кругу.",
        ],
    },
    "billing_question": {
        "v_open": [
            "Я зимой на даче не живу, а деньги списывались. За что?",
            "Почему с меня за декабрь и январь взяли, если я там не был?",
            "Мне счёт пришёл за три месяца, а я дом в октябре закрыл.",
        ],
        "m_probe": [
            "Вы на какой схеме оплаты — месячная или абонемент?",
            "Уточню: вы услугу на зиму приостанавливать просили?",
            "Давайте посмотрю, какие были списания и за что.",
        ],
        "v_probe": [
            "Я каждый месяц платил, как квитанция приходила.",
            "Нет, не просил. Я и не знал, что так можно.",
            "Мне никто про это не говорил при подключении.",
        ],
    },
    "equipment_question": {
        "v_open": [
            "Вы мне коробочку поставили, а у меня телефон её не видит в дальней комнате.",
            "Мне сказали роутер купить. А мой чем не годится?",
            "У меня роутер лет восемь, тянет он ваши 250 мегабит или нет?",
        ],
        "m_probe": [
            "Какая модель роутера и когда покупали?",
            "Дом какой площади и сколько этажей?",
            "Терминал у вас где стоит — в доме или в щитке на улице?",
        ],
        "v_probe": [
            "Модель не скажу, старый, брал ещё в городе.",
            "Два этажа, сто двадцать квадратов, стены толстые.",
            "В сенях на стене повесили.",
        ],
    },
    "cancel_threat": {
        "v_open": [
            "Я хочу отключаться. В сентябре двое суток без интернета сидел, и никто не извинился.",
            "Расторгать буду. Сосед на мобильном сидит и доволен.",
            "Надоело. Плачу, а работает как хочет. Отключайте.",
        ],
        "m_probe": [
            "Расскажите, что именно было в сентябре, я посмотрю по вашему адресу.",
            "А кроме той аварии сбои были?",
            "Давайте разберёмся: вопрос в цене или в качестве?",
        ],
        "v_probe": [
            "Двое суток ничего. У меня внучка на дистанте была.",
            "Да нет, вообще-то работало. Но тот случай мне до сих пор обидно.",
            "В качестве. Платить я могу, но чтобы работало.",
        ],
    },
    # Довольный абонент пришёл по технике. Продавать ему нечего, он сам
    # об этом сказал. Здесь проверяется обратное: не полезет ли менеджер
    # с предложением туда, где его не просили.
    "service_request": {
        "v_open": [
            "У меня всё хорошо, интернет работает, претензий нет. Я по другому: кабель порвали, когда траншею под воду копали.",
            "Я не жаловаться пришёл. Подключен, всё устраивает. Просто провод от столба провис, в грозу веткой задело.",
            "Всё нравится, менять ничего не надо. Мне бы мастера: щиток на столбе открыт, провод болтается.",
            "Косил траву и сам зацепил кабель у земли. Виноват, конечно. Пока работает, но надо поправить.",
        ],
        "m_probe": [
            "Где именно повреждение — у столба, по пролёту или у ввода в дом?",
            "Интернет сейчас есть или уже пропал совсем?",
            "Кабель перебит насквозь или только оболочка содрана?",
            "Когда это случилось и трогали ли провод после?",
        ],
        "v_probe": [
            "У ввода в дом, метрах в двух от стены. Висит на одной жиле.",
            "Пока работает, но моргает. Вчера вечером на час вообще пропадал.",
            "Оболочка содрана, медь видно. Я пока изолентой замотал.",
            "Позавчера, когда экскаватор проезжал. Больше не трогал.",
        ],
    },
}

V_OPEN_SIMPLE = {
    "new_connection": [
        "Я хочу интернет провести. У вас тут вагончик стоит, вот зашёл.",
        "Здравствуйте, а вы к нам на Полевую линию тянете? Мне бы интернет.",
        "Мне нужен интернет в дом. Что у вас есть?",
    ],
    "referral_incoming": [
        "Мне сосед сказал, у него от вас работает хорошо. Я тоже хочу.",
        "Я от Петровых, у них на участке у вас интернет. Говорят, нормально.",
        "Соседка посоветовала к вам зайти, у неё внуки кино смотрят без проблем.",
    ],
    "referral_outgoing": [
        "Я просто сказать хотел: всё работает, спасибо. Я соседу вас посоветовал, он тоже хочет.",
        "У меня всё хорошо, я доволен. Вот соседу через дорогу рассказал, он спрашивал, как к вам попасть.",
        "Зашёл поблагодарить, мастер хорошо сделал. И сосед мой тоже интересуется.",
    ],
    "moved_in": [
        "Я дом купил, тут прошлые хозяева у вас подключены были. Можно на меня перевести?",
        "Мы переехали на Садовую. Хотим интернет, как было на старом месте.",
        "Дом по наследству достался, интернет вроде был. Как теперь?",
    ],
}

M_NEEDS = [
    "Сколько человек будет пользоваться и для чего в основном — кино, видеозвонки, игры?",
    "Вы в доме круглый год живёте или в сезон?",
    "Расскажите, как пользуетесь: удалённая работа, телевизор, дети?",
]
V_NEEDS = {
    "season": [
        "Мы с мая по октябрь. Зимой дом закрываем.",
        "Только летом, я с внуками приезжаю. Зимой в городе.",
        "В сезон живём. Ну, в ноябре иногда на выходные.",
    ],
    "year_round": [
        "Круглый год живём, я отсюда работаю.",
        "Постоянно тут. Жена на удалёнке, двое детей.",
        "Мы переехали совсем, зимой тоже здесь.",
    ],
}

M_OFFER = {
    "connect": [
        "Вам подойдёт «Кантри» — 250 Мбит/с, цифровое ТВ включено.",
        "Беру «Кантри», 250 мегабит. Для дома с видеозвонками хватает с запасом.",
        "Если игры и несколько устройств сразу — «Кантри Pro», 600 Мбит/с.",
    ],
    "master": [
        "Оформляю вызов мастера: проверит линию, терминал и настройки роутера.",
        "Отправляю инженера с замером скорости по кабелю, разберёмся на месте.",
        "Ставлю заявку на выезд, мастер посмотрит и терминал, и Wi-Fi.",
    ],
    "transfer": [
        "Переоформим договор на вас, линия в дом уже заведена.",
        "Оформляю перевод лицевого счёта, повторное подключение не потребуется.",
    ],
    "retain": [
        "Давайте так: заявка на проверку линии и перевод на абонемент, чтобы платить меньше.",
        "Не отключайтесь сразу. Отправлю мастера, и пересчитаю вам тариф.",
    ],
    "referral": [
        "Давайте оформлю предварительную заявку на соседа и передам менеджеру, чтобы ему позвонили.",
        "Записываю соседа в лист обхода, к нему заедут на этой же стоянке.",
        "Спасибо! Оформлю заявку на его участок, останется только время монтажа согласовать.",
    ],
    "billing": [
        "Переведу вас с месячной оплаты на абонемент — тогда зимой платить не придётся.",
        "Оформляю перерасчёт и смену схемы оплаты на сезонный абонемент.",
        "Сделаем так: заявление на абонемент с мая, и за зимние месяцы подам на перерасчёт.",
    ],
}

M_NEEDS_SUBSCRIBER = [
    "Вы в доме круглый год живёте или только в сезон?",
    "Уточню, с какого по какой месяц вы в доме — от этого зависит схема оплаты.",
    "Дом зимой стоит закрытым или кто-то приезжает?",
]

M_COST = [
    "Подключение — 1000 рублей, это при оплате тарифа от 90 дней. На месячной оплате было бы 3000.",
    "Разово 1000 за подключение, терминал от 100 рублей в месяц. Установка и настройка роутера входит в тариф.",
    "Смотрите: месячная плата отдельно, подключение отдельно. Роутер покупать не обязательно, если ваш держит гигабит.",
]
M_COST_VYBORG = [
    "У нас тут Выборгский район, подключение в частном секторе 5000 рублей, это отдельный прайс.",
    "По вашему району подключение 5000, и скорость по Pro — 500 мегабит, не 600. Говорю сразу, чтобы не было сюрприза.",
]
M_COST_TOTAL = [
    "В общем, выйдет около 7500 — тариф, подключение и роутер.",
    "Всё вместе где-то восемь тысяч на старте получится.",
    "Считайте тысяч семь-восемь сразу, и дальше по тарифу.",
]

M_SUBSCRIPTION = [
    "На дачу берут абонемент на 90 дней: 4800 разово, это 1600 в месяц вместо 2800.",
    "Отдельной заморозки на зиму нет, но абонемент на сезон закрывает ровно это: платите за те месяцы, когда живёте.",
    "Если на полгода — 9000 разово, 1500 в месяц. Для сезона с мая по октябрь это самое выгодное.",
]

V_OBJECTION = {
    "price": [
        "Дорого. Я столько за интернет в городе не плачу.",
        "Ого. Это мне на дачу дороже, чем в квартире выходит.",
        "Дороговато. Я подумаю.",
    ],
    "winter": [
        "А зимой тоже платить? Дом же пустой стоит.",
        "Мне круглый год не надо. Я за зиму платить не буду.",
    ],
    "think": [
        "Я подумаю, посоветуюсь с женой.",
        "Надо с мужем обсудить. Я зайду потом.",
        "Ладно, я подумаю.",
    ],
    "trust": [
        "А у вас в сентябре двое суток не работало. Как вам верить?",
        "У вас же авария была на весь город. Не хочу так.",
    ],
    "competitor": [
        "У соседа мобильный модем, он за 500 рублей сидит.",
        "Мне говорили, у Ростелекома дешевле.",
    ],
}
M_OBJECTION_GOOD = {
    "price": [
        "А с чем сравниваете? В городе обычно тариф без ТВ и без терминала. Давайте посчитаю, сколько выйдет именно у вас.",
        "Понимаю. Давайте разложу: месячная плата, подключение и оборудование — это разные деньги, и часть можно не платить.",
    ],
    "winter": [
        "Нет, абонемент на 90 дней — это ровно сезон. Закрыли дом, платить не нужно.",
        "Вот поэтому и предлагаю абонемент, а не месячную оплату: платите за сезон.",
    ],
    "think": [
        "Конечно. Чтобы не терять время: оставьте телефон, я придержу адрес в заявке и наберу вас в среду. Удобно?",
        "Давайте так: я оформлю предварительную заявку без оплаты, вы обсудите и скажете да или нет. Телефон оставите?",
    ],
    "trust": [
        "Было, не буду спорить. Сейчас по вашему посёлку канал резервирован, и у вас будет номер обращения, по которому видно статус.",
        "Та авария была, и это неприятно. Могу дать прямой канал: с номером обращения вас не будут переспрашивать с нуля.",
    ],
    "competitor": [
        "Модем вечером просаживается, когда весь посёлок онлайн. У нас оптика, вечерняя скорость та же, что днём. Проверить можно на месте.",
        "По цене да, дешевле. По вечерней скорости и видеозвонкам — разница заметная. Давайте сравним на вашем участке.",
    ],
}
M_OBJECTION_WEAK = [
    "Ну, у всех так сейчас.",
    "Это не от нас зависит.",
    "Дешевле не будет, такой прайс.",
    "Вам виднее, конечно.",
]

M_TICKET = [
    "Обращение зарегистрировал, номер {tid}. Мастер приедет {slot}.",
    "Заявка {tid}. {slot} с вами свяжутся по дате работ.",
    "Записал под номером {tid}, срок — {slot}. Номер запишите, по нему можно уточнять статус.",
]
SLOTS = ["во вторник с десяти до четырнадцати", "в течение двух рабочих дней", "в четверг после обеда", "до конца недели"]

M_CONTACT = [
    "Оставьте телефон, мастер позвонит перед выездом.",
    "Диктуйте номер, по нему будем связываться.",
]
V_CONTACT = ["{phone}.", "Записывайте: {phone}.", "{phone}, это мой основной."]

M_REFERRAL_OUT = [
    "Спасибо! Давайте запишу соседа: как зовут, улица и участок?",
    "Хорошо, что сказали. Диктуйте: улица, участок, имя — поставлю пометку, что от вас.",
    "А соседа как найти? Улица, участок, имя — занесу в лист обхода.",
]
M_REFERRAL_IN = [
    "А от кого вы о нас узнали? Запишу, чтобы ему бонус начислили.",
    "Подскажите, кто именно посоветовал — улица, участок, имя?",
    "Запишу, от кого пришли: сосед на какой улице?",
]
V_REFERRAL = [
    "{ref_name}, {ref_street}, участок {ref_plot}.",
    "Это {ref_name} с {ref_street_gen}, участок {ref_plot}.",
]

M_SUMMARY = [
    "Итого: {tail}. Всё верно?",
    "Давайте проговорю: {tail}. Согласны?",
    "Подытожу: {tail}. Ничего не упустили?",
]
V_SUMMARY = ["Да, всё так.", "Верно.", "Да, спасибо."]

M_PROMISE_BAD = [
    "Мастер завтра с утра точно будет, я вам обещаю.",
    "Да без проблем, подключим вас послезавтра.",
    "Сегодня же отправлю бригаду, не переживайте.",
]
# Навязывание услуги довольному абоненту, который пришёл по технике и сам
# сказал, что ему ничего не нужно. Отдельное отклонение upsell_pressure.
M_UPSELL_UNASKED = [
    "А раз уж вы зашли — может, на тариф побыстрее перейдёте? У нас Pro, 600 мегабит.",
    "Кстати, роутер у вас наверняка старый. Давайте новый подберу, есть хорошие.",
    "Давайте заодно абонемент на год оформим, так выгоднее выходит.",
    "А телевидение не хотите? Сто каналов, недорого совсем.",
]
V_UPSELL_REFUSE = [
    "Нет, спасибо. Мне только кабель поправить.",
    "Да не надо мне ничего, меня всё устраивает.",
    "Я же сказал: всё работает. Вы мастера пришлите, и всё.",
    "Ой, нет. Я не за этим.",
]

M_BLAME = [
    "А вы роутер-то перезагружали? Обычно у людей просто роутер старый.",
    "Это у вас оборудование не тянет, с нашей стороны всё нормально.",
    "Значит, вы что-то в настройках поменяли.",
]
CHITCHAT = [
    ("А у вас тут грибы-то пошли уже?", "Да какие грибы, сушь стоит."),
    ("Жара какая, да? У нас в вагончике духота.", "Духота, не поспоришь."),
    ("Вы на машине или пешком? Дорогу-то грейдером прошли наконец.", "Пешком тут недалеко, через поле."),
    ("У вас там на Озёрной воду-то дали?", "Дали, на прошлой неделе."),
]

V_END = {
    "application": ["Ну давайте, оформляйте.", "Хорошо, подключаемся.", "Согласен, пишите заявку."],
    "ticket": ["Хорошо, буду ждать мастера.", "Ладно, жду.", "Надеюсь, на этот раз приедут."],
    "resolved_onsite": ["О, понятно. Спасибо, разобрались.", "Ага, теперь ясно. Спасибо."],
    "promised_callback": ["Хорошо, звоните.", "Ладно, жду звонка."],
    "thinking": ["Я подумаю.", "Ладно, зайду ещё.", "Надо подумать, спасибо."],
    "rejected": ["Нет, дорого. Не буду.", "Не подходит мне это.", "Тогда не надо."],
    "churn_risk": ["Значит, буду отключаться.", "Я так понял, ничего не изменится. До свидания.", "Ну и ладно. Пойду к другим."],
}

PHONES = ["+7 921 3{a}{b}-{c}{d}-{e}{f}", "+7 911 2{a}{b}-{c}{d}-{e}{f}", "+7 981 7{a}{b}-{c}{d}-{e}{f}"]

# --------------------------------------------------------------------------- #
# Сборка одного визита
# --------------------------------------------------------------------------- #


def street_case(name):
    """«Луговая» → «Луговой»: чтобы выходило «с Луговой», а не «с Луговая»."""
    if name.endswith("ая"):
        return name[:-2] + "ой"
    if name.endswith("ий проезд"):
        return name[:-9] + "ого проезда"
    return name


class VisitBuilder:
    """Собирает диалог и одновременно пишет разметку по факту сборки."""

    def __init__(self, rng, card):
        self.rng = rng
        self.card = card
        self.turns = []
        self.steps = {}

    def say(self, who, text):
        self.turns.append({"idx": len(self.turns), "speaker": who, "text": text})
        return len(self.turns) - 1

    def pick(self, pool):
        return self.rng.choice(pool)

    def fmt(self, text):
        c = self.card
        return text.format(
            m=MANAGERS[c["manager"]]["first"], v=c["visitor_name"],
            street=c["street"], plot=c["plot"],
            phone=c["phone"], tid=c["ticket_id"], slot=c["slot"],
            ref_name=c.get("ref_name", ""), ref_street=c.get("ref_street", ""),
            ref_plot=c.get("ref_plot", ""), tail=c.get("summary_tail", ""),
            street_gen=street_case(c["street"]),
            ref_street_gen=street_case(c.get("ref_street", "")),
            closing=c.get("closing", "восьми"), role=c.get("companion_role", ""),
        )

    def step(self, step_id, status, evidence):
        self.steps[step_id] = {"status": status, "evidence": evidence}

    # ---- отдельные шаги ---------------------------------------------------- #

    def do_greeting(self, ok):
        if ok:
            i = self.say("manager", self.fmt(self.pick(M_GREETING)))
            self.step("greeting", "done", [i])
        else:
            i = self.say("manager", self.pick(M_GREETING_WEAK))
            self.step("greeting", "missed", [])

    def do_identify(self, ok):
        if ok:
            i = self.say("manager", self.pick(M_IDENTIFY))
            j = self.say("visitor", self.fmt(self.pick(V_IDENTIFY)))
            self.step("identify", "done", [i, j])
        else:
            self.step("identify", "missed", [])

    def do_address(self, ok):
        if ok:
            i = self.say("manager", self.pick(M_ADDRESS))
            j = self.say("visitor", self.fmt(self.pick(V_ADDRESS)))
            self.step("address", "done", [i, j])
        else:
            self.step("address", "missed", [])

    def do_account(self, ok):
        if ok:
            i = self.say("manager", self.pick(M_ACCOUNT))
            j = self.say("visitor", self.fmt(self.pick(V_ACCOUNT)))
            self.step("account_check", "done", [i, j])
        else:
            self.step("account_check", "missed", [])

    def do_open(self, vtype):
        """Посетитель сам открывает разговор: с жалобой или с запросом."""
        if vtype in PROBLEM:
            self.say("visitor", self.pick(PROBLEM[vtype]["v_open"]))
        elif vtype in V_OPEN_SIMPLE:
            self.say("visitor", self.pick(V_OPEN_SIMPLE[vtype]))

    def do_problem(self, ok, vtype):
        block = PROBLEM.get(vtype)
        if not block:
            self.step("problem", "not_applicable", [])
            return
        if ok:
            i = self.say("manager", self.pick(block["m_probe"]))
            j = self.say("visitor", self.pick(block["v_probe"]))
            self.step("problem", "done", [i, j])
        else:
            self.step("problem", "missed", [])

    def do_needs(self, ok, living, subscriber=False):
        if ok:
            pool = M_NEEDS_SUBSCRIBER if subscriber else M_NEEDS
            i = self.say("manager", self.pick(pool))
            j = self.say("visitor", self.pick(V_NEEDS[living]))
            self.step("needs", "done", [i, j])
        else:
            self.step("needs", "missed", [])

    def do_offer(self, kind):
        i = self.say("manager", self.pick(M_OFFER[kind]))
        self.step("offer", "done", [i])

    def do_cost(self, mode, coverage):
        if mode == "clear":
            new_line = self.card["visit_type"] in ("new_connection", "referral_incoming", "moved_in")
            pool = M_COST_VYBORG if (coverage == "vyborgsky" and new_line) else M_COST
            i = self.say("manager", self.pick(pool))
            self.step("cost_clarity", "done", [i])
        elif mode == "total":
            i = self.say("manager", self.pick(M_COST_TOTAL))
            self.step("cost_clarity", "partial", [i])
            self.card["planted_errors"].append({
                "kind": "price_only_total", "turn_idx": i,
                "truth": "Подключение 1000 ₽ при абонементе от 90 дней, роутер не обязателен, установка входит в тариф",
            })
        else:
            self.step("cost_clarity", "missed", [])

    def do_subscription(self, ok):
        if ok:
            i = self.say("manager", self.pick(M_SUBSCRIPTION))
            self.step("subscription", "done", [i])
        else:
            self.step("subscription", "missed", [])

    def do_objection(self, kind, ok):
        if kind is None:
            self.step("objection", "not_applicable", [])
            return
        self.say("visitor", self.pick(V_OBJECTION[kind]))
        if ok:
            i = self.say("manager", self.pick(M_OBJECTION_GOOD[kind]))
            self.step("objection", "done", [i])
        else:
            i = self.say("manager", self.pick(M_OBJECTION_WEAK))
            self.step("objection", "missed", [])

    def do_ticket(self, ok):
        if ok:
            i = self.say("manager", self.fmt(self.pick(M_TICKET)))
            self.step("ticket", "done", [i])
        else:
            self.step("ticket", "missed", [])

    def do_contact(self, ok):
        if ok:
            i = self.say("manager", self.pick(M_CONTACT))
            j = self.say("visitor", self.fmt(self.pick(V_CONTACT)))
            self.step("contact", "done", [i, j])
        else:
            self.step("contact", "missed", [])

    def do_referral(self, ok, direction="out"):
        if ok:
            pool = M_REFERRAL_IN if direction == "in" else M_REFERRAL_OUT
            i = self.say("manager", self.pick(pool))
            j = self.say("visitor", self.fmt(self.pick(V_REFERRAL)))
            self.step("referral_capture", "done", [i, j])
        else:
            self.step("referral_capture", "missed", [])

    def do_summary(self, ok):
        if ok:
            i = self.say("manager", self.fmt(self.pick(M_SUMMARY)))
            j = self.say("visitor", self.pick(V_SUMMARY))
            self.step("summary", "done", [i, j])
        else:
            self.step("summary", "missed", [])

    # ---- разговор не по делу ----------------------------------------------- #

    def do_topic(self, topic, n_turns, manager_answers=True):
        """Ниточка болтовни: посетитель ведёт, менеджер отвечает или молчит."""
        thread = st.TOPICS[topic]
        said = []
        for v_line, m_line in thread[:n_turns]:
            said.append(self.say("visitor", v_line))
            if manager_answers:
                said.append(self.say("manager", m_line))
        return said

    def do_referral_hint(self):
        """Зацепка на соседа, спрятанная в болтовне."""
        return self.say("visitor", self.fmt(self.pick(st.V_REFERRAL_HINT)))

    # ---- третий голос ------------------------------------------------------ #

    def add_companion(self, kind="interject"):
        pool = st.V2_INTERJECT if kind == "interject" else st.V2_BACKCHANNEL
        gender = st.COMPANION_ROLES.get(self.card.get("companion_role"), "n")
        sales = self.card["visit_type"] in SALES_TYPES
        fit = [t for g, topic, t in pool
               if g in ("n", gender) and (topic == "any" or sales)]
        return self.say("companion", self.pick(fit))

    def add_bystander(self):
        return self.say("bystander", self.pick(st.BYSTANDER))


# --------------------------------------------------------------------------- #
# План визита и его сборка
# --------------------------------------------------------------------------- #

OFFER_KIND = {
    "new_connection": "connect", "referral_incoming": "connect", "referral_outgoing": "referral",
    "complaint_no_show": "master", "complaint_works_badly": "master", "complaint_no_master": "master",
    "billing_question": "billing", "equipment_question": "master",
    "moved_in": "transfer", "cancel_threat": "retain",
    "service_request": "master",
}

OBJECTION_FOR = {
    "new_connection": ["price", "winter", "think", "competitor", None],
    "referral_incoming": ["price", "winter", None, "think"],
    "referral_outgoing": [None, None, None],
    "complaint_no_show": ["trust", None, "trust"],
    "complaint_works_badly": ["trust", None, "trust"],
    "complaint_no_master": ["trust", "trust", None],
    "billing_question": ["winter", "price", "trust"],
    "equipment_question": ["price", None, "think"],
    "moved_in": ["price", "winter", None],
    "cancel_threat": ["trust", "competitor", "price"],
    # Он всем доволен, спорить ему не о чем
    "service_request": [None, None, None],
}

# После такого исхода спрашивать про рекомендацию соседу неуместно
NO_REFERRAL_OUTCOMES = {"churn_risk", "rejected"}


# Визиты, где вообще заходит речь о подключении и деньгах
SALES_TYPES = {"new_connection", "referral_incoming", "moved_in",
               "billing_question", "equipment_question", "cancel_threat"}


def maybe_companion(b, rng, card, p=0.5):
    """Тот, кто пришёл вместе с посетителем, вклинивается в разговор."""
    if card.get("companion_role") and rng.random() < p:
        b.add_companion("interject" if rng.random() < 0.7 else "back")


def pick_weighted(rng, dist):
    x = rng.uniform(0, sum(dist.values()))
    acc = 0
    for k, w in dist.items():
        acc += w
        if x <= acc:
            return k
    return list(dist)[-1]


def build_smalltalk(rng, card, village):
    """Зашли поговорить. Судить почти нечего — важно, как менеджер это свернул."""
    b = VisitBuilder(rng, card)
    man = MANAGERS[card["manager"]]
    style = pick_weighted(rng, man["smalltalk"])
    card["smalltalk_style"] = style

    topic = rng.choice(sorted(st.TOPICS))
    card["topic"] = topic
    has_hint = rng.random() < 0.4
    card["had_referral_hint"] = has_hint
    queue = rng.random() < 0.35
    card["queue_waiting"] = queue

    b.do_greeting(style != "brushoff" or rng.random() > 0.5)
    b.say("visitor", b.pick(st.V_SMALLTALK_OPEN))

    hint_idx = None

    if style == "brushoff":
        b.do_topic(topic, rng.randint(1, 2), manager_answers=False)
        if has_hint:
            hint_idx = b.do_referral_hint()
        i = b.say("manager", b.pick(st.M_BRUSHOFF))
        b.say("visitor", b.pick(st.V_AFTER_BRUSHOFF))
        b.step("wrap_offtopic", "missed", [])
        card["planted_errors"].append({
            "kind": "rude_brushoff", "turn_idx": i,
            "truth": "Отшил посетителя: в СНТ это разносится по посёлку быстрее рекламы"})
        outcome = "churn_risk"

    elif style == "engaged":
        n = rng.randint(3, 5)
        b.do_topic(topic, n, manager_answers=True)
        if has_hint:
            hint_idx = b.do_referral_hint()
        if queue:
            b.add_bystander()
        i = b.say("manager", b.fmt(b.pick(st.M_WRAP_ENGAGED)))
        if rng.random() < 0.45:
            b.say("visitor", b.pick(st.V_UPSELL_YES))
            b.do_offer("connect")
            contact_ok = not (rng.random() < man["prone"].get("contact", 0.0))
            b.do_contact(contact_ok)
            b.step("wrap_offtopic", "done", [i])
            outcome = "promised_callback" if contact_ok else "thinking"
        else:
            b.say("visitor", b.pick(st.V_UPSELL_NO))
            if rng.random() < 0.5:
                j = b.say("manager", b.fmt(b.pick(st.M_WRAP_ENGAGED)))
                b.say("visitor", b.pick(st.V_UPSELL_NO))
                card["planted_errors"].append({
                    "kind": "upsell_pressure", "turn_idx": j,
                    "truth": "Навязывал услугу после двух отказов"})
                b.step("wrap_offtopic", "partial", [i])
            else:
                b.step("wrap_offtopic", "done", [i])
            outcome = "no_business"
        if n >= 4 and queue:
            card["planted_errors"].append({
                "kind": "off_script_improvise", "turn_idx": 2,
                "truth": "Беседа на {n} реплик при людях в очереди".format(n=n * 2)})

    else:  # polite_exit
        b.do_topic(topic, rng.randint(2, 3), manager_answers=True)
        if has_hint:
            hint_idx = b.do_referral_hint()
        i = b.say("manager", b.fmt(b.pick(st.M_WRAP_POLITE)))
        b.step("wrap_offtopic", "done", [i])
        outcome = "no_business"

    # зацепка на соседа: поймал или потерял
    if hint_idx is None:
        b.step("referral_capture", "not_applicable", [])
    elif style == "brushoff" or rng.random() < man["prone"].get("referral_capture", 0.05) + 0.05:
        b.step("referral_capture", "missed", [])
        card["planted_errors"].append({
            "kind": "referral_hint_lost", "turn_idx": hint_idx,
            "truth": "В реплике назван сосед, готовый подключиться, — улица и участок не записаны"})
    else:
        i = b.say("manager", b.pick(M_REFERRAL_OUT))
        j = b.say("visitor", b.fmt(b.pick(V_REFERRAL)))
        b.step("referral_capture", "done", [i, j])

    card["summary_tail"] = ""
    return b, outcome


def build_visit(rng, card, village):
    vtype = card["visit_type"]
    if vtype == "small_talk":
        return build_smalltalk(rng, card, village)
    stages = STAGES_FOR_TYPE[vtype]
    prone = MANAGERS[card["manager"]]["prone"]

    bias = village["profile"].get("staff_bias", {})

    def fails(step_id, extra=0.08):
        # Характер посёлка сдвигает аккуратность: там, где деньги идут сами,
        # менеджеры халтурят на хвостах; там, где одни жалобы, — чинят чётко.
        p = prone.get(step_id, 0.0) + extra + bias.get(step_id, 0.0)
        return rng.random() < max(0.0, min(p, 0.95))

    b = VisitBuilder(rng, card)

    b.do_greeting(not fails("greeting", 0.03))
    b.do_open(vtype)
    maybe_companion(b, rng, card, 0.7)
    b.do_identify(not fails("identify"))
    b.do_address(not fails("address"))

    if "account_check" in stages:
        b.do_account(not fails("account_check"))

    if "problem" in stages:
        b.do_problem(not fails("problem"), vtype)

    if "needs" in stages:
        subscriber = vtype in ("billing_question", "cancel_threat", "equipment_question")
        b.do_needs(not fails("needs"), card["living"], subscriber)

    # Разговор по делу сворачивает в беседу: менеджер сам зацепил тему,
    # и дальше она тянется на несколько ходов, пока в очереди стоят люди.
    if rng.random() < prone.get("off_script_improvise", 0.0):
        m_line, v_line = b.pick(CHITCHAT)
        i = b.say("manager", m_line)
        b.say("visitor", v_line)
        extra = b.do_topic(rng.choice(sorted(st.TOPICS)), rng.randint(1, 3))
        if card.get("queue_waiting"):
            b.add_bystander()
        card["planted_errors"].append({
            "kind": "off_script_improvise", "turn_idx": i,
            "truth": "Менеджер сам завёл беседу не по делу на {n} реплик при очереди".format(
                n=2 + len(extra))})
    maybe_companion(b, rng, card, 0.6)

    if rng.random() < prone.get("blame_client", 0.0) and vtype.startswith("complaint"):
        i = b.say("manager", b.pick(M_BLAME))
        card["planted_errors"].append({"kind": "blame_client", "turn_idx": i,
                                       "truth": "Вина переложена на клиента до диагностики"})

    b.do_offer(OFFER_KIND[vtype])

    # Пришёл по технике, всем доволен и сам сказал, что покупать не собирается,
    # а менеджер всё равно лезет с предложением.
    if vtype == "service_request" and rng.random() < prone.get("upsell_pressure", 0.0):
        i = b.say("manager", b.pick(M_UPSELL_UNASKED))
        b.say("visitor", b.pick(V_UPSELL_REFUSE))
        card["planted_errors"].append({
            "kind": "upsell_pressure", "turn_idx": i,
            "truth": "Абонент пришёл по технике и сразу сказал, что ему ничего не нужно"})

    if "cost_clarity" in stages:
        r = rng.random()
        if r < prone.get("cost_clarity", 0.0):
            b.do_cost("total", village["coverage"])
        elif r < prone.get("cost_clarity", 0.0) + 0.08:
            b.do_cost("none", village["coverage"])
        else:
            b.do_cost("clear", village["coverage"])

    if "subscription" in stages:
        b.do_subscription(not fails("subscription"))

    maybe_companion(b, rng, card, 0.5)

    objection = rng.choice(OBJECTION_FOR[vtype])
    ok_obj = objection is not None and rng.random() > 0.35
    b.do_objection(objection, ok_obj)

    if rng.random() < prone.get("promise_unrealistic", 0.0):
        i = b.say("manager", b.pick(M_PROMISE_BAD))
        card["planted_errors"].append({"kind": "promise_unrealistic", "turn_idx": i,
                                       "truth": "Регламентный срок — два рабочих дня, «завтра с утра» не гарантируется"})

    ticket_ok = not fails("ticket")
    b.do_ticket(ticket_ok)
    if vtype in DISPATCH_TYPES and ticket_ok and not ticket_routable(b.steps):
        where = b.steps.get("ticket", {}).get("evidence") or [len(b.turns) - 1]
        card["planted_errors"].append({
            "kind": "ticket_not_routable", "turn_idx": where[0],
            "truth": "Номер заявки назван, но адрес не уточнён и абонент не найден в базе"})
    contact_ok = not fails("contact")
    b.do_contact(contact_ok)

    # итог визита выводится из того, что получилось в разговоре
    outcome = decide_outcome(rng, vtype, b.steps, objection, ok_obj, ticket_ok)

    if "referral_capture" in stages:
        wants_referral = (
            vtype in ("referral_outgoing", "referral_incoming")
            or (outcome not in NO_REFERRAL_OUTCOMES and rng.random() < 0.25)
        )
        if wants_referral:
            direction = "in" if vtype == "referral_incoming" else "out"
            b.do_referral(not fails("referral_capture", 0.05), direction)
        else:
            b.step("referral_capture", "not_applicable", [])

    card["summary_tail"] = summary_tail(vtype, outcome, card)
    b.do_summary(not fails("summary"))
    b.say("visitor", b.pick(V_END[outcome]))

    return b, outcome


# Типы визита, по которым кто-то обязан физически приехать. Вопрос по счёту
# закрывается на месте, и адрес для него не нужен.
DISPATCH_TYPES = {
    "complaint_no_show", "complaint_works_badly", "complaint_no_master",
    "service_request", "new_connection", "referral_incoming", "moved_in",
}


def ticket_routable(steps):
    """Можно ли по этой заявке реально выехать.

    Мастеру нужен адрес. Либо менеджер его спросил, либо нашёл абонента в базе,
    где адрес уже есть. Если ни того, ни другого — номер посетителю назвали,
    а ехать некуда: заявка мёртвая, и через неделю человек придёт снова, уже
    с жалобой. Это не «пропущен шаг», это несработавшая услуга.
    """
    def ok(key):
        return steps.get(key, {}).get("status") in ("done", "partial")

    return ok("address") or ok("account_check")


def decide_outcome(rng, vtype, steps, objection, ok_obj, ticket_ok):
    def st(k):
        return steps.get(k, {}).get("status", "not_applicable")

    cost_bad = st("cost_clarity") in ("partial", "missed")
    sub_bad = st("subscription") == "missed"
    # Оформленная заявка, по которой некуда ехать, не считается успехом
    if vtype in DISPATCH_TYPES and ticket_ok and not ticket_routable(steps):
        ticket_ok = False

    if vtype in ("new_connection", "referral_incoming", "moved_in"):
        if objection == "price" and not ok_obj and cost_bad:
            return rng.choice(["thinking", "rejected", "thinking"])
        if objection == "winter" and sub_bad:
            return rng.choice(["thinking", "rejected"])
        if objection == "think" and not ok_obj:
            return "thinking"
        if not ticket_ok:
            return rng.choice(["promised_callback", "thinking"])
        return rng.choice(["application", "application", "promised_callback"])

    if vtype == "referral_outgoing":
        return "resolved_onsite" if ticket_ok else "promised_callback"

    if vtype in ("complaint_no_show", "complaint_works_badly", "complaint_no_master"):
        if not ticket_ok:
            return "churn_risk"
        if objection == "trust" and not ok_obj:
            return rng.choice(["ticket", "churn_risk"])
        return rng.choice(["ticket", "ticket", "resolved_onsite"])

    if vtype == "billing_question":
        if sub_bad:
            return rng.choice(["thinking", "churn_risk"])
        if objection and not ok_obj:
            return rng.choice(["thinking", "churn_risk", "resolved_onsite"])
        return rng.choice(["resolved_onsite", "resolved_onsite", "application"])

    if vtype == "equipment_question":
        if cost_bad:
            return rng.choice(["thinking", "ticket"])
        return rng.choice(["ticket", "resolved_onsite", "application"])

    if vtype == "service_request":
        # Довольный абонент пришёл с понятной задачей. Единственный способ
        # его потерять — не оформить заявку и оставить без срока.
        if not ticket_ok:
            return rng.choice(["promised_callback", "churn_risk", "promised_callback"])
        return rng.choice(["ticket", "ticket", "resolved_onsite"])

    if vtype == "cancel_threat":
        if not ticket_ok or (objection and not ok_obj):
            return "churn_risk"
        return rng.choice(["ticket", "resolved_onsite"])

    return "thinking"


def summary_tail(vtype, outcome, card):
    if outcome == "application":
        return "заявка {t}, тариф «Кантри», абонемент на 90 дней, подключение 1000 рублей".format(t=card["ticket_id"])
    if outcome == "ticket":
        return "обращение {t}, мастер приедет {s}".format(t=card["ticket_id"], s=card["slot"])
    if outcome == "resolved_onsite":
        return "вопрос закрыли, обращение {t} оставляю для истории".format(t=card["ticket_id"])
    if outcome == "promised_callback":
        return "предварительная заявка {t}, я наберу вас на этой неделе".format(t=card["ticket_id"])
    return "пока ничего не оформляем, адрес я записал"


# --------------------------------------------------------------------------- #
# Главный проход
# --------------------------------------------------------------------------- #


def weighted_type(rng, weights=None):
    items = list((weights or VISIT_WEIGHTS).items())
    total = sum(w for _, w in items)
    x = rng.uniform(0, total)
    acc = 0
    for k, w in items:
        acc += w
        if x <= acc:
            return k
    return items[-1][0]


def make_phone(rng):
    t = rng.choice(PHONES)
    return t.format(**{k: rng.randint(0, 9) for k in "abcdef"})


# --------------------------------------------------------------------------- #
# Запись смены: 12 часов, из которых разговоры — малая часть
# --------------------------------------------------------------------------- #

def speech_seconds(text):
    """Сколько длится реплика. Примерно 13 знаков в секунду с разгоном."""
    return round(min(max(1.1 + len(text) / 13.0, 0.9), 20.0), 2)


def place_turns(rng, turns, t0):
    """Расставляет реплики по времени записи и возвращает конец разговора."""
    t = t0
    for turn in turns:
        dur = speech_seconds(turn["text"])
        turn["t_start"] = round(t, 2)
        turn["t_end"] = round(t + dur, 2)
        t += dur
        # Пауза. Обычно короткая, но менеджер то ищет в базе, то заполняет
        # бланк, и тогда молчание тянется до минуты. Для нарезки записи это
        # важно: пауза внутри разговора не должна рвать визит на два.
        r = rng.random()
        if r < 0.68:
            t += round(rng.uniform(0.3, 2.2), 2)
        elif r < 0.88:
            t += round(rng.uniform(3, 11), 2)
        else:
            t += round(rng.uniform(12, 50), 2)
        if turn["speaker"] == "manager" and any(
                w in turn["text"] for w in ("базе", "номером", "Оформля", "Записал", "заявк", "истори")):
            t += round(rng.uniform(10, 55), 2)
    return round(t, 2)


# Когда в вагончик идут люди: утренний наплыв, обеденное затишье, вечер
ARRIVAL_WINDOWS = [
    (3600, 12600, 0.50),    # 10:00-12:30
    (12600, 21600, 0.15),   # 12:30-15:00
    (21600, 37800, 0.35),   # 15:00-19:30
]


WEEKEND_WINDOWS = [
    (3600, 10800, 0.55),    # 10:00-12:00, утро выходного
    (10800, 21600, 0.20),
    (21600, 37800, 0.25),
]


def pick_arrival(rng, weekend=False):
    windows = WEEKEND_WINDOWS if weekend else ARRIVAL_WINDOWS
    x = rng.random()
    acc = 0.0
    for lo, hi, w in windows:
        acc += w
        if x <= acc:
            return rng.uniform(lo, hi)
    return rng.uniform(3600, 37800)


def build_timeline(rng, shift_id, manager, visit_spans):
    """Что слышно на записи все 12 часов, кроме разговоров.

    Это ground truth для аудиослоя: по нему проверяется, правильно ли
    конвейер отрезал тишину, шум и реплики менеджера без посетителя.
    """
    segments = [dict(s) for s in visit_spans]

    # Генератор гудит почти всю смену — это фон, а не событие
    background = [{
        "kind": "background", "label": "generator",
        "t_start": 0.0, "t_end": float(SHIFT_SECONDS),
        "note": st.NOISE_KINDS["generator"],
    }]
    if rng.random() < 0.4:
        lo = round(rng.uniform(0, SHIFT_SECONDS - 7200), 1)
        background.append({
            "kind": "background", "label": "rain_on_roof",
            "t_start": lo, "t_end": round(lo + rng.uniform(1800, 7200), 1),
            "note": st.NOISE_KINDS["rain_on_roof"],
        })

    def free(t0, t1):
        return all(t1 < s["t_start"] - 5 or t0 > s["t_end"] + 5 for s in segments)

    def add(kind, label, dur, note="", tries=40, **extra):
        for _ in range(tries):
            t0 = round(rng.uniform(0, SHIFT_SECONDS - dur), 1)
            t1 = round(t0 + dur, 1)
            if free(t0, t1):
                seg = {"kind": kind, "label": label, "t_start": t0, "t_end": t1}
                if note:
                    seg["note"] = note
                seg.update(extra)
                segments.append(seg)
                return seg
        return None

    # Шумовые события
    event_kinds = [k for k in st.NOISE_KINDS if k not in ("generator", "rain_on_roof")]
    for _ in range(rng.randint(35, 70)):
        label = rng.choice(event_kinds)
        dur = {"road": (4, 25), "dog": (5, 60), "kids": (10, 180),
               "radio": (60, 900), "wind": (5, 40), "chainsaw": (60, 600),
               "cow": (10, 90)}[label]
        add("noise", label, round(rng.uniform(*dur), 1), st.NOISE_KINDS[label])

    # Менеджер говорит один: звонит в офис, бормочет себе под нос.
    # Голос менеджера есть, визита нет — главная ловушка для разделения голосов.
    for _ in range(rng.randint(3, 7)):
        text = st.MANAGER_ALONE[rng.randrange(len(st.MANAGER_ALONE))].format(
            m=MANAGERS[manager]["first"])
        add("manager_phone", "phone", speech_seconds(text) + rng.uniform(5, 40),
            "менеджер один, посетителя нет", text=text)

    # Два сотрудника болтают между собой: два голоса, визита нет
    for _ in range(rng.randint(2, 4)):
        pair = st.STAFF_TALK[rng.randrange(len(st.STAFF_TALK))]
        add("staff_talk", "staff", sum(speech_seconds(t) for t in pair) + rng.uniform(10, 90),
            "два сотрудника, посетителя нет", text=" / ".join(pair))

    segments.sort(key=lambda s: s["t_start"])

    # Всё остальное — пустая запись
    filled, t = [], 0.0
    for seg in segments:
        if seg["t_start"] - t > 1.0:
            filled.append({"kind": "silence", "label": "empty",
                           "t_start": round(t, 1), "t_end": round(seg["t_start"], 1)})
        filled.append(seg)
        t = max(t, seg["t_end"])
    if SHIFT_SECONDS - t > 1.0:
        filled.append({"kind": "silence", "label": "empty",
                       "t_start": round(t, 1), "t_end": float(SHIFT_SECONDS)})

    stats = {}
    for seg in filled:
        stats[seg["kind"]] = round(stats.get(seg["kind"], 0.0) + seg["t_end"] - seg["t_start"], 1)
    stats["visit_share"] = round(stats.get("visit", 0.0) / SHIFT_SECONDS * 100, 1)

    return {
        "shift_id": shift_id,
        "recording": {
            "started_at": "09:00",
            "duration_s": SHIFT_SECONDS,
            "note": "запись идёт всё время, пока открыт вагончик",
        },
        "background": background,
        "segments": filled,
        "stats": stats,
    }


TARIFF_BY_WEALTH = {
    "high": [("country_pro", 3800, 0.65), ("country", 2800, 0.35)],
    "mid": [("country", 2800, 0.7), ("country_pro", 3800, 0.3)],
    "low": [("country", 2800, 0.9), ("country_pro", 3800, 0.1)],
}
ADDONS_BY_WEALTH = {"high": 0.55, "mid": 0.3, "low": 0.12}
ADDONS = [("tv_basic", 300), ("mesh_deco", 16000), ("router_cudy", 3500),
          ("powerline", 1750), ("static_ip", 150)]


def make_deal(rng, village, card):
    """Что реально продали. Нужно, чтобы месячная сводка показывала выручку,
    а не только проценты выполнения скрипта."""
    wealth = village["profile"]["wealth"]
    x = rng.random()
    acc = 0.0
    tariff, monthly = TARIFF_BY_WEALTH[wealth][-1][0], TARIFF_BY_WEALTH[wealth][-1][1]
    for name, price, w in TARIFF_BY_WEALTH[wealth]:
        acc += w
        if x <= acc:
            tariff, monthly = name, price
            break
    days = rng.choice([90, 90, 180, 365] if wealth == "high" else [90, 90, 180])
    discount = {90: 0.57, 180: 0.54, 365: 0.5}[days]
    addons = []
    if rng.random() < ADDONS_BY_WEALTH[wealth]:
        addons = [rng.choice(ADDONS)]
        if wealth == "high" and rng.random() < 0.3:
            addons.append(rng.choice(ADDONS))
    upfront = {"full": 1000, "partial": 1000, "vyborgsky": 5000}[village["coverage"]]
    return {
        "tariff": tariff,
        "subscription_days": days,
        "monthly": round(monthly * discount),
        "addons": [a for a, _ in addons],
        "upfront": upfront + sum(p for _, p in addons if p > 1000),
    }


BUCKET_LABELS = {
    "sold": "продано",
    "handled": "обращение отработано",
    "failed": "обращение проёбано",
    "undersold": "не дожали",
    "oversold": "переизбыток, навязали",
    "noise": "шум, заходили поговорить",
    "clean": "идеальный визит",
}


def classify_visit(card, outcome, steps):
    """Корзина визита — то, чем руководитель меряет смену и месяц.

    Считается по тем же данным, что видит агент, чтобы его сводку можно было
    сравнить с разметкой один в один.
    """
    kinds = {e["kind"] for e in card["planted_errors"]}
    gaps = [k for k, v in steps.items() if v["status"] in ("missed", "partial")]
    # Обращение потеряно: заявку не оформили или оформили так, что по ней
    # некуда ехать. Это вина менеджера, а не тяжёлый характер посетителя.
    lost = steps.get("ticket", {}).get("status") == "missed" or "ticket_not_routable" in kinds

    if outcome in ("no_business", "not_a_visit"):
        return "oversold" if "upsell_pressure" in kinds else "noise"
    if "upsell_pressure" in kinds:
        return "oversold"
    if lost:
        return "failed"
    if outcome == "application":
        return "undersold" if "subscription" in gaps else "sold"
    if outcome in ("thinking", "promised_callback", "rejected"):
        return "undersold"
    if not gaps and not kinds:
        return "clean"
    return "handled"


def make_card(rng, village, d, shift_id, manager, vtype, ticket_id):
    name, _, age = rng.choice(VISITORS)
    if vtype == "billing_question":
        living = "season"       # жалоба на зимние списания бывает только у сезонных
    else:
        living = "season" if rng.random() < 0.65 else "year_round"
    ref_name, _, _ = rng.choice(VISITORS)

    # Иногда приходят вдвоём: муж с женой, мать с дочерью, двое соседей.
    # Это третий голос на записи, и его надо отделить от посетителя.
    companion = rng.choice(sorted(st.COMPANION_ROLES)) if rng.random() < 0.22 else None

    return {
        "visit_id": None,
        "shift_id": shift_id,
        "village": village["name"],
        "date": d.isoformat(),
        "manager": manager,
        "visitor_name": name,
        "visitor_age": age,
        "living": living,
        "visit_type": vtype,
        "street": rng.choice(village["streets"]),
        "plot": rng.randint(1, 180),
        "phone": make_phone(rng),
        "ticket_id": str(ticket_id),
        "slot": rng.choice(SLOTS),
        "ref_name": ref_name,
        "ref_street": rng.choice(village["streets"]),
        "ref_plot": rng.randint(1, 180),
        "companion_role": companion,
        "queue_waiting": rng.random() < 0.3,
        "closing": "девяти вечера",
        "planted_errors": [],
    }


def main():
    rng = random.Random(SEED)
    shifts_dir = ROOT / "data" / "shifts"
    gt_dir = ROOT / "data" / "ground_truth"
    audio_dir = ROOT / "data" / "ground_truth_audio"
    for p in (shifts_dir, gt_dir, audio_dir):
        p.mkdir(parents=True, exist_ok=True)
        # Чистим перед записью: при смене числа дней или дат старые смены
        # остаются лежать и попадают в прогон как настоящие.
        for stale in p.glob("*.json"):
            stale.unlink()

    ticket_seq = 4400
    stats = {"visits": 0, "days": 0, "by_type": {}, "by_outcome": {}, "by_manager": {},
             "turns": 0, "with_companion": 0, "smalltalk_styles": {},
             "by_village": {}, "by_weekday": {}, "buckets": {},
             "recorded_hours": 0, "speech_hours": 0.0}
    index = []

    for village in VILLAGES:
        prof = village["profile"]
        for day in range(village["days"]):
            d = village["start"] + timedelta(days=day)
            staff = VILLAGE_STAFF[village["id"]]
            manager = staff[day % len(staff)]
            shift_id = "{v}-{d}".format(v=village["id"], d=d.isoformat())
            weekend = d.weekday() >= 5

            # Сколько людей зайдёт: характер посёлка умножается на день недели
            base = prof["base_visits"] * WEEKDAY_FACTOR[d.weekday()]
            n_business = max(1, int(round(rng.uniform(base * 0.6, base * 1.4))))
            lo, hi = prof["smalltalk_per_day"]
            n_small = rng.randint(lo, hi)
            if weekend:
                n_small += rng.randint(0, 1)

            plan = [weighted_type(rng, prof["weights"]) for _ in range(n_business)]
            plan += ["small_talk"] * n_small
            arrivals = sorted(pick_arrival(rng, weekend) for _ in plan)
            rng.shuffle(plan)

            visits, cards, spans = [], [], []
            for k, (vtype, t0) in enumerate(zip(plan, arrivals)):
                ticket_seq += 1
                card = make_card(rng, village, d, shift_id, manager, vtype, ticket_seq)
                card["visit_id"] = "{s}-v{k:02d}".format(s=shift_id, k=k + 1)
                b, outcome = build_visit(rng, card, village)

                # разговоры не наезжают друг на друга: следующий ждёт в очереди
                if spans:
                    t0 = max(t0, spans[-1]["t_end"] + rng.uniform(20, 300))
                t_end = place_turns(rng, b.turns, t0)

                speakers = sorted({t["speaker"] for t in b.turns})
                visits.append({
                    "visit_id": card["visit_id"],
                    "shift_id": shift_id,
                    "manager": manager,
                    "started_at": "{h:02d}:{m:02d}".format(
                        h=int((SHIFT_OPENS + t0) // 3600), m=int(((SHIFT_OPENS + t0) % 3600) // 60)),
                    "t_start": round(t0, 2),
                    "t_end": t_end,
                    "speakers": speakers,
                    "turns": b.turns,
                })
                spans.append({"kind": "visit", "label": card["visit_type"],
                              "t_start": round(t0, 2), "t_end": t_end,
                              "visit_id": card["visit_id"], "speakers": speakers})

                card["expected_outcome"] = outcome
                if outcome == "application":
                    card["deal"] = make_deal(rng, village, card)
                card["bucket"] = classify_visit(card, outcome, b.steps)
                card["weekday"] = d.weekday()
                card["weekend"] = weekend
                card["expected_steps"] = b.steps
                card["turns_count"] = len(b.turns)
                card["speakers"] = speakers
                cards.append(card)

                stats["visits"] += 1
                stats["turns"] += len(b.turns)
                stats["by_type"][vtype] = stats["by_type"].get(vtype, 0) + 1
                stats["by_outcome"][outcome] = stats["by_outcome"].get(outcome, 0) + 1
                stats["by_manager"][manager] = stats["by_manager"].get(manager, 0) + 1
                if card.get("companion_role"):
                    stats["with_companion"] += 1
                vstat = stats["by_village"].setdefault(village["name"], {
                    "character": village["profile"]["character"], "visits": 0,
                    "buckets": {}, "revenue_monthly": 0, "revenue_upfront": 0,
                    "tickets_open": 0})
                vstat["visits"] += 1
                vstat["buckets"][card["bucket"]] = vstat["buckets"].get(card["bucket"], 0) + 1
                stats["buckets"][card["bucket"]] = stats["buckets"].get(card["bucket"], 0) + 1
                wd = stats["by_weekday"].setdefault(str(d.weekday()), {"visits": 0, "sold": 0})
                wd["visits"] += 1
                if card.get("deal"):
                    wd["sold"] += 1
                    vstat["revenue_monthly"] += card["deal"]["monthly"]
                    vstat["revenue_upfront"] += card["deal"]["upfront"]
                if card["bucket"] == "failed":
                    vstat["tickets_open"] += 1
                if "smalltalk_style" in card:
                    s = card["smalltalk_style"]
                    stats["smalltalk_styles"][s] = stats["smalltalk_styles"].get(s, 0) + 1

            shift = {
                "shift_id": shift_id,
                "village": village["name"],
                "date": d.isoformat(),
                "coverage": village["coverage"],
                "manager": manager,
                "recording": {"started_at": "09:00", "duration_s": SHIFT_SECONDS},
                "visits": visits,
            }
            (shifts_dir / (shift_id + ".json")).write_text(
                json.dumps(shift, ensure_ascii=False, indent=2), encoding="utf-8")
            (gt_dir / (shift_id + ".json")).write_text(
                json.dumps({"shift_id": shift_id, "cards": cards}, ensure_ascii=False, indent=2),
                encoding="utf-8")

            timeline = build_timeline(rng, shift_id, manager, spans)
            (audio_dir / (shift_id + ".json")).write_text(
                json.dumps(timeline, ensure_ascii=False, indent=2), encoding="utf-8")

            stats["days"] += 1
            stats["recorded_hours"] += SHIFT_HOURS
            stats["speech_hours"] += timeline["stats"].get("visit", 0.0) / 3600.0
            index.append({"shift_id": shift_id, "village": village["name"], "date": d.isoformat(),
                          "manager": manager, "visits": len(visits),
                          "visit_share_percent": timeline["stats"]["visit_share"]})

    stats["speech_hours"] = round(stats["speech_hours"], 2)
    stats["speech_share_percent"] = round(stats["speech_hours"] / stats["recorded_hours"] * 100, 2)

    (ROOT / "data" / "index.json").write_text(
        json.dumps({"shifts": index, "stats": stats}, ensure_ascii=False, indent=2), encoding="utf-8")

    print("смен:", stats["days"], "визитов:", stats["visits"], "реплик:", stats["turns"])
    print("по типам:", json.dumps(stats["by_type"], ensure_ascii=False))
    print("по итогам:", json.dumps(stats["by_outcome"], ensure_ascii=False))
    print("по менеджерам:", json.dumps(stats["by_manager"], ensure_ascii=False))
    print("стили на болтовне:", json.dumps(stats["smalltalk_styles"], ensure_ascii=False))
    print("визитов с третьим голосом:", stats["with_companion"])
    print("записи {h} ч, из них разговоров {s} ч ({p}%)".format(
        h=stats["recorded_hours"], s=stats["speech_hours"], p=stats["speech_share_percent"]))


if __name__ == "__main__":
    main()
