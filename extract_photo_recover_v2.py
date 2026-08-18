# -*- coding: utf-8 -*-
"""证件照恢复器 v2：在 v1(个人文档PDF)基础上放宽到【所有 PDF】内嵌方图(0.6~1.7, 60~400px)，
排除大圆块(印章)。独立方图仍由 v1 处理过，本版只补 v1 漏掉的其它 PDF 里的证件照。
只新增、不覆盖。"""
import os, fitz, csv
BASE_DIRS = [r'D:\2024.2025\part1', r'D:\2024.2025\part2',
            r'D:\2024.2025\part3', r'D:\2024.2025\part4']
OUT_ROOT = r'D:\2024.2025\extracted_all'
PHOTO_OUT = "6.纯白底证件照.png"

def src_of(n):
    for b in BASE_DIRS:
        p = os.path.join(b, n)
        if os.path.isdir(p): return p
    return None

def list_all(src):
    res=[]
    for e in os.listdir(src):
        ap=os.path.join(src,e)
        if os.path.isdir(ap):
            for r,_,fs in os.walk(ap):
                for f in fs: res.append((os.path.join(r,f),f))
        else: res.append((ap,e))
    return res

def process(name):
    out_ap=os.path.join(OUT_ROOT,name)
    if not os.path.isdir(out_ap): return None
    if any(f.startswith(PHOTO_OUT[:-4]) for f in os.listdir(out_ap)): return "skip_exist"
    src=src_of(name)
    if not src: return "no_src"
    files=list_all(src)
    dest=os.path.join(out_ap,PHOTO_OUT)
    for fp,fn in files:
        if fp.lower().endswith('.pdf'):
            try:
                doc=fitz.open(fp)
                for pgno,pg in enumerate(doc):
                    for img in pg.get_image_info():
                        w,h=img["width"],img["height"]
                        if 0.6<=w/h<=1.7 and 60<=max(w,h)<=400:
                            bbox=img["bbox"]
                            pix=pg.get_pixmap(dpi=150, clip=bbox)
                            pix.save(dest); doc.close()
                            return f"OK_embed {fn} p{pgno+1}"
                doc.close()
            except: continue
    return "no_photo"

if __name__=="__main__":
    dirs=sorted(d for d in os.listdir(OUT_ROOT)
                if os.path.isdir(os.path.join(OUT_ROOT,d))
                and not any(f.startswith("6.纯白底证件照") for f in os.listdir(os.path.join(OUT_ROOT,d))))
    print(f"[start] 待补证件照(v2): {len(dirs)}")
    ok=skip=fail=0; log=[]
    for i,d in enumerate(dirs,1):
        r=process(d)
        if r and r.startswith("OK"): ok+=1
        elif r in("skip_exist","no_src"): skip+=1
        else: fail+=1
        log.append((d,r))
        if i%50==0: print(f"  ...{i}/{len(dirs)} 已补={ok}")
    with open(os.path.join(OUT_ROOT,"photo_recover_v2_log.csv"),"w",newline="",encoding="utf-8-sig") as f:
        w=csv.writer(f); w.writerow(["目录","结果"]); w.writerows(log)
    total=sum(1 for d in os.listdir(OUT_ROOT) if os.path.isdir(os.path.join(OUT_ROOT,d)) and any(f.startswith("6.纯白底证件照") for f in os.listdir(os.path.join(OUT_ROOT,d))))
    print(f"[done] v2新增证件照={ok} 跳过={skip} 无果={fail} 证件照总数→{total}/888")
