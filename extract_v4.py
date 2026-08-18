# -*- coding: utf-8 -*-
"""v4 恢复器：修复根因 —— 旧 7za 是精简版无 RAR 模块，导致所有 rar 从未被解开。
v4 用完整版 7z.exe（C:/tmp/7zfull2/7z.exe）解压 rar/zip/7z（含嵌套），
再复用 v2 的检测逻辑：签字=PDF整页连通域+独立细长图，证件照=PDF内嵌方图+独立方图。
一次 gather 同时补两槽，只新增不覆盖。"""
import os, fitz, csv, subprocess, tempfile, shutil
from collections import deque

BASE_DIRS = [r'D:\2024.2025\part1', r'D:\2024.2025\part2',
             r'D:\2024.2025\part3', r'D:\2024.2025\part4']
OUT_ROOT = r'D:\2024.2025\extracted_all'
SEVENZ_FULL = r'C:/tmp/7zfull2/7z.exe'   # 完整版(支持RAR5)
SIG_OUT = "7.签字.png"
PHOTO_OUT = "6.纯白底证件照.png"
DPI_DET = 100
ARC_EXTS = ('.rar', '.zip', '.7z')

def src_of(n):
    for b in BASE_DIRS:
        p = os.path.join(b, n)
        if os.path.isdir(p): return p
    return None

def extract_arc(arc, dst):
    """用完整版 7z.exe 解压单个压缩包到 dst。返回 True/False。"""
    try:
        r = subprocess.run([SEVENZ_FULL, 'x', '-y', arc, '-o' + dst],
                           capture_output=True, timeout=120)
        return r.returncode == 0
    except Exception:
        return False

def gather_all(src, scratch):
    """遍历源目录：普通文件直接收集；压缩包解压到 scratch 后递归收集（含嵌套压缩包）。
    返回 [(完整路径, 文件名)]。"""
    res = []
    stack = [(src, 0)]
    depth_limit = 6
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
                    if low.endswith(ARC_EXTS) and depth < depth_limit:
                        # 解压到 scratch 下唯一目录，再遍历
                        if ap not in seen:
                            seen.add(ap)
                            sub = os.path.join(scratch, f'arc_{len(seen)}')
                            try:
                                os.makedirs(sub, exist_ok=True)
                            except Exception:
                                continue
                            if extract_arc(ap, sub):
                                stack.append((sub, depth + 1))
                    elif low.endswith(('.pdf', '.png', '.jpg', '.jpeg', '.jfif', '.bmp', '.gif', '.webp', '.docx', '.doc')):
                        res.append((ap, e))
            except Exception:
                continue
    return res

