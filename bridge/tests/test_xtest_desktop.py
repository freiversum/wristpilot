"""XTest sink: Zwift inside Tretlager's Wine virtual desktop counts as the Zwift window."""

from wristpilot_bridge.sinks import ZWIFT_DESKTOP_TITLE
from wristpilot_bridge.sinks.xtest import XTestSink


class FakeX11:
    def __init__(self, windows, active=0):
        self.windows, self._active = windows, active   # {id: (wm_class, title)}

    def find(self, wm_class, title=None):
        return [w for w, (c, t) in self.windows.items() if c == wm_class and (title is None or t == title)]

    def active(self):
        return self._active


def sink(fake):
    s = XTestSink.__new__(XTestSink)
    s.x11, s.wm_class, s.desktop_title = fake, "zwiftapp.exe", ZWIFT_DESKTOP_TITLE
    return s


def test_direct_window_first():
    s = sink(FakeX11({1: ("zwiftapp.exe", "Zwift"), 2: ("explorer.exe", ZWIFT_DESKTOP_TITLE)}, active=1))
    assert s._windows() == [1]
    assert s.window().focused


def test_wine_desktop_when_zwift_is_inside_it():
    s = sink(FakeX11({2: ("explorer.exe", ZWIFT_DESKTOP_TITLE), 3: ("explorer.exe", "Wine Desktop")}, active=2))
    assert s._windows() == [2]
    w = s.window()
    assert w.running and w.focused


def test_other_wine_desktops_do_not_count():
    s = sink(FakeX11({3: ("explorer.exe", "Wine Desktop")}))
    assert not s.window().running
