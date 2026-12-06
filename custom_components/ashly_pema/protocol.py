"""Ashly Ethernet protocol (v5.3) client for Pema amplifiers.

Pure asyncio, no Home Assistant imports, so it can be tested on its own.

Packet layouts (UDP port 3100):
  Get Parameter  : 8F 8F 8F 8F | MAC(6) | req/reply(1) | source(1) | 00 00 | options.. | FF
  Set Parameter  : AA AA AA AA | MAC(6) | user(8) | pass(8) | msg#(2) | ack(1) | 00 | options.. | FF
Options are: id(1) len(1) data(len). 0xFF ends the list (no length byte).
"""
from __future__ import annotations

import asyncio
import logging
import re
import struct
from dataclasses import dataclass, field

_LOGGER = logging.getLogger(__name__)

PORT = 3100

HDR_GET = b"\x8f" * 4
HDR_SET = b"\xaa" * 4
END_OPT = 0xFF

OPT_MUTE = 0x02
OPT_CHANNEL_NAME = 0x04
OPT_ATTENUATION = 0x09
OPT_METER_TEMP = 0x42
OPT_DSP_FUNC_PARAMS = 0x81
FUNC_MIXER_X_IN = 0x13
FUNC_MIXER_MUTE = 0x74
FUNC_MIXER_GAIN = 0x75

ATTEN_MAX_DB = 40  # 0..40 = 0..-40 dB; anything above means "off"
TEMP_FULL_SCALE = 94.0  # 1023 counts = 94 degC
MIX_GAIN_OFF = 0
OPT_DEVICE_NAME = 0x6E
OPT_DEVICE_INFO = 0x71

CH_OUTPUT = 0
CH_INPUT = 1

ACK_TEXT = {
    0: "not an ack",
    1: "ok",
    2: "rejected: insufficient security (check user name and password)",
    3: "rejected: insufficient DSP resources",
    4: "DSP error",
    5: "already in bulk update mode",
    16: "saved to temp buffer",
}
ACK_OK = {1, 16}


class PemaError(Exception):
    """Base error."""


class PemaTimeout(PemaError):
    """The amp did not answer."""


class PemaAuthError(PemaError):
    """The amp refused a change because of the login."""


def mac_to_bytes(mac: str) -> bytes:
    """'00:14:AA:00:00:01' (or with - or no separators) -> 6 bytes."""
    hexstr = re.sub(r"[^0-9a-fA-F]", "", mac or "")
    if len(hexstr) != 12:
        raise ValueError(f"Not a MAC address: {mac!r}")
    return bytes.fromhex(hexstr)


def format_mac(raw: bytes) -> str:
    return ":".join(f"{b:02X}" for b in raw)


def _pad(text: str, size: int) -> bytes:
    data = (text or "").encode("ascii", "ignore")[:size]
    return data + b"\x00" * (size - len(data))


def build_get(mac: bytes, options: list[bytes], source: int = 0) -> bytes:
    return HDR_GET + mac + bytes([0, source, 0, 0]) + b"".join(options) + bytes([END_OPT])


def build_set(mac: bytes, user: str, password: str, msg_no: int, options: list[bytes]) -> bytes:
    return (
        HDR_SET
        + mac
        + _pad(user, 8)
        + _pad(password, 8)
        + struct.pack(">H", msg_no & 0xFFFF)
        + bytes([0, 0])
        + b"".join(options)
        + bytes([END_OPT])
    )


def opt(opt_id: int, data: bytes = b"") -> bytes:
    return bytes([opt_id, len(data)]) + data


def parse_options(payload: bytes) -> list[tuple[int, bytes]]:
    """Split an option list into (id, data) pairs, stopping at 0xFF."""
    out: list[tuple[int, bytes]] = []
    i = 0
    while i < len(payload):
        opt_id = payload[i]
        if opt_id == END_OPT:
            break
        if i + 1 >= len(payload):
            break
        length = payload[i + 1]
        data = payload[i + 2 : i + 2 + length]
        out.append((opt_id, data))
        i += 2 + length
    return out


