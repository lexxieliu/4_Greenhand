from django.contrib import admin

from .models import AIRequest, AnalyticsEvent


@admin.register(AnalyticsEvent)
class AnalyticsEventAdmin(admin.ModelAdmin):
    list_display = ("name", "user", "occurred_at")
    list_filter = ("name",)
    search_fields = ("user__username",)


@admin.register(AIRequest)
class AIRequestAdmin(admin.ModelAdmin):
    list_display = ("feature", "status", "latency_ms", "cost_usd", "occurred_at")
    list_filter = ("feature", "status", "pattern")
