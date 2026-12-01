#!/usr/bin/env bash
# One cell on an isolated Linux runner with a disposable broker.
set -euo pipefail
cd "$(dirname "$0")"
runtime=${1:?jvm/native}; virtual=${2:?true/false}; work=${3:?work_ms}; shards=5
case $work in 10|20|50) ;; *) exit 2;; esac
case $virtual in true|false) ;; *) exit 2;; esac
out=${BENCH_RESULTS:-target/results}; mkdir -p "$out"
mvn -B -ntp compile dependency:copy-dependencies -DincludeScope=runtime -DoutputDirectory=target/lib
export SPRING_RABBITMQ_HOST=127.0.0.1 SPRING_RABBITMQ_USERNAME=showcase SPRING_RABBITMQ_PASSWORD=local-demo
export SPRING_MAIN_BANNER_MODE=off
j=(java -XX:ActiveProcessorCount=2 -Xss512k -cp 'target/classes:target/lib/*')
case $runtime in
    jvm) cmd=("${j[@]}" -Xmx384m bench.server.Server);;
    native) cmd=(./target/consumer-benchmark -Xmx384m);;
    *) exit 2;;
esac
cpus=$(python3 -c "import os; print(','.join(map(str, sorted(os.sched_getaffinity(0))[:2])))")
server= monitor= resources=; clients=(); barrier="$out/start"
cleanup() {
    for pid in "${clients[@]}" "$resources" "$monitor" "$server"; do
        if [[ -n $pid ]]; then kill "$pid" 2>/dev/null || true; fi
    done
    wait || true
}
trap cleanup EXIT
rm -f "$barrier"
taskset -c "$cpus" "${cmd[@]}" --bench.work.ms="$work" --spring.main.keep-alive=true --spring.threads.virtual.enabled="$virtual" \
    --logging.level.root=WARN --logging.level.vip.toby.rpc=OFF >"$out/server.log" 2>&1 & server=$!
python3 resources.py "$server" "$out/resources.csv" & resources=$!
python3 broker.py "$out/mq.csv" & monitor=$!
for ((i=0;i<100;i++)); do
    kill -0 "$server" "$monitor" "$resources" || { tail -40 "$out/server.log"; exit 1; }
    if [[ -s $out/mq.csv ]] && grep -q '^[0-9]' "$out/mq.csv"; then break; fi
    sleep 1
done
grep -q '^[0-9]' "$out/mq.csv"
# Identical finite JVM clients in all cells. Do not enable keep-alive on the driver.
for ((i=0;i<shards;i++)); do
    timeout 240 "${j[@]}" -Xmx384m -Dbench.work.ms="$work" -Dbench.shards="$shards" -Dbench.shard="$i" -Dbench.barrier="$barrier" \
        bench.client.Load --logging.level.root=OFF >"$out/client-$i.log" 2>&1 & clients+=("$!")
done
for ((i=0;i<90;i++)); do
    kill -0 "${clients[@]}" || { tail -10 "$out"/client-*.log; exit 1; }
    count=$(grep -l '^READY$' "$out"/client-*.log | wc -l) || true
    if ((count == shards)); then break; fi
    sleep 1
done
((count == shards))
for ((i=1;i<=shards;i++)); do grep -Fxq "PROBE,-$i,$virtual,$work" "$out/server.log" || { tail -20 "$out/server.log"; exit 1; }; done
echo "$(( $(date +%s%3N) + 2000 ))" >"$barrier.tmp"; mv "$barrier.tmp" "$barrier"
for pid in "${clients[@]}"; do wait "$pid" || { tail -10 "$out"/client-*.log; exit 1; }; done
kill -0 "$server" "$monitor" "$resources"
python3 report.py "$out" "$runtime" "$virtual" "$work"
