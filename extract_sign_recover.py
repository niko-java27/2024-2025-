# -*- coding: utf-8 -*-
"""签字恢复器 v1：对【缺签字】的申请人，扫描其源 PDF 的【下半部手写笔迹连通域】，
把符合条件的签名区域裁出存为 7.签字.png。只新增、不覆盖已有。
策略：
  - 文件名无关（不要求 承诺/意向/合同 锚定），所有源 PDF 都扫。
  - 渲染下半 50% 区域（dpi=100）做二值化（墨迹=灰度<120）。
  - 纯 python 连通域(BFS)找组件；签名判定：面积>=80、宽>=20、高>=8、
    长宽比 1.3~14、且宽<=0.6*区域宽、高<=0.5*区域高（局部化，排除整行页脚文字/大印章/Logo）。
  - 取面积最大的合格组件，按页面坐标裁出 bbox(+10px) 重新渲染 dpi=150 存盘。
  - 排除：下半总墨迹>0.22（整页表格/正文，非签名）、唯一大圆块（印章）。
"""
import os, sys, shutil, subprocess, fitz, csv
from collections import deque

BASE_DIRS = [r'D:\2024.2025\part1', r'D:\2024.2025\part2',
            r'D:\2024.2025\part3', r'D:\2024.2025\part4']
OUT_ROOT = r'D:\2024.2025\extracted_all'
SEVENZA = r'D:\人才库资料\talent_extractor\tools\7z\x64\7za.exe'
CONTAINERS = ("rar", "zip", "7z")
SIG_OUT = "7.签字.png"
DPI_DET = 100

def src_of(name):
    for b in BASE_DIRS:
        p = os.path.join(b, name)
        if os.path.isdir(p):
            return p
    return None

def collect_pdfs(src):
    out = []
    for entry in os.listdir(src):
        ap = os.path.join(src, entry)
        if os.path.isdir(ap):
            for root, _, fs in os.walk(ap):
                for f in fs:
                    if f.lower().endswith('.pdf'):
                        out.append(os.path.join(root, f))
        elif entry.lower().endswith('.pdf'):
            out.append(ap)
    return out

def lower_components(fp):
    """返回 (best_clip_rect, info) 或 (None, reason)。clip 为 fitz.Rect(页面坐标,pt)。"""
    try:
        doc = fitz.open(fp)
    except Exception as e:
        return None, f"open_err:{e}"
    best = None
    for pno, pg in enumerate(doc):
        wpt, hpt = pg.rect.width, pg.rect.height
        # 渲染整页用于检测
        pix = pg.get_pixmap(dpi=DPI_DET)
        if pix.n < 3:
            continue
        W, H = pix.width, pix.height
        y0 = int(H * 0.5)
        samples = pix.samples
        nch = pix.n
        # 灰度 + 二值(墨迹)
        gray = [0] * (W * H)
        for i in range(W * H):
            o = i * nch
            gray[i] = (samples[o] + samples[o + 1] + samples[o + 2]) // 3
        # 下半区域二值
        rows = H - y0
        binar = [gray[i] < 120 for i in range(y0 * W, H * W)]
        total = rows * W
        ink = sum(1 for v in binar if v)
        ink_ratio = ink / total if total else 0
        if ink_ratio < 0.003:
            continue
        if ink_ratio > 0.22:
            continue  # 整页表格/正文，非签名
        # 连通域 BFS (下半区域, 8 连通)
        Wl = W
        visited = [False] * (rows * Wl)
        comps = []
        for idx in range(rows * Wl):
            if binar[idx] and not visited[idx]:
                q = deque([idx]); visited[idx] = True
                minx = maxx = idx % Wl; miny = maxy = idx // Wl
                while q:
                    cur = q.popleft()
                    cx, cy = cur % Wl, cur // Wl
                    if cx < minx: minx = cx
                    if cx > maxx: maxx = cx
                    if cy < miny: miny = cy
                    if cy > maxy: maxy = cy
                    for dx in (-1, 0, 1):
                        for dy in (-1, 0, 1):
                            nx, ny = cx + dx, cy + dy
                            if 0 <= nx < Wl and 0 <= ny < rows:
                                ni = ny * Wl + nx
                                if binar[ni] and not visited[ni]:
                                    visited[ni] = True
                                    q.append(ni)
                cw, ch = maxx - minx + 1, maxy - miny + 1
                comps.append((minx, miny, maxx, maxy, cw, ch))
        qual = []
        for (minx, miny, maxx, maxy, cw, ch) in comps:
            if cw < 20 or ch < 8:
                continue
            aspect = cw / ch
            if not (1.3 <= aspect <= 14):
                continue
            if cw > 0.6 * Wl:
                continue
            if ch > 0.5 * rows:
                continue
            qual.append((minx, miny, maxx, maxy, cw * ch))
        if not qual:
            continue
        qual.sort(key=lambda x: -x[4])
        minx, miny, maxx, maxy, _ = qual[0]
        # 映射回页面坐标(pt)：下半区域起点 y0 -> 页面 y = (y0 + cy)*(72/DPI_DET)
        scale = 72.0 / DPI_DET
        pad = 10
        rx0 = max(0, (minx - pad)) * scale
        ry0 = (y0 + miny - pad) * scale
        rx1 = (maxx + pad) * scale
        ry1 = (y0 + maxy + pad) * scale
        clip = fitz.Rect(rx0, max(0, ry0), min(wpt, rx1), min(hpt, ry1))
        best = (clip, f"p{pno+1}_ink{ink_ratio:.3f}")
        break  # 每 PDF 取第一张有签名的页即可
    doc.close()
    return best if best else (None, "no_sign")

