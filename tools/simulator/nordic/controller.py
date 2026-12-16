"""Nordic controller ABI to Bumble. No keyboard, GATT server, or LTK in Python."""

import os
import struct

from bumble import hci, ll
from bumble.controller import Controller, LegacyAdvertiser

from .chip import CPU, GPIO, GPIOTE, pin as gpio

# LE and standard HCI opcodes with exact command payload lengths.
COMMANDS = {
    "cb_reset": (0x0C03, 0),
    "cb_set_event_mask": (0x0C01, 8),
    "cb_set_event_mask_page_2": (0x0C63, 8),
    "le_set_event_mask": (0x2001, 8),
    "cb_host_buffer_size": (0x0C33, 7),
    "le_read_buffer_size": (0x2002, 0),
    "ip_read_bd_addr": (0x1009, 0),
    "le_read_filter_accept_list_size": (0x200F, 0),
    "le_set_random_address": (0x2005, 6),
    "le_set_adv_params": (0x2006, 15),
    "le_set_adv_data": (0x2008, 32),
    "le_set_scan_response_data": (0x2009, 32),
    "le_set_adv_enable": (0x200A, 1),
    "le_long_term_key_request_reply": (0x201A, 18),
    "le_long_term_key_request_negative_reply": (0x201B, 2),
    "le_clear_resolving_list": (0x2029, 0),
    "le_set_address_resolution_enable": (0x202D, 1),
    "le_set_resolvable_private_address_timeout": (0x202E, 2),
    "le_add_device_to_resolving_list": (0x2027, 39),
    "le_remove_device_from_resolving_list": (0x2028, 7),
    "le_set_privacy_mode": (0x204E, 8),
    "lc_disconnect": (0x0406, 3),
    "le_set_scan_enable": (0x200C, 2),
    "le_create_conn_cancel": (0x200E, 0),
}


class DirectedLegacy(LegacyAdvertiser):
    # Bumble's built-in legacy advertiser emits only ADV_IND.
    def send_advertising_data(self):
        if self.enabled and int(self.advertising_type) in (1, 4):
            self.controller.send_advertising_pdu(ll.AdvDirectInd(self.address, self.peer_address))
        else:
            super().send_advertising_data()


class VirtualRadio(Controller):
    writes = 0
    sleeping = False
    slept = False

    def send_hci_packet(self, p):
        if isinstance(p, hci.HCI_Command_Complete_Event):
            self.reply = bytes(p.return_parameters)
        elif isinstance(p, hci.HCI_Command_Status_Event):
            self.reply = bytes([int(p.status)])
        else:
            self.cpu.log("controller", type(p).__name__)
            data = bytes(p)
            if data[0] == 2 and data[7:9] == b"\x04\x00":
                self.cpu.log("ATT from dongle", hex(data[9]), "size", len(data))
                if data[9] in (0x12, 0x52):
                    self.writes += 1
                    if len(data) == 14 and data[12] == 8:
                        self.sleeping = bool(data[13])
                        self.slept |= self.sleeping
                        print(self.cpu.name, "received sleep flag", self.sleeping)
            self.cpu.incoming.append(data)

    def command(self, name, payload):
        opcode, n = COMMANDS[name]
        self.reply = None
        packet = hci.HCI_Packet.from_bytes(struct.pack("<BHB", 1, opcode, n) + payload)
        self.on_hci_command_packet(packet)
        if self.reply is None:
            raise RuntimeError("no controller reply " + name)
        return self.reply


class Board(CPU):
    def __init__(self, side, uicr=None):
        super().__init__(side, uicr)
        self.advertised = False
        self.key_events = 0
        self.acl = self.notifications = self.interrupts = self.samples = 0

    def connect(self, link):
        self.ctrl = VirtualRadio(
            self.name, link=link, public_address=f"AA:BB:CC:00:00:0{1 + self.side}"
        )
        self.ctrl.le_features &= ~hci.LeFeatureMask.LE_EXTENDED_ADVERTISING
        self.ctrl.le_legacy_advertiser = DirectedLegacy(self.ctrl)
        self.ctrl.cpu = self
        self.link = link

    def radio(self, name, a, b):
        if name == "sdc_hci_data_put":
            packet = bytes(
                self.uc.mem_read(a, 4 + int.from_bytes(self.uc.mem_read(a + 2, 2), "little"))
            )
            self.acl += 1
            if packet[6:8] == b"\x04\x00":
                self.log("ATT to dongle", hex(packet[8]), "size", len(packet))
                if packet[8] == 0x1B:
                    self.notifications += 1
                    if packet[11] in (0, 12):  # Key, ProfileKey
                        self.key_events += 1
                    self.log("notification type", packet[11], "length", len(packet[11:]))
            self.ctrl.on_packet(b"\x02" + packet)
            return 0
        name = name.removeprefix("sdc_hci_cmd_")
        if name == "le_rand":
            self.uc.mem_write(a, self.rng.randbytes(8))
            return 0
        if name == "cb_host_number_of_completed_packets":
            return 0
        _, n = COMMANDS[name]
        payload = bytes(self.uc.mem_read(a, n)) if n else b""
        if (
            name == "le_long_term_key_request_reply"
            and self.side == 1
            and os.environ["CASE"] == "wrong-key"
        ):
            # Introduce a one-bit mismatch at the virtual controller boundary only.
            print("Injected wrong right LTK")
            payload = payload[:-1] + bytes([payload[-1] ^ 1])
        response = self.ctrl.command(name, payload)
        if len(response) > 1:
            self.uc.mem_write(b if n else a, response[1:])
        if name == "le_set_adv_enable" and payload[0] and not response[0]:
            self.advertised = True
            print(self.name, "firmware started advertising")
        return response[0]

    def switch(self, r, c, down):
        if down:
            self.keys.add((r, c))
        else:
            self.keys.discard((r, c))
        value = self.inputs()
        pending = False
        contacts = (gpio(self.direct[r][c]),) if self.direct else (self.rows[r], self.cols[c])
        for pin in contacts:
            bank, bit = divmod(pin, 32)
            sense = (self.r(GPIO + 0x200 + 0x300 * bank + 4 * bit) >> 16) & 3
            if sense == 2 + (1 - (value >> pin & 1)):
                self.latch[bank] |= 1 << bit
                pending = True
        if pending:
            self.w(GPIOTE + 0x17C, 1)
            self.interrupts += 1
            self.call("GPIOTE")
