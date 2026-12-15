import os, re, json, uuid, sqlite3, hmac, time, urllib.request
from functools import wraps
from flask import (Flask, g, render_template, request, redirect, url_for,
                   session, flash, abort, send_from_directory)
from markupsafe import Markup, escape
from PIL import Image, ImageOps
from render import render, media_html

HOST, PORT = "0.0.0.0", 6817
BASE = os.path.dirname(os.path.abspath(__file__))
UPLOADS = os.path.join(BASE, "uploads")
DB = os.path.join(BASE, "data.db")
MAX_TEXT = 400_000                    # max characters per Markdown field
MAX_VIDEO = 25 * 1024 * 1024          # max size of one uploaded video
VID_EXT = {"mp4", "webm", "m4v"}
COLORS = [("red", "Red"), ("green", "Green"), ("blue", "Blue"), ("purple", "Purple"),
          ("orange", "Orange"), ("cyan", "Cyan"), ("gray", "Gray")]
DEFAULTS = {"site_name": "XCT", "tagline": "Hand-picked open-source tools with direct download links.",
            "telegram": "", "instagram": "", "youtube": "", "tiktok": "", "discord": "", "x": "", "facebook": ""}


def load_env():
    """Read KEY=VALUE lines from .env (no extra package needed)."""
    p = os.path.join(BASE, ".env")
    if os.path.exists(p):
        for line in open(p, encoding="utf-8-sig"):
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


load_env()
ADMIN_USER = os.environ.get("ADMIN_USER", "").strip()
ADMIN_PASS = os.environ.get("ADMIN_PASSWORD", "")
if not ADMIN_USER or not ADMIN_PASS:
    raise SystemExit("Set ADMIN_USER and ADMIN_PASSWORD in the .env file (see .env.example).")


def same(a, b):
    return hmac.compare_digest(str(a or "").encode(), str(b or "").encode())


def secret():
    if os.environ.get("SECRET_KEY"):
        return os.environ["SECRET_KEY"]
    p = os.path.join(BASE, "secret.key")
    if not os.path.exists(p):
        with open(p, "w") as f:
            f.write(uuid.uuid4().hex + uuid.uuid4().hex)
    return open(p).read()


app = Flask(__name__)
app.secret_key = secret()
app.config.update(MAX_CONTENT_LENGTH=64 * 1024 * 1024,
                  SESSION_COOKIE_SAMESITE="Lax", SESSION_COOKIE_HTTPONLY=True)
os.makedirs(UPLOADS, exist_ok=True)


def db():
    if "db" not in g:
        g.db = sqlite3.connect(DB)
        g.db.row_factory = sqlite3.Row
    return g.db


@app.teardown_appcontext
def close(_):
    d = g.pop("db", None)
    if d:
        d.close()


with sqlite3.connect(DB) as c:
    c.execute("""CREATE TABLE IF NOT EXISTS posts(
        id INTEGER PRIMARY KEY, title TEXT, summary TEXT, body TEXT,
        image TEXT, buttons TEXT DEFAULT '[]', created TEXT DEFAULT CURRENT_TIMESTAMP)""")
    if "sections" not in [r[1] for r in c.execute("PRAGMA table_info(posts)")]:
        c.execute("ALTER TABLE posts ADD COLUMN sections TEXT DEFAULT '[]'")
    if "dir" not in [r[1] for r in c.execute("PRAGMA table_info(posts)")]:
        c.execute("ALTER TABLE posts ADD COLUMN dir TEXT DEFAULT 'auto'")
    c.execute("CREATE TABLE IF NOT EXISTS settings(k TEXT PRIMARY KEY, v TEXT)")
    c.execute("""CREATE TABLE IF NOT EXISTS categories(
        id INTEGER PRIMARY KEY, name TEXT UNIQUE)""")
    c.execute("""CREATE TABLE IF NOT EXISTS login_blocks(
        key TEXT PRIMARY KEY, fails INTEGER NOT NULL DEFAULT 0,
        first_fail REAL, blocked_until REAL, bans INTEGER NOT NULL DEFAULT 0)""")
    if "category_id" not in [r[1] for r in c.execute("PRAGMA table_info(posts)")]:
        c.execute("ALTER TABLE posts ADD COLUMN category_id INTEGER")


def settings():
    s = dict(DEFAULTS)
    s.update({r["k"]: r["v"] for r in db().execute("SELECT k,v FROM settings")})
    return s


