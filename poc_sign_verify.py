import os, re, subprocess, importlib.util, fitz, tempfile
import numpy as np
spec = importlib.util.spec_from_file_location("ei", "D:/2024.2025/_tooling/extract_inside.py")
ei = importlib.util.module_from_spec(spec); spec.loader.exec_module(ei)
base = r"D:\2024.2025\extracted_all"
SEVENZA = ei.SEVENZA
def gather(src, tag, depth=0, scratch=None):
    out = []
    for e in sorted(os.listdir(src)):
        ap = os.path.join(src, e)
        if os.path.isdir(ap): out.extend(gather(ap, tag, depth + 1, scratch))
        else:
            ext = e.lower().rsplit(".", 1)[-1] if "." in e else ""
            if ext in ("rar","zip","7z"):
                d = os.path.join(scratch or ei.SCR, tag+"_"+re.sub(r"[^\w]","_",e))
                os.makedirs(d, exist_ok=True)
                r = subprocess.run([SEVENZA,"x","-y",ap,"-o"+d], capture_output=True)
                if r.returncode==0: out.extend(gather(d, tag, depth+1, scratch))
            elif ext in ("pdf","docx"): out.append((ap,e,ext))
    return out
KW = ["签字","签名","signature","签署","申请人","承诺人","本人","授权人"]
def ink_ratio(pm):
    a = np.frombuffer(pm.samples, dtype=np.uint8)
    if pm.n==4: a=a.reshape(pm.h,pm.w,4)[:,:,:3].mean(axis=2)
    elif pm.n==3: a=a.reshape(pm.h,pm.w,3).mean(axis=2)
    else: a=a.reshape(pm.h,pm.w)
    return float((a<150).mean())
OUT = r"D:\2024.2025\_trialscratch\pocimg"
os.makedirs(OUT, exist_ok=True)
# 抽查目标: 墨迹较高 + 代表性
targets = [
    ("11813_HEC approved Supervisor", "11813.pdf", 2, "签名"),
    ("11813_HEC approved Supervisor", "SUBHAN ULLAH-8033.pdf", 6, "签名"),
    ("11811_未知姓名", "List of Publications.pdf", 0, "signature"),
    ("11828_-03-31 16_24 Zhuangrenjie- xueyao", "11828-DENIS DELISLE RODRIGUEZ-QM.pdf", 13, "签字"),
]
saved = []
for name, fn, pno, kw in targets:
    src = ei.find_app(name)
    if not src: print("no src", name); continue
    sc = tempfile.mkdtemp(prefix="v_")
    for fp, fname, ext in gather(src, name[:6], scratch=sc):
        if ext!="pdf" or fname!=fn: continue
        doc = fitz.open(fp); page = doc[pno]; pw,ph = page.rect.width, page.rect.height
        rl = page.search_for(kw)
        if not rl: print("no kw in", name, fn); doc.close(); continue
        r = rl[0]
        clip = fitz.Rect(min(pw, r.x1+5), max(0, r.y0-12), min(pw, r.x1+280), min(ph, r.y1+60))
        pm = page.get_pixmap(clip=clip, matrix=fitz.Matrix(2,2))
        op = os.path.join(OUT, f"{name[:24]}_{fn[:12]}_p{pno+1}_{kw}.png")
        pm.save(op)
        saved.append((op, round(ink_ratio(pm),3)))
        doc.close()
        break
for op, ir in saved: print(op, "ink=", ir)
