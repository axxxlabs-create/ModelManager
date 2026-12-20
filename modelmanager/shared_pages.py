"""Administrator-only URL inbox, one-page archive and model review."""
from __future__ import annotations

import hashlib
import json
import re
import secrets

from flask import Blueprint, abort, current_app, jsonify, request
from sqlalchemy import func, or_, select, update

from .api import apply_model, body, choice, integer, text
from .auth import audit, current_user, rate_limit, require_admin
from .connectors import platform_for_url
from .db import database, set_setting, setting
from .import_inbox import require_space
from .models import Audit, Evidence, Job, Model, SharedPage, User, now
from .public_import import batch, validate_source

bp = Blueprint("shared_pages", __name__, url_prefix="/api/v1/admin/shares")
LIMIT = 3 * 1024 * 1024
RULES = "share_routes"
ACTIONS = ("profile", "inbox", "media", "bookmark")
FIELDS = ("bio", "measurements", "height_cm", "weight_kg", "appearance", "likes", "dislikes")


def _rules(db):
    return json.loads(setting(db, RULES, "[]"))


def _describe(item, job):
    return {
        "id": item.id, "url": item.url, "origin": item.origin, "action": item.action,
        "hint": item.hint, "rule": item.rule, "title": item.title, "candidate": item.candidate,
        "final_url": item.final_url, "model_id": item.model_id, "job_id": job.id,
        "status": job.status, "error": job.error, "created_at": item.created_at,
        "captured_at": item.captured_at, "size_bytes": item.size_bytes, "sha256": item.sha256,
        "encoding": item.encoding, "reviewed_at": item.reviewed_at,
    }


def enqueue_share(db, actor, text, *, origin="termux", action=None, saved=None):
    """Persist a route decision and its job atomically. Caller commits the transaction."""
    from .shared_routes import clean_share, route_url
    if actor.role != "administrator" or actor.status != "active":
        raise ValueError("An active administrator is required.")
    url = clean_share(text)
    # Serialize concurrent arrivals for the same admin before looking for a live job.
    # A guarded write works on SQLite where SELECT FOR UPDATE is ignored.
    guard = db.execute(update(User).where(
        User.id == actor.id, User.status == "active", User.role == "administrator",
        User.session_version == actor.session_version
    ).values(session_version=User.session_version, updated_at=User.updated_at)
      .execution_options(synchronize_session=False))
    if guard.rowcount != 1:
        raise ValueError("Administrator access has changed. Sign in again.")
    match = route_url(url, _rules(db))
    if action:
        if action not in ACTIONS:
            raise ValueError("Unknown share destination.")
        match.update(action=action, rule="Manual destination")
    action = match["action"]
    if saved is not None:
        if action not in ("profile", "inbox"):
            raise ValueError("Choose Profile review or Page inbox for a saved HTML file.")
        if not 0 < len(saved) <= LIMIT or b"\x00" in saved[:4096] or b"<" not in saved[:8192]:
            raise ValueError("Choose a readable HTML file up to 3 MiB.")
        origin = "file"
    else:
        # A second tap while the first share is active should open the same job.
        pending = db.execute(select(SharedPage, Job).join(Job).where(
            SharedPage.url == url, SharedPage.owner_id == actor.id,
            SharedPage.action == action, SharedPage.origin != "file",
            Job.status.in_(("queued", "running")), Job.cancel_requested.is_(False)
        ).order_by(SharedPage.id.desc()).limit(1).with_for_update()).first()
        if pending and pending[0].url == url:
            return _describe(*pending)
    # Also applies when the sender is a local service without a request context.
    recent = db.scalar(select(func.count()).select_from(SharedPage).where(
        SharedPage.owner_id == actor.id, SharedPage.created_at > now() - 3600))
    if recent >= 120:
        raise ValueError("The hourly limit of 120 shared URLs has been reached.")
    payload = {"rights_confirmed": True}
    kind = "shared_page"
    if action in ("bookmark", "media"):
        kind = "import"
        platform = platform_for_url(url)
        payload.update(url=url, platform=platform, mode="bookmark", download=False, model_id=None)
        if action == "media":
            payload.update(url=validate_source(platform, url), mode="public_media", download=True,
                           kind="all", limit=10, model_owner=None)
    job = Job(owner_id=actor.id, kind=kind)
    db.add(job)
    db.flush()
    item = SharedPage(owner_id=actor.id, job_id=job.id, url=url, origin=origin,
                      hint=match["hint"], rule=match["rule"], action=action, source=saved)
    db.add(item)
    db.flush()
    payload["shared_page_id"] = item.id
    job.payload = json.dumps(payload)
    db.add(Audit(actor_id=actor.id, action="share.receive", target_type="shared_page", target_id=item.id,
                 detail=f"{origin} · {action}"))
    return _describe(item, job)