def categories():
    return db().execute("SELECT * FROM categories ORDER BY name").fetchall()


@app.context_processor
def inject():
    s = settings()
    return {"s": s, "site": s["site_name"], "colors": COLORS, "cats": categories()}


@app.template_filter("md")
def md(t, prefix="", d="auto"):
    return Markup(render(t or "", prefix, d))


def jl(t):
    try:
        return json.loads(t or "[]")
    except ValueError:
        return []


app.template_filter("btns")(jl)
app.template_filter("secs")(jl)
app.template_filter("media")(lambda u: Markup(media_html(u or "")))


def admin_only(f):
    @wraps(f)
    def w(*a, **k):
        if not session.get("admin"):
            return redirect(url_for("login"))
        return f(*a, **k)
    return w


def rm(path):
    if path and path.startswith("/uploads/"):
        try:
            os.remove(os.path.join(UPLOADS, os.path.basename(path)))
        except OSError:
            pass


def local_files(image, sections_json):
    out = {image} if image else set()
    out |= {s.get("media", "") for s in jl(sections_json)}
    return {x for x in out if x and x.startswith("/uploads/")}


def save_image(up, cover=False):
    """Cover: fitted inside 1280x720 (16:9) with dark padding, never cropped.
    Other images: max 1600px. Always stored as small WebP."""
    try:
        im = ImageOps.exif_transpose(Image.open(up.stream))
        if cover:
            im = ImageOps.pad(im.convert("RGB"), (1280, 720), color=(10, 10, 12))
        else:
            im.thumbnail((1600, 1600))
            im = im.convert("RGBA" if im.mode in ("RGBA", "LA", "P") else "RGB")
        name = uuid.uuid4().hex + ".webp"
        im.save(os.path.join(UPLOADS, name), "WEBP", quality=78)
        return "/uploads/" + name
    except Exception:
        return None


