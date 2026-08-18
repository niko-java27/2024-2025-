# -*- coding: utf-8 -*-
"""v7 全量扫描器（用户要求：每个文件都必须查看，不能遗漏）：
核心变化：不再用文件名关键词过滤（is_apply_file 丢弃了太多）。
策略：
  A. gather：递归解压所有 rar/zip/7z（含嵌套），收集所有 pdf/docx/xlsx/图片
  B. 证件照：对【每个 PDF】的内嵌方图 + 【每个 docx】word/media 内嵌图 + 【每个 xlsx】media 内嵌图 + 独立方图，做人像特征判定
  C. 签字：对【每个 PDF】的所有页（不只是最后2页）做手写连通域检测，保持防误报（红章/多组件印刷字/装饰排除）
  D. scratch 放 D 盘（C 盘只有 6.8GB），每目录处理完删除
只新增、不覆盖。"""
import os, sys, fitz, csv, zipfile, io, subprocess, shutil, tempfile
from collections import deque

BASE_DIRS = [r'D:\2024.2025\part1', r'D:\2024.2025\part2',
             r'D:\2024.2025\part3', r'D:\2024.2025\part4']
OUT_ROOT = r'D:\2024.2025\extracted_all'
SEVENZ_FULL = r'C:/tmp/7zfull2/7z.exe'
SCRATCH_ROOT = r'D:\2024.2025\_scratch_v7'
PHOTO_OUT = "6.证件照.png"
SIG_OUT = "7.签字.png"
ARC_EXTS = ('.rar', '.zip', '.7z')
IMG_EXT = ('.png', '.jpg', '.jpeg', '.jfif', '.bmp', '.gif', '.webp')

def src_of(n):
    for b in BASE_DIRS:
        p = os.path.join(b, n)
        if os.path.isdir(p): return p
    return None

def extract_arc(arc, dst):
    try:
        r = subprocess.run([SEVENZ_FULL, 'x', '-y', arc, '-o' + dst],
                           capture_output=True, timeout=300)
        return r.returncode == 0
    except Exception:
        return False

def gather(src, scratch):
    """递归收集所有文件 + 解压所有嵌套压缩包。返回 [(path, fname)]。"""
    res = []
    stack = [(src, 0)]
    seen = set()
    while stack:
        cur, depth = stack.pop()
        try:
            entries = os.listdir(cur)
        except Exception:
            continue
        for e in entries:
            ap = os.path.join(cur, e)
            try:
                if os.path.isdir(ap):
                    stack.append((ap, depth))
                else:
                    low = e.lower()
                    if low.endswith(ARC_EXTS) and depth < 8:
                        if ap not in seen:
                            seen.add(ap)
                            sub = os.path.join(scratch, f'arc_{len(seen)}')
                            try:
                                os.makedirs(sub, exist_ok=True)
                            except Exception:
                                continue
                            if extract_arc(ap, sub):
                                stack.append((sub, depth + 1))
                    elif low.endswith(('.pdf', '.docx', '.xlsx') + IMG_EXT):
                        res.append((ap, e))
            except Exception:
                continue
    return res

# ---------- 证件照检测 ----------
def read_docx_images(fp):
    """从 docx 提取 word/media 图片。返回 [(bytes, name)]"""
    out = []
    try:
        z = zipfile.ZipFile(fp)
        for n in z.namelist():
            if n.lower().startswith('word/media/') and n.lower().endswith(('.png', '.jpg', '.jpeg')):
                out.append((z.read(n), os.path.basename(n)))
        z.close()
    except Exception:
        pass
    return out

def read_xlsx_images(fp):
    out = []
    try:
        z = zipfile.ZipFile(fp)
        for n in z.namelist():
            if '/media/' in n and n.lower().endswith(('.png', '.jpg', '.jpeg')):
                out.append((z.read(n), os.path.basename(n)))
        z.close()
    except Exception:
        pass
    return out

def img_from_bytes(b):
    for ft in ('png', 'jpeg'):
        try:
            doc = fitz.open(stream=b, filetype=ft)
            pix = doc[0].get_pixmap(dpi=100)
            doc.close()
            return pix
        except Exception:
            continue
    return None

