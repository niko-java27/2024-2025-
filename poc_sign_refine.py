import os, sys, re, shutil, fitz, cv2, numpy as np
from PIL import Image
import io

BASE = r"D:\2024.2025\extracted_all"
SLOTS = ["1.护照_扫描版","2.学历材料证明_扫描版","3.海外工作证明_扫描版",
         "4.主持参与的项目证明_扫描版","5.科研成果证明_扫描版","6.纯白底证件照","7.签字"]

def has(name,s):
    d=os.path.join(BASE,name); return any(f.startswith(s+".") for f in os.listdir(d))

def find_app(name):
    for p in [r"D:\2024.2025\part1",r"D:\2024.2025\part2",r"D:\2024.2025\part3",r"D:\2024.2025\part4"]:
        sp=os.path.join(p,name)
        if os.path.isdir(sp): return sp
    return None

SIGN_KW = ["签字","签名","signature"]

def is_handwriting_region(img_bgr, min_contours=8, max_print_like=0.85):
    """
    用 OpenCV 判断 region 是否含手写笔迹(非印刷体/空白/表格线).
    思路: 手写签名通常有很多小连通轮廓, 笔画粗细不均; 印刷文字/空白则轮廓规则或极少.
    """
    if img_bgr is None: return False
    h,w = img_bgr.shape[:2]
    if w<20 or h<10: return False
    gray = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2GRAY)
    # 自适应二值化, 把墨迹和背景分开
    _, bw = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY_INV+cv2.THRESH_OTSU)
    # 去除细表格线: 开运算
    kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (2,2))
    bw2 = cv2.morphologyEx(bw, cv2.MORPH_OPEN, kernel)
    # 找轮廓
    contours,_ = cv2.findContours(bw2, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    # 过滤掉噪声点和超长直线(表格线)
    good=[]
    for c in contours:
        x,y,ww,hh = cv2.boundingRect(c)
        area = cv2.contourArea(c)
        if ww<3 and hh<3: continue
        if area<4: continue
        if ww>w*0.95 and hh<4: continue  # 横线
        if hh>h*0.95 and ww<4: continue  # 竖线
        good.append(c)
    n = len(good)
    # 笔画密度
    ink = cv2.countNonZero(bw2) / (w*h+1)
    # 印刷体通常: 轮廓数少且排列整齐; 手写体: 轮廓多、大小分散
    return n >= min_contours and ink > 0.015

def find_sign_text_regions(fp, page=None):
    """在 PDF 单页里, 找"签字/签名"字样右侧区域, 返回候选 crop 列表 (x0,y0,x1,y1)"""
    doc = fitz.open(fp)
    results=[]
    for pno in range(doc.page_count):
        if page is not None and pno!=page: continue
        pag = doc[pno]
        pw,ph = pag.rect.width, pag.rect.height
        blocks = pag.get_text("blocks")
        for b in blocks:
            x0,y0,x1,y1,txt,_,_ = b
            txt_u = txt.strip()
            hit=False; kw=""
            for k in SIGN_KW:
                if k in txt_u: hit=True; kw=k; break
            if not hit: continue
            # 只处理"签字:""签名:""申请人签字"等标签式, 排除正文段落(含很多字)
            if len(txt_u.replace(kw,"").replace(":","").replace("：","").replace(" ","").replace("\n","")) > 25:
                continue
            # 右侧区域: 从 label 右边界到行尾, 高度为 label 高度的 1.5 倍
            rx0 = x1 + 2
            rx1 = min(pw, x1 + max(180, (pw-x1)*0.6))
            ry0 = max(0, y0 - 3)
            ry1 = min(ph, y1 + 8)
            # 太窄不要
            if rx1-rx0 < 30 or ry1-ry0 < 8: continue
            results.append((pno, (rx0,ry0,rx1,ry1), kw, txt_u))
    doc.close()
    return results

def test_people(count=30):
    names = sorted(n for n in os.listdir(BASE) if os.path.isdir(os.path.join(BASE,n)) and not has(n,SLOTS[6]))
    hit=0; saved=0; out_dir=r"D:\2024.2025\_trialscratch\pocimg2"
    shutil.rmtree(out_dir, ignore_errors=True); os.makedirs(out_dir, exist_ok=True)
    for name in names[:count]:
        src=find_app(name)
        if not src: continue
        # 简化: 只扫源顶层 pdf (不递归压缩包, 先看文本层命中率)
        files=[os.path.join(src,f) for f in os.listdir(src) if f.lower().endswith(".pdf")]
        found=False
        for fp in files:
            regs = find_sign_text_regions(fp)
            for pno,bb,kw,txt in regs:
                doc=fitz.open(fp); page=doc[pno]
                clip=fitz.Rect(bb)
                mat=fitz.Matrix(3,3)
                pm=page.get_pixmap(clip=clip, matrix=mat)
                img_bgr = cv2.imdecode(np.frombuffer(pm.tobytes("png"), np.uint8), cv2.IMREAD_COLOR)
                if img_bgr is None:
                    doc.close(); continue
                ok = is_handwriting_region(img_bgr)
                tag = "OK" if ok else "NO"
                basefn = re.sub(r'[^\w\-]','_', os.path.basename(fp).replace('.pdf',''))[:40]
                fn = f"{tag}_{name[:25]}_{basefn}_p{pno+1}_{kw}.png"
                cv2.imwrite(os.path.join(out_dir, fn), img_bgr)
                if ok: found=True; saved+=1
                doc.close()
                break
            if found: break
        if found: hit+=1
    print(f"测试 {count} 人, 命中 {hit} 人, 保存候选 {saved} 张到 {out_dir}")

if __name__=="__main__":
    c = int(sys.argv[1]) if len(sys.argv)>1 else 30
    test_people(c)
