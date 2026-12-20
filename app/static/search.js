let kind='all',offset=0,total=0,query='';
const $=id=>document.getElementById(id);
const esc=s=>String(s||'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
function titleOf(x){return x.title||x.filename||(x.media_type==='video'?'Untitled video':'Untitled image')}
function render(x){
 const title=titleOf(x),origin=(x.discovery_method||'').startsWith('upscale:')?'Enhanced output':(x.source==='local'?'Phone storage':(x.source_page||'Web discovery'));
 if(x.media_type==='video')return `<article class="result-card"><video controls playsinline preload="metadata" src="${esc(x.play_url)}"></video><div class="result-meta"><strong>${esc(title)}</strong><small>${esc(origin)}</small><a href="${esc(x.play_page)}">Open dedicated player ↗</a>${x.source==='web'?`<a target="_blank" rel="noopener" href="${esc(x.source_page)}">Source page ↗</a>`:''}</div></article>`;
 return `<article class="result-card" data-image-id="${Number(x.id)}" data-source="${esc(x.source)}"><img loading="lazy" src="${esc(x.preview)}" alt="${esc(x.alt||title)}" data-full="${esc(x.preview)}" data-title="${esc(title)}"><div class="result-meta"><strong>${esc(title)}</strong><small>${esc(origin)}</small><small class="method">${esc(x.discovery_method||'img:src')}</small>${x.source==='web'?`<a target="_blank" rel="noopener" href="${esc(x.source_page)}">Open source page ↗</a>`:'<small>Indexed from phone storage</small>'}${x.source==="web"?`<a target="_blank" rel="noopener" href="${esc(x.url)}">Open image URL ↗</a>`:""}<div class="similar-actions">${x.source==='local'?'<button type="button" class="select-image" data-action="select" aria-pressed="false">Select</button>':''}<button type="button" class="find-similar" data-action="similar">Find similar</button>${x.source==='local'?'<button type="button" data-action="upscale">Upscale 4×</button>':''}</div></div></article>`;
}
async function run(reset=true){
 if(reset){offset=0;if(typeof selectedImageCards!=='undefined'&&selectedImageCards.size){selectedImageCards.clear();document.querySelectorAll('.result-card.selected-image').forEach(card=>{card.classList.remove('selected-image');const b=card.querySelector('[data-action="select"]');if(b){b.textContent='Select';b.setAttribute('aria-pressed','false');}});updateUpscaleButtons();}}
 query=$('query').value.trim();
 const params=new URLSearchParams({q:query,source:$('source').value,kind,discovered:$('discovered').value,sort:$('sort').value,limit:'40',offset:String(offset)});
 $('count').textContent='Searching…';
 try{
  const r=await fetch('/api/media?'+params),d=await r.json();
  if(!r.ok)throw new Error(d.error||'Search failed');
  total=d.total;
  const html=d.results.map(render).join('');
  if(reset)$('results').innerHTML='';
  $('results').insertAdjacentHTML('beforeend',html||(offset===0?'<div class="empty">No matches. Try another search, discovery filter, or crawl a website from the dashboard.</div>':''));
  $('count').textContent=`${d.total} results · ${d.images} images · ${d.videos} videos`;
  offset+=d.results.length;$('more').hidden=offset>=total||!d.results.length;
 }catch(e){$('count').textContent='Search unavailable';if(reset)$('results').innerHTML=`<div class="empty">${esc(e.message)}</div>`;}
}
$('search-form').addEventListener('submit',e=>{e.preventDefault();run();});
$('query').addEventListener('keydown',e=>{if(e.key==='Enter')run();});
['source','discovered','sort'].forEach(id=>$(id).addEventListener('change',()=>run()));
document.querySelectorAll('.tabs button').forEach(b=>b.addEventListener('click',()=>{
 document.querySelectorAll('.tabs button').forEach(x=>x.classList.remove('active'));
 b.classList.add('active');kind=b.dataset.kind;run();
}));
$('more').addEventListener('click',()=>run(false));
const selectedImageCards=new Set();
function updateUpscaleButtons(){const n=selectedImageCards.size;['upscale-selected-2','upscale-selected-4'].forEach(id=>$(id).disabled=!n);if(n)$('upscale-status').textContent=`${n} local image${n===1?'':'s'} selected for batch processing.`;else if($('upscale-status').textContent.includes('selected for batch'))$('upscale-status').textContent='';}
$('results').addEventListener('click',async e=>{
 const action=e.target.closest('button[data-action]');
 if(action){
  const card=action.closest('.result-card');
  if(action.dataset.action==='select'){
   const active=!selectedImageCards.has(card);if(active)selectedImageCards.add(card);else selectedImageCards.delete(card);card.classList.toggle('selected-image',active);action.setAttribute('aria-pressed',String(active));action.textContent=active?'Selected':'Select';updateUpscaleButtons();return;
  }
  if(action.dataset.action==='similar'){await findSimilarForCard(card,action);return;}
  if(action.dataset.action==='upscale'){await queueUpscale([Number(card.dataset.imageId)],4,action);return;}
 }
 const img=e.target.closest('img[data-full]');if(!img)return;
 $('lightbox-img').src=img.dataset.full;$('lightbox-img').alt=img.alt;$('lightbox-caption').textContent=img.dataset.title;
 $('lightbox').showModal();
});
async function findSimilarForCard(card,button){
 const id=Number(card.dataset.imageId),img=card.querySelector('img[data-full]');
 if(!id){$('reverse-status').textContent='This result has no indexed image reference.';return;}
 button.disabled=true;button.textContent='Searching…';$('reverse-status').textContent='Finding visually similar indexed images…';$('reverse-results').hidden=true;
 try{
  const isLocal=card.dataset.source==='local';
  const body=isLocal?{image_id:id}:{url:img.dataset.full};
  const r=await fetch('/api/reverse-search',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)}),d=await r.json();
  if(!r.ok)throw new Error(d.error||'Visual search failed');
  renderReverseResults(d);
 }catch(err){$('reverse-status').textContent=err.message;}
 finally{button.disabled=false;button.textContent='Find similar';}
}
function renderReverseResults(d){
 const cards=d.results.map(x=>{const openUrl=x.source==='local'?x.preview:x.url;return `<article class="reverse-card"><a target="_blank" rel="noopener" href="${esc(openUrl)}"><img loading="lazy" src="${esc(x.preview)}" alt="${esc(x.title||x.filename||'Similar image')}"></a><div class="result-meta"><strong>${esc(x.title||x.filename||'Image match')}</strong><small class="match-chip">${x.similarity}% visual similarity</small><small class="quality-chip">${Number(x.width).toLocaleString()} × ${Number(x.height).toLocaleString()} · ${(x.quality_score/1000000).toFixed(1)} MP</small><small>Hamming distance: ${x.distance}/64</small>${x.source_page?`<a target="_blank" rel="noopener" href="${esc(x.source_page)}">Source page ↗</a>`:''}<a target="_blank" rel="noopener" href="${esc(openUrl)}">Open full image ↗</a></div></article>`}).join('');
 $('reverse-results').innerHTML=`<h3>${d.total} similar match${d.total===1?'':'es'} · Query ${d.query_width} × ${d.query_height}</h3>${cards?`<div class="reverse-grid">${cards}</div>`:'<p class="empty">No close visual matches found. Crawl more source pages or try a clearer crop.</p>'}`;
 $('reverse-results').hidden=false;$('reverse-status').textContent=`Compared ${d.checked} indexed images (${d.cached} cached features). ${d.partial?'This is a partial index scan.':''}`;
 $('reverse-results').scrollIntoView({behavior:'smooth',block:'start'});
}
$('close-lightbox').addEventListener('click',()=>$('lightbox').close());
$('lightbox').addEventListener('click',e=>{if(e.target===$('lightbox'))$('lightbox').close();});
const hybridConsent=$('allow-hybrid');
hybridConsent.checked=false;
fetch('/api/upscale/status').then(r=>r.ok?r.json():null).then(s=>{
 if(s?.backends?.remote_ai?.available)$('allow-hybrid-control').hidden=false;
}).catch(()=>{ /* Local processing still works. */ });
async function queueUpscale(ids,scale,button){
 if(!ids.length)return;
 const status=$('upscale-status'),originalLabel=button?button.textContent:'';if(button){button.disabled=true;button.textContent='Queueing…';}
 status.textContent=`Queueing ${ids.length} image${ids.length===1?'':'s'} for ${scale}× upscaling…`;
 try{
  const endpoint=ids.length===1?'/api/upscale':'/api/upscale/batch';
  const engine=!$('allow-hybrid-control').hidden && hybridConsent.checked?'hybrid':'offline';
  hybridConsent.checked=false;
  const body=ids.length===1?{image_id:ids[0],scale,engine}:{image_ids:ids,scale,engine};
  const r=await fetch(endpoint,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)}),d=await r.json();
  if(!r.ok)throw new Error(d.error||'Could not queue upscaling');
  status.textContent=`Queued ${d.count||1} upscale job${(d.count||1)===1?'':'s'} (${scale}×). Track progress in the dashboard job queue.`;
  if(ids.length>1){selectedImageCards.clear();document.querySelectorAll('.result-card.selected-image').forEach(card=>{card.classList.remove('selected-image');const b=card.querySelector('[data-action="select"]');if(b){b.textContent='Select';b.setAttribute('aria-pressed','false');}});updateUpscaleButtons();}
 }catch(e){status.textContent=e.message;}
 finally{if(button){button.disabled=false;button.textContent=originalLabel;}}
}
$('upscale-selected-2').addEventListener('click',()=>queueUpscale([...selectedImageCards].map(c=>Number(c.dataset.imageId)),2,$('upscale-selected-2')));
$('upscale-selected-4').addEventListener('click',()=>queueUpscale([...selectedImageCards].map(c=>Number(c.dataset.imageId)),4,$('upscale-selected-4')));
async function stats(){try{const d=await fetch('/api/stats').then(r=>r.json());$('index-stats').textContent=`${d.images} images · ${d.videos} videos · ${d.pages} pages`;}catch{}}
const params=new URLSearchParams(location.search);if(params.has('q'))$('query').value=params.get('q');
stats();run();

