import json
import os
import re
import secrets
import sqlite3
import time
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from pathlib import Path

import click
from flask import (
    Flask, abort, flash, g, redirect, render_template, request, session, url_for,
)
from werkzeug.middleware.proxy_fix import ProxyFix
from werkzeug.security import check_password_hash, generate_password_hash

from survey import (
    ANSWERS, CASES, DATA_TYPES, MARKETS, PRICE_BANDS,
    REGIONS, SYMPTOMS, estimate, selected_cases, validate_survey,
)


def create_app(config=None):
    app = Flask(__name__, instance_path=os.path.abspath(
        os.environ.get("DATA_DIR", "./instance")
    ))
    app.config.from_mapping(
        SECRET_KEY=os.environ.get("SECRET_KEY"),
        DATABASE=str(Path(app.instance_path) / "survey.sqlite3"),
        SESSION_COOKIE_SECURE=os.environ.get("COOKIE_SECURE", "1") != "0",
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE="Lax",
        MAX_CONTENT_LENGTH=32 * 1024,
    )
    app.config.update(config or {})
    if os.environ.get("TRUST_PROXY") == "1":
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1)
    if not app.secret_key or len(app.secret_key) < 32:
        raise RuntimeError("Set SECRET_KEY to a random value at least 32 characters long.")

    Path(app.instance_path).mkdir(parents=True, exist_ok=True, mode=0o700)
    with app.app_context():
        db().executescript("""
            PRAGMA journal_mode = WAL;
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY, name TEXT NOT NULL, email TEXT UNIQUE NOT NULL,
                password TEXT NOT NULL, admin INTEGER NOT NULL DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS tariffs (
                region TEXT PRIMARY KEY, bandwidth INTEGER NOT NULL,
                native_ip INTEGER, active INTEGER NOT NULL DEFAULT 1,
                sample INTEGER NOT NULL DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS bandwidth_rates (
                region TEXT NOT NULL REFERENCES tariffs(region),
                min_mbps INTEGER NOT NULL, price INTEGER NOT NULL,
                PRIMARY KEY (region, min_mbps)
            );
            CREATE TABLE IF NOT EXISTS quote_features (
                region TEXT PRIMARY KEY REFERENCES tariffs(region), ai INTEGER NOT NULL
            );
            CREATE TABLE IF NOT EXISTS quotes (
                id INTEGER PRIMARY KEY, owner INTEGER NOT NULL REFERENCES users(id),
                form TEXT NOT NULL, result TEXT NOT NULL,
                created TEXT NOT NULL DEFAULT (datetime('now'))
            );
            CREATE INDEX IF NOT EXISTS quotes_owner ON quotes(owner, id DESC);
            CREATE TABLE IF NOT EXISTS attempts (
                id INTEGER PRIMARY KEY, source TEXT NOT NULL, at INTEGER NOT NULL
            );
            CREATE INDEX IF NOT EXISTS attempts_source ON attempts(source, at);
        """)

    @app.teardown_appcontext
    def close_database(_error):
        connection = g.pop("database", None)
        if connection is not None:
            connection.close()

    @app.before_request
    def load_identity():
        g.user = db().execute(
            "SELECT id, name, email, admin FROM users WHERE id = ?",
            (session.get("user"),),
        ).fetchone() if session.get("user") else None
        if request.method == "POST":
            expected = session.get("csrf", "")
            submitted = request.form.get("csrf", "")
            if not expected or not secrets.compare_digest(expected.encode(), submitted.encode()):
                abort(400, "表单已过期，请刷新后重试。")

    @app.context_processor
    def shared_data():
        if "csrf" not in session:
            session["csrf"] = secrets.token_urlsafe(32)
        return {
            "csrf": session["csrf"], "cases": CASES, "regions": REGIONS, "markets": MARKETS,
            "answers": ANSWERS, "data_types": DATA_TYPES, "symptoms": SYMPTOMS,
            "price_bands": PRICE_BANDS,
            "scenario_titles": lambda form: "、".join(CASES[key][0] for key in selected_cases(form)),
            "money": lambda cents: f"{Decimal(cents) / 100:,.2f}",
        }

    @app.after_request
    def response_headers(response):
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "same-origin"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; style-src 'self'; script-src 'self'; img-src 'self' data:; "
            "frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
        )
        if request.endpoint != "static":
            response.headers["Cache-Control"] = "no-store"
        return response

    @app.get("/health")
    def health():
        db().execute("SELECT 1").fetchone()
        return {"status": "ok"}

    @app.get("/")
    def home():
        return render_template("survey.html", page="survey")

    @app.get("/guide")
    def guide():
        return render_template("guide.html", page="guide")

    @app.route("/login", methods=["GET", "POST"], defaults={"mode": "login"})
    @app.route("/register", methods=["GET", "POST"], defaults={"mode": "register"})
    def auth(mode):
        registering = mode == "register"
        next_page = "history" if request.args.get("next") == "history" else "home"
        if g.user:
            return redirect(url_for(next_page))
        error = None
        email = ""
        name = ""
        if request.method == "POST":
            email = request.form.get("email", "").strip().lower()
            name = request.form.get("name", "").strip()
            password = request.form.get("password", "")
            source = f"{mode}:{request.remote_addr}"
            now = int(time.time())
            database = db()
            with database:
                database.execute("DELETE FROM attempts WHERE at < ?", (now - 600,))
                count = database.execute(
                    "SELECT count(*) FROM attempts WHERE source = ?", (source,)
                ).fetchone()[0]
                if count >= 25:
                    return render_template("auth.html", mode=mode, email=email, name=name,
                                           error="请求过多，请稍后再试。"), 429
                database.execute("INSERT INTO attempts(source, at) VALUES (?, ?)", (source, now))
            if registering:
                try:
                    user_id = add_user(name, email, password)
                except ValueError as exc:
                    error = str(exc)
                except sqlite3.IntegrityError:
                    error = "无法注册，请检查邮箱或使用已有账号登录。"
            else:
                user = database.execute("SELECT * FROM users WHERE email = ?", (email,)).fetchone()
                if user and len(password) <= 128 and check_password_hash(user["password"], password):
                    user_id = user["id"]
                else:
                    error = "邮箱或密码有误。"
            if error is None:
                session.clear()
                session["user"] = user_id
                return redirect(url_for(next_page), code=303)
        return render_template("auth.html", mode=mode, email=email, name=name, error=error), (
            400 if error else 200
        )

    @app.post("/logout")
    def logout():
        session.clear()
        return redirect(url_for("home"), code=303)

    @app.post("/quotes")
    def create_quote():
        if not g.user:
            return redirect(url_for("auth", mode="login"), code=303)
        try:
            form = validate_survey(request.form)
        except ValueError as exc:
            return render_template("survey.html", page="survey", error=str(exc),
                                   submitted=request.form.to_dict(flat=False)), 400
        database = db()
        rates = {region: rate for region, rate in read_tariffs().items() if rate["active"]}
        result = estimate(form, rates)
        with database:
            quote_id = database.execute(
                "INSERT INTO quotes(owner, form, result) VALUES (?, ?, ?)",
                (g.user["id"], json.dumps(form), json.dumps(result)),
            ).lastrowid
        return redirect(url_for("quote", quote_id=quote_id), code=303)

    @app.get("/quotes")
    def history():
        if not g.user:
            return redirect("/login?next=history")
        records = db().execute(
            "SELECT id, created, form, result FROM quotes WHERE owner = ? ORDER BY id DESC",
            (g.user["id"],),
        )
        return render_template("history.html", page="history", records=[
            (row, json.loads(row["form"]), json.loads(row["result"])) for row in records
        ])

    @app.get("/quotes/<int:quote_id>")
    def quote(quote_id):
        if not g.user:
            return redirect("/login")
        row = db().execute("SELECT * FROM quotes WHERE id = ? AND owner = ?",
                           (quote_id, g.user["id"])).fetchone()
        if row is None:
            abort(404)
        return render_template("quote.html", page="history", quote=row,
                               form=json.loads(row["form"]), result=json.loads(row["result"]))

    @app.route("/admin", methods=["GET", "POST"])
    def admin():
        if not g.user or not g.user["admin"]:
            abort(403)
        database = db()
        error = None
        if request.method == "POST":
            region = request.form.get("region")
            try:
                if region not in REGIONS:
                    raise ValueError("请选择有效的国家或地区。")
                band_prices = {
                    lo: parse_price(value)
                    for lo, _ in PRICE_BANDS
                    if (value := request.form.get(f"band_{lo}", "").strip())
                }
                mode = request.form.get("rate_mode")
                if mode == "bands":
                    if len(band_prices) != len(PRICE_BANDS):
                        raise ValueError("使用区间计费时，请填写五个带宽区间的单价。")
                    bandwidth = band_prices[PRICE_BANDS[0][0]]
                elif mode == "flat":
                    bandwidth = parse_price(request.form.get("bandwidth", ""))
                    band_prices = {}
                else:
                    raise ValueError("请选择线路计费方式。")
                native_text = request.form.get("native_ip", "").strip()
                native_ip = parse_price(native_text) if native_text else None
                with database:
                    database.execute("""
                        INSERT INTO tariffs(region, bandwidth, native_ip, active) VALUES (?, ?, ?, ?)
                        ON CONFLICT(region) DO UPDATE SET bandwidth=excluded.bandwidth,
                        native_ip=excluded.native_ip, active=excluded.active, sample=0
                    """, (region, bandwidth, native_ip, int("active" in request.form)))
                    database.execute("DELETE FROM bandwidth_rates WHERE region=?", (region,))
                    database.executemany("INSERT INTO bandwidth_rates VALUES (?, ?, ?)", [
                        (region, lower, price) for lower, price in band_prices.items()
                    ])
                    database.execute("""
                        INSERT INTO quote_features VALUES (?, ?)
                        ON CONFLICT(region) DO UPDATE SET ai=excluded.ai
                    """, (region, int("ai" in request.form)))
                flash(f"{REGIONS[region]}的资费已保存。")
                return redirect(url_for("admin"), code=303)
            except ValueError as exc:
                error = str(exc)
        return render_template("admin.html", page="admin", error=error, tariffs=read_tariffs()), (400 if error else 200)

    @app.cli.command("create-admin")
    @click.option("--name", prompt="管理员姓名")
    @click.option("--email", prompt="管理员邮箱")
    @click.password_option()
    def create_admin(name, email, password):
        """Create a separate administrator account."""
        try:
            add_user(name.strip(), email.strip().lower(), password, admin=True)
        except ValueError as exc:
            raise click.ClickException(str(exc)) from exc
        except sqlite3.IntegrityError as exc:
            raise click.ClickException("此邮箱已有账号，请使用独立的管理员邮箱。") from exc
        click.echo("管理员已创建。")

    @app.cli.command("import-tariffs")
    @click.argument("file", type=click.Path(exists=True, dir_okay=False, readable=True, path_type=Path))
    def import_tariffs(file):
        """Import the operator's tariff schedule; keep administrator-entered prices."""
        try:
            entries, native_price = load_tariff_file(file)
        except (OSError, ValueError) as exc:
            raise click.ClickException(str(exc)) from exc
        database = db()
        imported = 0
        with database:
            for region, prices, ai in entries:
                current = database.execute(
                    "SELECT sample FROM tariffs WHERE region=?", (region,)
                ).fetchone()
                if current is not None and not current["sample"]:
                    continue
                database.execute("""
                    INSERT INTO tariffs VALUES (?, ?, ?, 1, 0)
                    ON CONFLICT(region) DO UPDATE SET bandwidth=excluded.bandwidth,
                    native_ip=excluded.native_ip, active=1, sample=0
                """, (region, prices[0], native_price))
                database.executemany("INSERT OR REPLACE INTO bandwidth_rates VALUES (?, ?, ?)", [
                    (region, band[0], price) for band, price in zip(PRICE_BANDS, prices, strict=True)
                ])
                database.execute("INSERT OR REPLACE INTO quote_features VALUES (?, ?)",
                                 (region, int(ai)))
                imported += 1
        click.echo(f"正式价格已录入 {imported} 个地区，已维护的正式资费已保留。")

    @app.cli.command("seed-demo")
    def seed_demo():
        """Add marked sample rates without replacing existing rates."""
        database = db()
        with database:
            database.executemany(
                "INSERT OR IGNORE INTO tariffs VALUES (?, ?, ?, 1, 1)",
                [("hk", 3800, 22000), ("sg", 4400, 26000), ("jp", 5200, 28000),
                 ("us", 6000, 32000), ("de", 6500, None)],
            )
        click.echo("演示资费已录入，正式环境请改用实际产品资费。")

    return app


