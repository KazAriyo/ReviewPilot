from __future__ import annotations

import shutil
import tempfile
from pathlib import Path

import httpx
import yaml

from build_seeded import HOSTS, host_source, line_of
from reviewpilot.eval.benchmark import make_diff

HERE = Path(__file__).resolve().parent
OUT = HERE / "cases"

D4, CLEAN = "D4", "D4-clean"


def case(cid, set_name, title, target, code, fixed=None, defect=None, context=(), new_file=None):
    return {"id": cid, "set": set_name, "title": title, "target": target, "code": code, "fixed": fixed,
            "defect": defect, "context": list(context), "new_file": new_file}


def bug(anchor, category, description, span=1, cwe=None):
    return {"anchor": anchor, "category": category, "description": description, "span": span, "cwe": cwe}


CASES = [
    case("x-01-find-hook", D4, "Run the pre-generation hook from a template directory", "cc-hooks", '''

def run_pre_gen_hook(template_dir, project_dir):
    """Run the pre-generation hook of a template, if it has one."""
    with utils.work_in(template_dir):
        script = find_hook('pre_gen_project')
    run_script(script, project_dir)
''', '''

def run_pre_gen_hook(template_dir, project_dir):
    """Run the pre-generation hook of a template, if it has one."""
    with utils.work_in(template_dir):
        scripts = find_hook('pre_gen_project')
    for script in scripts or []:
        run_script(script, project_dir)
''', bug("run_script(script, project_dir)", "logic",
        "find_hook returns a list of paths or None, but run_script expects a single path"),
         ["cc-utils"]),

    case("x-02-valid-hook", D4, "List the hook scripts a template provides", "cc-hooks", '''

def list_hook_files(hooks_dir='hooks'):
    """Return the paths of all supported hook scripts in hooks_dir."""
    found = []
    for hook_name in _HOOKS:
        for filename in os.listdir(hooks_dir):
            if valid_hook(hook_name, filename):
                found.append(os.path.join(hooks_dir, filename))
    return found
''', '''

def list_hook_files(hooks_dir='hooks'):
    """Return the paths of all supported hook scripts in hooks_dir."""
    found = []
    for hook_name in _HOOKS:
        for filename in os.listdir(hooks_dir):
            if valid_hook(filename, hook_name):
                found.append(os.path.join(hooks_dir, filename))
    return found
''', bug("if valid_hook(hook_name, filename):", "logic",
        "arguments passed in the wrong order: valid_hook(hook_file, hook_name), so no file ever matches"),
         ["cc-utils"]),

    case("x-03-replay-except", D4, "Fall back to an empty replay when the saved one is unusable", "cc-replay", '''

def load_or_empty(replay_dir, template_name):
    """Return the saved replay context, or an empty one if it is missing or incomplete."""
    try:
        return load(replay_dir, template_name)
    except KeyError:
        return {'cookiecutter': {}}
''', '''

def load_or_empty(replay_dir, template_name):
    """Return the saved replay context, or an empty one if it is missing or incomplete."""
    try:
        return load(replay_dir, template_name)
    except (OSError, ValueError):
        return {'cookiecutter': {}}
''', bug("except KeyError:", "logic",
        "load raises OSError for a missing file and ValueError for an incomplete one, never KeyError"),
         ["cc-utils"]),

    case("x-04-prompt-delete", D4, "Reuse cached template downloads", "cc-utils", '''
"""Reuse previously downloaded templates."""
import os

from cookiecutter.utils import prompt_and_delete


def reuse_cached_template(path, no_input=False):
    """Return True when an earlier download at path can be reused.

    In non-interactive mode the cached copy is always kept.
    """
    if not os.path.exists(path):
        return False
    if no_input:
        return not prompt_and_delete(path, no_input=True)
    return not prompt_and_delete(path)
''', '''
"""Reuse previously downloaded templates."""
import os

from cookiecutter.utils import prompt_and_delete


def reuse_cached_template(path, no_input=False):
    """Return True when an earlier download at path can be reused.

    In non-interactive mode the cached copy is always kept.
    """
    if not os.path.exists(path):
        return False
    if no_input:
        return True
    return not prompt_and_delete(path)
''', bug("return not prompt_and_delete(path, no_input=True)", "logic",
        "no_input=True makes prompt_and_delete delete the cached copy without asking, the opposite of keeping it"),
         [], "cookiecutter/cache.py"),

    case("x-05-get-closest", D4, "Suggest the closest known command", "fuck-utils", '''
from thefuck.utils import get_closest


def suggest_command(typed, known_commands):
    """Return the closest known command, or None when nothing is similar."""
    match = get_closest(typed, known_commands)
    if match is None:
        return None
    return match
''', '''
from thefuck.utils import get_closest


def suggest_command(typed, known_commands):
    """Return the closest known command, or None when nothing is similar."""
    match = get_closest(typed, known_commands, fallback_to_first=False)
    if match is None:
        return None
    return match
''', bug("match = get_closest(typed, known_commands)", "logic",
        "get_closest falls back to the first command by default, so it never returns None and suggests "
        "unrelated commands"), [], "thefuck/suggest.py"),

    case("x-06-replace-argument", D4, "Rewrite a mistyped flag in a command", "fuck-utils", '''


def fix_flag(command, wrong_flag, right_flag):
    """Rewrite the command with the wrong flag replaced by the right one."""
    return replace_argument(command.script, right_flag, wrong_flag)
''', '''


def fix_flag(command, wrong_flag, right_flag):
    """Rewrite the command with the wrong flag replaced by the right one."""
    return replace_argument(command.script, wrong_flag, right_flag)
''', bug("return replace_argument(command.script, right_flag, wrong_flag)", "logic",
        "replace_argument(script, from_, to): the flags are swapped, so the wrong flag is never replaced")),

    case("x-07-memoized-list", D4, "Add extra command names to the executable list", "fuck-utils", '''


def executables_with(extra):
    """All executables on PATH plus the extra names given."""
    names = get_all_executables()
    names.extend(extra)
    return names
''', '''


def executables_with(extra):
    """All executables on PATH plus the extra names given."""
    return get_all_executables() + list(extra)
''', bug("names.extend(extra)", "logic",
        "get_all_executables is memoized, so extending its result changes the cached list for every later call")),

    case("x-08-close-matches", D4, "Offer only very close command matches", "fuck-utils", '''


def strict_matches(word, possibilities):
    """Only matches with a similarity of at least 0.8."""
    return get_close_matches(word, possibilities, 0.8)
''', '''


def strict_matches(word, possibilities):
    """Only matches with a similarity of at least 0.8."""
    return get_close_matches(word, possibilities, cutoff=0.8)
''', bug("return get_close_matches(word, possibilities, 0.8)", "logic",
        "the third positional parameter of get_close_matches is n, not cutoff, so 0.8 is passed as the "
        "number of matches")),

    case("x-09-content-range", D4, "Report how many bytes a resumed download will receive", "httpie-dl", '''


def resumed_bytes(response, resumed_from):
    """Number of bytes the server will send for a resumed download."""
    first, last = parse_content_range(response.headers.get('Content-Range'), resumed_from)
    return last - first + 1
''', '''


def resumed_bytes(response, resumed_from):
    """Number of bytes the server will send for a resumed download."""
    total = parse_content_range(response.headers.get('Content-Range'), resumed_from)
    return total - resumed_from
''', bug("first, last = parse_content_range(response.headers.get('Content-Range'), resumed_from)", "logic",
        "parse_content_range returns the total size as one integer, not a (first, last) pair")),

    case("x-10-unique-filename", D4, "Save downloads into a chosen directory without overwriting", "httpie-dl", '''


def download_path(directory, url, content_type):
    """Choose a file name in directory that does not overwrite an existing file."""
    name = get_unique_filename(filename_from_url(url, content_type))
    return os.path.join(directory, name)
''', '''


def download_path(directory, url, content_type):
    """Choose a file name in directory that does not overwrite an existing file."""
    name = get_unique_filename(filename_from_url(url, content_type),
                               exists=lambda n: os.path.exists(os.path.join(directory, n)))
    return os.path.join(directory, name)
''', bug("name = get_unique_filename(filename_from_url(url, content_type))", "logic",
        "get_unique_filename checks existence relative to the current directory, so files in directory can "
        "be overwritten")),

    case("x-11-entity-headers", D4, "Strip entity headers from 304 responses", "sanic-helpers", '''


def not_modified_headers(headers):
    """Headers for a 304 response, with entity headers removed."""
    remove_entity_headers(headers)
    return headers
''', '''


def not_modified_headers(headers):
    """Headers for a 304 response, with entity headers removed."""
    return remove_entity_headers(headers)
''', bug("remove_entity_headers(headers)", "logic",
        "remove_entity_headers returns a new dict and does not modify its argument, so the headers are "
        "returned unchanged")),

    case("x-12-import-string", D4, "Let clients choose a report renderer", "sanic-helpers", '''
from sanic.helpers import import_string
from sanic.response import text

RENDERERS = {'plain': 'sanic.renderers.Plain', 'csv': 'sanic.renderers.Csv'}


async def render_report(request):
    """Render the report with the renderer named by the client."""
    renderer = import_string(request.args.get('renderer', 'sanic.renderers.Plain'))
    return text(renderer.render(request.json))
''', '''
from sanic.helpers import import_string
from sanic.response import text

RENDERERS = {'plain': 'sanic.renderers.Plain', 'csv': 'sanic.renderers.Csv'}


async def render_report(request):
    """Render the report with the renderer named by the client."""
    renderer = import_string(RENDERERS.get(request.args.get('renderer'), RENDERERS['plain']))
    return text(renderer.render(request.json))
''', bug("renderer = import_string(request.args.get('renderer', 'sanic.renderers.Plain'))", "security",
        "client-controlled module path: import_string imports any module and instantiates any class",
        cwe="CWE-470"), [], "sanic/renderers.py"),

    case("x-13-load-object", D4, "Check requests against the configured duplicate filter", "scrapy-misc", '''
from scrapy.utils.misc import load_object


def is_duplicate(settings, request):
    """Ask the configured duplicate filter whether request was already seen."""
    return load_object(settings['DUPEFILTER']).request_seen(request)
''', '''
from scrapy.utils.misc import load_object


def is_duplicate(settings, request):
    """Ask the configured duplicate filter whether request was already seen."""
    dupefilter = load_object(settings['DUPEFILTER'])()
    return dupefilter.request_seen(request)
''', bug("return load_object(settings['DUPEFILTER']).request_seen(request)", "logic",
        "load_object returns the class, not an instance, so request_seen is called unbound"),
         [], "scrapy/utils/dupes.py"),

    case("x-14-extract-regex", D4, "Read the page title", "scrapy-misc", '''


def page_title(html):
    """Return the text of the page's <title> element."""
    return extract_regex(r'<title>(?P<extract>.*?)</title>', html).strip()
''', '''


def page_title(html):
    """Return the text of the page's <title> element."""
    matches = extract_regex(r'<title>(?P<extract>.*?)</title>', html)
    return matches[0].strip() if matches else ''
''', bug("return extract_regex(r'<title>(?P<extract>.*?)</title>', html).strip()", "logic",
        "extract_regex returns a list of strings, which has no strip method")),

    case("x-15-set-environ", D4, "Fetch a URL through a proxy", "scrapy-misc", '''


def fetch_through_proxy(fetch, url, proxy):
    """Fetch url with HTTPS_PROXY set to proxy for the duration of the call."""
    set_environ(HTTPS_PROXY=proxy)
    return fetch(url)
''', '''


def fetch_through_proxy(fetch, url, proxy):
    """Fetch url with HTTPS_PROXY set to proxy for the duration of the call."""
    with set_environ(HTTPS_PROXY=proxy):
        return fetch(url)
''', bug("set_environ(HTTPS_PROXY=proxy)", "logic",
        "set_environ is a context manager; called without with, it never sets the variable")),

    case("x-16-md5sum-path", D4, "Checksum downloaded files", "scrapy-misc", '''


def file_checksum(path):
    """MD5 checksum of the file at path, used to detect changed downloads."""
    return md5sum(path)
''', '''


def file_checksum(path):
    """MD5 checksum of the file at path, used to detect changed downloads."""
    with open(path, 'rb') as f:
        return md5sum(f)
''', bug("return md5sum(path)", "logic", "md5sum expects a file object, not a path string")),

    case("x-17-domain-string", D4, "Restrict redirects to one configured domain", "scrapy-url", '''


def is_allowed_redirect(url, settings):
    """True if url points to the domain configured in REDIRECT_DOMAIN, e.g. 'example.com'."""
    return url_is_from_any_domain(url, settings.get('REDIRECT_DOMAIN'))
''', '''


def is_allowed_redirect(url, settings):
    """True if url points to the domain configured in REDIRECT_DOMAIN, e.g. 'example.com'."""
    return url_is_from_any_domain(url, [settings.get('REDIRECT_DOMAIN')])
''', bug("return url_is_from_any_domain(url, settings.get('REDIRECT_DOMAIN'))", "logic",
        "url_is_from_any_domain expects a list of domains; a string is iterated character by character, "
        "so no domain matches")),

    case("x-18-half-open", D4, "List the days of a quarter", "luigi-dates", '''


def days_in_quarter(year, quarter):
    """All dates from the first to the last day of the quarter, inclusive."""
    first = datetime.date(year, 3 * quarter - 2, 1)
    last = datetime.date(year + quarter // 4, (3 * quarter) % 12 + 1, 1) - datetime.timedelta(1)
    return Custom(first, last).dates()
''', '''


def days_in_quarter(year, quarter):
    """All dates from the first to the last day of the quarter, inclusive."""
    first = datetime.date(year, 3 * quarter - 2, 1)
    last = datetime.date(year + quarter // 4, (3 * quarter) % 12 + 1, 1) - datetime.timedelta(1)
    return Custom(first, last + datetime.timedelta(1)).dates()
''', bug("return Custom(first, last).dates()", "logic",
        "date intervals are half-open (dates() stops before date_b), so the last day of the quarter is lost")),

    case("x-19-shared-settings", D4, "Load settings shared by all users", "fuck-conf", '''


def load_shared_settings():
    """Load settings shared by all users of this machine from the temporary directory."""
    from tempfile import gettempdir
    shared = Settings(const.DEFAULT_SETTINGS)
    shared.user_dir = Path(gettempdir(), 'thefuck')
    shared.update(shared._settings_from_file())
    return shared
''', '''


def load_shared_settings():
    """Load settings shared by all users of this machine from the system configuration directory."""
    shared = Settings(const.DEFAULT_SETTINGS)
    shared.user_dir = Path('/etc', 'thefuck')
    shared.update(shared._settings_from_file())
    return shared
''', bug("shared.update(shared._settings_from_file())", "security",
        "_settings_from_file executes settings.py with load_source, so any user who can write to the shared "
        "temporary directory runs code as every user", cwe="CWE-94")),

    case("x-20-replay-name", D4, "Save replays under the template's own name", "cc-replay", '''


def save_for_template(replay_dir, context):
    """Save the replay under the project slug declared by the template."""
    template_name = context['cookiecutter'].get('project_slug', 'default')
    dump(replay_dir, template_name, context)
''', '''


def save_for_template(replay_dir, context):
    """Save the replay under the project slug declared by the template."""
    template_name = os.path.basename(context['cookiecutter'].get('project_slug', 'default'))
    dump(replay_dir, template_name or 'default', context)
''', bug("dump(replay_dir, template_name, context)", "security",
        "the template-controlled name is joined into the file path by get_file_name, so '../' escapes the "
        "replay directory", cwe="CWE-22"), ["cc-utils"]),

    case("k-01-find-hook", CLEAN, "Run all pre-generation hooks of a template", "cc-hooks", '''

def run_pre_gen_hooks(template_dir, project_dir):
    """Run every pre-generation hook script the template provides."""
    with utils.work_in(template_dir):
        scripts = find_hook('pre_gen_project')
    for script in scripts or []:
        run_script(script, project_dir)
''', context=["cc-utils"]),

    case("k-02-matched-commands", CLEAN, "Split suggested commands into best and alternatives", "fuck-utils", '''


def best_and_alternatives(stderr):
    """Split the commands suggested in stderr into the best one and the rest."""
    matched = get_all_matched_commands(stderr)
    if not matched:
        return None, []
    return matched[0], matched[1:]
'''),

    case("k-03-content-disposition", CLEAN, "Use the server-suggested download name", "httpie-dl", '''


def target_path(directory, response):
    """Where to save response, using the server-suggested file name when there is one."""
    name = filename_from_content_disposition(response.headers.get('Content-Disposition', ''))
    return os.path.join(directory, name or 'download')
'''),

    case("k-04-arg-to-iter", CLEAN, "Normalise a spider's allowed domains", "scrapy-misc", '''


def allowed_domains(spider):
    """Domains the spider may crawl, as a lower-case list."""
    return [d.lower() for d in arg_to_iter(getattr(spider, 'allowed_domains', None))]
'''),

    case("k-05-half-open", CLEAN, "List the days of a month", "luigi-dates", '''


def days_in_month(year, month):
    """All dates of the month, first to last."""
    first = datetime.date(year, month, 1)
    after = datetime.date(year + month // 12, month % 12 + 1, 1)
    return Custom(first, after).dates()
'''),

    case("k-06-entity-headers", CLEAN, "Strip entity headers from 304 responses", "sanic-helpers", '''


def not_modified(headers):
    """Headers for a 304 response, with entity headers removed."""
    headers = remove_entity_headers(headers)
    return headers
'''),

    case("k-07-get-closest", CLEAN, "Suggest a command only when one is similar", "fuck-utils", '''


def maybe_suggest(typed, known_commands):
    """The closest known command, or None when nothing is similar."""
    return get_closest(typed, known_commands, fallback_to_first=False)
'''),
]


