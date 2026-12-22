from importlib.metadata import PackageNotFoundError, version

try:
    __version__ = version("reviewpilot")
except PackageNotFoundError:
    __version__ = "0.7.0.dev0"