def _encoding(raw, mime):
    # Never pass an arbitrary codec name from the page to Python.
    choices = {"utf8": "utf-8", "utf-8": "utf-8", "iso-8859-1": "cp1252", "latin1": "cp1252",
               "windows-1252": "cp1252", "windows-1251": "cp1251", "shift_jis": "shift_jis",
               "gb2312": "gb18030", "gbk": "gb18030", "gb18030": "gb18030", "big5": "big5",
               "euc-kr": "euc_kr", "euc-jp": "euc_jp", "iso-8859-2": "iso-8859-2"}
    if raw.startswith(b"\xef\xbb\xbf"):
        return "utf-8-sig"
    matches = re.findall(r"""charset\s*=\s*['"]?([\w-]+)""", mime.lower() + " " +
                         raw[:2048].decode("ascii", "ignore").lower())
    return next((choices[x] for x in matches if x in choices), "utf-8")


def capture(ctx):
    """Fetch or parse once outside the write lock. Commit bytes, facts and job together."""
    from .shared_extract import extract_profile
    from .shared_routes import clean_share, route_url
    from .jobs import Cancelled
    factory = ctx.app.extensions["mm_session"]
    with factory() as db:
        item = db.get(SharedPage, ctx.payload["shared_page_id"])
        if (not item or item.owner_id != ctx.owner_id or item.job_id != ctx.id
                or ctx.payload.get("rights_confirmed") is not True):
            raise Cancelled("The share is no longer available.")
        final = item.url
        raw = item.source if item.origin == "file" else None
    ctx.check(progress=10)
    require_space(ctx.app, LIMIT * 3)
    mime = ""
    if item.origin != "file":
        if item.origin == "eporner":
            from .eporner import read_profile
            response = read_profile(item.url, LIMIT)
        else:
            with batch() as client:
                response = client.request(item.url, LIMIT, durable=True)
        mime = response.headers.get("content-type", "")
        if mime.split(";")[0].strip().lower() not in ("text/html", "application/xhtml+xml"):
            raise ValueError("This URL did not return HTML. For a photo or video, choose Media library.")
        final, raw = clean_share(response.url), response.body
    if not raw or len(raw) > LIMIT:
        raise ValueError("Expected a nonempty HTML page up to 3 MiB.")
    ctx.check(progress=55)
    encoding = _encoding(raw, mime)
    hint, action, rule = item.hint, item.action, item.rule
    if final != item.url and not hint:
        redirected = route_url(final)
        hint = redirected["hint"]
        # Never escalate a redirect into a media download or a different custom action.
        if (action == "inbox" and not rule.startswith(("Rule ", "Manual"))
                and redirected["action"] == "profile"):
            action, rule = "profile", "Redirect · " + redirected["rule"]
    try:
        data = extract_profile(raw.decode(encoding, "replace"), final, hint)
        encoded = json.dumps(data, ensure_ascii=False)
        # Reject lone surrogates and excessively expanded extraction output.
        if len(encoded.encode("utf-8")) > LIMIT:
            raise ValueError("Over budget")
    except Exception as exc:
        ctx.app.logger.warning("Share %s extraction failed (%s)", item.id, type(exc).__name__)
        data = dict(fields={}, facts={}, links=[], images=[], title="", text="", canonical="",
                    warning="Automatic parsing failed. Review the saved HTML source.")
        encoded = json.dumps(data)
    with factory.begin() as db:
        ctx.check(transaction=db)
        target = db.get(SharedPage, item.id, with_for_update=True)
        if target is None or target.job_id != ctx.id:
            raise Cancelled("The share is no longer available.")
        target.final_url, target.source, target.encoding = final, raw, encoding
        target.sha256, target.size_bytes = hashlib.sha256(raw).hexdigest(), len(raw)
        target.hint, target.action, target.rule = hint, action, rule
        target.captured_at, target.extracted = now(), encoded
        target.title = data.get("title", "")[:500]
        target.candidate = data["fields"].get("display_name", "")[:120]
        result = {"shared_page_id": target.id, "fields": len(data["fields"]), "facts": len(data["facts"])}
        db.add(Audit(actor_id=ctx.owner_id, action="share.capture", target_type="shared_page", target_id=item.id))
        db.execute(update(Job).where(Job.id == ctx.id).values(
            status="succeeded", progress=100, result=json.dumps(result), error="", updated_at=now(),
            lease_token=None, lease_until=None))


