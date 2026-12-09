from django.urls import path
from drf_spectacular.utils import extend_schema
from rest_framework_simplejwt.views import TokenObtainPairView, TokenRefreshView

from .views import MeView, RegisterView


@extend_schema(tags=["Auth"], summary="Получить пару JWT (email + password)")
class EmailTokenObtainPairView(TokenObtainPairView):
    pass


@extend_schema(tags=["Auth"], summary="Обновить access-токен по refresh-токену")
class RefreshTokenView(TokenRefreshView):
    pass


urlpatterns = [
    path("users/register/", RegisterView.as_view(), name="register"),
    path("users/me/", MeView.as_view(), name="me"),
    path("token/", EmailTokenObtainPairView.as_view(), name="token-obtain"),
    path("token/refresh/", RefreshTokenView.as_view(), name="token-refresh"),
]
