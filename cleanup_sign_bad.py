# -*- coding: utf-8 -*-
"""签字质量验证：对 extracted_all 下所有 7.签字.* 做手写笔迹特征分析，
识别误报（印刷文字行/印章/表格/整页截图），输出可疑清单。"""
import os, fitz, csv
from collections import deque

OUT_ROOT = r'D:\2024.2025\extracted_all'
SIG_PREFIX = "7.签字"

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
    if ratio <= 0: return dict(w=W, h=H, ratio=0, ncomp=0, top_aspect=0, red=0)
    # 红色占比（印章检测）
    red_n = 0
    for i in range(W*H):
        if binar[i]:
            o = i*nch
            r_, g_, b_ = s[o], s[o+1], s[o+2]
            if r_ > 120 and r_ > g_ + 40 and r_ > b_ + 40: red_n += 1
    red_ratio = red_n / ink if ink else 0
    # 连通域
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
            comps.append((cw*ch, cw/ch if ch else 0, cw, ch))
    comps.sort(reverse=True)
    big = comps[0] if comps else (0, 0, 0, 0)
    return dict(w=W, h=H, ratio=round(ratio, 3), ncomp=len(comps),
                top_area=big[0], top_aspect=round(big[1], 2),
                top_cw=big[2], top_ch=big[3], red=round(red_ratio, 3))

def classify(d, a):
    """返回 (是否可疑, 原因)。真签名特征：
    - 尺寸适中（宽 40~600，高 15~250）
    - 墨迹占比 0.01~0.55
    - 多连通域（>=2）或单连通域但长宽比 1.2~10 且非实心
    - 红色 < 0.4（排除印章）
    """
    if a is None: return (True, "read_err")
    reasons = []
    w, h = a['w'], a['h']
    if w < 30 or h < 10: reasons.append(f"过小{w}x{h}")
    if a['ratio'] < 0.005: reasons.append(f"墨迹过少{a['ratio']*100:.1f}%")
    if a['ratio'] > 0.6: reasons.append(f"墨迹过密{a['ratio']*100:.0f}%")
    if a['red'] > 0.4: reasons.append(f"红色{a['red']*100:.0f}%(印章?)")
    # 单一大组件且几乎占满 → 整块/整行
    if a['ncomp'] == 1:
        if a['top_aspect'] > 8: reasons.append(f"单长条宽高比{a['top_aspect']}(疑整行文字)")
        if a['ratio'] > 0.45: reasons.append(f"单实心块墨迹{a['ratio']*100:.0f}%")
    # 超多连通域且排列规律 → 印刷文字
    if a['ncomp'] >= 30 and a['ratio'] > 0.15:
        reasons.append(f"组件{a['ncomp']}个墨迹{a['ratio']*100:.0f}%(疑印刷字/表格)")
    return (bool(reasons), ", ".join(reasons))

if __name__ == "__main__":
    bad = []; good = 0
    stats = {}
    for d in sorted(os.listdir(OUT_ROOT)):
        ap = os.path.join(OUT_ROOT, d)
        if not os.path.isdir(ap): continue
        for f in os.listdir(ap):
            if not f.startswith(SIG_PREFIX): continue
            fp = os.path.join(ap, f)
            a = analyze(fp)
            if a is None:
                bad.append((d, f, "read_err"))
                continue
            susp, reason = classify(d, a)
            stats.setdefault('total', 0); stats['total'] += 1
            if susp:
                bad.append((d, f, reason))
            else:
                good += 1
    print(f"签字总数: {stats.get('total', 0)} | 合格: {good} | 可疑: {len(bad)}")
    with open(os.path.join(OUT_ROOT, "sign_cleanup_scan.csv"), "w", newline="", encoding="utf-8-sig") as fo:
        w = csv.writer(fo); w.writerow(["目录", "文件", "原因"]); w.writerows(bad)
    print(f"可疑清单已写入 sign_cleanup_scan.csv (前40行):")
    for d, f, reason in bad[:40]:
        print(f"  {d[:36]:<38} {f[:22]:<24} {reason}")