// Reverse image search: compare an uploaded query against the local ImageSpider index.
const reverseForm=$('reverse-form'), reverseFile=$('reverse-file');
reverseFile.addEventListener('change',()=>{
 const f=reverseFile.files[0];
 $('reverse-file-label').textContent=f?`${f.name} · ${(f.size/1024/1024).toFixed(1)} MB`:'Choose an image or take a photo';
 $('reverse-status').textContent='';$('reverse-results').hidden=true;
});
reverseForm.addEventListener('submit',async e=>{
 e.preventDefault();
 const f=reverseFile.files[0];if(!f)return;
 if(f.size>8*1024*1024){$('reverse-status').textContent='Choose an image smaller than 8 MB.';return;}
 const btn=$('reverse-submit');btn.disabled=true;btn.textContent='Comparing images…';
 $('reverse-status').textContent='Checking indexed images for visual matches. First searches may take longer while image features are cached.';
 $('reverse-results').hidden=true;
 try{
  const fd=new FormData();fd.append('image',f);
  const r=await fetch('/api/reverse-search',{method:'POST',body:fd}),d=await r.json();
  if(!r.ok)throw new Error(d.error||'Visual search failed');
  renderReverseResults(d);
 }catch(err){$('reverse-status').textContent=err.message;}
 finally{btn.disabled=false;btn.textContent='Find similar images';}
});
$('reverse-clear').addEventListener('click',()=>{reverseForm.reset();$('reverse-file-label').textContent='Choose an image or take a photo';$('reverse-status').textContent='';$('reverse-results').hidden=true;});

