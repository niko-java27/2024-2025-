# -*- coding: utf-8 -*-
"""v3 统一恢复器：修复 v2 两大盲区
  1) 源目录里的 rar/zip/7z 压缩包【全部解压】后再遍历（v2 完全没解压）。
  2) 新增【docx 内嵌图】扫描（签字=细长签名图；证件照=方图），v2 只看 PDF。
  对「还缺签字 或 还缺证件照」的申请人，一次性 gather，同时尝试补两槽。
  只新增、不覆盖。解压到临时目录，每人处理完即删。"""
import os, sys, csv, subprocess, tempfile, shutil, zipfile
from collections import deque
import fitz

BASE_DIRS = [r'D:\2024.2025\part1', r'D:\2024.2025\part2',
            r'D:\2024.2025\part3', r'D:\2024.2025\part4']
OUT_ROOT = r'D:\2024.2025\extracted_all'
SEVENZA = r'D:\人才库资料\talent_extractor\tools\7z\x64\7za.exe'
SCRATCH_ROOT = r'D:\2024.2025\_tooling\_v3scratch'
SIG_OUT = "7.签字"
PHOTO_OUT = "6.纯白底证件照"
DPI_DET = 100
IMG_EXT = ('.png','.jpg','.jpeg','.jfif','.bmp','.gif','.webp')

def src_of(n):
    for b in BASE_DIRS:
        p = os.path.join(b, n)
        if os.path.isdir(p): return p
    return None

def gather_all(src, scratch):
    """遍历 src 普通文件 + 解压所有 rar/zip/7z(一层)到 scratch 并遍历。返回 [(fullpath, filename)]"""
    res = []
    archives = []
    for e in os.listdir(src):
        ap = os.path.join(src, e)
        if os.path.isdir(ap):
            for r,_,fs in os.walk(ap):
                for f in fs:
                    full = os.path.join(r,f); res.append((full,f))
                    if f.lower().endswith(('.rar','.zip','.7z')): archives.append(full)
        else:
            res.append((ap,e))
            if e.lower().endswith(('.rar','.zip','.7z')): archives.append(ap)
    for arc in archives:
        d = tempfile.mkdtemp(prefix="arc_", dir=scratch)
        try:
            subprocess.run([SEVENZA,'x','-y',arc,f'-o{d}'], capture_output=True,
                           timeout=120, stderr=subprocess.DEVNULL)
        except Exception:
            shutil.rmtree(d, ignore_errors=True); continue
        for r,_,fs in os.walk(d):
            for f in fs:
                full = os.path.join(r,f); res.append((full,f))
    return res

