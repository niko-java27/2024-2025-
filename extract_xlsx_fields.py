# -*- coding: utf-8 -*-
"""从 xlsx 申报表提取结构化字段（QM 青年人才申请表 / HJ 二稿表）。

输出统一 JSON：基本信息 / 主要学历 / 工作经历 / 工作成果 / 技术专长 / 企业信息。
支持两种表格布局：
- 横向表头（QM）：表头行定义列名，后续每行一条记录
- 纵向键值对（HJ）：每行「字段名|值」交替
"""
import openpyxl
import re
import json
from datetime import datetime, date
from openpyxl.utils.datetime import from_excel


def cell_str(v):
    if v is None:
        return ""
    if isinstance(v, datetime):
        return v.strftime("%Y-%m-%d")
    if isinstance(v, date):
        return v.strftime("%Y-%m-%d")
    if isinstance(v, (int, float)):
        if 20000 < v < 80000:   # Excel 日期序列号
            try:
                return from_excel(v).strftime("%Y-%m-%d")
            except Exception:
                pass
        if isinstance(v, float) and v == int(v):
            return str(int(v))
        return str(v)
    return str(v).strip()


def clean_label(s):
    return re.sub(r"\s+", "", str(s or ""))


BASIC_MAP = [
    ("姓名", "name"), ("性别", "gender"), ("出生日期", "birth_date"),
    ("国籍地区", "nationality"), ("具体国籍", "nationality"),
    ("来源国家", "source_country"), ("出生国家", "birth_country"),
    ("家庭住址", "address"), ("证件类型", "id_type"), ("证件号码", "id_number"),
    ("电子邮件", "email"), ("电子邮箱", "email"), ("手机号", "phone"), ("联系电话", "phone"),
    ("参加工作时间", "work_start"), ("现工作单位", "current_org"),
    ("回国", "prev_org"), ("拟任职", "intended_position"), ("引进", "intended_position"),
    ("落地", "landing"), ("意向省", "landing"), ("落地省", "landing"),
    ("是否华裔", "is_huayi"), ("是否中国籍", "is_chinese"),
    ("有效证件姓", "id_surname"), ("有效证件名", "id_given_name"), ("曾用名", "former_name"),
]

SKIP_LABELS = ("填表须知", "申报书", "申报人信息", "申报单位", "联系人", "联系电话座机", "资料上传",
               "一、基本信息", "青年人才", "申报渠道", "是/否中国籍")


def extract_basic_kv(ws):
    kv = {}
    for row in ws.iter_rows():
        for left, right in ((0, 1), (3, 4)):
            if left >= len(row) or right >= len(row):
                continue
            lc = row[left].value
            if lc is None:
                continue
            label = clean_label(lc)
            if not label:
                continue
            if any(k in label for k in SKIP_LABELS):
                continue
            for kw, key in BASIC_MAP:
                if kw in label:
                    v = cell_str(row[right].value)
                    if v and v not in ("无", "None", "none", "0"):
                        kv.setdefault(key, v)
                    break
    return kv


# 横向表头列名映射（按优先级，先具体后宽泛）
COL_MAP = [
    ("起始时间", "start"), ("开始时间", "start"),
    ("终止时间", "end"), ("结束时间", "end"),
    ("所在国家", "country"),
    ("校（院）名称", "school"), ("校", "school"),
    ("专业", "major"),
    ("学位", "degree"),
    ("导师", "advisor"),
    ("工作单位", "org"),
    ("担任职务", "position"), ("职务", "position"),
    ("项目来源", "project"),
    ("职责", "duty"),
    ("项目成果", "result"),
    ("个人贡献", "contribution"),
    ("成果", "result"), ("业绩", "result"),
]


def _map_col(rec, col, v):
    for kw, key in COL_MAP:
        if kw in col:
            if key not in rec:
                rec[key] = v
            return


