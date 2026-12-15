"""Cortex-M4 execution model for a provisioned nRF52840 UF2. Synthetic clocks and I/O only."""

import hashlib
import json
import os
import random
import struct
from collections import Counter, deque
from pathlib import Path

import tomllib
from elftools.elf.elffile import ELFFile
from unicorn import (
    UC_ARCH_ARM,
    UC_HOOK_CODE,
    UC_HOOK_MEM_INVALID,
    UC_HOOK_MEM_READ,
    UC_HOOK_MEM_WRITE,
    UC_MEM_WRITE,
    UC_MODE_MCLASS,
    UC_MODE_THUMB,
    Uc,
)
from unicorn.arm_const import (
    UC_ARM_REG_LR,
    UC_ARM_REG_PC,
    UC_ARM_REG_R0,
    UC_ARM_REG_SP,
    UC_ARM_REG_XPSR,
    UC_CPU_ARM_CORTEX_M4,
)

# These library functions configure hardware replaced by the virtual controller.
# Unknown calls must fail instead of silently skipping new firmware behavior.
NO_OP_CONFIG = frozenset(
    """
    mpsl_init mpsl_low_priority_process mpsl_timeslot_session_count_set
    sdc_cfg_set sdc_default_tx_power_set sdc_init sdc_rand_source_register
    sdc_support_adv sdc_support_dle_peripheral sdc_support_le_2m_phy
    sdc_support_peripheral sdc_support_phy_update_peripheral
""".split()
)

ROOT = Path.cwd()
FW = ROOT / "standard/firmware/peripherals"
ELFS = FW / "target/thumbv7em-none-eabihf/release"
RTC = 0x40011000
GPIO = 0x50000500
GPIOTE = 0x40006000
ADC = 0x40007000
STOP = 0xF0000


def pin(p):
    return int(p[1]) * 32 + int(p[3:])


def u32(v):
    return struct.pack("<I", v & 0xFFFFFFFF)


