# -*- coding: utf-8 -*-
"""解压 part1~4 全部压缩包，收集 xlsx/xls 申报表到 extracted_xlsx。逐人清理临时目录防爆盘。"""
import os
import subprocess
import shutil
import tempfile

SEVENZA = r"C:\tmp\7z-full\7z.exe"   # 完整版 7z，支持 RAR
ROOT = r"D:\2024.2025\2024"
COLLECT = r"D:\2024.2025\extracted_xlsx"
os.makedirs(COLLECT, exist_ok=True)


def main():
    archives = []
    for r, _, fs in os.walk(ROOT):
        for f in fs:
            if f.lower().endswith((".rar", ".zip", ".7z")):
                archives.append(os.path.join(r, f))
    print(f"压缩包总数: {len(archives)}", flush=True)

    # 1) 先收集散落的 xlsx/xls
    scattered = 0
    for r, _, fs in os.walk(ROOT):
        for f in fs:
            if f.lower().endswith((".xlsx", ".xls")):
                parent = os.path.basename(r)
                shutil.copy2(os.path.join(r, f), os.path.join(COLLECT, f"{parent}__{f}"))
                scattered += 1
    print(f"散落 xlsx/xls 已收集: {scattered}", flush=True)

    # 2) 解压压缩包收集
    collected = 0
    failed = 0
    for i, a in enumerate(archives, 1):
        parent = os.path.basename(os.path.dirname(a))
        scratch = tempfile.mkdtemp(prefix="xz_")
        try:
            r = subprocess.run([SEVENZA, "x", "-y", a, f"-o{scratch}"], capture_output=True)
            if r.returncode != 0:
                failed += 1
                continue
            for rr, _, fs in os.walk(scratch):
                for f in fs:
                    if f.lower().endswith((".xlsx", ".xls")) and not f.startswith("~$"):
                        src = os.path.join(rr, f)
                        dst = os.path.join(COLLECT, f"{parent}__{f}")
                        # 避免覆盖：若重名加序号
                        if os.path.exists(dst):
                            base, ext = os.path.splitext(dst)
                            dst = f"{base}_{i}{ext}"
                        shutil.copy2(src, dst)
                        collected += 1
        finally:
            shutil.rmtree(scratch, ignore_errors=True)
        if i % 100 == 0 or i == len(archives):
            print(f"[{i}/{len(archives)}] 已收集 xlsx={collected} 失败={failed}", flush=True)

    print(f"\n[done] 散落={scattered} 压缩包内={collected} 失败={failed}")
    total = len([f for f in os.listdir(COLLECT) if f.lower().endswith((".xlsx", ".xls"))])
    print(f"extracted_xlsx 内 xlsx/xls 总数: {total}")


if __name__ == "__main__":
    main()
