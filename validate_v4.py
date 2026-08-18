# -*- coding: utf-8 -*-
"""v4 新增产物质量验证：对 v4_log.csv 中 sign=OK / photo=OK 的新文件做连通域/墨迹/几何校验，揪出可疑误报。"""
import os, csv, fitz
from collections import deque

OUT_ROOT = r'D:\2024.2025\extracted_all'

def analyze(png):
    try:
        doc = fitz.open(png)
        pg = doc[0]
        pix = pg.get_pixmap(dpi=120)
        doc.close()
    except Exception:
        return None
    if pix.n < 3: return None
    W, H = pix.width, pix.height
    s = pix.samples; nch = pix.n
    gray = [(s[i*nch] + s[i*nch+1] + s[i*nch+2])//3 for i in range(W*H)]
    binar = [g < 120 for g in gray]
    ink = sum(binar); ratio = ink/(W*H)
    visited = [False]*(W*H); comps = []
    for idx in range(W*H):
        if binar[idx] and not visited[idx]:
            q = deque([idx]); visited[idx] = True
            minx = maxx = idx % W; miny = maxy = idx // W
            while q:
                c = q.popleft(); cx, cy = c % W, c // W
                if cx < minx: minx = cx
                if cx > maxx: maxx = cx
                if cy < miny: miny = cy
                if cy > maxy: maxy = cy
                for dx in (-1, 0, 1):
                    for dy in (-1, 0, 1):
                        nx, ny = cx+dx, cy+dy
                        if 0 <= nx < W and 0 <= ny < H:
                            ni = ny*W + nx
                            if binar[ni] and not visited[ni]:
                                visited[ni] = True; q.append(ni)
            cw, ch = maxx-minx+1, maxy-miny+1
            comps.append((cw*ch, cw/ch if ch else 0))
    comps.sort(reverse=True)
    return dict(w=W, h=H, ratio=round(ratio, 3), ncomp=len(comps),
                top_aspect=round(comps[0][1], 2) if comps else 0)

def check_sign(d, a):
    if a is None: return None
    flag = ""
    if a['ncomp'] == 1 and (a['top_aspect'] > 6 or a['ratio'] > 0.7):
        flag = "单块实心/整行文字"
    if a['ratio'] < 0.003:
        flag = "墨迹过少"
    if a['ncomp'] >= 2 and a['ratio'] > 0.35:
        flag = "墨迹过密(疑印章/表格)"
    return flag

def check_photo(d, a):
    if a is None: return None
    flag = ""
    if a['ratio'] > 0.8:
        flag = "整块实心(疑印章)"
    if a['top_aspect'] > 4:
        flag = "超宽(疑非照片)"
    return flag

if __name__ == "__main__":
    logp = os.path.join(OUT_ROOT, 'v4_log.csv')
    if not os.path.exists(logp):
        print('无 v4_log.csv'); raise SystemExit(0)
    rows = list(csv.DictReader(open(logp, encoding='utf-8-sig')))
    ok_sign = [r for r in rows if r['结果'].startswith('sign=OK')]
    ok_photo = [r for r in rows if 'photo=OK' in r['结果']]
    print(f"v4 新增: 签字={len(ok_sign)} 证件照={len(ok_photo)}")
    bad_s = []
    for r in ok_sign:
        p = os.path.join(OUT_ROOT, r['目录'], '7.签字.png')
        if not os.path.exists(p): continue
        a = analyze(p)
        flag = check_sign(r['目录'], a)
        if flag: bad_s.append((r['目录'], a, flag))
    bad_p = []
    for r in ok_photo:
        p = os.path.join(OUT_ROOT, r['目录'], '6.纯白底证件照.png')
        if not os.path.exists(p): continue
        a = analyze(p)
        flag = check_photo(r['目录'], a)
        if flag: bad_p.append((r['目录'], a, flag))
    print(f"签字可疑: {len(bad_s)} / {len(ok_sign)}")
    for d, a, f in bad_s[:20]:
        print(f"  {d[:36]:<38} {a} -> {f}")
    print(f"证件照可疑: {len(bad_p)} / {len(ok_photo)}")
    for d, a, f in bad_p[:20]:
        print(f"  {d[:36]:<38} {a} -> {f}")
