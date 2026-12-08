"""Virtual steering device (Sterzo over DIRCON) and the lane-change action."""

import asyncio
import struct

from wristpilot_bridge import actions, dircon, steering
from wristpilot_bridge.config import Config
from wristpilot_bridge.engine import Engine
from wristpilot_bridge.protocol import Command, Result, encode_command
from wristpilot_bridge.sinks import RecordingSink

PORT = 36989


def test_lane_pulse_rises_and_returns_to_straight():
    s = steering.SteeringServer(PORT, angle=20.0, duration=0.7)
    s.lane(-1)
    now = steering.time.monotonic()
    a = 0.0
    for i in range(1, 6):          # 0.5 s into the pulse
        a = s.step(0.1, now + i * 0.1)
    assert -20.0 <= a < -18.0
    for i in range(6, 20):         # pulse over, back to straight
        a = s.step(0.1, now + i * 0.1)
    assert a == 0.0


def test_same_direction_extends_other_replaces():
    s = steering.SteeringServer(PORT)
    s.lane(1)
    first = s._until
    s.lane(1)
    assert s._until > first and s._direction == 1
    s.lane(-1)
    assert s._direction == -1


def _pkt(msg, payload=b"", seq=1):
    return dircon.Packet(msg, seq, payload=payload).encode()


async def _read_packet(reader):
    head = await reader.readexactly(6)
    _v, msg, seq, resp, n = dircon.HEADER.unpack(head)
    return msg, resp, await reader.readexactly(n)


def test_dircon_pairing_lane_and_engine_result():
    async def run():
        s = steering.SteeringServer(PORT, angle=20.0, duration=0.5)
        await s.start()
        engine = Engine(RecordingSink(), Config(), steering=s)
        try:
            # not paired yet: the watch hears "steering not paired"
            ack = await engine.handle_write(encode_command(Command(1, actions.LANE, actions.LANE_LEFT)))
            assert ack[2] == Result.NO_STEERING
            reader, writer = await asyncio.open_connection("127.0.0.1", PORT)
            writer.write(_pkt(dircon.MSG_DISCOVER_SERVICES))
            msg, resp, payload = await _read_packet(reader)
            assert resp == 0 and dircon.uuid_from_bytes(payload) == steering.STERZO
            writer.write(_pkt(dircon.MSG_ENABLE_NOTIFICATIONS, dircon.uuid_bytes(steering.ANGLE) + b"\x01", 2))
            await writer.drain()
            await _read_packet(reader)
            ack = await engine.handle_write(encode_command(Command(2, actions.LANE, actions.LANE_RIGHT)))
            assert ack[2] == Result.OK
            angles = []
            for _ in range(6):
                msg, _resp, payload = await _read_packet(reader)
                if msg == dircon.MSG_NOTIFICATION:
                    angles.append(struct.unpack("<f", payload[16:20])[0])
            assert max(angles) > 5.0
            writer.close()
        finally:
            engine.close()
            await s.stop()
    asyncio.run(run())


def test_hash_reference():
    for seed in (0, 7, 0x12345678, 0xFFFFFFFF):
        n = seed % 11
        rot = ((seed << n) | (seed >> (32 - n))) & 0xFFFFFFFF if n else seed
        assert steering.sterzo_hash(seed) == ((seed + 0x16FA5717) & 0xFFFFFFFF) ^ rot


def _recorded_publish(loopback):
    from wristpilot_bridge.announce import AvahiAnnouncer
    calls = []

    async def fake_call(path, interface, member, signature="", body=None):
        calls.append((member, body))
        return ["/group"] if member == "EntryGroupNew" else []

    a = AvahiAnnouncer(loopback=loopback)
    a._call = fake_call
    asyncio.run(a.publish("STERZO SMART 5C91", "_wahoo-fitness-tnp._tcp", 36880, {"k": "v"}))
    return calls


def test_loopback_announcement_points_to_127_0_0_1():
    calls = _recorded_publish(True)
    assert ("AddAddress", [-1, 0, 16, "wristpilot-36880.local", "127.0.0.1"]) in calls
    service = next(body for member, body in calls if member == "AddService")
    assert service[6] == "wristpilot-36880.local"


def test_default_announcement_uses_lan_host():
    calls = _recorded_publish(False)
    assert not any(member == "AddAddress" for member, _ in calls)
    assert next(body for member, body in calls if member == "AddService")[6] == ""


def test_runner_switches_sterzo_announcement_at_runtime(monkeypatch):
    from wristpilot_bridge import runner as runner_mod

    made = []

    class FakeAnnouncer:
        def __init__(self, loopback):
            self.loopback = loopback
            made.append(self)

        async def publish(self, *args):
            pass

        async def withdraw(self):
            pass

    monkeypatch.setattr(runner_mod, "default_announcer", lambda loopback=False: FakeAnnouncer(loopback))
    r = runner_mod.BridgeRunner(Config(steering=True, steering_port=0), steering_loopback=True)

    async def scenario():
        r.loop, r.running = asyncio.get_running_loop(), True
        await r._apply_steering()
        assert r.set_steering_loopback(True) is None          # unchanged: nothing to do
        r.steering_loopback = False                           # what set_steering_loopback sets
        await r._reannounce_steering()
        await r.steering.stop()

    asyncio.run(scenario())
    assert [a.loopback for a in made] == [True, False]
