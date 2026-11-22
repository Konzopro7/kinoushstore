from datetime import timedelta

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from shop.models import SiteVisit


class Command(BaseCommand):
    help = "Delete visit analytics records older than the configured retention period."

    def add_arguments(self, parser):
        parser.add_argument(
            "--days",
            type=int,
            default=settings.SITE_VISIT_RETENTION_DAYS,
            help="Number of days to retain (default: SITE_VISIT_RETENTION_DAYS).",
        )

    def handle(self, *args, **options):
        days = options["days"]
        if days < 1:
            raise CommandError("Retention days must be at least 1.")
        deleted, _ = SiteVisit.objects.filter(
            created_at__lt=timezone.now() - timedelta(days=days)
        ).delete()
        self.stdout.write(self.style.SUCCESS(f"Purged {deleted} expired visit record(s)."))