def page_sign_clip(fp):
    """PDF 整页扫描：找手写签名连通域，返回 (clip, pno)。"""
    try:
        doc = fitz.open(fp)
    except Exception:
        return None
    for pno, pg in enumerate(doc):
        try:
            wpt, hpt = pg.rect.width, pg.rect.height
            pix = pg.get_pixmap(dpi=DPI_DET)
            if pix.n < 3: continue
            W, H = pix.width, pix.height
            s = pix.samples; nch = pix.n
            gray = [(s[i*nch] + s[i*nch+1] + s[i*nch+2])//3 for i in range(W*H)]
            binar = [g < 120 for g in gray]
            ink = sum(binar); ratio = ink/(W*H)
            if ratio < 0.003 or ratio > 0.25: continue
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
                    comps.append((minx, miny, maxx, maxy, cw, ch))
            qual = []
            for (minx, miny, maxx, maxy, cw, ch) in comps:
                if cw < 20 or ch < 8: continue
                aspect = cw/ch
                if not (1.3 <= aspect <= 14): continue
                if cw > 0.6*W or ch > 0.55*H: continue
                qual.append((minx, miny, maxx, maxy, cw*ch))
            if qual:
                qual.sort(key=lambda x: -x[4])
                minx, miny, maxx, maxy, _ = qual[0]
                scale = 72.0/DPI_DET; pad = 10
                clip = fitz.Rect(max(0, (minx-pad))*scale, max(0, (miny-pad))*scale,
                                 min(wpt, (maxx+pad)*scale), min(hpt, (maxy+pad))*scale)
                doc.close()
                return clip, pno
        except Exception:
            continue
    try:
        doc.close()
    except Exception:
        pass
    return None

def indep_dims(fp):
    try:
        doc = fitz.open(fp)
        if doc[0].get_pixmap().n >= 3:
            pix = doc[0].get_pixmap(dpi=20)
            doc.close()
            return pix.width, pix.height
        doc.close()
    except Exception:
        return None
    return None

def process(name):
    out_ap = os.path.join(OUT_ROOT, name)
    if not os.path.isdir(out_ap): return None
    have_sign = any(f.startswith("7.签字") for f in os.listdir(out_ap))
    have_photo = any(f.startswith("6.纯白底证件照") for f in os.listdir(out_ap))
    if have_sign and have_photo: return "skip_exist"
    src = src_of(name)
    if not src: return "no_src"
    scratch = tempfile.mkdtemp(prefix='v4_')
    try:
        files = gather_all(src, scratch)
        result = []
        if not have_sign:
            dest = os.path.join(out_ap, SIG_OUT)
            for fp, fn in files:
                low = fp.lower()
                if low.endswith('.pdf'):
                    r = page_sign_clip(fp)
                    if r:
                        clip, pno = r
                        try:
                            doc = fitz.open(fp)
                            pix = doc[pno].get_pixmap(dpi=150, clip=clip)
                            pix.save(dest)
                            doc.close()
                            result.append(f"sign=OK_pdf {fn} p{pno+1}")
                            have_sign = True
                            break
                        except Exception:
                            continue
            if not have_sign:
                for fp, fn in files:
                    if fp.lower().endswith(('.png', '.jpg', '.jpeg', '.jfif', '.bmp', '.gif', '.webp')):
                        dm = indep_dims(fp)
                        if dm:
                            a = max(dm)/min(dm)
                            if 1.5 <= a <= 8 and 100 <= max(dm) <= 900:
                                try:
                                    doc = fitz.open(fp)
                                    pix = doc[0].get_pixmap(dpi=150)
                                    pix.save(dest)
                                    doc.close()
                                    result.append(f"sign=OK_indep {fn}")
                                    have_sign = True
                                    break
                                except Exception:
                                    continue
            if not have_sign:
                result.append("sign=-")
        if not have_photo:
            dest = os.path.join(out_ap, PHOTO_OUT)
            for fp, fn in files:
                low = fp.lower()
                if low.endswith('.pdf'):
                    try:
                        doc = fitz.open(fp)
                        for pgno, pg in enumerate(doc):
                            for img in pg.get_image_info():
                                w, h = img["width"], img["height"]
                                if 0.6 <= w/h <= 1.7 and 60 <= max(w, h) <= 400:
                                    bbox = img["bbox"]
                                    pix = pg.get_pixmap(dpi=150, clip=bbox)
                                    pix.save(dest)
                                    doc.close()
                                    result.append(f"photo=OK_embed {fn} p{pgno+1}")
                                    have_photo = True
                                    break
                            if have_photo: break
                        if not have_photo:
                            doc.close()
                    except Exception:
                        continue
            if not have_photo:
                for fp, fn in files:
                    if fp.lower().endswith(('.png', '.jpg', '.jpeg', '.jfif', '.bmp', '.gif', '.webp')):
                        dm = indep_dims(fp)
                        if dm:
                            w, h = dm
                            if 0.6 <= w/h <= 1.7 and 60 <= max(w, h) <= 600:
                                try:
                                    doc = fitz.open(fp)
                                    pix = doc[0].get_pixmap(dpi=150)
                                    pix.save(dest)
                                    doc.close()
                                    result.append(f"photo=OK_indep {fn}")
                                    have_photo = True
                                    break
                                except Exception:
                                    continue
            if not have_photo:
                result.append("photo=-")
        return " | ".join(result)
    finally:
        shutil.rmtree(scratch, ignore_errors=True)

if __name__ == "__main__":
    import time
    t0 = time.time()
    dirs = sorted(d for d in os.listdir(OUT_ROOT)
                  if os.path.isdir(os.path.join(OUT_ROOT, d)))
    targets = [d for d in dirs
               if not (any(f.startswith("7.签字") for f in os.listdir(os.path.join(OUT_ROOT, d)))
                       and any(f.startswith("6.纯白底证件照") for f in os.listdir(os.path.join(OUT_ROOT, d))))]
    print(f"[start] v4 待处理(缺签字或证件照): {len(targets)}", flush=True)
    ok_sign = ok_photo = 0
    log = []
    for i, d in enumerate(targets, 1):
        try:
            r = process(d)
        except Exception as e:
            r = f"ERROR {e}"
        if "sign=OK" in r: ok_sign += 1
        if "photo=OK" in r: ok_photo += 1
        log.append((d, r))
        if i % 25 == 0:
            print(f"  ...{i}/{len(targets)} 签字+{ok_sign} 证件照+{ok_photo} 用时{int(time.time()-t0)}s", flush=True)
    with open(os.path.join(OUT_ROOT, "v4_log.csv"), "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f); w.writerow(["目录", "结果"]); w.writerows(log)
    n_sign = sum(1 for d in dirs if any(f.startswith("7.签字") for f in os.listdir(os.path.join(OUT_ROOT, d))))
    n_photo = sum(1 for d in dirs if any(f.startswith("6.纯白底证件照") for f in os.listdir(os.path.join(OUT_ROOT, d))))
    print(f"[done] v4新增签字={ok_sign} 证件照={ok_photo} | 总数: 签字={n_sign}/888 证件照={n_photo}/888 | 用时{int(time.time()-t0)}s", flush=True)
