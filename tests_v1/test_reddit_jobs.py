"""Full CMS integration checks using authorized synthetic Reddit responses."""
from modelmanager import jobs
from tests_v1.test_facebook_jobs import studio, login, post, latest, picture, rows, respond

ROOT = 'https://www.reddit.com/r/example/new/'
POST = 'https://www.reddit.com/r/example/comments/a1/sample/'
PHOTO = 'https://i.redd.it/example.png'


def submit(client, **kw):
    return post(client, '/imports/reddit', **dict({'sources':['r/example'], 'rights_confirmed':True,
        'reddit_agreement':True, 'model_id':1}, **kw))


def test_permissions_worker_and_deduplication(studio, monkeypatch):
    app, client = studio
    markup = f'<shreddit-post permalink="{POST}" author="sample" post-title="Example"><img src="{PHOTO}"></shreddit-post>'
    seen = respond(monkeypatch, {ROOT:(200,'text/html',markup.encode()), PHOTO:(200,'image/png',picture())})
    assert submit(client, reddit_agreement=False).status_code == 400
    assert submit(client, rights_confirmed=False).status_code == 400
    assert submit(client, model_id=2).status_code == 403
    assert submit(login(app,3), model_id=None).status_code == 403
    assert not seen
    res = submit(client, sources=['r/example','https://reddit.com/r/example/'])
    assert res.status_code == 202 and len(res.json['jobs']) == 1 and not seen
    assert jobs.run_once(app)
    first = latest(client)
    assert first['reddit_bulk'] and first['reddit_source'] == ROOT
    assert first['status'] == 'succeeded' and first['result']['created'] == 1, first
    item, = rows(client)
    assert item['source_platform'] == 'reddit' and item['source_url'] == POST and item['visibility'] == 'private'
    assert not item['biometric_consent'] and not item['name_hints']
    assert submit(client).status_code == 202 and jobs.run_once(app)
    assert latest(client)['result']['skipped'] == 1


def test_robots_denial(studio, monkeypatch):
    app, client = studio
    seen = respond(monkeypatch, {'https://www.reddit.com/robots.txt':(200,'text/plain',b'User-agent: *\nDisallow: /')})
    assert submit(client).status_code == 202 and jobs.run_once(app)
    assert latest(client)['status'] == 'failed'
    assert seen == ['https://www.reddit.com/robots.txt']
    assert not rows(client)
