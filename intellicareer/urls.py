"""
URL configuration for intellicareer project.

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/5.2/topics/http/urls/
Examples:
Function views
    1. Add an import:  from my_app import views
    2. Add a URL to urlpatterns:  path('', views.home, name='home')
Class-based views
    1. Add an import:  from other_app.views import Home
    2. Add a URL to urlpatterns:  path('', Home.as_view(), name='home')
Including another URLconf
    1. Import the include() function: from django.urls import include, path
    2. Add a URL to urlpatterns:  path('blog/', include('blog.urls'))
"""
from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.http import FileResponse, Http404
from django.urls import include, path, re_path
from django.views.generic import RedirectView
from django.views.static import serve

from .media_views import protected_media_view


def favicon_view(request):
    ico_path = settings.BASE_DIR / 'accountapp' / 'static' / 'accountapp' / 'images' / 'favicon.ico'
    if not ico_path.is_file():
        raise Http404
    return FileResponse(open(ico_path, 'rb'), content_type='image/x-icon')


urlpatterns = [
    path('favicon.ico', favicon_view, name='favicon'),
    path('adminapp/', include('adminapp.urls')),
    path('student/', include('studentapp.urls')),
    path('studentapp/', RedirectView.as_view(url='/student/dashboard/', permanent=False)),
    path('company/', include('companyapp.urls')),
    path('companyapp/', RedirectView.as_view(url='/company/dashboard/', permanent=False)),
    path('ai/', include('ai_engine.urls')),
    # RBAC-protected private media (MUST stay before any public media serving route)
    path('media/resumes/<path:rel_path>', protected_media_view, {'category': 'resumes'}, name='protected_resume_media'),
    path('media/application_resumes/<path:rel_path>', protected_media_view, {'category': 'application_resumes'}, name='protected_application_resume_media'),
    path('media/certificates/<path:rel_path>', protected_media_view, {'category': 'certificates'}, name='protected_certificate_media'),
    path('media/mock_interviews/<path:rel_path>', protected_media_view, {'category': 'mock_interviews'}, name='protected_mock_media'),
    path('media/course_notes/<path:rel_path>', protected_media_view, {'category': 'course_notes'}, name='protected_course_note_media'),
    path('media/course_videos/<path:rel_path>', protected_media_view, {'category': 'course_videos'}, name='protected_course_video_media'),
    path('', include('accountapp.urls')),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
elif getattr(settings, 'SERVE_MEDIA', False):
    urlpatterns += [
        re_path(r'^media/(?P<path>.*)$', serve, {'document_root': settings.MEDIA_ROOT}),
    ]
