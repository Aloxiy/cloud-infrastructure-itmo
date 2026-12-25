#!/bin/sh
set -eu
mkdir -p "$PGDATA"
chown postgres:postgres "$PGDATA"
chmod 700 "$PGDATA"

if [ ! -s "$PGDATA/PG_VERSION" ]; then
    until pg_isready -h primary -p 5432; do sleep 2; done
    export PGPASSWORD="$REPLICATION_PASSWORD"
    su-exec postgres pg_basebackup -h primary -p 5432 -U replicator \
        -D "$PGDATA" -Fp -Xs -R -P -w
    unset PGPASSWORD
    echo "primary_conninfo = 'host=primary port=5432 user=replicator password=$REPLICATION_PASSWORD application_name=standby'" >> "$PGDATA/postgresql.auto.conf"
fi

exec su-exec postgres postgres \
    -c listen_addresses='*' -c hot_standby=on -c wal_level=replica \
    -c max_wal_senders=5 -c wal_keep_size=128MB
