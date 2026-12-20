"""Exercise Eporner import on a real local server and a temporary SQLite catalog."""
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


from modelmanager.eporner_listing import page_url
from tests_v1.test_eporner_listing import capture

PROFILE = "https://www.eporner.com/pornstar/river-north/"
CARD = b'<a href="/pornstar/river-north/"><img alt="River North"></a>'
FIXTURES = {
    page_url(1): CARD + b'<a href="/pornstar/lake-east/">Lake East</a>',
    page_url(2): b'<h1>Temporary error</h1>',
    page_url(3): CARD + b'<a href="/pornstar/dawn-west/">Dawn West</a>',
    PROFILE: b'<h1>River North</h1><dl><dt>Height</dt><dd>175 cm</dd></dl>',
}


def simulate(url, method, headers, body, max_bytes, timeout):
    assert method == "GET" and not body
    assert not {"cookie", "authorization"}.intersection(key.lower() for key in headers)
    if url == "https://www.eporner.com/robots.txt":
        return safe_http.Response(404, {}, b"", url)
    return safe_http.Response(503 if url == page_url(2) else 200, {"content-type":"text/html"}, FIXTURES[url], url)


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


    page.goto(base + '/#/integrations')
    page.locator('main a[href="#/admin/eporner"]').first.click()
    expect(page.locator('#ep-live')).to_be_disabled()
    page.locator('#eporner [name=rights_confirmed]').check()
    layout('directory')
    for i in (1, 2, 3):
        expect(page.locator(f'.ep-pages a').nth(i-1)).to_have_attribute('href', page_url(i))
    page.locator('#ep-live').click()
    expect(page.locator('#ep-progress')).to_contain_text('2 of 3 pages read')
    expect(page.locator('#ep-alerts')).to_contain_text('Missing pages')
    expect(page.locator('#ep-summary')).to_contain_text('3 unique')
    expect(page.locator('[data-retry="2"]')).to_be_visible()
    page.locator('#ep-files').click()
    page.locator('#ep-file-2').set_input_files({
        'name':'page2.mhtml', 'mimeType':'multipart/related',
        'buffer':capture(page_url(2), CARD+b'<a href="/pornstar/ash-south/">Ash South</a>', 'quoted-printable')})
    page.locator('#ep-local').click()
    expect(page.locator('#ep-progress')).to_contain_text('3 of 3 pages read')
    expect(page.locator('#ep-summary')).to_contain_text('4 unique')
    expect(page.locator('#ep-count')).to_contain_text('4 selected')
    page.locator('#ep-clear').click()
    expect(page.locator('#ep-import')).to_be_disabled()
    page.locator('#ep-select-all').click()
    expect(page.locator('[data-pick]:checked')).to_have_count(4)
    layout('ready')
    page.locator('#eporner [name=capture]').check()
    page.locator('#ep-import').click()
    expect(page.locator('#ep-result')).to_contain_text('4 added')
    expect(page.locator('#ep-result')).to_contain_text('4 profile pages queued')
    layout('imported')
    assert jobs.run_once(app)
    page.goto(base+'/#/admin/shares?item=1')
    page.locator('[data-share=link]').click()
    form = page.locator('#dialog-form')
    expect(form).to_contain_text('River North')
    expect(form.locator('[value=height_cm]')).to_be_checked()
    form.locator('[name=confirmed]').check()
    form.locator('button[type=submit]').click()
    expect(page.locator('#dialog')).not_to_be_visible()
    page.get_by_role('link', name='Open model').click()
    expect(page.locator('main')).to_contain_text('175 cm')
    page.goto(base+'/#/admin/eporner')
    page.locator('#ep-files').click()
    page.locator('#ep-file-1').set_input_files({'name':'one.html','mimeType':'text/html','buffer':FIXTURES[page_url(1)]})
    page.locator('#eporner [name=rights_confirmed]').check()
    page.locator('#ep-local').click()
    expect(page.locator('#ep-summary')).to_contain_text('0 new')
    expect(page.locator('#ep-import')).to_be_disabled()
    assert req.get(api + '/models?tag=Eporner').json()['total'] == 4
    print('PASS public scan, failed page, offline MHTML replacement, selection, private import, worker, field review and rerun')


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
                page.on('response',lambda r: errors.append((r.url,r.status)) if r.status>=400 and not (r.status==400 and r.url.endswith("/eporner/scan")) else None)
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
        assert network.call_count==6, network.call_args_list
        print('PASS 320, 390, 768 and 1280 px. No offsite browser requests, unexpected worker calls or page errors.')


if __name__=='__main__':
    main()
