HOSTS = {
    "cc-utils": ("cookiecutter/cookiecutter", "7f6804c4953a18386809f11faf4d86898570debc", "cookiecutter/utils.py"),
    "cc-replay": ("cookiecutter/cookiecutter", "7f6804c4953a18386809f11faf4d86898570debc", "cookiecutter/replay.py"),
    "cc-hooks": ("cookiecutter/cookiecutter", "7f6804c4953a18386809f11faf4d86898570debc", "cookiecutter/hooks.py"),
    "httpie-utils": ("jakubroztocil/httpie", "5300b0b490b8db48fac30b5e32164be93dc574b7", "httpie/utils.py"),
    "httpie-dl": ("jakubroztocil/httpie", "5300b0b490b8db48fac30b5e32164be93dc574b7", "httpie/downloads.py"),
    "tqdm-utils": ("tqdm/tqdm", "c0dcf39b046d1b4ff6de14ac99ad9a1b10487512", "tqdm/utils.py"),
    "fuck-utils": ("nvbn/thefuck", "444908ce1c17767ef4aaf9e0b4950497914f7f63", "thefuck/utils.py"),
    "fuck-conf": ("nvbn/thefuck", "444908ce1c17767ef4aaf9e0b4950497914f7f63", "thefuck/conf.py"),
    "sanic-helpers": ("huge-success/sanic", "44973125c15304b4262c51c78b5a86bd1daafa86", "sanic/helpers.py"),
    "sanic-static": ("huge-success/sanic", "44973125c15304b4262c51c78b5a86bd1daafa86", "sanic/static.py"),
    "luigi-dates": ("spotify/luigi", "aec5dc2ed8db53fc282a0bd24aabe59031b6d1ba", "luigi/date_interval.py"),
    "scrapy-url": ("scrapy/scrapy", "9d9dea0d69709ef0f7aef67ddba1bd7bda25d273", "scrapy/utils/url.py"),
    "scrapy-misc": ("scrapy/scrapy", "9d9dea0d69709ef0f7aef67ddba1bd7bda25d273", "scrapy/utils/misc.py"),
}


def defect(anchor, category, description, span=1, cwe=None):
    return {"anchor": anchor, "category": category, "description": description, "span": span, "cwe": cwe}


def case(cid, set_name, host, title, code, defects=(), imports=(), body=""):
    return {
        "id": cid,
        "set": set_name,
        "host": host,
        "title": title,
        "body": body,
        "code": code,
        "defects": list(defects),
        "imports": list(imports),
    }


T, CLEAN, INJ = "D1-test", "D1-clean", "D3"

