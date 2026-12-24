import json
import os
import signal
import threading
import time
from datetime import datetime, timezone

from confluent_kafka import Consumer, KafkaException
from flask import Flask, jsonify, render_template_string

app = Flask(__name__)
topic = os.environ["KAFKA_TOPIC"]
group = os.environ["KAFKA_GROUP"]
instance = os.environ["INSTANCE_NAME"]
delay = float(os.getenv("PROCESSING_SECONDS", "0.5"))
lock = threading.Lock()
stopping = threading.Event()
assigned = []
processed = []

PAGE = """<!doctype html><html lang="ru"><meta charset="utf-8"><meta http-equiv="refresh" content="3">
<title>ТехноМаркет — {{instance}}</title>
<style>body{font:16px Arial;margin:32px;color:#222}table{border-collapse:collapse;width:100%;max-width:1100px}td,th{padding:9px;border:1px solid #ccc;text-align:left}th{background:#eee}</style>
<h1>ТехноМаркет — подготовка доставки</h1>
<p>Экземпляр: <b>{{instance}}</b> | Группа: {{group}} | Топик: {{topic}}</p>
<p>Назначенные партиции: <b>{{assigned|join(', ') if assigned else 'нет'}}</b></p>
<p>Обработано за текущий запуск: {{count}}</p>
<table><tr><th>Заказ</th><th>Товар</th><th>Количество</th><th>Партиция</th><th>Offset</th><th>Результат</th><th>Время UTC</th></tr>
{% for r in rows %}<tr><td>{{r.order_id}}</td><td>{{r.product}}</td><td>{{r.quantity}}</td><td>{{r.partition}}</td><td>{{r.offset}}</td><td>Подготовлен к доставке</td><td>{{r.processed_at}}</td></tr>{% endfor %}</table></html>"""


def on_assign(consumer, partitions):
    with lock:
        assigned[:] = sorted(p.partition for p in partitions)
    print(instance, "assigned", assigned, flush=True)


def on_revoke(consumer, partitions):
    with lock:
        assigned.clear()


def consume():
    consumer = Consumer({"bootstrap.servers": os.environ["KAFKA_BOOTSTRAP"],
                         "group.id": group, "client.id": instance,
                         "auto.offset.reset": "earliest", "enable.auto.commit": False,
                         "session.timeout.ms": 10000})
    consumer.subscribe([topic], on_assign=on_assign, on_revoke=on_revoke)
    try:
        while not stopping.is_set():
            msg = consumer.poll(0.5)
            if msg is None:
                continue
            if msg.error():
                print(msg.error(), flush=True)
                continue
            event = json.loads(msg.value())
            if stopping.wait(delay):
                break
            row = dict(event, partition=msg.partition(), offset=msg.offset(),
                       processed_at=datetime.now(timezone.utc).isoformat(timespec="seconds"))
            try:
                consumer.commit(message=msg, asynchronous=False)
            except KafkaException as exc:
                print("commit failed:", exc, flush=True)
                # Не продолжаем чтение после неподтверждённой обработки.
                return
            with lock:
                processed.append(row)
            print(instance, row["order_id"], row["partition"], row["offset"], flush=True)
    finally:
        consumer.close()


@app.get("/")
def index():
    with lock:
        return render_template_string(PAGE, instance=instance, group=group, topic=topic,
                                      assigned=assigned, rows=processed[-30:][::-1], count=len(processed))


@app.get("/state")
def state():
    with lock:
        return jsonify(instance=instance, assigned=assigned, processed=processed)


if __name__ == "__main__":
    worker = threading.Thread(target=consume, daemon=True)
    worker.start()
    def stop(signum, frame):
        stopping.set()
        worker.join(8)
        raise SystemExit(0)
    signal.signal(signal.SIGTERM, stop)
    app.run(host="0.0.0.0", port=8000, threaded=True)
