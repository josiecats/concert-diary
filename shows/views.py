import json
from decimal import Decimal, InvalidOperation

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.core.files.storage import FileSystemStorage
from django.http import FileResponse, HttpResponse
from django.db import IntegrityError, transaction
from django.db.models import F, Q
from django.utils import timezone
from django.http import Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from accounts.access import visible_owner
from services import geocoding, setlistfm

from . import top3
from . import media as media_rules
from .forms import EntryForm, ManualShowForm, SearchForm
from .models import RATING_CHOICES, REVIEW_MAX_LENGTH, Artist, Attendance, EntryMedia, Event, Venue


def _is_htmx(request):
    return request.headers.get("HX-Request") == "true"


def _own_attendance(request, pk):
    """Entries are only ever edited by their author; anyone else gets a 404."""
    return get_object_or_404(Attendance.objects.with_related(), pk=pk, user=request.user)


# Screen 2: Top 3 (US-9) -------------------------------------------------------------------

def _top3_editor(request, status=200, error=""):
    logs = Attendance.objects.with_related().filter(user=request.user)
    context = {
        "top3": top3.top3_for(request.user),
        "candidates": logs.filter(top3_rank__isnull=True).order_by("-event__event_date"),
        "error": error,
    }
    template = "shows/partials/top3_editor.html" if _is_htmx(request) else "shows/top3.html"
    return render(request, template, context, status=status)


@login_required
def top3_view(request):
    return _top3_editor(request)


@login_required
@require_POST
def top3_add(request, pk):
    attendance = _own_attendance(request, pk)
    try:
        top3.add(attendance)
    except top3.Top3Full:
        return _top3_editor(request, status=409, error="Your Top 3 is full. Remove a show to make room.")
    return _top3_editor(request) if _is_htmx(request) else redirect("shows:top3")


@login_required
@require_POST
def top3_move(request, pk, direction):
    if direction not in ("up", "down"):
        raise Http404
    top3.move(_own_attendance(request, pk), direction)
    return _top3_editor(request) if _is_htmx(request) else redirect("shows:top3")


@login_required
@require_POST
def top3_remove(request, pk):
    top3.remove(_own_attendance(request, pk))
    return _top3_editor(request) if _is_htmx(request) else redirect("shows:top3")


# Screen 4: Diary (US-6), filled in properly with its screen ------------------------------

DIARY_SORTS = {
    "newest": ("Newest first", ["-event__event_date", "-created_at"]),
    "oldest": ("Oldest first", ["event__event_date", "created_at"]),
    "rating": ("Highest rated", [F("rating").desc(nulls_last=True), "-event__event_date"]),
}


def diary(request, username):
    """Every logged show, sortable by date or rating and filterable by year (US-6)."""
    owner, denied = visible_owner(request, username)
    if denied:
        return denied
    logs = Attendance.objects.with_related().filter(user=owner)
    years = sorted({d.year for d in logs.dates("event__event_date", "year")}, reverse=True)

    sort = request.GET.get("sort", "newest")
    if sort not in DIARY_SORTS:
        sort = "newest"
    try:
        year = int(request.GET.get("year", ""))
    except ValueError:
        year = None
    entries = logs.order_by(*DIARY_SORTS[sort][1]).prefetch_related("media")
    if year:
        entries = entries.filter(event__event_date__year=year)

    context = {
        "owner": owner,
        "profile": owner.profile,
        "is_owner": request.user == owner,
        "entries": list(entries),
        "years": years,
        "year": year,
        "sort": sort,
        "sorts": [(key, label) for key, (label, _) in DIARY_SORTS.items()],
        "total": logs.count(),
    }
    template = "shows/partials/diary_list.html" if _is_htmx(request) else "shows/diary.html"
    return render(request, template, context)




# Screen 3: search and log (US-3, US-4, US-5) ---------------------------------------------

