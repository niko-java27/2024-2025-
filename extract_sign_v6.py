# -*- coding: utf-8 -*-
"""v6 签字恢复器（针对用户反馈：v2/v4 误报多）：
v2/v4 用整页连通域扫描，把印刷文字/装饰花纹/印章/日期当签字，136 个误报中抽查全不是真签名。
v6 策略：
  A. 来源严格：只从【承诺书/合同/意向/聘用/申报/签名表】类 PDF/xlsx/docx 提取
  B. 页范围：只扫该文件最后 1-2 页（签名通常在末尾）
  C. 区域：页面中央 20%-95% 垂直区域（避开页眉、页码、底部页脚）
  D. 形态：连通域长宽比 1.3-14，尺寸合理（>=30x10），墨迹 0.005-0.50
  E. 排除：红色占比>0.4 的整块（印章/公章），连通域过多>40 且排列规则的（印刷文字）
"""
import os, fitz, csv, zipfile
from collections import deque

BASE_DIRS = [r'D:\2024.2025\part1', r'D:\2024.2025\part2',
             r'D:\2024.2025\part3', r'D:\2024.2025\part4']
OUT_ROOT = r'D:\2024.2025\extracted_all'
SEVENZ_FULL = r'C:/tmp/7zfull2/7z.exe'
SIG_OUT = "7.签字.png"
ARC_EXTS = ('.rar', '.zip', '.7z')
# 承诺/合同/意向/聘用/申报/签约类（最后页通常有手写签名）
SIGN_FILE_KW = ('承诺', '意向', '合同', '聘用', '申报', '签约', '声明',
                '申报书', '申请表', 'signature', 'signed', '签', '聘请', '人才计划')

def src_of(n):
    for b in BASE_DIRS:
        if os.path.isdir(os.path.join(b, n)): return os.path.join(b, n)
    return None

def extract_arc(arc, dst):
    """用完整版 7z.exe 解压（必须用 subprocess，os.system 对中文路径/特殊字符失败）。"""
    try:
        import subprocess
        r = subprocess.run([SEVENZ_FULL, 'x', '-y', arc, '-o' + dst],
                           capture_output=True, timeout=180)
        return r.returncode == 0
    except Exception:
        return False

def gather(src, scratch):
    res = []
    stack = [(src, 0)]
    seen = set()
    while stack:
        cur, depth = stack.pop()
        try: entries = os.listdir(cur)
        except: continue
        for e in entries:
            ap = os.path.join(cur, e)
            try:
                if os.path.isdir(ap):
                    stack.append((ap, depth))
                elif e.lower().endswith(ARC_EXTS) and depth < 6:
                    if ap not in seen:
                        seen.add(ap)
                        sub = os.path.join(scratch, f'arc_{len(seen)}')
                        os.makedirs(sub, exist_ok=True)
                        if extract_arc(ap, sub):
                            stack.append((sub, depth+1))
                elif e.lower().endswith(('.pdf', '.xlsx')):
                    res.append((ap, e))
            except: continue
    return res

def is_sign_file(fname):
    n = fname.lower()
    return any(k in n for k in SIGN_FILE_KW)

