"""Dump the parser's descriptor fields for test frames (src MAC = fake_sa) and reflect them.
Hook PC 5047 `call probe`, code at 3569. Reflected frame carries at h1+64..95:
h3+8, h3+40, h3+48, h3+68, h3+44, h3+64, r14, r8.
NPU_MCODE.md experiment 104.   usage: python3 exp104_parser.py [run]   (no argument = offline check)"""
import ipaddress, re, struct, sys
from pathlib import Path
ONT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ONT / 'build/npu-re')); sys.path.insert(0, str(ONT / 'npu'))
from npdis import split
from npisa import decode, hazards, parse
STOCK = split((ONT / 'extracted/kernel1/rootfs/etc/mcode/mcode_133.bin').read_bytes())[1]
HOOK, BASE = 5047, 3569
SRC = '''
probe:
    clr r0[15:0]
    ld r20[15:0], h1+6
    ld r21, h1+8
    nop
    b.ne r20[15:0], 0x200, pass
    b.ne r21[31:16], 0x0, pass
    b.ne r21[15:0], 0x2, pass
    ld r22, h3+8
    ld r23, h3+40
    ld r24, h3+48
    ld r25, h3+68
    ld r26, h3+44
    ld r27, h3+64
    nop
    st h1+64, r22
    st h1+68, r23
    st h1+72, r24
    st h1+76, r25
    st h1+80, r26
    st h1+84, r27
    st h1+88, r14
    st h1+92, r8
    ld r20[15:0], h1+0
    ld r21, h1+2
    ld r22[15:0], h1+6
    ld r23, h1+8
    nop
    st h1+0, r22[15:0]
    st h1+2, r23
    st h1+6, r20[15:0]
    st h1+8, r21
    ld r28, h3+44
    ld r29, h3+20
    ld r30, h3+8
    nop
    mov r29[7:2], r28[31:26]
    movi r30[15:7], 0x0
    nop
    st h3+20, r29
    st h3+8, r30
    send
pass:
    ret
'''
def assemble(src, base):
    labels, insns, pc = {}, [], base
    for line in src.splitlines():
        line = line.split(';')[0].strip()
        if not line: continue
        if re.match(r'^[A-Za-z_]\w*:$', line): labels[line[:-1]] = pc; continue
        insns.append((pc, line)); pc += 1
    return labels, [(p, parse(t, p, labels)) for p, t in insns]
L, WORDS = assemble(SRC, BASE)
assert BASE + len(WORDS) <= 3626, len(WORDS)
cmd = lambda pc, w: f'echo {pc:x} {w >> 32:x} {w & 0xffffffff:x} > /sys/devices/platform/np/ppu_debug/inst_set'

MAGIC = b'ACLT'
def csum(b):
    if len(b) % 2: b += b'\0'
    s = sum(struct.unpack(f'!{len(b)//2}H', b))
    while s >> 16: s = (s & 0xffff) + (s >> 16)
    return ~s & 0xffff
def eth(cfg, et): 
    m = lambda s: bytes.fromhex(s.replace(':', ''))
    return m(cfg.board.addr) + m(cfg.test.fake_sa) + et
def v4(cfg, proto, l4):
    pay = l4 + bytes(100 - 34 - len(l4)) + MAGIC + bytes(100)
    h = struct.pack('!BBHHHBBH4s4s', 0x45, 0, 20 + len(pay), 0x4242, 0, 64, proto, 0,
                    ipaddress.IPv4Address('192.168.1.2').packed, ipaddress.IPv4Address(cfg.board.ip).packed)
    h = h[:10] + struct.pack('!H', csum(h)) + h[12:]
    return eth(cfg, b'\x08\x00') + h + pay
def v6(cfg, nh, l4):
    pay = l4 + bytes(100 - 54 - len(l4)) + MAGIC + bytes(80)
    h = struct.pack('!IHBB16s16s', 6 << 28, len(pay), nh, 64,
                    ipaddress.IPv6Address('2001:db8::2').packed, ipaddress.IPv6Address('2001:db8::1').packed)
    return eth(cfg, b'\x86\xdd') + h + pay
