"""Produce one table from the complete 2 x 2 x 3 matrix; never impute missing cells."""
import csv
import json
import sys
from itertools import product
from pathlib import Path


def compare(root):
    rows = [json.loads(p.read_text()) for p in root.glob('*/summary.json')]
    expected = set(product(('jvm', 'native'), ('false', 'true'), (10, 20, 50)))
    if len(rows) != 12 or {(r['runtime'], r['virtual'], r['work_ms']) for r in rows} != expected:
        raise ValueError('Expected exactly 12 distinct successful measurements')
    print('10 个消费者，TTL / 回包预算 1500 / 3000 ms；窗口：常态 [5,14) s，过载 [75,105) s。')
    print('每个格子按「常态 / 过载」列出；CPU 100% 表示一个逻辑核，RSS 为窗口中位数。\n')
    print('|服务端|虚拟线程|耗时 ms|目标 QPS|实发 QPS|按时成功 QPS|成功 P99 ms|超时 %|服务端完成/s|CPU %|RSS MiB|跳过|全程跳过|负载有效|')
    print('|' + '---|' * 14)
    keys = 'target started ontime p99_ms timeout_pct server_done cpu_pct rss_mib skipped'.split()
    with (root / 'summary.csv').open('w', newline='') as stream:
        writer = csv.writer(stream)
        writer.writerow(['runtime', 'virtual', 'work_ms', *(w+'_'+k for w in ('base', 'hot') for k in (*keys, 'errors', 'load_ok')), 'skipped_total'])
        for r in sorted(rows, key=lambda r: (-r['work_ms'], r['runtime'], r['virtual'])):
            fixed = [r['runtime'], r['virtual'], r['work_ms']]
            writer.writerow([*fixed, *(r[w][k] for w in ('base', 'hot') for k in (*keys, 'errors', 'load_ok')), r['skipped_total']])
            def cell(k):
                values = [r[w][k] for w in ('base', 'hot')]
                return ' / '.join('—' if v is None else str(v) for v in values)
            print('|' + '|'.join(map(str, [*fixed, *(cell(k) for k in keys), r['skipped_total'], cell('load_ok')])) + '|')


if __name__ == '__main__':
    compare(Path(sys.argv[1]))
