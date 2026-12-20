'use strict';
/* Private share inbox. Only the isolated preview uses sanitized page markup. */
window.MMSharedPages = function ({
  $, $$, api, state, esc, qs, id, bytes, human, time, icon, status, badge, field, check, panel,
  btn, linkbtn, external, pageHeader, notice, empty, pagination, toast, submitForm, navigate,
  renderRoute, openDialog, dialogForm, closeDialog
}) {
  const root = 'admin/shares', base = '/' + root, home = '#/' + root;
  const destinations = [['profile','Profile review'], ['inbox','Page inbox'], ['media','Media library'], ['bookmark','Bookmark']];
  const labels = Object.fromEntries(destinations);
  const primary = 'btn btn-primary';
  const formError = '<div class="form-error" role="alert"></div>';
  const send = (path, body) => api(base + path, {method:'POST', body});
  const itemURL = (key, view='') => home + '?' + qs({item:key, view});
  const action = (value, label, ico='', cls='') => `<button class="btn ${cls}" type="button" data-share="${value}">${ico ? icon(ico) : ''}${esc(label)}</button>`;
  const active = item => ['running','queued'].includes(item.status);
  const title = item => item.candidate || item.hint || item.title || new URL(item.url).hostname;
  const back = linkbtn('All shared URLs', home, 'back', 'btn-ghost btn-small');
  const tabs = (entries, current) => `<nav aria-label="Shared URL views" class="tabs share-tabs">${entries.map(([key,label,url]) =>
    `<a class="tab ${key === current ? 'active' : ''}" ${key === current ? 'aria-current="page"' : ''} href="${esc(url)}">${esc(label)}</a>`).join('')}</nav>`;
  const matchText = data => [labels[data.action], data.hint, data.rule].filter(Boolean).join(' · ');
  const fieldNames = {display_name:'Display name',bio:'Biography',height_cm:'Height (cm)',weight_kg:'Weight (kg)',measurements:'Measurements',
    appearance:'Appearance',likes:'Likes',dislikes:'Dislikes'};
  const listFacts = data => `<dl class="share-facts">${Object.entries(data).map(([key,value]) =>
    `<dt>${esc(key)}</dt><dd>${esc(value)}</dd>`).join('')}</dl>`;
  const infoBox = (caption, text) => `<details class="share-extra"><summary>${esc(caption)}</summary>${text}</details>`;

  function receiveDialog(prefill='', file=false) {
    openDialog(file ? 'Import saved HTML' : 'Add a shared URL', dialogForm(`<div class="share-form">
      ${field('url',file ? 'Original public URL' : 'Public URL or shared text',prefill,{
        required:true,type:'textarea',rows:2,attrs:'maxlength="16384" spellcheck="false"',placeholder:'https://example.org/model/jane_doe/'})}
      ${file ? field('file','HTML file','',{type:'file',required:true,attrs:'accept=".htm,.html,.xhtml,text/html,application/xhtml+xml"',help:'Up to 3 MiB. This reads the file offline. Exclude account pages and private tokens.'}) : ''}
      ${field('action','Destination',file?'profile':'auto',{options:file ? destinations.slice(0,2) : [['auto','Use routing rules'], ...destinations]})}
      <output class="share-match" aria-live="polite"></output>
      ${check('rights_confirmed','I have permission to save this source and any selected media.',false,true)}
    </div>`,file?'Import file':'Queue URL'), async data => {
      const body = Object.fromEntries(data);
      body.rights_confirmed = data.has('rights_confirmed');
      if (file) {
        if (data.get('file').size > 3145728) throw new Error('Choose a file up to 3 MiB.');
        data.set('rights_confirmed','1');
      }
      const result = await send('', file ? data : body);
      closeDialog();
      navigate(root,{item:result.id});
    });
    const form = $('#dialog-form'), result = $('output',form);
    let timer, generation=0;
    function preview() {
      const gen = ++generation;
      const {url,action} = form.elements;
      clearTimeout(timer);
      result.textContent = '';
      form.elements.rights_confirmed.checked = false;
      if (action.value !== 'auto') {
        result.textContent = {media:'Download up to 10 public photos or videos. No HTML archive.',bookmark:'Save a private link without fetching the page.',
          profile:'Save the page and extract profile details for review.',inbox:'Archive the page and keep its details in the inbox.'}[action.value];
      } else if (url.value.trim()) {
        timer = setTimeout(async () => {
          if (!form.isConnected) return;
          try {
            const response = await send('/match',{url:url.value});
            if (gen===generation) result.textContent = matchText(response);
          } catch(err) { if (gen===generation) result.textContent = err.message; }
        },350);
      }
    }
    form.addEventListener('input',e=>{ if (e.target.name!=='rights_confirmed') preview(); });
    preview();
  }

  function ruleRow(rule={domain:'*',path:'',action:'profile'}) {
    return `<div class="share-rule">
      ${field('domain','Domain',rule.domain,{required:true,attrs:'maxlength="255"',placeholder:'example.org'})}
      ${field('path','Path pattern',rule.path,{required:true,attrs:'maxlength="256"',placeholder:'/talent/{name}/**'})}
      ${field('action','Send to',rule.action,{options:destinations})}
      <div class="button-row">${action('up','Move up','','btn-small') + action('remove','Remove','','btn-small btn-ghost')}</div>
    </div>`;
  }
  const readRules = () => $$('.share-rule').map(el => Object.fromEntries(
    $$('input,select',el).map(input=>[input.name,input.value.trim()])));
  async function rulesPage() {
    const {rules} = await api(base+'/routes');
    return back + pageHeader('Routing rules','The first matching rule wins. Test an address before saving your changes.') +
      `<div class="stack">${panel('Custom routes',
      `<form id="share-rules">${formError}<div id="share-rows">${rules.map(ruleRow).join('')}</div>
      <div class="button-row">${action('add','Add rule','plus')}<button type="submit" class="${primary}">Save rules</button></div></form>
      <p class="form-summary">Use an exact domain, *.example.org for subdomains, or * for any domain. In /people/{name}/**, {name} captures the model name and ** matches any remaining path. A single * matches one segment. Paths ignore capitalization and trailing slashes.</p>
      <form class="share-form" id="share-try">${formError}${field('url','Test a URL','',{required:true,placeholder:'example.org/people/ava-smith/'})}
      <div class="button-row"><button type="submit" class="btn">Test route</button><output aria-live="polite"></output></div></form>`,
      '','Up to 50 rules. Changes affect future shares.')}
      ${panel('Built-in routes',listFacts({'Profile review':'/u/{name}, /user/{name}, /model/{name}, /actress/{name}, /star/{name}, /pornstar/{name}, /bio/{name}, /{name}/bio, @handles, social profiles and more.',
        'Page inbox':'Other public pages are archived and checked for profile details. You can link them to a model after review.',
        'Media library':'Choose this destination explicitly or in a custom route to download up to 10 public media files instead of archiving HTML.',
        'Bookmark':'Keep the link without fetching the page.'}),'','Built-in rules run after your custom rules.')}
      </div>`;
  }
  async function inbox() {
    const params=Object.fromEntries(state.params);
    const result=await api(base+'?'+qs(params));
    const tabsList=[['','All'],['profile','Profiles'],['inbox','Pages'],['media','Media'],['bookmark','Bookmarks']].map(([key,label])=>[key,label,home+'?'+qs({...params,page:'',action:key})]);
    return pageHeader('Shared URLs','Review profile details, saved pages and routed imports.',
      action('receive','Add URL','plus','btn-primary') + action('html','Import HTML','file') + linkbtn('Routing rules',home+'?routes=1','settings','btn-ghost'),'Administration') +
      tabs(tabsList,params.action||'') +
      `<form id="filter-form" class="toolbar">
        <div class="toolbar-search">${icon('search')}<input name="q" aria-label="Search shared URLs" placeholder="Search names, titles or URLs" maxlength="150" value="${esc(params.q||'')}"></div>
        <input type="hidden" name="action" value="${esc(params.action||'')}"><input type="hidden" name="model_id" value="${id(params.model_id)||''}">
        <button type="submit" class="btn">Search</button>${params.q||params.model_id?linkbtn('Clear',home):''}${btn('Refresh','reload','refresh','btn-ghost')}
      </form>` +
      (params.model_id?`<p class="form-summary">Showing captures linked to model #${id(params.model_id)}</p>`:'') +
      (result.items.length ? `<section class="panel share-list">${result.items.map(item =>
        `<a href="${itemURL(item.id)}" class="share-entry">
          <span class="mini-avatar">${icon(item.model_id?'check':item.action==='profile'?'user':item.action==='media'?'image':item.action==='bookmark'?'link':'file')}</span>
          <div class="share-desc"><strong>${esc(title(item))}</strong>
          <span>${esc(item.url)}</span><small>${esc(labels[item.action])} · ${esc(time(item.created_at))}${item.model_id?' · Model #'+id(item.model_id):''}</small></div>
          ${item.captured_at ? (item.reviewed_at ? badge('Linked','green') : badge('Review','violet')) : status(item.status)}
          ${icon('chevron','icon-sm')}</a>`).join('')}</section>${pagination(result)}` :
        empty(params.q||params.model_id||params.action ? 'No matching URLs' : 'No shared URLs yet','Share a public URL to Termux or add one here. Profile details and archived pages stay private.','link')) +
      infoBox('Set up Android sharing','<p>In the installed project, run <code>bash mm.sh share install</code> once. In your browser, choose Share → Termux. Start the queue with <code>bash mm.sh start</code> if needed. Run the install command again after signing out or changing your password.</p>');
  }

  const references = (label,urls) => urls.length ? infoBox(`${label} (${urls.length})`,
    `<ul>${urls.map(u=>`<li>${external(u,u,'text-button')}</li>`).join('')}</ul>`) : '';
  function extracted(item) {
    const data = item.extracted;
    const core=Object.fromEntries(Object.entries(data.fields).map(([k,v])=>[fieldNames[k] || human(k),v]));
    const filled = Object.keys(core).length;
    const link = item.model_id ? '<div class="button-row">'+linkbtn('Open model', '#/models/'+id(item.model_id), 'user')+
      (item.origin==='eporner' && !item.reviewed_at ? action('link','Review fields','review','btn-primary') : '')+'</div>' :
      action('link', 'Link to model', 'user', 'btn-primary');
    return `<div class="stack">
      ${data.warning ? notice(data.warning,'warning') : ''}
      ${panel('Profile details',filled ? listFacts(core) : notice('No structured profile fields found. Check the saved markup or HTML source.'),
        link,item.model_id ? 'Linked to '+item.model_name : 'Review unverified suggestions before using them in a private bio.')}
      ${Object.keys(data.facts).length ? panel('Additional facts',listFacts(data.facts)) : ''}
      ${panel('Page references',references('Links',data.links)+references('Image URLs',data.images)+
        (data.text ? infoBox('Extracted text',`<pre class="share-reader">${esc(data.text)}</pre>`) : '')+
        listFacts({'Page title':data.title||'—','Canonical URL':data.canonical || '—','Final URL':item.final_url,
          'Encoding':item.encoding,'SHA-256':item.sha256}))}
    </div>`;
  }

  function detailHTML(item, view) {
    const ref=item.import_result, first=id(ref?.media_ids?.[0]);
    const details = `<div class="share-meta">
      <div class="button-row">${status(item.status)}${badge(labels[item.action],'violet')}<span>${esc(time(item.created_at))} · ${esc(human(item.origin))} · Job #${item.job_id}</span></div>
      ${external(item.url,item.url,'text-button')}
      <div>${esc(item.rule)}${item.hint?' · URL name '+esc(item.hint):''}${item.captured_at?' · '+bytes(item.size_bytes):''}</div></div>`;
    let main = '';
    if (item.captured_at) {
      main=tabs([['details','Details'],['markup','Markup'],['source','HTML source']].map(([k,l])=>[k,l,itemURL(item.id,k)]),view);
      if (view==='markup') main+=panel('Saved markup',
        '<iframe title="Saved markup" class="share-frame" sandbox="" referrerpolicy="no-referrer"></iframe>','',
        'Static preview. Scripts, forms, external styles and remote resources are disabled.');
      else if (view==='source') main+=panel('HTML source','<pre class="share-reader" tabindex="0" id="share-source"></pre>',
        action('copy','Copy source','copy','btn-small'),'Decoded from the original saved bytes.');
      else main+=extracted(item);
    } else if (active(item)) {
      main=panel('Waiting for the worker',`<p>This page refreshes automatically. If it stays queued, start Model Manager with <code>bash mm.sh start</code>.</p>`,action('cancel','Cancel job','stop'));
    } else if (item.status==='succeeded' && ref) {
      main=panel(item.action==='bookmark'?'Private bookmark':'Media import',
        `<p>${Number(ref.created)||0} saved · ${Number(ref.skipped)||0} skipped · ${Number(ref.failed)||0} failed</p>`,
        linkbtn(first?'Open first item':'Media library',first?'#/media/'+first:'#/media','image'));
    } else {
      main=notice(item.error || 'Capture cancelled.','warning') +
        `<div class="button-row">${action('retry','Retry','refresh') + action('html','Import HTML','file')}</div>`;
    }
    return back + pageHeader(title(item),'',action('receive','Route again','refresh'),'Shared URL #'+item.id)+
      details+main+`<div class="share-bottom">${linkbtn('Job queue','#/jobs','layers','btn-ghost btn-small')}
        ${active(item)?'':action('discard','Remove share','trash','btn-ghost btn-small')}</div>`;
  }

  function linkDialog(item) {
    const data=item.extracted;
    const choices=Object.entries(data.fields).filter(([k])=>Object.hasOwn(fieldNames,k) && k!=='display_name');
    const assigned=item.origin==='eporner' && id(item.model_id);
    const destination=assigned ?
      `<p>Imported model <strong>${esc(item.model_name)} · #${assigned}</strong></p>
       <input type="hidden" name="model_id" value="${assigned}"><input type="hidden" name="mode" value="existing">` :
      `${field('mode','Destination','new',{options:[['new','Create private draft'],['existing','Existing profile']]})}
      <div id="share-new">${field('name','Model name',item.candidate||item.hint,{required:true,attrs:'maxlength="120"'})}</div>
      <div id="share-existing" hidden>
        ${field('query','Find an existing model','',{attrs:'maxlength="120"',placeholder:'Search by name'})}
        ${field('model_id','Model','',{options:[['','Choose a model']],attrs:'disabled'})}
        <div class="field-help" role="status"></div>
      </div>`;
    openDialog(assigned?'Review imported profile':'Link to a model',dialogForm(`<div class="share-form">
      ${destination}
      <div class="share-choices">${choices.length ? '<strong>Fill empty fields</strong>' : ''}
      ${choices.map(([k,v])=>`<label class="check-field"><input type="checkbox" name="fields" value="${esc(k)}" checked>
      <span><b>${esc(fieldNames[k])}</b> · ${esc(v)}</span></label>`).join('')}</div>
      <p class="muted">Existing values stay unchanged. All supported fields become pending evidence. The original page stays in this admin area.</p>
      ${check('confirmed','I checked the page and confirm that it belongs to this model.',false,true)}
    </div>`,assigned?'Save reviewed fields':'Save and link'),async data=>{
      const payload={model_id:data.get('model_id'),name:data.get('name'),fields:data.getAll('fields'),confirmed:data.has('confirmed')};
      if (data.get('mode')==='existing' && !payload.model_id) throw new Error('Choose an existing model.');
      const result=await send('/'+item.id+'/apply',payload);
      closeDialog();
      toast(`Linked to model #${result.model_id}. ${result.applied.length} fields filled.${result.evidence ? ' Pending evidence saved.' : ''}`);
      navigate(root,{item:item.id});
    });
    const form=$('#dialog-form'), controls=form.elements;
    if (assigned) {
      const fields=$$('[name=fields]', form);
      fields.forEach(el=>{el.checked=false; el.disabled=true;});
      api('/models/'+assigned).then(model=>{
        if (!form.isConnected) return;
        fields.forEach(el=>{
          el.disabled=model.visibility!=='private' || (model[el.value]!=='' && model[el.value]!=null);
          el.checked=!el.disabled;
        });
      }).catch(err=>toast(err.message,'error'));
      return;
    }
    const help=$('#share-existing [role=status]');
    let timer, revision=0;
    function update(model=null) {
      controls.confirmed.checked=false;
      const existing=controls.mode.value==='existing';
      $('#share-new').hidden=existing;
      $('#share-existing').hidden=!existing;
      controls.namedItem('name').disabled=existing;
      controls.model_id.disabled=!existing;
      controls.model_id.required=existing;
      $$('[name=fields]',form).forEach(input=>{
        input.disabled=existing && (!model || model.visibility!=='private' || !!model[input.value]);
        input.checked=!input.disabled;
      });
      help.textContent=model?.visibility==='public'?'Only evidence can be linked to a public profile.':model?'Only blank fields can be selected.':'';
    }
    async function targets(){
      const rev=++revision;
      update();
      controls.model_id.replaceChildren(new Option('Choose a model',''));
      if (controls.mode.value!=='existing') return;
      try {
        const r=await api('/review/targets?'+qs({q:controls.query.value}));
        if (rev!==revision) return;
        r.items.forEach(m=>controls.model_id.add(new Option(`${m.name} · #${m.id} · ${human(m.status)}`,m.id)));
        help.textContent=r.more?'Showing the first 50 matches. Refine the search.':r.items.length?'':'No matches.';
      } catch(err) {help.textContent=err.message;}
    }
    controls.mode.onchange=targets;
    controls.query.oninput=()=>{
      ++revision;
      controls.model_id.replaceChildren();
      update();
      clearTimeout(timer);
      timer=setTimeout(targets,250);
    };
    controls.model_id.onchange=async ()=>{
      const rev=++revision;
      const key=id(controls.model_id.value);
      update();
      if (key) {
        try {
          const model=await api('/models/'+key);
          if (rev===revision) update(model);
        } catch(err) { help.textContent=err.message; }
      }
    };
  }

  function bind(container,item,view,content) {
    if (item?.captured_at && view==='source') $('#share-source',container).textContent=content;
    if (item?.captured_at && view==='markup') {
      const preview=$('iframe',container);
      preview.srcdoc=`<!doctype html><meta charset="utf-8"><meta http-equiv="Content-Security-Policy"
        content="default-src 'none'; style-src 'unsafe-inline'; form-action 'none'; base-uri 'none'">
        <style>body{max-width:760px;margin:auto;padding:1.4rem;font:16px/1.55 system-ui;color:#222431;background:white;overflow-wrap:anywhere}
        table{border-collapse:collapse;width:100%;table-layout:fixed}th,td{padding:.5em;text-align:left;border:1px solid #ccc}pre{white-space:pre-wrap}
        h1,h2,h3{line-height:1.25}dt{font-weight:bold}dd{margin:0 0 1em}</style>${content}`;
    }
    if (item && active(item)) state.jobTimer=setTimeout(()=>{
      if(container.isConnected && !$('#dialog').open) renderRoute();
    },3000);
    container.addEventListener('submit', e=>{
      const form=e.target;
      if (form.id!=='share-rules' && form.id!=='share-try') return;
      e.preventDefault();
      e.stopPropagation();
      submitForm(form,async data=>{
        const rules=readRules();
        if(form.id==='share-try') {
          const result=$('output',form);
          result.textContent='';
          const decision=await send('/match',{url:data.get('url'),rules});
          result.textContent=matchText(decision);
        } else {
          await api(base+'/routes',{method:'PUT',body:{rules}});
          toast('Routing rules saved.');
          navigate(root);
        }
      });
    });
    container.addEventListener('click',async e=>{
      const button=e.target.closest('[data-share]');
      if(!button || button.disabled) return;
      const type=button.dataset.share,row=button.closest('.share-rule');
      button.disabled=true;
      try {
        if(type==='receive'||type==='html') receiveDialog(item?.url||'',type==='html');
        if(type==='add') {
          if($$('.share-rule').length>=50) throw new Error('Use at most 50 rules.');
          $('#share-rows').insertAdjacentHTML('beforeend',ruleRow());
          $('#share-rows .share-rule:last-child input').focus();
        }
        if(type==='remove') row.remove();
        if(type==='up' && row.previousElementSibling) row.parentNode.insertBefore(row,row.previousElementSibling);
        if(type==='copy') {
          await navigator.clipboard.writeText($('#share-source').textContent);
          toast('Source copied.');
        }
        if(type==='retry'||type==='cancel'){
          await api(`/jobs/${item.job_id}/${type}`,{method:'POST',body:{}});
          renderRoute();
        }
        if(type==='link') linkDialog(item);
        if(type==='discard') openDialog('Remove this share?',dialogForm(
          notice('This deletes the saved page and extracted record. Linked profiles, evidence, media and backups remain.','warning'),
          'Remove share',true),async()=>{
            await api(base+'/'+item.id,{method:'DELETE'});
            closeDialog(); toast('Share removed.'); navigate(root);
          });
      }catch(err){toast(err.message,'error');}
      finally{button.disabled=false;}
    });
  }

  return async function sharedPage(){
    const key=id(state.params.get('item'));
    const view=state.params.get('view')||'details';
    const fileView=['source','markup'].includes(view);
    let html,item,content;
    if(key) {
      [item,content]=await Promise.all([api(base+'/'+key),fileView?api(base+'/'+key+'/'+view).then(r=>r.content):null]);
      html=detailHTML(item,view);
    } else html=state.params.has('routes')?await rulesPage():await inbox();
    return {html:`<div class="share-workspace">${html}</div>`,mount:()=>bind($('.share-workspace'),item,view,content)};
  };
};
