"""Read local deployment settings without executing the .env file."""
import os
import shlex
from pathlib import Path
from urllib.parse import urlsplit

PROJECT_ROOT = Path(__file__).resolve().parents[1]


def read_env(path):
    values = {}
    try:
        lines = path.read_text(encoding='utf-8').splitlines()
    except FileNotFoundError:
        return values
    for number, line in enumerate(lines, 1):
        line = line.strip()
        if not line or line.startswith('#'):
            continue
        key, equals, value = line.partition('=')
        key = key.strip()
        try:
            words = shlex.split(value, comments=True)
            if not equals or not key.isidentifier() or len(words) > 1:
                raise ValueError
        except ValueError:
            raise ValueError(f'{path}:{number}: expected KEY=value (quote values with spaces)') from None
        values[key] = words[0] if words else ''
    return values


local = read_env(PROJECT_ROOT / '.env')


def get(key, default):
    return os.environ.get(key, local.get(key, default))


def path(key, default):
    value = get(key, default)
    if not value.strip():
        raise ValueError(f'{key} must specify a path')
    return PROJECT_ROOT / value


def public_url():
    url = get('MEDIA_DESK_PUBLIC_URL', '')
    if not url:
        return ''
    try:
        parsed = urlsplit(url)
        if (url.isascii() and parsed.scheme == 'https' and parsed.hostname and parsed.username is None
                and (parsed.port is None or parsed.port > 0) and parsed.path in ('', '/')
                and '?' not in url and '#' not in url
                and not any(char.isspace() or char in '<>,"\\' for char in url)):
            return url.rstrip('/') + '/'
    except ValueError:
        pass
    raise ValueError('MEDIA_DESK_PUBLIC_URL must be an HTTPS origin, such as https://batocera.local:8743')
