"""HTTPS for the app's own requests: the update check and yt-dlp updates.

A frozen app carries its own Python and OpenSSL, and that OpenSSL looks for CA
certificates in a folder on the machine that built it (for the macOS release,
a Python.framework path on the CI runner). On a user's Mac that folder is
missing, so every HTTPS request failed certificate checks -- the app never
saw a new release. certifi's bundled CA list travels with the app, so it is
used whenever present; the system defaults remain the fallback.
"""
import ssl
from urllib.request import urlopen as _urlopen

_context = None


def ssl_context():
    """One shared TLS context, built on first use."""
    global _context
    if _context is None:
        try:
            import certifi
            _context = ssl.create_default_context(cafile=certifi.where())
        except Exception:
            _context = ssl.create_default_context()
    return _context


def urlopen(request, timeout):
    """urllib's urlopen with the context above."""
    return _urlopen(request, timeout=timeout, context=ssl_context())
