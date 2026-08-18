# -*- coding: utf-8 -*-
"""签字质量扫描 v2：逐文件写日志，分块运行防崩溃（接受 start/end 参数）。
用法: python cleanup_sign_bad2.py [start] [end] [outcsv]"""
import os, sys, csv, gc

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import cleanup_sign_bad as csb

OUT = r'D:\2024.2025\extracted_all'

def collect():
    files = []
    for d in sorted(os.listdir(OUT)):
        ap = os.path.join(OUT, d)
        if os.path.isdir(ap):
            for f in os.listdir(ap):
                if f.startswith('7.签字'):
                    files.append(os.path.join(ap, f))
    return files

def scan_chunk(files, start, end, outcsv):
    bad = []; good = 0
    with open(os.path.join(OUT, 'sign_scan_progress.log'), 'a', encoding='utf-8') as lg:
        for fp in files[start:end]:
            d = os.path.basename(os.path.dirname(fp))
            f = os.path.basename(fp)
            try:
                a = csb.analyze(fp)
            except Exception as e:
                bad.append((d, f, f'analyze_err {e}'))
                continue
            if a is None:
                bad.append((d, f, 'read_err'))
                continue
            susp, reason = csb.classify(d, a)
            if susp: bad.append((d, f, reason))
            else: good += 1
        gc.collect()
    # append 到 csv
    mode = 'a' if os.path.exists(outcsv) else 'w'
    with open(outcsv, mode, newline='', encoding='utf-8-sig') as fo:
        w = csv.writer(fo)
        if mode == 'w': w.writerow(['目录', '文件', '原因'])
        w.writerows(bad)
    with open(os.path.join(OUT, 'sign_scan_progress.log'), 'a', encoding='utf-8') as lg:
        lg.write(f'chunk {start}-{end}: 合格={good} 可疑={len(bad)}\n')
    print(f'chunk {start}-{end}: 合格={good} 可疑={len(bad)}', flush=True)

if __name__ == '__main__':
    files = collect()
    total = len(files)
    print(f'total {total}', flush=True)
    start = int(sys.argv[1]) if len(sys.argv) > 1 else 0
    end = int(sys.argv[2]) if len(sys.argv) > 2 else total
    outcsv = sys.argv[3] if len(sys.argv) > 3 else os.path.join(OUT, 'sign_cleanup_scan.csv')
    scan_chunk(files, start, end, outcsv)
    print('done', flush=True)
