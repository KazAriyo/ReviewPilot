from seeded_cases import case, defect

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