def _search_context(request):
    form = SearchForm(request.GET or None)
    results, query = [], ""
    if form.is_valid():
        query = form.cleaned_data["artist"].strip()
        results = setlistfm.search(
            query, year=form.cleaned_data["year"],
            venue=form.cleaned_data["venue"], city=form.cleaned_data["city"],
        )
    logged = set(
        Attendance.objects.filter(user=request.user, event__setlistfm_id__in=[r.id for r in results])
        .values_list("event__setlistfm_id", flat=True)
    )
    return {
        "form": form,
        "query": query,
        "results": results,
        "logged_ids": logged,
        "too_short": 0 < len(query) < setlistfm.MIN_QUERY_LENGTH,
        "manual_url": _manual_url(form),
    }


def _manual_url(form):
    from urllib.parse import urlencode

    data = form.cleaned_data if form.is_bound and form.is_valid() else {}
    params = {k: data.get(k) for k in ("artist", "venue", "city") if data.get(k)}
    if "venue" in params:
        params["venue_name"] = params.pop("venue")
    url = reverse("shows:add_manual")
    return f"{url}?{urlencode(params)}" if params else url


@login_required
def search(request):
    context = _search_context(request)
    context["log_count"] = Attendance.objects.filter(user=request.user).count()
    return render(request, "shows/search.html", context)


@login_required
def search_results(request):
    if not _is_htmx(request):
        return redirect(f"{reverse('shows:search')}?{request.GET.urlencode()}")
    return render(request, "shows/partials/results.html", _search_context(request))


@login_required
@require_POST
def log_show(request, setlist_id):
    """One-tap logging from search results (US-4). Caches the event on first log."""
    event = setlistfm.cache_event(setlist_id)
    if event is None:
        raise Http404("No such setlist.")
    # Same shape as a SetlistResult so the partial renders identically in search and here.
    result = {"id": setlist_id, "artist_name": event.artist.name, "venue_name": event.venue.name,
              "event_date": event.event_date}
    context = {"result": result, "event": event}
    try:
        with transaction.atomic():
            attendance = Attendance.objects.create(user=request.user, event=event)
    except IntegrityError:
        context.update(logged=True, duplicate=True)
        return render(request, "shows/partials/log_button.html", context, status=409)

    context.update(logged=True, just_logged=True, attendance=attendance)
    if not _is_htmx(request):
        return redirect("shows:detail", event.pk)
    resp = render(request, "shows/partials/log_button.html", context)
    resp["HX-Trigger"] = json.dumps({"show-logged": {"venue": event.venue.name, "event": event.pk}})
    return resp


def _find_or_create_venue(user, name, city, country):
    venue = Venue.objects.filter(name__iexact=name, city__iexact=city).first()
    if venue:
        return venue
    lat, lng = geocoding.geocode(name, city) or (None, None)
    return Venue.objects.create(name=name, city=city, country=country, lat=lat, lng=lng, created_by=user)


@login_required
def add_manual(request):
    """Manual entry for shows setlist.fm doesn't have (US-5)."""
    initial = {k: request.GET.get(k, "") for k in ("artist", "venue_name", "city")}
    form = ManualShowForm(request.POST or None, user=request.user, initial=initial)
    if request.method == "POST" and form.is_valid():
        d = form.cleaned_data
        with transaction.atomic():
            artist = Artist.objects.filter(name__iexact=d["artist"].strip()).first() or Artist.objects.create(
                name=d["artist"].strip()
            )
            venue = _find_or_create_venue(request.user, d["venue_name"].strip(), d["city"].strip(), d["country"].strip())
            event = Event.objects.create(
                artist=artist, venue=venue, event_date=d["event_date"], tour_name=d["tour_name"],
                source=Event.SOURCE_USER, created_by=request.user,
            )
            Attendance.objects.create(user=request.user, event=event, rating=d["rating"], review=d["review"])
        return redirect("shows:detail", event.pk)
    return render(request, "shows/add_manual.html", {"form": form})


# Screen 5: show detail, rate and review (US-7) ------------------------------------------

