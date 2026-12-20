"""Reddit-specific offline parser, scope, robots and authorization checks."""
from types import SimpleNamespace
from unittest.mock import Mock
import pytest
from modelmanager import reddit_bulk as reddit, public_import as public, connectors, safe_http

ROOT = 'https://www.reddit.com/r/example/new/'
USER = 'https://www.reddit.com/user/alice/submitted/'
POST = 'https://www.reddit.com/r/example/comments/a1/hello/'
POST2 = 'https://www.reddit.com/r/example/comments/a2/other/'
PHOTO = 'https://i.redd.it/sample.jpg'
PHOTO2 = 'https://i.redd.it/other.png'
VIDEO = 'https://v.redd.it/a/DASH_720.mp4'

@pytest.mark.parametrize('source,expected', [('r/Example', ROOT), ('https://reddit.com/r/example/', ROOT), ('u/Alice', USER), ('/user/alice/', USER), (USER, USER)])
def test_normalize(source, expected):
    assert reddit.normalize_source(source) == expected

@pytest.mark.parametrize('source', ['https://reddit.com.evil.org/r/example/', 'https://www.reddit.com/r/example/comments/abc/', 'https://reddit.com/r/example/?token=secret', 'https://reddit.com/r/example/#secret', 'http://reddit.com/r/example/', 'https://reddit.com:443/r/example/', 'https://127.0.0.1/r/example/', 'https://reddit.com/r/../'])
def test_reject_source(source):
    with pytest.raises(ValueError): reddit.normalize_source(source)


def card(post, author, media='', title='Example'):
    return f'<shreddit-post permalink="{post}" author="{author}" post-title="{title}">{media}</shreddit-post>'


def context(root, **kw):
    return SimpleNamespace(payload=dict(url=root, reddit_agreement=True, rights_confirmed=True, kind='all', limit=10, max_pages=3) | kw, check=Mock())


def session(routes):
    seen=[]
    def request(url, max_bytes, **kwargs):
        seen.append(url)
        assert obj.target_check(url)
        return safe_http.Response(200, {'content-type':'text/html'}, routes[url].encode(), url)
    obj = SimpleNamespace(request=request, halted=False)
    return obj, seen


def test_listing_pagination_gallery_and_duplicate():
    next_page = ROOT + '?after=t3_a1'
    first = card(POST, 'alice', f'<img src="{PHOTO}"><img src="{PHOTO}"><img src="https://evil.org/x.jpg">')
    unrelated = card('/r/other/comments/a3/foo/', 'alice', f'<img src="{PHOTO2}">')
    s, seen = session({ROOT: first + unrelated + f'<a rel="next" href="{next_page}">Next</a>', next_page: card(POST2, 'alice'), POST2: card(POST2, 'alice', f'<a href="{PHOTO2}">Gallery</a><video src="{VIDEO}"></video>')})
    result = reddit.load(context(ROOT), s)
    assert [(i['url'],i['source_url']) for i in result['media']] == [(PHOTO,POST),(PHOTO2,POST2),(VIDEO,POST2)]
    assert seen == [ROOT,next_page,POST2]
    assert not s.target_check('https://evil.org/x.jpg')
    assert not s.target_check('https://www.reddit.com/api/secret')
    assert not s.target_check('https://i.redd.it/a.jpg?sig=secret')
    assert not any(i['name_hints'] for i in result['media'])


def test_user_scope_and_media_type():
    s, seen = session({USER:card(POST,'bob',f'<img src="{PHOTO2}">') + card(POST2,'alice',f'<img src="{PHOTO}"><video src="{VIDEO}"></video>')})
    assert [i['url'] for i in reddit.load(context(USER,kind='image'), s)['media']] == [PHOTO]
    assert seen == [USER]


def test_authorization_and_generic_import_fail_before_requests():
    s, seen = session({})
    with pytest.raises(ValueError): reddit.load(context(ROOT,reddit_agreement=False),s)
    with pytest.raises(ValueError): public.validate_source('web',ROOT)
    with pytest.raises(ValueError): public.validate_source('reddit',PHOTO)
    assert not seen


def test_strict_robots_ignores_global_override(monkeypatch):
    monkeypatch.setattr(connectors,'ignore_robots',lambda:True)
    fake=Mock(return_value=safe_http.Response(200,{},b'User-agent: *\nDisallow: /', ROOT+'/robots.txt'))
    assert connectors.RobotsPolicy(robots_fetch=fake).allowed(ROOT)
    assert not connectors.RobotsPolicy(robots_fetch=fake,strict=True).allowed(ROOT)
    fake.assert_called_once()


def test_noimageindex():
    with pytest.raises(ValueError): reddit._soup('<meta name="robots" content="noimageindex">')
