"""Send due Member Voice Task reminders (§40, owner 6 Dec 2026).

Each open task reminds members who have not completed it exactly
twice before it closes: once at the halfway point of the task
window, and once on the last day. What was sent is recorded in
``core.VoiceTaskReminder``, so this command is idempotent and safe
to run at any cadence.

There is no in-site scheduler. This command is invoked by the
external scheduler: the ``kpn-intelligence`` GitHub Actions
workflow runs it as a step on its existing 30-minute tick (same
job, same secrets, same enabling variable as the intelligence
cycle), so reminders fire in production with no separate
schedule and no extra owner setup.
"""
from django.core.management.base import BaseCommand

from core.services.voice_tasks import send_due_reminders


class Command(BaseCommand):
    help = 'Send due Member Voice Task reminders (halfway and last day).'

    def handle(self, *args, **options):
        summary = send_due_reminders()
        self.stdout.write(
            f"Voice task reminders: {summary['sent']} sent "
            f"across {summary['tasks']} open task(s).")
