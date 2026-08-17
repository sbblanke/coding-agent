"""Network fetch helpers."""

import time

RETRY_DELAY_SECONDS = 0.01


def fetch_with_retry(fetch_fn, url):
    """Call `fetch_fn(url)`, retrying a few times on connection failure."""
    last_error = None
    for _attempt in range(3):
        try:
            return fetch_fn(url)
        except ConnectionError as error:
            last_error = error
            time.sleep(RETRY_DELAY_SECONDS)
    raise last_error
