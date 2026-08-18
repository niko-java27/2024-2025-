# -*- coding: utf-8 -*-
"""把所有 6.纯白底证件照.* 重命名为 6.证件照.*（用户要求不强调底色）。
若同名 6.证件照.png 已存在则跳过（避免覆盖）。"""
import os

OUT_ROOT = r'D:\2024.2025\extracted_all'
OLD = "6.纯白底证件照"
NEW = "6.证件照"

renamed = 0
skipped = 0
for d in sorted(os.listdir(OUT_ROOT)):
    ap = os.path.join(OUT_ROOT, d)
    if not os.path.isdir(ap): continue
    for f in list(os.listdir(ap)):
        if f.startswith(OLD):
            src = os.path.join(ap, f)
            ext = os.path.splitext(f)[1]
            dst = os.path.join(ap, NEW + ext)
            if os.path.exists(dst):
                skipped += 1
                continue
            os.rename(src, dst)
            renamed += 1
print(f"重命名 {renamed} 个 -> 6.证件照.* | 跳过(目标已存在) {skipped}")
