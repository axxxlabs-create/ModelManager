"""Directory imports through the CMS, SQLite and queue using fictional profiles."""
from concurrent.futures import ThreadPoolExecutor
import io
import json
from threading import Barrier

from sqlalchemy import select

from modelmanager import jobs
from modelmanager.models import Evidence, Job, Media, Model, SharedPage, User
from tests_v1.test_facebook_jobs import BASE, HEADERS, login, respond, studio
from tests_v1.test_shared_pages import workspace

API = BASE + "/admin/eporner"
ROOT = "https://www.eporner.com"
ROBOTS = ROOT + "/robots.txt"
FILTERS = ("age_max=32&height_max=79.57885866&bust_max=47&waist_max=28&hips_max=36"
           "&cup%5B0%5D=BB&cup%5B1%5D=C&cup%5B2%5D=D&cup%5B3%5D=DD&ethnicity=Caucasian"
           "&eye%5B0%5D=Black&eye%5B1%5D=Blue&eye%5B2%5D=Green&eye%5B3%5D=Grey&unit=in")
PAGES = [f"{ROOT}/pornstar-list/female/{n}/?{FILTERS}" for n in (1, 2, 3)]
PROFILE = ROOT + "/pornstar/river-north/"
CARD = b'<a href="/pornstar/river-north/">River North</a>'


def scan(client, number, **options):
    return client.post(API + "/scan", headers=HEADERS,
                       json={"number": number, "rights_confirmed": True, **options})


def offline(client, html=CARD, **options):
    return client.post(API + "/scan", headers=HEADERS, data={
        "number": "1", "rights_confirmed": "1",
        "file": (io.BytesIO(html), "directory.html"), **options})


def save(client, tokens, **options):
    return client.post(API + "/import", headers=HEADERS,
                       json={"tokens": tokens, "confirmed": True, **options})


def test_exact_three_pages_preview_then_add_once_without_provider_or_media(workspace, monkeypatch):
    app, admin, factory = workspace
    links = [CARD, CARD + b'<a href="/pornstar/river-east/">River North</a>',
             b'<a href="/pornstar/lake-west/">Lake West</a>']
    calls = respond(monkeypatch, {url: (200, "text/html", html) for url, html in zip(PAGES, links)})
    pages = admin.get(API).json["pages"]
    assert [(p["number"], p["url"]) for p in pages] == list(enumerate(PAGES, 1))
    assert not calls
    tokens = []
    for number, count in enumerate((1, 2, 1), 1):
        result = scan(admin, number)
        assert result.status_code == 200, result.json
        assert result.json["number"] == number and len(result.json["rows"]) == count
        tokens.extend(r["token"] for r in result.json["rows"])
    assert calls[0] == ROBOTS and [url for url in calls if url != ROBOTS] == PAGES
    with factory() as db:
        assert db.scalar(select(Model).where(Model.owner_id == 4)) is None
    calls.clear()
    result = save(admin, tokens)
    assert result.status_code in (200, 201), result.json
    assert len(result.json["created"]) == 3 and result.json["queued"] == 0
    retry = save(admin, tokens)
    assert not retry.json["created"] and len(retry.json["existing"]) == 3
    assert not calls
    with factory() as db:
        models = db.scalars(select(Model).where(Model.owner_id == 4)).all()
        assert sorted(m.name for m in models) == ["Lake West", "River North", "River North"]
        assert db.scalar(select(Job)) is None and db.scalar(select(Media)) is None
        for model in models:
            assert (model.visibility, model.status, model.consent_status) == ("private", "draft", "unconfirmed")
            assert not model.adult_confirmed and not model.biometric_consent
            link = json.loads(model.links_json)[0]["url"]
            assert link in {record["url"] for record in result.json["created"]}
            evidence = db.scalars(select(Evidence).where(Evidence.model_id == model.id)).one()
            assert (evidence.field, evidence.value, evidence.status) == ("name", model.name, "pending")
            assert evidence.source_url and evidence.actor_id == 4
            assert app.test_client().get(BASE + f"/models/{model.id}").status_code == 404