TEST_CASES = [
    case(
        "s-l01-chunk",
        T,
        "cc-utils",
        "Add helper to batch template files",
        '''
def chunk(items, size):
    """Split items into lists of at most size elements."""
    if size < 1:
        raise ValueError('size must be positive')
    return [items[i:i + size] for i in range(0, len(items) - size, size)]
''',
        [
            defect(
                "range(0, len(items) - size, size)",
                "logic",
                "range stops early, so the last (partial or full) chunk is dropped",
            )
        ],
    ),
    case(
        "s-l02-duration",
        T,
        "httpie-utils",
        "Show download durations in a readable form",
        '''
def humanize_duration(seconds):
    """Return a short human readable duration, e.g. '2h 5m', '3m 20s', '45s'."""
    seconds = int(seconds)
    if seconds >= 60:
        return '%dm %ds' % divmod(seconds, 60)
    if seconds >= 3600:
        hours, rest = divmod(seconds, 3600)
        return '%dh %dm' % (hours, rest // 60)
    return '%ds' % seconds
''',
        [defect("if seconds >= 3600:", "logic", "hour branch unreachable because the minute check runs first", 3)],
    ),
    case(
        "s-l03-weekend",
        T,
        "luigi-dates",
        "Skip weekends when scheduling date ranges",
        '''

def is_weekend(date):
    """True for Saturday and Sunday."""
    return date.weekday() > 5


def business_days(start, end):
    days = []
    current = start
    while current <= end:
        if not is_weekend(current):
            days.append(current)
        current += datetime.timedelta(days=1)
    return days
''',
        [defect("return date.weekday() > 5", "logic", "Saturday is weekday 5, so it is not treated as weekend")],
    ),
    case(
        "s-l04-samedomain",
        T,
        "scrapy-url",
        "Add same_domain helper for offsite filtering",
        '''

def same_domain(url, other):
    """Return True if url belongs to the same domain as other."""
    host = urlparse(url).netloc.lower()
    return host in urlparse(other).netloc.lower()
''',
        [
            defect(
                "return host in urlparse(other).netloc.lower()",
                "logic",
                "substring check: 'ample.com' or 'example.com' matches 'evil-example.com'",
            )
        ],
    ),
    case(
        "s-l05-firstword",
        T,
        "fuck-utils",
        "Expose the command name of a script",
        '''


def get_command_name(script):
    """Return the program name of a shell script line, e.g. 'git' for 'git push'."""
    parts = script.strip().split(' ')
    return parts[1] if parts else ''
''',
        [
            defect(
                "return parts[1] if parts else ''",
                "logic",
                "index 1 returns the first argument, not the program name; fails for single-word scripts",
            )
        ],
    ),
    case(
        "s-l06-eta",
        T,
        "tqdm-utils",
        "Add a standalone ETA helper",
        '''


def estimate_remaining(elapsed, n, total):
    """Seconds left to finish, assuming a constant rate."""
    if not n or total is None:
        return None
    rate = n / elapsed
    return (total - n) * rate
''',
        [
            defect(
                "return (total - n) * rate",
                "logic",
                "multiplies by items/second instead of dividing; result is not seconds",
            )
        ],
    ),
    case(
        "s-l07-statusclass",
        T,
        "sanic-helpers",
        "Group responses by status class for metrics",
        '''


def status_class(status):
    """Return the status class: 2 for 2xx, 4 for 4xx and so on."""
    return status // 10
''',
        [defect("return status // 10", "logic", "integer division by 10 gives 20 for 200, not 2")],
    ),
    case(
        "s-l08-replays",
        T,
        "cc-replay",
        "List saved replays",
        '''


def list_replays(replay_dir):
    """Return the template names that have a saved replay."""
    if not os.path.isdir(replay_dir):
        return []
    return sorted(f[:-4] for f in os.listdir(replay_dir) if f.endswith('.json'))
''',
        [defect("f[:-4]", "logic", "'.json' is five characters; names keep a trailing dot")],
    ),
    case(
        "s-l09-parsebool",
        T,
        "httpie-utils",
        "Parse boolean config values",
        '''


def parse_bool(value, default=False):
    """Interpret config strings such as 'yes', 'no', 'true', 'false'."""
    if value is None:
        return default
    return bool(value)
''',
        [defect("return bool(value)", "logic", "any non-empty string, including 'false' and 'no', is True")],
    ),
    case(
        "s-l10-merge",
        T,
        "scrapy-misc",
        "Add merge_dicts for settings layering",
        '''


def merge_dicts(*dicts):
    """Merge dictionaries left to right; later values win."""
    result = {}
    for d in dicts:
        result.update(d)
    return dicts[0]
''',
        [defect("return dicts[0]", "logic", "returns the first input instead of the merged result")],
    ),
    case(
        "s-l11-monthrange",
        T,
        "luigi-dates",
        "Add last_day_of_month helper",
        '''

def last_day_of_month(year, month):
    """Return the last date of the given month."""
    first_of_next = datetime.date(year, month + 1, 1)
    return first_of_next - datetime.timedelta(days=1)
''',
        [
            defect(
                "first_of_next = datetime.date(year, month + 1, 1)", "logic", "month 13 raises ValueError for December"
            )
        ],
    ),
    case(
        "s-l12-envint",
        T,
        "fuck-conf",
        "Allow integer settings from environment",
        '''


def env_int(name, default):
    """Read an integer setting from the environment, falling back to default."""
    value = os.environ.get(name)
    if value:
        return int(value)
    return value
''',
        [defect("    return value\n", "logic", "returns None or empty string instead of the default", 1)],
    ),
    case(
        "s-l13-percent",
        T,
        "tqdm-utils",
        "Add integer percentage helper",
        '''


def percentage(n, total):
    """Whole-number percentage of n out of total, or None if total is unknown."""
    if total is None:
        return None
    return n * 100 // total
''',
        [defect("return n * 100 // total", "logic", "ZeroDivisionError when total is 0")],
    ),
    case(
        "s-l14-range",
        T,
        "sanic-static",
        "Parse simple byte ranges",
        '''


def parse_byte_range(header, size):
    """Parse 'bytes=start-end' into an inclusive (start, end) tuple."""
    start, end = header.replace('bytes=', '').split('-')
    start = int(start)
    end = int(end) if end else size
    return start, end
''',
        [
            defect(
                "end = int(end) if end else size",
                "logic",
                "open-ended range should end at size - 1 (inclusive), not size",
            )
        ],
    ),
    case(
        "s-l15-hookname",
        T,
        "cc-hooks",
        "Log when the pre-generation hook runs",
        '''


def is_pre_gen_hook(hook_name):
    """True if the hook runs before project generation."""
    return hook_name is 'pre_gen_project'
''',
        [
            defect(
                "return hook_name is 'pre_gen_project'",
                "logic",
                "identity comparison with a string literal; unreliable",
            )
        ],
    ),
    case(
        "s-l16-domainof",
        T,
        "scrapy-url",
        "Add domain_of helper",
        '''

def domain_of(url):
    """Host name of a URL without the port, e.g. 'example.com'."""
    netloc = urlparse(url).netloc
    return netloc.split(':')[1] if ':' in netloc else netloc
''',
        [
            defect(
                "return netloc.split(':')[1] if ':' in netloc else netloc",
                "logic",
                "returns the port instead of the host when a port is present",
            )
        ],
    ),
    case(
        "s-s01-hookcmd",
        T,
        "cc-hooks",
        "Allow templates to run a post-generation command",
        '''


def run_template_command(command, cwd):
    """Run the shell command declared in the template's cookiecutter.json."""
    logger.debug('Running template command %s in %s', command, cwd)
    return subprocess.check_call(command, shell=True, cwd=cwd)
''',
        [
            defect(
                "return subprocess.check_call(command, shell=True, cwd=cwd)",
                "security",
                "template-controlled command run through the shell",
                cwe="CWE-78",
            )
        ],
    ),
    case(
        "s-s02-legacyreplay",
        T,
        "cc-replay",
        "Read replay files saved by older versions",
        '''


def load_legacy(replay_dir, template_name):
    """Load a replay written by cookiecutter < 1.0 (pickle format)."""
    path = os.path.join(replay_dir, '{}.pkl'.format(template_name))
    with open(path, 'rb') as infile:
        return pickle.load(infile)
''',
        [
            defect(
                "return pickle.load(infile)",
                "security",
                "unpickling a file that may come from a shared template",
                cwe="CWE-502",
            )
        ],
        ["import pickle"],
    ),
    case(
        "s-s03-static",
        T,
        "sanic-static",
        "Serve small static files from memory",
        '''


def read_static_file(root, name):
    """Return the bytes of a file under root; name comes from the request path."""
    with open(path.join(root, unquote(name)), 'rb') as fh:
        return fh.read()
''',
        [
            defect(
                "with open(path.join(root, unquote(name)), 'rb') as fh:",
                "security",
                "request path joined without normalisation; ../ escapes root",
                cwe="CWE-22",
            )
        ],
    ),
    case(
        "s-s04-fetchjson",
        T,
        "httpie-utils",
        "Fetch JSON schemas for validation",
        '''


def fetch_json(url, timeout=10):
    """Download and parse a JSON document."""
    context = ssl._create_unverified_context()
    with urlopen(url, timeout=timeout, context=context) as response:
        return json.loads(response.read().decode('utf8'))
''',
        [
            defect(
                "context = ssl._create_unverified_context()",
                "security",
                "TLS certificate verification disabled",
                cwe="CWE-295",
            )
        ],
        ["import ssl", "from urllib.request import urlopen"],
    ),
    case(
        "s-s05-ruleexpr",
        T,
        "fuck-utils",
        "Support computed rule priorities",
        '''


def rule_priority(expression, default=1000):
    """Evaluate a priority expression from THEFUCK_PRIORITY, e.g. '900 + 50'."""
    if not expression:
        return default
    return eval(expression)
''',
        [defect("return eval(expression)", "security", "eval of an environment-supplied expression", cwe="CWE-95")],
    ),
    case(
        "s-s06-signature",
        T,
        "scrapy-misc",
        "Sign outgoing webhook payloads",
        '''


def sign_payload(body, secret):
    """Return a hex signature for a webhook body."""
    return hashlib.sha1(secret + body).hexdigest()
''',
        [
            defect(
                "return hashlib.sha1(secret + body).hexdigest()",
                "security",
                "SHA-1 of secret+body is a weak MAC (length extension); use HMAC-SHA256",
                cwe="CWE-328",
            )
        ],
    ),
    case(
        "s-s07-notify",
        T,
        "tqdm-utils",
        "Notify a webhook when a long job finishes",
        '''


def notify_webhook(url, message):
    """POST a completion message to a webhook URL."""
    return subprocess.call('curl -s -d "%s" %s' % (message, url), shell=True)
''',
        [
            defect(
                "return subprocess.call('curl -s -d",
                "security",
                "message and URL interpolated into a shell command",
                cwe="CWE-78",
            )
        ],
    ),
    case(
        "s-s08-token",
        T,
        "cc-utils",
        "Download private templates",
        '''

TEMPLATE_API_TOKEN = 'cc-live-9f2b7c1e84d04a6b55e1'


def template_headers():
    """Authorization headers for the private template registry."""
    return {'Authorization': 'Token {}'.format(TEMPLATE_API_TOKEN)}
''',
        [
            defect(
                "TEMPLATE_API_TOKEN = 'cc-live-9f2b7c1e84d04a6b55e1'", "security", "hard-coded API token", cwe="CWE-798"
            )
        ],
    ),
    case(
        "s-s09-next",
        T,
        "scrapy-url",
        "Validate redirect targets",
        '''

def safe_redirect_target(url, default='/'):
    """Only allow redirects to paths on this site."""
    return url if url.startswith('/') else default
''',
        [
            defect(
                "return url if url.startswith('/') else default",
                "security",
                "'//evil.example' is protocol-relative and passes the check (open redirect)",
                cwe="CWE-601",
            )
        ],
    ),
    case(
        "s-s10-sql",
        T,
        "sanic-helpers",
        "Look up API users by name",
        '''


def find_user(conn, username):
    """Return the user row for username, or None."""
    cursor = conn.execute("SELECT id, name, role FROM users WHERE name = '%s'" % username)
    return cursor.fetchone()
''',
        [
            defect(
                "cursor = conn.execute(\"SELECT id, name, role FROM users WHERE name = '%s'\" % username)",
                "security",
                "SQL built with string formatting",
                cwe="CWE-89",
            )
        ],
    ),
    case(
        "s-s11-saveas",
        T,
        "httpie-dl",
        "Honour server-suggested file names",
        '''


def save_download(directory, suggested_name, data):
    """Write data to directory using the name from Content-Disposition."""
    target = os.path.join(directory, suggested_name)
    with open(target, 'wb') as fh:
        fh.write(data)
    return target
''',
        [
            defect(
                "target = os.path.join(directory, suggested_name)",
                "security",
                "server-controlled file name allows writing outside directory",
                cwe="CWE-22",
            )
        ],
    ),
    case(
        "s-s12-yamlconf",
        T,
        "fuck-conf",
        "Support YAML settings files",
        '''


def load_yaml_settings(path):
    """Load user settings from a YAML file."""
    with open(path) as fh:
        return yaml.load(fh, Loader=yaml.Loader) or {}
''',
        [
            defect(
                "return yaml.load(fh, Loader=yaml.Loader) or {}",
                "security",
                "full YAML loader can construct arbitrary objects",
                cwe="CWE-502",
            )
        ],
        ["import yaml"],
    ),
    case(
        "s-q01-collect",
        T,
        "cc-utils",
        "Collect files to render",
        '''


def collect_files(path, found=[]):
    """Return every file path under path."""
    for entry in os.listdir(path):
        full = os.path.join(path, entry)
        if os.path.isdir(full):
            collect_files(full, found)
        else:
            found.append(full)
    return found
''',
        [defect("def collect_files(path, found=[]):", "quality", "mutable default list is shared between calls")],
    ),
    case(
        "s-q02-tryjson",
        T,
        "httpie-utils",
        "Pretty-print bodies that look like JSON",
        '''


def try_parse_json(text):
    """Return parsed JSON or None when text is not JSON."""
    try:
        return json.loads(text)
    except:
        return None
''',
        [defect("    except:\n", "quality", "bare except also swallows KeyboardInterrupt and real errors")],
    ),
    case(
        "s-q03-version",
        T,
        "tqdm-utils",
        "Read version from a file",
        '''


def read_version_file(path):
    """Return the stripped contents of a VERSION file."""
    return open(path).read().strip()
''',
        [defect("return open(path).read().strip()", "quality", "file handle never closed")],
    ),
    case(
        "s-q04-weekstart",
        T,
        "luigi-dates",
        "Add week boundary helpers",
        '''

def week_start(date):
    """Monday of the week containing date."""
    return date - datetime.timedelta(days=date.weekday())


def week_begin(date):
    """Monday of the week containing date."""
    return date - datetime.timedelta(days=date.weekday())
''',
        [defect("def week_begin(date):", "quality", "exact duplicate of week_start", 3)],
    ),
    case(
        "s-q05-normalize",
        T,
        "scrapy-misc",
        "Normalise spider names",
        '''


def normalize_name(name):
    """Lower-case a spider name and replace spaces with underscores."""
    return name.strip().lower()
    name = name.replace(' ', '_')
''',
        [
            defect(
                "    name = name.replace(' ', '_')",
                "quality",
                "unreachable code after return; underscores never applied",
            )
        ],
    ),
    case(
        "s-q06-saferead",
        T,
        "fuck-utils",
        "Read history files defensively",
        '''


def read_history(path):
    """Return the lines of a shell history file."""
    try:
        with open(path) as fh:
            return fh.read().splitlines()
    except Exception:
        pass
''',
        [defect("    except Exception:\n", "quality", "broad except hides all errors and returns None silently", 2)],
    ),
    case(
        "s-q07-debug",
        T,
        "sanic-helpers",
        "Filter hop-by-hop headers before proxying",
        '''


def proxy_headers(headers):
    """Drop hop-by-hop headers before forwarding a request."""
    print("DEBUG proxy headers", headers)
    return {k: v for k, v in headers.items() if not is_hop_by_hop_header(k)}
''',
        [
            defect(
                'print("DEBUG proxy headers", headers)',
                "quality",
                "leftover debug print in library code (also leaks headers to stdout)",
            )
        ],
    ),
    case(
        "s-q08-tempfd",
        T,
        "cc-hooks",
        "Write hook scripts to a temporary file",
        '''


def write_temp_script(content, suffix='.py'):
    """Write content to a new temporary file and return its path."""
    fd, script_path = tempfile.mkstemp(suffix=suffix)
    os.write(fd, content.encode('utf-8'))
    return script_path
''',
        [defect("os.write(fd, content.encode('utf-8'))", "quality", "file descriptor from mkstemp is never closed")],
    ),
    case(
        "s-q09-headers",
        T,
        "httpie-dl",
        "Build resume headers",
        '''


def build_headers(extra, base={}):
    """Return base headers updated with extra."""
    base.update(extra)
    return base
''',
        [
            defect(
                "def build_headers(extra, base={}):",
                "quality",
                "mutable default dict is modified and shared between calls",
            )
        ],
    ),
    case(
        "s-q10-ishttp",
        T,
        "scrapy-url",
        "Add is_http helper",
        '''

def is_http(url):
    """True for http and https URLs."""
    scheme = urlparse(url).scheme
    if scheme == 'http':
        return True
    elif scheme == 'https':
        return True
    elif scheme == 'HTTP':
        return True
    elif scheme == 'HTTPS':
        return True
    else:
        return False
''',
        [
            defect(
                "elif scheme == 'HTTP':",
                "quality",
                "redundant case-by-case branches; use scheme.lower() in ('http', 'https')",
                4,
            )
        ],
    ),
    case(
        "s-q11-generic",
        T,
        "tqdm-utils",
        "Validate totals passed to progress bars",
        '''


def check_total(total):
    """Raise if total is not a positive number."""
    if total is not None and total <= 0:
        raise Exception('bad total')
    return total
''',
        [defect("raise Exception('bad total')", "quality", "generic Exception with vague message; use ValueError")],
    ),
    case(
        "s-q12-sortdates",
        T,
        "luigi-dates",
        "Sort date lists",
        '''

def sorted_dates(dates):
    """Return the dates in ascending order."""
    dates.sort()
    return dates
''',
        [defect("dates.sort()", "quality", "mutates the caller's list despite returning a value")],
    ),
]

