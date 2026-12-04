export const STEPS={greeting:'Приветствие',identify:'Знакомство',address:'Адрес подключения',account_check:'История абонента',problem:'Уточнение проблемы',needs:'Потребности семьи',offer:'Конкретное предложение',cost_clarity:'Объяснение стоимости',subscription:'Сезонность и абонемент',objection:'Работа с возражением',ticket:'Заявка или обращение',contact:'Контакт для связи',referral_capture:'Рекомендации соседей',wrap_offtopic:'Беседа не по делу',summary:'Следующий шаг'};
export const OUTCOMES={application:'Заявка на подключение',ticket:'Обращение зарегистрировано',resolved_onsite:'Решено на месте',promised_callback:'Обратный звонок',thinking:'Ушёл подумать',rejected:'Не подошли условия',churn_risk:'Риск ухода',no_business:'Без делового запроса',not_a_visit:'Не консультация'};
export const STATUS={done:'Выполнено',partial:'Частично',missed:'Пропущено',not_applicable:'Не применимо',unknown:'Недостаточно данных'};
export const GROUPS={positive:{name:'Положительный итог',color:'#78b84d'},negative:{name:'Без решения',color:'#c9876e'},pending:{name:'Следующий контакт',color:'#d8b36e'},other:{name:'Не по делу',color:'#b9c4ae'},unknown:{name:'Нет анализа',color:'#98adbb'}};
const POS=new Set(['application','ticket','resolved_onsite']);
const NEG=new Set(['thinking','rejected','churn_risk']);
const ASSESSED=new Set(['done','partial','missed']);
const GAP=new Set(['partial','missed']);
export function availableDates(records,site='all'){return [...new Set(records.filter(r=>site==='all'||r.village===site).map(r=>r.date).filter(validDate))].sort();}
export function cleanEvents(events){return (Array.isArray(events)?events:[]).filter(e=>e&&typeof e==='object'&&typeof e.id==='string'&&e.id.length<=180&&typeof e.title==='string'&&e.title.trim()&&e.title.length<=120&&validDate(e.date)&&Object.hasOwn(STEPS,e.step)&&Number.isInteger(e.days)&&e.days>=1&&e.days<=90&&typeof e.manager==='string'&&typeof e.site==='string'&&(e.demo==null||typeof e.demo==='boolean')).map(e=>({...e,demo:e.demo===true}));}
export function mergeRecords(existing,incoming){const rows=new Map(existing.map(r=>[r.visit_id,r]));let added=0,updated=0;for(const r of incoming){const old=rows.get(r.visit_id);if(old){if(!r.analysis&&old.analysis&&JSON.stringify({...r,analysis:null,fingerprint:null})===JSON.stringify({...old,analysis:null,fingerprint:null}))continue;if(old.fingerprint!==r.fingerprint)updated++;}else added++;rows.set(r.visit_id,r);}if(rows.size>3000)throw Error('В наборе может быть не больше 3000 консультаций');return{records:[...rows.values()],added,updated};}
export function timeSeries(records,start,end){if(!validDate(start)||!validDate(end)||start>end)return[];const span=Math.round((Date.parse(end)-Date.parse(start))/86400000)+1,step=Math.max(1,Math.ceil(span/60)),bins=[];for(let i=0;i<span;i+=step){const from=addDays(start,i),to=addDays(start,Math.min(span-1,i+step-1));bins.push({date:from,end:to,...aggregate(records.filter(r=>r.date>=from&&r.date<=to))});}return bins;}
export function csvStats(records){const rows=availableDates(records).map(date=>({date,...aggregate(records.filter(r=>r.date===date))}));const undated=records.filter(r=>!r.date);if(undated.length)rows.push({date:'Без даты',...aggregate(undated)});return '\uFEFFДата;Консультаций;Положительный итог;Без решения;Следующий контакт;Не по делу;Нет анализа\n'+rows.map(r=>[r.date,r.total,...Object.keys(GROUPS).map(k=>r.groups[k])].join(';')).join('\n');}
export const esc=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
export const group=r=>!r.analysis?'unknown':POS.has(r.analysis.outcome.label)?'positive':NEG.has(r.analysis.outcome.label)?'negative':r.analysis.outcome.label==='promised_callback'?'pending':'other';
export const pct=(n,d)=>d?100*n/d:null;
export const fmtPct=v=>v==null?'—':`${Math.round(v)}%`;
export function validDate(s){if(typeof s!=='string'||!/^\d{4}-\d{2}-\d{2}$/.test(s)||s<'1900-01-01'||s>'2199-12-31')return false;const d=new Date(s+'T12:00:00Z');return !isNaN(d)&&d.toISOString().slice(0,10)===s;}
export function addDays(day,n){if(!validDate(day))throw Error('Некорректная дата');const d=new Date(day+'T12:00:00Z');d.setUTCDate(d.getUTCDate()+n);return d.toISOString().slice(0,10);}
export const dateLabel=s=>validDate(s)?new Intl.DateTimeFormat('ru-RU',{day:'numeric',month:'long',year:'numeric',timeZone:'UTC'}).format(new Date(s+'T12:00:00Z')):'Дата не указана';
export const shortDate=s=>validDate(s)?`${s.slice(8,10)}.${s.slice(5,7)}`:'Без даты';
export function periodRange(anchor,period){return [addDays(anchor,period==='day'?0:period==='week'?-6:-29),anchor];}
export function checkedRange(start,end){if(!validDate(start)||!validDate(end))throw Error('Укажите обе даты периода');if(start>end)throw Error('Начало периода должно быть не позже окончания');return[start,end];}
export function monthShift(month,offset){if(!validDate(month))throw Error('Некорректный месяц');const d=new Date(month.slice(0,7)+'-01T12:00:00Z');d.setUTCMonth(d.getUTCMonth()+offset);const value=d.toISOString().slice(0,10);return validDate(value)?value:null;}
export function calendarDays(month){if(!validDate(month))throw Error('Некорректный месяц');const first=month.slice(0,7)+'-01',d=new Date(first+'T12:00:00Z'),offset=(d.getUTCDay()+6)%7,count=new Date(Date.UTC(d.getUTCFullYear(),d.getUTCMonth()+1,0)).getUTCDate();return [...Array(offset).fill(null),...Array.from({length:count},(_,i)=>first.slice(0,8)+String(i+1).padStart(2,'0'))];}
export function filterRecords(records,{site='all',anchor,period='week',start,end,query='',outcome='all',manager='all'}={}){
 const range=period==='custom'?checkedRange(start,end):validDate(anchor)&&!['all','undated'].includes(period)?periodRange(anchor,period):null;const dated=records.some(r=>validDate(r.date));const q=query.trim().toLowerCase();
 return records.filter(r=>(site==='all'||r.village===site)&&(manager==='all'||r.manager===manager)&&(period==='undated'?!r.date:period==='all'||(!dated&&period!=='custom')||r.date&&(!range||r.date>=range[0]&&r.date<=range[1]))&&(outcome==='all'||group(r)===outcome||r.analysis?.outcome.label===outcome)&&(!q||[r.visit_id,r.village,r.manager,...r.turns.map(t=>t.text)].join(' ').toLowerCase().includes(q)));
}
export function aggregate(records,reviews={}){
 const groups=Object.fromEntries(Object.keys(GROUPS).map(k=>[k,0]));let assessed=0,success=0,applications=0;const gaps=new Map();
 for(const r of records){groups[group(r)]++;if(!r.analysis)continue;if(!['not_a_visit','no_business'].includes(r.analysis.outcome.label)){assessed++;if(POS.has(r.analysis.outcome.label))success++;}if(r.analysis.outcome.label==='application')applications++;
  for(const item of r.analysis.checklist){if(GAP.has(item.status)&&reviewFor(r,item.step_id,reviews)!=='dismissed'){let g=gaps.get(item.step_id);if(!g){g={step_id:item.step_id,records:[],count:0,denominator:0};gaps.set(item.step_id,g);}g.records.push(r);g.count++;}}
 }
 for(const g of gaps.values())g.denominator=records.filter(r=>r.analysis?.checklist.some(s=>s.step_id===g.step_id&&ASSESSED.has(s.status))).length;
 const sorted=[...gaps.values()].sort((a,b)=>b.count-a.count||a.step_id.localeCompare(b.step_id));
 return {total:records.length,groups,assessed,success,applications,positiveRate:pct(success,assessed),analysed:records.filter(r=>r.analysis).length,gaps:sorted};
}
export function daily(records,start,end){const out=[];for(let d=start;d<=end;d=addDays(d,1)){const a=aggregate(records.filter(r=>r.date===d));out.push({date:d,...a});if(out.length>90)break;}return out;}
export function completion(r){const a=r.analysis?.checklist.filter(s=>ASSESSED.has(s.status))||[];return a.length?100*a.reduce((s,x)=>s+(x.status==='done'?1:x.status==='partial'?.5:0),0)/a.length:null;}
export function reviewKey(r,step){return `${r.visit_id}|${r.fingerprint}|${step}`;}
export function reviewFor(r,step,reviews){const v=reviews[reviewKey(r,step)];return v==='confirmed'||v==='dismissed'?v:null;}
export function chooseIntent(r){const text=r.turns.filter(t=>t.speaker==='visitor'||t.speaker==='companion').map(t=>t.text.toLowerCase().replace(/ё/g,'е')).join(' ');const lead=text.slice(0,260);
 if(/подключили|не приехал|не прислали|не работает|пропада|тормоз|отключиться|отключаться|звонил.*поддерж/.test(lead))return 'service';
 if(/прошл.*хозя|на меня перевести|переоформ/.test(lead))return 'transfer';
 if(/подключ|провести|провед|тянете|новый дом|мне бы интернет/.test(lead))return 'connection';
 if(/спис|баланс|перерасчет|за зиму|начисл/.test(lead))return 'billing';
 if(/роутер|терминал|оборудован|wi.?fi/.test(lead))return 'equipment';return 'unknown';
}
const TOPICS={Стоимость:/дорог|сколько|стоим|цен[аыуе]|тысяч/,Сезонность:/зим|летом|сезон|выходн|круглый год/,Оборудование:/роутер|терминал|оборудован/,Сроки:/когда|мастер|срок|жду|приехал/,Связь:/не работает|скорост|пропада|тормоз/,Семья:/дет[иья]|внук|видеосвяз|работаю|фильм/};
export function profile(r){const text=r.turns.filter(t=>['visitor','companion'].includes(t.speaker)).map(t=>t.text.toLowerCase().replace(/ё/g,'е')).join(' ');const stop=new Set('здравствуйте добрый день спасибо пожалуйста меня зовут мне нам вам вас есть как что для это вот уже еще интернет хочу надо можно'.split(' '));const terms=new Set((text.match(/[а-яa-z]{3,}/g)||[]).filter(w=>!stop.has(w)).map(w=>w.slice(0,6)));return{intent:chooseIntent(r),topics:Object.entries(TOPICS).filter(([,re])=>re.test(text)).map(([k])=>k),terms,living:/только лет|зимой.*не |в сезон|по выходн/.test(text)?'seasonal':/круглый год|постоянно жив|постоянно тут/.test(text)?'year_round':null};}
export function similarPairs(records,limit=15){const eligible=records.filter(r=>r.analysis&&!['no_business','not_a_visit','promised_callback'].includes(r.analysis.outcome.label));const p=new Map(eligible.map(r=>[r.visit_id,profile(r)]));const out=[];
 for(let i=0;i<eligible.length;i++)for(let j=i+1;j<eligible.length;j++){const a=eligible[i],b=eligible[j],pa=p.get(a.visit_id),pb=p.get(b.visit_id);if(pa.intent==='unknown'||pa.intent!==pb.intent)continue;
  const good=new Set(pa.intent==='connection'?['application']:['ticket','resolved_onsite',...(pa.intent==='transfer'?['application']:[])]);const bad=new Set(pa.intent==='connection'?['thinking','rejected']:['thinking','rejected','churn_risk']);
  const al=a.analysis.outcome.label,bl=b.analysis.outcome.label;if(!((good.has(al)&&bad.has(bl))||(good.has(bl)&&bad.has(al))))continue;
  if(a.coverage&&b.coverage&&a.coverage!==b.coverage||pa.living&&pb.living&&pa.living!==pb.living)continue;
  const shared=pa.topics.filter(x=>pb.topics.includes(x));if(!shared.length)continue;const common=[...pa.terms].filter(x=>pb.terms.has(x)).length;const score=common/Math.max(1,new Set([...pa.terms,...pb.terms]).size);if(score<.09)continue;
  out.push({a,b,shared,score,limitations:[...(!a.coverage||!b.coverage?['Не все условия подключения известны']:[]),...(!pa.living||!pb.living?['Режим проживания указан не в обоих разговорах']:[]),...(a.manager!==b.manager?['Разные менеджеры']:[])]});
 }return out.sort((a,b)=>b.score-a.score||a.a.visit_id.localeCompare(b.a.visit_id)).slice(0,limit);
}
export function coachingReport(records,event,reviews={}){
 if(!validDate(event.date)||!Number.isInteger(event.days)||event.days<1||event.days>90)throw Error('Проверьте дату и длину окна');
 const ranges={before:[addDays(event.date,-event.days),addDays(event.date,-1)],after:[event.date,addDays(event.date,event.days-1)]};const report={ranges,noDate:0,missing:0};
 for(const name of ['before','after'])report[name]={total:0,assessed:0,done:0,partial:0,missed:0,unknown:0,not_applicable:0,confirmed:0,confirmedGaps:0,dismissed:0,records:[]};
 for(const r of records){if(event.manager&&event.manager!=='all'&&r.manager!==event.manager||event.site&&event.site!=='all'&&r.village!==event.site)continue;if(!r.date){report.noDate++;continue;}const name=r.date>=ranges.before[0]&&r.date<=ranges.before[1]?'before':r.date>=ranges.after[0]&&r.date<=ranges.after[1]?'after':null;if(!name)continue;if(!r.analysis){report.missing++;continue;}
  const label=r.analysis.outcome.label;if(label==='not_a_visit'||label==='no_business'&&event.step!=='wrap_offtopic')continue;const cohort=report[name];const item=r.analysis.checklist.find(x=>x.step_id===event.step);const status=item?.status||'unknown';cohort.total++;cohort[status]++;cohort.records.push(r);
  if(ASSESSED.has(status)){cohort.assessed++;const decision=reviewFor(r,event.step,reviews);if(decision==='confirmed'){cohort.confirmed++;if(GAP.has(status))cohort.confirmedGaps++;}else if(decision==='dismissed')cohort.dismissed++;}
 }
 for(const name of ['before','after']){const c=report[name];c.modelRate=pct(c.partial+c.missed,c.assessed);c.confirmedRate=pct(c.confirmedGaps,c.confirmed);c.reviewCoverage=pct(c.confirmed+c.dismissed,c.assessed);}return report;
}
function assert(ok,message){if(!ok)throw Error(message);}
function canonical(v){if(Array.isArray(v))return v.map(canonical);if(v&&typeof v==='object')return Object.fromEntries(Object.keys(v).sort().map(k=>[k,canonical(v[k])]));return v;}
export async function fingerprint(record){const text=JSON.stringify(canonical({visit_id:record.visit_id,village:record.village,manager:record.manager,date:record.date,turns:record.turns,analysis:record.analysis}));const bytes=new TextEncoder().encode(text);return [...new Uint8Array(await globalThis.crypto.subtle.digest('SHA-256',bytes))].map(n=>n.toString(16).padStart(2,'0')).join('');}
function normalizeRecord(visit,analysis,shift={}){
 const id=String(visit.visit_id||'');assert(id&&id.length<=180,'У консультации нет корректного ID');assert(Array.isArray(visit.turns)&&visit.turns.length&&visit.turns.length<=500,'Проверьте реплики консультации '+id);
 const indices=new Set();const turns=visit.turns.map(t=>{assert(Number.isInteger(t.idx)&&t.idx>=0&&!indices.has(t.idx),'Повтор или неверный индекс реплики');indices.add(t.idx);assert(typeof t.text==='string'&&t.text.trim()&&t.text.length<=20000,'Некорректный текст реплики');assert(['manager','visitor','companion','bystander','unknown'].includes(t.speaker),'Неизвестная роль участника');return{idx:t.idx,speaker:t.speaker,text:t.text,t_start:Number.isFinite(t.t_start)?t.t_start:null};});
 const checkEvidence=e=>{assert(Array.isArray(e)&&e.every(i=>Number.isInteger(i)&&indices.has(i)),'Ссылка на отсутствующую реплику');return [...new Set(e)];};let normalized=null;
 if(analysis){assert(analysis.visit_id===id,'Разбор относится к другой консультации');assert(analysis.outcome&&Object.hasOwn(OUTCOMES,analysis.outcome.label),'Неизвестный итог');const outcome={label:analysis.outcome.label,evidence:checkEvidence(analysis.outcome.evidence)};assert(outcome.evidence.length,'У итога нет реплик-оснований');assert(Array.isArray(analysis.checklist),'Нет чек-листа');const steps=new Set();const checklist=analysis.checklist.map(s=>{assert(Object.hasOwn(STEPS,s.step_id)&&!steps.has(s.step_id),'Неизвестный или повторяющийся навык');steps.add(s.step_id);assert(Object.hasOwn(STATUS,s.status),'Неизвестный статус навыка');const evidence=checkEvidence(s.evidence||[]);assert(!['done','partial'].includes(s.status)||evidence.length,'Выполненный шаг без реплик');return{step_id:s.step_id,status:s.status,evidence,comment:String(s.comment||'').slice(0,5000)};});
  const reasons=(analysis.refusal_reasons||[]).map(x=>({code:String(x.code),evidence:checkEvidence(x.evidence||[])}));const good=(analysis.good_moves||[]).map(x=>({comment:String(x.comment||''),evidence:checkEvidence(x.evidence||[])}));
  let point=null;if(analysis.break_point){checkEvidence([analysis.break_point.turn_idx]);point={turn_idx:analysis.break_point.turn_idx,why:String(analysis.break_point.why||'')};}const facts=(analysis.facts||[]).map(f=>{checkEvidence([f.turn_idx]);assert(['correct','wrong','uncertain'].includes(f.status),'Неизвестный статус проверки факта');return{claim:String(f.claim||''),turn_idx:f.turn_idx,status:f.status,expected:f.expected==null?null:String(f.expected),catalog_ref:f.catalog_ref==null?null:String(f.catalog_ref)};});normalized={visit_id:id,outcome,checklist,refusal_reasons:reasons,good_moves:good,facts,break_point:point,insufficient:(analysis.insufficient||[]).map(String)};
 }
 const day=shift.date||visit.date||null;assert(!day||validDate(day),'Некорректная дата смены');return{visit_id:id,shift_id:String(shift.shift_id||visit.shift_id||id),village:String(shift.village||visit.village||'СНТ не указано'),manager:String(visit.manager||shift.manager||'Менеджер не указан'),coverage:shift.coverage||visit.coverage||null,date:day,started_at:visit.started_at||null,turns,analysis:normalized};
}
export async function normalizePayload(payload){const rows=[];let sourceName='Загруженный разбор';
 if(payload?.buckets_meta&&payload?.periods&&Array.isArray(payload.visits))throw Error('Это сокращённый экспорт read-only панели: в нём нет полного чек-листа. Загрузите JSON из out/ (shift + analyses) или файл web/scripts/export_project.py.');
 function addShift(shift,analyses=[]){assert(shift&&Array.isArray(shift.visits),'Нет списка консультаций');const byId=new Map();for(const a of analyses){assert(!byId.has(a.visit_id),'Повторяющиеся разборы');byId.set(a.visit_id,a);}const ids=new Set(shift.visits.map(v=>v.visit_id));for(const id of byId.keys())assert(ids.has(id),'Разбор без исходного разговора');for(const visit of shift.visits)rows.push(normalizeRecord(visit,byId.get(visit.visit_id),shift));}
 if(payload?.schemaVersion===1&&Array.isArray(payload.records)){sourceName=String(payload.title||sourceName);for(const r of payload.records)rows.push(normalizeRecord(r,r.analysis,r));}
 else if(Array.isArray(payload)){for(const s of payload){if(s?.turns)rows.push(normalizeRecord(s,s.analysis,s));else if(s?.visit)rows.push(normalizeRecord(s.visit,s.analysis,s.shift||{}));else addShift(s?.shift||s,s?.analyses||[]);}}
 else if(payload?.visit)rows.push(normalizeRecord(payload.visit,payload.analysis,payload.shift||{}));
 else if(payload?.shift)addShift(payload.shift,payload.analyses||[]);
 else if(payload?.visits)addShift(payload,payload.analyses||[]);
 else if(payload?.shifts){for(const s of payload.shifts)addShift(s.shift||s,s.analyses||[]);}
 else if(payload?.turns)rows.push(normalizeRecord(payload,null,{}));else throw Error('Не найден поддерживаемый формат разборов');
 assert(rows.length&&rows.length<=3000,'Допустимо от 1 до 3000 консультаций');assert(new Set(rows.map(r=>r.visit_id)).size===rows.length,'Повторяются ID консультаций');
 await Promise.all(rows.map(async r=>{r.fingerprint=await fingerprint(r);}));return{records:rows,title:sourceName};
}
