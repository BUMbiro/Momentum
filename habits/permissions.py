from rest_framework import permissions


class IsOwner(permissions.BasePermission):
    """Доступ к объекту только у его владельца.

    Queryset уже фильтруется по пользователю, это вторая линия защиты.
    """

    def has_object_permission(self, request, view, obj):
        return obj.user_id == request.user.id
