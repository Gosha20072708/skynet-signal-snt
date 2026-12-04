import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import {webcrypto} from 'node:crypto';
import vm from 'node:vm';
import {JSDOM} from 'jsdom';
import * as engine from '../dist/engine.js';
const html=fs.readFileSync(new URL('../dist/index.html',import.meta.url),'utf8');
const source=fs.readFileSync(new URL('../dist/app.js',import.meta.url),'utf8').replace(/^import[^\n]+\n/,'');
const assets={demo:JSON.parse(fs.readFileSync(new URL('../dist/demo.json',import.meta.url)))};
const tick=()=>new Promise(r=>setTimeout(r,15));
async function until(predicate){for(let i=0;i<100&&!predicate();i++)await tick();assert.ok(predicate(),'UI reached expected state');}
async function setup(){
 const dom=new JSDOM(html,{url:'http://localhost/#overview',runScripts:'outside-only'});const w=dom.window;
 for(const [key,value]of Object.entries(engine))w[key]=value;
 Object.defineProperty(w,'crypto',{value:webcrypto});w.TextEncoder=TextEncoder;w.structuredClone=structuredClone;
 w.fetch=async url=>({ok:true,json:async()=>structuredClone(assets.demo)});
 w.scrollTo=()=>{};w.HTMLElement.prototype.scrollIntoView=()=>{};w.HTMLDialogElement.prototype.showModal=function(){this.open=true;};w.HTMLDialogElement.prototype.close=function(){this.open=false;};
 vm.runInContext(source,dom.getInternalVMContext());for(let i=0;i<100&&w.document.querySelector('.loading');i++)await tick();
 assert.ok(w.document.querySelector('.kpis'),'dashboard booted');return{dom,w,d:w.document};
}
test('UI opens a specific visit from overview and review survives navigation',async()=>{
 const{dom,w,d}=await setup();try{
 d.querySelector('[data-action="open-visit"]').click();await until(()=>d.querySelector('[data-action="back-dialogues"]'));
 assert.match(d.querySelector('#app').textContent,/Исходный разговор/);
 const confirm=d.querySelector('[data-action="review"][data-decision="confirmed"]');assert.ok(confirm);confirm.click();
 assert.match(d.querySelector('#app').textContent,/Оценка подтверждена/);
 d.querySelector('[data-action="back-dialogues"]').click();assert.ok(d.querySelector('table'));
 d.querySelector('a[href="#coaching"]').click();await until(()=>d.querySelector('#page-crumb').textContent==='После инструктажа');assert.match(d.querySelector('#app').textContent,/До|ДО/);
 assert.equal(Object.values(JSON.parse(w.localStorage.getItem('skynet-signal-v1-workspace')).reviews)[0],'confirmed');
 }finally{dom.window.close();}
});
test('UI changes date period and source; raw inputs never show an invented outcome',async()=>{
 const{dom,w,d}=await setup();try{
 d.querySelector('[data-action="period"][data-value="day"]').click();assert.equal(d.querySelector('.kpi-value').textContent,'6');
 d.querySelector('a[href="#compare"]').click();await until(()=>d.querySelector('#page-crumb').textContent==='Сравнение разговоров');assert.ok(d.querySelector('.empty'));
 const r=structuredClone(assets.demo.records[0]);r.analysis=null;
 const file={name:'input.json',size:100,text:async()=>JSON.stringify({schemaVersion:1,records:[r]})};
 Object.defineProperty(d.querySelector('#file-input'),'files',{value:[file],configurable:true});
 d.querySelector('#file-input').dispatchEvent(new w.Event('change'));await until(()=>d.querySelector('.kpi-value')?.textContent==='1');
 assert.match(d.querySelector('#app').textContent,/готовый разбор/);assert.equal(d.querySelectorAll('.status.positive').length,0);
 d.querySelector('a[href="#coaching"]').click();await until(()=>d.querySelector('#page-crumb').textContent==='После инструктажа');assert.match(d.querySelector('#app').textContent,/Первый шаг/);
 }finally{dom.window.close();}
});
test('JSON import rejects bogus references and accepts pipeline JSON',async()=>{
 const{dom,w,d}=await setup();try{
 const r=structuredClone(assets.demo.records[0]);
 const importFile=async payload=>{Object.defineProperty(d.querySelector('#file-input'),'files',{value:[{name:'shift.json',size:100,text:async()=>JSON.stringify(payload)}],configurable:true});d.querySelector('#file-input').dispatchEvent(new w.Event('change'));await tick();await tick();};
 const payload={shift:{shift_id:r.shift_id,date:r.date,village:r.village,visits:[r]},analyses:[r.analysis]};
 const bad=structuredClone(payload);bad.analyses[0].outcome.evidence=[9999];await importFile(bad);assert.match(d.querySelector('#toast').textContent,/не загружен/);
 await importFile(payload);assert.equal(d.querySelector('.kpi-value').textContent,'1');assert.match(w.localStorage.getItem('skynet-signal-v1-workspace'),/shift.json/);
 }finally{dom.window.close();}
});
