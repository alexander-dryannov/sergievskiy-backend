from django.db.models.signals import post_save
from django.dispatch import receiver

from apps.schedule.models import Week


@receiver(post_save, sender=Week)
def create_week_days(sender, instance: Week, created: bool, **kwargs) -> None:
    """При создании седмицы сразу заводим семь её дней."""
    if created:
        instance.sync_days()
