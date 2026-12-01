"""Use actual client start time for all SLO cohorts. Exclude probe requests."""
import csv
import json
import math
import statistics
import sys
from collections import Counter
from pathlib import Path


WINDOWS = {'base': (5, 14), 'hot': (75, 105)}


def percentile99(values):
    return sorted(values)[math.ceil(len(values) * .99) - 1] if values else None


def summarize(folder, runtime, virtual, work):
    rows, skipped, clocks = {}, set(), []
    for log in sorted(folder.glob('client-*.log')):
        for line in log.read_text().splitlines():
            tag, *fields = line.split(',')
            if tag == 'BASE':
                clocks.append(tuple(map(int, fields)))
            elif tag in ('SKIP', 'RESP'):
                ident = int(fields[0])
                if ident in rows or ident in skipped:
                    raise ValueError(f'duplicate offer {ident}')
                if tag == 'SKIP':
                    skipped.add(ident)
                else:
                    start, end = map(int, fields[1:3])
                    rows[ident] = (start, end, fields[3])
    if len(clocks) != 5 or len(set(clocks)) != 1:
        raise ValueError('Missing or inconsistent shard start markers')
    epoch, warm, hot = clocks[0]
    base_rate, hot_rate = 5000 // work, 20000 // work
    if (warm, hot) != (15, 90) or set(rows) | skipped != set(range(warm * base_rate + hot * hot_rate)):
        raise ValueError('Incomplete ledger')
    completed, probes = Counter(), set()
    with (folder / 'server.log').open() as stream:
        for line in stream:
            if line.startswith('PROBE,'):
                probes.add(line.strip())
            if line.startswith('DONE,'):
                _, ident, stamp, _ = line.rstrip().split(',')
                if int(ident) >= 0:
                    completed[(int(stamp) - epoch) // 1000] += 1
    if probes != {f'PROBE,-{i},{virtual},{work}' for i in range(1, 6)}:
        raise ValueError('Unexpected handler thread or workload')
    with (folder / 'resources.csv').open() as stream:
        resources = list(csv.DictReader(stream))
    summary = {'runtime': runtime, 'virtual': virtual, 'work_ms': work, 'skipped_total': len(skipped)}
    for name, (lo, hi) in WINDOWS.items():
        duration = hi - lo
        cohort = [(end-start, status) for start, end, status in rows.values() if lo <= start/1e6 < hi]
        if not cohort:
            raise ValueError(f'Empty {name} cohort')
        latencies = [us / 1000 for us, status in cohort if us <= 3_000_000 and status == 'ok']
        timeouts = sum(status == 'timeout' or (status == 'ok' and us > 3_000_000) for us, status in cohort)
        samples = [r for r in resources if lo <= (int(r['epoch_ms']) - epoch)/1000 < hi]
        if len(samples) < duration - 2:
            raise ValueError(f'Insufficient process samples for {name}')
        delta_cpu = float(samples[-1]['cpu_seconds']) - float(samples[0]['cpu_seconds'])
        delta_s = (int(samples[-1]['mono_ns']) - int(samples[0]['mono_ns'])) / 1e9
        rate = base_rate if name == 'base' else hot_rate
        missed = sum(lo <= (i / base_rate if i < warm * base_rate else warm + (i - warm * base_rate) / hot_rate) < hi for i in skipped)
        errors = len(cohort) - len(latencies) - timeouts
        summary[name] = {'target': rate, 'started': round(len(cohort)/duration, 2),
                         'ontime': round(len(latencies)/duration, 2), 'p99_ms': percentile99(latencies),
                         'timeout_pct': round(100*timeouts/len(cohort), 2), 'errors': errors,
                         'server_done': round(sum(completed[i] for i in range(lo, hi))/duration, 2),
                         'cpu_pct': round(100*delta_cpu/delta_s, 2),
                         'rss_mib': round(statistics.median(float(r['rss_mib']) for r in samples), 2),
                         'skipped': missed, 'load_ok': not missed and not errors and abs(len(cohort)/duration-rate) <= .01*rate}
    return summary


if __name__ == '__main__':
    dest = Path(sys.argv[1])
    text = json.dumps(summarize(dest, sys.argv[2], sys.argv[3], int(sys.argv[4])), indent=2)
    (dest / 'summary.json').write_text(text + '\n')
    print(text)
