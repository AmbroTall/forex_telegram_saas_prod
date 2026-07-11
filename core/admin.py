from django.contrib import admin
from .models import SiteStats
admin.site.register(SiteStats)
admin.site.site_header = "FX Pulse Admin"
admin.site.site_title = "FX Pulse"
admin.site.index_title = "Signal Management"
