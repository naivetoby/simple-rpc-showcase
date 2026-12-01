"""Paired deltas: never pool percentiles or substitute a result from a different runner."""
import json
import sys
from pathlib import Path
from statistics import median


def report(root):
    print('Native 服务端，10 个消费者，模拟阻塞 10 ms，TTL/回包 1500/3000 ms。客户端始终是 JVM 虚拟线程，不经过 HTTP。')
    print('每轮同一 runner 的两个独立进程组与新 broker。正常 500 QPS [5,14) s，过载 2000 QPS [75,105) s。')
    print('每格为平台 / 虚拟。QPS 指客户端按时成功，P99 仅计按时成功；Δ = 虚拟 − 平台。\n')
    print('|轮|先运行|负载|实发 QPS|成功 QPS|成功 P99 ms|超时 %|ΔP99 ms|CPU %|RSS MiB|窗口跳过|全程跳过|负载有效|')
    print('|' + '---|' * 13)
    deltas = {'base': [], 'hot': []}
    for n in range(1, 6):
        folder = root / f'pair-{n}'
        order = (folder/'order.txt').read_text().splitlines()
        if order != (['false', 'true'] if n % 2 else ['true', 'false']):
            raise ValueError(f'Wrong sequence for round {n}')
        pair = [json.loads((folder/v/'summary.json').read_text()) for v in ('false', 'true')]
        for row, vt in zip(pair, ('false', 'true')):
            if (row['runtime'], row['virtual'], row['work_ms']) != ('native', vt, 10):
                raise ValueError(f'Wrong input for round {n}')
        for window in deltas:
            a, b = [r[window] for r in pair]
            if a['target'] != b['target'] or a['target'] != (500 if window == 'base' else 2000):
                raise ValueError('Wrong workload')
            ok = a['load_ok'] and b['load_ok'] and all(x['p99_ms'] is not None for x in (a,b))
            delta = b['p99_ms'] - a['p99_ms'] if ok else None
            if ok:
                deltas[window].append(delta)
            def fmt(k):
                return ' / '.join('—' if x[k] is None else f'{x[k]:.2f}' for x in (a,b))
            cells = [n, '平台' if order[0]=='false' else '虚拟', window, *(fmt(k) for k in ('started','ontime','p99_ms','timeout_pct')),
                     f'{delta:+.2f}' if ok else '—', *(fmt(k) for k in ('cpu_pct','rss_mib','skipped')),
                     ' / '.join(str(r['skipped_total']) for r in pair), '是' if ok else '否']
            print('|' + '|'.join(map(str, cells)) + '|')
    for window, vals in deltas.items():
        print(f'\n{window}：有效 {len(vals)}/5 轮。', end='')
        if vals:
            print(f'成功 P99 虚拟更慢 {sum(v>0 for v in vals)}、更快 {sum(v<0 for v in vals)}、相同 {vals.count(0)} 轮；配对差中位数 {median(vals):+.2f} ms。')
        else:
            print('没有可比较的差值。')


if __name__ == '__main__':
    report(Path(sys.argv[1]))
