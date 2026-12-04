#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
round=${1:?round 1..5}
case $round in 1|3|5) order=(false true);; 2|4) order=(true false);; *) exit 2;; esac
mkdir -p target/pair
printf '%s\n' "${order[@]}" >target/pair/order.txt
# Each arm starts a new broker with an empty data volume and new server + JVM clients.
image=rabbitmq:4.2.9-management
docker pull "$image"
for vt in "${order[@]}"; do
    broker=$(docker run -d --rm -p 127.0.0.1:5672:5672 -p 127.0.0.1:15672:15672 \
        -e RABBITMQ_DEFAULT_USER=showcase -e RABBITMQ_DEFAULT_PASS=local-demo "$image")
    trap 'docker rm -fv "$broker" >/dev/null 2>&1 || true' EXIT
    for ((i=0;i<60;i++)); do
        if curl -fsS -u showcase:local-demo http://localhost:15672/api/overview -o /dev/null 2>/dev/null; then break; fi
        sleep 1
    done
    curl -fsS -u showcase:local-demo http://localhost:15672/api/overview -o /dev/null
    BENCH_RESULTS="target/pair/$vt" bash run.sh native "$vt" 10
    docker rm -fv "$broker" >/dev/null
    trap - EXIT
done
