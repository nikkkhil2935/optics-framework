"""Read-only browser signals shared by WebDriver repeat observations."""

import json
from collections import Counter
from typing import Any

from selenium.common.exceptions import WebDriverException
from selenium.webdriver.remote.command import Command

from optics_framework.common.session_liveness import raise_if_session_dead

REPEAT_SOURCE = """() => {
    if (!document.documentElement) return null;
    const snapshot = document.documentElement.cloneNode(true);
    const live = document.querySelectorAll('input, textarea, option');
    snapshot.querySelectorAll('input, textarea, option').forEach((copy, index) => {
        const control = live[index];
        if (!control) return;
        if (control.tagName === 'OPTION') {
            copy.toggleAttribute('selected', control.selected);
        } else if (control.tagName === 'TEXTAREA') {
            copy.textContent = control.value;
        } else if (control.type === 'checkbox' || control.type === 'radio') {
            copy.toggleAttribute('checked', control.checked);
        } else if (control.type === 'password' || control.type === 'file') {
            copy.removeAttribute('value');
        } else {
            copy.setAttribute('value', control.value);
        }
    });
    return snapshot.outerHTML;
}"""

# WebDriver expects a function body rather than an expression.
WEBDRIVER_REPEAT_SOURCE = "return (" + REPEAT_SOURCE + ")();"

def webdriver_repeat_source(driver: Any) -> str | None:
    """A server that cannot execute scripts can still provide its static page source."""
    try:
        source = driver.execute_script(WEBDRIVER_REPEAT_SOURCE)
    except WebDriverException as exc:
        raise_if_session_dead(exc)
        source = driver.page_source
    return source if isinstance(source, str) else None


class PerformanceObservation:
    """Best-effort ChromeDriver events, scoped to the current window.

    No URLs, headers or bodies survive parsing. Missing/unsupported logs are unknown,
    not an idle browser. A bounded tracker is discarded rather than inventing counts.
    """

    _LIMIT = 10000

    def __init__(self) -> None:
        self._driver: Any = None
        self._available = True
        self._seen: set[str] = set()
        self._pending: dict[tuple[str, str], str] = {}

    def reset(self) -> None:
        self._driver = None
        self._available = True
        self._seen.clear()
        self._pending.clear()

    @staticmethod
    def _scope(handle: str) -> str:
        return handle.removeprefix("CDwindow-")

    def _consume(self, entry: dict) -> None:
        envelope = json.loads(entry["message"])
        scope = self._scope(envelope["webview"])
        message = envelope["message"]
        method = message["method"]
        params = message.get("params", {})
        if method == "Inspector.detached":
            self._seen.discard(scope)
            self._pending = {key: kind for key, kind in self._pending.items() if key[0] != scope}
            return
        if method not in {"Network.requestWillBeSent", "Network.loadingFinished", "Network.loadingFailed",
                          "Network.responseReceived"}:
            return
        request_id = params["requestId"]
        if not isinstance(request_id, str):
            raise ValueError("Invalid request id")
        self._seen.add(scope)
        key = (scope, request_id)
        if method == "Network.requestWillBeSent":
            # Redirects reuse a request id: replace its type rather than incrementing.
            self._pending[key] = str(params.get("type", "Other")).lower()
        elif method == "Network.responseReceived":
            if key in self._pending and "type" in params:
                self._pending[key] = str(params["type"]).lower()
        else:
            self._pending.pop(key, None)

    def read(self, driver: Any) -> dict[str, int] | None:
        if self._driver is not driver:
            self.reset()
            self._driver = driver
        if not self._available:
            return None
        try:
            scope = self._scope(driver.current_window_handle)
            entries = driver.execute(Command.GET_LOG, {"type": "performance"})["value"]
            if not isinstance(entries, list) or len(entries) > self._LIMIT:
                raise ValueError("Performance log unavailable or too large")
            for entry in entries:
                self._consume(entry)
                if len(self._pending) + len(self._seen) > self._LIMIT:
                    raise ValueError("Performance observation exceeded its bounds")
        except (WebDriverException, AttributeError, KeyError, TypeError, ValueError) as exc:
            raise_if_session_dead(exc)
            self._available = False
            self._pending.clear()
            self._seen.clear()
            return None
        if scope not in self._seen:
            return None
        return dict(Counter(kind for (owner, _), kind in self._pending.items() if owner == scope))
