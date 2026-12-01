"""Assert the actual QoS of every expected main and partition consumer."""
import argparse
import json
import subprocess
import time
from collections import defaultdict


def expected(server, values, threads, partitions):
    result = {}
    for kind, value in zip(('sync', 'async', 'delay'), values):
        queue = f'{server}.{kind}'
        result[queue] = [value] * threads
        if kind != 'sync':
            result.update({f'{queue}.{i}': [value] for i in range(partitions)})
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--configured', action='store_true')
    args = parser.parse_args()
    values = (20, 13, 17) if args.configured else (1, 250, 250)
    wanted = expected('showcase.topic', values, 10, 4)
    wanted.update(expected('showcase.explicit', (7, 7, 7), 1, 2))
    stop = time.monotonic() + 120
    while True:
        raw = subprocess.check_output(['docker', 'compose', 'exec', '-T', 'rabbitmq', 'gosu', 'rabbitmq',
            'rabbitmqctl', '-q', 'list_consumers', 'queue_name', 'prefetch_count', '--formatter=json'], timeout=30)
        actual = defaultdict(list)
        try:
            rows = json.loads(raw)
        except ValueError as exc:
            raise SystemExit(f'Invalid list_consumers JSON: {raw[:300]!r}') from exc
        for row in rows:
            actual[row['queue_name']].append(int(row['prefetch_count']))
        diff = {q: (want, actual[q]) for q, want in wanted.items() if want != actual[q]}
        if not diff:
            print(f'OK: QoS and consumer counts verified for {len(wanted)} queues ({values})')
            break
        if time.monotonic() >= stop:
            raise SystemExit(f'Consumer mismatch (expected, actual): {diff}')
        time.sleep(2)
