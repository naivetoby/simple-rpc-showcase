"""Read the dedicated runner broker; validate the live queue before sending load."""
import argparse
import base64
import csv
import json
import time
from urllib.error import URLError
from urllib.request import Request, urlopen


def observe(ttl, prefetch, dest):
    auth = base64.b64encode(b'showcase:local-demo').decode()
    url = f'http://127.0.0.1:15672/api/queues/%2F/pf-{prefetch}-{ttl}.sync'
    deadline = time.monotonic() + 90
    with open(dest, 'w', buffering=1) as output:
        writer = csv.writer(output)
        writer.writerow(('epoch_ms', 'ready', 'unacked', 'consumers'))
        while True:
            try:
                with urlopen(Request(url, headers={'Authorization': 'Basic ' + auth}), timeout=4) as response:
                    data = json.load(response)
                consumers = data.get('consumer_details', [])
                if (data['arguments'].get('x-message-ttl') == ttl and len(consumers) == 10
                    and all(c['prefetch_count'] == prefetch and c['ack_required'] for c in consumers)
                    and 'messages_ready' in data and 'messages_unacknowledged' in data):
                    writer.writerow((time.time_ns() // 1_000_000, data['messages_ready'],
                                     data['messages_unacknowledged'], len(consumers)))
                    deadline = time.monotonic() + 15
            except (URLError, OSError, ValueError):
                pass  # Broker not ready or transient management sample failure.
            if time.monotonic() >= deadline:
                raise SystemExit('No valid queue/QoS sample within deadline')
            time.sleep(2)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('ttl', type=int)
    parser.add_argument('prefetch', type=int)
    parser.add_argument('output')
    args = parser.parse_args()
    observe(args.ttl, args.prefetch, args.output)
