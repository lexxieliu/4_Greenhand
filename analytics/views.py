from django.http import JsonResponse
from django.shortcuts import render
from django.utils import timezone

from .models import AIRequest

# Assumed hosted open-source model rates, USD per million tokens (shown on the page as assumptions, not a bill).
INPUT_USD_PER_M = 0.60
OUTPUT_USD_PER_M = 1.80


def dashboard(request):
    """AI analytics for system administrators. Open to anyone for now (login comes later)."""
    return render(request, "analytics/dashboard.html", {
        "data_url": "data/", "input_rate": INPUT_USD_PER_M, "output_rate": OUTPUT_USD_PER_M,
    })


def data(request):
    """The request log as JSON; the page computes every chart from these rows."""
    rows = []
    for r in AIRequest.objects.order_by("occurred_at").iterator():
        local = timezone.localtime(r.occurred_at)
        rows.append({
            "date": local.strftime("%Y-%m-%d"), "hour": local.hour, "user_id": r.user_id,
            "feature": r.feature, "intent": r.intent, "query": r.query, "pattern": r.pattern,
            "input_type": "with_photo" if r.pattern == "with_photo" else "text", "status": r.status,
            "latency_ms": r.latency_ms, "input_tokens": r.input_tokens, "output_tokens": r.output_tokens,
            "total_tokens": r.input_tokens + r.output_tokens, "cost_usd": float(r.cost_usd),
            "cache_hit": int(r.cache_hit),
            "feedback": {1: "up", -1: "down"}.get(r.feedback),
        })
    return JsonResponse({"rows": rows})
