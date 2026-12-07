from datetime import date, timedelta

from django.conf import settings
from django.db.models import Q
from django.utils import timezone
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from apps.core.permissions import IsAdminOrReadOnly, IsAdminOrSuperadmin
from apps.feasts.models import Feast
from apps.feasts.serializers import FeastSerializer, FeastWriteSerializer
from apps.feasts.tasks import delete_feast_files


def is_admin(user) -> bool:
    return bool(user and user.is_authenticated and user.is_admin)


def _shift_year(value: date, year: int) -> date:
    """Переносит дату на другой год (29 февраля -> 28 февраля)."""
    try:
        return value.replace(year=year)
    except ValueError:
        return value.replace(year=year, day=28)


class FeastViewSet(viewsets.ModelViewSet):
    """
    Праздники и дни святых.

    Чтение — всем (анонимам только опубликованные), запись — администраторам.
    На главной используется action current: он отдаёт только те события,
    чей период включает сегодняшнюю дату.
    """

    permission_classes = [IsAdminOrReadOnly]
    queryset = Feast.objects.select_related('author').all()

    def get_serializer_class(self):
        if self.action in ('create', 'update', 'partial_update'):
            return FeastWriteSerializer
        return FeastSerializer

    def get_queryset(self):
        queryset = super().get_queryset()
        if not is_admin(self.request.user):
            queryset = queryset.filter(is_published=True)
        return queryset

    def _file_names(self, feast: Feast) -> list[str]:
        return [
            feast.image_original.name if feast.image_original else '',
            feast.image.name if feast.image else '',
        ]

    def _detail_response(self, feast: Feast, status_code=None):
        refreshed = self.get_queryset().get(pk=feast.pk)
        serializer = FeastSerializer(
            refreshed, context=self.get_serializer_context()
        )
        return Response(serializer.data, status=status_code)

    def create(self, request, *args, **kwargs):
        serializer = FeastWriteSerializer(
            data=request.data, context=self.get_serializer_context()
        )
        serializer.is_valid(raise_exception=True)
        feast = serializer.save()
        return self._detail_response(feast, status.HTTP_201_CREATED)

    def update(self, request, *args, **kwargs):
        partial = kwargs.pop('partial', False)
        instance = self.get_object()
        serializer = FeastWriteSerializer(
            instance,
            data=request.data,
            partial=partial,
            context=self.get_serializer_context(),
        )
        serializer.is_valid(raise_exception=True)
        feast = serializer.save()
        return self._detail_response(feast)

    def destroy(self, request, *args, **kwargs):
        instance = self.get_object()
        names = self._file_names(instance)
        instance.delete()
        if any(names):
            delete_feast_files.delay([n for n in names if n])
        return Response(status=status.HTTP_204_NO_CONTENT)

    # --- Главная страница ---

    @action(detail=False, methods=['get'], url_path='current')
    def current(self, request):
        """События, которые идут сегодня (для блока на главной)."""
        today = timezone.localdate()
        queryset = (
            Feast.objects
            .filter(is_published=True, start_date__lte=today)
            .filter(
                Q(end_date__gte=today)
                | Q(end_date__isnull=True, start_date=today)
            )
            .order_by('-priority', 'start_date')
        )
        return Response(
            FeastSerializer(
                queryset, many=True, context=self.get_serializer_context()
            ).data
        )

    # --- Подсказки для админки ---

    @action(
        detail=False,
        methods=['get'],
        url_path='suggestions',
        permission_classes=[IsAdminOrSuperadmin],
    )
    def suggestions(self, request):
        """
        Уже существующие праздники для повторного использования.

        Даты цикличны, но могут сдвигаться (например, Пасха), поэтому
        к прошлогодней дате предлагается окно ±15 дней — в нём админ
        выбирает фактическую дату.
        """
        window_days = int(
            getattr(settings, 'FEAST_SUGGESTION_WINDOW_DAYS', 15)
        )
        today = timezone.localdate()

        # Последняя запись по каждому названию. Записей немного, поэтому
        # обходимся без DISTINCT ON (он есть не во всех СУБД).
        latest: dict[str, Feast] = {}
        for feast in Feast.objects.order_by('title', '-start_date'):
            latest.setdefault(feast.title, feast)

        items: list[dict] = []
        for feast in latest.values():
            duration = (feast.end_date or feast.start_date) - feast.start_date
            candidate = _shift_year(
                feast.start_date, feast.start_date.year + 1
            )
            while candidate < today:
                candidate = _shift_year(candidate, candidate.year + 1)
            suggested_end = candidate + duration

            items.append({
                'title': feast.title,
                'kind': feast.kind,
                'kind_display': feast.get_kind_display(),
                'importance': feast.importance,
                'importance_display': feast.get_importance_display(),
                'lead': feast.lead,
                'body': feast.body,
                'last_start_date': feast.start_date.isoformat(),
                'last_end_date': (feast.end_date or feast.start_date).isoformat(),
                'duration_days': duration.days + 1,
                'suggested_start_date': candidate.isoformat(),
                'suggested_end_date': suggested_end.isoformat(),
                'window_start': (candidate - timedelta(days=window_days)).isoformat(),
                'window_end': (candidate + timedelta(days=window_days)).isoformat(),
            })

        items.sort(key=lambda item: item['suggested_start_date'])
        return Response(items)
