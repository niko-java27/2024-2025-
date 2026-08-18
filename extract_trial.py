# -*- coding: utf-8 -*-
"""Trial extractor v4: 人才附件模板归类（繁简词表 + 按名字归类 + keep=all）。
规则（用户拍板）：
  1) 每槽齐全 keep=all，保留原文件名；
  2) 补繁体中文关键词；
  3) 无模板槽的文件按“文件夹名/文件名”归类成独立类别，不再堆进“其他”；
  4) 输出结构 = 申请人编号/类别子文件夹；
  5) 解压 rar/zip（用系统 tar/libarchive），只取解压内容、按文件自身名归类。
"""
import os, shutil, subprocess, sys, re, hashlib

SRC = r"D:\2024.2025\part1"
OUT = r"D:\2024.2025\extracted_clean"
SCR = r"D:\2024.2025\_trialscratch"
TAR = r"C:\Windows\system32\tar.exe"
CONTAINERS = ("rar", "zip", "7z")
DOCS = ("pdf", "doc", "docx", "jpg", "jpeg", "png", "xlsx", "ppt", "pptx", "txt")

# ---- 7 个模板槽（优先匹配，简+繁+英文）----
TEMPLATE = [
    ("护照", ["护照", "護照", "passport", "身分證", "身份证", "身分证", "carte id", "身份证"]),
    ("证件照", ["证件照", "證件照", "照片", "相片", "id photo", "免冠", "白底"]),
    ("学历材料证明", ["学历", "學歷", "学位", "學位", "毕业", "畢業", "文凭", "文憑",
                   "degree", "diploma", "transcript", "成績單", "成绩单"]),
    ("海外工作证明", ["工作", "職務", "任职", "任職", "employment", "employ", "experience",
                   "经历", "經歷", "履历", "履歷", "实习", "實習", "在职", "在職", "job"]),
    ("主持参与的项目证明", ["项目", "項目", "project", "课题", "課題", "主持", "參與", "参与",
                        "研发", "研發"]),
    ("科研成果证明", ["科研", "論文", "论文", "文章", "publication", "publications", "著作",
                   "成果", "業績", "专利", "專利", "patent", "paper", "研究", "poster", "海报"]),
]
TEMPLATE_SLOTS = [c for c, _ in TEMPLATE]

# ---- 额外类别（无模板槽时按名字归类）----
EXTRA = [
    ("申报书", ["申报", "申報", "application", "申请表", "申请"]),
    ("简历", ["简历", "簡歷", "cv", "resume"]),
    ("推荐报告", ["推荐", "推薦", "recommend"]),
    ("意向协议", ["协议", "協議", "合同", "合約", "agreement", "意向", "contract", "contrat", "intention"]),
    ("获奖证书", ["获奖", "獎項", "奖项", "award", "獲獎", "奖励", "獎勵", "prize"]),
    ("企业资质", ["企业资质", "企業資質", "公司资质", "资质", "資質", "章程", "規章",
               "执照", "執照", "营业执照"]),
    ("企业荣誉", ["荣誉", "榮譽", "企业荣誉"]),
]

SIG_KW = ["签字", "簽字", "签名", "簽名", "电子签", "電子簽", "签署", "簽署", "signature"]
SIG_EXCLUDE = ["协议", "協議", "合同", "合約", "agreement", "意向", "letter", "contract", "intent"]
OTHER = "其他"

# 模板槽归类（不含签字，签字单独处理排除）
def classify(name):
    n = name.lower()
    if any(k.lower() in n for k in SIG_KW):
        if not any(x in n for x in SIG_EXCLUDE):
            return "签字"
    for cat, kws in TEMPLATE:
        if any(k.lower() in n for k in kws):
            return cat
    for cat, kws in EXTRA:
        if any(k.lower() in n for k in kws):
            return cat
    return OTHER

def sanitize_ctx(ctx):
    c = re.sub(r"^\s*\d+[\.\-_\s]+", "", ctx).strip()
    return c or OTHER

# 文件夹名归类：命中模板槽用槽名，否则用文件夹名
def classify_ctx(ctx):
    c = classify(ctx)
    return c if c in TEMPLATE_SLOTS else sanitize_ctx(ctx)

def extract_archive(path, dest):
    os.makedirs(dest, exist_ok=True)
    r = subprocess.run([TAR, "-xf", path, "-C", dest], capture_output=True, text=True)
    return r.returncode == 0

def gather(folder):
    out = []
    for root, _, files in os.walk(folder):
        for f in files:
            ap = os.path.join(root, f)
            ctx = os.path.basename(root) if root != folder else ""
            out.append((ap, f, os.path.getsize(ap), ctx))
    return out

