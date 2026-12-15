<div align="center">

# 🖤 XCT Hub Board

**The official XCT tools board — hand-picked open-source tools with direct download links, live at [xct.codes](https://xct.codes).**

![Python](https://img.shields.io/badge/Python-3.13-3776AB?style=flat-square&logo=python&logoColor=white)
![Flask](https://img.shields.io/badge/Flask-3-000000?style=flat-square&logo=flask&logoColor=white)
![SQLite](https://img.shields.io/badge/SQLite-003B57?style=flat-square&logo=sqlite&logoColor=white)
![Jinja](https://img.shields.io/badge/Jinja-B41717?style=flat-square&logo=jinja&logoColor=white)
[![Telegram](https://img.shields.io/badge/Telegram-XCT%20Team-26A5E4?style=flat-square&logo=telegram&logoColor=white)](https://t.me/XcT_v_TeaM)

</div>

---

## ✨ What it is

A lightweight Flask + SQLite board where the XCT team publishes tools and
sources: each post has a cover image, Markdown description, category, and
download buttons (direct ZIP / GitHub / Telegram). Flat black, solid XCT red
(`#E52B3A`), sharp edges — with anime-style [Sakuga VFX](https://github.com/finktheartist/sakuga-vfx)
buttons (MIT) for the main calls to action.

## 🚀 Features

- 🛠️ Tool posts with cover, Markdown body, categories and download buttons
- 🔍 Search + category filtering
- 🔐 Admin panel (single admin, session login) to publish/edit posts,
  categories, site settings and social links
- 🛡️ Brute-force protection: IP + username bans after repeated failed logins
- 📲 Optional Telegram alerts on admin login events
- 🖼️ Image/video uploads with automatic cover processing (Pillow)
- ⚡ No build step, no frontend framework — Jinja templates + plain CSS/JS

## 🧰 Tech stack

| Layer | Tech |
|---|---|
| Backend | Python 3.13 · Flask 3 |
| Database | SQLite (`data.db`, created automatically) |
| Templates | Jinja2 |
| Markdown | markdown-it-py |
| Images | Pillow |
| Buttons | Sakuga VFX Web Components (MIT) |

## ▶️ How to run

```bash
git clone https://github.com/zikoBoss/XCT-Hub-Board.git
cd XCT-Hub-Board
pip install -r requirements.txt
cp .env.example .env   # then set ADMIN_USER and ADMIN_PASSWORD
python app.py
```

Then open `http://localhost:6817` — the board is empty on first run;
log in at `/admin/login` with your `.env` credentials and publish your
first tool. The SQLite database, `uploads/` folder and `secret.key`
are created automatically on first start.

> **Port:** `app.py` listens on `0.0.0.0:6817` (edit `HOST, PORT` at the
> top of `app.py` if your host assigns a different port).

### ⚙️ Environment (`.env`)

| Variable | Required | Purpose |
|---|---|---|
| `ADMIN_USER` | ✅ | Admin login username |
| `ADMIN_PASSWORD` | ✅ | Admin login password |
| `SECRET_KEY` | — | Session secret (auto-generated to `secret.key` if unset) |
| `TELEGRAM_BOT_TOKEN` | — | Optional login-alert bot token |
| `TELEGRAM_ALERT_CHAT_ID` | — | Optional chat id for login alerts |

See [`.env.example`](.env.example) and [`DEPLOY.txt`](DEPLOY.txt) for the
full deployment + Telegram-alert setup guide.

## 📁 Project layout

```
app.py            # Flask app: routes, admin, auth, uploads
render.py         # Markdown / media rendering helpers
templates/        # Jinja templates (board, post, admin, settings…)
static/           # style.css, doc.js, logo, Sakuga button component
requirements.txt  # flask, markdown-it-py, pillow
DEPLOY.txt        # deployment & security notes
```

Runtime data (`.env`, `data.db`, `secret.key`, `uploads/`) is **never**
committed — see [`.gitignore`](.gitignore).

## 📬 Contact

[![Telegram](https://img.shields.io/badge/Telegram-@XcT__v__TeaM-26A5E4?style=flat-square&logo=telegram&logoColor=white)](https://t.me/XcT_v_TeaM)

**XCT x Team** — small team, big output.