def db():
    if "database" not in g:
        from flask import current_app
        g.database = sqlite3.connect(current_app.config["DATABASE"], timeout=10)
        g.database.row_factory = sqlite3.Row
        g.database.execute("PRAGMA foreign_keys = ON")
    return g.database


def read_tariffs():
    database = db()
    rates = {}
    for row in database.execute("""
        SELECT t.*, b.min_mbps, b.price, COALESCE(f.ai, 0) AS ai
        FROM tariffs t
        LEFT JOIN bandwidth_rates b ON t.region=b.region
        LEFT JOIN quote_features f ON t.region=f.region
    """):
        region = row["region"]
        if region not in rates:
            rates[region] = dict(row, bands={})
        if row["min_mbps"] is not None:
            rates[region]["bands"][row["min_mbps"]] = row["price"]
    return rates


def add_user(name, email, password, admin=False):
    if not 2 <= len(name) <= 40:
        raise ValueError("姓名须为 2–40 个字符。")
    if len(email) > 254 or not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", email):
        raise ValueError("请输入有效的邮箱地址。")
    if not 10 <= len(password) <= 128:
        raise ValueError("密码须为 10–128 个字符。")
    database = db()
    with database:
        return database.execute(
            "INSERT INTO users(name, email, password, admin) VALUES (?, ?, ?, ?)",
            (name, email, generate_password_hash(password), int(admin)),
        ).lastrowid