def _entry(key):
    row = database().execute(select(SharedPage, Job).join(Job).where(SharedPage.id == key)).first()
    if not row:
        abort(404, "This shared URL is no longer available.")
    return row


@bp.get("/routes")
@require_admin
def routes():
    return jsonify(rules=_rules(database()))


@bp.put("/routes")
@require_admin
def set_routes():
    from .shared_routes import validate_rules
    rules = validate_rules(body().get("rules"))
    value = json.dumps(rules, ensure_ascii=False)
    if len(value.encode()) > 60000:
        abort(400, "Shorten the route list.")
    set_setting(database(), RULES, value)
    audit("share.routes", detail=f"{len(rules)} rules")
    database().commit()
    return jsonify(rules=rules)


@bp.post("/match")
@require_admin
def match_route():
    from .shared_routes import clean_share, route_url, validate_rules
    data = body()
    url = clean_share(data.get("url"))
    rules = validate_rules(data["rules"]) if "rules" in data else _rules(database())
    return jsonify(url=url, **route_url(url, rules))


@bp.post("")
@require_admin
def receive():
    rate_limit("share", 120, 3600, str(current_user().id))
    saved = None
    if request.mimetype == "multipart/form-data":
        data = request.form
        if request.content_length and request.content_length > LIMIT + 65536:
            abort(413, "Choose an HTML file up to 3 MiB.")
        if "file" not in request.files:
            abort(400, "Select an HTML file.")
        saved = request.files["file"].stream.read(LIMIT + 1)
        confirmed = data.get("rights_confirmed") == "1"
        require_space(current_app, LIMIT * 3)
    else:
        data = body()
        confirmed = data.get("rights_confirmed") is True
    if not confirmed:
        abort(400, "Confirm permission to save the submitted source.")
    action = choice(data.get("action", "auto"), ("auto", *ACTIONS))
    result = enqueue_share(database(), current_user(), data.get("url"), origin="web",
                           action=None if action == "auto" else action, saved=saved)
    database().commit()
    return jsonify(result), 202


@bp.get("")
@require_admin
def list_shares():
    page = integer(request.args.get("page", 1), 1, 100000)
    size = integer(request.args.get("per_page", 20), 1, 50)
    filters = []
    if request.args.get("action"):
        filters.append(SharedPage.action == choice(request.args["action"], ACTIONS))
    if request.args.get("model_id"):
        filters.append(SharedPage.model_id == integer(request.args["model_id"]))
    q = text(request.args.get("q", ""), 150)
    if q:
        filters.append(or_(*(field.contains(q, autoescape=True) for field in (
            SharedPage.title, SharedPage.candidate, SharedPage.hint, SharedPage.url, SharedPage.final_url))))
    total = database().scalar(select(func.count()).select_from(SharedPage).where(*filters))
    rows = database().execute(select(SharedPage, Job).join(Job).where(*filters)
                              .order_by(SharedPage.id.desc()).limit(size).offset((page-1)*size))
    return jsonify(items=[_describe(*row) for row in rows], page=page, total=total, per_page=size)


@bp.get("/<int:key>")
@require_admin
def detail(key):
    item, job = _entry(key)
    result = _describe(item, job)
    if item.captured_at:
        result["extracted"] = json.loads(item.extracted)
        if item.model_id:
            result["model_name"] = database().scalar(select(Model.name).where(Model.id == item.model_id))
    if item.action in ("bookmark", "media"):
        result["import_result"] = json.loads(job.result)
    return jsonify(result)