# ---- 需跳过的系统/临时文件 ----
SKIP_NAMES = ("thumbs.db", ".ds_store")
def is_skip(fn):
    n = fn.lower()
    if n in SKIP_NAMES:
        return True
    if fn.startswith("~$"):           # Office 锁文件
        return True
    if n.endswith(".tmp"):
        return True
    return False

def sha256_of(path, blk=1 << 20):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(blk), b""):
            h.update(chunk)
    return h.hexdigest()

def process_applicant(name, keep="all", dedup=True):
    src = os.path.join(SRC, name)
    if not os.path.isdir(src):
        return None
    import time
    tmp = os.path.join(SCR, "ex_" + re.sub(r"[^\w]", "_", name) + str(int(time.time() * 1000)))
    cat_files = {}
    def add(cat, ap, fn, sz):
        if is_skip(fn):                # 跳过锁文件/临时文件
            return
        cat_files.setdefault(cat, []).append((ap, fn, sz))
    for entry in os.listdir(src):
        ap = os.path.join(src, entry)
        if os.path.isdir(ap):                 # 真实二级子文件夹
            ctx_cat = classify_ctx(entry)
            if ctx_cat in TEMPLATE_SLOTS:      # 文件夹名命中模板槽 -> 整堆归入该槽
                for fap, fn, sz, _ in gather(ap):
                    add(ctx_cat, fap, fn, sz)
            else:                              # 通用容器 -> 按内部文件名归类，匹配不到才退回文件夹名
                for fap, fn, sz, _ in gather(ap):
                    ic = classify(fn)
                    add(ic if ic != OTHER else ctx_cat, fap, fn, sz)
            continue
        ext = entry.lower().rsplit(".", 1)[-1] if "." in entry else ""
        if ext in CONTAINERS:                 # 压缩包 -> 解压后归类
            d = os.path.join(tmp, os.path.splitext(entry)[0])
            if extract_archive(ap, d):
                for fap, fn, sz, ctx in gather(d):
                    if ctx:                    # 压缩包内子文件夹
                        cctx = classify_ctx(ctx)
                        if cctx in TEMPLATE_SLOTS:
                            cat = cctx
                        else:
                            ic = classify(fn)
                            cat = ic if ic != OTHER else cctx
                    else:                      # 压缩包内顶层文件 -> 按文件名
                        cat = classify(fn)
                    add(cat, fap, fn, sz)
        elif ext in DOCS:
            add(classify(entry), ap, entry, os.path.getsize(ap))
    # 写出（内容去重：同一申请人目录内 sha256 相同则只保留第一份）
    manifest = []
    out_ap = os.path.join(OUT, name)
    seen = set()
    tot_before = tot_after = dups = 0
    for cat in sorted(cat_files):
        items = cat_files[cat]
        tot_before += len(items)
        cdir = os.path.join(out_ap, cat)
        os.makedirs(cdir, exist_ok=True)
        kept = []
        for fap, fn, sz in items:
            if dedup:
                h = sha256_of(fap)
                if h in seen:
                    dups += 1
                    continue
                seen.add(h)
            dest = os.path.join(cdir, fn)
            base, ext = os.path.splitext(fn); i = 1
            while os.path.exists(dest):
                dest = os.path.join(cdir, f"{base}_{i}{ext}"); i += 1
            shutil.copy2(fap, dest)
            kept.append(fn)
            tot_after += 1
        names = "；".join(kept[:6]) + (" …" if len(kept) > 6 else "")
        flag = "  [按名归类]" if cat in dict(EXTRA).get(cat, []) or cat == OTHER else ""
        dupinfo = f"去重后{len(kept)}份(原{len(items)})" if (dedup and dups) else f"共{len(kept)}份"
        if not kept:
            manifest.append(f"  [{cat}] 全部为重复({len(items)}份)，已跳过")
            continue
        manifest.append(f"  [{cat}] {dupinfo}{flag}\n      {names}")
    manifest.insert(0, f"  [汇总] 候选{tot_before}份 → 写出{tot_after}份（去重{dups}份）")
    return manifest

if __name__ == "__main__":
    keep = sys.argv[1] if len(sys.argv) > 1 else "all"
    dedup = (sys.argv[2] != "nodedup") if len(sys.argv) > 2 else True
    # 验证去重：挑两个已知有跨子文件夹重复文件(同名副本)的文件夹
    trials = ["16129_项目经理", "14672_-02-08 14_13 申报007"]
    for t in trials:
        m = process_applicant(t, keep, dedup=dedup)
        print(f"\n===== {t} =====")
        print("\n".join(m) if m else "  (无)")
    print(f"\n[done] keep={keep} dedup={dedup}  输出: {OUT}")
