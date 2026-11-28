from .models import UserProfile


def recruiter_profile(request):
    if not request.user.is_authenticated:
        return {"profile": None}
    profile, _ = UserProfile.objects.get_or_create(user=request.user)
    return {"profile": profile}
