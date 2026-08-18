# -*- coding: utf-8 -*-
"""探查：缺签字/证件照申请人的源文件里，PDF/docx 内部是否嵌有图片（签字、证件照）。
用法: python probe_docs.py <申请人名...>
对每个申请人：遍历源目录(含压缩包解压)，
  - PDF: 用 pymupdf 统计每页图片(bbox 位置/尺寸/页面大小)
  - docx/doc: 列 word/media 内嵌图片
输出结构化文本供人工判断。
"""
import os, sys, re, subprocess, zipfile
import fitz

BASE_DIRS = [r"D:\2024.2025\part1", r"D:\2024.2025\part2"]
SCR = r"D:\2024.2025\_trialscratch\probe"
TAR = r"C:\Windows\system32\tar.exe"
DOC_EXT = ("pdf", "doc", "docx", "jpg", "jpeg", "png", "bmp")
CONTAINERS = ("rar", "zip", "7z")

def find_app(name):
    for b in BASE_DIRS:
        p = os.path.join(b, name)
        if os.path.isdir(p):
            return p
    return None

def gather_all(src, tag):
    """返回 [(fp, fname, size, origin)]，origin: top/subdir/archive"""
    out = []
    for entry in sorted(os.listdir(src)):
        ap = os.path.join(src, entry)
        if os.path.isdir(ap):
            for root, _, files in os.walk(ap):
                for f in sorted(files):
                    fp = os.path.join(root, f)
                    out.append((fp, f, os.path.getsize(fp), "subdir"))
        else:
            ext = entry.lower().rsplit(".", 1)[-1] if "." in entry else ""
            if ext in CONTAINERS:
                d = os.path.join(SCR, tag + "_" + re.sub(r"[^\w]", "_", entry))
                os.makedirs(d, exist_ok=True)
                r = subprocess.run([TAR, "-xf", ap, "-C", d], capture_output=True)
                if r.returncode == 0:
                    for root, _, files in os.walk(d):
                        for f in sorted(files):
                            fp = os.path.join(root, f)
                            out.append((fp, f, os.path.getsize(fp), "archive"))
            else:
                out.append((ap, entry, os.path.getsize(ap), "top"))
    return out

def probe_pdf(fp):
    try:
        doc = fitz.open(fp)
        res = {"pages": doc.page_count, "img_pages": [], "total_imgs": 0}
        for pno in range(doc.page_count):
            page = doc[pno]
            imgs = page.get_image_info()
            if imgs:
                res["total_imgs"] += len(imgs)
                pw, ph = page.rect.width, page.rect.height
                infos = []
                for im in imgs[:6]:
                    bb = im.get("bbox") or (0, 0, 0, 0)
                    w, h = bb[2] - bb[0], bb[3] - bb[1]
                    infos.append(f"p{pno+1} img{w:.0f}x{h:.0f}@{bb[0]:.0f},{bb[1]:.0f} (page{pw:.0f}x{ph:.0f})")
                res["img_pages"].append(" | ".join(infos))
        doc.close()
        return res
    except Exception as e:
        return {"error": str(e)}

def probe_docx(fp):
    try:
        z = zipfile.ZipFile(fp)
        media = [n for n in z.namelist() if n.lower().startswith("word/media/") and not n.endswith("/")]
        return {"media": media}
    except Exception as e:
        return {"error": str(e)}

if __name__ == "__main__":
    names = sys.argv[1:]
    for name in names:
        src = find_app(name)
        print(f"\n{'='*70}\n### {name}")
        if not src:
            print("  !! 源目录不存在")
            continue
        files = gather_all(src, name[:6])
        pdfs = [(fp, f, s, o) for fp, f, s, o in files if f.lower().endswith(".pdf")]
        docx = [(fp, f, s, o) for fp, f, s, o in files if f.lower().endswith((".docx", ".doc"))]
        print(f"  共 {len(files)} 个文件（PDF {len(pdfs)}、Word {len(docx)}）")
        for fp, f, s, o in pdfs:
            r = probe_pdf(fp)
            if r.get("error"):
                print(f"  [PDF:{o}] {f} ({s//1024}KB) ERR {r['error']}")
            elif r["total_imgs"] == 0:
                print(f"  [PDF:{o}] {f} ({s//1024}KB) {r['pages']}页 无图片")
            else:
                print(f"  [PDF:{o}] {f} ({s//1024}KB) {r['pages']}页 含{r['total_imgs']}图")
                for line in r["img_pages"][:12]:
                    print(f"      {line}")
                if len(r["img_pages"]) > 12:
                    print(f"      ... 共{len(r['img_pages'])}个含图页")
        for fp, f, s, o in docx:
            r = probe_docx(fp)
            if r.get("error"):
                print(f"  [DOC:{o}] {f} ({s//1024}KB) ERR {r['error']}")
            elif not r["media"]:
                print(f"  [DOC:{o}] {f} ({s//1024}KB) 无内嵌图片")
            else:
                print(f"  [DOC:{o}] {f} ({s//1024}KB) media {len(r['media'])}个: {', '.join(os.path.basename(m) for m in r['media'][:10])}")
