"""Does a 0108 branch honour its A field (bits 46:31) when the condition is false?

H1 (fxfall / RX-hash assumption): cond ? B : A        -> A may be any PC
H0 (npisa / NPU_MCODE.md):        cond ? B : PC+1     -> bits 46:31 ignored

Harness hooked at PC 5047 (`call t2w`), code in the dead block 3569..3581.
Only IPv4 ICMP (class code r5[14:8] == 0x1e) is affected; ARP/TCP/UDP pass through.
Each landing pad drops with its own drop.err code, read back from ppu_debug/drop_status:
    PC+1 pad -> busy          A pad -> rsp drop          B pad -> memory overflow
    high pad (PC 8192+3574 = 11766, optional) -> err flownum
    guards -> illegal_instr (A off by one, or a 13-bit-truncated high A)
    T0 landing on the A pad instead of B would mean the two targets are swapped

NPU_MCODE.md experiment 102. The first board run read ppu_debug/drop_status and missed
3 of 5 landings (the driver prints one register eight times, see NPU_MCODE.md); the
recorded result uses the ping readout below: one pad at a time is `ret` (the packet goes
back to stock code and the ping is answered), every other pad drops.

usage:  python3 exp102_twoway.py gen    (offline: listing, words, inst_set lines)
        python3 exp102_twoway.py run    (lab board via npukit; restores everything)
"""
import re
import sys
from pathlib import Path

ONT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ONT / 'build/npu-re'))
from npdis import split            # noqa: E402
from npisa import decode, hazards, parse   # noqa: E402

STOCK = split((ONT / 'extracted/kernel1/rootfs/etc/mcode/mcode_133.bin').read_bytes())[1]
HOOK, BASE = 5047, 3569
SRC = '''
t2w:
    clr r0[15:0]                  ; displaced stock word at PC 5047
    [!r8.27] br pass              ; not IPv4
    b.ne r5[14:8], 0x1e, pass     ; not ICMP
test:
    br pass                       ; word under test (harmless while installing)
fall:
    drop.err 3                    ; PC+1 -> busy
    drop.err 0                    ; guard -> illegal_instr
    drop.err 0
padA:
    drop.err 1                    ; A -> rsp drop
    drop.err 0
    drop.err 0
padB:
    drop.err 2                    ; B -> memory overflow
    drop.err 0
pass:
    ret
'''


def assemble(src, base):
    labels, insns, pc = {}, [], base
    for line in src.splitlines():
        line = line.split(';')[0].strip()
        if not line:
            continue
        if re.match(r'^[A-Za-z_]\w*:$', line):
            labels[line[:-1]] = pc
            continue
        insns.append((pc, line))
        pc += 1
    return labels, [(p, parse(t, p, labels)) for p, t in insns]


L, WORDS = assemble(SRC, BASE)
T = L['test']
# 8192 + a guard PC: a 13-bit-truncated A lands on that guard (illegal_instr), not on live code
HIGH = 8192 + L['fall'] + 1


def cond_of(text):
    """10-bit condition code of '[cond]' via the assembler (bits 14:5 of a br)."""
    return (parse(f'{text} br #{T + 5}', T, {}) >> 5) & 0x3ff


def br2(a, b, cond):
    return (0x0108 << 48) | (a << 31) | (b << 15) | (cond << 5)


NEVER, ALWAYS = 0x009, 0x029          # board exp70: select 0 = constant 0
F_IPV4 = cond_of('[!r8.27]')          # false for an IPv4 ping
# sanity: br2 with A = PC+1 must equal what the assembler emits
assert br2(T + 1, L['padB'], ALWAYS) == parse(f'br #{L["padB"]}', T, {})
assert br2(T + 1, L['padB'], F_IPV4) == parse(f'[!r8.27] br #{L["padB"]}', T, {})

VARIANTS = [  # name, word, expected under H1, expected under H0
    ('T0 always, A=padA', br2(L['padA'], L['padB'], ALWAYS), 'padB', 'padB'),
    ('T1 never,  A=PC+1', br2(T + 1, L['padB'], NEVER), 'fall', 'fall'),
    ('T2 never,  A=padA', br2(L['padA'], L['padB'], NEVER), 'padA', 'fall'),
    ('T3 !r8.27, A=padA', br2(L['padA'], L['padB'], F_IPV4), 'padA', 'fall'),
]
HIGH_VARIANT = (f'T4 never,  A={HIGH}', br2(HIGH, L['padB'], NEVER), 'padHi', 'fall')
HIGH_WORD = parse('drop.err 4', HIGH, {})


