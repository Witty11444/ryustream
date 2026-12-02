import os
import re
import ast
import hashlib
import zipfile

py_path = 'plugin.video.ryustream/default.py'
with open(py_path, 'r', encoding='utf-8') as f:
    py = f.read()

# ค้นหาชื่อคลาสหน้าจอหลักตัวจริงที่สืบทอดมาจาก WindowXML ใน default.py
classes = re.findall(r'class\s+(\w+)\s*\(\s*xbmcgui\.WindowXML', py)
if not classes:
    classes = re.findall(r'class\s+(\w+)\s*\(', py)
real_cls = classes[-1] if classes else 'RyuStreamWindow'

# แทนที่ RyuStreamWindow ใน router() ด้วยชื่อคลาสจริงที่เจอในไฟล์
py = py.replace("win = RyuStreamWindow('ryu_home.xml'", f"win = {real_cls}('ryu_home.xml'")

# เช็ก Syntax 100% ก่อนบันทึก
ast.parse(py)
with open(py_path, 'w', encoding='utf-8', newline='\n') as f:
    f.write(py)

# อัปเดตเวอร์ชันเป็น 3.3.4 ใน addon.xml, ryu_home.xml, index.html (ล็อก xbmc.python="3.0.0")
for path in ['plugin.video.ryustream/addon.xml', 'index.html', 'plugin.video.ryustream/resources/skins/Default/1080i/ryu_home.xml']:
    if os.path.exists(path):
        with open(path, 'r', encoding='utf-8') as f:
            c = f.read()
        c = re.sub(r'3\.3\.\d+', '3.3.4', c)
        c = re.sub(r'(<import\s+addon="xbmc\.python"[^>]*version=")[^"]+(")', r'\g<1>3.0.0\g<2>', c)
        with open(path, 'w', encoding='utf-8', newline='\n') as f:
            f.write(c)

# ลบ zip เก่าและแพ็ก plugin.video.ryustream-3.3.4.zip ใหม่
for fn in os.listdir('plugin.video.ryustream'):
    if fn.endswith('.zip'):
        os.remove(os.path.join('plugin.video.ryustream', fn))

with zipfile.ZipFile('plugin.video.ryustream/plugin.video.ryustream-3.3.4.zip', 'w', zipfile.ZIP_DEFLATED) as zf:
    for root, dirs, files in os.walk('plugin.video.ryustream'):
        for file in files:
            if not file.endswith('.zip'):
                rel = os.path.relpath(os.path.join(root, file), '.').replace('\\', '/')
                zf.write(os.path.join(root, file), rel)

# สร้าง addons.xml และ addons.xml.md5 ใหม่ (v3.3.4)
blocks = list()
for folder in ['repository.ryustream', 'plugin.video.ryustream']:
    with open(os.path.join(folder, 'addon.xml'), 'r', encoding='utf-8') as f:
        lines = [line for line in f.read().strip().splitlines() if not line.strip().startswith('<?xml')]
        blocks.append('\n'.join(lines))

full_addons = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<addons>\n' + '\n'.join(blocks) + '\n</addons>\n'
with open('addons.xml', 'w', encoding='utf-8', newline='\n') as f:
    f.write(full_addons)

md5_hex = hashlib.md5(full_addons.encode('utf-8')).hexdigest()
with open('addons.xml.md5', 'w', encoding='utf-8', newline='\n') as f:
    f.write(md5_hex)

print(f"SUCCESS: Matched real class '{real_cls}' & built v3.3.4 (MD5: {md5_hex})!")
