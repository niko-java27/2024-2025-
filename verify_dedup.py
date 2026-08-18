# -*- coding: utf-8 -*-
import hashlib, os
base = "D:/2024.2025/extracted_clean"
hashes = {}
total = 0
dup = 0
for root, _, files in os.walk(base):
    for f in files:
        p = os.path.join(root, f)
        total += 1
        with open(p, "rb") as fh:
            h = hashlib.sha256(fh.read()).hexdigest()
        rel = os.path.relpath(p, base)
        if h in hashes:
            dup += 1
            print("  DUPLICATE:", rel, "==", os.path.relpath(hashes[h], base))
        else:
            hashes[h] = p
print(f"\n文件总数={total}  内容重复={dup}  (0 = 已完全去重)")
