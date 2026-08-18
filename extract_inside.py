# -*- coding: utf-8 -*-
"""增强提取：从申请人源目录的 Word/PDF(含压缩包)内部识别并提取【证件照】和【签字】图片。
规则（启发式 v1）：
  证件照候选: PDF 页面上部(y_top<0.35*page_h)、宽高比 0.65~1.5、宽 60~280、高 80~320 的嵌入图
  签字候选:   PDF 文件名含"承诺/意向/合同/聘用/申报"，页面下部(y_top>0.45*page_h)、
              宽 50~350、高 20~150 的嵌入图（细长蓝/黑手写，排除红印章）
  docx: word/media 内的图片按方形+大→证件照；细长+小→签字
  提取方式: 渲染 bbox 区域为 PNG(避免图层问题，干净)
  只为缺失 6/7 槽位的申请人补齐；已有则跳过(断点续跑)
"""
import os, sys, re, subprocess, zipfile, tempfile, shutil
import fitz
try:
    import cv2
    import numpy as np
    HAS_CV = True
except Exception:
    HAS_CV = False

BASE_DIRS = [r"D:\2024.2025\2024\part1", r"D:\2024.2025\2024\part2", r"D:\2024.2025\2024\part3", r"D:\2024.2025\2024\part4"]
SCR = r"D:\2024.2025\_trialscratch\inside"
SEVENZA = r"D:\人才库资料\talent_extractor\tools\7z\x64\7za.exe"
OUT_ROOT = r"D:\2024.2025\extracted_all"
MISS_REPORT = os.path.join(OUT_ROOT, "missing_report.csv")

SIGN_KEYWORDS = ("承诺", "意向", "合同", "聘用", "申报", "签约", "声明")
PHOTO_KEYWORDS = ("申报", "承诺", "申请")  # 优先
SIGN_TEXT_KW = ["签字", "签名", "Signed", "Signature", "申请人签字", "申报人签字",
                "承诺人签字", "法定代表人签字", "授权人签字", "Applicant signature"]

