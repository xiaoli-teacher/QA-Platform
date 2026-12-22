"""Mask common credentials in record views and exported reports without altering execution data."""
import json
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit


def sensitive(name):
    name = str(name).lower().replace("-", "_")
    return (name in {"authorization", "proxy_authorization", "cookie", "set_cookie", "password", "passwd", "api_key", "apikey"}
            or name.endswith(("token", "secret", "password", "private_key", "signing_key")))


def redact(value):
    secrets = set()

    def walk(item, collect=False):
        if isinstance(item, dict):
            result = {}
            for key, child in item.items():
                if sensitive(key) and child not in (None, ""):
                    if collect and isinstance(child, str):
                        secrets.add(child)
                    result[key] = "***"
                else:
                    result[key] = walk(child, collect)
            return result
        if isinstance(item, list):
            return [walk(child, collect) for child in item]
        if isinstance(item, str):
            try:
                parsed = json.loads(item)
            except (ValueError, RecursionError):
                parsed = None
            if isinstance(parsed, (dict, list)):
                masked = walk(parsed, collect)
                if masked != parsed:
                    return json.dumps(masked, ensure_ascii=False)
            try:
                url = urlsplit(item)
                if url.scheme in ("http", "https") and url.netloc:
                    query = parse_qsl(url.query, keep_blank_values=True)
                    if any(sensitive(key) for key, _ in query):
                        if collect:
                            secrets.update(child for key, child in query if sensitive(key) and child)
                        item = urlunsplit(url._replace(query=urlencode([(key, "***" if sensitive(key) else child) for key, child in query])))
            except ValueError:
                pass
            if not collect:
                for secret in sorted(secrets, key=len, reverse=True):
                    if len(secret) >= 4:
                        item = item.replace(secret, "***")
            return item
        return item

    walk(value, True)
    return walk(value)
