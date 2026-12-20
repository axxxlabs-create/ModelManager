import ast
import hashlib
import hmac
import secrets
import sqlite3
from pathlib import Path

CMS = Path(__file__).resolve().parents[1] / "app" / "cms.py"

def load_schema_and_password_helpers():
    tree = ast.parse(CMS.read_text(encoding="utf-8"))
    schema = None
    selected = []
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and t.id == "SCHEMA" for t in node.targets):
            schema = ast.literal_eval(node.value)
        if isinstance(node, ast.FunctionDef) and node.name in {"_password_hash", "_password_verify"}:
            selected.append(node)
    assert schema
    namespace = {"hashlib": hashlib, "hmac": hmac, "secrets": secrets}
    exec(compile(ast.Module(body=selected, type_ignores=[]), str(CMS), "exec"), namespace)
    return schema, namespace

def test_password_hash_is_salted_and_verifies():
    _, ns = load_schema_and_password_helpers()
    one = ns["_password_hash"]("a long test password")
    two = ns["_password_hash"]("a long test password")
    assert one != two
    assert ns["_password_verify"](one, "a long test password")
    assert not ns["_password_verify"](one, "wrong password")

def test_cms_schema_is_additive_and_enforces_roles_and_visibility():
    schema, _ = load_schema_and_password_helpers()
    db = sqlite3.connect(":memory:")
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys=ON")
    db.execute("CREATE TABLE images(id INTEGER PRIMARY KEY)")
    db.execute("CREATE TABLE videos(id INTEGER PRIMARY KEY)")
    db.executescript(schema)
    now = 1700000000
    db.execute("INSERT INTO cms_users(username,password_hash,role,created_at,updated_at) VALUES(?,?,?,?,?)",
               ("admin","not-a-real-password-hash","administrator",now,now))
    uid = db.execute("SELECT id FROM cms_users").fetchone()[0]
    db.execute("INSERT INTO cms_profiles(user_id,display_name,created_at,updated_at) VALUES(?,?,?,?)",
               (uid,"Test Model",now,now))
    db.execute("INSERT INTO images(id) VALUES(1)")
    db.execute("INSERT INTO cms_galleries(owner_id,slug,title,visibility,created_at,updated_at) VALUES(?,?,?,?,?,?)",
               (uid,"private-set","Private set","private",now,now))
    gid = db.execute("SELECT id FROM cms_galleries").fetchone()[0]
    db.execute("INSERT INTO cms_gallery_items(gallery_id,media_type,media_id,created_at) VALUES(?,?,?,?)",
               (gid,"image",1,now))
    db.execute("INSERT INTO cms_face_candidates(owner_id,candidate_code,created_at,updated_at) VALUES(?,?,?,?)",
               (uid,"Candidate-ABC123",now,now))
    cid = db.execute("SELECT id FROM cms_face_candidates").fetchone()[0]
    db.execute("INSERT INTO cms_face_candidate_media(candidate_id,image_id) VALUES(?,?)",(cid,1))
    assert db.execute("PRAGMA foreign_key_check").fetchall() == []
    try:
        db.execute("INSERT INTO cms_galleries(owner_id,slug,title,visibility,created_at,updated_at) VALUES(?,?,?,?,?,?)",
                   (uid,"bad","Bad","world",now,now))
    except sqlite3.IntegrityError:
        pass
    else:
        raise AssertionError("invalid gallery visibility accepted")
    assert db.execute("SELECT COUNT(*) FROM images").fetchone()[0] == 1
    assert db.execute("SELECT COUNT(*) FROM cms_gallery_items").fetchone()[0] == 1

def test_identity_claim_requires_consent_flag_and_private_default():
    schema, _ = load_schema_and_password_helpers()
    db=sqlite3.connect(":memory:")
    db.execute("PRAGMA foreign_keys=ON")
    db.execute("CREATE TABLE images(id INTEGER PRIMARY KEY)")
    db.execute("CREATE TABLE videos(id INTEGER PRIMARY KEY)")
    db.executescript(schema)
    now=1700000000
    db.execute("INSERT INTO cms_users(username,password_hash,created_at,updated_at) VALUES('owner','x',?,?)",(now,now))
    uid=db.execute("SELECT id FROM cms_users").fetchone()[0]
    db.execute("INSERT INTO cms_face_candidates(owner_id,candidate_code,created_at,updated_at) VALUES(?,?,?,?)",(uid,"Candidate-123456",now,now))
    cid=db.execute("SELECT id FROM cms_face_candidates").fetchone()[0]
    db.execute("""INSERT INTO cms_identity_claims(candidate_id,claimant_id,proposed_label,consent_basis,consent_confirmed,
                  adult_subject_confirmed,public_display_confirmed,evidence_text,created_at,updated_at)
                  VALUES(?,?,?,?,1,1,0,?,?,?)""",
               (cid,uid,"User supplied label","Documented consent","Evidence reference",now,now))
    row=db.execute("SELECT visibility,status,consent_confirmed,adult_subject_confirmed,public_display_confirmed FROM cms_identity_claims").fetchone()
    assert tuple(row)==("private","pending",1,1,0)


def test_request_body_limit_allows_bodyless_reads_and_bounds_mutations():
    tree = ast.parse(CMS.read_text(encoding="utf-8"))
    node = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "_body_limit_error")
    namespace = {"MAX_BODY": 16 * 1024}
    exec(compile(ast.Module(body=[node], type_ignores=[]), str(CMS), "exec"), namespace)
    check = namespace["_body_limit_error"]
    assert check("GET", None) is None
    assert check("HEAD", None) is None
    assert check("POST", None) == ("Content-Length is required for this CMS mutation", 411)
    assert check("PUT", None) == ("Content-Length is required for this CMS mutation", 411)
    assert check("PATCH", None) == ("Content-Length is required for this CMS mutation", 411)
    assert check("DELETE", None) is None
    assert check("DELETE", 0) is None
    assert check("POST", 0) is None
    assert check("PATCH", 16 * 1024) is None
    assert check("DELETE", 16 * 1024 + 1) == ("Request body is too large", 413)
