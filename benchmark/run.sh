#!/usr/bin/env bash
# One isolated JVM cell. Requires a fresh runner-local RabbitMQ management broker.
set -euo pipefail
cd "$(dirname "$0")"
pf=${1:?prefetch}; ttl=${2:?ttl_ms}; work=${3:?work_ms}; shards=5
case $work in 10|20|50) ;; *) exit 2;; esac
case $pf in 1|20|250) ;; *) exit 2;; esac
case $ttl in 250|1500) ;; *) exit 2;; esac
out=target/results; mkdir -p "$out" target/classes target/generated/bench
# The annotation API uses compile-time constants for TTL and replyTimeout.
printf 'package bench; public final class Settings { public static final int TTL = %d, WORK_MS = %d; public static final String NAME = "pf-%d-%d"; }\n' "$ttl" "$work" "$pf" "$ttl" > target/generated/bench/Settings.java
mvn -B -ntp dependency:copy-dependencies -DincludeScope=runtime -DoutputDirectory=target/lib
javac --release 21 -parameters -proc:none -cp 'target/lib/*' -d target/classes src/bench/{client,server}/*.java target/generated/bench/Settings.java
export SPRING_RABBITMQ_HOST=127.0.0.1 SPRING_RABBITMQ_USERNAME=showcase SPRING_RABBITMQ_PASSWORD=local-demo
export SPRING_MAIN_KEEP_ALIVE=true SPRING_MAIN_BANNER_MODE=off
j=(java -XX:ActiveProcessorCount=2 -Xss512k -cp 'target/classes:target/lib/*')
server= monitor=; clients=()
cleanup() { for pid in "${clients[@]}" "$monitor" "$server"; do if [[ -n $pid ]]; then kill "$pid" 2>/dev/null || true; fi; done; }
trap cleanup EXIT
"${j[@]}" -Xmx384m bench.server.Server --simple-rpc.server-sync-prefetch="$pf" --logging.level.root=WARN --logging.level.vip.toby.rpc=OFF >"$out/server.log" 2>&1 & server=$!
python3 broker.py "$ttl" "$pf" "$out/mq.csv" & monitor=$!
for ((i=0;i<100;i++)); do
    kill -0 "$server" "$monitor" || { tail -30 "$out/server.log"; exit 1; }
    if [[ -s $out/mq.csv ]] && grep -q '^[0-9]' "$out/mq.csv"; then break; fi
    sleep 1
done
grep -q '^[0-9]' "$out/mq.csv"
# Five independent connections in every cell: 2000/s × 3s can exceed one AMQP connection's channel_max.
barrier=$(mktemp -d)/start
for ((i=0;i<shards;i++)); do
    timeout 240 "${j[@]}" -Xmx384m -Dbench.shards="$shards" -Dbench.shard="$i" -Dbench.barrier="$barrier" \
        bench.client.Load --logging.level.root=OFF >"$out/client-$i.log" 2>&1 & clients+=("$!")
done
for ((i=0;i<90;i++)); do
    kill -0 "${clients[@]}" || { tail -5 "$out"/client-*.log; exit 1; }
    count=$(grep -l '^READY$' "$out"/client-*.log | wc -l) || true
    if ((count == shards)); then break; fi
    sleep 1
done
((count == shards))
echo "$(( $(date +%s%3N) + 2000 ))" >"$barrier.tmp"; mv "$barrier.tmp" "$barrier"
for pid in "${clients[@]}"; do wait "$pid" || { tail -5 "$out"/client-*.log; exit 1; }; done
kill -0 "$server" "$monitor"
python3 report.py "$out" "$pf" "$ttl" "$work"
