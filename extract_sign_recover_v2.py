# -*- coding: utf-8 -*-
"""签字恢复器 v2：在 v1(下半部)基础上放宽：
  - PDF 改为【整页】扫描（签名可能在页面中部/上部），仍用局部化连通域过滤排除整行文字。
  - 新增【独立签名图】来源：源里独立 png/jpg 且细长(aspect 1.5~8, 非方形) -> 作为签字。
只新增、不覆盖。"""
import os, fitz, csv
from collections import deque
BASE_DIRS = [r'D:\2024.2025\part1', r'D:\2024.2025\part2',
            r'D:\2024.2025\part3', r'D:\2024.2025\part4']
OUT_ROOT = r'D:\2024.2025\extracted_all'
SEVENZA = r'D:\人才库资料\talent_extractor\tools\7z\x64\7za.exe'
SIG_OUT = "7.签字.png"
DPI_DET = 100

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

def page_sign_clip(fp):
    try: doc=fitz.open(fp)
    except: return None
    for pno,pg in enumerate(doc):
        wpt,hpt=pg.rect.width,pg.rect.height
        pix=pg.get_pixmap(dpi=DPI_DET)
        if pix.n<3: continue
        W,H=pix.width,pix.height
        s=pix.samples; nch=pix.n
        gray=[(s[i*nch]+s[i*nch+1]+s[i*nch+2])//3 for i in range(W*H)]
        binar=[g<120 for g in gray]
        ink=sum(binar); ratio=ink/(W*H)
        if ratio<0.003 or ratio>0.25: continue
        visited=[False]*(W*H); comps=[]
        for idx in range(W*H):
            if binar[idx] and not visited[idx]:
                q=deque([idx]); visited[idx]=True
                minx=maxx=idx%W; miny=maxy=idx//W
                while q:
                    c=q.popleft(); cx,cy=c%W,c//W
                    if cx<minx:minx=cx
                    if cx>maxx:maxx=cx
                    if cy<miny:miny=cy
                    if cy>maxy:maxy=cy
                    for dx in(-1,0,1):
                        for dy in(-1,0,1):
                            nx,ny=cx+dx,cy+dy
                            if 0<=nx<W and 0<=ny<H:
                                ni=ny*W+nx
                                if binar[ni] and not visited[ni]:
                                    visited[ni]=True;q.append(ni)
                cw,ch=maxx-minx+1,maxy-miny+1
                comps.append((minx,miny,maxx,maxy,cw,ch))
        qual=[]
        for (minx,miny,maxx,maxy,cw,ch) in comps:
            if cw<20 or ch<8: continue
            aspect=cw/ch
            if not(1.3<=aspect<=14): continue
            if cw>0.6*W or ch>0.55*H: continue
            qual.append((minx,miny,maxx,maxy,cw*ch))
        if qual:
            qual.sort(key=lambda x:-x[4])
            minx,miny,maxx,maxy,_=qual[0]
            scale=72.0/DPI_DET; pad=10
            clip=fitz.Rect(max(0,(minx-pad))*scale, max(0,(miny-pad))*scale,
                           min(wpt,(maxx+pad)*scale), min(hpt,(maxy+pad))*scale)
            doc.close()
            return clip,pno
    doc.close()
    return None

def indep_dims(fp):
    try:
        doc=fitz.open(fp)
        if doc[0].get_pixmap().n>=3:
            pix=doc[0].get_pixmap(dpi=20); doc.close(); return pix.width,pix.height
        doc.close()
    except: return None
    return None

def process(name):
    out_ap=os.path.join(OUT_ROOT,name)
    if not os.path.isdir(out_ap): return None
    if any(f.startswith(SIG_OUT[:-4]) for f in os.listdir(out_ap)): return "skip_exist"
    src=src_of(name)
    if not src: return "no_src"
    files=list_all(src)
    dest=os.path.join(out_ap,SIG_OUT)
    # (a) PDF 整页
    for fp,fn in files:
        if fp.lower().endswith('.pdf'):
            r=page_sign_clip(fp)
            if r:
                clip,pno=r
                try:
                    doc=fitz.open(fp); pix=doc[pno].get_pixmap(dpi=150,clip=clip)
                    pix.save(dest); doc.close(); return f"OK_pdf {fn} p{pno+1}"
                except: continue
    # (b) 独立细长签名图
    for fp,fn in files:
        if fp.lower().endswith(('.png','.jpg','.jpeg')):
            dm=indep_dims(fp)
            if dm:
                a=max(dm)/min(dm)
                if 1.5<=a<=8 and 100<=max(dm)<=900:
                    try:
                        doc=fitz.open(fp); pix=doc[0].get_pixmap(dpi=150); pix.save(dest); doc.close()
                        return f"OK_indep {fn}"
                    except: continue
    return "no_sign"

if __name__=="__main__":
    dirs=sorted(d for d in os.listdir(OUT_ROOT)
                if os.path.isdir(os.path.join(OUT_ROOT,d))
                and not any(f.startswith("7.签字") for f in os.listdir(os.path.join(OUT_ROOT,d))))
    print(f"[start] 待补签字(v2): {len(dirs)}")
    ok=skip=fail=0; log=[]
    for i,d in enumerate(dirs,1):
        r=process(d)
        if r and r.startswith("OK"): ok+=1
        elif r in("skip_exist","no_src"): skip+=1
        else: fail+=1
        log.append((d,r))
        if i%50==0: print(f"  ...{i}/{len(dirs)} 已补={ok}")
    with open(os.path.join(OUT_ROOT,"sign_recover_v2_log.csv"),"w",newline="",encoding="utf-8-sig") as f:
        w=csv.writer(f); w.writerow(["目录","结果"]); w.writerows(log)
    total=sum(1 for d in os.listdir(OUT_ROOT) if os.path.isdir(os.path.join(OUT_ROOT,d)) and any(f.startswith("7.签字") for f in os.listdir(os.path.join(OUT_ROOT,d))))
    print(f"[done] v2新增签字={ok} 跳过={skip} 无果={fail} 签字总数→{total}/888")
