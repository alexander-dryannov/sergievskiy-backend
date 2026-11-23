from datetime import timedelta

from django.utils import timezone
from django.utils.dateparse import parse_date
from rest_framework import mixins, status, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from apps.core.permissions import IsAdminOrReadOnly
from apps.schedule.models import Day, Service, Week
from apps.schedule.serializers import (
    DaySerializer,
    DayWriteSerializer,
    ServiceSerializer,
    ServiceWriteSerializer,
    WeekDetailSerializer,
    WeekListSerializer,
    WeekWriteSerializer,
)


def is_admin(user) -> bool:
    return bool(user and user.is_authenticated and user.is_admin)


class PublishedQuerysetMixin:
    """Анонимным и обычным пользователям видны только опубликованные седмицы."""

    published_lookup = 'is_published'

    def get_queryset(self):
        queryset = super().get_queryset()
        if not is_admin(self.request.user):
            queryset = queryset.filter(**{self.published_lookup: True})
        return queryset


class WeekViewSet(PublishedQuerysetMixin, viewsets.ModelViewSet):
    """
    Седмицы расписания.

    Чтение доступно всем (только опубликованные), запись — администраторам.
    """

    permission_classes = [IsAdminOrReadOnly]
    queryset = Week.objects.all().prefetch_related('days__services')

    # Седмиц немного (52 в год), поэтому отдаём списком без пагинации:
    # фронтенду нужен весь набор для навигации «назад/вперёд».
    pagination_class = None

    def get_serializer_class(self):
        if self.action == 'list':
            return WeekListSerializer
        if self.action in ('create', 'update', 'partial_update'):
            return WeekWriteSerializer
        return WeekDetailSerializer

    def _detail_response(self, week: Week) -> Response:
        serializer = WeekDetailSerializer(
            week, context=self.get_serializer_context()
        )
        return Response(serializer.data)

    def create(self, request, *args, **kwargs):
        """После создания возвращаем седмицу с днями — фронт сразу рисует неделю."""
        serializer = WeekWriteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        week = serializer.save()
        payload = WeekDetailSerializer(
            week, context=self.get_serializer_context()
        ).data
        return Response(payload, status=status.HTTP_201_CREATED)

    def update(self, request, *args, **kwargs):
        partial = kwargs.pop('partial', False)
        instance = self.get_object()
        serializer = WeekWriteSerializer(
            instance, data=request.data, partial=partial
        )
        serializer.is_valid(raise_exception=True)
        serializer.save()
        instance.refresh_from_db()
        return self._detail_response(instance)

    def _find_week_for_date(self, target):
        return self.get_queryset().filter(
            start_date__lte=target,
            start_date__gte=target - timedelta(days=6),
        ).first()

    @action(detail=True, methods=['post'], url_path='restore-day')
    def restore_day(self, request, pk=None):
        """Вернуть удалённый день седмицы по дате."""
        week = self.get_object()
        raw = request.data.get('date')
        target = parse_date(raw) if isinstance(raw, str) else None

        if target is None:
            return Response(
                {'date': ['Укажите дату в формате YYYY-MM-DD.']},
                status=status.HTTP_400_BAD_REQUEST,
            )

        if not (week.start_date <= target <= week.end_date):
            return Response(
                {'date': ['Дата не входит в эту седмицу.']},
                status=status.HTTP_400_BAD_REQUEST,
            )

        day, created = Day.objects.get_or_create(week=week, date=target)
        return Response(
            DaySerializer(day).data,
            status=status.HTTP_201_CREATED if created else status.HTTP_200_OK,
        )

    @action(detail=True, methods=['post'], url_path='restore-days')
    def restore_days(self, request, pk=None):
        """Вернуть все удалённые дни седмицы."""
        week = self.get_object()
        week.sync_days()
        week.refresh_from_db()
        return self._detail_response(week)

    @action(detail=False, methods=['get'])
    def current(self, request):
        """Седмица, в которую попадает сегодняшняя дата."""
        week = self._find_week_for_date(timezone.localdate())
        if week is None:
            return Response(
                {'detail': 'Расписание на текущую седмицу не опубликовано.'},
                status=status.HTTP_404_NOT_FOUND,
            )
        return self._detail_response(week)

    @action(detail=False, methods=['get'], url_path='by-date')
    def by_date(self, request):
        """Седмица, содержащая указанную дату (?date=YYYY-MM-DD)."""
        raw = request.query_params.get('date')
        target = parse_date(raw) if raw else None
        if target is None:
            return Response(
                {'detail': 'Укажите дату в формате YYYY-MM-DD.'},
                status=status.HTTP_400_BAD_REQUEST,
            )

        week = self._find_week_for_date(target)
        if week is None:
            return Response(
                {'detail': 'Расписание на эту дату не найдено.'},
                status=status.HTTP_404_NOT_FOUND,
            )
        return self._detail_response(week)


class DayViewSet(
    PublishedQuerysetMixin,
    mixins.RetrieveModelMixin,
    mixins.UpdateModelMixin,
    mixins.DestroyModelMixin,
    viewsets.GenericViewSet,
):
    """
    День седмицы.

    Дни создаются автоматически вместе с седмицей, но лишние можно удалить
    и позже вернуть действием restore-day у седмицы.
    """

    permission_classes = [IsAdminOrReadOnly]
    queryset = Day.objects.select_related('week').prefetch_related('services')
    published_lookup = 'week__is_published'

    def get_serializer_class(self):
        if self.action in ('update', 'partial_update'):
            return DayWriteSerializer
        return DaySerializer

    def update(self, request, *args, **kwargs):
        """После правки возвращаем день в полном виде (с услугами и флагами)."""
        partial = kwargs.pop('partial', False)
        instance = self.get_object()
        serializer = DayWriteSerializer(
            instance, data=request.data, partial=partial
        )
        serializer.is_valid(raise_exception=True)
        self.perform_update(serializer)
        return Response(DaySerializer(instance).data)


class ServiceViewSet(PublishedQuerysetMixin, viewsets.ModelViewSet):
    """Богослужения дня. Чтение — всем, запись — администраторам."""

    permission_classes = [IsAdminOrReadOnly]
    queryset = Service.objects.select_related('day__week')
    published_lookup = 'day__week__is_published'

    def get_serializer_class(self):
        if self.action in ('create', 'update', 'partial_update'):
            return ServiceWriteSerializer
        return ServiceSerializer

    @action(detail=False, methods=['get'], url_path='kinds')
    def kinds(self, request):
        """Справочник видов богослужений для выпадающего списка на фронте."""
        payload = [
            {'value': value, 'label': label}
            for value, label in Service.Kind.choices
        ]
        return Response(payload)

    def create(self, request, *args, **kwargs):
        serializer = ServiceWriteSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        service = serializer.save()
        return Response(
            ServiceSerializer(service).data, status=status.HTTP_201_CREATED
        )

    def update(self, request, *args, **kwargs):
        partial = kwargs.pop('partial', False)
        instance = self.get_object()
        serializer = ServiceWriteSerializer(
            instance, data=request.data, partial=partial
        )
        serializer.is_valid(raise_exception=True)
        self.perform_update(serializer)
        return Response(ServiceSerializer(instance).data)
