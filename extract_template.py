# -*- coding: utf-8 -*-
"""按标准模板输出：每人一个平铺文件夹，仅 7 个标准槽文件，各取最完整(体积最大)一份。
规则：
  - 7 个槽严格按模板命名：1.护照_扫描版 / 2.学历材料证明_扫描版 / 3.海外工作证明_扫描版
    / 4.主持参与的项目证明_扫描版 / 5.科研成果证明_扫描版 / 6.纯白底证件照 / 7.签字
  - 每槽取体积最大的一份（最完整）；图片保持原格式，不转 PDF（除非源就是 PDF）
  - 不在 7 槽的文件（申报书/简历/推荐/意向协议/获奖/企业资质/企业荣誉/其他）直接丢弃
  - 解压 rar/zip（系统 tar/libarchive），按文件自身文件名归类
  - 跳过锁文件/临时文件；同内容去重（取最大时自然只留一份）
"""
import os, shutil, subprocess, sys, re

SRC = r"D:\2024.2025\part1"
OUT = r"D:\2024.2025\extracted_template"
SCR = r"D:\2024.2025\_trialscratch"
TAR = r"C:\Windows\system32\tar.exe"
CONTAINERS = ("rar", "zip", "7z")
DOCS = ("pdf", "doc", "docx", "jpg", "jpeg", "png", "xlsx", "ppt", "pptx", "txt")

# 7 个模板槽：(归类名, 输出文件名前缀)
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

# 词表（简+繁+英），与 v5 一致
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
    return None  # 非 7 槽 -> 丢弃

SKIP_NAMES = ("thumbs.db", ".ds_store")
def is_skip(fn):
    n = fn.lower()
    return n in SKIP_NAMES or fn.startswith("~$") or n.endswith(".tmp")

def extract_archive(path, dest):
    os.makedirs(dest, exist_ok=True)
    r = subprocess.run([TAR, "-xf", path, "-C", dest], capture_output=True, text=True)
    return r.returncode == 0

def gather_all(src):
    """返回 [(path, filename, size)]，递归：子文件夹 + 压缩包解压内容 + 顶层文档"""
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

def process(name):
    src = os.path.join(SRC, name)
    if not os.path.isdir(src):
        return None
    files = gather_all(src)
    # 分类 -> 每槽候选列表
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
    # 每槽取最大
    out_ap = os.path.join(OUT, name)
    os.makedirs(out_ap, exist_ok=True)
    lines = []
    present = 0
    for cat, outprefix in SLOTS:
        cands = slot_cands[cat]
        if not cands:
            lines.append(f"  [缺] {outprefix}  （无匹配文件）")
            continue
        cands.sort(key=lambda x: -x[2])
        best = cands[0]
        ext = best[1].lower().rsplit(".", 1)[-1] if "." in best[1] else ""
        dest = os.path.join(out_ap, f"{outprefix}.{ext}")
        shutil.copy2(best[0], dest)
        present += 1
        others = "" if len(cands) == 1 else f"  （候选{len(cands)}份，取最大 {best[2]//1024}KB）"
        lines.append(f"  [✓] {outprefix}.{ext}  <- {best[1]} ({best[2]//1024}KB){others}")
    lines.append(f"  [汇总] 7槽命中 {present}/7，丢弃非模板文件 {dropped} 个")
    return lines

if __name__ == "__main__":
    targets = sys.argv[1:] or ["16129_项目经理", "14672_-02-08 14_13 申报007"]
    for t in targets:
        m = process(t)
        print(f"\n===== {t} =====")
        print("\n".join(m) if m else "  (源不存在)")
    print(f"\n[done] 输出: {OUT}")
