"""NPU_MCODE.md experiment 105, part c. WARNING: false-condition cases hang the NP until reboot. Bisect what makes exp88's op19 word (0018001920800013) lethal. usage: op19c.py NAME[,NAME...]"""
import sys
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parents[2] / 'npu'))
import bench
from npukit import board, link
W88 = 0x0018001920800013
CLEAN = []
for S in range(4):
    CLEAN += ['xmovi idx[0..3], 0x0', 'nop', f'lkup s{S}, 0x2, #34']
SETUP88 = CLEAN + ['movw r29, 0x5', 'nop', 'xmov idx[0..3], r29', 'kmov key[0..3], r20', 'kmov key[4..7], r21',
                   'movw r30, 0x1b000160', 'nop', 'xmov idx[128..131], r30', 'xmovi idx[132..135], 0x0',
                   'xmovi idx[136..139], 0x0', 'nop']
DUMP = [f'st h1+{48 + 4 * i}, r{32 + i}' for i in range(20)] + ['br reflect']
V = {'C1 cond=029': (SETUP88, (W88 & ~0xffe0) | (0x029 << 5)),
     'C2 bit32=0': (SETUP88, W88 & ~(1 << 32)),
     'C3 bit29=0': (SETUP88, W88 & ~(1 << 29)),
     'C4 no-setup': (CLEAN, W88),
     'C0 exp88': (SETUP88, W88),
     'C7 clean cond=[r8.27]': (CLEAN, None),
     'C5 clean cond=009': (CLEAN, None),
     'C6 clean cond=000': (CLEAN, None)}
def op19(src, sdt, cond):
    return (0x0018 << 48) | (0x06 << 40) | (src << 35) | ((sdt << 5) << 16) | (cond << 5) | 0x13
import importlib; sys.path.insert(0, str(HERE.parents[1] / 'npu-re')); from npisa import parse as _p
C_R827 = (_p('[r8.27] br #1', 0, {}) >> 5) & 0x3ff
V['C7 clean cond=[r8.27]'] = (CLEAN, op19(20, 3, C_R827))
V['C5 clean cond=009'] = (CLEAN, op19(20, 3, 0x009))
V['C6 clean cond=000'] = (CLEAN, op19(20, 3, 0x000))
b = bench.Bench('op19c')
B = {n: b.block(s + [f'.word {w:#018x}', 'nop', 'nop'] + DUMP, 'self') for n, (s, w) in V.items()}
if __name__ == '__main__':
    names = sys.argv[1].split(',')
    print(link.ser('echo 201 1 64 > /sys/devices/platform/np/se_debug/creat_eram_sdt; echo ok', 20)[-30:])
    print(b.install()); print('start', bench.health(), board.health()['ok'], flush=True)
    for n in names:
        r = b.run([(B[n], [0xa1a2a3a4, 2])], window=1, rounds=1)[0]
        h = board.health()
        print(f'{n:14s} word={V[n][1]:016x} reply={"yes" if r else "NO"} threads={bench.health()} cpu_ok={h["ok"]} ping={h["ping_replies"]}', flush=True)
        if not h['ok']:
            print('LETHAL:', n); break
    print(b.restore())
