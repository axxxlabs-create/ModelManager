/* Optional DOM behavior regression for the real Model Manager UI scripts.
 *
 * Install jsdom separately from application dependencies, then run:
 * NODE_PATH=/absolute/path/to/test-tools/node_modules node tests_v1/dom_duckduckgo.cjs
 *
 * All fetch responses are controlled fixtures. Dialog open/close and scrolling
 * use explicit shims because jsdom supplies no browser layout or rendering.
 * These checks do not verify visual layout, native browser behavior, screenshots,
 * real provider connectivity or the backend. Use browser_duckduckgo.py for the
 * integrated Chromium workflow in an environment that permits browser execution.
 */
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const {JSDOM, VirtualConsole} = require('jsdom');
const src = path.resolve(__dirname, '../modelmanager/static') + path.sep;
const clone = x => JSON.parse(JSON.stringify(x));
const model={id:1,owner_id:1,name:'Autumn Studio',status:'draft',visibility:'private',consent_status:'unconfirmed',links:[],tags:[],categories:[],reference_ids:[],can_edit:true};
let config={keywords:['portrait','photos'],limit:25,safesearch:'moderate'}, active=null, records=[], failSave=false, releaseQueue;
const calls=[], errors=[];
const vc = new VirtualConsole();vc.on('jsdomError', e=>errors.push(e.message));
const dom = new JSDOM(fs.readFileSync(src+'index.html','utf8'),{url:'http://local.example/#/models/1',runScripts:'outside-only',pretendToBeVisual:true,virtualConsole:vc});
const w=dom.window, d=w.document, q=s=>d.querySelector(s);
w.scrollTo=()=>{};w.HTMLElement.prototype.scrollIntoView=()=>{};
w.HTMLDialogElement.prototype.showModal=function(){this.open=true;};
w.HTMLDialogElement.prototype.close=function(){this.open=false;queueMicrotask(()=>this.dispatchEvent(new w.Event('close')));};
const queryList=()=> (config.keywords.length ? config.keywords : ['']).map(k=>'"'+model.name.replaceAll('"',' ').trim().replace(/\s+/g,' ')+'"'+(k?' '+k:''));
const settings=()=>({settings:clone(config),model_id:1,model_name:model.name,queries:queryList(),active_job:clone(active)});
w.fetch=async (url,opt={})=>{
 const method=opt.method||'GET', p=new URL(url,w.location.href).pathname.replace('/api/v1',''),body=opt.body?JSON.parse(opt.body):null;
 calls.push({p,method,body});
 let data={},status=200;
 if(p==='/session') data={user:{id:1,username:'admin',role:'administrator',display_name:'Admin'},csrf:'test-csrf',version:'1.11.0'};
 else if(p==='/settings') data={theme:'violet'};
 else if(p==='/models/1') { if(method==='PATCH')Object.assign(model,body);data=clone(model);}
 else if(p==='/models/1/duckduckgo') {
  if(method==='PUT') {if(failSave){status=503;data={error:'Temporary save failure'};failSave=false;} else config=clone(body);}
  if(status===200)data=settings();
 } else if(p==='/models/1/duckduckgo/scrape') {
  await new Promise(r=>{releaseQueue=r;});
  config={keywords:body.keywords,limit:body.limit,safesearch:body.safesearch};
  active={id:8,kind:'duckduckgo_images',status:'queued',model_id:1,model_name:model.name,queries:queryList(),result:{},can_import:true,progress:0};
  records=[active];data={job:active};status=202;
 } else if(p==='/jobs')data={items:clone(records),total:records.length};
 else if(['/media','/albums','/models/1/evidence','/comments'].includes(p))data={items:[],total:0};
 else if(p==='/models/lookup')data={fields:{},warnings:[]};
 else throw new Error('Unexpected request '+method+' '+p);
 return {ok:status<400,status,headers:{get:()=>null},json:async()=>clone(data)};
};
for(const name of ['profile-lookup.js','shared-pages.js','eporner.js','app.js'])w.eval(fs.readFileSync(src+name,'utf8'));
const wait=async pred=>{for(let i=0;i<100;i++){if(pred())return;await new Promise(r=>setTimeout(r,10));}throw new Error('Timed out: '+pred.toString()+'\n'+d.body.textContent.slice(-1600));};
const fill=(selector,value)=>{const node=q(selector);assert(node,selector);node.value=value;node.dispatchEvent(new w.Event('input',{bubbles:true}));node.dispatchEvent(new w.Event('change',{bubbles:true}));};
const click=selector=>{const el=q(selector);assert(el,selector);assert(!el.disabled,selector+' disabled');el.click();};
const close=async()=>{click('#dialog [aria-label="Close dialog"]');await wait(()=>!q('#dialog').open);};
const open=async()=>{click('.profile-actions [data-action="duckduckgo-images"]');await wait(()=>q('#dialog').open&&q('#ddg-form'));};
(async()=>{
 try{
  await wait(()=>q('.profile-actions [data-action="duckduckgo-images"]'));
  await open();assert(q('#ddg-start').disabled);assert.equal(q('#ddg-form [name=keywords]').value,'portrait\nphotos');
  fill('#ddg-form [name=keywords]','');assert.equal(q('#ddg-queries').textContent,'"Autumn Studio"');
  fill('#ddg-form [name=keywords]','editorial\nportrait');fill('#ddg-form [name=limit]','2');fill('#ddg-form [name=safesearch]','strict');
  click('#ddg-save');await wait(()=>q('#ddg-status').textContent.includes('settings saved'));
  assert.deepEqual(config,{keywords:['editorial','portrait'],limit:2,safesearch:'strict'});
  assert(calls.every(c=>c.p!=='/models/1/duckduckgo/scrape'));
  await close();await open();assert.equal(q('#ddg-form [name=keywords]').value,'editorial\nportrait');assert.equal(q('#ddg-form [name=limit]').value,'2');
  console.log('PASS DOM profile action, name-only and name+keyword previews, offline settings save and persistence');
  failSave=true;click('#ddg-save');await wait(()=>q('#ddg-form .form-error').textContent==='Temporary save failure');assert(!q('#ddg-save').disabled);
  fill('#ddg-form [name=keywords]',Array.from({length:9},(_,i)=>'phrase '+i).join('\n'));assert(!q('#ddg-form [name=keywords]').checkValidity());
  fill('#ddg-form [name=keywords]','editorial\nportrait');
  await close();click('[data-action=edit-model]');await wait(()=>q('#dialog-form'));
  assert(!q('#dialog-form [data-action=duckduckgo-images]').disabled);
  fill('#dialog-form [name=name]','Autumn "New"');assert(q('#dialog-form [data-action=duckduckgo-images]').disabled);
  q('#dialog-form').dispatchEvent(new w.Event('submit',{bubbles:true,cancelable:true}));
  await wait(()=>!q('#dialog').open&&q('#main h1')?.textContent==='Autumn "New"');
  click('[data-action=edit-model]');await wait(()=>q('#dialog').open&&q('#dialog-form'));
  click('#dialog-form [data-action=duckduckgo-images]');await wait(()=>q('#dialog').open&&q('#ddg-form'));
  assert.equal(q('#ddg-queries li').textContent,'"Autumn New" editorial');
  console.log('PASS DOM save error recovery, keyword validation and editor save-first protection with renamed model');
  click('#ddg-form [name=rights_confirmed]');assert(!q('#ddg-start').disabled);
  fill('#ddg-form [name=keywords]','editorial\nportrait\n');assert(!q('#ddg-form [name=rights_confirmed]').checked);assert(q('#ddg-start').disabled);
  click('#ddg-form [name=rights_confirmed]');
  q('#ddg-form').dispatchEvent(new w.Event('submit',{bubbles:true,cancelable:true}));
  await wait(()=>releaseQueue);assert(q('#ddg-start').disabled&&q('#ddg-save').disabled);
  q('#ddg-form').dispatchEvent(new w.Event('submit',{bubbles:true,cancelable:true}));
  assert.equal(calls.filter(c=>c.p.endsWith('/scrape')).length,1);releaseQueue();
  await wait(()=>q('.ddg-job'));assert(q('.ddg-job').textContent.includes('Autumn "New"'));assert.equal(w.location.hash,'#/jobs');
  w.location.hash='#/models/1';await wait(()=>q('.profile-actions [data-action=duckduckgo-images]'));
  await open();assert(q('#ddg-active').textContent.includes('already queued'));click('#ddg-form [name=rights_confirmed]');assert(q('#ddg-start').disabled);
  console.log('PASS DOM permission reset, loading state, duplicate-submit guard, queue navigation, job details and active-job guard');
  assert.deepEqual(errors,[]);console.log('PASS No unhandled DOM runtime errors (no browser rendering/layout claim)');
 }finally{dom.window.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