def find_signature_in_page(pg):
    """对单页：扫描中央 20%-95% 区域，找候选签名连通域。
    返回 (clip_rect, metrics) 或 None。"""
    wpt, hpt = pg.rect.width, pg.rect.height
    pix = pg.get_pixmap(dpi=110)
    if pix.n < 3: return None
    W, H = pix.width, pix.height
    s = pix.samples; nch = pix.n
    gray = [(s[i*nch] + s[i*nch+1] + s[i*nch+2])//3 for i in range(W*H)]
    binar = [g < 120 for g in gray]
    ink = sum(binar); ratio = ink/(W*H)
    if ratio < 0.002 or ratio > 0.45: return None
    # 红色像素（用于排除印章）
    red_n = 0
    for i in range(W*H):
        if binar[i]:
            o = i*nch
            r_, g_, b_ = s[o], s[o+1], s[o+2]
            if r_ > 120 and r_ > g_+40 and r_ > b_+40: red_n += 1
    red_ratio = red_n / ink if ink else 0
    if red_ratio > 0.4: return None
    # 仅扫描中央 20%-95% 区域
    y0 = int(H * 0.20)
    y1 = int(H * 0.95)
    visited = [False]*(W*H); comps = []
    for y in range(y0, y1):
        for x in range(W):
            idx = y*W + x
            if binar[idx] and not visited[idx]:
                q = deque([idx]); visited[idx] = True
                minx = maxx = x; miny = maxy = y
                while q:
                    c = q.popleft(); cx, cy = c%W, c//W
                    if cx < minx: minx = cx
                    if cx > maxx: maxx = cx
                    if cy < miny: miny = cy
                    if cy > maxy: maxy = cy
                    for dx in (-1, 0, 1):
                        for dy in (-1, 0, 1):
                            nx, ny = cx+dx, cy+dy
                            if y0 <= ny < y1 and 0 <= nx < W:
                                ni = ny*W + nx
                                if binar[ni] and not visited[ni]:
                                    visited[ni] = True; q.append(ni)
                cw, ch = maxx-minx+1, maxy-miny+1
                comps.append((minx, miny, maxx, maxy, cw, ch))
    qual = []
    for (minx, miny, maxx, maxy, cw, ch) in comps:
        if cw < 25 or ch < 8: continue
        aspect = cw / ch
        if not (1.3 <= aspect <= 14): continue
        if cw > 0.7*W or ch > 0.5*(y1-y0): continue
        qual.append((minx, miny, maxx, maxy, cw*ch))
    if not qual: return None
    qual.sort(key=lambda x: -x[4])
    if qual[0][4] < 100: return None  # 太小
    # 多组件阈值：>30 个组件 → 印刷字/表格/装饰（签名最多 20+ 个组件）
    if len(comps) > 30:
        return None
    minx, miny, maxx, maxy, _ = qual[0]
    scale = 72.0/110; pad = 10
    clip = fitz.Rect(max(0,(minx-pad))*scale, max(0,(miny-pad))*scale,
                     min(wpt,(maxx+pad)*scale), min(hpt,(maxy+pad))*scale)
    return clip, dict(ratio=round(ratio,3), red=round(red_ratio,3), ncomp=len(comps))

def process(name):
    out_ap = os.path.join(OUT_ROOT, name)
    if not os.path.isdir(out_ap): return None
    if any(f.startswith("7.签字") for f in os.listdir(out_ap)): return "skip_exist"
    src = src_of(name)
    if not src: return "no_src"
    scratch = os.path.join(r'C:/tmp', f'v6_{abs(hash(name))%100000}')
    os.makedirs(scratch, exist_ok=True)
    try:
        files = gather(src, scratch)
        # 来源严格：只查承诺/合同/意向/聘用/申报/签约类 PDF（不查普通 PDF/论文）
        cands = [(fp, fn) for fp, fn in files if fp.lower().endswith('.pdf') and is_sign_file(fn)]
        # 只看最后 2 页
        dest = os.path.join(out_ap, SIG_OUT)
        for fp, fn in cands:
            try:
                doc = fitz.open(fp)
            except: continue
            n_pages = len(doc)
            # 尝试最后 2 页，倒序
            for pno in [n_pages-1, n_pages-2]:
                if pno < 0: continue
                try:
                    pg = doc[pno]
                    r = find_signature_in_page(pg)
                    if r:
                        clip, info = r
                        pix = pg.get_pixmap(dpi=150, clip=clip)
                        pix.save(dest)
                        doc.close()
                        return f"OK {fn} p{pno+1} (ratio={info['ratio']}, red={info['red']}, ncomp={info['ncomp']})"
                except: continue
            doc.close()
        return "no_sign"
    finally:
        import shutil
        shutil.rmtree(scratch, ignore_errors=True)

if __name__ == "__main__":
    dirs = sorted(d for d in os.listdir(OUT_ROOT)
                  if os.path.isdir(os.path.join(OUT_ROOT, d)) and not d.startswith('_'))
    targets = [d for d in dirs if not any(f.startswith("7.签字") for f in os.listdir(os.path.join(OUT_ROOT, d)))]
    print(f"[start] v6 待补签字: {len(targets)}", flush=True)
    ok = 0; log = []
    for i, d in enumerate(targets, 1):
        try:
            r = process(d)
        except Exception as e:
            r = f"ERROR {e}"
        if r and r.startswith("OK"): ok += 1
        log.append((d, r))
        if i % 20 == 0: print(f"  ...{i}/{len(targets)} 已补={ok}", flush=True)
    with open(os.path.join(OUT_ROOT, "sign_recover_v6_log.csv"), "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f); w.writerow(["目录", "结果"]); w.writerows(log)
    total = sum(1 for d in dirs if any(f.startswith("7.签字") for f in os.listdir(os.path.join(OUT_ROOT, d))))
    print(f"[done] v6新增={ok} 签字总数→{total}/{len(dirs)}", flush=True)