def process(name):
    out_ap = os.path.join(OUT_ROOT, name)
    if not os.path.isdir(out_ap):
        return None
    # 已有签字则跳过
    if any(f.startswith(SIG_OUT[:-4]) for f in os.listdir(out_ap)):
        return "skip_exist"
    src = src_of(name)
    if not src:
        return "no_src"
    pdfs = collect_pdfs(src)
    if not pdfs:
        return "no_pdf"
    for fp in pdfs:
        clip, info = lower_components(fp)
        if clip is not None:
            dest = os.path.join(out_ap, SIG_OUT)
            try:
                doc = fitz.open(fp)
                pno = int(info.split('_')[0][1:]) - 1
                pg = doc[pno]
                pix = pg.get_pixmap(dpi=150, clip=clip)
                pix.save(dest)
                doc.close()
                return f"OK {os.path.basename(fp)} {info}"
            except Exception as e:
                return f"render_err:{e}"
    return "no_sign"

if __name__ == "__main__":
    dirs = sorted(d for d in os.listdir(OUT_ROOT)
                  if os.path.isdir(os.path.join(OUT_ROOT, d))
                  and not any(f.startswith("7.签字") for f in os.listdir(os.path.join(OUT_ROOT, d))))
    print(f"[start] 待补签字目录: {len(dirs)}")
    ok = skip = fail = 0
    log = []
    for i, d in enumerate(dirs, 1):
        r = process(d)
        if r and r.startswith("OK"):
            ok += 1
        elif r in ("skip_exist", "no_src", "no_pdf"):
            skip += 1
        else:
            fail += 1
        log.append((d, r))
        if i % 50 == 0:
            print(f"  ...{i}/{len(dirs)} 已补={ok}")
    with open(os.path.join(OUT_ROOT, "sign_recover_log.csv"), "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f); w.writerow(["目录", "结果"]); w.writerows(log)
    # 统计补后签字总数
    total_sign = sum(1 for d in os.listdir(OUT_ROOT)
                     if os.path.isdir(os.path.join(OUT_ROOT, d))
                     and any(f.startswith("7.签字") for f in os.listdir(os.path.join(OUT_ROOT, d))))
    print(f"[done] 本次新增签字={ok}  跳过={skip}  无果={fail}  签字总数→{total_sign}/888")