def is_handwriting_region(img_bgr, min_contours=6, min_ink=0.008, max_ink=0.45):
    """OpenCV 判断小图区域是否含手写笔迹(非印刷文字/空白/表格线)."""
    if not HAS_CV or img_bgr is None:
        return False
    h, w = img_bgr.shape[:2]
    if w < 25 or h < 12: return False
    gray = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2GRAY)
    _, bw = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
    # 开运算去细线
    kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (2, 2))
    bw2 = cv2.morphologyEx(bw, cv2.MORPH_OPEN, kernel)
    contours, _ = cv2.findContours(bw2, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    good = []
    for c in contours:
        x, y, ww, hh = cv2.boundingRect(c)
        area = cv2.contourArea(c)
        if ww < 3 or hh < 3 or area < 4: continue
        if ww > w * 0.95 and hh < 4: continue
        if hh > h * 0.95 and ww < 4: continue
        good.append(c)
    ink = cv2.countNonZero(bw2) / (w * h + 1)
    return len(good) >= min_contours and min_ink <= ink <= max_ink

def pixmap_to_bgr(pm):
    """fitz Pixmap -> OpenCV BGR ndarray"""
    if not HAS_CV: return None
    arr = np.frombuffer(pm.tobytes("png"), np.uint8)
    return cv2.imdecode(arr, cv2.IMREAD_COLOR)

def find_sign_text_based(fp, fname):
    """
    针对可点击文字层 PDF:
    1. 在页面下部找"签字/签名"等简短标签;
    2. 裁标签右侧/下方区域;
    3. 该区域不能含可选中文字(否则是印刷文字而非手写签名);
    4. OpenCV 验证有手写笔迹.
    返回 [(pno, bbox, score)]
    """
    cands = []
    if not HAS_CV: return cands
    try:
        doc = fitz.open(fp)
        for pno in range(doc.page_count):
            page = doc[pno]
            pw, ph = page.rect.width, page.rect.height
            blocks = page.get_text("blocks")
            for b in blocks:
                x0, y0, x1, y1, txt, _, _ = b
                txt_u = txt.strip()
                hit = ""
                for k in SIGN_TEXT_KW:
                    if k in txt_u: hit = k; break
                if not hit: continue
                # 签名标签通常很短, 且位于页面中下部
                if len(txt_u) > 22: continue
                if y1 < ph * 0.40: continue
                # 候选区域: 标签右侧(最常见)或下方
                regions = []
                # 右侧
                regions.append((x1 + 2, max(0, y0 - 3), min(pw, x1 + max(160, (pw - x1) * 0.5)), min(ph, y1 + 10)))
                # 下方(居中)
                if y1 < ph * 0.88:
                    regions.append((x0, y1 + 2, min(pw, x0 + 220), min(ph, y1 + 55)))
                for r in regions:
                    if r[2] - r[0] < 25 or r[3] - r[1] < 10: continue
                    clip = fitz.Rect(r)
                    # 关键过滤: 候选区域内若还有可选中文字, 说明是印刷内容, 不是手写签名
                    inner_txt = page.get_text("text", clip=clip).strip()
                    if len(inner_txt) > 2: continue
                    pm = page.get_pixmap(clip=clip, matrix=fitz.Matrix(3, 3))
                    img = pixmap_to_bgr(pm)
                    if is_handwriting_region(img):
                        score = 9.0 + (y0 / ph) * 3.0
                        cands.append((pno, r, score))
                        break
        doc.close()
    except Exception:
        pass
    cands.sort(key=lambda x: -x[2])
    return cands

def find_app(name):
    for b in BASE_DIRS:
        p = os.path.join(b, name)
        if os.path.isdir(p):
            return p
    return None

def gather(src, tag, depth=0, scratch=SCR):
    """递归收集所有文档文件：子文件夹、压缩包(含嵌套)全部展开"""
    out = []
    for entry in sorted(os.listdir(src)):
        ap = os.path.join(src, entry)
        if os.path.isdir(ap):
            out.extend(gather(ap, tag, depth + 1, scratch))
        else:
            ext = entry.lower().rsplit(".", 1)[-1] if "." in entry else ""
            if ext in ("rar", "zip", "7z"):
                d = os.path.join(scratch, tag + "_" + re.sub(r"[^\w]", "_", entry) + f"_{depth}_{os.getpid()}")
                os.makedirs(d, exist_ok=True)
                r = subprocess.run([SEVENZA, "x", "-y", ap, f"-o{d}"], capture_output=True)
                if r.returncode == 0:
                    out.extend(gather(d, tag, depth + 1, scratch))
            elif ext in ("pdf", "docx", "doc", "png", "jpg", "jpeg"):
                out.append((ap, entry, "subdir" if depth > 0 else "top"))
    return out

def find_photo_in_pdf(fp, fname):
    """返回 (pno, bbox, score) 列表；score 越大越像证件照"""
    cands = []
    if not any(k in fname for k in PHOTO_KEYWORDS):
        return cands  # 证件照只在"申报/申请/承诺"类个人文件找
    try:
        doc = fitz.open(fp)
        priority = 200 if any(k in fname for k in PHOTO_KEYWORDS) else 100
        for pno in range(doc.page_count):
            page = doc[pno]
            pw, ph = page.rect.width, page.rect.height
            for im in page.get_image_info():
                bb = im.get("bbox") or (0, 0, 0, 0)
                w, h = bb[2] - bb[0], bb[3] - bb[1]
                if w < 50 or h < 70: continue
                if w > 420 or h > 520: continue  # 排除整页
                ratio = w / h if h else 0
                if not (0.6 <= ratio <= 1.6): continue
                y_top = bb[1] / ph if ph else 1
                if y_top > 0.5: continue  # 必须在页面上半部
                # 评分: 越接近正方形越好(ratio~1)，尺寸适中越好
                score = priority - abs(ratio - 1) * 30 - abs(w - 150) * 0.1
                cands.append((pno, bb, score))
        doc.close()
    except Exception:
        pass
    cands.sort(key=lambda x: -x[2])
    return cands

def find_sign_in_pdf(fp, fname):
    """签字候选"""
    cands = []
    if not any(k in fname for k in SIGN_KEYWORDS):
        return cands
    try:
        doc = fitz.open(fp)
        for pno in range(doc.page_count):
            page = doc[pno]
            pw, ph = page.rect.width, page.rect.height
            for im in page.get_image_info():
                bb = im.get("bbox") or (0, 0, 0, 0)
                w, h = bb[2] - bb[0], bb[3] - bb[1]
                if w < 50 or h < 20: continue
                if w > 380 or h > 180: continue
                if w * h > 0.25 * pw * ph: continue  # 排除接近整页
                y_top = bb[1] / ph if ph else 0
                if y_top < 0.40: continue  # 必须在页面下部
                ratio = w / h if h else 0
                # 排除印章: 圆形(接近 1)且大(>200) → 不算签字
                if 0.8 <= ratio <= 1.2 and w > 180 and h > 180:
                    continue
                # 优先: 细长比 + 位于更靠下
                score = (y_top) * 10 - abs(ratio - 2) * 2
                cands.append((pno, bb, score, fname))
        doc.close()
    except Exception:
        pass
    # 整页扫描图 fallback: 签字在整页扫描图里 → 截取签字区(右侧中上)
    try:
        doc = fitz.open(fp)
        for pno in range(doc.page_count):
            page = doc[pno]; pw, ph = page.rect.width, page.rect.height
            imgs = page.get_image_info()
            if len(imgs) == 1:
                bb = imgs[0].get("bbox", (0,0,0,0))
                if abs(bb[0]) < 2 and abs(bb[1]) < 2 and abs(bb[2]-pw) < 3 and abs(bb[3]-ph) < 3:
                    sx0, sy0, sx1, sy1 = pw*0.50, ph*0.28, pw*0.98, ph*0.62
                    cands.append((pno, (sx0, sy0, sx1, sy1), 2, fname))
        doc.close()
    except Exception:
        pass
    # 扫描件底部签字检测(带像素验证): 底部35%区域须有手写黑色笔画(排除空白/纯印章)
    try:
        doc = fitz.open(fp)
        for pno in range(doc.page_count):
            page = doc[pno]; pw, ph = page.rect.width, page.rect.height
            imgs = page.get_image_info()
            if len(imgs) != 1: continue
            bb = imgs[0].get("bbox", (0,0,0,0))
            if not (abs(bb[0]) < 2 and abs(bb[1]) < 2 and abs(bb[2]-pw) < 3 and abs(bb[3]-ph) < 3):
                continue
            pm = page.get_pixmap(matrix=fitz.Matrix(1.5, 1.5))
            if pm.n < 3: continue
            samp, W, H = pm.samples, pm.width, pm.height
            y0 = int(H * 0.65)
            black = total = red = 0
            for y in range(y0, H, 2):
                row = y * W
                for x in range(0, W, 2):
                    i = (row + x) * pm.n
                    r, g, b = samp[i], samp[i+1], samp[i+2]
                    total += 1
                    if r < 90 and g < 90 and b < 90: black += 1
                    elif r > 150 and g < 110 and b < 110: red += 1
            ratio = black / total if total else 0
            red_ratio = red / total if total else 0
            if 0.002 <= ratio <= 0.15 and red_ratio < 0.05:  # 有黑色笔画且非纯印章页
                cands.append((pno, (pw*0.08, ph*0.65, pw*0.92, ph*0.98), 5, fname))
        doc.close()
    except Exception:
        pass
    # 矢量签名检测: 页含"签字/签名"提示 + 页面下部有矢量笔画聚类
    try:
        doc = fitz.open(fp)
        for pno in range(doc.page_count):
            page = doc[pno]
            txt = page.get_text()
            if not any(k in txt for k in ("签字", "签名", "签署", "signature", "署名")):
                continue
            ph = page.rect.height
            rs = [d["rect"] for d in page.get_drawings()
                  if d.get("rect") and d["rect"].width * d["rect"].height >= 80
                  and d["rect"].y0 > 0.5 * ph]
            if not rs: continue
            x0 = min(r.x0 for r in rs); y0 = min(r.y0 for r in rs)
            x1 = max(r.x1 for r in rs); y1 = max(r.y1 for r in rs)
            if 30 <= x1-x0 <= 450 and 20 <= y1-y0 <= 300:
                cands.append((pno, (x0, y0, x1, y1), 4, fname))
        doc.close()
    except Exception:
        pass
    cands.sort(key=lambda x: -x[2])
    return cands

def find_photo_sign_in_docx(fp):
    """docx 找证件照(大方形)和签字(小细长)，返回 [(media_name,w,h,r,score)]"""
    photos, signs = [], []
    try:
        z = zipfile.ZipFile(fp)
        for n in z.namelist():
            if not n.lower().startswith("word/media/"): continue
            base = os.path.basename(n)
            ext = base.lower().rsplit(".", 1)[-1] if "." in base else ""
            if ext not in ("png", "jpg", "jpeg", "gif", "bmp"): continue
            try:
                data = z.read(n)
                w = h = 0
                if ext in ("jpg", "jpeg"):
                    i = 2
                    while i + 9 < len(data):
                        if data[i] != 0xFF: break
                        m = data[i+1]
                        if 0xC0 <= m <= 0xC3:
                            h = (data[i+5]<<8)|data[i+6]; w = (data[i+7]<<8)|data[i+8]
                            break
                        seg = (data[i+2]<<8)|data[i+3]
                        i += 2 + seg
                elif ext == "png" and len(data) >= 24:
                    w = (data[16]<<24)|(data[17]<<16)|(data[18]<<8)|data[19]
                    h = (data[20]<<24)|(data[21]<<16)|(data[22]<<8)|data[23]
                if w <= 0 or h <= 0: continue
                r = w / h if h else 0
                # 证件照: 方形+较大 (放宽到 120~1200)
                if 120 <= w <= 1200 and 120 <= h <= 1200 and 0.6 <= r <= 1.6:
                    score = 100 - abs(r - 1) * 20 - abs(w - 300) * 0.05
                    photos.append((n, w, h, r, score))
                # 签字: 细长或小图 (放宽)
                if 30 <= w <= 900 and 15 <= h <= 300 and (r > 1.5 or r < 0.7):
                    score2 = 80 - abs(r - 2) * 10
                    signs.append((n, w, h, r, score2))
            except Exception:
                continue
    except Exception:
        pass
    photos.sort(key=lambda x: -x[4])
    signs.sort(key=lambda x: -x[4])
    return photos, signs

def render_region(pdf_fp, pno, bbox, out_path, zoom=4):
    doc = fitz.open(pdf_fp)
    page = doc[pno]
    clip = fitz.Rect(bbox[0]-2, bbox[1]-2, bbox[2]+2, bbox[3]+2)  # 微扩边
    pm = page.get_pixmap(clip=clip, matrix=fitz.Matrix(zoom, zoom))
    tmp = os.path.join(os.path.dirname(out_path), ".tmp_" + os.path.basename(out_path))
    try:
        pm.save(tmp)  # 以 .png 结尾 → 老版 PyMuPDF 也能推断格式
        os.replace(tmp, out_path)  # 原子替换, 防 Permission denied
    finally:
        doc.close()

def extract_docx_image(docx_fp, media_name, out_path):
    z = zipfile.ZipFile(docx_fp)
    data = z.read(media_name)
    tmp = out_path + ".tmp"
    with open(tmp, "wb") as f:
        f.write(data)
    os.replace(tmp, out_path)

def need_fill(name, slot):
    """检查 extracted_all/<name>/<slot>.* 是否已存在"""
    d = os.path.join(OUT_ROOT, name)
    if not os.path.isdir(d): return True
    slot_prefix = {"photo": "6.纯白底证件照.", "sign": "7.签字."}[slot]
    for f in os.listdir(d):
        if f.startswith(slot_prefix):
            return False
    return True

def img_dims(path):
    """读取独立图片尺寸 (w,h)，失败返回 None。支持 png/jpg/jpeg"""
    try:
        with open(path, "rb") as f:
            head = f.read(33)
        if len(head) >= 24 and head[:8] == b"\x89PNG\r\n\x1a\n":
            w = (head[16]<<24)|(head[17]<<16)|(head[18]<<8)|head[19]
            h = (head[20]<<24)|(head[21]<<16)|(head[22]<<8)|head[23]
            return w, h
        if len(head) >= 2 and head[:2] == b"\xff\xd8":
            with open(path, "rb") as f:
                f.read(2)
                while True:
                    b = f.read(1)
                    while b and b != b"\xff": b = f.read(1)
                    if not b: break
                    m = f.read(1)
                    if not m: break
                    mc = m[0]
                    if 0xC0 <= mc <= 0xCF and mc not in (0xC4, 0xC8, 0xCC):
                        d2 = f.read(5)
                        return (d2[2]<<8)|d2[3], (d2[0]<<8)|d2[1]
                    seg = f.read(2)
                    if len(seg) < 2: break
                    sz = (seg[0]<<8)|seg[1]
                    f.read(max(0, sz-2))
            return None
    except Exception:
        pass
    return None

def process(name, verbose=True, force=False):
    src = find_app(name)
    if not src: return None
    scr = tempfile.mkdtemp(prefix="inside_")
    try:
        files = gather(src, name[:6], scratch=scr)
        photo_done = (not force) and (not need_fill(name, "photo"))
        sign_done = (not force) and (not need_fill(name, "sign"))
        if photo_done and sign_done:
            return {"photo": "(已存在)", "sign": "(已存在)"}
        result = {}
        # === 证件照 ===
        if not photo_done:
            best = None
            for fp, fname, origin in files:
                if not fname.lower().endswith(".pdf"): continue
                cands = find_photo_in_pdf(fp, fname)
                if cands and (best is None or cands[0][2] > best[2][2]):
                    best = (fp, fname, cands[0], origin)
            # docx 兜底
            for fp, fname, origin in files:
                if not fname.lower().endswith(".docx"): continue
                ps, ss = find_photo_sign_in_docx(fp)
                if ps and (best is None):  # docx 优先级低
                    best = (fp, fname, ("docx", ps[0][0], 50), origin)
            # 独立图片兜底(png/jpg)
            for fp, fname, origin in files:
                if not fname.lower().endswith((".png", ".jpg", ".jpeg")): continue
                w, h = img_dims(fp)
                if not w: continue
                r = w / h
                fn = fname.lower()
                if any(k in fn for k in ("证件照", "照片", "相片", "免冠", "白底", "idphoto")):
                    score = 95
                elif 0.7 <= r <= 1.45 and 120 <= w <= 1600 and 120 <= h <= 1600:
                    score = 70
                else:
                    score = 0
                if score and (best is None or score > best[2][2]):
                    best = (fp, fname, ("img", fp, score), origin)
            if best:
                fp, fname, c, origin = best
                out_dir = os.path.join(OUT_ROOT, name)
                os.makedirs(out_dir, exist_ok=True)
                out = os.path.join(out_dir, "6.纯白底证件照.png")
                try:
                    if c[0] == "img":
                        shutil.copyfile(c[1], out)
                    elif isinstance(c[0], int):
                        pno, bb, sc = c
                        render_region(fp, pno, bb, out, zoom=3)
                    else:
                        extract_docx_image(fp, c[1], out)
                    if os.path.getsize(out) > 2000:
                        kind = "img" if c[0] == "img" else ("docx" if not isinstance(c[0], int) else "pdf")
                        result["photo"] = f"{origin}:{fname} ({kind})"
                    else:
                        result["photo"] = "(图空白,丢弃)"
                except Exception as e:
                    result["photo"] = f"ERR {e}"
            else:
                result["photo"] = "(未找到)"
        # === 签字 ===
        if not sign_done:
            out_dir = os.path.join(OUT_ROOT, name)
            os.makedirs(out_dir, exist_ok=True)
            out = os.path.join(out_dir, "7.签字.png")
            chosen = None
            # 优先路径 1: 文字层标签定位 + OpenCV 笔迹验证
            text_cands = []
            for fp, fname, origin in files:
                if not fname.lower().endswith(".pdf"): continue
                for c in find_sign_text_based(fp, fname):
                    text_cands.append((fp, fname, c[0], c[1], c[2], origin))
            text_cands.sort(key=lambda x: -x[4])
            for fp, fname, pno, bb, sc, origin in text_cands:
                try:
                    render_region(fp, pno, bb, out, zoom=4)
                    if os.path.getsize(out) > 2000:
                        chosen = (fp, fname, pno, bb, sc, origin, "text")
                        break
                except Exception:
                    continue
            # 路径 2: 普通候选(内嵌图 / docx / 独立图片)
            if not chosen:
                normal_cands = []
                for fp, fname, origin in files:
                    if fname.lower().endswith(".pdf"):
                        for c in find_sign_in_pdf(fp, fname):
                            if len(c) == 4:
                                pno, bb, sc, _ = c
                                if sc >= 3:
                                    normal_cands.append((fp, fname, pno, bb, sc, origin))
                    elif fname.lower().endswith(".docx"):
                        ps, ss = find_photo_sign_in_docx(fp)
                        if ss and any(k in fname for k in SIGN_KEYWORDS):
                            normal_cands.append((fp, fname, "docx", ss[0][0], 30, origin))
                # 独立图片兜底(签字)
                for fp, fname, origin in files:
                    if not fname.lower().endswith((".png", ".jpg", ".jpeg")): continue
                    w, h = img_dims(fp)
                    if not w: continue
                    r = w / h
                    fn = fname.lower()
                    if any(k in fn for k in ("签字", "签名", "签署", "signature")):
                        score = 95
                    elif r > 2.2 and 20 < h < 160 and 60 < w:
                        score = 55
                    else:
                        score = 0
                    if score:
                        normal_cands.append((fp, fname, "img", fp, score, origin))
                normal_cands.sort(key=lambda x: -x[4])
                for fp, fname, pno, bb, sc, origin in normal_cands:
                    try:
                        if pno == "docx":
                            extract_docx_image(fp, bb, out)
                        elif pno == "img":
                            shutil.copyfile(bb, out)
                        else:
                            render_region(fp, pno, bb, out, zoom=4)
                        if os.path.getsize(out) > 2000:
                            chosen = (fp, fname, pno, bb, sc, origin, "normal")
                            break
                    except Exception:
                        continue
            # 路径 3: 整页扫描 fallback
            if not chosen:
                fb = None
                for fp, fname, origin in files:
                    if not (fname.lower().endswith(".pdf") and any(k in fname for k in SIGN_KEYWORDS)):
                        continue
                    try:
                        doc = fitz.open(fp)
                        last_full = None
                        for pno in range(doc.page_count):
                            page = doc[pno]; pw, ph = page.rect.width, page.rect.height
                            imgs = page.get_image_info()
                            if len(imgs) == 1:
                                bb2 = imgs[0].get("bbox", (0,0,0,0))
                                if abs(bb2[0])<2 and abs(bb2[1])<2 and abs(bb2[2]-pw)<3 and abs(bb2[3]-ph)<3:
                                    last_full = pno
                        doc.close()
                        if last_full is not None:
                            fb = (fp, fname, last_full, origin)
                    except Exception:
                        continue
                if fb:
                    fp, fname, pno, origin = fb
                    doc = fitz.open(fp); page = doc[pno]
                    pw, ph = page.rect.width, page.rect.height
                    clip = (pw*0.50, ph*0.28, pw*0.98, ph*0.62)
                    render_region(fp, pno, clip, out, zoom=3)
                    chosen = (fp, fname, pno, clip, 2, origin, "fallback")
            # 写结果
            if chosen:
                fp, fname, pno, bb, sc, origin, kind = chosen
                if kind == "text":
                    result["sign"] = f"{origin}:{fname} p{pno+1}_text_sign (score={sc:.1f})"
                elif kind == "fallback":
                    result["sign"] = f"{origin}:{fname} p{pno+1}_整页签字区(fallback)"
                else:
                    label = "docx" if pno == "docx" else ("img" if pno == "img" else f"p{pno+1}")
                    result["sign"] = f"{origin}:{fname} {label} (score={sc:.1f})"
            else:
                result["sign"] = "(未找到)"
        return result
    finally:
        shutil.rmtree(scr, ignore_errors=True)

if __name__ == "__main__":
    import csv
    force = os.environ.get("FORCE") == "1"
    if len(sys.argv) > 1:
        names = sys.argv[1:]
    else:
        # 直接扫描 extracted_all, 找出缺 6/7 槽的人(不依赖缺失报告格式)
        names = []
        for n in sorted(os.listdir(OUT_ROOT)):
            d = os.path.join(OUT_ROOT, n)
            if not os.path.isdir(d):
                continue
            has6 = any(f.startswith("6.纯白底证件照.") for f in os.listdir(d))
            has7 = any(f.startswith("7.签字.") for f in os.listdir(d))
            if not (has6 and has7):
                names.append(n)
        print(f"[全量] 待处理 {len(names)} 人 (缺 6/7), force={force}")
    stats = {"photo_ok": 0, "photo_miss": 0, "sign_ok": 0, "sign_miss": 0, "skip": 0}
    for i, n in enumerate(names, 1):
        try:
            r = process(n, force=force)
        except Exception as e:
            print(f"  [异常跳过] {n}: {type(e).__name__}: {e}")
            stats["photo_miss"] += 1
            stats["sign_miss"] += 1
            if i % 50 == 0 or i == len(names):
                print(f"[{i}/{len(names)}] 证件照 ok/miss={stats['photo_ok']}/{stats['photo_miss']} 签字 ok/miss={stats['sign_ok']}/{stats['sign_miss']} skip={stats['skip']}")
            continue
        if r is None:
            stats["skip"] += 1
            continue
        if r.get("photo", "").startswith("(已存在)"):
            stats["photo_ok"] += 1
        elif r.get("photo") == "(未找到)" or r.get("photo", "").startswith("ERR"):
            stats["photo_miss"] += 1
        else:
            stats["photo_ok"] += 1
        if r.get("sign", "").startswith("(已存在)"):
            stats["sign_ok"] += 1
        elif r.get("sign") == "(未找到)" or r.get("sign", "").startswith("ERR"):
            stats["sign_miss"] += 1
        else:
            stats["sign_ok"] += 1
        if i % 50 == 0 or i == len(names):
            print(f"[{i}/{len(names)}] 证件照 ok/miss={stats['photo_ok']}/{stats['photo_miss']} 签字 ok/miss={stats['sign_ok']}/{stats['sign_miss']} skip={stats['skip']}")
    print(f"\n[done] {stats}")
