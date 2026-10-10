import argparse
import subprocess
import threading
import time

import httpx


def gateway_url() -> str:
    ip = subprocess.run(
        ["minikube", "ip", "-p", "minikube"], capture_output=True, text=True, check=True
    ).stdout.strip()
    return f"http://{ip}:30080/api/checkout"


def worker(url: str, rate_per_s: float, stop: threading.Event, stats: dict):
    interval = 1.0 / rate_per_s
    with httpx.Client(timeout=10.0) as client:
        while not stop.is_set():
            start = time.time()
            try:
                resp = client.get(url)
                stats["ok" if resp.status_code < 500 else "err"] += 1
            except httpx.HTTPError:
                stats["err"] += 1
            elapsed = time.time() - start
            if elapsed < interval:
                time.sleep(interval - elapsed)


def main():
    parser = argparse.ArgumentParser(description="Steady checkout traffic against the gateway")
    parser.add_argument("--rate", type=float, default=5.0, help="requests per second")
    parser.add_argument("--workers", type=int, default=4)
    parser.add_argument("--duration", type=float, default=0, help="seconds; 0 = run forever")
    args = parser.parse_args()

    url = gateway_url()
    print(f"load -> {url} at ~{args.rate} rps with {args.workers} workers")
    stop = threading.Event()
    stats = {"ok": 0, "err": 0}
    per_worker = args.rate / args.workers
    threads = [
        threading.Thread(target=worker, args=(url, per_worker, stop, stats), daemon=True)
        for _ in range(args.workers)
    ]
    for t in threads:
        t.start()
    try:
        started = time.time()
        while True:
            time.sleep(10)
            print(f"ok={stats['ok']} err={stats['err']}")
            if args.duration and time.time() - started >= args.duration:
                break
    except KeyboardInterrupt:
        pass
    finally:
        stop.set()


if __name__ == "__main__":
    main()
