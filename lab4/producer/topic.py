"""Применяет параметры топика из окружения при запуске Compose."""
import os
import time

from confluent_kafka import KafkaError, KafkaException
from confluent_kafka.admin import (AdminClient, AlterConfigOpType, ConfigEntry,
                                  ConfigResource, NewPartitions, NewTopic, ResourceType)

topic = os.environ["KAFKA_TOPIC"]
partitions = int(os.environ["TOPIC_PARTITIONS"])
settings = {"cleanup.policy": "delete", "retention.ms": os.environ["TOPIC_RETENTION_MS"],
            "segment.ms": os.environ["TOPIC_SEGMENT_MS"]}
admin = AdminClient({"bootstrap.servers": os.environ["KAFKA_BOOTSTRAP"]})

for attempt in range(30):
    try:
        metadata = admin.list_topics(timeout=5)
        if metadata.brokers:
            break
    except KafkaException:
        pass
    time.sleep(2)
else:
    raise RuntimeError("Kafka не готова")

if topic not in metadata.topics:
    admin.create_topics([NewTopic(topic, num_partitions=partitions, replication_factor=1,
                                 config=settings)])[topic].result()
else:
    current = len(metadata.topics[topic].partitions)
    if current != partitions:
        try:
            admin.create_partitions([NewPartitions(topic, partitions)])[topic].result()
        except KafkaException as exc:
            if partitions >= current or exc.args[0].code() != KafkaError.INVALID_PARTITIONS:
                raise
            print(f"Kafka отклонила уменьшение {current} -> {partitions}: {exc}", flush=True)
    resource = ConfigResource(ResourceType.TOPIC, topic)
    for key, value in settings.items():
        resource.add_incremental_config(ConfigEntry(key, value, incremental_operation=AlterConfigOpType.SET))
    admin.incremental_alter_configs([resource])[resource].result()

metadata = admin.list_topics(topic=topic, timeout=10)
print("Топик:", topic, "партиции:", len(metadata.topics[topic].partitions),
      "параметры:", settings, flush=True)
