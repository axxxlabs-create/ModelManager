let offset=0, query="", source="all", total=0;
const $=id=>document.getElementById(id);
function esc(s){return String(s||"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));}
async function stats(){try{let d=await fetch("/api/stats").then(r=>r.json());$("stats").textContent=`${d.images} images · ${d.videos||0} videos · ${d.pages} pages`;}catch{}}
function card(x){
 let title=x.title||x.filename||(x.media_type==="video"?"Untitled video":"Untitled image");
 let origin=x.source==="local"?"Phone storage":x.source_page||"Public web";
 if(x.media_type==="video")return `<article class="item media-video"><a class="player-link" href="${esc(x.play_page)}">Open full video player ↗</a><video controls playsinline preload="metadata" src="${esc(x.play_url)}"></video><div class="meta"><b>${esc(title)}</b><small>${esc(origin)}</small><a href="${esc(x.play_page)}">Open video player page ↗</a></div></article>`;
 return `<article class="item"><a href="${esc(x.preview)}" target="_blank" rel="noopener"><img loading="lazy" src="${esc(x.preview)}" alt="${esc(x.alt||title)}"></a><div class="meta"><b>${esc(title)}</b><small>${esc(x.alt||origin)}</small>${x.source==="web"?`<a href="${esc(x.source_page)}" target="_blank" rel="noopener">Open source page ↗</a>`:"<small>Local image</small>"}</div></article>`;
}
async function search(reset=true){
 if(!$("q"))return;
 if(reset)offset=0;
 query=$("q").value.trim();source=$("source").value;
 const kind=$("kind")?$("kind").value:"all";
 $("result-title").textContent=query?`Results for “${query}”`:(kind==="videos"?"Recently indexed videos":kind==="images"?"Recently indexed images":"Recently indexed images & videos");
 let d=await fetch(`/api/media?q=${encodeURIComponent(query)}&source=${source}&kind=${kind}&limit=30&offset=${offset}`).then(r=>r.json());
 total=d.total;
 $("count").textContent=`${d.images} images · ${d.videos} videos`;
 if(reset)$("results").innerHTML="";
 $("results").insertAdjacentHTML("beforeend",d.results.map(card).join("")|| (offset===0?'<div class="empty">No matches yet. Crawl a website or index a phone folder.</div>':""));
 $("more").hidden=offset+30>=total || d.results.length===0;
 offset+=d.results.length;stats();
}
function loadMore(){search(false)}
if($("q"))$("q").addEventListener("keydown",e=>{if(e.key==="Enter")search()});
const crawlForm=$("crawl-form");
function renderCrawlControls(){
 const unlimited=crawlForm.elements.unlimited.checked;
 crawlForm.classList.toggle("unlimited",unlimited);
 for(const name of ["max_pages","max_depth","max_images"]){
  const input=crawlForm.elements[name];
  input.disabled=unlimited;
  input.closest("label").hidden=unlimited;
 }
 crawlForm.querySelector("button[type=submit]").textContent=unlimited?"Start unlimited crawl":"Start recursive crawl";
}
crawlForm.elements.unlimited.addEventListener("change",renderCrawlControls);
renderCrawlControls();
crawlForm.addEventListener("submit",async e=>{
 e.preventDefault();
 const button=crawlForm.querySelector("button[type=submit]");
 if(button.disabled)return;
 button.disabled=true;
 try{
  const d=await fetch("/api/jobs/crawl",{method:"POST",body:new FormData(crawlForm)});
  const j=await d.json();
  if(!d.ok)throw Error(j.error||"Could not queue crawl");
  $("progress").textContent=`Crawl #${j.job_id} queued. Check the job queue to follow or cancel it.`;
  refreshJobs();
 }catch(error){$("progress").textContent=error.message;}
 finally{button.disabled=false;}
});
$("local-form").addEventListener("submit",async e=>{
 e.preventDefault();$("local-msg").textContent="Indexing…";
 let r=await fetch("/api/index-local",{method:"POST",body:new FormData(e.target)});let d=await r.json();
 $("local-msg").textContent=r.ok?`Local media scan queued as job #${d.job_id}.`:(d.error||"Could not queue indexing");
 refreshJobs();
});
async function poll(){
 try{
  const d=await fetch("/api/status").then(r=>r.json());
  $("crawl-pill").textContent=d.running?"RUNNING":"IDLE";
  $("progress").textContent=`${d.message} · ${d.visited} pages · ${d.pending||0} pending · ${d.images} image references · ${d.videos||0} video references · ${d.errors} errors`;
 }catch{}
}
stats();search();


$("tt-form").addEventListener("submit",async e=>{
 e.preventDefault();$("tt-progress").textContent="Submitting batch…";
 let r=await fetch("/api/tiktok/queue",{method:"POST",body:new FormData(e.target)});
 let d=await r.json();if(!r.ok){$("tt-progress").textContent=d.error||"Could not queue TikTok jobs";return;}$("tt-progress").textContent=`Queued ${d.jobs} jobs (${d.profiles} profiles, ${d.hashtags} hashtags).`;refreshJobs();
});
$("tt-stop").addEventListener("click",async()=>{await fetch("/api/tiktok/stop",{method:"POST"});$("tt-progress").textContent="Stopping the active TikTok job…";refreshJobs();});
async function ttPoll(){
 try{let d=await fetch("/api/tiktok/status").then(r=>r.json());
  $("tt-pill").textContent=d.running?"RUNNING":"IDLE";
  $("tt-progress").textContent=`${d.message} · ${d.targets_done}/${d.targets_total} profiles · ${d.downloaded} detected downloads`;
  $("tt-log").textContent=(d.log||[]).join("\n");
  if(d.running)setTimeout(ttPoll,1600);
 }catch{}
}
if (!$("tt-legacy")?.hidden) ttPoll();


let jobsTimer, jobsRequest=0;
function jobActions(job){
 if(job.kind==='crawl'&&['running','queued'].includes(job.status)){
  return `<button type="button" class="secondary" data-legacy-cancel="${job.id}">Cancel crawl</button>`;
 }
 if(['running','cancelling'].includes(job.status))return '';
 const retry=job.status==='failed'||(job.kind==='crawl'&&job.status==='cancelled');
 return (retry?`<button class="secondary" data-legacy-retry="${job.id}">Retry</button>`:'')+
  `<button class="secondary" data-legacy-remove="${job.id}">Remove</button>`;
}
async function refreshJobs(){
 clearTimeout(jobsTimer);
 const version=++jobsRequest;
 try{const d=await fetch('/api/jobs').then(r=>r.json());
  if(version!==jobsRequest)return;
  $('job-list').innerHTML=d.jobs.map(x=>`<div class="job-row"><div class="job-main"><b>#${x.id} · ${esc(x.kind.replace('_',' '))}</b><span class="job-status ${esc(x.status)}">${esc(x.status)}</span><small>${esc(x.message||'')}</small>${x.progress?`<pre>${esc(x.progress)}</pre>`:''}</div><div class="job-actions">${jobActions(x)}</div></div>`).join('')||'<div class="empty">No queued jobs.</div>';
  poll();
  if(d.jobs.some(x=>['queued','running','cancelling'].includes(x.status)))jobsTimer=setTimeout(refreshJobs,1800);
  else{stats();search();}
 }catch{if(version===jobsRequest)jobsTimer=setTimeout(refreshJobs,5000);}
}
$('job-list').addEventListener('click',async e=>{
 const button=e.target.closest('[data-legacy-cancel]');
 if(!button||button.disabled)return;
 const id=Number(button.dataset.legacyCancel);
 if(!Number.isSafeInteger(id)||id<1)return;
 button.disabled=true;
 try{
  const response=await fetch(`/api/jobs/${id}/cancel`,{method:'POST'});
  if(!response.ok)throw Error((await response.json()).error||"Could not cancel crawl");
 }catch(error){alert(error.message);}
 finally{button.disabled=false;refreshJobs();}
});
async function retryJob(id){await fetch(`/api/jobs/${id}/retry`,{method:'POST'});refreshJobs();}
async function removeJob(id){await fetch(`/api/jobs/${id}/remove`,{method:'POST'});refreshJobs();}
$('refresh-jobs').addEventListener('click',refreshJobs);
refreshJobs();

async function upscaleBackendStatus(){
 const el=$("upscale-backend-status");if(!el)return;
 try{
  const d=await fetch('/api/upscale/status').then(r=>r.json());
  const names=(d.available_backends||[]).map(x=>x==='realesrgan-ncnn-vulkan'?'Local Real-ESRGAN':x==='remote-ai'?'Remote AI':'Pillow fallback');
  el.textContent=`Local processing ready · Default ${d.default_scale||4}× · Preferred: ${d.preferred_backend||'Pillow fallback'} · Available: ${names.join(', ')}`;
 }catch(e){el.textContent='Upscaler status unavailable. Check the processing worker and server.';}
}
upscaleBackendStatus();