def db_to_mix(db: float | None) -> int:
    """Mixer level: (dB x 10) + 8192, -50..+12 dB. None = off."""
    if db is None or db < -50:
        return MIX_GAIN_OFF
    return int(round(min(db, 12.0) * 10)) + 8192


def mix_to_db(raw: int) -> float | None:
    if raw == MIX_GAIN_OFF or raw < 7692:
        return None
    return round((raw - 8192) / 10, 1)


@dataclass
class Attenuator:
    atten: int  # 0..40 dB down, >40 = off
    polarity: int
    link_group: int
    offset: int

    @property
    def level_db(self) -> int | None:
        return None if self.atten > ATTEN_MAX_DB else -self.atten


@dataclass
class Crosspoint:
    gain_db: float | None  # None = off
    muted: bool
    enabled: bool = True

    @property
    def routed(self) -> bool:
        return self.enabled and not self.muted and self.gain_db is not None


@dataclass
class PemaState:
    output_mutes: dict[int, bool] = field(default_factory=dict)  # 0-based channel -> muted
    output_names: dict[int, str] = field(default_factory=dict)
    input_names: dict[int, str] = field(default_factory=dict)
    attenuators: dict[int, Attenuator] = field(default_factory=dict)
    temps: dict[int, float] = field(default_factory=dict)  # degC
    mixer: dict[int, dict[int, Crosspoint]] = field(default_factory=dict)  # out -> in -> xp
    device_name: str | None = None
    firmware: str | None = None


class _Proto(asyncio.DatagramProtocol):
    def __init__(self) -> None:
        self.queue: asyncio.Queue[bytes] = asyncio.Queue()

    def datagram_received(self, data: bytes, addr) -> None:  # noqa: ANN001
        self.queue.put_nowait(data)

    def error_received(self, exc: Exception) -> None:
        _LOGGER.debug("UDP error: %s", exc)


