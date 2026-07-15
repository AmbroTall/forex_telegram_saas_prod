from django.contrib import admin
from django.contrib.auth import views as auth_views
from django.contrib.sitemaps.views import sitemap
from django.urls import path, include
from django.conf import settings
from django.conf.urls.static import static
from django.views.generic import TemplateView

from core.admin_dashboard import admin_overview
from core.sitemaps import StaticViewSitemap

sitemaps = {'static': StaticViewSitemap}

urlpatterns = [
    # Must precede admin.site.urls below — Django matches in order, and
    # admin.site.urls would otherwise swallow this path as an unrecognized
    # admin sub-URL (404) before it ever reaches this view.
    path('admin/overview/', admin_overview, name='admin_overview'),
    path('admin/', admin.site.urls),
    path('', include('core.urls')),
    path('signals/', include('signals.urls')),
    path('subscriptions/', include('subscriptions.urls')),
    # Overrides the plain-text default from django.contrib.auth.urls below with a
    # branded HTML email; must come first so it matches before the include's version.
    path('auth/password_reset/', auth_views.PasswordResetView.as_view(
        email_template_name='registration/password_reset_email.txt',
        html_email_template_name='registration/password_reset_email.html',
        subject_template_name='registration/password_reset_subject.txt',
    ), name='password_reset'),
    path('auth/', include('django.contrib.auth.urls')),
    path('sitemap.xml', sitemap, {'sitemaps': sitemaps}, name='sitemap'),
    path('robots.txt', TemplateView.as_view(template_name='robots.txt', content_type='text/plain'), name='robots'),
] + static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