@bp.get("/<int:key>/<any(source,markup):view>")
@require_admin
def view_html(key, view):
    from .shared_extract import render_preview
    item, _ = _entry(key)
    if not item.captured_at:
        abort(404, "No HTML capture is available.")
    html = item.source.decode(item.encoding, "replace")
    if view == "markup":
        html = render_preview(html)
    # Both endpoints deliver inert JSON. The UI uses textContent for source
    # and a sandboxed, network-disabled srcdoc for the sanitized preview.
    response = jsonify(content=html)
    response.headers["Cross-Origin-Resource-Policy"] = "same-origin"
    return response


@bp.post("/<int:key>/apply")
@require_admin
def apply_capture(key):
    """Record the link, reviewed private fields and pending evidence in one commit."""
    from .review import destinations
    data = body()
    if data.get("confirmed") is not True:
        abort(400, "Check the source and confirm the profile belongs to this model.")
    selected = data.get("fields", [])
    if not isinstance(selected, list) or any(field not in FIELDS for field in selected):
        abort(400, "Choose fields from the extracted profile.")
    db = database()
    # Conditional write also serializes competing applies on SQLite.
    changed = db.execute(update(SharedPage).where(
        SharedPage.id == key, SharedPage.captured_at.is_not(None), SharedPage.reviewed_at.is_(None)
    ).values(reviewed_at=now()))
    if changed.rowcount != 1:
        abort(409, "This page is unavailable or has already been linked. Refresh and check it.")
    item = db.get(SharedPage, key)
    facts = json.loads(item.extracted)["fields"]
    if any(field not in facts for field in selected):
        abort(400, "One or more fields are absent from the capture.")
    new = data.get("model_id") in (None, "")
    if item.origin == "eporner" and (new or integer(data["model_id"]) != item.model_id):
        abort(409, "This page is already assigned to its imported draft.")
    if new:
        name = text(data.get("name"), 120, True)
        slug = re.sub("[^a-z0-9]+", "-", name.lower()).strip("-") or "model"
        model = Model(name=name, slug=slug + "-" + secrets.token_hex(5),
                      owner_id=current_user().id, status="draft", visibility="private")
        db.add(model)
        db.flush()
        audit("model.create", "model", model.id)
    else:
        model = db.scalar(select(Model).where(Model.id == integer(data["model_id"]),
                                              *destinations()).with_for_update())
        if not model:
            abort(409, "Choose an active profile with an active owner and no withdrawn permission.")
    patch = {field: facts[field] for field in selected if getattr(model, field) in ("", None)}
    if patch and model.visibility != "private":
        abort(409, "For a public profile, clear the selected fields to save evidence only.")
    if patch:
        apply_model(model, patch)
    item.model_id = model.id
    # All supported fields are kept as pending assertions, including conflicting
    # values. Site-specific facts and the original HTML stay private to admins.
    existing = set(db.execute(select(Evidence.field, Evidence.value).where(
        Evidence.model_id == model.id, Evidence.source_url == item.final_url)))
    count = 0
    for key_name, value in facts.items():
        if key_name not in (*FIELDS, "display_name") or not value:
            continue
        field = "name" if key_name == "display_name" else key_name
        if (field, str(value)) in existing:
            continue
        db.add(Evidence(model_id=model.id, actor_id=current_user().id, field=field, value=str(value),
                        source_url=item.final_url, note=f"Shared URL #{item.id} · Pending verification"))
        count += 1
    audit("share.link", "shared_page", item.id, f"Model {model.id} · {len(patch)} fields · {count} observations")
    db.commit()
    return jsonify(model_id=model.id, applied=sorted(patch), evidence=count)


@bp.delete("/<int:key>")
@require_admin
def discard(key):
    db = database()
    item, job = _entry(key)
    if job.status in ("running", "queued"):
        abort(409, "Cancel the active job first.")
    # Do not allow a later retry to reactivate an import after its share is deleted.
    changed = db.execute(update(Job).where(Job.id == job.id, Job.status == job.status)
                         .values(payload="{}", kind="removed_share", result="{}", error=""))
    if changed.rowcount != 1:
        abort(409, "Job state changed. Refresh and try again.")
    db.delete(item)
    audit("share.delete", "shared_page", key)
    db.commit()
    return jsonify(removed=True)
