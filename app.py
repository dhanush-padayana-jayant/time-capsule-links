"""Time-capsule links: make a capsule, share the link, friends leave notes, everything opens on a date."""
import hashlib, os, secrets, sqlite3, time
from datetime import datetime, timezone
from flask import Flask, abort, g, redirect, render_template_string, request, url_for

DB = os.environ.get("CAPSULE_DB", os.path.join(os.path.dirname(__file__), "capsules.db"))
SALT = os.environ.get("CAPSULE_SALT", "change-me-in-production")
MAX_NOTES = 200          # per capsule
MAX_NOTE_LEN = 500
RATE_LIMIT, RATE_WINDOW = 5, 600   # 5 notes per 10 minutes per visitor per capsule
now = lambda: int(time.time())     # replaced in tests

app = Flask(__name__)

def db():
    if "db" not in g:
        g.db = sqlite3.connect(DB); g.db.row_factory = sqlite3.Row
    return g.db

@app.teardown_appcontext
def close(_):
    d = g.pop("db", None)
    if d: d.close()

def init():
    with sqlite3.connect(DB) as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS capsules(id INTEGER PRIMARY KEY, slug TEXT UNIQUE, token TEXT UNIQUE,
            title TEXT, owner TEXT, unlock_at INTEGER, created_at INTEGER);
        CREATE TABLE IF NOT EXISTS notes(id INTEGER PRIMARY KEY, capsule_id INTEGER, author TEXT, body TEXT, created_at INTEGER);
        CREATE TABLE IF NOT EXISTS rate(capsule_id INTEGER, visitor TEXT, at INTEGER);
        """)

def visitor_hash(capsule_id):
    ip = request.headers.get("X-Forwarded-For", request.remote_addr or "").split(",")[0].strip()
    return hashlib.sha256(f"{SALT}|{capsule_id}|{ip}".encode()).hexdigest()  # the IP itself is never stored

def get_capsule(slug):
    c = db().execute("SELECT * FROM capsules WHERE slug=?", (slug,)).fetchone()
    return c or abort(404)

STYLE = """<style>body{font-family:system-ui,Arial;background:#0e1730;color:#eef2ff;margin:0;padding:20px;display:flex;justify-content:center}
.w{max-width:560px;width:100%}.card{background:#172a55;border-radius:16px;padding:20px;margin:14px 0}h1{margin:.2em 0}
input,textarea,button{box-sizing:border-box;font:inherit;width:100%;padding:12px;border-radius:10px;border:1px solid #33497f;background:#0e1a3a;color:#eef2ff;margin-top:8px}
button{background:#ffcf4a;color:#1a1a1a;font-weight:700;border:0;cursor:pointer}.m{color:#a9b8e0;font-size:14px}.n{border-top:1px solid #2c4278;padding:10px 0}
.big{font-size:34px;font-weight:800;text-align:center;margin:8px 0}.err{background:#5a1f2a;padding:10px;border-radius:10px}code{word-break:break-all}</style>"""
def page(body, title="Time Capsule"):
    return render_template_string("<!doctype html><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'><title>{{t}}</title>" + STYLE + "<div class=w>" + body + "</div>", t=title)

@app.route("/")
def home():
    return page("""<h1>⏳ Time Capsule Link</h1><p class=m>Make a capsule, share the link, and friends leave notes you cannot read until the date you pick.</p>
<form class=card method=post action=/create><label>Capsule title</label><input name=title maxlength=80 required placeholder="Dhanush's 2027 capsule">
<label>Your name</label><input name=owner maxlength=40 required><label>Opens on</label><input type=datetime-local id=dt required>
<input type=hidden name=unlock_at id=ts><button>Create capsule</button></form>
<script>dt.onchange=()=>ts.value=Math.floor(new Date(dt.value).getTime()/1000);dt.oninput=dt.onchange;</script>
<p class=m>Notes stay hidden from everyone, including you, until the open date. After it opens you can delete notes you do not want shown.</p>""")

@app.post("/create")
def create():
    title, owner = request.form.get("title", "").strip()[:80], request.form.get("owner", "").strip()[:40]
    try: unlock = int(request.form.get("unlock_at", ""))
    except ValueError: return page("<div class=err>Pick a valid open date.</div><a href=/>Back</a>"), 400
    if not title or not owner: return page("<div class=err>Title and name are required.</div><a href=/>Back</a>"), 400
    if unlock <= now() + 60: return page("<div class=err>The open date must be in the future.</div><a href=/>Back</a>"), 400
    if unlock > now() + 5 * 365 * 86400: return page("<div class=err>Pick a date within 5 years.</div><a href=/>Back</a>"), 400
    slug, token = secrets.token_urlsafe(6).replace("_", "x").replace("-", "y"), secrets.token_urlsafe(18)
    db().execute("INSERT INTO capsules(slug,token,title,owner,unlock_at,created_at) VALUES(?,?,?,?,?,?)", (slug, token, title, owner, unlock, now())); db().commit()
    return redirect(url_for("manage", token=token))

@app.route("/m/<token>")
def manage(token):
    c = db().execute("SELECT * FROM capsules WHERE token=?", (token,)).fetchone() or abort(404)
    n = db().execute("SELECT COUNT(*) FROM notes WHERE capsule_id=?", (c["id"],)).fetchone()[0]
    link = request.host_url.rstrip("/") + url_for("view", slug=c["slug"])
    opened = now() >= c["unlock_at"]
    body = f"<h1>{{{{c.title}}}}</h1><div class=card><b>Share this link</b><p><code>{{{{link}}}}</code></p><p class=m>{n} note(s) so far.</p></div>"
    body += "<div class=card><b>Keep this private page</b><p class=m>It is the only way to manage your capsule. Save the address.</p></div>"
    if opened:
        notes = db().execute("SELECT * FROM notes WHERE capsule_id=? ORDER BY id", (c["id"],)).fetchall()
        body += "<div class=card><b>Notes</b>{% for n in notes %}<div class=n><b>{{n.author or 'Anonymous'}}</b><br>{{n.body}}<form method=post action='/m/{{tok}}/delete/{{n.id}}'><button>Delete</button></form></div>{% else %}<p class=m>No notes.</p>{% endfor %}</div>"
    return render_template_string("<!doctype html><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'><title>Manage</title>" + STYLE + "<div class=w>" + body + "</div>", c=c, link=link, notes=notes if opened else [], tok=token)

@app.post("/m/<token>/delete/<int:nid>")
def delete(token, nid):
    c = db().execute("SELECT * FROM capsules WHERE token=?", (token,)).fetchone() or abort(404)
    if now() < c["unlock_at"]: abort(403)
    db().execute("DELETE FROM notes WHERE id=? AND capsule_id=?", (nid, c["id"])); db().commit()
    return redirect(url_for("manage", token=token))

@app.route("/c/<slug>")
def view(slug):
    c = get_capsule(slug)
    n = db().execute("SELECT COUNT(*) FROM notes WHERE capsule_id=?", (c["id"],)).fetchone()[0]
    opened = now() >= c["unlock_at"]
    when = datetime.fromtimestamp(c["unlock_at"], timezone.utc).strftime("%d %b %Y %H:%M UTC")
    notes = db().execute("SELECT author, body FROM notes WHERE capsule_id=? ORDER BY id", (c["id"],)).fetchall() if opened else []
    tpl = """<h1>{{c.title}}</h1><p class=m>A time capsule by {{c.owner}} &middot; {{n}} note(s)</p>
{% if opened %}<div class=card><b>This capsule is open</b>{% for x in notes %}<div class=n><b>{{x.author or 'Anonymous'}}</b><br>{{x.body}}</div>{% else %}<p class=m>Nobody left a note.</p>{% endfor %}</div>
{% else %}<div class=card><div class=big id=cd data-t="{{c.unlock_at}}">...</div><p class=m style=text-align:center>Opens {{when}} <span id=loc></span></p></div>
<form class=card method=post action="/c/{{c.slug}}/note"><b>Leave a note</b><p class=m>Nobody can read it until the capsule opens. Be kind.</p>
<input name=author maxlength=40 placeholder="Your name (optional)"><textarea name=body maxlength=500 rows=4 required placeholder="Write something for {{c.owner}}"></textarea><button>Add to capsule</button></form>
<script>const t=+cd.dataset.t;loc.textContent="("+new Date(t*1000).toLocaleString()+" your time)";setInterval(()=>{let s=Math.max(0,t-Math.floor(Date.now()/1000)),d=Math.floor(s/86400);s%=86400;cd.textContent=d+"d "+String(Math.floor(s/3600)).padStart(2,"0")+":"+String(Math.floor(s%3600/60)).padStart(2,"0")+":"+String(s%60).padStart(2,"0")},500)</script>{% endif %}
<p class=m><a style=color:#ffcf4a href=/>Make your own capsule</a></p>"""
    return render_template_string("<!doctype html><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'><title>{{c.title}}</title>" + STYLE + "<div class=w>" + tpl + "</div>", c=c, n=n, opened=opened, when=when, notes=notes)

@app.post("/c/<slug>/note")
def add_note(slug):
    c = get_capsule(slug)
    if now() >= c["unlock_at"]: return page("<div class=err>This capsule is already open.</div>"), 403
    body, author = request.form.get("body", "").strip()[:MAX_NOTE_LEN], request.form.get("author", "").strip()[:40]
    if not body: return page("<div class=err>Write something first.</div>"), 400
    if db().execute("SELECT COUNT(*) FROM notes WHERE capsule_id=?", (c["id"],)).fetchone()[0] >= MAX_NOTES:
        return page("<div class=err>This capsule is full.</div>"), 409
    v = visitor_hash(c["id"])
    db().execute("DELETE FROM rate WHERE at < ?", (now() - RATE_WINDOW,))
    if db().execute("SELECT COUNT(*) FROM rate WHERE capsule_id=? AND visitor=?", (c["id"], v)).fetchone()[0] >= RATE_LIMIT:
        return page("<div class=err>Too many notes. Try again in a few minutes.</div>"), 429
    db().execute("INSERT INTO rate VALUES(?,?,?)", (c["id"], v, now()))
    db().execute("INSERT INTO notes(capsule_id,author,body,created_at) VALUES(?,?,?,?)", (c["id"], author, body, now())); db().commit()
    return page(f"<div class=card><h1>Added ✔</h1><p class=m>Your note is sealed until the capsule opens.</p><a style='color:#ffcf4a' href='/c/{slug}'>Back</a></div>")

init()
if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5000)))