class PemaClient:
    """Talks to one Pema amp. Requests are sent one at a time."""

    def __init__(
        self,
        host: str,
        mac: str,
        user: str = "admin",
        password: str = "",
        channels: int = 8,
        port: int = PORT,
        timeout: float = 1.5,
        retries: int = 2,
    ) -> None:
        self.host = host
        self.mac = mac_to_bytes(mac)
        self.user = user
        self.password = password
        self.channels = channels
        self.port = port
        self.timeout = timeout
        self.retries = retries
        self._msg_no = 0
        self._lock = asyncio.Lock()
        self._transport: asyncio.DatagramTransport | None = None
        self._proto: _Proto | None = None

    async def _ensure(self) -> None:
        if self._transport is None or self._transport.is_closing():
            loop = asyncio.get_running_loop()
            self._transport, self._proto = await loop.create_datagram_endpoint(
                _Proto, remote_addr=(self.host, self.port)
            )

    async def close(self) -> None:
        if self._transport is not None:
            self._transport.close()
            self._transport = None

    async def _exchange(self, packet: bytes, header: bytes, retries: int | None = None) -> bytes:
        """Send a packet and wait for a reply starting with header (UDP, so retry)."""
        retries = self.retries if retries is None else retries
        async with self._lock:
            await self._ensure()
            assert self._proto is not None and self._transport is not None
            while not self._proto.queue.empty():  # drop anything stale
                self._proto.queue.get_nowait()
            last: Exception | None = None
            for attempt in range(retries + 1):
                self._transport.sendto(packet)
                try:
                    loop = asyncio.get_running_loop()
                    deadline = loop.time() + self.timeout
                    while True:
                        remaining = deadline - loop.time()
                        if remaining <= 0:
                            raise asyncio.TimeoutError
                        data = await asyncio.wait_for(self._proto.queue.get(), remaining)
                        if data[:4] == header and data[4:10] == self.mac:
                            return data
                except asyncio.TimeoutError as err:
                    last = err
                    _LOGGER.debug("No reply from %s (attempt %s)", self.host, attempt + 1)
            raise PemaTimeout(f"No reply from Pema at {self.host}") from last

    async def get(self, options: list[bytes], retries: int | None = None) -> list[tuple[int, bytes]]:
        reply = await self._exchange(build_get(self.mac, options), HDR_GET, retries)
        return parse_options(reply[14:])

    async def set(self, options: list[bytes]) -> None:
        self._msg_no = (self._msg_no + 1) & 0xFFFF
        packet = build_set(self.mac, self.user, self.password, self._msg_no, options)
        reply = await self._exchange(packet, HDR_SET)
        ack = reply[28] if len(reply) > 28 else 1
        if ack == 2:
            raise PemaAuthError(ACK_TEXT[2])
        if ack not in ACK_OK:
            raise PemaError(f"Pema refused the change: {ACK_TEXT.get(ack, ack)}")

    # ---- high level -------------------------------------------------------

    async def get_output_mutes(self) -> dict[int, bool]:
        opts = [opt(OPT_MUTE, bytes([CH_OUTPUT, ch])) for ch in range(self.channels)]
        result: dict[int, bool] = {}
        for opt_id, data in await self.get(opts):
            if opt_id == OPT_MUTE and len(data) >= 3 and data[0] == CH_OUTPUT:
                result[data[1]] = bool(data[2] & 0x01)
        return result

    async def get_output_names(self) -> dict[int, str]:
        opts = [opt(OPT_CHANNEL_NAME, bytes([CH_OUTPUT, ch])) for ch in range(self.channels)]
        result: dict[int, str] = {}
        for opt_id, data in await self.get(opts):
            if opt_id == OPT_CHANNEL_NAME and len(data) >= 2 and data[0] == CH_OUTPUT:
                name = data[2:22].split(b"\x00", 1)[0].decode("ascii", "ignore").strip()
                result[data[1]] = name
        return result

    async def get_info(self) -> tuple[str | None, str | None]:
        """(device name, firmware). Either can be None if the amp doesn't answer it."""
        name = fw = None
        try:
            for opt_id, data in await self.get([opt(OPT_DEVICE_NAME), opt(OPT_DEVICE_INFO)]):
                if opt_id == OPT_DEVICE_NAME:
                    name = data.split(b"\x00", 1)[0].decode("ascii", "ignore").strip() or None
                elif opt_id == OPT_DEVICE_INFO and len(data) >= 3:
                    fw = f"{data[1]}.{data[2]}"
        except PemaTimeout:
            raise
        except Exception as err:  # noqa: BLE001 - info is optional
            _LOGGER.debug("Could not read device info: %s", err)
        return name, fw

    async def set_output_mute(self, channel: int, muted: bool) -> None:
        await self.set([opt(OPT_MUTE, bytes([CH_OUTPUT, channel, 1 if muted else 0]))])

    async def set_all_output_mutes(self, muted: bool) -> None:
        await self.set(
            [opt(OPT_MUTE, bytes([CH_OUTPUT, ch, 1 if muted else 0])) for ch in range(self.channels)]
        )

    async def get_names(self, ch_type: int) -> dict[int, str]:
        opts = [opt(OPT_CHANNEL_NAME, bytes([ch_type, ch])) for ch in range(self.channels)]
        result: dict[int, str] = {}
        for opt_id, data in await self.get(opts):
            if opt_id == OPT_CHANNEL_NAME and len(data) >= 2 and data[0] == ch_type:
                result[data[1]] = data[2:22].split(b"\x00", 1)[0].decode("ascii", "ignore").strip()
        return result

    async def get_attenuators(self) -> dict[int, Attenuator]:
        opts = [opt(OPT_ATTENUATION, bytes([CH_OUTPUT, ch])) for ch in range(self.channels)]
        result: dict[int, Attenuator] = {}
        for opt_id, data in await self.get(opts):
            if opt_id == OPT_ATTENUATION and len(data) >= 6:
                result[data[1]] = Attenuator(data[2], data[3], data[4], data[5])
        return result

    async def set_attenuation(self, channel: int, level_db: int | None) -> Attenuator:
        """Set the software attenuator (0 to -40 dB, None = off), keeping polarity/link."""
        current = (await self.get_attenuators()).get(channel) or Attenuator(0, 0, 0, 0)
        atten = 255 if level_db is None else max(0, min(ATTEN_MAX_DB, -int(round(level_db))))
        new = Attenuator(atten, current.polarity, current.link_group, current.offset)
        await self.set(
            [opt(OPT_ATTENUATION, bytes([CH_OUTPUT, channel, new.atten, new.polarity, new.link_group, new.offset]))]
        )
        return new

    async def get_temps(self) -> dict[int, float]:
        opts = [opt(OPT_METER_TEMP, bytes([CH_OUTPUT, ch])) for ch in range(self.channels)]
        result: dict[int, float] = {}
        for opt_id, data in await self.get(opts):
            if opt_id == OPT_METER_TEMP and len(data) >= 4:
                raw = struct.unpack(">H", data[2:4])[0] & 0x3FF
                result[data[1]] = round(raw * TEMP_FULL_SCALE / 1023, 1)
        return result

    async def get_mixer(self, retries: int | None = None) -> dict[int, dict[int, Crosspoint]]:
        """Read every output's input mixer. Outputs without a mixer are left out."""
        opts = [
            opt(OPT_DSP_FUNC_PARAMS, bytes([CH_OUTPUT, ch, FUNC_MIXER_X_IN]))
            for ch in range(self.channels)
        ]
        result: dict[int, dict[int, Crosspoint]] = {}
        for opt_id, data in await self.get(opts, retries):
            if opt_id != OPT_DSP_FUNC_PARAMS or len(data) < 3 or data[2] != FUNC_MIXER_X_IN:
                continue
            body = data[3:]
            row: dict[int, Crosspoint] = {}
            for inp in range(min(self.channels, len(body) // 3)):
                raw = struct.unpack(">H", body[inp * 3 : inp * 3 + 2])[0]
                flags = body[inp * 3 + 2]
                row[inp] = Crosspoint(mix_to_db(raw), bool(flags & 0x01), not flags & 0x02)
            if row:
                result[data[1]] = row
        return result

    async def set_crosspoint_mute(self, output: int, inp: int, muted: bool) -> None:
        mask = struct.pack(">I", 1 << inp)
        zero = b"\x00\x00\x00\x00"
        payload = bytes([CH_OUTPUT, output, FUNC_MIXER_MUTE]) + (mask + zero if muted else zero + mask)
        await self.set([opt(OPT_DSP_FUNC_PARAMS, payload)])

    async def set_crosspoint_gain(self, output: int, inp: int, gain_db: float | None) -> None:
        payload = (
            bytes([CH_OUTPUT, output, FUNC_MIXER_GAIN])
            + struct.pack(">I", 1 << inp)
            + struct.pack(">H", db_to_mix(gain_db))
        )
        await self.set([opt(OPT_DSP_FUNC_PARAMS, payload)])

    async def read_state(self, with_names: bool = True, with_mixer: bool = False) -> PemaState:
        state = PemaState(output_mutes=await self.get_output_mutes())
        state.attenuators = await self.get_attenuators()
        try:
            state.temps = await self.get_temps()
        except PemaTimeout:
            raise
        except Exception as err:  # noqa: BLE001 - meters are a nice-to-have
            _LOGGER.debug("Temperature read failed: %s", err)
        if with_names:
            state.output_names = await self.get_output_names()
            if with_mixer:
                state.input_names = await self.get_names(CH_INPUT)
        if with_mixer:
            state.mixer = await self.get_mixer()
        return state


async def lookup_mac(host: str, port: int = PORT) -> str | None:
    """Find the amp's MAC from the ARP table after poking it (Linux / HA OS)."""
    loop = asyncio.get_running_loop()
    try:
        transport, _ = await loop.create_datagram_endpoint(
            asyncio.DatagramProtocol, remote_addr=(host, port)
        )
        transport.sendto(b"\x00")
        await asyncio.sleep(0.5)
        transport.close()
    except OSError:
        return None
    try:
        text = await loop.run_in_executor(None, _read_arp)
    except OSError:
        return None
    for line in text.splitlines()[1:]:
        parts = line.split()
        if len(parts) >= 4 and parts[0] == host and parts[3] != "00:00:00:00:00:00":
            return parts[3].upper()
    return None


def _read_arp() -> str:
    with open("/proc/net/arp", encoding="ascii") as fh:
        return fh.read()
