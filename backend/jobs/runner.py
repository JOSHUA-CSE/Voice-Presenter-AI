from concurrent.futures import ThreadPoolExecutor
import logging

from django.conf import settings
from django.db import close_old_connections

logger = logging.getLogger(__name__)

_EXECUTOR = ThreadPoolExecutor(max_workers=2, thread_name_prefix="vp-worker")


def submit_background_task(fn, *args, **kwargs):
    """Run a background task via ThreadPoolExecutor (prototype) or synchronously in tests."""
    mode = getattr(settings, "BACKGROUND_EXECUTION_MODE", "thread")
    if mode == "sync":
        return fn(*args, **kwargs)

    def _wrapped():
        close_old_connections()
        try:
            return fn(*args, **kwargs)
        except Exception:
            logger.exception("Unhandled error in background worker task")
        finally:
            close_old_connections()

    return _EXECUTOR.submit(_wrapped)
