from django.conf import settings
from django.contrib import admin
from django.db import DatabaseError, connection
from django.http import JsonResponse
from django.urls import include, path
from django.views.generic import RedirectView
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_safe


@never_cache
@require_safe
def health(request):
    """A readiness probe. No student data or internal exception text is returned."""
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
            cursor.fetchone()
    except DatabaseError:
        return JsonResponse({"status": "unavailable"}, status=503)
    return JsonResponse({"status": "ok"})


urlpatterns = [
    path("healthz/", health, name="health"),
    path("admin/", admin.site.urls),
    path("api/v1/auth/", include("students.jwt_urls")),
    path("api/v1/", include("students.permission_urls")),
]

if settings.ON_VERCEL:
    urlpatterns.append(path("", RedirectView.as_view(url="/admin/login/", permanent=False)))

# Retain earlier lessons and their test cases locally.
if not settings.PRODUCTION:
    urlpatterns += [
        path("api/generic/", include("students.generic_urls")),
        path("api/", include("students.viewset_urls")),
        path("api-auth/", include("rest_framework.urls")),
        path("", include("students.urls")),
    ]
