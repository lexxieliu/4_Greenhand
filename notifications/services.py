"""Creating and reading notifications (PRD 3.7), and the weather rules that raise them (FR-41/42)."""
import logging

from django.conf import settings
from django.core.mail import send_mail
from django.db import IntegrityError, transaction
from django.urls import reverse
from django.utils import timezone
from django.utils.timesince import timesince

from garden import services as garden_services
from garden.models import Reminder, ReminderOccurrence
from garden.selectors import garden, weather_alerts
from greenhand import clock
from plants.selectors import catalog_by_slug
from weather.services import weather_for

from .models import Notification

Type = Notification.Type
log = logging.getLogger(__name__)
# Which notification_prefs key switches off the email for each type (missing key = on).
EMAIL_PREF = {Type.REMINDER: "email_reminders", Type.WEATHER_ALERT: "weather_alerts"}
PANEL_SIZE = 10
# How each type looks in the header panel: (icon id, tint classes)
STYLE = {
    Type.REMINDER: ("i-bell", "bg-mist text-forest"),
    Type.WEATHER_ALERT: ("i-alert", "bg-indigo-100 text-indigo-700"),
    Type.COMMENT: ("i-post", "bg-mist text-forest"),
    Type.LIKE: ("i-heart", "bg-rose-100 text-rose-600"),
    Type.DIGEST: ("i-sparkles", "bg-lime-100 text-forest"),
    Type.SYSTEM: ("i-bell", "bg-mist text-forest"),
}


def send_email(notification):
    """Email one notification (once). Returns True when sent. Skipped without an address or when the user
    switched this type off; an SMTP failure is logged, never raised, so the page still loads."""
    user = notification.recipient
    prefs = getattr(getattr(user, "user_related_profile", None), "notification_prefs", None) or {}
    if notification.emailed_at or not user.email or not prefs.get(EMAIL_PREF.get(notification.type), True):
        return False
    link = f"{settings.SITE_URL.rstrip('/')}{notification.link_url}" if notification.link_url else settings.SITE_URL
    body = f"{notification.body}\n\n{link}\n\n— Greenhand" if notification.body else f"{link}\n\n— Greenhand"
    try:
        send_mail(f"Greenhand: {notification.title}", body, settings.DEFAULT_FROM_EMAIL, [user.email])
    except Exception:
        log.exception("Could not email notification %s", notification.pk)
        return False
    notification.emailed_at = clock.now()
    notification.save(update_fields=["emailed_at"])
    return True


def notify(recipient, type_, title, body="", link_url="", dedupe_key="", email=False):
    """Create a notification (and email it when `email`); returns None when this event (same dedupe_key)
    already notified the user."""
    try:
        with transaction.atomic():
            note = Notification.objects.create(recipient=recipient, type=type_, title=title[:120], body=body,
                                               link_url=link_url, dedupe_key=dedupe_key)
    except IntegrityError:
        return None
    if email:
        send_email(note)
    return note


def panel(user):
    """The header panel: the latest notifications in the shape the template shows, and the unread total."""
    rows = [{
        "id": n.pk, "icon": STYLE[n.type][0], "tint": STYLE[n.type][1], "title": n.title,
        "body": f"{n.body} · {timesince(n.created_at)} ago" if n.body else f"{timesince(n.created_at)} ago",
        "unread": n.read_at is None, "url": reverse("notifications:open", args=[n.pk]),
    } for n in Notification.objects.filter(recipient=user)[:PANEL_SIZE]]
    return rows, Notification.objects.filter(recipient=user, read_at__isnull=True).count()


def mark_read(user, notification_id=None):
    rows = Notification.objects.filter(recipient=user, read_at__isnull=True)
    if notification_id is not None:
        rows = rows.filter(pk=notification_id)
    rows.update(read_at=timezone.now())


def sync_weather(user):
    """Raise frost and rain alerts from the live forecast, once per event. The first rain alert of a day also
    skips today's weather-aware outdoor watering reminders (FR-41); the user can put them back."""
    weather = weather_for(user)
    if not weather:
        return
    plants = garden(user)
    link = reverse("garden:dashboard")
    for alert in weather_alerts(weather, plants, catalog_by_slug()):
        created = notify(user, Type.WEATHER_ALERT, alert["title"], alert["message"], link, dedupe_key=alert["id"],
                         email=True)
        if created and alert["alert_type"] == "rain_skip":
            garden_services.skip_watering_for_rain(user, alert["message"][:200])


def sync_reminders(user):
    """Notify (in-app and/or email, per the reminder's flags) for each care task that is due now, once per due
    date. Watering skipped for rain moves next_due_on forward, so it is not raised. Needs no scheduler:
    it runs on dashboard load and from `manage.py sync_notifications`."""
    now = timezone.localtime()
    link = reverse("garden:dashboard")
    due = Reminder.objects.filter(user=user, is_active=True, next_due_on__lte=now.date()).select_related("user_plant")
    for reminder in due:
        if reminder.next_due_on == now.date() and reminder.time > now.time():
            continue
        if not (reminder.notify_in_app or reminder.notify_email):
            continue
        if ReminderOccurrence.objects.filter(reminder=reminder, due_on=reminder.next_due_on).exists():
            continue
        plant = reminder.user_plant.nickname if reminder.user_plant else ""
        notify(user, Type.REMINDER, reminder.title, f"Due for {plant}." if plant else "", link,
               dedupe_key=f"reminder-{reminder.pk}-{reminder.next_due_on:%Y%m%d}", email=reminder.notify_email)