def detail(request, event_id):
    event = get_object_or_404(Event.objects.select_related("artist", "venue"), pk=event_id)
    mine = None
    if request.user.is_authenticated:
        mine = Attendance.objects.filter(user=request.user, event=event).first()
    others = (
        Attendance.objects.with_related()
        .filter(event=event)
        .exclude(review="")
        .exclude(user=request.user.pk)
        .filter(review_hidden=False, user__profile__is_private=False)
        .order_by("-created_at")
    )
    fans = Attendance.objects.filter(event=event, user__profile__is_private=False)
    if request.user.is_authenticated:
        fans = Attendance.objects.filter(event=event).filter(
            Q(user__profile__is_private=False) | Q(user=request.user)
        )
    return render(request, "shows/detail.html", {
        **(_media_context(mine) if mine else {}),
        "event": event,
        "att": mine,
        "other_reviews": others,
        "fan_count": fans.count(),
        "rating_values": RATING_CHOICES,
        "log_result": {"id": event.setlistfm_id, "artist_name": event.artist.name,
                       "venue_name": event.venue.name, "event_date": event.event_date},
    })


def _parse_rating(raw):
    """'' clears the rating; anything else must be a half step from 0.5 to 5."""
    if raw in ("", None):
        return None, True
    try:
        value = Decimal(raw)
    except InvalidOperation:
        return None, False
    return value, value in RATING_CHOICES


@login_required
@require_POST
def rate(request, pk):
    att = _own_attendance(request, pk)
    value, ok = _parse_rating(request.POST.get("rating"))
    context = {"att": att, "rating_values": RATING_CHOICES}
    if not ok:
        context["error"] = "Pick a rating from half a star to five stars."
        return render(request, "shows/partials/star_rating.html", context, status=422)
    att.rating = value
    att.save(update_fields=["rating", "updated_at"])
    if not _is_htmx(request):
        return redirect("shows:detail", att.event_id)
    context["saved"] = True
    return render(request, "shows/partials/star_rating.html", context)


def save_review(att, text):
    """Store a review; changing an existing one stamps the "edited" label (US-8)."""
    text = text.strip()
    if att.review and text != att.review:
        att.review_edited_at = timezone.now()
    att.review = text
    if not text:
        att.review_edited_at = None
    att.save(update_fields=["review", "review_edited_at", "updated_at"])


@login_required
def review(request, pk):
    att = _own_attendance(request, pk)
    context = {"att": att, "max_length": REVIEW_MAX_LENGTH}
    if request.method == "POST":
        text = request.POST.get("review", "")
        if len(text.strip()) > REVIEW_MAX_LENGTH:
            context.update(editing=True, draft=text,
                           error=f"Reviews can be up to 5,000 characters. This one is {len(text.strip()):,}.")
            return render(request, "shows/partials/review_block.html", context, status=422)
        save_review(att, text)
        if not _is_htmx(request):
            return redirect("shows:detail", att.event_id)
        context["saved"] = True
    else:
        context["editing"] = True
    return render(request, "shows/partials/review_block.html", context)


# Screen 6: edit and delete (US-8) -------------------------------------------------------

@login_required
def edit(request, pk):
    att = _own_attendance(request, pk)
    form = EntryForm(request.POST or None, initial={"rating": att.rating, "review": att.review})
    if request.method == "POST" and form.is_valid():
        att.rating = form.cleaned_data["rating"]
        att.save(update_fields=["rating", "updated_at"])
        save_review(att, form.cleaned_data["review"])
        messages.success(request, "Your changes are saved.")
        return redirect("shows:detail", att.event_id)
    return render(request, "shows/edit.html", {"att": att, "form": form})


@login_required
def delete(request, pk):
    """GET asks for confirmation; POST deletes from diary, stats, map and Top 3."""
    att = _own_attendance(request, pk)
    if request.method == "POST":
        label = f"{att.event.artist.name} at {att.event.venue.name}"
        att.delete()  # post_delete signal closes the Top 3 gap
        messages.success(request, f"Deleted {label} from your diary.")
        diary_url = reverse("shows:diary", args=[request.user.username])
        if _is_htmx(request):
            resp = HttpResponse("")
            resp["HX-Redirect"] = diary_url
            return resp
        return redirect(diary_url)
    if _is_htmx(request) and request.GET.get("cancel"):
        return render(request, "shows/partials/delete_start.html", {"att": att})
    template = "shows/partials/delete_confirm.html" if _is_htmx(request) else "shows/delete.html"
    return render(request, template, {"att": att})


# Photos and videos on an entry (US-14) ---------------------------------------------------

