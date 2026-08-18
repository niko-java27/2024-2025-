# -*- coding: utf-8 -*-
"""最终版：按标准模板输出，遍历 part1/part2 全部申请人子文件夹。
优化点（相对 extract_template.py）：
  - 同槽有 扫描件(pdf/jpg/png) 时优先取扫描件；只有 docx/xlsx 等可编辑文件才取最大（贴合模板 _扫描版.pdf）
  - 自动遍历源目录下所有子文件夹，不再依赖命令行逐个传名（避免空格目录被拆错）
  - 输出缺失报告 missing_report.csv：每人 7 槽命中情况
  - 每人一个平铺文件夹，仅 7 个标准槽文件，各取最完整(体积最大)一份；图片保持原格式
  - 不在 7 槽的文件直接丢弃；解压 rar/zip；跳过锁文件/临时文件
"""
import os, shutil, subprocess, sys, re, csv

SCR = r"D:\2024.2025\_trialscratch"
SEVENZA = r"D:\人才库资料\talent_extractor\tools\7z\x64\7za.exe"
OUT_ROOT = r"D:\2024.2025\extracted_all"
CONTAINERS = ("rar", "zip", "7z")
DOCS = ("pdf", "doc", "docx", "jpg", "jpeg", "png", "xlsx", "ppt", "pptx", "txt")
SCAN_EXTS = ("pdf", "jpg", "jpeg", "png")

SLOTS = [
    ("护照",            "1.护照_扫描版"),
    ("学历材料证明",     "2.学历材料证明_扫描版"),
    ("海外工作证明",     "3.海外工作证明_扫描版"),
    ("主持参与的项目证明", "4.主持参与的项目证明_扫描版"),
    ("科研成果证明",     "5.科研成果证明_扫描版"),
    ("证件照",          "6.纯白底证件照"),
    ("签字",            "7.签字"),
]
SLOT_NAMES = {c: out for c, out in SLOTS}

TEMPLATE_KW = {
    "护照":            ["护照", "護照", "passport", "身分證", "身份证", "身分证", "carte id"],
    "证件照":          ["证件照", "證件照", "照片", "相片", "id photo", "免冠", "白底"],
    "学历材料证明":     ["学历", "學歷", "学位", "學位", "毕业", "畢業", "文凭", "文憑",
                     "degree", "diploma", "transcript", "成績單", "成绩单"],
    "海外工作证明":     ["工作", "職務", "任职", "任職", "employment", "employ", "experience",
                     "经历", "經歷", "履历", "履歷", "实习", "實習", "在职", "在職", "job"],
    "主持参与的项目证明": ["项目", "項目", "project", "课题", "課題", "主持", "參與", "参与", "研发", "研發"],
    "科研成果证明":     ["科研", "論文", "论文", "文章", "publication", "publications", "著作",
                     "成果", "業績", "专利", "專利", "patent", "paper", "研究", "poster", "海报"],
}
SIG_KW = ["签字", "簽字", "签名", "簽名", "电子签", "電子簽", "签署", "簽署", "signature"]
SIG_EXCLUDE = ["协议", "協議", "合同", "合約", "agreement", "意向", "letter", "contract", "intent"]

def classify(name):
    n = name.lower()
    if any(k.lower() in n for k in SIG_KW):
        if not any(x in n for x in SIG_EXCLUDE):
            return "签字"
    for cat, kws in TEMPLATE_KW.items():
        if any(k.lower() in n for k in kws):
            return cat
    return None

SKIP_NAMES = ("thumbs.db", ".ds_store")
def is_skip(fn):
    n = fn.lower()
    return n in SKIP_NAMES or fn.startswith("~$") or n.endswith(".tmp")

def extract_archive(path, dest):
    os.makedirs(dest, exist_ok=True)
    r = subprocess.run([SEVENZA, "x", "-y", path, f"-o{dest}"], capture_output=True)
    return r.returncode == 0