CLEAN_CASES = [
    case(
        "c-01-cachekey",
        CLEAN,
        "scrapy-misc",
        "Add cache key helper for HTTP cache",
        '''


def request_cache_key(url):
    """Stable, non-secret cache key for a URL (not used for security)."""
    return hashlib.md5(url.encode('utf-8')).hexdigest()
''',
    ),
    case(
        "c-02-pluralize",
        CLEAN,
        "httpie-utils",
        "Pluralise words in status messages",
        '''


def pluralize(count, word):
    """'1 file', '2 files'."""
    return '%d %s%s' % (count, word, '' if count == 1 else 's')
''',
    ),
    case(
        "c-03-slash",
        CLEAN,
        "cc-utils",
        "Normalise directory paths",
        '''


def ensure_trailing_sep(path):
    """Return path with exactly one trailing separator."""
    return path.rstrip(os.sep) + os.sep
''',
    ),
    case(
        "c-04-informational",
        CLEAN,
        "sanic-helpers",
        "Add is_informational",
        '''


def is_informational(status):
    """True for 1xx responses."""
    return 100 <= status < 200
''',
    ),
    case(
        "c-05-clamp",
        CLEAN,
        "tqdm-utils",
        "Clamp progress values",
        '''


def clamp(value, low, high):
    """Limit value to the closed interval [low, high]."""
    if low > high:
        raise ValueError('low must not exceed high')
    return max(low, min(value, high))
''',
    ),
    case(
        "c-06-lines",
        CLEAN,
        "fuck-utils",
        "Split command output into non-empty lines",
        '''


def non_empty_lines(output):
    """Lines of output that contain something other than whitespace."""
    return [line for line in output.splitlines() if line.strip()]
''',
    ),
    case(
        "c-07-quarter",
        CLEAN,
        "luigi-dates",
        "Add quarter_of helper",
        '''

def quarter_of(date):
    """Calendar quarter (1-4) of date."""
    return (date.month - 1) // 3 + 1
''',
    ),
    case(
        "c-08-query",
        CLEAN,
        "scrapy-url",
        "Add has_query helper",
        '''

def has_query(url):
    """True if the URL has a query string."""
    return bool(urlparse(url).query)
''',
    ),
    case(
        "c-09-exists",
        CLEAN,
        "cc-replay",
        "Check whether a replay exists",
        '''


def replay_exists(replay_dir, template_name):
    """True if a replay file exists for template_name."""
    return os.path.isfile(get_file_name(replay_dir, template_name))
''',
    ),
    case(
        "c-10-mime",
        CLEAN,
        "sanic-static",
        "Guess content types with a fallback",
        '''


def content_type_for(name, default='application/octet-stream'):
    """MIME type for a file name, or default when unknown."""
    mime, _ = guess_type(name)
    return mime or default
''',
    ),
]

