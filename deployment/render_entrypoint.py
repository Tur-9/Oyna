import os
import signal
import subprocess
import sys
from pathlib import Path
from threading import Event


def main():
    if not (os.environ.get("RENDER_REDIS_URL") or os.environ.get("CELERY_BROKER_URL")):
        raise ValueError("Configure the Redis broker before starting Oyna on Render.")
    port = int(os.environ.get("PORT", "10000"))
    if not 1024 <= port <= 65535 or port == 8000:
        raise ValueError("PORT must be an unprivileged port other than 8000.")
    proxy_config = Path("/tmp/oyna-render.conf")
    proxy_config.write_text(
        Path("render-nginx.conf").read_text().replace("__PORT__", str(port)),
        encoding="utf-8",
    )

    subprocess.run([sys.executable, "manage.py", "migrate", "--noinput"], check=True)
    subprocess.run([sys.executable, "manage.py", "retire_sample_venues"], check=True)
    subprocess.run([sys.executable, "manage.py", "seed_almaty"], check=True)
    subprocess.run([sys.executable, "manage.py", "seed_managers"], check=True)
    subprocess.run([sys.executable, "manage.py", "seed_demo_reviews"], check=True)

    stopped = Event()
    signal.signal(signal.SIGTERM, lambda *_: stopped.set())
    signal.signal(signal.SIGINT, lambda *_: stopped.set())
    celery = ["celery", "-A", "config.celery_app"]
    commands = [
        ["gunicorn", "config.wsgi", "--bind", "127.0.0.1:8000", "--workers", "1", "--threads", "4"],
        [*celery, "worker", "--loglevel=INFO", "--pool=solo", "--concurrency=1"],
        [*celery, "beat", "--loglevel=INFO", "--schedule=/tmp/oyna-celerybeat"],
        ["nginx", "-c", str(proxy_config), "-g", "daemon off;"],
    ]
    processes = []
    try:
        for command in commands:
            processes.append(subprocess.Popen(command))
        while not stopped.wait(0.5):
            for command, process in zip(commands, processes, strict=True):
                if (code := process.poll()) is not None:
                    print(f"{command[0]} exited with status {code}", file=sys.stderr, flush=True)
                    return 1
        return 0
    finally:
        for process in reversed(processes):
            if process.poll() is None:
                process.terminate()
        for process in reversed(processes):
            try:
                process.wait(timeout=6)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()


if __name__ == "__main__":
    raise SystemExit(main())
