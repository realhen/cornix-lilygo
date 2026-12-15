"""Generate a composite of two native 160x80 screen design mockups. No dependencies."""
import struct
import zlib
from pathlib import Path

FONT = dict(zip("ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789%/-.+:", """
0E11111F111111 1E11111E11111E 0F10101010100F 1E11111111111E 1F10101E10101F 1F10101E101010 0F10101711110F 1111111F111111 1F04040404041F 0702020212120C 11121418141211 1010101010101F 111B1515111111 11191513111111 0E11111111110E 1E11111E101010 0E11111115120D 1E11111E141211 0F10100E01011E 1F040404040404 1111111111110E 11111111110A04 1111111515150A 11110A040A1111 11110A04040404 1F01020408101F 0E11131519110E 040C040404040E 0E11010204081F 1E01010601011E 02060A121F0202 1F10101E01011E 0608101E11110E 1F010204080808 0E11110E11110E 0E11110F01020C 19190204081313 01010204081010 0000001F000000 00000000000C0C 0004041F040400 000C0C000C0C00
""".split()))
BG = "#080D0A"
PANEL = "#101C15"
WHITE = "#EAF6EC"
DIM = "#91A79A"
MINT = "#8DE4AE"
GOLD = "#F9C776"
EDGE = "#294336"

class Canvas:
    def __init__(self, width, height, color):
        self.w, self.h = width, height
        self.pixels = bytearray(self.rgb(color) * (width * height))
    @staticmethod
    def rgb(color):
        return bytes.fromhex(color.removeprefix("#"))
    def box(self, x, y, w, h, color):
        assert 0 <= x <= x+w <= self.w and 0 <= y <= y+h <= self.h
        row = self.rgb(color) * w
        for yy in range(y, y+h):
            offset = (yy*self.w+x)*3
            self.pixels[offset:offset+3*w] = row
    def text(self, x, y, text, color=WHITE, scale=1):
        for i, c in enumerate(text.upper()):
            if c == " ":
                continue
            for row, bits in enumerate(bytes.fromhex(FONT[c])):
                for col in range(5):
                    if bits & (1 << (4-col)):
                        self.box(x+(i*6+col)*scale, y+row*scale, scale, scale, color)
    def paste(self, source, x, y, scale):
        for iy in range(source.h):
            row = bytes().join(
                source.pixels[(iy*source.w+ix)*3:(iy*source.w+ix+1)*3] * scale
                for ix in range(source.w)
            )
            for sy in range(scale):
                offset = ((y+iy*scale+sy)*self.w+x)*3
                self.pixels[offset:offset+len(row)] = row
    def write_png(self, path):
        def png_chunk(kind, body):
            return struct.pack(">I", len(body))+kind+body+struct.pack(">I", zlib.crc32(kind+body))
        stride = self.w*3
        raw = b"".join(b"\0"+self.pixels[i:i+stride] for i in range(0,len(self.pixels),stride))
        path.write_bytes(b"\x89PNG\r\n\x1a\n"+
                         png_chunk(b"IHDR", struct.pack(">IIBBBBB",self.w,self.h,8,2,0,0,0))+
                         png_chunk(b"IDAT",zlib.compress(raw))+png_chunk(b"IEND",b""))

def screen(left, right):
    c = Canvas(160,80,BG)
    c.text(8, 6, "CORNIX LP", MINT)
    c.text(117, 6, "USB OK", DIM)
    c.box(8, 17, 144, 1, EDGE)
    for y, label, (linked, percent) in [(21,"LEFT",left),(44,"RIGHT",right)]:
        c.box(7, y, 146, 20, PANEL)
        c.text(13, y+7, label, WHITE)
        c.box(59, y+8, 4, 4, MINT if linked else GOLD)
        c.text(69, y+7, "LINKED" if linked else "NO LINK", MINT if linked else GOLD)
        if linked and percent is not None:
            value=f"{percent}%"
            c.text(150-len(value)*6,y+7,value,WHITE)
        elif linked:
            c.text(138,y+7,"--",DIM)
    c.text(8, 70, "L1 NAV", DIM)
    return c

both = screen((True,75),(True,92))
one = screen((True,75),(False,None))
out = Canvas(1060,377,"#101914")
out.text(32,24,"CORNIX LP RECEIVER",WHITE,3)
out.text(32,60,"ONE SCREEN / TWO LINK STATES / SIMULATED DATA",DIM,2)
for x, plate, label in [(32, both, "BOTH HALVES LINKED"),(548,one,"RIGHT HALF OFFLINE")]:
    out.box(x-2, 97, 484, 244, EDGE)
    out.paste(plate,x,99,3)
    out.text(x,351,label,MINT,2)
out.write_png(Path(__file__).with_name("cornix-lilygo-screen-unified.png"))
