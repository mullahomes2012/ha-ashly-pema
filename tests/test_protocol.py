"""Tests the protocol client against a small fake Pema that follows the Ashly v5.3 spec."""
import asyncio
import importlib.util
import pathlib

import pytest

_spec = importlib.util.spec_from_file_location(
    "protocol",
    pathlib.Path(__file__).parents[1] / "custom_components/ashly_pema/protocol.py",
)
p = importlib.util.module_from_spec(_spec)
import sys  # noqa: E402

sys.modules["protocol"] = p
_spec.loader.exec_module(p)

MAC = "00:14:AA:00:00:01"


class FakePema(asyncio.DatagramProtocol):
    def __init__(self, password="secret"):
        self.mutes = {ch: False for ch in range(8)}
        self.names = {0: "Main Hall Front", 1: "Main Hall Front", 4: "Back Hall"}
        self.password = password
        self.mac = p.mac_to_bytes(MAC)
        self.drop_next = 0
        self.no_mixer = False
        self.mixer_asks = 0
        self.atten = {ch: [6, 0, 0, 0] for ch in range(8)}
        self.temp_raw = {ch: 870 for ch in range(8)}  # ~80 degC
        # mixer[out][in] = [gain_raw, flags]; 1->1 routed at 0 dB, everything else muted
        self.mixer = {o: {i: [8192, 0 if i == o else 1] for i in range(8)} for o in range(8)}

    def connection_made(self, transport):
        self.t = transport

    def datagram_received(self, data, addr):
        if self.drop_next:
            self.drop_next -= 1
            return
        if data[4:10] != self.mac:
            return
        if data[:4] == p.HDR_GET:
            if self.no_mixer and any(o == p.OPT_DSP_FUNC_PARAMS for o, _ in p.parse_options(data[14:])):
                self.mixer_asks += 1
                return  # DSP off: the amp ignores mixer reads completely
            out = []
            for oid, d in p.parse_options(data[14:]):
                if oid == p.OPT_MUTE:
                    out.append(p.opt(oid, bytes([d[0], d[1], int(self.mutes[d[1]])])))
                elif oid == p.OPT_CHANNEL_NAME:
                    name = self.names.get(d[1], "").encode().ljust(20, b"\x00")
                    out.append(p.opt(oid, bytes([d[0], d[1]]) + name))
                elif oid == p.OPT_DEVICE_NAME:
                    out.append(p.opt(oid, b"Ashly 1".ljust(20, b"\x00")))
                elif oid == p.OPT_DEVICE_INFO:
                    out.append(p.opt(oid, bytes([7, 2, 3, 0, 0])))
                elif oid == p.OPT_ATTENUATION:
                    out.append(p.opt(oid, bytes([d[0], d[1], *self.atten[d[1]]])))
                elif oid == p.OPT_METER_TEMP:
                    out.append(p.opt(oid, bytes([d[0], d[1]]) + self.temp_raw[d[1]].to_bytes(2, "big")))
                elif oid == p.OPT_DSP_FUNC_PARAMS and d[2] == p.FUNC_MIXER_X_IN:
                    body = b"".join(
                        self.mixer[d[1]][i][0].to_bytes(2, "big") + bytes([self.mixer[d[1]][i][1]])
                        for i in range(8)
                    )
                    out.append(p.opt(oid, bytes([d[0], d[1], d[2]]) + body))
            reply = p.HDR_GET + self.mac + bytes([1, 0, 0, 0]) + b"".join(out) + b"\xff"
            self.t.sendto(reply, addr)
        elif data[:4] == p.HDR_SET:
            user = data[10:18].rstrip(b"\x00").decode()
            pw = data[18:26].rstrip(b"\x00").decode()
            ok = user == "admin" and pw == self.password
            if ok:
                for oid, d in p.parse_options(data[30:]):
                    if oid == p.OPT_MUTE and d[0] == p.CH_OUTPUT:
                        self.mutes[d[1]] = bool(d[2])
                    elif oid == p.OPT_ATTENUATION:
                        self.atten[d[1]] = list(d[2:6])
                    elif oid == p.OPT_DSP_FUNC_PARAMS and d[2] == p.FUNC_MIXER_MUTE:
                        mute = int.from_bytes(d[3:7], "big")
                        unmute = int.from_bytes(d[7:11], "big")
                        for i in range(8):
                            if mute >> i & 1:
                                self.mixer[d[1]][i][1] |= 1
                            if unmute >> i & 1:
                                self.mixer[d[1]][i][1] &= ~1
                    elif oid == p.OPT_DSP_FUNC_PARAMS and d[2] == p.FUNC_MIXER_GAIN:
                        mask = int.from_bytes(d[3:7], "big")
                        for i in range(8):
                            if mask >> i & 1:
                                self.mixer[d[1]][i][0] = int.from_bytes(d[7:9], "big")
            hdr = bytearray(data[:30])
            hdr[28] = 1 if ok else 2
            self.t.sendto(bytes(hdr), addr)


