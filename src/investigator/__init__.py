"""Junior AI Investigator: a local assistant for reviewing flagged referrals."""

from importlib.metadata import PackageNotFoundError, version

try:
    __version__ = version("junior-ai-investigator")
except PackageNotFoundError:  # pragma: no cover - only when running from an uninstalled tree
    __version__ = "0.0.0"

__all__ = ["__version__"]
