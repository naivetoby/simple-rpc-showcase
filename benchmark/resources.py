"""Sample only the Linux server PID (CPU ticks across threads; RSS, not heap)."""
import csv
import os
import sys
import time
from pathlib import Path


def sample(pid, dest):
    stat = Path('/proc') / str(pid) / 'stat'
    hz = os.sysconf('SC_CLK_TCK')
    page = os.sysconf('SC_PAGE_SIZE')
    with open(dest, 'w', buffering=1) as stream:
        writer = csv.writer(stream)
        writer.writerow(('epoch_ms', 'mono_ns', 'cpu_seconds', 'rss_mib'))
        while stat.is_file():
            fields = stat.read_text().rsplit(') ', 1)[1].split()
            writer.writerow((time.time_ns() // 1_000_000, time.monotonic_ns(),
                             (int(fields[11]) + int(fields[12])) / hz, int(fields[21]) * page / 1048576))
            time.sleep(1)


if __name__ == '__main__':
    sample(int(sys.argv[1]), sys.argv[2])