def extract_table(ws):
    """横向表头 or 纵向键值对。"""
    rows = list(ws.iter_rows())
    # 找表头行：含"起始时间/开始时间"
    for idx, row in enumerate(rows):
        cells = list(row)
        labels = [clean_label(c.value) for c in cells]
        if any(("起始时间" in l or "开始时间" in l) for l in labels):
            b = cells[1].value if len(cells) > 1 else None
            if isinstance(b, (datetime, date, int, float)):
                # B 列是值 → 纵向键值对
                return _extract_vertical(ws)
            else:
                return _extract_horizontal(ws, idx)
    return _extract_vertical(ws)


def _extract_horizontal(ws, header_idx):
    rows = list(ws.iter_rows())
    header = [clean_label(c.value) for c in rows[header_idx]]
    records = []
    for row in rows[header_idx + 1:]:
        rec = {}
        for j, c in enumerate(row):
            if j >= len(header) or not header[j]:
                continue
            v = cell_str(c.value)
            if not v:
                continue
            _map_col(rec, header[j], v)
        if any(rec.values()):
            records.append(rec)
    return records


def _extract_vertical(ws):
    records = []
    cur = {}
    def flush():
        if cur and any(cur.values()):
            records.append(dict(cur))
        cur.clear()
    for row in ws.iter_rows():
        cells = list(row)
        pairs = []
        for left, right in ((0, 1), (3, 4)):
            if left < len(cells) and right < len(cells) and cells[left].value is not None:
                label = clean_label(cells[left].value)
                if label:
                    pairs.append((label, cell_str(cells[right].value)))
        if not pairs:
            continue
        for label, v in pairs:
            if any(k in label for k in ("起始时间", "开始时间")):
                flush()
                cur["start"] = v
            elif any(k in label for k in ("终止时间", "结束时间")):
                cur["end"] = v
            elif "国家" in label:
                cur["country"] = v
            elif "校" in label or "院校" in label:
                cur["school"] = v
            elif "学位" in label:
                if "英文" in label:
                    cur.setdefault("degree_en", v)
                else:
                    cur.setdefault("degree", v)
            elif "专业" in label:
                cur["major"] = v
            elif "单位" in label:
                cur["org"] = v
            elif "职务" in label:
                if "英文" in label:
                    cur.setdefault("position_en", v)
                else:
                    cur.setdefault("position", v)
    flush()
    return records


def parse_xlsx(fp):
    wb = openpyxl.load_workbook(fp, data_only=True)
    sheets = wb.sheetnames
    result = {"基本信息": {}, "主要学历": [], "工作经历": [], "工作成果": [], "技术专长": "", "企业信息": {}, "sheets": sheets}

    for sn in sheets:
        ws = wb[sn]
        name = clean_label(sn)
        if "基本信息" in name:
            result["基本信息"].update(extract_basic_kv(ws))
        elif "学历" in name or "教育经历" in name:
            result["主要学历"].extend(extract_table(ws))
        elif "工作经历" in name:
            result["工作经历"].extend(extract_table(ws))
        elif "工作成果" in name or "业绩" in name:
            result["工作成果"].extend(extract_table(ws))
        elif "技术专长" in name or "专长" in name:
            texts = []
            for row in ws.iter_rows():
                for c in row:
                    v = cell_str(c.value)
                    if v and len(v) > 2 and len(clean_label(c.value)) > 30:
                        texts.append(v)
            result["技术专长"] = "\n".join(texts[:60])
        elif "企业" in name or "用人单位" in name:
            result["企业信息"].update(extract_basic_kv(ws))

    b = result["基本信息"]
    if not b.get("name"):
        surname = b.pop("id_surname", "")
        given = b.pop("id_given_name", "")
        if surname or given:
            b["name"] = f"{surname}{given}".strip()
    return result


if __name__ == "__main__":
    import sys
    for fp in sys.argv[1:]:
        try:
            print(json.dumps(parse_xlsx(fp), ensure_ascii=False, indent=2, default=str))
        except Exception as e:
            print(f"ERR {fp}: {type(e).__name__}: {e}")