def pix_metrics(pix):
    W, H = pix.width, pix.height
    if W < 30 or H < 30: return None
    s = pix.samples; nch = pix.n
    red_n = 0; skin_n = 0; n = 0
    for y in range(0, H, 2):
        for x in range(0, W, 2):
            o = (y*W + x)*nch
            r_, g_, b_ = s[o], s[o+1], s[o+2]
            n += 1
            if r_ > 140 and g_ < 90 and b_ < 90: red_n += 1
            if r_ > 70 and g_ > 35 and b_ > 15 and r_ > g_ and r_ > b_ and (r_-g_) > 8 and (r_-b_) > 10 and r_ < 250:
                skin_n += 1
    red_ratio = red_n / n; skin_ratio = skin_n / n
    cx0, cy0 = int(W*0.3), int(H*0.3)
    cx1, cy1 = int(W*0.7), int(H*0.7)
    c_n = 0; c_skin = 0; c_red = 0; c_content = 0
    for y in range(cy0, cy1, 2):
        for x in range(cx0, cx1, 2):
            o = (y*W + x)*nch
            r_, g_, b_ = s[o], s[o+1], s[o+2]
            c_n += 1
            if r_ > 70 and g_ > 35 and b_ > 15 and r_ > g_ and r_ > b_ and (r_-g_) > 8 and (r_-b_) > 10 and r_ < 250:
                c_skin += 1
            if r_ > 140 and g_ < 90 and b_ < 90: c_red += 1
            if not (r_ > 230 and g_ > 230 and b_ > 230): c_content += 1
    return dict(w=W, h=H, red=red_ratio, skin=skin_ratio,
                c_skin=c_skin/c_n if c_n else 0, c_red=c_red/c_n if c_n else 0,
                c_content=c_content/c_n if c_n else 0)

def is_id_photo(m, strict=False):
    if m is None: return False
    if m['w'] < 60 or m['h'] < 60: return False
    if m['red'] >= 0.70: return False
    if m['c_red'] >= 0.85: return False
    if not (0.05 <= m['c_content'] <= 1.0): return False
    if m['c_skin'] < 0.015: return False
    return True

def find_photo_in_pdf(fp):
    """扫 PDF 所有页的内嵌方图，返回 (pixmap, 来源描述) 或 None。"""
    try:
        doc = fitz.open(fp)
    except Exception:
        return None
    for pno, pg in enumerate(doc):
        try:
            for img in pg.get_image_info():
                w, h = img["width"], img["height"]
                if not (0.6 <= w/h <= 1.7 and 60 <= max(w, h) <= 500): continue
                bbox = img["bbox"]
                pix = pg.get_pixmap(dpi=100, clip=bbox)
                m = pix_metrics(pix)
                if m and is_id_photo(m):
                    doc.close()
                    return pix, f"p{pno+1} {w}x{h}"
        except Exception:
            continue
    doc.close()
    return None

