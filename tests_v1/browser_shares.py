"""Chromium coverage for Android-size administration and private source isolation."""
import argparse
from pathlib import Path
import logging
import secrets
import sys
import tempfile
from threading import Thread
from unittest.mock import patch

from playwright.sync_api import expect, sync_playwright
from werkzeug.serving import make_server

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from modelmanager import create_app, jobs, safe_http

URL = 'https://studio.example.org/roster/river_ash/'
HTML = """<!doctype html><title>River Ash | Studio</title>
<script>top.location='https://tracking.example.org'</script>
<main><h1 onclick="window.bad=true">River Ash</h1>
<p class="bio">Studio artist &amp; photographer.</p>
<img src="//tracking.example.org/x.png">
<dl><dt>Height</dt><dd>171 cm</dd><dt>Preferred lens</dt><dd>Petal</dd></dl>
<iframe src="https://tracking.example.org"></iframe></main>"""


def simulate(url, method, headers, body, max_bytes, timeout):
    assert method == "GET" and not body
    assert not {"cookie", "authorization"}.intersection(key.lower() for key in headers)
    if url == "https://studio.example.org/robots.txt":
        return safe_http.Response(404, {}, b"", url)
    assert url == URL, url
    return safe_http.Response(200, {"content-type":"text/html"}, HTML.encode(), url)


def exercise(app, page, base, directory):
    req = page.request
    api = base + '/api/v1'
    token = (Path(app.config["DATA_DIR"]) / "setup-token.txt").read_text().strip()
    created = req.post(api+'/setup',data=dict(username='studio_admin',password=secrets.token_hex(20),token=token),
                       headers={'X-CSRF-Token': req.get(api+'/session').json()['csrf']})
    assert created.ok, created.text()
    def layout(name):
        for width in (320, 390, 768, 1280):
            page.set_viewport_size({'width':width,'height':844})
            assert page.evaluate('document.documentElement.scrollWidth <= innerWidth'), (name,width)
            if directory and width in (390,1280):
                page.screenshot(path=directory/f'{name}-{width}.png',animations='disabled')
        page.set_viewport_size({'width':390,'height':844})

    def action(key):
        return page.locator(f'[data-share="{key}"]').first
    def submit(form):
        form.locator('button[type=submit]').click()

    page.goto(base+'/#/admin/shares')
    expect(page.locator('h1')).to_have_text('Shared URLs')
    layout('inbox')
    page.get_by_role('link',name='Routing rules').click()
    action('add').click()
    page.locator('[name=domain]').fill('studio.example.org')
    page.locator('[name=path]').fill('/roster/{name}/**')
    page.locator('#share-try input').fill(URL)
    submit(page.locator('#share-try'))
    expect(page.locator('#share-try output')).to_contain_text('river ash')
    layout('routes')
    submit(page.locator('#share-rules'))
    action('receive').click()
    form=page.locator('#dialog-form')
    form.locator('[name=url]').fill('Look here '+URL)
    expect(form.locator('output')).to_contain_text('Profile review')
    form.locator('[name=rights_confirmed]').check()
    layout('add')
    submit(form)
    expect(page.locator('main')).to_contain_text('Waiting for the worker')
    assert jobs.run_once(app)
    expect(page.locator('main')).to_contain_text('Preferred lens',timeout=10000)
    layout('details')
    page.get_by_role('link',name='Markup',exact=True).click()
    frame=page.frame_locator('iframe')
    expect(frame.locator('h1')).to_have_text('River Ash')
    assert page.locator('iframe').get_attribute('sandbox') == ''
    expect(frame.locator('img,script,iframe,[onclick],a,form')).to_have_count(0)
    layout('markup')
    page.get_by_role('link',name='HTML source',exact=True).click()
    expect(page.locator('#share-source')).to_have_text(HTML)
    assert page.locator('#share-source').text_content() == HTML
    expect(page.locator('#share-source script')).to_have_count(0)
    layout('source')
    page.get_by_role('link',name='Details',exact=True).click()
    action('link').click()
    form.locator('[name=confirmed]').check()
    layout('link')
    submit(form)
    page.get_by_role('link',name='Open model').click()
    expect(page.locator('main')).to_contain_text('171 cm')
    page.get_by_role('link',name='Shared pages').click()
    expect(page.locator('.share-entry')).to_have_count(1)
    layout('linked')
    action('html').click()
    form.locator('[name=url]').fill(URL)
    form.locator('input[type=file]').set_input_files({'name':'source.html','mimeType':'text/html','buffer':HTML.encode()})
    form.locator('[name=rights_confirmed]').check()
    submit(form)
    expect(page.locator('main')).to_contain_text('Waiting for the worker')
    assert jobs.run_once(app)
    action('link').click()
    form.locator('[name=mode]').select_option('existing')
    expect(form.locator('[name=model_id] option')).to_have_count(2)
    form.locator('[name=model_id]').select_option('1')
    expect(form.locator('.field-help')).to_contain_text('Only blank')
    expect(form.locator('[value=height_cm]')).to_be_disabled()
    form.locator('[name=confirmed]').check()
    submit(form)
    expect(page.get_by_role('link',name='Open model')).to_be_visible()
    action('discard').click()
    submit(form)
    expect(page.locator('.share-entry')).to_have_count(1)
    print("PASS route editing, URL and file intake, model creation and linking, removal, inert markup and exact source")


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--browser-executable')
    parser.add_argument('--screenshots',type=Path)
    args=parser.parse_args()
    if args.screenshots:
        args.screenshots.mkdir(exist_ok=True,parents=True)
    logging.getLogger('werkzeug').setLevel(logging.ERROR)
    errors=[]
    with (tempfile.TemporaryDirectory() as folder,
          patch('modelmanager.load_environment'),
          patch.object(safe_http,'_one_request',side_effect=simulate) as network):
        app=create_app(dict(DATA_DIR=folder,TESTING=True,INCLUDE_LEGACY=False,
                            DATABASE_URL='sqlite:///'+str(Path(folder)/'test.db'),SESSION_COOKIE_SECURE=False))
        server=make_server('127.0.0.1',0,app,threaded=True)
        base=f'http://127.0.0.1:{server.server_port}'
        Thread(target=server.serve_forever,daemon=True).start()
        def local(route):
            if route.request.url.startswith(base+'/'):
                route.continue_()
            else:
                errors.append(route.request.url)
                route.abort()
        try:
            with sync_playwright() as pw:
                browser=pw.chromium.launch(executable_path=args.browser_executable)
                page=browser.new_page(viewport={'width':390,'height':844})
                page.set_default_timeout(10000)
                page.context.route('**/*',local)
                page.on('pageerror',lambda err: errors.append(str(err)))
                page.on('response',lambda r: errors.append((r.url,r.status)) if r.status>=400 else None)
                try:
                    exercise(app,page,base,args.screenshots)
                except Exception:
                    print(errors, page.locator('body').inner_text()[-1200:])
                    raise
                browser.close()
        finally:
            server.shutdown()
            server.server_close()
            app.extensions['mm_engine'].dispose()
        assert not errors,errors
        assert network.call_count==2
        print('PASS 320, 390, 768 and 1280 px. No offsite browser requests, unexpected worker calls or page errors.')


if __name__=='__main__':
    main()