@pytest.fixture
async def fake():
    loop = asyncio.get_running_loop()
    proto = FakePema()
    transport, _ = await loop.create_datagram_endpoint(lambda: proto, local_addr=("127.0.0.1", 0))
    port = transport.get_extra_info("sockname")[1]
    yield proto, port
    transport.close()


def client(port, password="secret"):
    return p.PemaClient("127.0.0.1", MAC, "admin", password, port=port, timeout=0.3, retries=2)


def test_packet_matches_spec_example():
    # Spec: Get Mute request for MAC 00:14:AA:00:00:01, output channel 1
    pkt = p.build_get(p.mac_to_bytes(MAC), [p.opt(p.OPT_MUTE, bytes([0, 0]))])
    assert pkt.hex() == "8f8f8f8f0014aa0000010000000002020000ff"


def test_set_header_layout():
    pkt = p.build_set(p.mac_to_bytes(MAC), "admin", "pw", 5, [p.opt(p.OPT_MUTE, bytes([0, 2, 1]))])
    assert pkt[:4] == b"\xaa" * 4
    assert pkt[10:18] == b"admin\x00\x00\x00"
    assert pkt[18:26] == b"pw" + b"\x00" * 6
    assert pkt[26:28] == b"\x00\x05"
    assert pkt[30:] == bytes([2, 3, 0, 2, 1, 0xFF])


async def test_read_and_mute(fake):
    proto, port = fake
    c = client(port)
    state = await c.read_state()
    assert state.output_mutes == {ch: False for ch in range(8)}
    assert state.output_names[0] == "Main Hall Front"
    assert state.output_names[2] == ""
    await c.set_output_mute(2, True)
    assert proto.mutes[2] is True
    assert (await c.get_output_mutes())[2] is True
    await c.set_all_output_mutes(True)
    assert all(proto.mutes.values())
    assert await c.get_info() == ("Ashly 1", "2.3")
    await c.close()


async def test_wrong_password(fake):
    proto, port = fake
    c = client(port, password="nope")
    with pytest.raises(p.PemaAuthError):
        await c.set_output_mute(0, True)
    assert proto.mutes[0] is False
    await c.close()


async def test_retry_after_lost_packet(fake):
    proto, port = fake
    proto.drop_next = 1
    c = client(port)
    assert len(await c.get_output_mutes()) == 8
    await c.close()


async def test_timeout_when_no_amp():
    c = p.PemaClient("127.0.0.1", MAC, port=9, timeout=0.1, retries=1)
    with pytest.raises(p.PemaTimeout):
        await c.get_output_mutes()
    await c.close()


def test_level_encoding():
    assert p.db_to_mix(-6.3) == 0x1FC1  # example from the Ashly spec
    assert p.mix_to_db(0x1FC1) == -6.3
    assert p.db_to_mix(None) == 0 and p.mix_to_db(0) is None


async def test_levels_temps_and_matrix(fake):
    proto, port = fake
    c = client(port)
    att = await c.get_attenuators()
    assert att[0].level_db == -6
    proto.atten[0][1] = 1  # polarity inverted: must survive a level change
    await c.set_attenuation(0, -12)
    assert proto.atten[0] == [12, 1, 0, 0]
    await c.set_attenuation(0, None)
    assert proto.atten[0][0] == 255
    temps = await c.get_temps()
    assert temps[0] == pytest.approx(80.0, abs=0.1)
    mix = await c.get_mixer()
    assert mix[0][0].routed and not mix[5][1].routed
    await c.set_crosspoint_mute(5, 1, False)
    assert (await c.get_mixer())[5][1].routed
    await c.set_crosspoint_gain(5, 1, -6.3)
    assert proto.mixer[5][1][0] == 0x1FC1
    await c.set_crosspoint_mute(5, 1, True)
    assert not (await c.get_mixer())[5][1].routed
    await c.close()