def gather_all(src):
    out = []
    for entry in os.listdir(src):
        ap = os.path.join(src, entry)
        if os.path.isdir(ap):
            for root, _, files in os.walk(ap):
                for f in files:
                    fp = os.path.join(root, f)
                    out.append((fp, f, os.path.getsize(fp)))
        else:
            ext = entry.lower().rsplit(".", 1)[-1] if "." in entry else ""
            if ext in CONTAINERS:
                d = os.path.join(SCR, "t_" + re.sub(r"[^\w]", "_", entry) + str(os.getpid()))
                if extract_archive(ap, d):
                    for root, _, files in os.walk(d):
                        for f in files:
                            fp = os.path.join(root, f)
                            out.append((fp, f, os.path.getsize(fp)))
            elif ext in DOCS:
                out.append((ap, entry, os.path.getsize(ap)))
    return out

def pick_best(cands):
    """同槽候选：优先扫描件；否则取最大。返回 (fp, fn, sz, is_scan)"""
    scans = [c for c in cands if c[1].lower().rsplit(".", 1)[-1] in SCAN_EXTS]
    pool = scans if scans else cands
    pool = sorted(pool, key=lambda x: -x[2])
    return pool[0] + (bool(scans),)

def process(base, name, force=False):
    src = os.path.join(base, name)
    if not os.path.isdir(src):
        return None
    out_ap = os.path.join(OUT_ROOT, name)
    # 断点续跑：已产出文件则跳过（除非 FORCE=1 强制重跑）
    if (not force) and os.path.isdir(out_ap) and any(os.scandir(out_ap)):
        return None
    files = gather_all(src)
    slot_cands = {c: [] for c in SLOT_NAMES}
    dropped = 0
    for fp, fn, sz in files:
        if is_skip(fn):
            continue
        cat = classify(fn)
        if cat and cat in slot_cands:
            slot_cands[cat].append((fp, fn, sz))
        else:
            dropped += 1
    out_ap = os.path.join(OUT_ROOT, name)
    os.makedirs(out_ap, exist_ok=True)
    lines = []
    present = 0
    missing = []
    for cat, outprefix in SLOTS:
        cands = slot_cands[cat]
        if not cands:
            lines.append(f"  [缺] {outprefix}  （无匹配文件）")
            missing.append(outprefix.split(".")[0])
            continue
        fp, fn, sz, is_scan = pick_best(cands)
        ext = fn.lower().rsplit(".", 1)[-1] if "." in fn else ""
        dest = os.path.join(out_ap, f"{outprefix}.{ext}")
        shutil.copy2(fp, dest)
        present += 1
        note = "扫描件" if is_scan else "可编辑文档"
        others = "" if len(cands) == 1 else f"  （候选{len(cands)}份，取最大 {sz//1024}KB）"
        lines.append(f"  [✓] {outprefix}.{ext}  <- {fn} ({sz//1024}KB, {note}){others}")
    lines.append(f"  [汇总] 7槽命中 {present}/7，丢弃非模板文件 {dropped} 个")
    return lines, present, missing

if __name__ == "__main__":
    force = os.environ.get("FORCE") == "1"
    bases = [r"D:\2024.2025\2024\part1", r"D:\2024.2025\2024\part2", r"D:\2024.2025\2024\part3", r"D:\2024.2025\2024\part4"]
    report = []
    total_applicants = 0
    total_present = 0
    skipped = 0
    for base in bases:
        for name in sorted(os.listdir(base)):
            p = os.path.join(base, name)
            if not os.path.isdir(p):
                continue
            total_applicants += 1
            try:
                res = process(base, name, force=force)
            except Exception as e:
                print(f"\n===== [{os.path.basename(base)}] {name} =====  [异常跳过] {type(e).__name__}: {e}")
                report.append([os.path.basename(base), name, 0, 7, "异常跳过"])
                continue
            if res is None:
                skipped += 1
                continue
            lines, present, missing = res
            total_present += present
            tag = os.path.basename(base)
            print(f"\n===== [{tag}] {name} =====")
            print("\n".join(lines))
            report.append([tag, name, present, 7 - present, ";".join(missing) if missing else "全齐"])
    # 写缺失报告
    rep_path = os.path.join(OUT_ROOT, "missing_report.csv")
    os.makedirs(OUT_ROOT, exist_ok=True)
    with open(rep_path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["来源", "申请人目录", "命中槽数", "缺失槽数", "缺失槽"])
        w.writerows(report)
    print(f"\n[done] 申请人={total_applicants}  本次处理={total_applicants - skipped}  跳过(已存在)={skipped}  总命中槽={total_present}  报告={rep_path}")
