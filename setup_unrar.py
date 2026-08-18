# -*- coding: utf-8 -*-
"""从 unrarw64.exe SFX 中提取 unrar.exe 并实测解压 RAR5"""
import subprocess, os, shutil, sys

SEVENZA = r'D:\人才库资料\talent_extractor\tools\7z\x64\7za.exe'
src = r'C:/tmp/unrarw64.exe'
out = r'C:/tmp/unrar'
os.makedirs(out, exist_ok=True)

if os.path.exists(src):
    print('[1] unrarw64.exe 存在, 大小', os.path.getsize(src))
else:
    print('[1] 文件缺失, 需重新下载')
    sys.exit(1)

# 1. 7za 解 SFX 提取 unrar.exe
r = subprocess.run([SEVENZA, 'x', '-y', src, f'-o{out}'], capture_output=True, text=True, errors='ignore')
print('[2] 7za 解 SFX rc:', r.returncode)
tail = (r.stdout or '')[-300:]
print('    stdout 尾:', tail.replace('\n', ' | '))

def find_unrar(root):
    for d, _, fs in os.walk(root):
        for f in fs:
            if f.lower() == 'unrar.exe':
                return os.path.join(d, f)
    return None

unrar = find_unrar(out)
print('[3] 7za 提取的 unrar.exe:', unrar)

# 2. 若没解出来, 直接运行 SFX 自解压
if not unrar:
    print('[4] 尝试直接运行 SFX 自解压...')
    r2 = subprocess.run([src, '-y', f'-o{out}'], capture_output=True, text=True, errors='ignore')
    print('    SFX rc:', r2.returncode, '| out 尾:', (r2.stdout or '')[-300:].replace('\n', ' | '))
    unrar = find_unrar(out)
print('[5] 最终 unrar.exe:', unrar)

if unrar:
    tgt = r'C:/tmp/rartest'
    if os.path.isdir(tgt):
        shutil.rmtree(tgt)
    os.makedirs(tgt, exist_ok=True)
    arc = r'D:\2024.2025\part1\11053_科研人员\11053-肖知華.rar'
    print('[6] 实测解压 RAR5:', arc)
    rr = subprocess.run([unrar, 'x', '-y', arc, tgt + '/'], capture_output=True, text=True, errors='ignore')
    print('    unrar rc:', rr.returncode)
    print('    stdout 尾:', (rr.stdout or '')[-400:].replace('\n', ' | '))
    print('    stderr 尾:', (rr.stderr or '')[-200:].replace('\n', ' | '))
    cnt = sum(len(fs) for _, _, fs in os.walk(tgt))
    print('    解压文件数:', cnt)
    for root, _, fs in os.walk(tgt):
        for f in fs[:15]:
            print('      ', os.path.relpath(os.path.join(root, f), tgt))
