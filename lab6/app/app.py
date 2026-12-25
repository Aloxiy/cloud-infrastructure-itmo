import os
import uuid
from decimal import Decimal, InvalidOperation

import psycopg
from flask import Flask, jsonify, render_template_string, request, redirect, url_for

app = Flask(__name__)
WRITE_HOST = os.environ["WRITE_DB_HOST"]
READ_HOST = os.environ["READ_DB_HOST"]
PAGE = """<!doctype html><html lang="ru"><meta charset="utf-8">
<title>ТехноМаркет — каталог</title>
<style>
body{font:16px Arial;margin:30px;color:#222}h1{margin-bottom:10px}
.cards{display:flex;gap:18px;margin:20px 0}.card{border:1px solid #ccc;padding:14px 24px;min-width:230px;background:#f6f6f6}
table{border-collapse:collapse;width:100%;max-width:970px}td,th{padding:8px;border:1px solid #ccc;text-align:left}th{background:#eee}
button,input{font:inherit;padding:7px}form{display:inline-block;margin:0 12px 12px 0}.ok{color:#237333}.bad{color:#a11}.notice{background:#eee;padding:10px;max-width:950px}
</style>
<h1>ТехноМаркет — каталог товаров</h1>
<p>Запись и чтение направлены на разные узлы PostgreSQL (до failover).</p>
<div class="cards">
<div class="card"><b>Запись: {{write.host}}</b><p>{{'standby' if write.recovery else 'primary' if write.ok else 'недоступен'}}</p>
<p>Всего записей: <b>{{write.count if write.ok else '—'}}</b></p></div>
<div class="card"><b>Чтение: {{read.host}}</b><p>{{'standby' if read.recovery else 'primary' if read.ok else 'недоступен'}}</p>
<p>Всего записей: <b>{{read.count if read.ok else '—'}}</b></p></div>
<div class="card"><b>Разница (записей)</b><p><b>{{gap if gap is not none else '—'}}</b></p><small>Сравнение для эксперимента</small></div>
</div>
<form method="post" action="/create">
<input name="name" placeholder="Название" value="Кабель USB" required>
<input name="price" type="number" min="0" max="99999999" step="0.01" value="490" required>
<button>Создать запись</button>
</form>
<form method="post" action="/load"><button>Налить нагрузку (+1000)</button></form>
<a href="/">Обновить записи</a>
{% if message %}<p class="notice {{'bad' if error else 'ok'}}">{{message}}</p>{% endif %}
<h2>Записи (чтение с {{read.host}})</h2>
{% if read.ok %}
<table><tr><th>ID</th><th>Товар</th><th>Цена, ₽</th><th>Создано UTC</th></tr>
{% for r in rows %}<tr><td>{{r[0]}}</td><td>{{r[1]}}</td><td>{{r[2]}}</td><td>{{r[3]}}</td></tr>{% endfor %}</table>
{% else %}<p class="bad">База чтения недоступна</p>{% endif %}
</html>"""


def connect(host):
    return psycopg.connect(host=host, port=5432, dbname=os.environ["DB_NAME"],
                           user=os.environ["DB_USER"], password=os.environ["DB_PASSWORD"],
                           connect_timeout=2, options="-c statement_timeout=4000")


def read_node(host, fetch_rows=False):
    result = {"host": host, "ok": False, "count": None, "recovery": None, "rows": []}
    try:
        with connect(host) as conn:
            with conn.cursor() as cur:
                cur.execute("SELECT pg_is_in_recovery(), count(*) FROM products")
                result["recovery"], result["count"] = cur.fetchone()
                if fetch_rows:
                    cur.execute("SELECT id, name, price, created_at AT TIME ZONE 'UTC' FROM products ORDER BY id DESC LIMIT 12")
                    result["rows"] = cur.fetchall()
        result["ok"] = True
    except psycopg.Error:
        pass
    return result


def snapshot():
    # Список товаров всегда читается с read-узла. Счётчик write-узла служит только для сравнения.
    write = read_node(WRITE_HOST)
    read = read_node(READ_HOST, True)
    gap = write["count"] - read["count"] if write["ok"] and read["ok"] else None
    return write, read, gap


def page(message="", error=False, status=200):
    write, read, gap = snapshot()
    return render_template_string(PAGE, write=write, read=read, rows=read["rows"],
                                  gap=gap, message=message, error=error), status


@app.get("/")
def index():
    return page(request.args.get("message", ""))


@app.get("/state")
def state():
    write, read, gap = snapshot()
    return jsonify(write=write, read=read, gap=gap)


@app.post("/create")
def create():
    name = request.form.get("name", "").strip()[:100]
    try:
        price = Decimal(request.form.get("price", "0"))
        if not name or not price.is_finite() or not 0 <= price <= 99999999:
            raise ValueError
    except (InvalidOperation, ValueError):
        return page("Проверьте название и цену.", True, 400)
    try:
        with connect(WRITE_HOST) as conn:
            row = conn.execute("INSERT INTO products (name, price) VALUES (%s, %s) RETURNING id",
                               (name, price)).fetchone()
        return redirect(url_for("index", message=f"Запись {row[0]} сохранена."))
    except psycopg.Error:
        return page("Запись не выполнена: write-узел недоступен или только для чтения.", True, 503)


@app.post("/load")
def load():
    prefix = uuid.uuid4().hex[:6]
    try:
        with connect(WRITE_HOST) as conn:
            with conn.cursor() as cur:
                cur.executemany("INSERT INTO products (name, price) VALUES (%s, %s)",
                                [(f"Тестовый товар {prefix}-{i}", 100+i) for i in range(1, 1001)])
        return redirect(url_for("index", message="1000 записей сохранены."))
    except psycopg.Error:
        return page("Нагрузка не записана: write-узел недоступен.", True, 503)


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=8000, threaded=True)
