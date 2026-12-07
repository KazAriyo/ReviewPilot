from scrapy.utils.misc import load_object


def is_duplicate(settings, request):
    """Ask the configured duplicate filter whether request was already seen."""
    return load_object(settings['DUPEFILTER']).request_seen(request)
