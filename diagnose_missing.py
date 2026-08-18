# -*- coding: utf-8 -*-
"""诊断剩余缺失根因：对还缺签字/证件照的申请人，列出源目录内容（含 7za l 列压缩包），
分类统计卡在哪。不改任何文件。"""
import os, subprocess
from collections import Counter

BASE_DIRS = [r'D:\2024.2025\part1', r'D:\2024.2025\part2',
            r'D:\2024.2025\part3', r'D:\2024.2025\part4']
OUT_ROOT = r'D:\2024.2025\extracted_all'
SEVENZA = r'D:\人才库资料\talent_extractor\tools\7z\x64\7za.exe'

SIGN_KW = ('签字','签名','签署','署名','signed','sign','签章')
PHOTO_KW = ('证件照','照片','头像','免冠','二寸','一寸','相片','photo','id_photo','id photo')

def src_of(n):
    for b in BASE_DIRS:
        p = os.path.join(b, n)
        if os.path.isdir(p): return p
    return None

def archive_list(ap):
    try:
        r = subprocess.run([SEVENZA,'l','-slt',ap], capture_output=True,
                           text=True, encoding='utf-8', errors='ignore', timeout=60)
        names = []
        for line in r.stdout.splitlines():
            line = line.strip()
            if line.startswith('Path = '):
                names.append(line[7:].strip())
        return names
    except Exception:
        return []

def collect(src):
    """返回 (普通文件列表, 压缩包内文件名列表, 压缩包路径列表)"""
    normal = []
    arc_names = []
    arc_paths = []
    for e in os.listdir(src):
        ap = os.path.join(src, e)
        if os.path.isdir(ap):
            for r,_,fs in os.walk(ap):
                for f in fs: normal.append(f)
        else:
            normal.append(e)
            if e.lower().endswith(('.rar','.zip','.7z')):
                arc_paths.append(ap)
                arc_names += archive_list(ap)
    return normal, arc_names, arc_paths

def classify_sign(name):
    src = src_of(name)
    if not src: return 'no_src'
    normal, arc, arc_paths = collect(src)
    if not normal and not arc: return 'empty_source'
    nl = [x.lower() for x in normal]
    al = [x.lower() for x in arc]
    has_arc = bool(arc_paths)
    # 签名信号
    flat_sign = any(any(k in f for k in SIGN_KW) and f.endswith(('.pdf','.doc','.docx','.png','.jpg','.jpeg')) for f in nl)
    arc_sign = any(any(k in f for k in SIGN_KW) for f in al)
    has_docx = any(f.endswith('.docx') or f.endswith('.doc') for f in nl+al)
    has_pdf = any(f.endswith('.pdf') for f in nl+al)
    if arc_sign: return 'archive_has_sign'   # 压缩包内有签名文件 -> v2漏了
    if flat_sign: return 'flat_has_sign'      # 普通文件有签名文件但没抽到 -> 规则漏
    if has_arc and has_pdf: return 'archive_pdf_unscanned'  # 压缩包有PDF未扫
    if has_docx: return 'has_docx_unscanned'
    if has_pdf: return 'flat_pdf_no_sign'     # 有PDF但整页无手写 -> 真缺或扫描太淡
    return 'no_signal'                        # 完全无签名信号 -> 真缺

def classify_photo(name):
    src = src_of(name)
    if not src: return 'no_src'
    normal, arc, arc_paths = collect(src)
    if not normal and not arc: return 'empty_source'
    nl = [x.lower() for x in normal]
    al = [x.lower() for x in arc]
    has_arc = bool(arc_paths)
    flat_photo = any(any(k in f for k in PHOTO_KW) for f in nl)
    arc_photo = any(any(k in f for k in PHOTO_KW) for f in al)
    if arc_photo: return 'archive_has_photo'
    if flat_photo: return 'flat_has_photo'
    if has_arc: return 'archive_unscanned'
    return 'no_signal'

if __name__ == "__main__":
    dirs = [d for d in os.listdir(OUT_ROOT) if os.path.isdir(os.path.join(OUT_ROOT,d))]
    miss_sign = [d for d in dirs if not any(f.startswith("7.签字") for f in os.listdir(os.path.join(OUT_ROOT,d)))]
    miss_photo = [d for d in dirs if not any("证件照" in f for f in os.listdir(os.path.join(OUT_ROOT,d)))]
    print(f"待诊断 缺签字={len(miss_sign)}  缺证件照={len(miss_photo)}\n")

    cs = Counter(classify_sign(d) for d in miss_sign)
    cp = Counter(classify_photo(d) for d in miss_photo)
    print("=== 缺签字 根因分布 ===")
    for k,v in cs.most_common(): print(f"  {k:<24} {v:>4}")
    print("\n=== 缺证件照 根因分布 ===")
    for k,v in cp.most_common(): print(f"  {k:<24} {v:>4}")
