import os, tempfile, importlib, pytest

@pytest.fixture()
def env(monkeypatch):
    f = tempfile.mktemp(suffix=".db"); monkeypatch.setenv("CAPSULE_DB", f)
    import app as m; importlib.reload(m)
    t = {"now": 1_800_000_000}; m.now = lambda: t["now"]
    return m, m.app.test_client(), t

def make(client, t, offset=3600):
    r = client.post("/create", data={"title": "My <b>2027</b> capsule", "owner": "Dhanush", "unlock_at": t["now"] + offset})
    assert r.status_code == 302
    token = r.headers["Location"].rsplit("/", 1)[1]
    page = client.get(f"/m/{token}").get_data(as_text=True)
    slug = page.split("/c/")[1].split("<")[0]
    return token, slug

def test_notes_hidden_until_unlock_then_shown(env):
    m, c, t = env; token, slug = make(c, t)
    assert c.post(f"/c/{slug}/note", data={"author": "Sam", "body": "SECRET-HELLO"}).status_code == 200
    assert "SECRET-HELLO" not in c.get(f"/c/{slug}").get_data(as_text=True)      # public page
    assert "SECRET-HELLO" not in c.get(f"/m/{token}").get_data(as_text=True)     # owner page too
    t["now"] += 4000
    assert "SECRET-HELLO" in c.get(f"/c/{slug}").get_data(as_text=True)
    assert "SECRET-HELLO" in c.get(f"/m/{token}").get_data(as_text=True)

def test_no_new_notes_after_open(env):
    m, c, t = env; token, slug = make(c, t); t["now"] += 4000
    assert c.post(f"/c/{slug}/note", data={"body": "late"}).status_code == 403

def test_html_is_escaped(env):
    m, c, t = env; token, slug = make(c, t)
    c.post(f"/c/{slug}/note", data={"author": "<script>x</script>", "body": "<img src=x onerror=alert(1)>"}); t["now"] += 4000
    html = c.get(f"/c/{slug}").get_data(as_text=True)
    assert "<script>x</script>" not in html and "<img src=x" not in html and "&lt;img" in html
    assert "<b>2027</b>" not in html  # title escaped

def test_rate_limit(env):
    m, c, t = env; token, slug = make(c, t)
    codes = [c.post(f"/c/{slug}/note", data={"body": f"n{i}"}).status_code for i in range(7)]
    assert codes[:5] == [200] * 5 and codes[5:] == [429, 429]
    t["now"] += 700  # window passes
    assert c.post(f"/c/{slug}/note", data={"body": "again"}).status_code == 200

def test_rate_limit_is_per_visitor(env):
    m, c, t = env; token, slug = make(c, t)
    for i in range(5): c.post(f"/c/{slug}/note", data={"body": "x"}, headers={"X-Forwarded-For": "1.1.1.1"})
    assert c.post(f"/c/{slug}/note", data={"body": "x"}, headers={"X-Forwarded-For": "2.2.2.2"}).status_code == 200

def test_validation(env):
    m, c, t = env
    assert c.post("/create", data={"title": "x", "owner": "y", "unlock_at": t["now"] - 5}).status_code == 400
    assert c.post("/create", data={"title": "", "owner": "y", "unlock_at": t["now"] + 999}).status_code == 400
    assert c.post("/create", data={"title": "x", "owner": "y", "unlock_at": "abc"}).status_code == 400
    assert c.post("/create", data={"title": "x", "owner": "y", "unlock_at": t["now"] + 10 * 365 * 86400}).status_code == 400
    token, slug = make(c, t)
    assert c.post(f"/c/{slug}/note", data={"body": "   "}).status_code == 400
    assert c.get("/c/nope").status_code == 404

def test_owner_can_delete_only_after_open(env):
    m, c, t = env; token, slug = make(c, t)
    c.post(f"/c/{slug}/note", data={"body": "remove-me"})
    assert c.post(f"/m/{token}/delete/1").status_code == 403
    t["now"] += 4000
    assert c.post(f"/m/{token}/delete/1").status_code == 302
    assert "remove-me" not in c.get(f"/c/{slug}").get_data(as_text=True)

def test_wrong_token_and_other_capsules_notes_safe(env):
    m, c, t = env; tok1, s1 = make(c, t); tok2, s2 = make(c, t)
    c.post(f"/c/{s1}/note", data={"body": "mine"}); t["now"] += 4000
    assert c.post(f"/m/{tok2}/delete/1").status_code == 302   # wrong capsule: deletes nothing
    assert "mine" in c.get(f"/c/{s1}").get_data(as_text=True)
    assert c.get("/m/not-a-token").status_code == 404

def test_ip_not_stored(env):
    m, c, t = env; token, slug = make(c, t)
    c.post(f"/c/{slug}/note", data={"body": "x"}, headers={"X-Forwarded-For": "203.0.113.9"})
    import sqlite3; con = sqlite3.connect(os.environ["CAPSULE_DB"])
    assert "203.0.113.9" not in str(con.execute("SELECT * FROM rate").fetchall())