def test_only_exact_source_deduplicates_and_existing_data_stays_intact(workspace):
    _, admin, factory = workspace
    with factory.begin() as db:
        db.get(Model, 1).name = "River North"
        db.get(Model, 2).links_json = json.dumps([{"label": "Original", "url":
                                                 "https://eporner.com/pornstar/lake-west?ref=test"}])
    rows = offline(admin, CARD + b'<a href="/pornstar/lake-west/">Lake West</a>').json["rows"]
    rows = {row["name"]: row for row in rows}
    assert rows["River North"]["existing_id"] is None and 1 in rows["River North"]["similar_ids"]
    assert rows["Lake West"]["existing_id"] == 2
    result = save(admin, [rows["River North"]["token"]], capture=False)
    new_id = result.json["created"][0]["id"]
    assert new_id != 1 and offline(admin).json["rows"][0]["existing_id"] == new_id
    with factory() as db:
        assert db.get(Model, 1).links_json == "[]" and db.get(Model, 2).name == "Studio 2"


def test_admin_csrf_permission_and_actor_bound_batch(workspace):
    app, admin, factory = workspace
    assert app.test_client().get(API).status_code == 401
    for uid in (1, 3):
        client = login(app, uid)
        assert client.get(API).status_code == offline(client).status_code == 403
        assert save(client, ["fake"]).status_code == 403
    for endpoint in ("/scan", "/import"):
        assert admin.post(API + endpoint, json={}).status_code == 403
    assert scan(admin, 1, rights_confirmed=False).status_code == 400
    assert offline(admin, rights_confirmed="0").status_code == 400
    for invalid in (0, 4, True, "https://example.org/"):
        assert scan(admin, invalid).status_code == 400
    token = offline(admin).json["rows"][0]["token"]
    assert save(admin, [token], confirmed=False).status_code == 400
    assert save(admin, [token, "tampered" + token], capture=True).status_code == 400
    with factory.begin() as db:
        db.add(User(id=5, username="other_admin", role="administrator", password_hash="unused"))
    assert save(login(app, 5), [token]).status_code in (400, 403)
    with factory() as db:
        assert db.scalar(select(Model).where(Model.id > 3)) is None
        assert db.scalar(select(Job)) is None


def test_blocked_scan_then_offline_fallback_and_optional_profile_job(workspace, monkeypatch):
    app, admin, factory = workspace
    routes = {ROBOTS: (200, "text/plain", b"User-agent: *\nDisallow: /")}
    calls = respond(monkeypatch, routes)
    result = scan(admin, 1)
    assert 400 <= result.status_code < 500 and "robots" in result.json["error"].lower()
    assert calls == [ROBOTS]
    calls.clear()
    token = offline(admin).json["rows"][0]["token"]
    result = save(admin, [token], capture=True)
    assert len(result.json["created"]) == result.json["queued"] == 1
    assert not calls
    with factory() as db:
        page = db.scalars(select(SharedPage)).one()
        assert page.url == PROFILE and page.action == "profile"
        assert db.get(Job, page.job_id).status == "queued"
    routes.clear()
    routes[PROFILE] = (200, "text/html", b"<h1>River North</h1>")
    assert jobs.run_once(app) and calls == [ROBOTS, PROFILE]
    with factory() as db:
        assert db.get(Job, page.job_id).status == "succeeded"
        assert db.get(SharedPage, page.id).source == routes[PROFILE][2]


def test_two_admins_import_one_profile_concurrently(workspace):
    app, admin, factory = workspace
    with factory.begin() as db:
        db.add(User(id=5, username="second_admin", role="administrator", password_hash="unused"))
    clients = [admin, login(app, 5)]
    tokens = [offline(c).json["rows"][0]["token"] for c in clients]
    barrier = Barrier(2, timeout=5)

    def commit(i):
        barrier.wait()
        return save(clients[i], [tokens[i]])

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(commit, range(2)))
    assert all(r.status_code in (200, 201) for r in results)
    assert sum(len(r.json["created"]) for r in results) == 1
    assert sum(len(r.json["existing"]) for r in results) == 1
    with factory() as db:
        assert len(db.scalars(select(Model).where(Model.id > 3)).all()) == 1


