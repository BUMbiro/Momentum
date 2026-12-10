from django.contrib import admin

from .models import Habit


@admin.register(Habit)
class HabitAdmin(admin.ModelAdmin):
    list_display = ("id", "user", "action", "time", "is_pleasant", "is_public", "periodicity")
    list_filter = ("is_pleasant", "is_public")
    search_fields = ("action", "place", "user__email")
    raw_id_fields = ("user", "linked_habit")
    readonly_fields = ("created_at", "updated_at", "last_notified_at")
