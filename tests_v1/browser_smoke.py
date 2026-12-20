"""Optional real-browser smoke test, run explicitly after installing Playwright.

python tests_v1/browser_smoke.py --browser-executable /path/to/chromium
Set MM_TEST_CHROMIUM instead of the argument if desired. --screenshots DIR saves
synthetic-data desktop/mobile previews. Tests use a fresh temporary database,
throwaway credentials, a local server on an available port, and no external APIs.
"""
import sys, tempfile, logging, json, argparse, os
from pathlib import Path
from threading import Thread
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from modelmanager import create_app
from werkzeug.serving import make_server
from playwright.sync_api import sync_playwright, expect
from PIL import Image
logging.getLogger('werkzeug').setLevel(logging.ERROR)
parser=argparse.ArgumentParser(description=__doc__)
parser.add_argument('--browser-executable',default=os.environ.get('MM_TEST_CHROMIUM'))
parser.add_argument('--screenshots',type=Path)
args=parser.parse_args()
root=args.screenshots
if root: root.mkdir(parents=True,exist_ok=True)
checks=[]
def record(name):
 checks.append(name);print('PASS',name,flush=True)
with tempfile.TemporaryDirectory(prefix='modelmanager-ui-') as folder:
 app=create_app({'DATA_DIR':folder,'TESTING':True,'INCLUDE_LEGACY':False})
 server=make_server('127.0.0.1',0,app,threaded=True);base=f'http://127.0.0.1:{server.server_port}';Thread(target=server.serve_forever,daemon=True).start()
 Image.new('RGB',(320,240),(139,116,197)).save(Path(folder)/'art.png')
 with sync_playwright() as p:
  browser=p.chromium.launch(headless=True,executable_path=args.browser_executable,args=['--no-sandbox','--disable-dev-shm-usage'])
  context=browser.new_context(viewport={'width':1440,'height':1000});page=context.new_page();page.set_default_timeout(12000)
  errors=[];badresponses=[]
  page.on('pageerror',lambda err:errors.append(str(err)))
  page.on('response',lambda res:badresponses.append(str(res.status)+' '+res.url) if res.status>=400 else None)
  def go(route,title):
   page.goto(base+'/#/'+route);expect(page.get_by_role('heading',name=title,exact=True)).to_be_visible()
  try:
   page.goto(base,wait_until='networkidle')
   form=page.locator('#auth-form')
   form.locator('[name=token]').fill((Path(folder)/'setup-token.txt').read_text().strip())
   form.locator('[name=username]').fill('ui_admin');form.locator('[name=email]').fill('admin@example.com')
   form.locator('[name=password]').fill('Test-only-long-password42');form.locator('[name=confirm_password]').fill('Test-only-long-password42')
   form.get_by_role('button',name='Create administrator account').click()
   expect(page.get_by_role('heading',name='Overview',exact=True)).to_be_visible();record('Admin setup and dashboard')
   page.get_by_role('button',name='Create a model',exact=True).click();d=page.locator('#dialog')
   d.locator('[name=name]').fill('Studio Demo');d.locator('[name=bio]').fill('Synthetic profile for interface verification.');d.locator('[name=tags]').fill('editorial, studio');d.locator('[name=categories]').fill('Portfolio')
   d.get_by_role('button',name='Create model',exact=True).click();expect(page.get_by_role('heading',name='Studio Demo',exact=True)).to_be_visible();model_route=page.url.split('#/')[1];record('Model creation and details')
   page.get_by_role('button',name='Upload media',exact=True).first.click();d=page.locator('#dialog')
   d.locator('[name=files]').set_input_files(Path(folder)/'art.png');d.locator('[name=title]').fill('Synthetic artwork');d.locator('[name=rights_confirmed]').check()
   d.get_by_role('button',name='Upload media',exact=True).click();expect(page.get_by_role('heading',name='Media library',exact=True)).to_be_visible()
   page.get_by_role('link',name='Synthetic artwork',exact=True).first.click();expect(page.get_by_role('heading',name='Synthetic artwork',exact=True)).to_be_visible();expect(page.locator('.media-full img')).to_be_visible();record('Media upload and private image serving')
   page.get_by_role('button',name='Save',exact=True).click();expect(page.get_by_role('button',name='Saved',exact=True)).to_be_visible()
   page.get_by_role('button',name='Like',exact=True).click();expect(page.get_by_role('button',name='Like',exact=True)).to_have_attribute('aria-pressed','true')
   page.get_by_role('button',name='Rate 4 out of 5',exact=True).click();expect(page.locator('.rating-summary')).to_have_text('4.0 (1)')
   comment='<img src=x onerror="window.uiInjected=true"> Literal comment';page.locator('.comment-form textarea').fill(comment);page.get_by_role('button',name='Post comment').click();expect(page.locator('.comment p')).to_have_text(comment)
   assert page.evaluate('window.uiInjected') is None;record('Favorite, like, rating, comments and XSS escaping')
   go('albums','Albums');page.get_by_role('button',name='New album',exact=True).click();d=page.locator('#dialog');d.locator('[name=title]').fill('Studio collection');d.get_by_role('button',name='Create album',exact=True).click();expect(page.get_by_role('heading',name='Studio collection',exact=True)).to_be_visible()
   page.get_by_role('button',name='Add media',exact=True).first.click();d=page.locator('#dialog');d.locator('[data-select-media]').first.check();d.get_by_role('button',name='Add selected media',exact=True).click();expect(page.get_by_role('link',name='Synthetic artwork',exact=True).first).to_be_visible();record('Album creation and media picker')
   go(model_route,'Studio Demo');page.get_by_role('button',name='Add',exact=True).click();d=page.locator('#dialog');d.locator('[name=field]').select_option('name');d.locator('[name=value]').fill('Studio Demo');d.locator('[name=source_url]').fill('https://example.com/profile');d.get_by_role('button',name='Add evidence',exact=True).click();expect(page.get_by_role('button',name='Approve',exact=True)).to_be_visible();page.get_by_role('button',name='Approve',exact=True).click();expect(page.get_by_text('Approved',exact=True)).to_be_visible();record('Evidence submission and review')
   for route,title in [('integrations','Your integrations'),('imports','Bring your sources together'),('jobs','Job queue'),('review','Review inbox'),('favorites','Your favorites'),('admin/users','People & roles'),('admin/reports','Moderation'),('admin/audit','Activity log'),('admin/settings','Workspace settings'),('account','Your account')]: go(route,title)
   record('All navigation and administration pages render')
   page.locator('#account-form [name=display_name]').fill('UI Administrator');page.locator('#account-form').get_by_role('button',name='Save changes').click();expect(page.locator('.account-name')).to_have_text('UI Administrator');record('Account display-name change')
   go('admin/settings','Workspace settings');page.locator('[name=theme]').select_option('ocean');page.locator('[name=registration_open]').check();page.locator('#settings-form').get_by_role('button',name='Save changes').click();expect(page.locator('html')).to_have_attribute('data-theme','ocean');record('Theme and registration settings')
   page.locator('[name=theme]').select_option('violet');page.locator('#settings-form').get_by_role('button',name='Save changes').click();expect(page.locator('html')).to_have_attribute('data-theme','violet')
   toggle = page.get_by_role('switch', name='Ignore robots')
   save_crawl = page.get_by_role('button', name='Save crawl settings')
   expect(toggle).not_to_be_checked()
   page.locator('label[for="ignore-robots"]').click()
   save_crawl.click()
   expect(page.locator('#robots-status')).to_have_text('Robots rules are ignored.')
   page.reload()
   expect(toggle).to_be_checked()
   page.locator('label[for="ignore-robots"]').click()
   save_crawl.click()
   expect(page.locator('#robots-status')).to_have_text('Robots rules are followed.')
   record('Saved workspace robots switch and restored the default')
   while page.locator('.toast button').count(): page.locator('.toast button').first.click()
   # Simulate the worker saving three local items with two subject labels
   # and one publishing-account label. Use actual UI forms from here on.
   from modelmanager.models import Media, User
   from modelmanager.media import store_upload
   from sqlalchemy import select
   with app.app_context(), app.extensions["mm_session"].begin() as db:
    owner_id=db.scalar(select(User.id).where(User.username=='ui_admin'))
    for i, title in enumerate(['Orchid study', 'Studio study', 'Print study']):
     with (Path(folder)/'art.png').open('rb') as stream:
      media=store_upload(stream, 'test.png', owner_id, title=title)
     media.source_url='https://example.org/collection'
     media.name_hints_json=json.dumps([dict(name='Casey Example' if i else '<Studio & Co>',
       method='media.model_label' if i else 'authorized_api.username', scope='item', source_url=media.source_url)])
     db.add(media)
   go('review','Review inbox')
   expect(page.locator('.review-row')).to_have_count(3)
   expect(page.locator('.hint-line strong').last).to_have_text('<Studio & Co>')
   page.get_by_role('button',name='Select 2 with this name and source').first.click()
   expect(page.locator('#review-count')).to_have_text('2 selected')
   expect(page.locator('[data-review-id]').last).not_to_be_checked()
   if root: page.screenshot(path=str(root/'review.png'),animations='disabled')
   page.set_viewport_size({'width':390,'height':844})
   assert page.evaluate('document.documentElement.scrollWidth <= window.innerWidth')
   if root: page.screenshot(path=str(root/'review-mobile.png'),animations='disabled')
   page.get_by_role('button',name='Organize',exact=True).click()
   d.locator('[name=album_title]').fill('Private studies')
   d.locator('[name=confirmed]').check()
   assert d.evaluate('(el) => el.scrollWidth <= el.clientWidth')
   if root: page.screenshot(path=str(root/'organize.png'),animations='disabled')
   d.get_by_role('button',name='Save assignment').click()
   expect(page.locator('.profile-info h1')).to_have_text('Unidentified #000002')
   expect(page.get_by_role('link',name='Private studies',exact=False).first).to_be_visible()
   record('Scoped selection, private temporary profile and album at 390px')
   go('review?section=temporary','Review inbox')
   expect(page.get_by_text('Unidentified #000002',exact=True)).to_be_visible()
   go('review?section=evidence','Review inbox')
   page.get_by_role('button',name='Use this name').click()
   expect(d.get_by_role('link',name='Review the original source')).to_have_attribute('href','https://example.org/collection')
   d.locator('[name=confirmed]').check()
   d.get_by_role('button',name='Save as draft').click()
   expect(page.locator('.profile-info h1')).to_have_text('Casey Example')
   expect(page.locator('.profile-info .badge')).to_have_text(['Draft','Private'])
   record('Source review and explicit name approval as a private draft')
   go('review','Review inbox')
   expect(page.locator('.review-row')).to_have_count(1)
   page.locator('#review-all').check()
   page.get_by_role('button',name='Organize',exact=True).click()
   d.locator('[name=destination]').select_option('existing')
   d.locator('[name=query]').fill('Studio Demo')
   expect(d.locator('[name=model_id] option')).to_have_count(2)
   d.locator('[name=model_id]').select_option('1')
   d.locator('[name=confirmed]').check()
   d.get_by_role('button',name='Save assignment').click()
   expect(page.locator('.profile-info h1')).to_have_text('Studio Demo')
   expect(page.get_by_role('link',name='Orchid study',exact=True).first).to_be_visible()
   go('review','Review inbox')
   expect(page.get_by_text('All caught up',exact=True)).to_be_visible()
   record('Target search, existing profile assignment and empty inbox')
   page.set_viewport_size({'width':1440,'height':1000})
   go('dashboard','Overview')
   assert page.locator('.toast').count() <= 3, 'Toast stack exceeds limit'
   while page.locator('.toast button').count(): page.locator('.toast button').first.click()
   if root: page.screenshot(path=str(root/'dashboard.png'),full_page=True,animations='disabled')
   page.set_viewport_size({'width':390,'height':844})
   if root: page.screenshot(path=str(root/'mobile.png'),full_page=True,animations='disabled')
   assert page.evaluate('document.documentElement.scrollWidth <= window.innerWidth'),'Mobile overflow'
   page.get_by_role('button',name='Open navigation').click();expect(page.locator('#sidebar')).to_have_class('sidebar open');page.locator('#sidebar').get_by_role('link',name='Media library',exact=True).click();expect(page.get_by_role('heading',name='Media library',exact=True)).to_be_visible();record('390px mobile layout and navigation')
   assert not errors,errors;assert not badresponses,badresponses;record('No browser exceptions or HTTP errors')
   legacy=context.new_page();legacy.goto(base,wait_until='networkidle')
   legacy.evaluate("""() => {
     const real = window.fetch.bind(window); window.legacyCalls=[];
     window.retryJob=id=>window.legacyCalls.push({retry:id});
     window.removeJob=id=>window.legacyCalls.push({remove:id});
     window.fetch=async(input,options={})=> {
       if(input==='/api/legacy-smoke') {
         window.legacyCalls.push({csrf:!!new Headers(options.headers).get('X-CSRF-Token'),credentials:options.credentials});
         return new Response('{"ok":true}',{status:200,headers:{'Content-Type':'application/json'}});
       }
       return real(input,options);
     };
   }""")
   legacy.add_script_tag(url=base+'/manager-static/legacy-auth.js')
   calls=legacy.evaluate("""async () => {
     await fetch('/api/legacy-smoke',{method:'POST',body:'{}'});
     for(const [key,value] of [['legacyRetry','12'],['legacyRemove','13'],['legacyRetry','bad']]) {
       const button=document.createElement('button');button.dataset[key]=value;document.body.append(button);button.click();button.remove();
     }
     return window.legacyCalls;
   }""")
   assert calls==[{'csrf':True,'credentials':'same-origin'},{'retry':12},{'remove':13}],calls
   legacy.close();record('Legacy CSRF session bridge and safe retry/remove delegation')
  except Exception:
   if root: page.screenshot(path=str(root/'failure.png'),full_page=True)
   print('FORM ERRORS',page.locator('.form-error').all_text_contents());print('BROWSER ERRORS',errors);print('HTTP ERRORS',badresponses);print('URL',page.url);raise
  finally: browser.close()
 server.shutdown()
print(json.dumps({'checks':checks,'count':len(checks)},indent=2))
