"""Exercise the actual default combined server in an isolated process."""
import os
from pathlib import Path
import subprocess
import sys


def test_default_combined_server_protects_legacy_routes(tmp_path):
    program = r'''
from pathlib import Path
from modelmanager import create_app
app = create_app()
client = app.test_client()
assert client.get('/').status_code == 200
assert client.get('/legacy').status_code == 401
assert client.get('/api/status').status_code == 401
assert client.get('/api/local/1').status_code == 401
session = client.get('/api/v1/session').json
token = (Path(app.config['DATA_DIR'])/'setup-token.txt').read_text().strip()
result = client.post('/api/v1/setup', json={'username':'release_admin','password':'release test password long enough','token':token}, headers={'X-CSRF-Token':session['csrf']})
assert result.status_code == 201, result.json
assert client.get('/legacy').status_code == 200
assert b'public_media' in client.get('/legacy').data and b'id="tt-legacy" hidden' in client.get('/legacy').data
assert b'/manager-static/legacy-auth.js' in client.get('/legacy').data
assert b'/manager-static/legacy-auth.js' in client.get('/search').data
assert client.get('/cms').status_code == 302
assert client.get('/cms').headers['Location'] == '/#/models'
assert client.get('/api/cms/session').status_code == 410
assert client.post('/api/jobs/crawl',data={'url':'https://example.com'}).status_code == 403
assert client.get('/api/health').status_code == 200
assert client.post('/api/tiktok/queue',json={},headers={'X-CSRF-Token':result.json['csrf']}).status_code == 403
print('Combined release entry point and legacy access boundaries passed')
'''
    env = os.environ.copy()
    for key in ('MM_DATABASE_URL','MM_SECRET_KEY','MM_TRUST_PROXY','MM_COOKIE_SECURE','MM_ENABLE_LEGACY_SOCIAL'):
        env.pop(key, None)
    env.update(MM_DATA_DIR=str(tmp_path),IMAGESPIDER_DATA_DIR=str(tmp_path),MM_ENABLE_LEGACY='1', MM_ENABLE_LEGACY_SOCIAL='1', MM_ENABLE_PROVIDER_APIS='0')
    result = subprocess.run([sys.executable,'-c',program],cwd=Path(__file__).resolve().parents[1],env=env,capture_output=True,text=True,timeout=30)
    assert result.returncode == 0, result.stdout+'\n'+result.stderr
