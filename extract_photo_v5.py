# -*- coding: utf-8 -*-
"""v5 证件照恢复器（针对用户反馈重写）：
核心问题：用户反馈"提取的不一定是白底证件照，有些是错的"——之前 v2/v4 从任意 PDF 内嵌方图捞，
会捞到公章/二维码/表格截图。
v5 策略（修正版）：
  A. 来源严格：仅从【申报书类文件】(PDF/xlsx, 文件名含 申报/申请/Form/Application/简历/CV/承诺/签约/合同) 提取。
     不再从任意 PDF 内嵌方图里捞（避免公章/二维码/表格）。
  B. 取消"白底"硬性要求——申报书里的照片可能是白底/蓝底/红底/灰底/半身/大头，都算证件照。
  C. 质量判定改为【人像特征】：
     - 尺寸合理 (60-500px)
     - 中央区域有【肤色像素】(暖色 r>g>b, 占比>=1.5%) → 真有人像
     - 中央内容占比 0.05~0.98（非纯色块）
     - 整体红色占比 < 0.7（排除大块红章；但允许红底证件照）
  D. 只新增不覆盖。"""
import os, fitz, csv, zipfile, io
from collections import deque

BASE_DIRS = [r'D:\2024.2025\part1', r'D:\2024.2025\part2',
             r'D:\2024.2025\part3', r'D:\2024.2025\part4']
OUT_ROOT = r'D:\2024.2025\extracted_all'
SEVENZ_FULL = r'C:/tmp/7zfull2/7z.exe'
PHOTO_OUT = "6.证件照.png"
ARC_EXTS = ('.rar', '.zip', '.7z')
APPLY_KW = ('申报', '申请', '申请表', '承诺', '签约', '合同', 'form', 'application',
            '简历', '简历表', 'cv', '人才', 'talent', '聘用', '意向')
# 非申报书类关键词（不查这些）
# 但 xlsx 中含 image1.png 通常是个人照片 → xlsx 都查
IMG_EXT = ('.png', '.jpg', '.jpeg', '.jfif', '.bmp', '.gif', '.webp')

def src_of(n):
    for b in BASE_DIRS:
        p = os.path.join(b, n)
        if os.path.isdir(p): return p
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

def gather_all(src, scratch):
    """收集 pdf/png/jpg/docx/xlsx + 解压压缩包递归。返回 [(path, fname)]，带来源标记。"""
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
                        if ap not in seen:
                            seen.add(ap)
                            sub = os.path.join(scratch, f'arc_{len(seen)}')
                            try:
                                os.makedirs(sub, exist_ok=True)
                            except Exception:
                                continue
                            if extract_arc(ap, sub):
                                stack.append((sub, depth + 1))
                    elif low.endswith(('.pdf',) + IMG_EXT + ('.docx', '.xlsx')):
                        res.append((ap, e))
            except Exception:
                continue
    return res

def is_apply_file(fname):
    n = fname.lower()
    return any(k in n for k in APPLY_KW)

def read_xlsx_images(fp):
    """返回 [(png_bytes, name)] 从 xlsx 提取 media 图片。"""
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
    """把 bytes 转 pixmap（用 fitz 打开）。"""
    try:
        doc = fitz.open(stream=b, filetype='png')
        pix = doc[0].get_pixmap(dpi=100)
        doc.close()
        return pix
    except Exception:
        try:
            doc = fitz.open(stream=b, filetype='jpeg')
            pix = doc[0].get_pixmap(dpi=100)
            doc.close()
            return pix
        except Exception:
            return None

def pix_metrics(pix):
    """对 pixmap 计算：尺寸、整体红/蓝/白占比、中央内容度、中央肤色像素占比、整图肤色占比。"""
    W, H = pix.width, pix.height
    if W < 30 or H < 30: return None
    s = pix.samples; nch = pix.n
    def px(i):
        return s[i*nch], s[i*nch+1], s[i*nch+2]
    red_n = 0; white_n = 0; blue_n = 0; skin_n = 0
    n = 0
    for y in range(0, H, 2):
        for x in range(0, W, 2):
            r_, g_, b_ = px(y*W + x)
            n += 1
            if r_ > 140 and g_ < 90 and b_ < 90: red_n += 1
            if r_ > 225 and g_ > 225 and b_ > 225: white_n += 1
            if b_ > 150 and b_ > r_+40: blue_n += 1
            # 肤色宽松判定（覆盖黄种/白种/暗肤色）
            if r_ > 70 and g_ > 35 and b_ > 15 and r_ > g_ and r_ > b_ and (r_ - g_) > 8 and (r_ - b_) > 10 and r_ < 250:
                skin_n += 1
    red_ratio = red_n / n
    white_ratio = white_n / n
    blue_ratio = blue_n / n
    skin_ratio = skin_n / n
    # 中央 40% 区域
    cx0, cy0 = int(W*0.3), int(H*0.3)
    cx1, cy1 = int(W*0.7), int(H*0.7)
    c_n = 0; c_skin = 0; c_red = 0; c_content = 0
    for y in range(cy0, cy1, 2):
        for x in range(cx0, cx1, 2):
            r_, g_, b_ = px(y*W + x)
            c_n += 1
            if r_ > 70 and g_ > 35 and b_ > 15 and r_ > g_ and r_ > b_ and (r_ - g_) > 8 and (r_ - b_) > 10 and r_ < 250:
                c_skin += 1
            if r_ > 140 and g_ < 90 and b_ < 90: c_red += 1
            if not (r_ > 230 and g_ > 230 and b_ > 230): c_content += 1
    c_skin_ratio = c_skin / c_n if c_n else 0
    c_red_ratio = c_red / c_n if c_n else 0
    c_content_ratio = c_content / c_n if c_n else 0
    return dict(w=W, h=H,
                red=round(red_ratio, 3), white=round(white_ratio, 3), blue=round(blue_ratio, 3),
                skin=round(skin_ratio, 3),
                c_skin=round(c_skin_ratio, 3), c_red=round(c_red_ratio, 3),
                c_content=round(c_content_ratio, 3))

