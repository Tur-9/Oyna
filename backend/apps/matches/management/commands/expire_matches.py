from pathlib import Path
from time import monotonic, sleep, time

from django.core.management.base import BaseCommand
from django.db import close_old_connections
from django.utils.timezone import now

from apps.operations.maintenance import expire_due_matches, maintain_reservations


class Command(BaseCommand):
    help = "Release due open matches and send upcoming reservation reminders."

    def add_arguments(self, parser):
        parser.add_argument("--watch", action="store_true", help="Run every five seconds.")
        parser.add_argument("--heartbeat", type=Path, help="Update this file after each successful pass.")

    def handle(self, *args, watch, heartbeat, **options):
        last_reminder = None
        while True:
            if watch:
                close_old_connections()
            count = expire_due_matches(now())
            if count or not watch:
                self.stdout.write(f"Expired {count} match(es).")
            tick = monotonic()
            if last_reminder is None or tick - last_reminder >= 60:
                maintain_reservations()
                last_reminder = tick
            if heartbeat:
                heartbeat.write_text(str(time()))
            if not watch:
                return
            sleep(5)
