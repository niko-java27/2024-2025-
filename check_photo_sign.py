# -*- coding: utf-8 -*-
import os, subprocess, re
SRC = r"D:\2024.2025\part1"
SCR = r"D:\2024.2025\_trialscratch"
TAR = r"C:\Windows\system32\tar.exe"
CONTAINERS = ("rar", "zip", "7z")
KW = ["照片", "相片", "白底", "证件", "免冠", "签字", "簽字", "签名", "簽名",
      "电子签", "電子簽", "签署", "簽署", "sign", "photo", "id photo"]

def extract(path, dest):
    os.makedirs(dest, exist_ok=True)
    r = subprocess.run([TAR, "-xf", path, "-C", dest], capture_output=True, text=True)
    return r.returncode == 0

def walk_files(folder):
    out = []
    for root, _, files in os.walk(folder):
        for f in files:
            out.append(os.path.relpath(os.path.join(root, f), folder))
    return out

targets = ["16129_项目经理", "11053_科研人员", "14672_-02-08 14_13 申报007",
           "15524_课程监督委员会负责人", "11475_Adjunct Assistant"]
for name in targets:
    src = os.path.join(SRC, name)
    print(f"\n##### {name} #####")
    allfiles = []
    for entry in os.listdir(src):
        ap = os.path.join(src, entry)
        if os.path.isdir(ap):
            allfiles += [f"[{entry}]/" + p for p in walk_files(ap)]
        else:
            ext = entry.lower().rsplit(".", 1)[-1] if "." in entry else ""
            if ext in CONTAINERS:
                d = os.path.join(SCR, "c_" + re.sub(r"[^\w]", "_", entry) + str(os.getpid()))
                if extract(ap, d):
                    allfiles += ["(压缩包)" + p for p in walk_files(d)]
            else:
                allfiles.append(entry)
    hits = [p for p in allfiles if any(k.lower() in p.lower() for k in KW)]
    if hits:
        for h in hits:
            print("   命中:", h)
    else:
        print("   → 源里没有任何含 照片/证件/签字/sign 等关键词的文件")
    print(f"   (该申请人源文件总数={len(allfiles)})")
