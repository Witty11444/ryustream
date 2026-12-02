import os
import re
import ast
import hashlib
import zipfile
import xml.etree.ElementTree as ET

py_path = 'plugin.video.ryustream/default.py'
xml_path = 'plugin.video.ryustream/resources/skins/Default/1080i/ryu_home.xml'

with open(py_path, 'r', encoding='utf-8') as f:
    py = f.read()

# 1. ตรวจสอบไวยากรณ์ (Syntax) ของ default.py ด้วย ast.parse
try:
    ast.parse(py)
except SyntaxError as e:
    print(f"[ERROR] SyntaxError in default.py at line {e.lineno}: {e.msg}")
    lines = py.splitlines()
    start = max(0, e.lineno - 4)
    end = min(len(lines), e.lineno + 3)
    for i in range(start, end):
        print(f"Line {i+1}: {lines[i]}")
    raise SystemExit(1)

# 2. ตรวจสอบโครงสร้าง XML ของหน้าจอหลัก ryu_home.xml
with open(xml_path, 'r', encoding='utf-8') as f:
    ui = f.read()

try:
    ET.fromstring(ui)
except ET.ParseError as e:
    print(f"[ERROR] XML ParseError in ryu_home.xml: {e}")
    raise SystemExit(1)

# 3. อัปเดตเลขเวอร์ชันเป็น 3.2.9 และล็อก xbmc.python="3.0.0"
ui = re.sub(r'3\.2\.\d+', '3.2.9', ui)
with open(xml_path, 'w', encoding='utf-8', newline='\n') as f:
    f.write(ui)

for path in ['plugin.video.ryustream/addon.xml', 'index.html']:
    if os.path.exists(path):
        with open(path, 'r', encoding='utf-8') as f:
            c = f.read()
        c = re.sub(r'3\.2\.\d+', '3.2.9', c)
        c = re.sub(r'(<import\s+addon="xbmc\.python"[^>]*version=")[^"]+(")', r'\g<1>3.0.0\g<2>', c)
        with open(path, 'w', encoding='utf-8', newline='\n') as f:
            f.write(c)

# 4. แพ็กไฟล์ plugin.video.ryustream-3.2.9.zip ใหม่
for fn in os.listdir('plugin.video.ryustream'):
    if fn.endswith('.zip'):
        os.remove(os.path.join('plugin.video.ryustream', fn))

with zipfile.ZipFile('plugin.video.ryustream/plugin.video.ryustream-3.2.9.zip', 'w', zipfile.ZIP_DEFLATED) as zf:
    for root, dirs, files in os.walk('plugin.video.ryustream'):
        for file in files:
            if not file.endswith('.zip'):
                rel = os.path.relpath(os.path.join(root, file), '.').replace('\\', '/')
                zf.write(os.path.join(root, file), rel)

# 5. สร้าง addons.xml และ addons.xml.md5 ใหม่
blocks = list()
for folder in ['repository.ryustream', 'plugin.video.ryustream']:
    with open(os.path.join(folder, 'addon.xml'), 'r', encoding='utf-8') as f:
        lines = [line for line in f.read().strip().splitlines() if not line.strip().startswith('<?xml')]
        blocks.append('\n'.join(lines))

full_addons = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<addons>\n' + '\n'.join(blocks) + '\n</addons>\n'
ET.fromstring(full_addons)

with open('addons.xml', 'w', encoding='utf-8', newline='\n') as f:
    f.write(full_addons)

md5_hex = hashlib.md5(full_addons.encode('utf-8')).hexdigest()
with open('addons.xml.md5', 'w', encoding='utf-8', newline='\n') as f:
    f.write(md5_hex)

print(f"[SUCCESS] All checks passed! Built clean v3.2.9 (MD5: {md5_hex})")