def cmd(pc, w):
    return f'echo {pc:x} {w >> 32:x} {w & 0xffffffff:x} > /sys/devices/platform/np/ppu_debug/inst_set'


def gen():
    for pc, w in WORDS:
        f, d = decode(w, pc)
        print(f'{pc:5}  {w:016x}  {f.text(d, lambda x: f"L{x}") if f else ".word"}')
    print('hazards:', hazards([w for _, w in WORDS], BASE))
    print(f'hook {HOOK}: stock {STOCK[HOOK]:016x} -> {parse(f"call #{BASE}", HOOK, {}):016x}')
    print('\nvariants (written to PC %d):' % T)
    for name, w, h1, h0 in VARIANTS + [HIGH_VARIANT]:
        f, _ = decode(w, T)
        print(f'  {name}  {w:016x}  npisa:{"ok" if f else "rejects"}  H1->{h1:8s} H0->{h0}')
    print(f'  (T4 also needs PC {HIGH} = {HIGH_WORD:016x} drop.err 4)')
    print('\napply (hook last):')
    for pc, w in WORDS + [(HOOK, parse(f'call #{BASE}', HOOK, {}))]:
        print(' ', cmd(pc, w))
    print('restore (hook first):')
    for pc in [HOOK] + [p for p, _ in WORDS]:
        print(' ', cmd(pc, STOCK[pc]))


def run():
    sys.path.insert(0, str(ONT / 'npu'))
    from npukit import board, link
    t = sys.modules[__name__]
    RET = parse('ret', 0, {})
    pads = {'fall': t.L['fall'], 'padA': t.L['padA'], 'padB': t.L['padB']}
    orig = dict(t.WORDS)
    variants = t.VARIANTS + [t.HIGH_VARIANT]
    assert board.health()['ok']
    hook = (t.HOOK, parse(f'call #{t.BASE}', t.HOOK, {}))
    link.script([t.cmd(p, w) for p, w in t.WORDS + [hook]], name='twoway_apply')
    print('installed; transparent ping', board.ping(3)[0], '/3', flush=True)
    saved_hi = board.inst_get(t.HIGH)[0].get(t.HIGH)
    print(f'PC {t.HIGH} original word {saved_hi:016x}', flush=True)
    board.inst_set(t.HIGH, t.HIGH_WORD)                      # drop.err 4 while not probed
    res = {name: [] for name, *_ in variants}
    try:
        for pname, ppc in list(pads.items()) + [('padHi', t.HIGH)]:
            board.inst_set(ppc, RET)
            for name, w, h1, h0 in variants:
                if pname == 'padHi' and not name.startswith(('T2', 'T4')):
                    continue
                board.inst_set(t.T, w)
                got = board.ping(3)[0]
                if got:
                    res[name].append(pname)
                print(f'  pad={pname:5s} {name}  ping {got}/3', flush=True)
            board.inst_set(t.T, orig[t.T])
            board.inst_set(ppc, t.HIGH_WORD if ppc == t.HIGH else orig[ppc])
    finally:
        board.inst_set(t.T, orig[t.T])
        link.script([t.cmd(p, t.STOCK[p]) for p in [t.HOOK] + [p for p, _ in t.WORDS]], name='twoway_restore')
        if saved_hi is not None:
            board.inst_set(t.HIGH, saved_hi)
        print('restored;', board.health(), flush=True)
    exp = {'T0': ('padB', 'padB'), 'T1': ('fall', 'fall'), 'T2': ('padA', 'fall'), 'T3': ('padA', 'fall'), 'T4': ('padHi', 'fall')}
    for name, *_ in variants:
        h1, h0 = exp[name[:2]]
        got = res[name]
        v = 'H1' if got == [h1] and h1 != h0 else 'H0' if got == [h0] and h1 != h0 else 'control ok' if got == [h1] else 'UNEXPECTED'
        print(f'RESULT {name}: landed on {got or "nothing (guard/elsewhere)"} -> {v}')


if __name__ == '__main__':
    {'gen': gen, 'run': run}[sys.argv[1]]()
