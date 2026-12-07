from django.conf import settings
from django.db import models
from django.utils import timezone


class AnalyticsEvent(models.Model):
    """Lightweight internal event log (PRD 7.2)."""
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                             related_name="analytics_events")
    name = models.CharField(max_length=60, db_index=True)
    properties = models.JSONField(default=dict, blank=True)
    occurred_at = models.DateTimeField(default=timezone.now, db_index=True)

    class Meta:
        ordering = ["-occurred_at"]

    def __str__(self):
        return f"{self.name} @ {self.occurred_at:%Y-%m-%d %H:%M}"


class AIRequest(models.Model):
    """One row per AI model call. Every analytics widget is a view of this table (Analytics Design, Step 2)."""
    FEATURES = [("tutor_chat", "AI tutor chat"), ("problem_diagnosis", "Problem-log diagnosis"),
                ("plant_summary", "Plant guide summary"), ("grow_next", "Grow-next recommendation")]
    PATTERNS = [("text_short", "Short text"), ("text_long", "Long text (200+ chars)"), ("with_photo", "Text + photo")]
    STATUSES = [("ok", "OK"), ("error", "Error"), ("timeout", "Timeout")]

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
                             related_name="ai_requests")
    occurred_at = models.DateTimeField(default=timezone.now, db_index=True)
    feature = models.CharField(max_length=30, choices=FEATURES, db_index=True)
    intent = models.CharField(max_length=60, blank=True, default="")          # topic, e.g. "Watering"
    query = models.CharField(max_length=300, blank=True, default="")
    pattern = models.CharField(max_length=20, choices=PATTERNS)
    status = models.CharField(max_length=10, choices=STATUSES, default="ok")
    input_tokens = models.PositiveIntegerField(default=0)
    output_tokens = models.PositiveIntegerField(default=0)
    latency_ms = models.PositiveIntegerField(default=0)
    cost_usd = models.DecimalField(max_digits=10, decimal_places=6, default=0)
    cache_hit = models.BooleanField(default=False)
    feedback = models.SmallIntegerField(null=True, blank=True, choices=[(1, "Up"), (-1, "Down")])

    class Meta:
        ordering = ["-occurred_at"]

    def __str__(self):
        return f"{self.feature} {self.status} @ {self.occurred_at:%Y-%m-%d %H:%M}"
