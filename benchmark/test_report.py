"""Small synthetic ledger for the metrics, not a performance measurement."""
import csv
import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from itertools import product
from pathlib import Path
from compare import compare
from report import summarize


class ReportTest(unittest.TestCase):
    def test_cohorts_and_matrix(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            epoch = 1_700_000_000_000
            for shard in range(5):
                with (root / f'client-{shard}.log').open('w') as f:
                    print(f'BASE,{epoch},15,90', file=f)
                    for i in range(shard, 1500 + 90 * 400, 5):
                        start = i * 10000 if i < 1500 else 15000000 + (i - 1500) * 2500
                        if i == 0:
                            print(f'SKIP,{i}', file=f)
                        else:
                            outcome = 'timeout' if i == 25500 else 'ok'
                            duration = 3000100 if i == 25501 else 10000
                            print(f'RESP,{i},{start},{start+duration},{outcome}', file=f)
            (root / 'server.log').write_text(''.join(f'PROBE,-{i},false,50\n' for i in range(1, 6)) + f'DONE,1,{epoch+75000},50000\n')
            (root / 'resources.csv').write_text('epoch_ms,mono_ns,cpu_seconds,rss_mib\n' + ''.join(
                f'{epoch+1000*i},{10**9*i},{i},100\n' for i in range(105)))
            r = summarize(root, 'jvm', 'false', 50)
            self.assertEqual((r['base']['ontime'], r['hot']['ontime']), (100, 399.93))
            self.assertEqual((r['hot']['p99_ms'], r['hot']['timeout_pct']), (10, 0.02))
            self.assertEqual((r['hot']['cpu_pct'], r['hot']['rss_mib']), (100, 100))
            self.assertEqual((r['hot']['skipped'], r['skipped_total']), (0, 1))
            self.assertEqual(r['hot']['server_done'], 0.03)
            with self.assertRaises(ValueError):
                summarize(root, 'jvm', 'true', 50)
            with self.assertRaises(ValueError):
                compare(root)
            for mode, vt, ms in product(('jvm', 'native'), ('false', 'true'), (10, 20, 50)):
                dest = root / f'cell-{mode}-{vt}-{ms}'
                dest.mkdir()
                (dest / 'summary.json').write_text(json.dumps(dict(r, runtime=mode, virtual=vt, work_ms=ms)))
            with redirect_stdout(io.StringIO()):
                compare(root)
            with (root / 'summary.csv').open() as stream:
                self.assertEqual(len(list(csv.DictReader(stream))), 12)


if __name__ == '__main__':
    unittest.main()
