import hashlib

from django.conf import settings
from django.core.cache import cache


def _key(email):
    normalized = (email or '').strip().lower()
    digest = hashlib.sha256(normalized.encode()).hexdigest()
    return f'login-failures:{digest}'


def is_login_blocked(email):
    return cache.get(_key(email), 0) >= settings.LOGIN_FAILURE_LIMIT


def register_login_failure(email):
    key = _key(email)
    if cache.add(key, 1, settings.LOGIN_FAILURE_WINDOW_SECONDS):
        return
    try:
        cache.incr(key)
    except ValueError:
        cache.set(key, 1, settings.LOGIN_FAILURE_WINDOW_SECONDS)


def reset_login_failures(email):
    cache.delete(_key(email))