def page_sign_clip(fp):
    """整页手写连通域检测，返回 (clip, pno) 或 None。"""
    try: doc=fitz.open(fp)
    except: return None
    for pno,pg in enumerate(doc):
        wpt,hpt=pg.rect.width,pg.rect.height
        try: pix=pg.get_pixmap(dpi=DPI_DET)
        except: continue
        if pix.n<3: continue
        W,H=pix.width,pix.height
        s=pix.samples; nch=pix.n
        gray=[(s[i*nch]+s[i*nch+1]+s[i*nch+2])//3 for i in range(W*H)]
        binar=[g<120 for g in gray]
        ink=sum(binar); ratio=ink/(W*H)
        if ratio<0.0025 or ratio>0.25: continue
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
            doc.close(); return clip,pno
    doc.close(); return None

def inline_dims(data):
    """从图片字节读尺寸。"""
    try:
        doc=fitz.open(stream=data); pix=doc[0].get_pixmap(dpi=20); doc.close()
        return pix.width,pix.height
    except: return None

def find_docx_images(fp):
    """返回 [(ext, bytes)] 内嵌图片（png/jpg/jpeg/jfif/bmp/gif）。"""
    out=[]
    try:
        z=zipfile.ZipFile(fp)
        for n in z.namelist():
            if n.startswith('word/media/') and n.lower().endswith(('.png','.jpg','.jpeg','.jfif','.bmp','.gif')):
                out.append((os.path.splitext(n)[1].lower(), z.read(n)))
    except: pass
    return out

def try_save_bytes(dest_base, ext, data):
    dest = dest_base + (ext if ext.startswith('.') else '.'+ext)
    try:
        with open(dest,'wb') as f: f.write(data)
        return True
    except: return False

def process(name):
    out_ap=os.path.join(OUT_ROOT,name)
    if not os.path.isdir(out_ap): return None
    files_out=set(os.listdir(out_ap))
    need_sign = not any(f.startswith(SIG_OUT) for f in files_out)
    need_photo = not any("证件照" in f for f in files_out)
    if not need_sign and not need_photo: return "skip_exist"
    src=src_of(name)
    if not src: return "no_src"
    scratch=tempfile.mkdtemp(prefix="v3_", dir=SCRATCH_ROOT)
    try:
        files=gather_all(src, scratch)
        sign_hit=None; photo_hit=None
        # ---- 签字候选 ----
        if need_sign:
            for fp,fn in files:
                low=fp.lower()
                if low.endswith('.pdf'):
                    r=page_sign_clip(fp)
                    if r:
                        clip,pno=r
                        try:
                            doc=fitz.open(fp); pix=doc[pno].get_pixmap(dpi=150,clip=clip)
                            dest=os.path.join(out_ap,SIG_OUT+".png"); pix.save(dest); doc.close()
                            sign_hit=f"pdf {fn} p{pno+1}"; break
                        except: continue
                elif low.endswith('.docx'):
                    for ext,data in find_docx_images(fp):
                        dm=inline_dims(data)
                        if dm and 1.5<=max(dm)/min(dm)<=8 and 100<=max(dm)<=900:
                            if try_save_bytes(os.path.join(out_ap,SIG_OUT), ext, data):
                                sign_hit=f"docx {fn}"; break
                    if sign_hit: break
                elif low.endswith(IMG_EXT):
                    try:
                        doc=fitz.open(fp); pix=doc[0].get_pixmap(dpi=20); doc.close()
                        w,h=pix.width,pix.height; a=max(w,h)/min(w,h)
                        if 1.5<=a<=8 and 100<=max(w,h)<=900:
                            doc=fitz.open(fp); pix=doc[0].get_pixmap(dpi=150); dest=os.path.join(out_ap,SIG_OUT+".png"); pix.save(dest); doc.close()
                            sign_hit=f"indep {fn}"; break
                    except: continue
        # ---- 证件照候选 ----
        if need_photo:
            for fp,fn in files:
                low=fp.lower()
                if low.endswith('.pdf'):
                    try:
                        doc=fitz.open(fp)
                        for pgno,pg in enumerate(doc):
                            for img in pg.get_image_info():
                                w,h=img["width"],img["height"]
                                if 0.6<=w/h<=1.7 and 60<=max(w,h)<=600:
                                    bbox=img["bbox"]
                                    pix=pg.get_pixmap(dpi=150, clip=bbox)
                                    dest=os.path.join(out_ap,PHOTO_OUT+".png"); pix.save(dest); doc.close()
                                    photo_hit=f"pdf_embed {fn} p{pgno+1}"; break
                            if photo_hit: break
                        if photo_hit: break
                    except: continue
                elif low.endswith('.docx'):
                    for ext,data in find_docx_images(fp):
                        dm=inline_dims(data)
                        if dm and 0.6<=dm[0]/dm[1]<=1.7 and 60<=max(dm)<=600:
                            if try_save_bytes(os.path.join(out_ap,PHOTO_OUT), ext, data):
                                photo_hit=f"docx {fn}"; break
                    if photo_hit: break
                elif low.endswith(IMG_EXT):
                    try:
                        doc=fitz.open(fp); pix=doc[0].get_pixmap(dpi=20); doc.close()
                        w,h=pix.width,pix.height
                        if 0.6<=w/h<=1.7 and 60<=max(w,h)<=600:
                            doc=fitz.open(fp); pix=doc[0].get_pixmap(dpi=150); dest=os.path.join(out_ap,PHOTO_OUT+".png"); pix.save(dest); doc.close()
                            photo_hit=f"indep {fn}"; break
                    except: continue
        return f"sign={sign_hit or '-'} photo={photo_hit or '-'}"
    finally:
        shutil.rmtree(scratch, ignore_errors=True)

if __name__=="__main__":
    os.makedirs(SCRATCH_ROOT, exist_ok=True)
    dirs=[d for d in os.listdir(OUT_ROOT) if os.path.isdir(os.path.join(OUT_ROOT,d))]
    targets=[d for d in dirs
             if (not any(f.startswith("7.签字") for f in os.listdir(os.path.join(OUT_ROOT,d))))
             or (not any("证件照" in f for f in os.listdir(os.path.join(OUT_ROOT,d))))]
    print(f"[start] v3 待处理(还缺签字/证件照其一): {len(targets)}")
    ok_sign=ok_photo=0; log=[]
    for i,d in enumerate(targets,1):
        try:
            r=process(d)
        except Exception as e:
            r=f"ERROR:{type(e).__name__}:{e}"
        s_val=p_val="-"
        if r and "sign=" in r:
            seg=r.split("sign=")[1]; s_val=seg.split(" photo=")[0].strip()
        if r and "photo=" in r:
            p_val=r.split("photo=")[1].strip()
        if s_val!="-": ok_sign+=1
        if p_val!="-": ok_photo+=1
        log.append((d,r))
        if i%30==0: print(f"  ...{i}/{len(targets)} 签字+{ok_sign} 证件照+{ok_photo}")
    with open(os.path.join(OUT_ROOT,"v3_log.csv"),"w",newline="",encoding="utf-8-sig") as f:
        w=csv.writer(f); w.writerow(["目录","结果"]); w.writerows(log)
    # 最终计数
    n_sign=sum(1 for d in dirs if any(f.startswith("7.签字") for f in os.listdir(os.path.join(OUT_ROOT,d))))
    n_photo=sum(1 for d in dirs if any("证件照" in f for f in os.listdir(os.path.join(OUT_ROOT,d))))
    print(f"[done] 签字总数→{n_sign}/888  证件照总数→{n_photo}/888  (v3日志见 v3_log.csv)")
