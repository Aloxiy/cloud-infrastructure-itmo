import json
import os
import threading
import uuid
from datetime import datetime, timezone

from confluent_kafka import Producer
from flask import Flask, jsonify, redirect, render_template_string, request

app = Flask(__name__)
topic = os.environ["KAFKA_TOPIC"]
producer = Producer({"bootstrap.servers": os.environ["KAFKA_BOOTSTRAP"],
                     "acks": "all", "enable.idempotence": True,
                     "message.timeout.ms": 10000})
lock = threading.Lock()
sent = []
products = ["Монитор", "Клавиатура", "SSD", "Наушники"]

PAGE = """<!doctype html><html lang="ru"><meta charset="utf-8">
<title>ТехноМаркет — заказы</title>
<style>body{font:16px Arial;margin:32px;color:#222}table{border-collapse:collapse;width:100%;max-width:1050px}td,th{padding:9px;border:1px solid #ccc;text-align:left}button,input,select{font:inherit;padding:7px}th{background:#eee}</style>
<h1>ТехноМаркет — Orders API</h1>
<p>Топик: <b>{{topic}}</b>. Заказ появляется в таблице после подтверждения Kafka.</p>
<form method="post" action="/orders">
<select name="product">{% for p in products %}<option>{{p}}</option>{% endfor %}</select>
<input type="number" name="quantity" value="1" min="1" max="10">
<button>Создать заказ</button></form>
<p>Отправлено: {{count}}</p><table><tr><th>Заказ</th><th>Товар</th><th>Количество</th><th>Партиция</th><th>Offset</th><th>Время UTC</th></tr>
{% for r in rows %}<tr><td>{{r.order_id}}</td><td>{{r.product}}</td><td>{{r.quantity}}</td><td>{{r.partition}}</td><td>{{r.offset}}</td><td>{{r.created_at}}</td></tr>{% endfor %}</table></html>"""


@app.get("/")
def index():
    with lock:
        return render_template_string(PAGE, topic=topic, products=products,
                                      rows=sent[-30:][::-1], count=len(sent))


@app.get("/state")
def state():
    with lock:
        return jsonify(sent=sent)


@app.post("/orders")
def order():
    body = request.get_json(silent=True) or request.form
    product = body.get("product", products[0])
    try:
        quantity = int(body.get("quantity", 1))
    except (ValueError, TypeError):
        return "Неверное количество", 400
    if product not in products or not 1 <= quantity <= 10:
        return "Неверный заказ", 400
    event = {"event": "order-created", "order_id": "TM-" + uuid.uuid4().hex[:10],
             "product": product, "quantity": quantity,
             "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    outcome = []
    with lock:
        producer.produce(topic, key=event["order_id"], value=json.dumps(event, ensure_ascii=False),
                         on_delivery=lambda err, msg: outcome.append((err, msg)))
        remaining = producer.flush(12)
        if remaining or not outcome or outcome[0][0]:
            return "Kafka не подтвердила отправку", 503
        msg = outcome[0][1]
        record = dict(event, partition=msg.partition(), offset=msg.offset())
        sent.append(record)
    if request.is_json:
        return jsonify(record), 201
    return redirect("/")


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=8000, threaded=True)
