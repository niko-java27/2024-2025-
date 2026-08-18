"""PoC: 用本地视觉(文字层定位 + opencv 手写笔画)挖缺签字人的签名区域。
不依赖任何外部 key / OCR 库, 仅用 fitz + opencv + numpy。
"""
import os, re, subprocess, importlib.util, fitz, tempfile
import numpy as np

spec = importlib.util.spec_from_file_location("ei", "D:/2024.2025/_tooling/extract_inside.py")
ei = importlib.util.module_from_spec(spec); spec.loader.exec_module(ei)

base = r"D:\2024.2025\extracted_all"
slots = ["1.护照_扫描版", "2.学历材料证明_扫描版", "3.海外工作证明_扫描版",
         "4.主持参与的项目证明_扫描版", "5.科研成果证明_扫描版", "6.纯白底证件照", "7.签字"]
SEVENZA = ei.SEVENZA

def has(name, s):
    d = os.path.join(base, name)
    return any(f.startswith(s + ".") for f in os.listdir(d))

def gather(src, tag, depth=0, scratch=None):
    out = []
    for e in sorted(os.listdir(src)):
        ap = os.path.join(src, e)
        if os.path.isdir(ap):
            out.extend(gather(ap, tag, depth + 1, scratch))
        else:
            ext = e.lower().rsplit(".", 1)[-1] if "." in e else ""
            if ext in ("rar", "zip", "7z"):
                d = os.path.join(scratch or ei.SCR, tag + "_" + re.sub(r"[^\w]", "_", e))
                os.makedirs(d, exist_ok=True)
                r = subprocess.run([SEVENZA, "x", "-y", ap, "-o" + d], capture_output=True)
                if r.returncode == 0:
                    out.extend(gather(d, tag, depth + 1, scratch))
            elif ext in ("pdf", "docx"):
                out.append((ap, e, ext))
    return out

KW = ["签字", "签名", "signature", "签署", "申请人", "承诺人", "本人", "授权人"]

def ink_ratio(pm):
    a = np.frombuffer(pm.samples, dtype=np.uint8)
    if pm.n == 4:
        a = a.reshape(pm.h, pm.w, 4)[:, :, :3].mean(axis=2)
    elif pm.n == 3:
        a = a.reshape(pm.h, pm.w, 3).mean(axis=2)
    else:
        a = a.reshape(pm.h, pm.w)
    return float((a < 150).mean())

def run(n_limit=40):
    miss = [n for n in sorted(os.listdir(base)) if os.path.isdir(os.path.join(base, n)) and not has(n, slots[6])]
    A_hits = []   # 文字层定位
    B_hits = []   # 整页扫描件 opencv 手写笔画（后面加）
    for name in miss[:n_limit]:
        src = ei.find_app(name)
        if not src:
            continue
        sc = tempfile.mkdtemp(prefix="poc_")
        for fp, fname, ext in gather(src, name[:6], scratch=sc):
            if ext != "pdf":
                continue
            try:
                doc = fitz.open(fp)
                for pno in range(doc.page_count):
                    page = doc[pno]; pw, ph = page.rect.width, page.rect.height
                    # ---- 路径A: 文字层定位 ----
                    anchor = None; kwf = None
                    for kw in KW:
                        rl = page.search_for(kw)
                        if rl:
                            anchor = rl[0]; kwf = kw; break
                    if anchor is not None:
                        r = anchor
                        clips = [
                            fitz.Rect(min(pw, r.x1 + 5), max(0, r.y0 - 12), min(pw, r.x1 + 280), min(ph, r.y1 + 60)),
                            fitz.Rect(max(0, r.x0 - 30), min(ph, r.y1 + 3), min(pw, r.x1 + 200), min(ph, r.y1 + 95)),
                        ]
                        for clip in clips:
                            if clip.width < 25 or clip.height < 18:
                                continue
                            pm = page.get_pixmap(clip=clip, matrix=fitz.Matrix(1.5, 1.5))
                            ir = ink_ratio(pm)
                            if ir > 0.012:
                                A_hits.append((name, kwf, fname, pno, round(ir, 3)))
                doc.close()
            except Exception:
                pass
    print(f"路径A(文字层定位'签字'字样→裁右侧/下方)命中: {len(A_hits)}")
    for h in A_hits[:30]:
        print("   ", h)

if __name__ == "__main__":
    run(int(__import__("sys").argv[1]) if len(__import__("sys").argv) > 1 else 40)