def save_media(up):
    ext = up.filename.rsplit(".", 1)[-1].lower() if "." in up.filename else ""
    if ext in VID_EXT:
        name = uuid.uuid4().hex + "." + ext
        path = os.path.join(UPLOADS, name)
        up.save(path)
        if os.path.getsize(path) > MAX_VIDEO:
            os.remove(path)
            raise ValueError("Video is too large (max %d MB). Use a link instead." % (MAX_VIDEO // 1048576))
        return "/uploads/" + name
    url = save_image(up)
    if not url:
        raise ValueError("Unsupported or invalid file (use an image, MP4 or WebM).")
    return url


@app.errorhandler(413)
def too_big(_):
    return "Upload too large. Go back and use smaller files or links.", 413


@app.route("/")
def index():
    q = request.args.get("q", "").strip()
    sql, args = "SELECT * FROM posts", ()
    if q:
        sql += " WHERE title LIKE ? OR summary LIKE ?"
        args = (f"%{q}%", f"%{q}%")
    posts = db().execute(sql + " ORDER BY id DESC", args).fetchall()
    cats = db().execute("SELECT * FROM categories ORDER BY name").fetchall()
    cat_ids = {c["id"] for c in cats}
    # A category only shows once it has at least one (matching) tool.
    grouped = [(c, [p for p in posts if p["category_id"] == c["id"]]) for c in cats]
    grouped = [(c, ps) for c, ps in grouped if ps]
    other = [p for p in posts if not p["category_id"] or p["category_id"] not in cat_ids]
    return render_template("index.html", grouped=grouped, other=other, q=q)


@app.route("/tool/<int:pid>")
def tool(pid):
    p = db().execute("SELECT * FROM posts WHERE id=?", (pid,)).fetchone()
    if not p:
        abort(404)
    cat = db().execute("SELECT * FROM categories WHERE id=?", (p["category_id"],)).fetchone() if p["category_id"] else None
    return render_template("post.html", p=p, cat=cat)


@app.route("/favicon.ico")
def favicon():
    return send_from_directory(os.path.join(BASE, "static"), "favicon.ico",
                               mimetype="image/vnd.microsoft.icon")


@app.route("/uploads/<path:f>")
def uploads(f):
    r = send_from_directory(UPLOADS, f)   # supports Range requests (video seeking)
    r.headers["Cache-Control"] = "public, max-age=2592000"
    return r


# --- brute-force protection for /admin/login ---
# xct.codes sits behind Cloudflare (its 521s prove it), so the real client IP
# arrives in CF-Connecting-IP. X-Forwarded-For is the fallback, then the peer.
# A ban blocks one IP after 5 wrong passwords in 15 minutes (first ban 30 min,
# doubling after each ban, up to 24 h), and blocks one username after 20 wrong
# passwords from any IPs. A correct login clears both counters. To unblock
# manually: sqlite3 data.db "DELETE FROM login_blocks;"
LOGIN_FAIL_WINDOW = 15 * 60
LOGIN_IP_MAX_FAILS = 5
LOGIN_USER_MAX_FAILS = 20
LOGIN_BAN_BASE = 30 * 60
LOGIN_BAN_MAX = 24 * 60 * 60


def client_ip():
    cf = (request.headers.get("CF-Connecting-IP") or "").strip()
    if cf:
        return cf
    xff = (request.headers.get("X-Forwarded-For") or "").split(",")[0].strip()
    return xff or request.remote_addr or "unknown"


def _block_row(key):
    return db().execute("SELECT * FROM login_blocks WHERE key=?", (key,)).fetchone()


def _block_check(key):
    """Return the ban end time if this key is currently banned, else None."""
    row = _block_row(key)
    if not row:
        return None
    now = time.time()
    if row["blocked_until"] and row["blocked_until"] > now:
        return row["blocked_until"]
    if row["first_fail"] and now - row["first_fail"] > LOGIN_FAIL_WINDOW:
        db().execute("DELETE FROM login_blocks WHERE key=?", (key,))
        db().commit()
    return None


def _block_fail(key, max_fails):
    """Record one failed attempt. Return the ban end time if a ban starts."""
    now = time.time()
    row = _block_row(key)
    if not row or row["first_fail"] is None:
        db().execute(
            "INSERT OR REPLACE INTO login_blocks(key, fails, first_fail, blocked_until, bans)"
            " VALUES(?,?,?,NULL,?)",
            (key, 1, now, row["bans"] if row else 0))
        db().commit()
        return None
    fails = row["fails"] + 1
    if fails >= max_fails:
        bans = row["bans"] + 1
        until = now + min(LOGIN_BAN_BASE * (2 ** (bans - 1)), LOGIN_BAN_MAX)
        db().execute(
            "UPDATE login_blocks SET fails=0, first_fail=NULL, blocked_until=?, bans=? WHERE key=?",
            (until, bans, key))
        db().commit()
        return until
    db().execute("UPDATE login_blocks SET fails=? WHERE key=?", (fails, key))
    db().commit()
    return None


def _block_clear(key):
    db().execute("DELETE FROM login_blocks WHERE key=?", (key,))
    db().commit()


# --- Telegram alerts for admin login events (optional, v2.2) ---
# Set TELEGRAM_BOT_TOKEN + TELEGRAM_ALERT_CHAT_ID in .env to enable.
# Never sends the attempted password — only IP, username, time and counts.
# Alerts are throttled to 1 per IP per 5 minutes; ban alerts always go out.
# If Telegram is unreachable the login flow is unaffected.
_ALERT_LAST = {}


def telegram_alert(text, ip=None, force=False):
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    chat = os.environ.get("TELEGRAM_ALERT_CHAT_ID", "").strip()
    if not token or not chat:
        return False
    if ip:
        now = time.time()
        if not force and now - _ALERT_LAST.get(ip, 0) < 300:
            return False
        _ALERT_LAST[ip] = now
    try:
        data = json.dumps({"chat_id": chat, "text": text}).encode()
        req = urllib.request.Request(
            "https://api.telegram.org/bot" + token + "/sendMessage",
            data=data, headers={"Content-Type": "application/json"}, method="POST")
        with urllib.request.urlopen(req, timeout=5) as resp:
            return resp.status == 200
    except Exception as e:
        print(f"[security] telegram alert failed: {e}", flush=True)
        return False


@app.route("/admin/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        u = request.form.get("u", "")
        p = request.form.get("p", "")
        ip = client_ip()
        ua = (request.headers.get("User-Agent") or "-")[:100]
        ts = time.strftime("%Y-%m-%d %H:%M", time.gmtime())
        keys = [("ip", "ip:" + ip)]
        if u:
            keys.append(("user", "user:" + u))
        now = time.time()
        for _, key in keys:
            until = _block_check(key)
            if until:
                telegram_alert(
                    f"⚠️ محاولة دخول أثناء الحظر — XCT Hub\nIP: {ip}\nالمستخدم: {u}\nالوقت: {ts} UTC",
                    ip=ip)
                mins = max(1, int((until - now) // 60))
                flash(f"Too many failed login attempts. Try again in {mins} minutes.")
                return render_template("login.html"), 429
        if same(u, ADMIN_USER) & same(p, ADMIN_PASS):
            for _, key in keys:
                _block_clear(key)
            session["admin"] = True
            telegram_alert(
                f"✅ دخول ناجح إلى لوحة XCT\nIP: {ip}\nالمستخدم: {u}\nالوقت: {ts} UTC\n"
                f"إلا ما كنتش نتا، بدل كلمة السر فورا.")
            return redirect(url_for("admin"))
        until = None
        banned_kind = None
        for kind, key in keys:
            limit = LOGIN_IP_MAX_FAILS if kind == "ip" else LOGIN_USER_MAX_FAILS
            hit = _block_fail(key, limit)
            if hit:
                until = hit
                banned_kind = kind
                print(f"[security] admin login banned {key} until "
                      f"{time.strftime('%Y-%m-%d %H:%M:%S', time.gmtime(hit))} UTC", flush=True)
        if until:
            mins = max(1, int((until - now) // 60))
            what = f"IP {ip}" if banned_kind == "ip" else f"المستخدم {u}"
            total = LOGIN_IP_MAX_FAILS if banned_kind == "ip" else LOGIN_USER_MAX_FAILS
            telegram_alert(
                f"🚫 حظر دخول — XCT Hub\n{what} محظور حتى "
                f"{time.strftime('%Y-%m-%d %H:%M', time.gmtime(until))} UTC ({mins} دقيقة)\n"
                f"المستخدم: {u}\nعدد المحاولات: {total}", ip=ip, force=True)
            flash(f"Too many failed login attempts. Try again in {mins} minutes.")
            return render_template("login.html"), 429
        row = _block_row("ip:" + ip)
        n = row["fails"] if row else 1
        telegram_alert(
            f"⚠️ محاولة دخول فاشلة — XCT Hub\nIP: {ip}\nالمستخدم: {u}\n"
            f"المحاولة رقم {n} من {LOGIN_IP_MAX_FAILS}\nالوقت: {ts} UTC\nالمتصفح: {ua}",
            ip=ip)
        print(f"[security] failed admin login from {ip}", flush=True)
        flash("Incorrect username or password")
    return render_template("login.html")


@app.route("/admin/logout")
def logout():
    session.clear()
    return redirect("/")


@app.route("/admin")
@admin_only
def admin():
    used = sum(e.stat().st_size for e in os.scandir(UPLOADS) if e.is_file()) / 1048576
    return render_template("admin.html", used=round(used, 1),
                           posts=db().execute("SELECT * FROM posts ORDER BY id DESC").fetchall())


@app.route("/admin/preview", methods=["POST"])
@admin_only
def preview():
    return render(request.form.get("text", "")[:MAX_TEXT], "", request.form.get("dir", "auto"))


@app.route("/admin/settings", methods=["GET", "POST"])
@admin_only
def admin_settings():
    if request.method == "POST":
        for k in DEFAULTS:
            v = request.form.get(k, "").strip()
            if k not in ("site_name", "tagline") and v and not v.startswith(("http://", "https://")):
                v = ""
            db().execute("INSERT OR REPLACE INTO settings(k,v) VALUES(?,?)", (k, v))
        db().commit()
        flash("Settings saved")
        return redirect(url_for("admin"))
    return render_template("settings.html")


@app.route("/admin/categories", methods=["GET", "POST"])
@admin_only
def admin_categories():
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        if name:
            try:
                db().execute("INSERT INTO categories(name) VALUES(?)", (name,))
                db().commit()
            except sqlite3.IntegrityError:
                flash("A category with that name already exists")
        return redirect(url_for("admin_categories"))
    cats = db().execute("""SELECT *, (SELECT COUNT(*) FROM posts
                           WHERE category_id=categories.id) AS n
                           FROM categories ORDER BY name""").fetchall()
    return render_template("categories.html", cats=cats)


@app.route("/admin/categories/<int:cid>/edit", methods=["POST"])
@admin_only
def admin_category_edit(cid):
    name = request.form.get("name", "").strip()
    if name:
        try:
            db().execute("UPDATE categories SET name=? WHERE id=?", (name, cid))
            db().commit()
        except sqlite3.IntegrityError:
            flash("A category with that name already exists")
    return redirect(url_for("admin_categories"))


@app.route("/admin/categories/<int:cid>/delete", methods=["POST"])
@admin_only
def admin_category_delete(cid):
    # Tools keep existing — they just become uncategorized.
    db().execute("UPDATE posts SET category_id=NULL WHERE category_id=?", (cid,))
    db().execute("DELETE FROM categories WHERE id=?", (cid,))
    db().commit()
    return redirect(url_for("admin_categories"))


def save(pid=None):
    f, files, d = request.form, request.files, db()
    old = d.execute("SELECT image,sections FROM posts WHERE id=?", (pid,)).fetchone() if pid else None
    created = []                                   # new files, removed again if saving fails
    try:
        if len(f.get("body", "")) > MAX_TEXT or any(len(x) > MAX_TEXT for x in f.getlist("sb")):
            raise ValueError("Text is too long (max 400 KB per field).")
        image = f.get("image_url", "").strip()
        if not image.startswith(("http://", "https://")):
            image = "" if f.get("rm_cover") else (old["image"] if old else "")
        up = files.get("image")
        if up and up.filename:
            image = save_image(up, cover=True)
            if not image:
                raise ValueError("Invalid cover image.")
            created.append(image)
        secs = []
        ts, bs, ms, fs = f.getlist("st"), f.getlist("sb"), f.getlist("sm"), files.getlist("sf")
        for i in range(len(ts)):
            m = ms[i].strip() if i < len(ms) else ""
            u = fs[i] if i < len(fs) else None
            if u and u.filename:
                m = save_media(u)
                created.append(m)
            elif not m.startswith(("http://", "https://", "/uploads/")):
                m = ""
            b = bs[i] if i < len(bs) else ""
            if ts[i].strip() or b.strip() or m:
                secs.append({"title": ts[i].strip(), "body": b, "media": m})
    except ValueError as e:
        for u in created:
            rm(u)
        flash(str(e))
        return None
    valid = {k for k, _ in COLORS}
    buttons = [{"label": l.strip(), "url": u.strip(), "color": c if c in valid else "red"}
               for l, u, c in zip(f.getlist("bl"), f.getlist("bu"), f.getlist("bc"))
               if l.strip() and u.strip().startswith(("http://", "https://"))]
    sj = json.dumps(secs, ensure_ascii=False)
    try:
        cat = int(f.get("category_id") or 0) or None
    except ValueError:
        cat = None
    if cat is not None and not d.execute("SELECT 1 FROM categories WHERE id=?", (cat,)).fetchone():
        cat = None
    vals = (f["title"], f.get("summary", ""), f.get("body", ""), image,
            json.dumps(buttons, ensure_ascii=False), sj, f.get("dir") if f.get("dir") in ("ltr", "rtl") else "auto", cat)
    if pid:
        d.execute("UPDATE posts SET title=?,summary=?,body=?,image=?,buttons=?,sections=?,dir=?,category_id=? WHERE id=?", vals + (pid,))
        for x in local_files(old["image"], old["sections"]) - local_files(image, sj):
            rm(x)
    else:
        pid = d.execute("INSERT INTO posts(title,summary,body,image,buttons,sections,dir,category_id) VALUES(?,?,?,?,?,?,?,?)", vals).lastrowid
    d.commit()
    return pid


@app.route("/admin/new", methods=["GET", "POST"])
@admin_only
def new():
    if request.method == "POST" and save():
        flash("Published")
        return redirect(url_for("admin"))
    return render_template("edit.html", p=None)


@app.route("/admin/edit/<int:pid>", methods=["GET", "POST"])
@admin_only
def edit(pid):
    p = db().execute("SELECT * FROM posts WHERE id=?", (pid,)).fetchone()
    if not p:
        abort(404)
    if request.method == "POST" and save(pid):
        flash("Saved")
        return redirect(url_for("admin"))
    return render_template("edit.html", p=p)


@app.route("/admin/delete/<int:pid>", methods=["POST"])
@admin_only
def delete(pid):
    p = db().execute("SELECT image,sections FROM posts WHERE id=?", (pid,)).fetchone()
    if p:
        for x in local_files(p["image"], p["sections"]):
            rm(x)
    db().execute("DELETE FROM posts WHERE id=?", (pid,))
    db().commit()
    return redirect(url_for("admin"))


if __name__ == "__main__":
    app.run(host=HOST, port=PORT, debug=False, threaded=True)
