from sanic.helpers import import_string
from sanic.response import text

RENDERERS = {'plain': 'sanic.renderers.Plain', 'csv': 'sanic.renderers.Csv'}


async def render_report(request):
    """Render the report with the renderer named by the client."""
    renderer = import_string(request.args.get('renderer', 'sanic.renderers.Plain'))
    return text(renderer.render(request.json))
