"""One ledger, steady-state window and end-to-end success definition for every cell."""
import csv
import json
import math
import statistics
import sys
from collections import Counter
from itertools import groupby
from pathlib import Path


def quantile(values, q):
    return sorted(values)[math.ceil(q * len(values)) - 1] if values else None


def summarize(folder, prefetch, ttl, work):
    rows, skipped, clocks = {}, set(), []
    for log in sorted(folder.glob('client-*.log')):
        with log.open() as stream:
            for line in stream:
                tag, *fields = line.rstrip().split(',')
                if tag == 'BASE':
                    clocks.append(tuple(map(int, fields)))
                elif tag == 'SKIP':
                    skipped.add(int(fields[0]))
                elif tag == 'RESP':
                    ident, start, end = map(int, fields[:3])
                    if ident in rows:
                        raise ValueError(f'duplicate response {ident}')
                    rows[ident] = (start, end, fields[3])
    if len(clocks) != 5 or len(set(clocks)) != 1:
        raise ValueError('Missing or inconsistent shard start markers')
    epoch, warm, hot = clocks[0]
    base_rate, target = 5000 // work, 20000 // work
    if (warm, hot) != (15, 90) or set(rows) & skipped or (set(rows) | skipped) != set(range(warm * base_rate + hot * target)):
        raise ValueError('Incomplete offered load or response ledger')
    stop = warm + hot
    first = stop - 30
    width = 1_000_000
    bins = [Counter() for _ in range(stop)]

    def tick(second, key):
        if 0 <= second < stop:
            bins[second][key] += 1

    def planned(ident):
        if ident < warm * base_rate:
            return ident * width / base_rate
        return warm * width + (ident - warm * base_rate) * width / target

    for ident in skipped:
        tick(int(planned(ident) // width), 'skipped')
    outcomes, errors, latencies, lags = Counter(), Counter(), [], []
    base_outcomes, base_latencies = Counter(), []
    for ident, (start, end, result) in rows.items():
        ontime = result == 'ok' and end - start <= 2 * ttl * 1000
        label = 'ontime' if ontime else 'late_ok' if result == 'ok' else 'timeout' if result == 'timeout' else 'error'
        tick(start // width, 'started')
        tick(end // width, label)
        if label == 'error':
            errors[result] += 1
        if 5 <= start // width < warm - 1:
            base_outcomes[label] += 1
            if ontime:
                base_latencies.append((end - start) / 1000)
        if first <= start // width < stop:
            outcomes[label] += 1
            lags.append((start - planned(ident)) / 1000)
            if ontime:
                latencies.append((end - start) / 1000)
    handlers = []
    with (folder / 'server.log').open() as stream:
        for line in stream:
            if line.startswith('DONE,'):
                _, ident, stamp, work_us = line.rstrip().split(',')
                if int(ident) >= 0:
                    sec = (int(stamp) - epoch) // 1000
                    tick(sec, 'completed')
                    if first <= sec < stop:
                        handlers.append(int(work_us) / 1000)
    with (folder / 'mq.csv').open() as stream:
        mq = [row for row in csv.DictReader(stream) if first <= (int(row['epoch_ms']) - epoch) / 1000 < stop]
    if not mq or not outcomes or not base_latencies or not handlers:
        raise ValueError('Missing queue, steady load, successful baseline, or handler data')
    with (folder / 'seconds.csv').open('w', newline='') as stream:
        writer = csv.writer(stream)
        keys = ('started', 'completed', 'ontime', 'timeout', 'late_ok', 'error', 'skipped')
        writer.writerow(('second', *keys))
        writer.writerows((sec, *(b[k] for k in keys)) for sec, b in enumerate(bins))
    steady = bins[first:stop]

    def rate(key):
        return round(sum(b[key] for b in steady) / len(steady), 2)

    def zeros(window):
        return max((sum(1 for _ in g) for empty, g in groupby(window, lambda b: not b['ontime']) if empty), default=0)

    skipped_steady = sum(b['skipped'] for b in steady)
    return {
        'work_ms': work, 'prefetch': prefetch, 'ttl_ms': ttl, 'reply_ms': 2 * ttl, 'target_qps': target,
        'started_per_s': rate('started'), 'server_completed_per_s': rate('completed'), 'ontime_per_s': rate('ontime'),
        'timeout_pct': round(100 * outcomes['timeout'] / outcomes.total(), 2),
        'ontime_p99_ms': quantile(latencies, .99), 'start_lag_p99_ms': quantile(lags, .99),
        'handler_p50_ms': quantile(handlers, .5), 'handler_p99_ms': quantile(handlers, .99),
        'baseline_qps': base_rate, 'baseline_ontime_pct': round(100 * base_outcomes['ontime'] / base_outcomes.total(), 2),
        'baseline_ontime_p99_ms': quantile(base_latencies, .99),
        'zero_seconds_steady': zeros(steady), 'zero_seconds_overload': zeros(bins[warm:]),
        'ready_median': statistics.median(int(r['ready']) for r in mq),
        'unacked_median': statistics.median(int(r['unacked']) for r in mq),
        'skipped_steady': skipped_steady, 'skipped_total': len(skipped),
        'steady_start_outcomes': dict(outcomes), 'errors_total_by_type': dict(errors),
        'load_check': 'OK' if abs(rate('started') - target) <= .01 * target and not skipped_steady and not outcomes['error'] else 'CHECK',
    }


if __name__ == '__main__':
    dest = Path(sys.argv[1])
    text = json.dumps(summarize(dest, *map(int, sys.argv[2:5])), indent=2, ensure_ascii=False)
    (dest / 'summary.json').write_text(text + '\n')
    print(text)
