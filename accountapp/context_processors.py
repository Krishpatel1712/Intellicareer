"""Lightweight context processor exposing current user's verified role for public navbar."""

from accountapp.models import UserProfile


def user_role_context(request):
    user = getattr(request, "user", None)
    if not user or not user.is_authenticated:
        return {"nav_role": "anonymous"}
    if user.is_superuser or user.is_staff:
        return {"nav_role": "admin"}
    profile = UserProfile.objects.filter(user=user).only("role").first()
    if profile and profile.role == UserProfile.ROLE_ADMIN:
        return {"nav_role": "admin"}
    if profile and profile.role == UserProfile.ROLE_RECRUITER:
        return {"nav_role": "recruiter"}
    return {"nav_role": "student"}
