"""The repeat observation respects Appium's current native or web session."""
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from optics_framework.common.driver_interface import StepObservation
from optics_framework.engines.drivers.appium import Appium
from optics_framework.engines.drivers.repeat_web import WEBDRIVER_REPEAT_SOURCE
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
