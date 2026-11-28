"""Generate only the authored illustrative cases; never include project inputs."""
import json
from datetime import date,timedelta
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
STEPS=['greeting','identify','address','account_check','problem','needs','offer','cost_clarity','subscription','objection','ticket','contact','referral_capture','wrap_offtopic','summary']

def scenario(kind,fee):
    if kind==0:
        turns=[('manager','Здравствуйте! SkyNet. Расскажите, для чего нужен интернет?'),('visitor','Хотим подключить интернет на дачу. Двое детей, фильмы и работа по видеосвязи. Бываем только летом.'),('manager','Уточню адрес и совместимость вашего роутера. Первый платёж разделю на три части.'),('visitor','Роутер уже есть. А сколько стоит подключение и тариф?'),('manager',f'Подключение — {fee} рублей при оплате от 90 дней. Абонемент «Кантри» на 90 дней — 4800 рублей. Терминал — от 100 рублей в месяц. Роутер покупать будем только после проверки совместимости.'),('visitor','Теперь понятно, что входит в сумму.'),('manager','Оформим заявку? По дате монтажа с вами свяжутся. Условия оплаты после окончания абонемента уточню отдельно.'),('visitor','Да, давайте оформим заявку. Контакт укажу в заявке.')]
        return turns,'application',{'greeting':('done',[0]),'needs':('done',[1]),'offer':('done',[4]),'cost_clarity':('done',[4]),'subscription':('done',[4,6]),'objection':('done',[3,4]),'ticket':('partial',[6,7]),'contact':('partial',[7]),'summary':('partial',[6])},[],[4]
    if kind==1:
        turns=[('manager','Здравствуйте, SkyNet. Чем помочь?'),('visitor','Хочу провести интернет на дачу. Только летом, работать по видеосвязи. Сколько стоит вместе с роутером?'),('manager','Всё вместе около восьми тысяч сразу, дальше по тарифу.'),('visitor','Дорого. Из чего складываются восемь тысяч?'),('manager','Точную разбивку сейчас не скажу. Вам решать.'),('visitor','Тогда я подумаю. Пока заявку не оформляем.')]
        return turns,'thinking',{'greeting':('done',[0]),'needs':('partial',[1]),'offer':('partial',[2]),'cost_clarity':('missed',[2,4]),'subscription':('missed',[]),'objection':('missed',[3,4]),'contact':('missed',[]),'summary':('missed',[])},[('price_total',[3,5])],[]
    if kind==2:
        turns=[('manager','Здравствуйте! Какой вопрос по подключению?'),('visitor','Хотим подключить дачу. Бываем только летом, зимой дом пустой. Как тогда платить?'),('manager','Есть абонемент на 90 дней. Условия перерыва оплаты вне абонемента я отдельно уточню, обещать бесплатную зиму без проверки не буду.'),('visitor','Хорошо. Роутер есть, мне важно понять именно платежи зимой.'),('manager','Запишу ваш контакт и перезвоню в пятницу после уточнения условий. Договорились?'),('visitor','Да, контакт оставляю. Жду звонка в пятницу.')]
        return turns,'promised_callback',{'greeting':('done',[0]),'needs':('partial',[1]),'offer':('partial',[2]),'subscription':('partial',[2]),'cost_clarity':('unknown',[]),'contact':('partial',[4,5]),'summary':('done',[4,5])},[],[2]
    if kind==3:
        turns=[('manager','Здравствуйте, расскажите о проблеме.'),('visitor','Интернет уже подключили, вечером пропадает связь на всех устройствах.'),('manager','Когда началось? Проверяли подключение кабелем? Открою историю обращений.'),('visitor','Три дня назад. По кабелю тоже пропадает.'),('manager','Обращение зарегистрировано, номер 2041. Передам мастеру: обрывы на всех устройствах, включая кабель. В течение двух рабочих дней свяжемся для согласования визита.'),('visitor','Хорошо, жду согласования.'),('manager','Подтвердите контакт для обратной связи. Итак, проверка линии, обращение 2041, согласуем визит.'),('visitor','Контакт подтверждаю. Всё верно.')]
        return turns,'ticket',{'greeting':('done',[0]),'account_check':('partial',[2]),'problem':('done',[2,3]),'offer':('done',[4]),'ticket':('done',[4]),'contact':('done',[6,7]),'summary':('done',[6,7])},[],[2,4]
    if kind==4:
        turns=[('manager','Добрый день. Что случилось?'),('visitor','Интернет уже подключили, но вечерами не работает. Я дважды просил мастера.'),('manager','Наверное, у вас старый роутер. Купите новый.'),('visitor','Пробовали по кабелю, проблема остаётся. Вы хотя бы обращение зарегистрируйте.'),('manager','Потом посмотрим. Номер обращения сейчас не скажу.'),('visitor','Так вопрос и не решили. Буду отключаться.')]
        return turns,'churn_risk',{'greeting':('done',[0]),'account_check':('missed',[]),'problem':('missed',[2]),'offer':('partial',[2]),'ticket':('missed',[4]),'contact':('missed',[]),'summary':('missed',[])},[('trust',[3,5])],[]
    if kind==5:
        turns=[('manager','Здравствуйте! Чем могу помочь?'),('visitor','Хочу провести интернет. Мы круглый год живём, нужен стабильный видеозвонок. Почему такая цена за подключение?'),('manager',f'Подключение по вашему адресу — {fee} рублей при оплате от 90 дней. Ежемесячная плата и оборудование считаются отдельно.'),('visitor','Сейчас такой первый платёж мне не подходит. Решил пока остаться на мобильном интернете.'),('manager','Понял. Если захотите вернуться к вопросу, подготовлю расчёт по вашему адресу.'),('visitor','Спасибо, сейчас отказываюсь.')]
        return turns,'rejected',{'greeting':('done',[0]),'needs':('done',[1]),'cost_clarity':('partial',[2]),'objection':('partial',[2,3]),'summary':('partial',[4])},[('price',[3,5]),('competitor',[3])],[]
    if kind==6:
        turns=[('manager','Здравствуйте! SkyNet, слушаю вас.'),('visitor','Я просто зашёл поздороваться. В этом году клубника хорошая.'),('manager','Спасибо, что заглянули. Если будет вопрос по интернету — мы сегодня здесь до вечера.'),('visitor','Хорошо, доброго дня!')]
        return turns,'no_business',{'greeting':('done',[0]),'wrap_offtopic':('done',[2])},[],[2]
    turns=[('manager','Здравствуйте! Какой вопрос по оборудованию?'),('visitor','Наш интернет работает по кабелю, но к роутеру по Wi-Fi подключиться не получается.'),('manager','На других устройствах сеть видна? Давайте проверим имя сети и пароль на вашем устройстве.'),('visitor','Подключилось. Теперь сайт открывается.'),('manager','Итак, доступ восстановили. Если повторится — обратитесь с тем же описанием.'),('visitor','Спасибо, вопрос решён.')]
    return turns,'resolved_onsite',{'greeting':('done',[0]),'problem':('done',[2,3]),'offer':('done',[2]),'summary':('done',[4,5])},[],[2]