# ---------- 签字检测 ----------
def find_sign_in_page(pg):
    wpt, hpt = pg.rect.width, pg.rect.height
    pix = pg.get_pixmap(dpi=110)
    if pix.n < 3: return None
    W, H = pix.width, pix.height
    s = pix.samples; nch = pix.n
    gray = [(s[i*nch] + s[i*nch+1] + s[i*nch+2])//3 for i in range(W*H)]
    binar = [g < 120 for g in gray]
    ink = sum(binar); ratio = ink/(W*H)
    if ratio < 0.002 or ratio > 0.45: return None
    red_n = 0
    for i in range(W*H):
        if binar[i]:
            o = i*nch
            r_, g_, b_ = s[o], s[o+1], s[o+2]
            if r_ > 120 and r_ > g_+40 and r_ > b_+40: red_n += 1
    red_ratio = red_n / ink if ink else 0
    if red_ratio > 0.4: return None
    y0 = int(H * 0.15); y1 = int(H * 0.97)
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
    if len(comps) > 25: return None  # 印刷字/表格/装饰
    qual = []
    for (minx, miny, maxx, maxy, cw, ch) in comps:
        if cw < 25 or ch < 8: continue
        aspect = cw / ch
        if not (1.3 <= aspect <= 14): continue
        if cw > 0.7*W or ch > 0.5*(y1-y0): continue
        qual.append((minx, miny, maxx, maxy, cw*ch))
    if not qual: return None
    qual.sort(key=lambda x: -x[4])
    if qual[0][4] < 100: return None
    minx, miny, maxx, maxy, _ = qual[0]
    scale = 72.0/110; pad = 10
    clip = fitz.Rect(max(0, (minx-pad))*scale, max(0, (miny-pad))*scale,
                     min(wpt, (maxx+pad)*scale), min(hpt, (maxy+pad))*scale)
    return clip, dict(ratio=ratio, red=red_ratio, ncomp=len(comps))

def find_sign_in_pdf(fp):
    """扫 PDF 所有页。返回 (clip, pno, info) 或 None。"""
    try:
        doc = fitz.open(fp)
    except Exception:
        return None
    # 先扫最后一页，再往前
    for pno in range(len(doc)-1, -1, -1):
        try:
            r = find_sign_in_page(doc[pno])
            if r:
                clip, info = r
                doc.close()
                return clip, pno, info
        except Exception:
            continue
    doc.close()
    return None

# ---------- 主流程 ----------
def process(name):
    out_ap = os.path.join(OUT_ROOT, name)
    if not os.path.isdir(out_ap): return None
    have_sign = any(f.startswith("7.签字") for f in os.listdir(out_ap))
    have_photo = any(f.startswith("6.证件照") for f in os.listdir(out_ap))
    if have_sign and have_photo: return "skip_exist"
    src = src_of(name)
    if not src: return "no_src"
    os.makedirs(SCRATCH_ROOT, exist_ok=True)
    scratch = tempfile.mkdtemp(prefix='v7_', dir=SCRATCH_ROOT)
    result = []
    try:
        files = gather(src, scratch)
        # ---- 证件照：全量扫描所有来源 ----
        if not have_photo:
            dest = os.path.join(out_ap, PHOTO_OUT)
            found = False
            # 1) 所有 PDF 内嵌方图
            for fp, fn in files:
                if not fp.lower().endswith('.pdf'): continue
                r = find_photo_in_pdf(fp)
                if r:
                    pix, info = r
                    try:
                        pix.save(dest)
                        result.append(f"photo=OK_pdf {fn} {info}")
                        found = True
                        break
                    except Exception:
                        continue
            if not found:
                # 2) docx 内嵌图
                for fp, fn in files:
                    if not fp.lower().endswith('.docx'): continue
                    for b, nm in read_docx_images(fp):
                        pix = img_from_bytes(b)
                        if pix is None: continue
                        m = pix_metrics(pix)
                        if m and is_id_photo(m):
                            try:
                                pix.save(dest)
                                result.append(f"photo=OK_docx {fn} {nm}")
                                found = True
                                break
                            except Exception:
                                continue
                    if found: break
            if not found:
                # 3) xlsx 内嵌图
                for fp, fn in files:
                    if not fp.lower().endswith('.xlsx'): continue
                    for b, nm in read_xlsx_images(fp):
                        pix = img_from_bytes(b)
                        if pix is None: continue
                        m = pix_metrics(pix)
                        if m and is_id_photo(m):
                            try:
                                pix.save(dest)
                                result.append(f"photo=OK_xlsx {fn} {nm}")
                                found = True
                                break
                            except Exception:
                                continue
                    if found: break
            if not found:
                # 4) 独立方图
                for fp, fn in files:
                    if not fp.lower().endswith(IMG_EXT): continue
                    try:
                        doc = fitz.open(fp)
                        pix = doc[0].get_pixmap(dpi=100)
                        doc.close()
                        m = pix_metrics(pix)
                        if m and is_id_photo(m):
                            pix.save(dest)
                            result.append(f"photo=OK_indep {fn}")
                            found = True
                            break
                    except Exception:
                        continue
            if not found:
                result.append("photo=-")
        # ---- 签字：全量扫描所有 PDF ----
        if not have_sign:
            dest = os.path.join(out_ap, SIG_OUT)
            found = False
            for fp, fn in files:
                if not fp.lower().endswith('.pdf'): continue
                r = find_sign_in_pdf(fp)
                if r:
                    clip, pno, info = r
                    try:
                        doc = fitz.open(fp)
                        pix = doc[pno].get_pixmap(dpi=150, clip=clip)
                        pix.save(dest)
                        doc.close()
                        result.append(f"sign=OK {fn} p{pno+1} ncomp={info['ncomp']}")
                        found = True
                        break
                    except Exception:
                        continue
            if not found:
                result.append("sign=-")
        return " | ".join(result) if result else None
    finally:
        shutil.rmtree(scratch, ignore_errors=True)

if __name__ == "__main__":
    import time
    t0 = time.time()
    dirs = sorted(d for d in os.listdir(OUT_ROOT)
                  if os.path.isdir(os.path.join(OUT_ROOT, d)) and not d.startswith('_'))
    targets = [d for d in dirs
               if not (any(f.startswith("7.签字") for f in os.listdir(os.path.join(OUT_ROOT, d)))
                       and any(f.startswith("6.证件照") for f in os.listdir(os.path.join(OUT_ROOT, d))))]
    print(f"[start] v7 全量扫描待处理: {len(targets)}", flush=True)
    ok_s = ok_p = 0; log = []
    for i, d in enumerate(targets, 1):
        try:
            r = process(d)
        except Exception as e:
            r = f"ERROR {e}"
        if r and "sign=OK" in r: ok_s += 1
        if r and "photo=OK" in r: ok_p += 1
        log.append((d, r))
        if i % 20 == 0:
            print(f"  ...{i}/{len(targets)} 签字+{ok_s} 证件照+{ok_p} {int(time.time()-t0)}s", flush=True)
    with open(os.path.join(OUT_ROOT, "v7_log.csv"), "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f); w.writerow(["目录", "结果"]); w.writerows(log)
    n_s = sum(1 for d in dirs if any(f.startswith("7.签字") for f in os.listdir(os.path.join(OUT_ROOT, d))))
    n_p = sum(1 for d in dirs if any(f.startswith("6.证件照") for f in os.listdir(os.path.join(OUT_ROOT, d))))
    print(f"[done] v7新增 签字={ok_s} 证件照={ok_p} | 总数 签字={n_s}/888 证件照={n_p}/888 | {int(time.time()-t0)}s", flush=True)
