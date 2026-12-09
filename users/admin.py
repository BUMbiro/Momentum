from django.contrib import admin

from .models import User


@admin.register(User)
class UserAdmin(admin.ModelAdmin):
    list_display = ("email", "first_name", "is_staff", "is_active", "date_joined")
    list_filter = ("is_staff", "is_active")
    search_fields = ("email", "first_name")
    ordering = ("email",)
    # Пароль задаётся только через createsuperuser или API, поэтому в админке он не редактируется
    readonly_fields = ("password", "last_login", "date_joined")
    exclude = ("user_permissions",)
