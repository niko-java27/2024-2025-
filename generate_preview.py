# -*- coding: utf-8 -*-
"""从源 part1 重新提取(单次运行, 去重)并生成缩略图总览 PDF。
不经过被污染的 trial_out_dedup, 直接基于 v5 逻辑产出干净总览。"""
import os, sys, fitz, time

sys.path.insert(0, r"D:\2024.2025\_tooling")
import extract_trial as E

TMP = r"D:\2024.2025\_tooling\_pv_" + str(int(time.time() * 1000))
E.OUT = TMP
OUTDIR = r"D:\2024.2025\_tooling\merged"
os.makedirs(OUTDIR, exist_ok=True)

targets = ["16129_项目经理", "14672_-02-08 14_13 申报007"]
for t in targets:
    E.process_applicant(t, "all", dedup=True)

# ---- 缩略图总览 ----
PAGE_W, PAGE_H = 595, 842
MARGIN = 18; COLS = 3; CELL_W = 178; CELL_H = 250
IMG_W, IMG_H = 168, 205
PER_PAGE = COLS * 3

def thumb(fp):
    try:
        sd = fitz.open(fp); pg = sd[0]
        w, h = pg.rect.width, pg.rect.height
        z = min(IMG_W / w, IMG_H / h)
        pm = pg.get_pixmap(matrix=fitz.Matrix(z, z))
        sd.close(); return pm
    except Exception:
        return None

for name in targets:
    src = os.path.join(TMP, name)
    files = []
    for root, _, fs in os.walk(src):
        rel = os.path.relpath(root, src); cat = rel if rel != "." else "(根)"
        for f in sorted(fs):
            files.append((cat, f, os.path.join(root, f)))
    files.sort(key=lambda x: (x[0], x[1]))
    doc = fitz.open()
    for i in range(0, max(1, len(files)), PER_PAGE):
        page = doc.new_page(width=PAGE_W, height=PAGE_H)
        for j, (cat, f, fp) in enumerate(files[i:i + PER_PAGE]):
            col = j % COLS; row = j // COLS
            x = MARGIN + col * CELL_W; y = MARGIN + row * CELL_H
            pm = thumb(fp)
            if pm:
                page.insert_image(fitz.Rect(x, y, x + IMG_W, y + IMG_H), pixmap=pm)
            else:
                page.draw_rect(fitz.Rect(x, y, x + IMG_W, y + IMG_H),
                               color=(0.8, 0.8, 0.8), fill=(0.95, 0.95, 0.95))
                page.insert_text((x + 4, y + IMG_H / 2), "（无法预览）", fontsize=8, color=(0.5, 0.5, 0.5))
            page.insert_text((x, y + IMG_H + 6), f"[{cat}]", fontsize=6.5, color=(0.2, 0.4, 0.9))
            fn = f if len(f) <= 22 else f[:20] + "…"
            page.insert_text((x, y + IMG_H + 16), fn, fontsize=6.5, color=(0.2, 0.2, 0.2))
    out = os.path.join(OUTDIR, name + "_总览.pdf")
    doc.save(out); doc.close()
    d = fitz.open(out)
    print(f"{name}: 总览 {d.page_count} 页 / {os.path.getsize(out)//1024}KB  文件数={len(files)}")
    d.close()
print("提取临时目录:", TMP)
