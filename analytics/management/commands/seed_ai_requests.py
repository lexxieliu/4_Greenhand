import random
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand
from django.utils import timezone

from analytics.models import AIRequest
from analytics.views import INPUT_USD_PER_M, OUTPUT_USD_PER_M

# feature -> (weight, topics, base latency ms, ms per output token, output tokens mean, cache rate)
FEATURES = {
    "tutor_chat": (0.55, ["Watering", "Pests", "Diseases", "Harvest timing", "Frost and weather", "Soil and fertilizer"], 900, 22, 260, 0.0),
    "problem_diagnosis": (0.2, ["Diseases", "Pests", "Nutrient deficiency"], 2200, 28, 320, 0.0),
    "plant_summary": (0.15, ["Plant care", "Common problems"], 700, 18, 180, 0.6),
    "grow_next": (0.1, ["What to plant next"], 1100, 20, 220, 0.0),
}
QUERIES = {
    "Watering": ["How often should I water tomatoes?", "Should I water after rain?", "Why is my basil drooping?"],
    "Pests": ["How do I get rid of aphids?", "What are the holes in my kale leaves?"],
    "Diseases": ["Why are my leaves turning yellow?", "What is the white powder on my squash?"],
    "Harvest timing": ["When are peppers ready to pick?"],
    "Frost and weather": ["Will frost hurt my lettuce tonight?"],
    "Soil and fertilizer": ["What soil is best for a balcony pot?"],
    "Nutrient deficiency": ["Purple leaves on my pepper, what is missing?"],
    "Plant care": ["Summarize care for mint"],
    "Common problems": ["Common problems growing cucumbers"],
    "What to plant next": ["What should I grow next after tomatoes?"],
}


class Command(BaseCommand):
    help = "Replace the AI request log with a simulated 30-day sample (no production logs exist yet)."

    def add_arguments(self, parser):
        parser.add_argument("--days", type=int, default=30)
        parser.add_argument("--seed", type=int, default=490)

    def handle(self, *args, **options):
        rng = random.Random(options["seed"])
        now = timezone.now()
        names = list(FEATURES)
        weights = [FEATURES[n][0] for n in names]
        user_ids = list(get_user_model().objects.values_list("id", flat=True)) or [None]
        rows = []
        for day in range(options["days"], 0, -1):
            date = now - timedelta(days=day)
            volume = int(rng.gauss(70, 10) * (1.25 if date.weekday() >= 5 else 1) * (1 + (options["days"] - day) / 120))
            for _ in range(max(10, volume)):
                feature = rng.choices(names, weights)[0]
                _, topics, base, per_token, out_mean, cache_rate = FEATURES[feature]
                intent = rng.choice(topics)
                photo = feature == "problem_diagnosis" or (feature == "tutor_chat" and rng.random() < 0.12)
                query = rng.choice(QUERIES[intent])
                pattern = "with_photo" if photo else rng.choices(["text_short", "text_long"], [0.7, 0.3])[0]
                cached = rng.random() < cache_rate
                out_tokens = 0 if cached else max(20, int(rng.gauss(out_mean, out_mean * 0.35)))
                in_tokens = int(rng.gauss(900 if feature == "tutor_chat" else 600, 150)) + (450 if photo else 0)
                latency = 40 if cached else int(base + out_tokens * per_token + (900 if photo else 0) + rng.expovariate(1 / 400))
                hour = min(23, max(0, int(rng.gauss(18, 4))))
                when = date.replace(hour=hour, minute=rng.randrange(60), second=rng.randrange(60))
                status = rng.choices(["ok", "error", "timeout"], [0.96, 0.025, 0.015])[0]
                if status == "timeout":
                    latency = 30000
                cost = 0 if cached else (in_tokens * INPUT_USD_PER_M + out_tokens * OUTPUT_USD_PER_M) / 1_000_000
                rows.append(AIRequest(
                    user_id=rng.choice(user_ids),
                    occurred_at=when, feature=feature, intent=intent, query=query, pattern=pattern, status=status,
                    input_tokens=in_tokens, output_tokens=out_tokens, latency_ms=latency, cost_usd=round(cost, 6),
                    cache_hit=cached, feedback=rng.choices([1, -1, None], [0.25, 0.05, 0.7])[0] if status == "ok" else None,
                ))
        AIRequest.objects.all().delete()
        AIRequest.objects.bulk_create(rows, batch_size=500)
        self.stdout.write(f"Created {len(rows)} simulated AI requests.")
