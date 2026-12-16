import asyncio
import os
import shutil
import socket
import sys
from pathlib import Path

from bumble import hci
from bumble.controller import Controller
from bumble.link import LocalLink
from bumble.transport import open_transport

from nordic.scenario import firmware_halves

HERE = Path(__file__).resolve().parent


class AcceptListController(Controller):
    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.selected = set()
        self.le_features &= ~hci.LeFeatureMask.LE_EXTENDED_ADVERTISING

    def on_hci_le_clear_filter_accept_list_command(self, cmd):
        self.selected.clear()
        return super().on_hci_le_clear_filter_accept_list_command(cmd)

    def on_hci_le_add_device_to_filter_accept_list_command(self, cmd):
        self.selected.add(bytes(cmd.address))
        return super().on_hci_le_add_device_to_filter_accept_list_command(cmd)

    def on_advertising_pdu(self, pdu):
        cmd = self.pending_le_connection
        if cmd and cmd.initiator_filter_policy:
            if bytes(pdu.advertiser_address) in self.selected:
                cmd.peer_address = pdu.advertiser_address
            else:
                return
        return super().on_advertising_pdu(pdu)

    def on_le_encryption_change(self, connection, status):
        print("CENTRAL key check", connection.handle, status, flush=True)
        return super().on_le_encryption_change(connection, status)


class Bridge:
    def __init__(self):
        self.q = asyncio.Queue()
        self.credit = asyncio.Event()

    def on_packet(self, data):
        if len(data) >= 6 and data[:2] == b"\x04\x0e":
            print("Bumble complete", hex(int.from_bytes(data[4:6], "little")))
        self.q.put_nowait(data)

    async def incoming(self, reader, controller):
        while True:
            n = int.from_bytes(await reader.readexactly(2), "little")
            if n == 0:
                self.credit.set()
                continue
            assert 0 < n < 1030
            controller.on_packet(await reader.readexactly(n))

    async def forward(self, uart, controller):
        for _ in range(300):
            try:
                reader, writer = await asyncio.open_connection("127.0.0.1", uart)
                break
            except ConnectionRefusedError:
                await asyncio.sleep(0.025)
        else:
            raise RuntimeError("missing simulator UART")
        incoming = asyncio.create_task(self.incoming(reader, controller))
        try:
            while True:
                data = await self.q.get()
                frame = len(data).to_bytes(2, "little") + data
                for i in range(0, len(frame), 56):
                    self.credit.clear()
                    writer.write(frame[i : i + 56])
                    await writer.drain()
                    await asyncio.wait_for(self.credit.wait(), timeout=12)
        finally:
            incoming.cancel()
            result = await asyncio.gather(incoming, return_exceptions=True)
            if isinstance(result[0], Exception) and not isinstance(
                result[0], asyncio.IncompleteReadError
            ):
                print(type(result[0]).__name__, "incoming HCI failed")
            writer.close()
            await writer.wait_closed()


class Monitor(AcceptListController):
    def on_ll_advertising_pdu(self, packet):
        from bumble import ll

        if isinstance(packet, ll.AdvDirectInd):
            if self.pending_le_connection and packet.target_address == self.random_address:
                self.on_advertising_pdu(ll.AdvInd(packet.advertiser_address, b""))
            return
        super().on_ll_advertising_pdu(packet)

    def on_hci_command_packet(self, cmd):
        print("HCI", cmd.name, flush=True)
        if "SET_RESOLVABLE_PRIVATE_ADDRESS_TIMEOUT" in cmd.name:
            self.ready = True
        return super().on_hci_command_packet(cmd)


def port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