def frames(cfg):
    esp = struct.pack('!II', 0x11223344, 1)
    return [('v4 UDP (control)', v4(cfg, 17, struct.pack('!HHHH', 40000, 40001, 170, 0))),
            ('v4 ICMP echo',     v4(cfg, 1, struct.pack('!BBHHH', 8, 0, 0, 0x77, 1)[:8])),
            ('v4 ESP',           v4(cfg, 50, esp)),
            ('v4 AH',            v4(cfg, 51, struct.pack('!BBHI', 59, 4, 0, 0x55667788))),
            ('v4 GRE',           v4(cfg, 47, struct.pack('!HHI', 0, 0x0800, 0))),
            ('v4 IPIP',          v4(cfg, 4, struct.pack('!BBHI', 0x45, 0, 0x0054, 0))),
            ('v6 UDP (control)', v6(cfg, 17, struct.pack('!HHHH', 40000, 40001, 130, 0))),
            ('v6 ESP',           v6(cfg, 50, esp)),
            ('v6 ICMPv6',        v6(cfg, 58, struct.pack('!BBHI', 128, 0, 0, 0x770001)))]

def fields(f):
    w = struct.unpack_from('>8I', f, 64)
    h8, h40, h48, h68, h44, h64, r14, r8 = w
    return (f'L4off(h3+8[27:21])={(h8 >> 21) & 0x7f:3d}  class(h3+40[31:25])={h40 >> 25:#04x} '
            f'v4={h40 >> 23 & 1} v6={h40 >> 22 & 1} tcp={h40 >> 16 & 1} udp={h40 >> 15 & 1} '
            f'v4L3={(h40 >> 8) & 0x7f} v6L3={(h40 >> 1) & 0x7f} h3+68[23:16]={(h68 >> 16) & 0xff} '
            f'pkttype={h64 & 0xff:#04x} r14[6:0]={r14 & 0x7f} | raw {" ".join(f"{x:08x}" for x in w)}')

if __name__ == '__main__':
    for pc, w in WORDS:
        f, d = decode(w, pc)
    print('words', len(WORDS), 'hazards', hazards([w for _, w in WORDS], BASE))
    if len(sys.argv) > 1 and sys.argv[1] == 'run':
        from npukit import board, link
        from npukit.config import cfg
        c = cfg()
        for pc in range(BASE & ~3, BASE + len(WORDS), 4):
            got = board.inst_get(pc)[0]
            assert all(got[p] == STOCK[p] for p in got), f'not stock at {pc}'
        assert board.health()['ok']
        hook = (HOOK, parse(f'call #{BASE}', HOOK, {}))
        try:
            link.script([cmd(p, w) for p, w in WORDS + [hook]], name='esp_apply')
            print('installed; normal ping', board.ping(3)[0], '/3')
            fl = frames(c)
            p = Path('/tmp/esp_frames.txt'); p.write_text(''.join(f.hex() + '\n' for _, f in fl))
            link.mac_put(p, f'{link.workdir()}/esp_frames.txt')
            out = link.mac(f'cd {link.workdir()} && python3 rawtest.py {c.mac.iface} esp_frames.txt 0.2 1.5', 90)
            rx = [bytes.fromhex(l.split()[2]) for l in out.splitlines() if l.startswith('RX ')]
            print('sent', len(fl), 'reflected', len(rx))
            for f in rx:
                v6f = f[12:14] == b'\x86\xdd'
                proto = f[20] if v6f else f[23]
                name = next(n for n, g in fl if g[12:14] == f[12:14] and (g[20] if v6f else g[23]) == proto)
                print(f'{name:18s} {fields(f)}')
        finally:
            link.script([cmd(p, STOCK[p]) for p in [HOOK] + [p for p, _ in WORDS]], name='esp_restore')
            print('restored;', board.health())