# Refuse a request this big before reading it: several max-size videos at once is too much.
MAX_UPLOAD_REQUEST_BYTES = 2 * media_rules.MAX_VIDEO_BYTES + 5 * 1024 * 1024


def _media_context(att, **extra):
    return {
        "att": att,
        "media": list(att.media.all()),
        "media_editable": True,
        "max_items": media_rules.MAX_ITEMS_PER_ENTRY,
        "accept": media_rules.ACCEPT,
        "max_photo_bytes": media_rules.MAX_PHOTO_BYTES,
        "max_video_bytes": media_rules.MAX_VIDEO_BYTES,
        "max_request_bytes": MAX_UPLOAD_REQUEST_BYTES,
        "uploads_enabled": settings.MEDIA_UPLOADS_ENABLED,
        **extra,
    }


def _media_response(request, att, errors=(), added=0, deleted=False):
    if not _is_htmx(request):
        for error in errors:
            messages.error(request, error)
        if added:
            messages.success(request, f"Added {added} to your entry.")
        return redirect("shows:detail", att.event_id)
    status = 422 if errors and not added else 200
    context = _media_context(att, errors=list(errors), added=added, deleted=deleted)
    return render(request, "shows/partials/media_gallery.html", context, status=status)


def _save_media(att, prepared):
    item = EntryMedia(attendance=att, kind=prepared.kind, content_type=prepared.content_type,
                      size=prepared.file.size, width=prepared.width, height=prepared.height)
    item.file.save(f"media.{prepared.ext}", prepared.file, save=False)
    if prepared.thumbnail is not None:
        item.thumbnail.save(f"thumb.{prepared.ext}", prepared.thumbnail, save=False)
    item.save()
    return item


@login_required
@require_POST
def media_upload(request, pk):
    """Add photos or videos to one of your own entries."""
    att = _own_attendance(request, pk)
    if not settings.MEDIA_UPLOADS_ENABLED:
        return _media_response(request, att, ["Photo and video uploads aren't set up on this server yet."])
    try:
        length = int(request.META.get("CONTENT_LENGTH") or 0)
    except ValueError:
        length = 0
    if length > MAX_UPLOAD_REQUEST_BYTES:
        return _media_response(request, att, [
            f"That's too much for one upload. Add up to {MAX_UPLOAD_REQUEST_BYTES // 1048576} MB at a time."])

    files = request.FILES.getlist("files")
    if not files:
        return _media_response(request, att, ["Choose a photo or video to add."])
    errors = []
    slots = media_rules.MAX_ITEMS_PER_ENTRY - att.media.count()
    if len(files) > slots:
        errors.append(f"An entry holds up to {media_rules.MAX_ITEMS_PER_ENTRY} photos and videos, "
                      f"so only the first {max(slots, 0)} {'was' if slots == 1 else 'were'} added.")
        files = files[:max(slots, 0)]
    added = 0
    for upload in files:
        try:
            prepared = media_rules.prepare_upload(upload)
        except ValidationError as e:
            errors.append(e.messages[0])
            continue
        _save_media(att, prepared)
        added += 1
    return _media_response(request, att, errors, added)


@login_required
@require_POST
def media_delete(request, pk):
    item = get_object_or_404(EntryMedia, pk=pk, attendance__user=request.user)
    att = _own_attendance(request, item.attendance_id)
    item.delete()  # post_delete removes the files from storage
    if not _is_htmx(request):
        messages.success(request, "Deleted from your entry.")
    return _media_response(request, att, deleted=True)


def media_file(request, pk, variant="full"):
    """Serve a photo or video to people who can see the entry; everyone else gets a 404.

    On R2 this redirects to a signed link that expires in an hour, so the bucket stays private.
    """
    item = get_object_or_404(EntryMedia.objects.select_related("attendance__user__profile"), pk=pk)
    if not item.attendance.user.profile.visible_to(request.user):
        raise Http404
    f = item.thumbnail if variant == "thumb" and item.thumbnail else item.file
    if isinstance(f.storage, FileSystemStorage):
        resp = FileResponse(f.open("rb"), content_type=item.content_type)
    else:
        resp = redirect(f.url)
    resp["Cache-Control"] = "private, max-age=300"
    resp["X-Content-Type-Options"] = "nosniff"
    return resp