async def main():

    out = Path(os.environ["RUN"])
    out.mkdir(exist_ok=False)
    link = LocalLink()
    ble = port()
    async with await open_transport(f"tcp-server:127.0.0.1:{ble}") as t:
        uart = port()
        bridge = Bridge()
        ctrl = Monitor(
            "dongle",
            host_source=t.source,
            host_sink=bridge,
            link=link,
            public_address="00:11:22:33:44:55",
        )
        task = asyncio.create_task(firmware_halves(link))
        await asyncio.sleep(0.12)
        if task.done():
            task.result()
        usb = port()
        fallback = os.environ["CASE"] == "fallback"
        update = os.environ["CASE"] == "update"
        trial = fallback or update or os.environ["CASE"] == "trial"
        persist = os.environ["CASE"] in ("persist","readback")
        if persist:
            saved = Path(os.environ["SAVED_FLASH"])
            if os.environ["CASE"] == "persist":
                shutil.copyfile("receiver.bin", saved)
        if update:
            # Stage the second slot with the same code that the browser runs.
            stage = await asyncio.create_subprocess_exec(
                "node", HERE / "update.mjs", out / "trial.bin",
            )
            if await asyncio.wait_for(stage.wait(), 30):
                raise RuntimeError("Quick update staging failed")
        elif trial:
            from rollback import prepare
            prepare(out / "trial.bin", fallback)
        proc = await asyncio.create_subprocess_exec(
            "emu/esp-emu",
            "--chip",
            "esp32s3",
            "--firmware",
            *([str(out / "trial.bin"), "--save-state"] if trial else [str(saved), "--save-state"] if persist else ["receiver.bin"]),
            "--elf",
            "receiver.elf",
            "--ble-hci",
            f"tcp:127.0.0.1:{ble}",
            "--cosim-tcp",
            f"127.0.0.1:{usb}",
            "--usb-host",
            "cosim",
            "--uart1-tcp",
            f"127.0.0.1:{uart}",
            "--timeout",
            os.getenv("DURATION", "12") + "s",
            env={**os.environ, "RUST_LOG": os.getenv("EMU_LOG", "info")},
        )
        forwarder = asyncio.create_task(bridge.forward(uart, ctrl))
        host = panel = button = None
        try:
            await asyncio.sleep(0.45)
            panel = await asyncio.create_subprocess_exec(
                sys.executable,
                "-u",
                HERE / "panel.py",
                str(usb),
                "lcd-view",
                "--cs",
                "4",
                "--dc",
                "2",
                "--out",
                str(out / "panel.png"),
                stdout=(out / "panel.log").open("wb"),
                stderr=asyncio.subprocess.STDOUT,
            )
            host = await asyncio.create_subprocess_exec(
                sys.executable,
                "-u",
                HERE / "usbhost.py",
                str(usb),
                "usb-host",
                stdout=(out / "usb.log").open("wb"),
                stderr=asyncio.subprocess.STDOUT,
            )
            for _ in range(300):
                if (out / "initial.json").exists() and getattr(ctrl, "ready", False):
                    break
                await asyncio.sleep(0.12)
            else:
                raise TimeoutError("USB or HCI startup failed")
            await asyncio.sleep(0.5)
            # Current browser builds enroll provisioned peers on first startup.
            if not Path("standard/.upstream/catalog.json").exists():
                button = await asyncio.create_subprocess_exec(
                    sys.executable,
                    "-u",
                    "upstream/tools/cosim-tcp.py",
                    str(usb),
                    "press",
                    "--pin",
                    "0",
                    "--ms",
                    "4200",
                )
            for i in range(int(float(os.getenv("DURATION", "12")) * 4) + 40):
                if proc.returncode is not None:
                    break
                if task.done():
                    task.result()
                if forwarder.done():
                    forwarder.result()
                if any(p is not None and p.returncode not in (0, None) for p in (host, panel, button)):
                    raise RuntimeError("USB, LCD, or button process failed")
                done = "awake.json" if os.getenv("SLEEP_TEST") else "status.json"
                if os.environ["CASE"] == "matrix":
                    done = "matrix.json"
                if os.environ["CASE"] == "wrong-key":
                    done = "rejected"
                if (out / done).exists():
                    await asyncio.sleep(1.4)
                    if persist:
                        await asyncio.wait_for(proc.wait(), 100)
                    if trial:
                        # Allow a clean emulator exit to flush the virtual SPI flash.
                        await asyncio.wait_for(proc.wait(), 100)
                        from rollback import confirmed
                        confirmed(out / "trial.bin", fallback, update)
                    if os.environ["CASE"] == "display":
                        if button:
                            await asyncio.wait_for(button.wait(), 15)
                        await asyncio.sleep(1)
                        for name in ("palette", "battery"):
                            shutil.copyfile(out / "panel.png", out / (name + ".png"))
                            button = await asyncio.create_subprocess_exec(
                                sys.executable, "-u", "upstream/tools/cosim-tcp.py",
                                str(usb), "press", "--pin", "0", "--ms", "180",
                            )
                            if await asyncio.wait_for(button.wait(), 20):
                                raise RuntimeError("BOOT press failed")
                            await asyncio.sleep(2)
                    break
                await asyncio.sleep(0.25)
        finally:
            if not task.done():
                task.cancel()
            forwarder.cancel()
            await asyncio.gather(forwarder, task, return_exceptions=True)
            for p in [proc, host, panel, button]:
                if p and p.returncode is None:
                    p.terminate()
                    try:
                        await asyncio.wait_for(p.wait(), 3)
                    except TimeoutError:
                        p.kill()
                        await p.wait()
            if task.done() and not task.cancelled():
                task.result()


if __name__ == "__main__":
    asyncio.run(main())