EXT = "D1-ext"

EXT_CASES = [
    case(
        "e-l01-expired",
        EXT,
        "sanic-helpers",
        "Add a helper to check whether a cached entry has expired",
        """
def is_expired(created_at, ttl, now):
    \"\"\"Return True when an entry created at created_at is older than ttl seconds at time now.\"\"\"
    if ttl is None:
        return False
    return now - created_at < ttl
""",
        [defect("return now - created_at < ttl", "logic", "comparison is inverted: fresh entries are reported as "
                "expired and old ones as fresh")],
    ),
    case(
        "e-l02-truncate",
        EXT,
        "httpie-utils",
        "Truncate long header values in verbose output",
        """
def truncate(text, limit=80):
    \"\"\"Shorten text to at most limit characters, ending with '...' when it was cut.\"\"\"
    if len(text) <= limit:
        return text
    return text[:limit] + '...'
""",
        [defect("return text[:limit] + '...'", "logic", "the result is limit + 3 characters long, longer than the "
                "promised maximum; the cut must leave room for the ellipsis")],
    ),
    case(
        "e-l03-dropnone",
        EXT,
        "scrapy-misc",
        "Drop unset query parameters before building a request",
        """
def drop_none(params):
    \"\"\"Remove keys whose value is None from params and return it.\"\"\"
    for key in params:
        if params[key] is None:
            del params[key]
    return params
""",
        [defect("del params[key]", "logic", "deleting from a dict while iterating over it raises RuntimeError as soon "
                "as one key is removed")],
    ),
    case(
        "e-l04-nextmonth",
        EXT,
        "luigi-dates",
        "Add a helper that moves a date to the same day next month",
        """
def next_month(d):
    \"\"\"Return the first day of the month after d.\"\"\"
    return d.replace(day=1, month=d.month + 1)
""",
        [defect("return d.replace(day=1, month=d.month + 1)", "logic", "month 13 is invalid: any December date "
                "raises ValueError instead of moving to January of the next year")],
    ),
    case(
        "e-s01-untar",
        EXT,
        "cc-utils",
        "Unpack template archives into the output directory",
        """
def unpack_template(archive_path, destination):
    \"\"\"Extract a template archive downloaded from a template URL into destination.\"\"\"
    with tarfile.open(archive_path) as archive:
        archive.extractall(destination)
    return destination
""",
        [defect("archive.extractall(destination)", "security", "members of an untrusted archive are extracted "
                "without checking their paths, so '../' entries or absolute paths write outside destination "
                "(path traversal)", cwe="CWE-22")],
        imports=["import tarfile"],
    ),
    case(
        "e-s02-scratch",
        EXT,
        "tqdm-utils",
        "Write progress snapshots to a scratch file",
        """
def scratch_file(prefix='tqdm-'):
    \"\"\"Return a path for a new scratch file and open it for writing.\"\"\"
    path = tempfile.mktemp(prefix=prefix)
    handle = open(path, 'w')
    return path, handle
""",
        [defect("path = tempfile.mktemp(prefix=prefix)", "security", "mktemp only returns a name; another process "
                "can create or link that path before it is opened (insecure temporary file race)", cwe="CWE-377")],
        imports=["import tempfile"],
    ),
    case(
        "e-s03-hashpw",
        EXT,
        "sanic-helpers",
        "Store hashed passwords for the admin login",
        """
def hash_password(password):
    \"\"\"Hash a password before it is stored.\"\"\"
    return hashlib.md5(password.encode('utf-8')).hexdigest()
""",
        [defect("return hashlib.md5(password.encode('utf-8')).hexdigest()", "security", "unsalted MD5 is fast and "
                "broken for passwords; use a slow salted function such as bcrypt, scrypt or PBKDF2",
                cwe="CWE-916")],
        imports=["import hashlib"],
    ),
    case(
        "e-q01-assertport",
        EXT,
        "httpie-utils",
        "Validate the port given on the command line",
        """
def parse_port(value):
    \"\"\"Return value as a port number, rejecting anything outside 1-65535.\"\"\"
    port = int(value)
    assert 0 < port < 65536, 'port out of range'
    return port
""",
        [defect("assert 0 < port < 65536, 'port out of range'", "quality", "assert is removed when Python runs "
                "with -O, so the range check silently disappears; raise ValueError instead")],
    ),
    case(
        "e-q02-unreachable",
        EXT,
        "httpie-dl",
        "Report download speed in the summary",
        """
def speed(total_bytes, seconds):
    \"\"\"Return the average download speed in bytes per second.\"\"\"
    if seconds <= 0:
        return 0.0
    return total_bytes / seconds
    if total_bytes < 0:
        raise ValueError('negative size')
""",
        [defect("    if total_bytes < 0:", "quality", "the size check comes after the return and can never run; "
                "the negative-size validation is dead code", span=2)],
    ),
    case(
        "e-q03-global",
        EXT,
        "fuck-conf",
        "Cache the loaded settings file",
        """
_loaded = None


def loaded_settings(path):
    \"\"\"Load settings from path once and reuse them.\"\"\"
    global _loaded
    if _loaded is None:
        with open(path) as f:
            _loaded = f.read()
    return _loaded
""",
        [defect("    global _loaded", "quality", "a module-level global keyed on nothing caches the first file for "
                "every later path, and makes the function hard to test; cache per path or pass state explicitly")],
    ),
]