def load_tariff_file(file):
    data = json.loads(file.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or not isinstance(data.get("groups"), list):
        raise ValueError("资费文件必须包含 groups 数组。")
    multiplier = Decimal(parse_price(str(data.get("bandwidth_multiplier")))) / 100
    if multiplier <= 0:
        raise ValueError("线路倍率必须大于零。")
    native_price = parse_price(str(data.get("native_ip_yuan")))
    entries = {}
    for group in data["groups"]:
        if not isinstance(group, dict):
            raise ValueError("每个资费组必须为对象。")
        regions = group.get("regions")
        ai = group.get("ai_regions", [])
        prices = group.get("base_prices_yuan")
        if (not isinstance(regions, list) or not regions or
                any(not isinstance(region, str) or region not in REGIONS for region in regions)):
            raise ValueError("资费组含有未知地区。")
        if not isinstance(ai, list) or any(region not in regions for region in ai):
            raise ValueError("AI 地区必须属于当前资费组。")
        if not isinstance(prices, list) or len(prices) != len(PRICE_BANDS):
            raise ValueError("每组须提供五档线路单价。")
        adjusted = [int((parse_price(str(price)) * multiplier).quantize(
            Decimal("1"), rounding=ROUND_HALF_UP
        )) for price in prices]
        for region in regions:
            if region in entries:
                raise ValueError(f"地区重复：{REGIONS[region]}。")
            entries[region] = (region, adjusted, region in ai)
    if not entries:
        raise ValueError("至少提供一个资费组。")
    return list(entries.values()), native_price


def parse_price(value):
    if not re.fullmatch(r"[0-9]{1,7}(?:\.[0-9]{1,2})?", value.strip()):
        raise ValueError("单价须为非负金额，最多保留两位小数。")
    try:
        return int(Decimal(value.strip()) * 100)
    except InvalidOperation as exc:
        raise ValueError("请输入有效的单价。") from exc