// Browse phone storage or the existing index and use the chosen image as a visual query.
const browser=$('image-browser');let browserMode='local',browserPath='',browserOffset=0,browserTotal=0,browserQuery='';
function showBrowser(){if(!browser.open)browser.showModal();}
async function browseLocal(path=''){
 browserMode='local';browserPath=path;$('browser-title').textContent='Phone image browser';$('browser-query').hidden=true;$('browser-parent').hidden=true;$('browser-more').hidden=true;$('browser-list').innerHTML='<p class="browser-empty">Loading phone folders…</p>';$('browser-location').textContent=path||'Shared storage / Termux home';showBrowser();
 try{
  const u='/api/local-browser'+(path?'?path='+encodeURIComponent(path):'');const r=await fetch(u),d=await r.json();if(!r.ok)throw new Error(d.error||'Could not browse local storage');browserPath=d.path;$('browser-location').textContent=d.path;
  $('browser-parent').hidden=!d.parent;$('browser-parent').onclick=()=>browseLocal(d.parent);
  const roots=(d.roots||[]).map(x=>`<button type="button" class="browser-folder" data-folder="${esc(x.path)}">▣ ${esc(x.name)}</button>`).join('');
  const folders=d.directories.map(x=>`<button type="button" class="browser-folder" data-folder="${esc(x.path)}">📁 ${esc(x.name)}</button>`).join('');
  const files=d.images.map(x=>`<article class="browser-item"><img loading="lazy" src="${esc(x.preview)}" alt="${esc(x.name)}"><div class="browser-item-meta"><strong>${esc(x.name)}</strong><small>Phone storage image</small><button type="button" data-local-image="${esc(x.path)}">Use this image</button></div></article>`).join('');
  $('browser-list').innerHTML=roots+folders+files||'<p class="browser-empty">No folders or supported images found here.</p>';
 }catch(e){$('browser-list').innerHTML=`<p class="browser-empty">${esc(e.message)}. Grant Termux storage access with <code>termux-setup-storage</code>.</p>`;}
}
async function browseIndexed(reset=true){
 browserMode='indexed';if(reset)browserOffset=0;browserQuery=$('browser-query').value.trim();$('browser-title').textContent='Indexed image browser';$('browser-location').textContent='Images already saved in your ImageSpider database';$('browser-query').hidden=false;$('browser-parent').hidden=true;$('browser-more').hidden=true;$('browser-list').innerHTML='<p class="browser-empty">Loading indexed images…</p>';showBrowser();
 try{
  const u=new URLSearchParams({q:browserQuery,offset:String(browserOffset),limit:'40'});const r=await fetch('/api/indexed-images?'+u),d=await r.json();if(!r.ok)throw new Error(d.error||'Could not load indexed images');browserTotal=d.total;
  const cards=d.results.map(x=>`<article class="browser-item"><img loading="lazy" src="${esc(x.preview)}" alt="${esc(x.title)}"><div class="browser-item-meta"><strong>${esc(x.title)}</strong><small>${x.source==='local'?'Phone storage':'Web discovery'}</small><button type="button" data-indexed-image="${Number(x.id)}">Use this image</button></div></article>`).join('');
  if(reset)$('browser-list').innerHTML='';$('browser-list').insertAdjacentHTML('beforeend',cards||(!browserOffset?'<p class="browser-empty">No indexed images found.</p>':''));browserOffset+=d.results.length;$('browser-more').hidden=browserOffset>=browserTotal||!d.results.length;
 }catch(e){$('browser-list').innerHTML=`<p class="browser-empty">${esc(e.message)}</p>`;}
}
$('browse-local').addEventListener('click',()=>browseLocal());$('browse-indexed').addEventListener('click',()=>browseIndexed());$('close-browser').addEventListener('click',()=>browser.close());
$('browser-more').addEventListener('click',()=>browseIndexed(false));
let browserSearchTimer; $('browser-query').addEventListener('input',()=>{clearTimeout(browserSearchTimer);browserSearchTimer=setTimeout(()=>browseIndexed(true),220);});
$('browser-list').addEventListener('click',async e=>{
 const folder=e.target.closest('[data-folder]');if(folder){browseLocal(folder.dataset.folder);return;}
 const local=e.target.closest('[data-local-image]');if(local){await runReverseQuery({local_path:local.dataset.localImage},local);return;}
 const indexed=e.target.closest('[data-indexed-image]');if(indexed){await runReverseQuery({image_id:Number(indexed.dataset.indexedImage)},indexed);}
});
async function runReverseQuery(body,button){
 if(button){button.disabled=true;button.textContent='Comparing…';}
 $('reverse-status').textContent='Finding visually similar images and prioritizing higher-resolution matches…';$('reverse-results').hidden=true;
 try{const r=await fetch('/api/reverse-search',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)}),d=await r.json();if(!r.ok)throw new Error(d.error||'Visual search failed');browser.close();renderReverseResults(d);}
 catch(e){$('reverse-status').textContent=e.message;}
 finally{if(button){button.disabled=false;button.textContent='Use this image';}}
}
