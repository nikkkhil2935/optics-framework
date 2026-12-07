"""The repeat observation respects Appium's current native or web session."""
import json
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from optics_framework.common.driver_interface import StepObservation
from selenium.common.exceptions import WebDriverException

from optics_framework.engines.drivers.repeat_web import PerformanceObservation, WEBDRIVER_REPEAT_SOURCE, webdriver_repeat_source
from tests.units.fake_appium import AppiumServer, appium_driver


@pytest.mark.parametrize("platform", ["android", "html"])
def test_appium_observes_the_current_context(monkeypatch, platform):
    driver = appium_driver(monkeypatch, AppiumServer(), {"platformName": "Android"})
    assert driver.observe_repeat_step() is None
    snapshot = "<html><input value='changed'></html>"
    remote = SimpleNamespace(page_source="<hierarchy/>", execute_script=Mock(return_value=snapshot))
    monkeypatch.setattr(driver, "driver", remote)
    monkeypatch.setattr(driver, "native_ui_platform", lambda: None if platform == "html" else platform)
    monkeypatch.setattr(driver, "is_web_page", lambda: platform == "html")
    observed = driver.observe_repeat_step()
    assert observed == StepObservation("appium_" + platform, snapshot if platform == "html" else "<hierarchy/>")
    if platform == "html":
        remote.execute_script.assert_called_once_with(WEBDRIVER_REPEAT_SOURCE)
    else:
        remote.execute_script.assert_not_called()


def _event(window, method, request_id, **params):
    return {"message": json.dumps({"webview": window, "message": {
        "method": "Network." + method, "params": {"requestId": request_id, **params},
    }})}


def test_network_observation_scopes_redirects_and_completed_requests():
    tracker = PerformanceObservation()
    remote = SimpleNamespace(current_window_handle="CDwindow-one", execute=Mock())
    remote.execute.side_effect = [
        {"value": [
            _event("one", "requestWillBeSent", "a", type="Fetch", request={"url": "private"}),
            _event("one", "requestWillBeSent", "a", type="Fetch"),
            _event("two", "requestWillBeSent", "a", type="XHR"),
        ]},
        {"value": [_event("one", "loadingFailed", "a")]},
        {"value": []},
    ]
    assert tracker.read(remote) == {"fetch": 1}
    assert tracker.read(remote) == {}
    remote.current_window_handle = "CDwindow-two"
    assert tracker.read(remote) == {"xhr": 1}
    assert "private" not in repr(tracker.__dict__.get("_pending"))


def test_network_observation_does_not_report_unsupported_or_unseen_as_idle():
    tracker = PerformanceObservation()
    remote = SimpleNamespace(current_window_handle="one", execute=Mock(side_effect=[
        {"value": []}, WebDriverException("performance unavailable"),
    ]))
    assert tracker.read(remote) is None
    assert tracker.read(remote) is None
    assert tracker.read(remote) is None
    assert remote.execute.call_count == 2
    new = SimpleNamespace(current_window_handle="one", execute=Mock(return_value={"value": [
        _event("one", "requestWillBeSent", "b", type="Document"),
        _event("one", "loadingFinished", "b"),
    ]}))
    assert tracker.read(new) == {}


def test_script_refusal_retains_static_page_source():
    remote = SimpleNamespace(page_source="<html/>", execute_script=Mock(side_effect=WebDriverException("unsupported")))
    assert webdriver_repeat_source(remote) == "<html/>"