def test_maximum_three_page_batch_and_archive_quota_are_independent(workspace):
    _, admin, factory = workspace
    selected = []
    for page in (1, 2, 3):
        html = ''.join(f'<a href="/pornstar/demo-{page}-{n}/">Fictional Model Number {page}-{n}</a>'
                       for n in range(500))
        result = offline(admin, html.encode(), number=str(page))
        assert result.status_code == 200, result.json
        selected.extend(row["token"] for row in result.json["rows"])
    assert len(selected) == 1500
    assert save(admin, selected + [selected[0]]).status_code == 400
    result = save(admin, selected, capture=True)
    assert result.status_code == 200, result.json
    assert len(result.json['created']) == 1500 and result.json["queued"] == 120
    assert '1380' in result.json['warning']
    assert admin.get(BASE + '/models?tag=Eporner').json['total'] == 1500
    with factory() as db:
        assert len(list(db.scalars(select(SharedPage.id)))) == 120
        assert len(list(db.scalars(select(Evidence.id)))) == 1500
    again = save(admin, selected, capture=True).json
    assert len(again["existing"]) == 1500 and again["queued"] == 0 and not again["created"]


def test_review_only_fills_own_draft_and_preserves_existing_values(workspace, monkeypatch):
    app, admin, factory = workspace
    token = offline(admin).json['rows'][0]['token']
    draft = save(admin, [token], capture=True).json['created'][0]['id']
    with factory.begin() as db:
        db.get(Model, draft).bio = 'Edited in the CMS'
    sample = b'<h1>River North</h1><p class="bio">Alternate.</p><dl><dt>Height</dt><dd>179 cm</dd></dl>'
    respond(monkeypatch, {PROFILE: (200, 'text/html', sample)})
    assert jobs.run_once(app)
    item = admin.get(BASE + '/admin/shares?model_id=' + str(draft)).json['items'][0]
    assert item['status'] == 'succeeded' and item['model_id'] == draft
    route = BASE + f"/admin/shares/{item['id']}/apply"
    for invalid in ({'model_id': 1}, {'name': 'Duplicate'}):
        assert admin.post(route, headers=HEADERS, json={'confirmed': True, **invalid}).status_code == 409
    payload = dict(model_id=draft, confirmed=True, fields=['bio', 'height_cm'])
    result = admin.post(route, headers=HEADERS, json=payload)
    assert result.status_code == 200, result.json
    assert result.json['applied'] == ['height_cm']
    assert admin.post(route, headers=HEADERS, json=payload).status_code == 409
    with factory() as db:
        assert db.get(Model, draft).bio == 'Edited in the CMS'
        assert db.get(Model, draft).height_cm == 179
        assert db.get(Model, 1).height_cm is None


def test_revocation_before_worker_does_not_request_profile(workspace):
    app, admin, factory = workspace
    token = offline(admin).json['rows'][0]['token']
    draft = save(admin, [token], capture=True).json['created'][0]['id']
    with factory.begin() as db:
        db.get(Model, draft).consent_status = 'revoked'
    assert jobs.run_once(app)
    with factory() as db:
        assert db.scalar(select(Job.status)) == 'cancelled'
    assert save(admin, [token]).json['existing'][0]['id'] == draft


def test_redirect_must_retain_filters_and_origin(workspace, monkeypatch):
    from modelmanager import safe_http
    _, admin, _ = workspace
    calls = []
    target = [PAGES[0].split('?')[0]]

    def fetch(url, *args):
        calls.append(url)
        if url == ROBOTS:
            return safe_http.Response(404, {}, b'', url)
        assert url == PAGES[0]
        return safe_http.Response(302, {'location': target[0]}, b'', url)

    monkeypatch.setattr(safe_http, '_one_request', fetch)
    for url in (target[0], PAGES[1], PAGES[0].replace('www.eporner.com', 'example.org')):
        target[0] = url
        assert scan(admin, 1).status_code == 400
    assert calls == [ROBOTS] + [PAGES[0]] * 3
