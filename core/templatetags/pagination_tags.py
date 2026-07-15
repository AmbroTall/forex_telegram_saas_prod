from django import template

register = template.Library()


@register.simple_tag
def querystring_without_page(request):
    """Current GET params minus 'page', so pagination links can preserve
    other filters (e.g. signal_history's ?pair=/?result=) without stacking
    duplicate ?page= values onto the URL."""
    qs = request.GET.copy()
    qs.pop('page', None)
    return qs.urlencode()
