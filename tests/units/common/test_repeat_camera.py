"""A repeat observation can fall back to a configured capture-only source."""
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np

from optics_framework.common.runner.repeat_trace import RepeatRecorder, TraceTarget
from optics_framework.engines.elementsources.camera_screenshot import CameraScreenshot


def _recorder(tmp_path, sources, driver):
    session = SimpleNamespace(
        devices={}, driver=SimpleNamespace(active_instance=driver, instances=[driver]),
        optics=SimpleNamespace(built_element_sources=lambda: tuple(sources)),
        on_device=lambda call, *args: call(*args),
    )
    return RepeatRecorder(TraceTarget(Path(tmp_path) / "part.jsonl", "test", b"k" * 32), session)


def test_repeat_fallback_uses_only_the_active_device_and_keeps_no_frame(tmp_path):
    driver = Mock()
    driver.observe_repeat_step.return_value = None
    unrelated = Mock(driver=object())
    source = Mock(driver=driver)
    source.observe_repeat_frame.return_value = np.full((32, 40, 3), 128, dtype=np.uint8)
    recorder = _recorder(tmp_path, [unrelated, source], driver)
    before = recorder._read_screen()
    assert before["pending_requests"] is None
    assert len(before["fingerprint"]) == 64
    assert recorder._read_screen() == before
    source.observe_repeat_frame.return_value[0:16] = 240
    assert recorder._read_screen()["fingerprint"] != before["fingerprint"]
    unrelated.observe_repeat_frame.assert_not_called()
    assert not list(tmp_path.iterdir())


def test_uninitialized_camera_observation_does_not_calibrate():
    camera = Mock(find_screen=True, _deskew=None)
    assert CameraScreenshot.observe_repeat_frame(camera) is None
    camera._capture_frame.assert_not_called()
