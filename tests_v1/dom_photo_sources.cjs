/* Optional DOM regression for the real photo editor scripts.
 * Install jsdom separately, then run:
 * NODE_PATH=/absolute/path/to/test-tools/node_modules node tests_v1/dom_photo_sources.cjs
 *
 * Fetch, dialog opening/closing and scrolling use controlled fixtures/shims.
 * This verifies UI interactions and DOM/CSS structure, not browser rendering,
 * actual layout at any viewport, native dialogs, network access or backend logic.
 */
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const {JSDOM, VirtualConsole} = require('jsdom');
const src = path.resolve(__dirname, '../modelmanager/static') + path.sep;
const clone = value => JSON.parse(JSON.stringify(value));
const media = {
  id:1, owner_id:1, can_edit:true, kind:'image', title:'Studio print', description:'Original description',
  model_id:null, visibility:'private', tags:['studio'], category:'Editorial', biometric_consent:false,
  rights_confirmed:true, file_url:'/api/v1/media/1/file', thumbnail_url:'/api/v1/media/1/thumbnail',
  source_url:'https://publisher.example/articles/studio-print', source_platform:'web',
  width:1200, height:1800, mime:'image/jpeg', size_bytes:2048, created_at:'2026-12-01T12:00:00Z'
};
const sourceInfo = {
  title:'Page <img src=x onerror=alert(1)> title', publisher:'Publisher & Studio',
  description:'Source page description\nwith a second line.', publication_date:'2026-11-05',
  canonical_url:'https://publisher.example/articles/canonical',
  source_url:media.source_url, final_url:'https://publisher.example/articles/print',
  license_url:'https://publisher.example/license', content_type:'text/html',
  fetched_at:'2026-12-13T10:30:00Z', kind:'page', direct_image:false,
  note:'These fields describe the source page; they are not verified facts about the photo.'
};
const initialPayload = () => ({
  query:{...clone(media), model_name:'IDENTITY_FIELD_MUST_NOT_APPEAR'},
  items:[
    {...clone(media), id:2, exact_copy:true, title:'Copy <svg onload=alert(1)>', thumbnail_url:'/api/v1/media/2/thumbnail'},
    {...clone(media), id:3, exact_copy:true, title:'Public copy', thumbnail_url:'https://untrusted.example/track.jpg', source_url:'javascript:alert(1)'}
  ],
  source_info:null, can_refresh:true
});
let payload=initialPayload(), lookupFailure=false, refreshFailure=false, deferLookup=false, releaseLookup=null;
const calls=[], errors=[];
const vc=new VirtualConsole();vc.on('jsdomError', error=>errors.push(error.message));
const dom=new JSDOM(fs.readFileSync(src+'index.html','utf8'), {
  url:'http://local.example/#/media/1', runScripts:'outside-only', pretendToBeVisual:true, virtualConsole:vc
});
const w=dom.window,d=w.document,q=selector=>d.querySelector(selector);
w.scrollTo=()=>{};w.HTMLElement.prototype.scrollIntoView=()=>{};
w.HTMLDialogElement.prototype.showModal=function(){this.open=true;};
w.HTMLDialogElement.prototype.close=function(){this.open=false;queueMicrotask(()=>this.dispatchEvent(new w.Event('close')));};
w.fetch=async (url,options={})=>{
  const p=new URL(url,w.location.href).pathname.replace('/api/v1','');
  const method=options.method||'GET',body=options.body?JSON.parse(options.body):null;
  calls.push({url,p,method,body,headers:options.headers,signal:options.signal});
  let data={},status=200;
  if(p==='/session')data={user:{id:1,username:'admin',role:'administrator'},csrf:'test-csrf',version:'1.12.0'};
  else if(p==='/settings')data={theme:'violet'};
  else if(p==='/models'||p==='/comments')data={items:[],total:0};
  else if(/^\/media\/\d+$/.test(p)){
    const mediaId=Number(p.split('/').pop());
    if(method==='PATCH')Object.assign(media,body);
    data=mediaId===1?clone(media):{...clone(media),id:mediaId,kind:mediaId===4?'video':'link',title:mediaId===4?'Video clip':'Saved link'};
  } else if(p==='/media/1/source-lookup'){
    data=clone(payload);
    if(lookupFailure){status=503;data={error:'Collection temporarily unavailable'};lookupFailure=false;}
    if(deferLookup){deferLookup=false;await new Promise(resolve=>{releaseLookup=resolve;});releaseLookup=null;}
  } else if(p==='/media/1/source-lookup/refresh'){
    if(refreshFailure){status=502;data={error:'Source page did not respond. Try again later.'};refreshFailure=false;}
    else {payload.source_info=clone(sourceInfo);data=clone(payload);}
  } else throw new Error('Unexpected request '+method+' '+p);
  return {ok:status<400,status,headers:{get:()=>null},json:async()=>clone(data)};
};
for(const filename of ['profile-lookup.js','shared-pages.js','eporner.js','app.js'])w.eval(fs.readFileSync(src+filename,'utf8'));
const wait=async predicate=>{
  for(let i=0;i<100;i++){if(predicate())return;await new Promise(resolve=>setTimeout(resolve,10));}
  throw new Error('Timed out: '+predicate.toString()+'\n'+d.body.textContent.slice(-1800));
};
const click=selector=>{const el=q(selector);assert(el,selector);assert(!el.disabled,selector+' disabled');el.click();};
const fill=(name,value)=>{
  const el=q('#dialog-form [name="'+name+'"]');assert(el,name);el.value=value;
  el.dispatchEvent(new w.Event('input',{bubbles:true}));el.dispatchEvent(new w.Event('change',{bubbles:true}));
};
const open=async()=>{click('[data-action="edit-media"]');await wait(()=>q('#dialog').open&&q('#dialog-form'));};
const close=async()=>{click('#dialog [aria-label="Close dialog"]');await wait(()=>!q('#dialog').open);await Promise.resolve();};
const lookupCalls=()=>calls.filter(call=>call.p==='/media/1/source-lookup');
const draftValues=()=>Array.from(new w.FormData(q('#dialog-form')));
const details=(row,label)=>Array.from(row.querySelectorAll('dl>div')).find(el=>el.querySelector('dt').textContent===label)?.querySelector('dd');
(async()=>{
  try {
    await wait(()=>q('[data-action="edit-media"]'));
    await open();
    assert(q('#photo-source-panel'));assert.equal(lookupCalls().length,0);assert(q('#photo-source-refresh').hidden);
    assert.equal(q('#photo-source-status').getAttribute('role'),'status');
    assert.equal(q('#photo-source-status').getAttribute('aria-live'),'polite');
    assert.equal(q('#dialog').querySelectorAll('form').length,1);
    fill('title','Unsaved title');fill('description','Unsaved description\nsecond line');fill('tags','draft, gallery');fill('category','Print');fill('visibility','public');
    const originalForm=q('#dialog-form'),draft=draftValues();
    deferLookup=true;click('#photo-source-find');await wait(()=>releaseLookup);
    assert(q('#photo-source-find').disabled&&q('#photo-source-refresh').disabled);
    assert.equal(q('#photo-source-results').getAttribute('aria-busy'),'true');
    assert(!q('#dialog-form button[type=submit]').disabled);
    q('#photo-source-find').click();assert.equal(lookupCalls().length,1);
    releaseLookup();await wait(()=>q('.photo-source-selected'));
    assert.equal(q('#dialog-form'),originalForm);assert.deepEqual(draftValues(),draft);
    assert.equal(q('#photo-source-status').textContent,'2 exact copies found.');
    assert.equal(q('#photo-source-results').getAttribute('aria-busy'),'false');
    assert(!q('#photo-source-refresh').hidden);assert(!q('#photo-source-find').disabled);
    console.log('PASS Inline lookup, deliberate loading, duplicate-click guard and unchanged unsaved editor fields');

    const rows=Array.from(d.querySelectorAll('.photo-source-row'));assert.equal(rows.length,3);
    for(const row of rows){
      assert(row.children[0].classList.contains('photo-source-preview'));
      assert(row.children[1].classList.contains('photo-source-details'));
      for(const label of ['Saved source URL','Dimensions','File type','File size','Added'])assert(details(row,label),label);
      const link=row.children[0];assert.equal(link.target,'_blank');assert(link.rel.includes('noopener'));assert(link.getAttribute('href').startsWith('/#/media/'));
    }
    assert.equal(rows[1].querySelector('h4').textContent,'Copy <svg onload=alert(1)>');
    assert(!rows[1].querySelector('h4 svg'));assert(!rows[2].querySelector('img'));assert(!details(rows[2],'Saved source URL').querySelector('a'));
    assert(!q('#photo-source-panel').textContent.includes('IDENTITY_FIELD_MUST_NOT_APPEAR'));
    assert.equal(details(rows[0],'File type').textContent,'image/jpeg');assert.equal(details(rows[0],'File size').textContent,'2.0 KB');
    assert(Array.from(d.querySelectorAll('#photo-source-panel img')).every(img=>img.getAttribute('src').startsWith('/api/')));
    const css=fs.readFileSync(src+'app.css','utf8');
    assert(css.includes('.photo-source-row{grid-template-columns:80px minmax(0,1fr)'));
    assert(css.includes('.photo-source-details{min-width:0;overflow-wrap:anywhere}'));
    assert(css.includes('.photo-source-info dd{margin:2px 0 0;min-width:0;white-space:pre-wrap;overflow-wrap:anywhere}'));
    console.log('PASS Thumbnail-first rows, metadata lists, new-tab links, escaped source text and local-only image URLs');

    payload.truncated=true;click('#photo-source-find');await wait(()=>q('.photo-source-limit'));
    assert.equal(q('#photo-source-status').textContent,'Showing the first 2 exact copies.');
    assert(q('.photo-source-copies-heading').textContent.includes('(first 2)'));
    assert(q('.photo-source-limit').textContent.includes('More matching items are in your collection'));
    assert.deepEqual(draftValues(),draft);payload.truncated=false;
    console.log('PASS Limited result sets explicitly state that more exact copies exist');

    refreshFailure=true;click('#photo-source-refresh');await wait(()=>!q('#photo-source-error').hidden);
    assert(q('#photo-source-error').textContent.includes('Source page did not respond'));
    assert.equal(q('#photo-source-error').getAttribute('role'),'alert');assert.equal(q('#dialog-form .form-error').textContent,'');
    assert(q('.photo-source-selected'));assert(!q('#photo-source-refresh').disabled);assert.deepEqual(draftValues(),draft);
    click('#photo-source-refresh');await wait(()=>q('.photo-source-page'));
    assert(q('#photo-source-error').hidden);assert.equal(q('#dialog-form'),originalForm);assert.deepEqual(draftValues(),draft);
    assert(q('#photo-source-status').textContent.startsWith('Source page details loaded.'));
    const page=q('.photo-source-page');assert.equal(details(page,'Page title').textContent,sourceInfo.title);assert(!page.querySelector('img'));
    assert.equal(details(page,'Page published').textContent,'2026-11-05');assert.equal(details(page,'Page license link').querySelector('a').href,sourceInfo.license_url);
    assert.equal(details(page,'Canonical page').querySelector('a').rel,'noopener noreferrer');
    const refreshes=calls.filter(call=>call.p.endsWith('/source-lookup/refresh'));assert.equal(refreshes.length,2);
    for(const call of refreshes){assert.equal(call.method,'POST');assert.deepEqual(call.body,{});assert.equal(call.headers['X-CSRF-Token'],'test-csrf');}
    assert(calls.every(call=>call.url.startsWith('/api/v1/')));
    q('#dialog-form').dispatchEvent(new w.Event('submit',{bubbles:true,cancelable:true}));
    await wait(()=>!q('#dialog').open&&q('#main h1')?.textContent==='Unsaved title');
    const saved=calls.find(call=>call.method==='PATCH');assert(saved);assert.equal(saved.body.title,'Unsaved title');assert.equal(saved.body.description,'Unsaved description\nsecond line');
    assert(!('source_info' in saved.body));
    console.log('PASS Explicit source refresh with CSRF, recoverable errors, page attribution and normal form saving');

    payload={query:{...clone(media),source_url:''},items:[],source_info:null,can_refresh:false,notice:'No source URL is saved for this photo.'};
    await open();click('#photo-source-find');await wait(()=>q('.photo-source-empty'));
    assert(q('#photo-source-refresh').hidden);assert(q('.photo-source-notice').textContent.includes('No source URL'));
    assert.equal(q('#photo-source-status').textContent,'0 exact copies found.');
    assert.equal(d.querySelectorAll('.photo-source-row').length,1);
    await close();await open();lookupFailure=true;click('#photo-source-find');await wait(()=>!q('#photo-source-error').hidden);
    assert(q('#photo-source-error').textContent.includes('Collection temporarily unavailable'));assert(!q('#photo-source-find').disabled);
    click('#photo-source-find');await wait(()=>q('.photo-source-empty'));assert(q('#photo-source-error').hidden);
    console.log('PASS Missing source, empty collection results and collection lookup retry');

    await close();await open();deferLookup=true;click('#photo-source-find');await wait(()=>releaseLookup);
    const pendingCall=lookupCalls().at(-1),releaseStale=releaseLookup;
    await close();assert(pendingCall.signal.aborted);await open();const replacementPanel=q('#photo-source-panel');
    releaseStale();await wait(()=>releaseLookup===null);await new Promise(resolve=>setTimeout(resolve,20));
    assert.equal(q('#photo-source-panel'),replacementPanel);assert.equal(q('#photo-source-results').textContent,'');assert.equal(q('#photo-source-status').textContent,'');
    assert(!q('#photo-source-find').disabled);await close();
    for(const [mediaId,title] of [[4,'Video clip'],[5,'Saved link']]){
      w.location.hash='#/media/'+mediaId;await wait(()=>q('#main h1')?.textContent===title);await open();assert(!q('#photo-source-panel'));await close();
    }
    console.log('PASS Closed-dialog cancellation, stale response isolation and image-only controls');
    assert.deepEqual(errors,[]);
    console.log('PASS No unhandled DOM runtime errors (no browser rendering or real network claim)');
  } finally {dom.window.close();}
})().catch(error=>{console.error(error);process.exitCode=1;});