class CPU:
    def __init__(self, side, uicr=None):
        self.side = side
        self.calls = Counter()
        self.now = 0
        self.actions = deque()
        self.incoming = deque()
        self.recent = deque(maxlen=16)
        self.stop = False
        self.rng = random.Random(100 + side)
        self.name = ["left", "right"][side]
        self.trace = bool(os.getenv("TRACE_ARM"))
        self.elf = ELFS / ("cornix-" + self.name)
        with self.elf.open("rb") as f:
            elf = ELFFile(f)
            sections = [
                (seg["p_paddr"] - 4096, seg.data())
                for seg in elf.iter_segments()
                if seg["p_type"] == "PT_LOAD" and seg["p_filesz"]
            ]
            syms = elf.get_section_by_name(".symtab")
            self.symbols = {
                s.name: s["st_value"] & ~1
                for s in syms.iter_symbols()
                if s["st_info"]["type"] == "STT_FUNC" and s["st_value"]
            }
        (file,) = (ROOT / "synthetic/bonds").glob("release-*/cornix-" + self.name + ".uf2")
        uf = file.read_bytes()
        manifest = json.loads((file.parent / "release.json").read_text())
        (entry,) = [x for x in manifest["images"] if x["file"] == file.name]
        assert len(uf) == entry["size"] and hashlib.sha256(uf).hexdigest() == entry["sha256"]
        chunks = []
        for i in range(len(uf) // 512):
            b = uf[i * 512 : i * 512 + 512]
            assert struct.unpack_from("<8I", b) == (
                0x0A324655,
                0x9E5D5157,
                0x2000,
                0x1000 + 256 * i,
                256,
                i,
                len(uf) // 512,
                0xADA52840,
            )
            assert b[-4:] == u32(0x0AB16F30)
            chunks.append(b[32:288])
        app = b"".join(chunks)
        template = (
            ROOT / "standard/dist/secure-templates/halves" / ("cornix-" + self.name + ".bin")
        ).read_bytes()
        assert all(template[i : i + len(data)] == data for i, data in sections)
        tag = b"CNX-LTK-NRF-V01!"
        assert template.count(tag) == 1
        slot = template.index(tag) + len(tag)
        assert app[slot : slot + 4] == b"C3X" + bytes([side])
        blank = bytearray(app)
        blank[slot:slot+36] = bytes(36)
        marker = b"CNX-ADDRESS-V01!"
        if marker in template:
            index = template.index(marker) + len(marker)
            with (ROOT / "receiver.bin").open("rb") as f:
                f.seek(0xe7f000 + 8)
                addresses = f.read(18)
            assert app[index:index+12] == addresses[:6] + addresses[6+side*6:12+side*6]
            blank[index:index+12] = bytes(12)
        assert blank == template.ljust(len(app), b"\xff")
        if uicr is None:
            print(
                self.name,
                "verified UF2 against release manifest and ELF, reset vector",
                hex(int.from_bytes(app[4:8], "little")),
            )
        sp, reset = struct.unpack_from("<II", app)
        assert reset & ~1 == self.symbols["Reset"]
        self.uc = u = Uc(UC_ARCH_ARM, UC_MODE_THUMB | UC_MODE_MCLASS)
        u.ctl_set_cpu_model(UC_CPU_ARM_CORTEX_M4)
        for base, size in [
            (0, 0x100000),
            (0x10000000, 0x2000),
            (0x20000000, 0x40000),
            (0x40000000, 0x30000),
            (0x50000000, 0x2000),
            (0xE0000000, 0x100000),
        ]:
            u.mem_map(base, size)
        u.mem_write(0, b"\xff" * 0x100000)
        u.mem_write(0x1000, app)
        u.mem_write(0x10001000, uicr or b"\xff" * 4096)
        for addr, val in {
            0x10000010: 4096,
            0x10000014: 256,
            0x10000100: 0x52840,
            0x10000104: 0x41414141,
            0x1000010C: 256,
            0x10000110: 1024,
            0x4001E400: 1,
            0x4001E408: 1,
            0x4000040C: 0x10001,
            0x40000418: 0x10001,
            0x40000100: 1,
            0x40000104: 1,
            0xE000ED00: 0x410FC241,
            0xE000ED08: 4096,
        }.items():
            self.w(addr, val)
        u.reg_write(UC_ARM_REG_SP, sp)
        u.reg_write(UC_ARM_REG_PC, reset)
        u.reg_write(UC_ARM_REG_XPSR, 0x1000000)
        self.uids = {}
        for name, pc in self.symbols.items():
            if (
                name.startswith(("sdc_", "mpsl_"))
                or name in ("_defmt_panic", "HardFault", "DefaultHandler")
                or "panic_fmt" in name
            ):
                self.uids[pc] = name
                u.hook_add(UC_HOOK_CODE, self.trap, begin=pc, end=pc)
        # Executor WFE followed by a branch back to the poll loop in these ELFs.
        assert app.count(bytes.fromhex("20bfebe7")) == 1
        self.idle = 0x1000 + app.index(bytes.fromhex("20bfebe7"))
        u.hook_add(UC_HOOK_CODE, self.wait, begin=self.idle, end=self.idle)
        u.hook_add(UC_HOOK_MEM_READ | UC_HOOK_MEM_WRITE, self.io, begin=0x40000000, end=0x50001FFF)
        u.hook_add(UC_HOOK_MEM_WRITE, self.system, begin=0xE000E000, end=0xE000FFFF)
        u.hook_add(UC_HOOK_MEM_INVALID, self.fault)
        half = tomllib.loads((FW / "keyboard.toml").read_text())["split"]["peripheral"][side]
        matrix = half["matrix"]
        self.vddh = half["battery"]["battery_adc_pin"] == "vddh"
        self.direct = matrix.get("direct_pins")
        if self.direct:
            assert matrix["direct_pin_low_active"]
        else:
            self.rows, self.cols = ([pin(p) for p in matrix[k + "_pins"]] for k in ["row", "col"])
        self.keys = set()
        self.out = [0, 0]
        self.latch = [0, 0]
        self.ticks = 0

    def r(self, p):
        return int.from_bytes(self.uc.mem_read(p, 4), "little")

    def w(self, p, v):
        self.uc.mem_write(p, u32(v))

    def log(self, *args):
        if self.trace:
            print(self.name, self.now, *args, flush=True)

    def fault(self, u, typ, addr, size, val, _):
        raise ValueError(f"unmapped {addr:x}")

    def system(self, u, typ, a, size, v, _):
        if a == 0xE000ED0C and v & 4:
            self.log("system reset")
            self.stop = "system reset"
            u.emu_stop()

    def io(self, u, typ, a, size, v, _):
        write = typ == UC_MEM_WRITE
        self.recent.append(("W" if write else "R", hex(a)))
        if a in (GPIO + 0x20, GPIO + 0x320):
            bank = int(a > GPIO + 0x100)
            if write:
                self.latch[bank] &= ~v
            else:
                self.w(a, self.latch[bank])
            return
        if not write:
            if a == RTC + 0x504:
                self.ticks += 1
                self.w(a, (self.now * 32768 // 1000 + self.ticks // 32) & 0xFFFFFF)
            if a == 0x4000D508:
                self.w(a, self.rng.randrange(256))
            if a in (GPIO + 0x10, GPIO + 0x310):
                self.w(a, self.inputs() >> (32 * (a > GPIO + 0x100)))
            return
        if a in (0x40000000, 0x40000008, 0x4000D000) and v:
            self.w(a + 0x100 if a != 0x40000008 else 0x40000104, 1)
        if a == 0x4001E508:
            self.uc.mem_write(v & ~4095, b"\xff" * 4096)
        if GPIO <= a < GPIO + 0x320:
            bank = int(a >= GPIO + 0x300)
            idx = a - GPIO - bank * 0x300
            if idx in (4, 8, 12):
                self.out[bank] = {4: v, 8: self.out[bank] | v, 12: self.out[bank] & ~v}[idx]
                self.w(GPIO + bank * 0x300 + 4, self.out[bank])
        if ADC <= a < ADC + 16 and v:
            event = ADC + {0: 0x100, 4: 0x104, 8: 0x114, 12: 0x110}[a - ADC]
            if a in (ADC + 4, ADC + 12):
                self.actions.append(("SAADC", event))
            else:
                self.w(event, 1)
            if a == ADC + 4:
                self.samples += 1
                n = self.r(ADC + 0x630)
                ptr = self.r(ADC + 0x62C)
                self.log("ADC samples", n, "ptr valid", 0x20000000 <= ptr < 0x20040000)
                if ptr and 0 < n < 500:
                    u.mem_write(ptr, struct.pack("<H", (923 - 3 * self.side) if self.vddh else (3290 - 10 * self.side)) * n)
                    self.w(ADC + 0x634, n)

    def inputs(self):
        val = 0
        for n in range(48):
            cfg = self.r(GPIO + 0x200 + 0x300 * (n // 32) + 4 * (n % 32))
            if (cfg >> 2) & 3 == 3:
                val |= 1 << n
        out = self.out[0] | (self.out[1] << 32)
        for r, c in self.keys:
            if self.direct:
                val &= ~(1 << pin(self.direct[r][c]))
                continue
            row, col = self.rows[r], self.cols[c]
            if out >> col & 1:
                val |= 1 << row
            if out >> row & 1:
                val |= 1 << col
        return val

    def trap(self, u, pc, size, _):
        name = self.uids[pc]
        self.calls[name] += 1
        a, b, c, d = [u.reg_read(UC_ARM_REG_R0 + i) for i in range(4)]
        if self.calls[name] < 4:
            self.log(name)
        ret = 0
        if name == "mpsl_timeslot_session_open":
            self.flash_cb = a
            u.mem_write(b, b"\x00")
        elif name == "mpsl_timeslot_request":
            self.actions.append((self.flash_cb, 0, 0))
        elif name == "mpsl_timeslot_session_close":
            self.actions.append((self.flash_cb, 0, 9))
        elif name == "mpsl_is_initialized":
            ret = 1
        elif name == "sdc_enable":
            self.notify = a
        elif name == "sdc_hci_get":
            if self.incoming:
                msg = self.incoming.popleft()
                u.mem_write(a, msg[1:])
                u.mem_write(b, msg[:1])
            else:
                ret = -35
        elif name.startswith("sdc_hci_"):
            ret = self.radio(name, a, b)
        elif name not in NO_OP_CONFIG:
            raise RuntimeError("firmware trap " + name[:56])
        u.reg_write(UC_ARM_REG_R0, ret & 0xFFFFFFFF)
        u.reg_write(UC_ARM_REG_PC, u.reg_read(UC_ARM_REG_LR))

    def radio(self, name, a, b):
        raise NotImplementedError(name)

    def wait(self, u, a, size, _):
        self.stop = True
        u.emu_stop()

    def execute(self, pc, until):
        self.stop = False
        self.uc.emu_start(pc | 1, until, count=450000)
        if self.stop is not True and self.uc.reg_read(UC_ARM_REG_PC) != until:
            raise RuntimeError(self.stop or "execution limit")

    def call(self, func, *args):
        u = self.uc
        pc = self.symbols[func] if isinstance(func, str) else func
        ctx = u.context_save()
        u.reg_write(UC_ARM_REG_LR, STOP | 1)
        for i, arg in enumerate(args):
            u.reg_write(UC_ARM_REG_R0 + i, arg)
        self.execute(pc, STOP)
        ret = u.reg_read(UC_ARM_REG_R0)
        u.context_restore(ctx)
        return ret

    def step(self):
        try:
            self._step()
        except RuntimeError as exc:
            if str(exc) != "system reset" or getattr(self, "reset_once", False):
                raise
            link = getattr(self, "link", None)
            if link:
                link.controllers.discard(self.ctrl)
            self.__init__(self.side, bytes(self.uc.mem_read(0x10001000, 4096)))
            if link:
                self.connect(link)
            self.reset_once = True
            self._step()

    def _step(self):
        u = self.uc
        for i in range(4000):
            pc = u.reg_read(UC_ARM_REG_PC)
            self.execute(pc + 2 if pc == self.idle else pc, 0)
            if self.actions:
                action = self.actions.popleft()
                if action[0] == "SAADC":
                    self.w(action[1], 1)
                    self.call("SAADC")
                    continue
                result = self.call(*action)
                if (
                    action[0] == getattr(self, "flash_cb", None)
                    and result
                    and u.mem_read(result, 1)[0] == 3
                ):
                    self.actions.append(action)
            elif self.incoming:
                self.call(self.notify)
            else:
                break
        else:
            raise RuntimeError("no rest")
        self.now += 1
        self.w(RTC + 0x140, 1)
        self.call("RTC1")

    def info(self):
        u = self.uc
        print(
            self.name,
            "ms",
            self.now,
            "pc/lr",
            *[hex(u.reg_read(reg)) for reg in (UC_ARM_REG_PC, UC_ARM_REG_LR)],
            self.calls.most_common(5),
            list(self.recent)[-4:],
        )