def build():
    records=[]
    for day in range(30):
        d=(date(2026,6,1)+timedelta(days=day)).isoformat()
        for site_i,(site,code,coverage) in enumerate([('СНТ Кукуево','kukuevo','full'),('СНТ Дуплино','duplino','partial'),('СНТ Бурмалдеевка','burmaldeevka','vyborgsky')]):
            for j in range(2):
                kind=(day*3+site_i*5+j*2)%8
                turns,label,items,reasons,good=scenario(kind,5000 if coverage=='vyborgsky' else 1000)
                vid=f'demo-{code}-{d}-v{j+1:02d}'
                record={'visit_id':vid,'shift_id':f'demo-{code}-{d}','village':site,'coverage':coverage,'date':d,'manager':['Орлов','Зотова','Мамедов'][(day//3+site_i)%3],'started_at':['10:20','14:45'][j],'turns':[{'idx':i,'speaker':s,'text':t} for i,(s,t) in enumerate(turns)]}
                record['analysis']={'visit_id':vid,'outcome':{'label':label,'evidence':[len(turns)-1]},'checklist':[{'step_id':step,'status':items.get(step,('not_applicable',[]))[0],'evidence':items.get(step,('not_applicable',[]))[1],'comment':{'done':'Действие подтверждается репликами.','partial':'Действие выполнено не полностью.','missed':'В учебном разговоре действие не выполнено.','unknown':'Данных для оценки недостаточно.','not_applicable':'Не требуется для этой учебной ситуации.'}[items.get(step,('not_applicable',[]))[0]]} for step in STEPS],'refusal_reasons':[{'code':c,'evidence':e} for c,e in reasons],'good_moves':[{'comment':'Ответ по существу вопроса посетителя.','evidence':good}] if good else [],'break_point':{'turn_idx':3,'why':'Вопрос посетителя остался без объяснения.'} if kind in [1,4] else None,'insufficient':['Стоимость вне абонемента требует уточнения.'] if kind==2 else []}
                records.append(record)
    (ROOT/'dist/demo.json').write_text(json.dumps({'schemaVersion':1,'title':'Учебный сценарий SkyNet Signal','provenance':'illustrative','records':records},ensure_ascii=False,separators=(',',':')),encoding='utf-8')
    print(f'Illustrative cases: {len(records)}. No project transcripts or model outputs included.')

if __name__=='__main__':build()
