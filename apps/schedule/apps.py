from django.apps import AppConfig


class ScheduleConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'apps.schedule'
    label = 'schedule'
    verbose_name = 'Расписание'

    def ready(self) -> None:
        from apps.schedule import signals  # noqa: F401
