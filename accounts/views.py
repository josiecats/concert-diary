from allauth.account import views as allauth_views
from django.conf import settings
from django.contrib import messages
from django.contrib.auth import authenticate, get_user_model, login
from django.contrib.auth.decorators import login_required
from django.db import IntegrityError, transaction
from django.shortcuts import redirect, render

from shows import top3
from shows.models import Attendance
from shows.stats import lifetime_stats

from .access import visible_owner
from .forms import ProfileForm


def home(request):
    if request.user.is_authenticated:
        return redirect("accounts:profile", request.user.username)
    demo = get_user_model().objects.filter(username="demo", profile__is_private=False).first()
    return render(request, "accounts/landing.html", {"demo": demo, "top3": top3.top3_for(demo) if demo else []})


def profile(request, username):
    owner, denied = visible_owner(request, username)
    if denied:
        return denied
    logs = Attendance.objects.with_related().filter(user=owner)
    context = {
        "owner": owner,
        "profile": owner.profile,
        "is_owner": request.user == owner,
        "stats": lifetime_stats(owner),
        "top3": top3.top3_for(owner),
        "not_on_map": [a for a in logs.filter(event__venue__lat__isnull=True)],
        "recent": logs.order_by("-created_at")[:5],
    }
    return render(request, "accounts/profile.html", context)


@login_required
def settings_view(request):
    profile = request.user.profile
    form = ProfileForm(request.POST or None, instance=profile)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Profile saved.")
        return redirect("accounts:profile", request.user.username)
    return render(request, "accounts/settings.html", {"form": form})


@login_required
def onboarding(request):
    return render(request, "accounts/onboarding.html")


class SignupView(allauth_views.SignupView):
    """allauth's sign-up (US-1), safe against two submits racing for the same username.

    The form checks the username is free, but a double tap on a slow server can send two
    POSTs that both pass that check; the second then hits the database's unique constraint.
    """

    def form_valid(self, form):
        try:
            with transaction.atomic():
                return super().form_valid(form)
        except IntegrityError:
            return self.duplicate_signup(form)

    def duplicate_signup(self, form):
        data = form.cleaned_data
        user = authenticate(self.request, username=data.get("username"), password=data.get("password1"))
        if user is not None and user.email.lower() == (data.get("email") or "").lower():
            # Same person, second tap: their account was just created, so carry on.
            login(self.request, user)
            return redirect(settings.ACCOUNT_SIGNUP_REDIRECT_URL)
        form.add_error("username", "That username was just taken. Please pick another one.")
        return self.form_invalid(form)
