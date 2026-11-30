"""NPU_MCODE.md experiment 105, part a (own tables; T128/T32 env select them). op19 (fam 0x13) on our own eRAM tables, words built with fxfall's field layout:
   0018 | 06 | src<<35 | (sdt<<5 | b29<<4 | off)<<16 | cond 0x029<<5 | 0x13
Reference: ordinary direct-index read (xmov idx + lkup op 2). Results r32..r51 dumped."""
import json, re, sys
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parents[2] / 'npu'))
import bench

SE = '/sys/devices/platform/np/se_debug'
import os
T128, T32 = int(os.environ.get('T128', 100)), int(os.environ.get('T32', 101))
N = 16
def row(sdt, i, k): return 0xA0000000 | (sdt & 0xff) << 16 | i << 8 | k

def op19(src, sdt, b29=0, off=0, hi=0x06, cond=0x029):
    return (0x0018 << 48) | (hi << 40) | (src << 35) | (((sdt << 5) | (b29 << 4) | off) << 16) | (cond << 5) | 0x13

CLEAN = []
for S in range(4):
    CLEAN += ['xmovi idx[0..3], 0x0', 'nop', f'lkup s{S}, 0x2, #34']
DUMP = [f'st h1+{48 + 4 * i}, r{32 + i}' for i in range(20)] + ['br reflect']

b = bench.Bench('op19')
B = {}
def blk(name, lines): B[name] = b.block(CLEAN + lines + DUMP, 'self')
blk('REF op2 idx<-r20 #T128', ['xmov idx[0..3], r20', 'nop', f'lkup s0, 0x2, #{T128}', 'nop'])
blk('op19 src=r20 sdt=T128', [f'.word {op19(20, T128):#018x}', 'nop'])
blk('op19 src=r21 sdt=T128', [f'.word {op19(21, T128):#018x}', 'nop'])
blk('op19 src=r20 sdt=T128 off=2', [f'.word {op19(20, T128, off=2):#018x}', 'nop'])
blk('op19 src=r20 sdt=T128 b29=1', [f'.word {op19(20, T128, b29=1):#018x}', 'nop'])
blk('op19 src=r20 sdt=T32 (32b)', [f'.word {op19(20, T32):#018x}', 'nop'])

def setup():
    cmds = [f'echo {T128} 3 {N} > {SE}/creat_eram_sdt', f'echo {T32} 1 {N} > {SE}/creat_eram_sdt']
    for i in range(N):
        cmds.append(f'echo {T128} {i} 4 ' + ' '.join(f'{row(T128, i, k):x}' for k in range(4)) + f' > {SE}/cpu_set_eram_by_table_width')
        cmds.append(f'echo {T32} {i} 1 {row(T32, i, 0):x} 0 0 0 > {SE}/cpu_set_eram_by_table_width')
    cmds += [f'echo {T128} 5 > {SE}/eram_table_get', f'echo {T32} 5 > {SE}/eram_table_get',
             f'echo {T128} > {SE}/sdt_get', f'echo {T32} > {SE}/sdt_get']
    return bench_script(cmds)

def bench_script(cmds):
    from npukit import link
    return link.script(cmds, 180, name='op19_setup')

def show(name, vec, res):
    for (k, ins), r in zip(vec, res):
        if r is None:
            print(f'  {name:30s} in={ins[:2]}  NO REPLY'); continue
        w = r['w']
        tags = []
        for j, x in enumerate(w):
            if x >> 24 == 0xA0 and (x >> 16) & 0xff in (T128, T32):
                tags.append(f'r{32 + j}=t{(x >> 16) & 0xff}.row{(x >> 8) & 0xff}.w{x & 0xff}')
        print(f'  {name:30s} in={ins[:2]}  {" ".join(tags) or "no table data"}')
        print('      raw r32..r51:', ' '.join(f'{x:08x}' for x in w))

if __name__ == '__main__':
    step = sys.argv[1]
    if step == 'setup':
        print(setup()[-2500:])
    elif step == 'run':
        print(b.install()); print('health', bench.health())
        inputs = [[3, 9], [9, 3], [14, 1]]
        order = list(B)
        from exp75_se import se_stats
        prev = se_stats()
        for name in order:
            bench.ser('echo 1 > /sys/devices/platform/np/ppu_debug/me_drop_reason_clr', 15)
            vec = [(B[name], x) for x in inputs]
            res = b.run(vec, window=1, rounds=1)
            show(name, vec, res)
            cur = se_stats()
            d = {k: cur[k] - prev.get(k, 0) for k in cur if cur[k] != prev.get(k, 0) and ('se' in k.lower() or 'key' in k.lower())}
            prev = cur
            ds = bench.ser('dmesg -c >/dev/null; cat /sys/devices/platform/np/ppu_debug/drop_status; dmesg -c', 20)
            reasons = sorted({m[0] for m in re.findall(r'(\w[\w ]+)\(\d\):\s+1', ds)})
            pc = re.findall(r'rsp drop pc: (0x[0-9a-f]+)', ds)[:1]
            print('    se', d, '| drop', reasons, pc)
            print('    health', bench.health(), flush=True)
        print(b.restore())
