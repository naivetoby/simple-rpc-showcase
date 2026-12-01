"""Compute steady-state rates by event time and outcome fractions by start cohort."""
import csv
import json
import math
import statistics
import sys
from collections import Counter
from itertools import groupby
from pathlib import Path


def summarize(folder, prefetch, ttl):
    rows, skipped = {}, set()
    epoch = warm = hot = 0
    with (folder / 'client.log').open() as stream:
        for line in stream:
            tag, *fields = line.rstrip().split(',')
            if tag == 'BASE':
                epoch, warm, hot = map(int, fields)
            elif tag == 'SKIP':
                skipped.add(int(fields[0]))
            elif tag == 'RESP':
                ident, start, end = map(int, fields[:3])
                if ident in rows:
                    raise ValueError(f'duplicate response {ident}')
                rows[ident] = (start, end, fields[3])
    if (warm, hot) != (15, 90) or set(rows) & skipped or set(rows) | skipped != set(range(warm * 100 + hot * 400)):
        raise ValueError('Incomplete offered load or response ledger')
    stop = warm + hot
    first = stop - 30
    width = 1_000_000
    bins = [Counter() for _ in range(stop)]

    def tick(second, key):
        if 0 <= second < stop:
            bins[second][key] += 1

    for ident in skipped:
        tick(ident // 100 if ident < warm * 100 else warm + (ident - warm * 100) // 400, 'skipped')
    outcomes, errors, latencies = Counter(), Counter(), []
    for start, end, result in rows.values():
        ontime = result == 'ok' and end - start <= 2 * ttl * 1000
        label = 'ontime' if ontime else 'late_ok' if result == 'ok' else 'timeout' if result == 'timeout' else 'error'
        tick(start // width, 'started')
        tick(end // width, label)
        if label == 'error':
            errors[result] += 1
        if first <= start // width < stop:
            outcomes[label] += 1
            if ontime:
                latencies.append((end - start) / 1000)
    with (folder / 'server.log').open() as stream:
        for line in stream:
            if line.startswith('DONE,'):
                _, ident, stamp = line.rstrip().split(',')
                if int(ident) >= 0:
                    tick((int(stamp) - epoch) // 1000, 'completed')
    with (folder / 'mq.csv').open() as stream:
        mq = [row for row in csv.DictReader(stream) if first <= (int(row['epoch_ms']) - epoch) / 1000 < stop]
    if not mq or not outcomes or not sum(b['ontime'] for b in bins[5:warm-1]):
        raise ValueError('Missing broker samples, steady load or baseline on-time responses')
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
    return {
        'prefetch': prefetch, 'ttl_ms': ttl, 'reply_ms': 2 * ttl,
        'started_per_s': rate('started'), 'server_completed_per_s': rate('completed'), 'ontime_per_s': rate('ontime'),
        'timeout_pct': round(100 * outcomes['timeout'] / outcomes.total(), 2),
        'ontime_p99_ms': sorted(latencies)[math.ceil(0.99 * len(latencies)) - 1] if latencies else None,
        'zero_seconds_steady': zeros(steady), 'zero_seconds_overload': zeros(bins[warm:]),
        'ready_median': statistics.median(int(r['ready']) for r in mq),
        'unacked_median': statistics.median(int(r['unacked']) for r in mq),
        'skipped_steady': sum(b['skipped'] for b in steady), 'skipped_total': len(skipped),
        'steady_start_outcomes': dict(outcomes), 'errors_total_by_type': dict(errors),
    }


if __name__ == '__main__':
    dest = Path(sys.argv[1])
    report = summarize(dest, int(sys.argv[2]), int(sys.argv[3]))
    text = json.dumps(report, indent=2, ensure_ascii=False)
    (dest / 'summary.json').write_text(text + '\n')
    print(text)
