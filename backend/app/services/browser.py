"""One lazily started Playwright browser, owned by one worker thread."""
import queue
import threading
from urllib.parse import urlparse

from playwright.sync_api import sync_playwright

from app.config import settings


def validate_url(url: str) -> str:
    if urlparse(url).scheme not in {"http", "https"}:
        raise ValueError("Use an http:// or https:// URL")
    return url


class BrowserWorker:
    def __init__(self):
        self._jobs = queue.Queue()
        self._ready = threading.Event()
        self._startup_error = None
        self._closed = False
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()

    def _loop(self):
        try:
            with sync_playwright() as playwright:
                browser = playwright.chromium.launch(headless=settings.headless)
                try:
                    page = browser.new_page()
                    page.set_default_timeout(15000)
                    self._ready.set()
                    while True:
                        fn, result = self._jobs.get()
                        if fn is None:
                            break
                        try:
                            result.put((True, fn(page)))
                        except Exception as exc:
                            result.put((False, exc))
                finally:
                    browser.close()
        except Exception as exc:
            self._startup_error = exc
            self._ready.set()

    def run(self, fn):
        if self._closed:
            raise RuntimeError("Browser worker has closed")
        if not self._ready.wait(timeout=30):
            raise RuntimeError("Browser startup timed out")
        if self._startup_error:
            raise RuntimeError(f"Could not start Chromium: {self._startup_error}")
        result = queue.Queue()
        self._jobs.put((fn, result))
        try:
            success, value = result.get(timeout=180)
        except queue.Empty as exc:
            raise RuntimeError("Browser operation timed out; restart the backend") from exc
        if not success:
            raise value
        return value

    def close(self):
        self._closed = True
        self._jobs.put((None, None))
        self._thread.join(timeout=5)


_worker = None
_lock = threading.Lock()


def get_worker():
    global _worker
    with _lock:
        if _worker is None:
            _worker = BrowserWorker()
        return _worker


def close_browser():
    global _worker
    with _lock:
        if _worker is not None:
            _worker.close()
            _worker = None
