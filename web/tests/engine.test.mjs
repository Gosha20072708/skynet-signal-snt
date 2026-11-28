import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import {normalizePayload,filterRecords,aggregate,periodRange,validDate,coachingReport,reviewKey,similarPairs,fingerprint,esc} from '../dist/engine.js';
const raw=JSON.parse(fs.readFileSync(new URL('../dist/demo.json',import.meta.url)));
const clone=v=>structuredClone(v);
const demo=await normalizePayload(raw);
test('demo is explicit and has 180 valid cases; inputs have no inferred labels',async()=>{
 assert.equal(raw.provenance,'illustrative'); assert.equal(demo.records.length,180);
 const source=clone(raw.records.slice(0,2));source.forEach(r=>r.analysis=null);
 const project=await normalizePayload({schemaVersion:1,records:source});
 assert.equal(project.records.length,2); assert.ok(project.records.every(r=>r.analysis===null));
 assert.equal(aggregate(project.records).groups.unknown,2); assert.equal(aggregate(project.records).positiveRate,null);
});
test('periods use inclusive calendar days across month/year/leap boundaries',()=>{
 assert.deepEqual(periodRange('2026-01-03','week'),['2025-12-28','2026-01-03']);
 assert.deepEqual(periodRange('2024-03-01','month'),['2024-02-01','2024-03-01']);
 assert.equal(validDate('2026-02-30'),false); assert.equal(validDate('2024-02-29'),true);
 assert.equal(filterRecords(demo.records,{anchor:'2026-06-30',period:'week'}).length,42);
 assert.equal(filterRecords(demo.records,{anchor:'2026-06-30',period:'day',site:'СНТ Кукуево'}).length,2);
});
test('success denominator separates no-business and pending from sales claims',()=>{
 const a=aggregate(demo.records); assert.equal(a.total,180); assert.equal(a.assessed,157);
 assert.deepEqual(a.groups,{positive:69,negative:66,pending:22,other:23,unknown:0});
 assert.equal(a.positiveRate,100*69/157); assert.ok(a.applications<a.success);
});
test('rejects evidence outside transcript, mismatching ID, duplicate visits and duplicate steps',async()=>{
 for(const mutate of [p=>p.records[0].analysis.outcome.evidence=[999],p=>p.records[0].analysis.visit_id='wrong',p=>p.records.push(clone(p.records[0])),p=>p.records[0].analysis.checklist.push(clone(p.records[0].analysis.checklist[0]))]){
  const p=clone(raw); mutate(p); await assert.rejects(normalizePayload(p));
 }
});
test('imports current pipeline wrapper and exports without losing versioned reviews',async()=>{
 const r=raw.records[0]; const {records}=await normalizePayload({shift:{shift_id:r.shift_id,village:r.village,date:r.date,coverage:r.coverage,visits:[r]},analyses:[r.analysis]});
 assert.equal(records[0].analysis.outcome.label,r.analysis.outcome.label);
 const repeated=await normalizePayload({schemaVersion:1,records:demo.records});
 assert.equal(repeated.records[0].fingerprint,demo.records[0].fingerprint);
 const changed=clone(demo.records[0]);changed.turns[0].text+=' Изменение';
 assert.notEqual(await fingerprint(changed),demo.records[0].fingerprint);
});
test('review dismissal removes the gap, does not invent a completed skill',()=>{
 const r=demo.records.find(r=>r.analysis.checklist.some(s=>s.status==='missed'));const step=r.analysis.checklist.find(s=>s.status==='missed').step_id;
 assert.equal(aggregate([r]).gaps.find(g=>g.step_id===step).count,1);
 assert.ok(!aggregate([r],{[reviewKey(r,step)]:'dismissed'}).gaps.some(g=>g.step_id===step));
 const event={date:r.date,days:1,step,manager:'all',site:'all'};
 const c=coachingReport([r],event,{[reviewKey(r,step)]:'dismissed'}).after;
 assert.equal(c.done,0);assert.equal(c.dismissed,1);assert.equal(c.confirmedRate,null);
});
test('coaching uses disjoint equal windows and confirmed done+gaps denominator',()=>{
 const base=demo.records.find(r=>r.analysis.checklist.some(s=>s.status==='done'));
 const step=base.analysis.checklist.find(s=>s.status==='done').step_id;
 const mk=(id,date,status)=>{const r=clone(base);r.visit_id=id;r.date=date;r.analysis.checklist=[{step_id:step,status,evidence:[],comment:''}];return r;};
 const rows=[mk('before','2026-06-22','missed'),mk('after-done','2026-06-23','done'),mk('after-missed','2026-06-29','missed'),mk('outside','2026-06-30','missed'),mk('unknown','2026-06-24','unknown'),mk('na','2026-06-24','not_applicable')];
 const reviews=Object.fromEntries(rows.map(r=>[reviewKey(r,step),'confirmed']));
 const r=coachingReport(rows,{date:'2026-06-23',days:7,step,manager:'all',site:'all'},reviews);
 assert.equal(r.before.assessed,1);assert.equal(r.after.assessed,2);assert.equal(r.after.unknown,1);assert.equal(r.after.not_applicable,1);
 assert.equal(r.after.modelRate,50);assert.equal(r.after.confirmedRate,50);
 assert.deepEqual(r.ranges.before,['2026-06-16','2026-06-22']);
});
test('pairing rejects incompatible conditions and retains contrasting outcomes',()=>{
 const pairs=similarPairs(demo.records);assert.ok(pairs.length>0);
 for(const p of pairs){assert.notEqual(p.a.analysis.outcome.label,p.b.analysis.outcome.label);assert.ok(p.shared.length);assert.equal(p.a.coverage,p.b.coverage);}
 const p=clone(pairs[0]);p.b.coverage='incompatible';assert.equal(similarPairs([p.a,p.b]).length,0);
});
test('source strings are escaped as text',()=>assert.equal(esc('<img src=x onerror="x">'), '&lt;img src=x onerror=&quot;x&quot;&gt;'));
test('catalog fact checks retain evidence and reject invented turn references',async()=>{
 const p=clone(raw);p.records=[p.records[0]];p.records[0].analysis.facts=[{claim:'Цена',turn_idx:2,status:'uncertain',expected:'Уточнить адрес',catalog_ref:'catalog.connection'}];
 const d=await normalizePayload(p);assert.equal(d.records[0].analysis.facts[0].expected,'Уточнить адрес');
 p.records[0].analysis.facts[0].turn_idx=9999;await assert.rejects(normalizePayload(p));
});
