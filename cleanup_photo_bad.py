# -*- coding: utf-8 -*-
"""清理误报证件照：对 extracted_all 下所有 6.纯白底证件照.* 做【人像特征】验证，
不满足的(纯色块/红章/超小/无肤色)标记可疑，删除可疑文件并输出清单。
【注意】申报书里的照片可能是白底/蓝底/红底/灰底/半身/大头都算，不要求白底。
关键判定: 尺寸>=60, 非纯实心, 非红章(整图红<0.7, 中央红<0.85), 中央有肤色(>1.5%)"""
import os, fitz, csv
from collections import deque

OUT_ROOT = r'D:\2024.2025\extracted_all'
PHOTO_PREFIX = "6.纯白底证件照"

def pix_metrics(pix):
    W, H = pix.width, pix.height
    if W < 30 or H < 30: return None
    s = pix.samples; nch = pix.n
    red_n = 0; white_n = 0; blue_n = 0; skin_n = 0; n = 0
    for y in range(0, H, 2):
        for x in range(0, W, 2):
            o = (y*W + x)*nch
            r_, g_, b_ = s[o], s[o+1], s[o+2]
            n += 1
            if r_ > 140 and g_ < 90 and b_ < 90: red_n += 1
            if r_ > 225 and g_ > 225 and b_ > 225: white_n += 1
            if b_ > 150 and b_ > r_+40: blue_n += 1
            if r_ > 70 and g_ > 35 and b_ > 15 and r_ > g_ and r_ > b_ and (r_-g_)>8 and (r_-b_)>10 and r_ < 250:
                skin_n += 1
    red_ratio = red_n / n; white_ratio = white_n / n; blue_ratio = blue_n / n; skin_ratio = skin_n / n
    cx0, cy0 = int(W*0.3), int(H*0.3)
    cx1, cy1 = int(W*0.7), int(H*0.7)
    c_n = 0; c_skin = 0; c_red = 0; c_content = 0
    for y in range(cy0, cy1, 2):
        for x in range(cx0, cx1, 2):
            o = (y*W + x)*nch
            r_, g_, b_ = s[o], s[o+1], s[o+2]
            c_n += 1
            if r_ > 70 and g_ > 35 and b_ > 15 and r_ > g_ and r_ > b_ and (r_-g_)>8 and (r_-b_)>10 and r_ < 250:
                c_skin += 1
            if r_ > 140 and g_ < 90 and b_ < 90: c_red += 1
            if not (r_ > 230 and g_ > 230 and b_ > 230): c_content += 1
    c_skin_ratio = c_skin / c_n if c_n else 0
    c_red_ratio = c_red / c_n if c_n else 0
    c_content_ratio = c_content / c_n if c_n else 0
    return dict(w=W, h=H, red=red_ratio, white=white_ratio, blue=blue_ratio, skin=skin_ratio,
                c_skin=c_skin_ratio, c_red=c_red_ratio, c_content=c_content_ratio)

def is_id_photo(m):
    if m is None: return False
    if m['w'] < 60 or m['h'] < 60: return False
    if m['red'] >= 0.70: return False
    if m['c_red'] >= 0.85: return False
    if not (0.05 <= m['c_content'] <= 0.98): return False
    if m['c_skin'] < 0.015: return False
    return True

if __name__ == "__main__":
    bad = []; good = 0
    for d in sorted(os.listdir(OUT_ROOT)):
        ap = os.path.join(OUT_ROOT, d)
        if not os.path.isdir(ap): continue
        for f in os.listdir(ap):
            if not f.startswith(PHOTO_PREFIX): continue
            fp = os.path.join(ap, f)
            try:
                doc = fitz.open(fp); pix = doc[0].get_pixmap(dpi=80); doc.close()
                m = pix_metrics(pix)
            except Exception as e:
                bad.append((d, f, f"read_err {e}"))
                continue
            if m is None:
                bad.append((d, f, "too_small<30"))
                continue
            if is_id_photo(m):
                good += 1
            else:
                reasons = []
                if m['w'] < 60 or m['h'] < 60: reasons.append(f"尺寸{m['w']}x{m['h']}<60")
                if m['red'] >= 0.70: reasons.append(f"整图红{m['red']*100:.0f}%(印章?)")
                if m['c_red'] >= 0.85: reasons.append(f"中央红{m['c_red']*100:.0f}%(印章?)")
                if m['c_content'] < 0.05: reasons.append(f"中央过空{m['c_content']*100:.0f}%")
                if m['c_content'] > 0.98: reasons.append(f"中央过实{m['c_content']*100:.0f}%")
                if m['c_skin'] < 0.015: reasons.append(f"无肤色{m['c_skin']*100:.2f}%")
                bad.append((d, f, ", ".join(reasons)))
    print(f"扫描完成: 合格={good} 可疑={len(bad)}")
    with open(os.path.join(OUT_ROOT, "photo_cleanup_scan.csv"), "w", newline="", encoding="utf-8-sig") as fo:
        w = csv.writer(fo); w.writerow(["目录", "文件", "原因"]); w.writerows(bad)
    print(f"可疑清单已写入 photo_cleanup_scan.csv (前30行):")
    for d, f, reason in bad[:30]:
        print(f"  {d[:36]:<38} {f[:28]:<30} {reason}")