def write_repo(root: Path, files: dict[str, str]) -> None:
    for rel, text in files.items():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text(text, encoding="utf-8")


def build() -> None:
    for old in list(OUT.glob("x-*")) + list(OUT.glob("k-*")):
        shutil.rmtree(old)
    with httpx.Client(timeout=30) as client:
        for c in CASES:
            repo, sha, host_path = HOSTS[c["target"]]
            base = {HOSTS[k][2]: host_source(k, client) for k in [c["target"], *c["context"]]}
            if c["new_file"]:
                path = c["new_file"]
                after_text = c["code"].lstrip("\n")
                fixed_text = c["fixed"].lstrip("\n") if c["fixed"] else None
                offset, added = 0, after_text
            else:
                path = host_path
                head = base[path].rstrip("\n") + "\n"
                after_text = head + c["code"]
                fixed_text = head + c["fixed"] if c["fixed"] else None
                offset, added = head.count("\n"), c["code"]
            d = OUT / c["id"]
            write_repo(d / "repo", {**base, path: after_text})
            with tempfile.TemporaryDirectory() as tmp:
                before_dir, fixed_dir = Path(tmp) / "before", Path(tmp) / "fixed"
                write_repo(before_dir, base)
                (d / "change.diff").write_text(make_diff(before_dir, d / "repo"), encoding="utf-8")
                if fixed_text:
                    write_repo(fixed_dir, {**base, path: fixed_text})
                    (d / "fix.diff").write_text(make_diff(d / "repo", fixed_dir), encoding="utf-8")
            defects = []
            if c["defect"]:
                b = c["defect"]
                start = offset + line_of(added, b["anchor"])
                item = {"id": "d1", "file": path, "line_start": start, "line_end": start + b["span"] - 1,
                        "category": b["category"], "any_category": True, "confirm": True,
                        "description": b["description"]}
                if b["cwe"]:
                    item["cwe"] = b["cwe"]
                defects.append(item)
            meta = {"id": c["id"], "set": c["set"], "title": c["title"], "body": "",
                    "source": f"Seeded into {repo}@{sha[:10]}; context in "
                              + ", ".join(sorted(base)), "defects": defects}
            (d / "case.yaml").write_text(yaml.safe_dump(meta, sort_keys=False, allow_unicode=True),
                                         encoding="utf-8")
    counts: dict[str, int] = {}
    for c in CASES:
        counts[c["set"]] = counts.get(c["set"], 0) + 1
    print(f"wrote {len(CASES)} cases: {counts}")


if __name__ == "__main__":
    build()
