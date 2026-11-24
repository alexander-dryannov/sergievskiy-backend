from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import BasePermission, SAFE_METHODS
from rest_framework.response import Response

from apps.core.permissions import IsAdminOrReadOnly, IsAdminOrSuperadmin
from apps.news.models import NewsComment, NewsPost
from apps.news.notifications import publish_admin_event
from apps.news.profanity import contains_profanity, find_profanity
from apps.news.serializers import (
    BlockedCommentSerializer,
    CommentCreateSerializer,
    CommentSerializer,
    NewsDetailSerializer,
    NewsListSerializer,
    NewsWriteSerializer,
)
from apps.news.tasks import delete_post_files


def is_admin(user) -> bool:
    return bool(user and user.is_authenticated and user.is_admin)


class CommentsPermission(BasePermission):
    """
    Чтение комментариев — всем, написание — авторизованным.

    GET и POST живут в одном action: два маршрута с одинаковым url_path
    DRF-роутер сливает в одно представление, и per-action permissions
    при этом теряются.
    """

    def has_permission(self, request, view) -> bool:
        if request.method in SAFE_METHODS:
            return True
        return bool(request.user and request.user.is_authenticated)


class NewsPostViewSet(viewsets.ModelViewSet):
    """
    Новости прихода.

    Чтение — всем (анонимам и прихожанам только опубликованные),
    создание, правка, закрепление и удаление — администраторам.
    """

    permission_classes = [IsAdminOrReadOnly]
    queryset = NewsPost.objects.select_related('author').all()

    def get_serializer_class(self):
        if self.action == 'list':
            return NewsListSerializer
        if self.action in ('create', 'update', 'partial_update'):
            return NewsWriteSerializer
        return NewsDetailSerializer

    def get_queryset(self):
        queryset = super().get_queryset()
        if not is_admin(self.request.user):
            queryset = queryset.filter(is_published=True)
        return queryset

    def _file_names(self, post: NewsPost) -> list[str]:
        return [
            post.cover_original.name if post.cover_original else '',
            post.cover.name if post.cover else '',
            post.cover_thumb.name if post.cover_thumb else '',
        ]

    def destroy(self, request, *args, **kwargs):
        instance = self.get_object()
        names = self._file_names(instance)
        instance.delete()
        if any(names):
            delete_post_files.delay([n for n in names if n])
        return Response(status=status.HTTP_204_NO_CONTENT)

    # --- Лента ---

    @action(detail=False, methods=['get'], url_path='pinned')
    def pinned(self, request):
        """Закреплённые публикации: отдельный блок над основной лентой."""
        queryset = self.get_queryset().filter(is_pinned=True)
        page = self.paginate_queryset(queryset)
        serializer = NewsListSerializer(
            page if page is not None else queryset,
            many=True,
            context=self.get_serializer_context(),
        )
        if page is not None:
            return self.get_paginated_response(serializer.data)
        return Response(serializer.data)

    def list(self, request, *args, **kwargs):
        """
        Основная лента. ?exclude_pinned=true — без закреплённых,
        чтобы фронт не дублировал карточки в верхнем блоке.
        """
        queryset = self.filter_queryset(self.get_queryset())
        if request.query_params.get('exclude_pinned') in ('1', 'true', 'True'):
            queryset = queryset.filter(is_pinned=False)
        page = self.paginate_queryset(queryset)
        serializer = self.get_serializer(
            page if page is not None else queryset, many=True
        )
        if page is not None:
            return self.get_paginated_response(serializer.data)
        return Response(serializer.data)

    # --- Комментарии к новости ---

    @action(detail=True, methods=['get', 'post'], url_path='comments',
            permission_classes=[CommentsPermission])
    def comments(self, request, pk=None):
        """
        Список комментариев и/или создание нового.

        GET отдаёт опубликованные (админу — все), POST создаёт комментарий
        или ответ с автоматической проверкой на мат.
        """
        post = self.get_object()
        if request.method.lower() == 'get':
            queryset = NewsComment.objects.filter(post=post).select_related('author')
            if not is_admin(request.user):
                queryset = queryset.filter(status=NewsComment.Status.PUBLISHED)
            serializer = CommentSerializer(
                queryset.order_by('created_at'), many=True,
                context={'request': request},
            )
            return Response(serializer.data)

        # --- POST: создание ---
        if not post.allow_comments:
            return Response(
                {'detail': 'Комментарии к этой новости отключены.'},
                status=status.HTTP_403_FORBIDDEN,
            )

        serializer = CommentCreateSerializer(
            data=request.data, context={'request': request, 'post': post}
        )
        serializer.is_valid(raise_exception=True)
        text = serializer.validated_data['text']
        parent = serializer.validated_data.get('parent')

        # Модерация: мат -> заблокирован, скрыт от публики,
        # уведомление администраторам в реальном времени.
        blocked = contains_profanity(text)
        comment = NewsComment.objects.create(
            post=post,
            author=request.user,
            parent=parent,
            text=text,
            status=(
                NewsComment.Status.BLOCKED if blocked
                else NewsComment.Status.PUBLISHED
            ),
        )

        if blocked:
            publish_admin_event(
                'comment.blocked',
                {
                    'comment_id': comment.pk,
                    'post_id': post.pk,
                    'post_title': post.title,
                    'author_name': f'{request.user.first_name} {request.user.last_name}'.strip(),
                    'text': text[:280],
                    'created_at': comment.created_at.isoformat(),
                    'hits': find_profanity(text),
                },
            )

        out = CommentSerializer(comment, context={'request': request})
        return Response(out.data, status=status.HTTP_201_CREATED)


class CommentViewSet(viewsets.ModelViewSet):
    """
    Управление комментариями для панели модерации.

    Доступен только администраторам: список заблокированных,
    ручная публикация, удаление.
    """

    permission_classes = [IsAdminOrSuperadmin]
    queryset = NewsComment.objects.select_related('author', 'post').all()
    serializer_class = CommentSerializer

    def get_serializer_class(self):
        if self.action == 'blocked':
            return BlockedCommentSerializer
        return super().get_serializer_class()

    @action(detail=False, methods=['get'], url_path='blocked')
    def blocked(self, request):
        """Список заблокированных фильтром комментариев."""
        queryset = self.get_queryset().filter(status=NewsComment.Status.BLOCKED)
        return Response(
            BlockedCommentSerializer(
                queryset.order_by('-created_at'), many=True, context={'request': request}
            ).data
        )

    @action(detail=True, methods=['post'], url_path='publish')
    def publish(self, request, pk=None):
        """Разрешить публикацию комментария (убрать блокировку)."""
        comment = self.get_object()
        comment.status = NewsComment.Status.PUBLISHED
        comment.save(update_fields=['status'])
        serializer = CommentSerializer(comment, context={'request': request})
        return Response(serializer.data)