def is_id_photo(metrics, strict_source=False):
    """人像特征判定（白底/蓝底/红底/灰底都通过）：
    - 尺寸 >= 60px (from caller, in pix_metrics)
    - 整图红占比 < 0.70（排除大块红章但允许红底）
    - 中央红占比 < 0.85（红章中央也是红的）
    - 中央内容度 0.05~1.0（非纯白；strict_source 时允许 1.0 即灰底满人像）
    - strict_source=False 时要求中央肤色 >= 1.5%（有人像）
    """
    if metrics is None: return False
    if metrics['w'] < 60 or metrics['h'] < 60: return False
    if metrics['red'] >= 0.70: return False
    if metrics['c_red'] >= 0.85: return False
    # c_content 上限放宽到 1.0：灰底/暗底人像中央可能 100% 非白（肤色判定已排除纯色块）
    if not (0.05 <= metrics['c_content'] <= 1.0): return False
    if metrics['c_skin'] < 0.015: return False
    return True

def save_pix(pix, dest):
    pix.save(dest)

def process(name):
    out_ap = os.path.join(OUT_ROOT, name)
    if not os.path.isdir(out_ap): return None
    if any(f.startswith("6.证件照") for f in os.listdir(out_ap)):
        return "skip_exist"
    src = src_of(name)
    if not src: return "no_src"
    scratch = os.path.join(os.environ.get('TEMP', r'C:/tmp'), f'v5_{abs(hash(name))%100000}')
    os.makedirs(scratch, exist_ok=True)
    try:
        files = gather_all(src, scratch)
        dest = os.path.join(out_ap, PHOTO_OUT)
        cands = []  # (metrics, kind, fp, fn, extra)
        # A. xlsx 内嵌图（申请类 xlsx 几乎都贴照片）
        for fp, fn in files:
            if not fp.lower().endswith('.xlsx'): continue
            for b, nm in read_xlsx_images(fp):
                pix = img_from_bytes(b)
                if pix is None: continue
                m = pix_metrics(pix)
                if m is None: continue
                cands.append((m, 'xlsx', fp, fn, b))
        # B. 申报书 PDF 内嵌方图
        for fp, fn in files:
            if not fp.lower().endswith('.pdf'): continue
            if not is_apply_file(fn): continue
            try:
                doc = fitz.open(fp)
                for pgno, pg in enumerate(doc):
                    for img in pg.get_image_info():
                        w, h = img["width"], img["height"]
                        if 0.6 <= w/h <= 1.7 and 60 <= max(w, h) <= 500:
                            bbox = img["bbox"]
                            pix = pg.get_pixmap(dpi=100, clip=bbox)
                            m = pix_metrics(pix)
                            cands.append((m, 'pdf_apply', fp, fn, (pgno, bbox)))
                doc.close()
            except Exception:
                continue
        # C. 优先顺序：按候选人像特征分数排（同来源内）
        # 来源: xlsx(0) > pdf_apply(1)
        for c in cands:
            c[0] and cands.__setitem__(cands.index(c), c)  # noop
        def key(c):
            m, kind, fp, fn, _ = c
            if m is None: return (99, 0)
            # 来源优先级
            src_pri = 0 if kind == 'xlsx' else 1
            # 质量分：中央肤色 + 内容度
            score = m['c_skin']*10 + m['c_content'] - m['c_red']
            return (src_pri, -score)
        cands.sort(key=key)
        for m, kind, fp, fn, extra in cands:
            if m is None: continue
            if not is_id_photo(m, strict_source=(kind=='xlsx')): continue
            try:
                if kind == 'xlsx':
                    # 用 bytes 重渲 150dpi
                    doc = fitz.open(stream=extra, filetype='png')
                    pix = doc[0].get_pixmap(dpi=150)
                    doc.close()
                else:  # pdf_apply
                    pgno, bbox = extra
                    doc = fitz.open(fp)
                    pix = doc[pgno].get_pixmap(dpi=150, clip=bbox)
                    doc.close()
                save_pix(pix, dest)
                return f"OK {kind} {fn} (c_skin={m['c_skin']}, c_content={m['c_content']}, red={m['red']})"
            except Exception:
                continue
        return "no_photo"
    finally:
        import shutil
        shutil.rmtree(scratch, ignore_errors=True)

if __name__ == "__main__":
    dirs = sorted(d for d in os.listdir(OUT_ROOT)
                  if os.path.isdir(os.path.join(OUT_ROOT, d))
                  and not any(f.startswith("6.证件照") for f in os.listdir(os.path.join(OUT_ROOT, d))))
    print(f"[start] v5 待补证件照: {len(dirs)}", flush=True)
    ok = 0; log = []
    for i, d in enumerate(dirs, 1):
        try:
            r = process(d)
        except Exception as e:
            r = f"ERROR {e}"
        if r and r.startswith("OK"): ok += 1
        log.append((d, r))
        if i % 20 == 0: print(f"  ...{i}/{len(dirs)} 已补={ok}", flush=True)
    with open(os.path.join(OUT_ROOT, "photo_recover_v5_log.csv"), "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f); w.writerow(["目录", "结果"]); w.writerows(log)
    total = sum(1 for d in os.listdir(OUT_ROOT) if os.path.isdir(os.path.join(OUT_ROOT, d))
                and any(f.startswith("6.证件照") for f in os.listdir(os.path.join(OUT_ROOT, d))))
    print(f"[done] v5新增={ok} 证件照总数→{total}", flush=True)
