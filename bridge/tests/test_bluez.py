"""BlueZ peripheral: watches that used the service are disconnected when it stops."""

import asyncio

import pytest

pytest.importorskip("dbus_fast")
from dbus_fast import Variant  # noqa: E402

from wristpilot_bridge.ble.bluez import BluezPeripheral  # noqa: E402


async def _noop(_data):
    return None


def test_disconnects_only_devices_that_used_the_service():
    p = BluezPeripheral(_noop, b"info")
    calls = []

    async def fake_bluez(path, interface, member, signature="", body=None):
        calls.append((path, interface, member))
        return []

    p._bluez = fake_bluez
    p._seen({"device": Variant("o", "/org/bluez/hci0/dev_E0_48_24_2F_F5_AB")})
    p._seen({"device": Variant("o", "/org/bluez/hci0/dev_E0_48_24_2F_F5_AB")})
    p._seen({})
    asyncio.run(p._disconnect_clients())
    assert calls == [("/org/bluez/hci0/dev_E0_48_24_2F_F5_AB", "org.bluez.Device1", "Disconnect")]
    assert p.clients == set()
