import sys

sys.path.insert(0, "upstream/tools")
from cosim_tcp import main, wire
from cosim_tcp.devices.lcd_view import MAX_SIDE, LcdView


def claims(self):
    return [
        wire.ld(3, b"".join(wire.field(i, wire.varint(pin)) for i, pin in ((1, 4), (2, 5), (3, 3))))
    ]


def render(self):
    p = self.panel
    if not p.windows:
        return None

    def rows():
        for y in range(26, 106):
            start = (y * MAX_SIDE + 1) * 3
            # This panel uses INVON with ordinary RGB565 input.
            row = p.fb[start : start + 160 * 3]
            yield bytes(255 - v for v in row) if p.inverted else row

    return 160, 80, rows()


LcdView.claims = claims
LcdView.render = render
main()
