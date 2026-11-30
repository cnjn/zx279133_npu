"""NPU_MCODE.md experiment 105, part b. WARNING: case C (exp88 word) hangs the NP until reboot. op19 round 2 (tables 3 = 128-bit, 8 = 32-bit already filled; SDT 3 eram_base 0x4215).
A: index register = raw row address (0x4215+row)  B: correct op19 but hi byte 0x00 (as exp88)
C: exp88's exact word + exp88 SETUP. One packet each, health + CPU path checked between."""
import re, sys
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parents[2] / 'npu'))
import bench
from npukit import board, link

def op19(src, sdt, b29=0, off=0, hi=0x06, cond=0x029):
    return (0x0018 << 48) | (hi << 40) | (src << 35) | (((sdt << 5) | (b29 << 4) | off) << 16) | (cond << 5) | 0x13
CLEAN = []
for S in range(4):
    CLEAN += ['xmovi idx[0..3], 0x0', 'nop', f'lkup s{S}, 0x2, #34']
DUMP = [f'st h1+{48 + 4 * i}, r{32 + i}' for i in range(20)] + ['br reflect']
SETUP88 = CLEAN + ['movw r29, 0x5', 'nop', 'xmov idx[0..3], r29', 'kmov key[0..3], r20', 'kmov key[4..7], r21',
                   'movw r30, 0x1b000160', 'nop', 'xmov idx[128..131], r30', 'xmovi idx[132..135], 0x0',
                   'xmovi idx[136..139], 0x0', 'nop']
b = bench.Bench('op19b')
B = {'A raw-addr': b.block(CLEAN + [f'.word {op19(20, 3):#018x}', 'nop'] + DUMP, 'self'),
     'A2 raw-addr sdt0': b.block(CLEAN + [f'.word {op19(20, 0):#018x}', 'nop'] + DUMP, 'self'),
     'B hi=00': b.block(CLEAN + [f'.word {op19(20, 3, hi=0):#018x}', 'nop'] + DUMP, 'self'),
     'C exp88': b.block(SETUP88 + ['lkup s1, 0x13, #201', 'nop', 'nop'] + DUMP, 'self')}
print({k: f'{op19(20,3):016x}' if k.startswith('A ') else '' for k in B})

def cpu_path():
    h = board.health()
    return h['ok'], h['ping_replies'], h['idm_dma_to_cpu']

def tables():
    return {'#34/0': board.se_read(34, 0), '#25/0..3': [board.se_read(25, i, 1)[0] for i in range(4)],
            '#3/3': board.se_read(3, 3)}

if __name__ == '__main__':
    print(link.ser('echo 201 1 64 > /sys/devices/platform/np/se_debug/creat_eram_sdt; echo ok', 20)[-40:])
    before = tables(); print('tables before', before, flush=True)
    print(b.install()); print('threads', bench.health(), 'cpu', cpu_path(), flush=True)
    plan = [('A raw-addr', [0x4215 + 3, 0]), ('A raw-addr', [3 << 7, 0]), ('A2 raw-addr sdt0', [0x4215 + 3, 0]),
            ('B hi=00', [3, 0]), ('C exp88', [0xa1a2a3a4, 2])]
    for name, ins in plan:
        r = b.run([(B[name], ins)], window=1, rounds=1)[0]
        w = r and r['w']
        print(f'{name:18s} in={[hex(x) for x in ins]} ->', 'NO REPLY' if r is None else ' '.join(f'{x:08x}' for x in w), flush=True)
        thr = bench.health(); ok = cpu_path()
        print(f'    threads {thr}  cpu path ok/ping/idm {ok}', flush=True)
        if not ok[0]:
            print('    CPU PATH DOWN after', name, flush=True)
            after = tables(); print('    tables after', after, flush=True)
            break
    else:
        print('tables after', tables())
    print(b.restore())
    print('final', cpu_path())
