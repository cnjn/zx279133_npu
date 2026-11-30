"""NPU_MCODE.md experiment 103. Run fxfall's ESP compare words (bug) and the corrected words on the NP via the UDP bench.
The text forms assemble bit-identical to the patch words except the (relocated) target."""
import json, sys
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parents[2] / 'npu'))
import bench

WORDS = {'bug  b.ne r16[7:0],0x12 (PC 11859)': 'b.ne r16[7:0], 0x12, @t',
         'bug  b.ne r2[7:0],0x12  (PC 11883)': 'b.ne r2[7:0], 0x12, @t',
         'fix  b.eq r16[7:0],0x32': 'b.eq r16[7:0], 0x32, @t',
         'fix  b.eq r2[7:0],0x32': 'b.eq r2[7:0], 0x32, @t'}
INPUTS = [50, 18, 0, 1, 4, 6, 17, 41, 47, 51, 58, 255, 0x132, 0xff12, 0x52, 0x92, 0x33, 0x13]
b = bench.Bench('espcmp')
blk = {}
for name, cmp in WORDS.items():
    blk[name] = b.block(['movi32 r29, 0x0', 'mov r16, r20', 'mov r2, r20', 'nop', cmp,
                         'movi r29[3:0], 0x1', 'br page_hi', '@t:', 'movi r29[3:0], 0x2'], 'hi')
if __name__ == '__main__':
    print(b.install())
    print('health', bench.health())
    vec = [(blk[n], [x]) for n in WORDS for x in INPUTS]
    res = b.run(vec, window=16)
    print('health', bench.health())
    print(b.restore())
    out = {}
    for (k, ins), r in zip(vec, res):
        name = next(n for n in WORDS if blk[n] == k)
        out.setdefault(name, []).append((ins[0], None if r is None else {1: 'fall', 2: 'TAKEN'}.get(r['r29'], hex(r['r29']))))
    for name, rows in out.items():
        print(name)
        print('   ', '  '.join(f'{x:#x}:{t}' for x, t in rows))
    json.dump(out, open(HERE / 'runs/exp103.json', 'w'))
