import os
import re
import shutil
import hashlib
import zipfile
import xml.etree.ElementTree as ET

s = chr(47)
raw_host = "raw." + "githubusercontent" + ".com"
raw_url = "https:" + s + s + raw_host + s + "Witty11444" + s + "ryustream" + s + "main" + s

# 1. เขียน repository.ryustream/addon.xml (v1.1.5) โดยมีทั้ง <info>, <checksum>, <datadir> ครบตามมาตรฐาน Kodi 20/21
repo_lines = [
    '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>',
    '<addon id="repository.ryustream" name="RyuStream Repository" version="1.1.5" provider-name="RyuStream">',
    '  <requires>',
    '    <import addon="xbmc.addon" version="12.0.0"/>',
    '  </requires>',
    '  <extension point="xbmc.addon.repository" name="RyuStream Repository">',
    '    <dir>',
    f'      <info compressed="false">{raw_url}addons.xml</info>',
    f'      <checksum>{raw_url}addons.xml.md5</checksum>',
    f'      <datadir zip="true">{raw_url}</datadir>',
    '    </dir>',
    '  </extension>',
    '  <extension point="xbmc.addon.metadata">',
    '    <summary lang="en_GB">Official Repository for RyuStream Kodi Add-on</summary>',
    '    <description lang="en_GB">Install and receive automatic updates for RyuStream.</description>',
    '    <platform>all</platform>',
    '    <assets>',
    '      <icon>icon.png</icon>',
    '    </assets>',
    '  </extension>',
    '</addon>'
]
repo_xml = '\n'.join(repo_lines)

with open('repository.ryustream/addon.xml', 'w', encoding='utf-8', newline='\n') as f:
    f.write(repo_xml + '\n')

# 2. สร้าง addons.xml (LF) และตรวจสอบความถูกต้องของ XML
blocks = list()
for folder in ['repository.ryustream', 'plugin.video.ryustream']:
    with open(os.path.join(folder, 'addon.xml'), 'r', encoding='utf-8') as f:
        lines = [line for line in f.read().strip().splitlines() if not line.strip().startswith('<?xml')]
        blocks.append('\n'.join(lines))

full_addons_xml = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<addons>\n' + '\n'.join(blocks) + '\n</addons>\n'
ET.fromstring(full_addons_xml)

with open('addons.xml', 'w', encoding='utf-8', newline='\n') as f:
    f.write(full_addons_xml)

# 3. สร้าง addons.xml.md5 จากข้อมูล byte จริงของ addons.xml (ไม่มี \n ต่อท้าย)
with open('addons.xml', 'rb') as f:
    md5_hash = hashlib.md5(f.read()).hexdigest()

with open('addons.xml.md5', 'w', encoding='utf-8', newline='\n') as f:
    f.write(md5_hash)

# 4. ลบ zip เก่าและแพ็ก repository.ryustream-1.1.5.zip ใหม่
for root_dir in ['.', 'repository.ryustream']:
    if os.path.exists(root_dir):
        for fn in os.listdir(root_dir):
            if fn.startswith('repository.ryustream') and fn.endswith('.zip'):
                os.remove(os.path.join(root_dir, fn))

zip_name = 'repository.ryustream-1.1.5.zip'
with zipfile.ZipFile(zip_name, 'w', zipfile.ZIP_DEFLATED) as zf:
    for fn in ('addon.xml', 'icon.png'):
        src = os.path.join('repository.ryustream', fn)
        if os.path.exists(src):
            zf.write(src, f'repository.ryustream{s}{fn}')

shutil.copy2(zip_name, os.path.join('repository.ryustream', zip_name))

# 5. อัปเดตชื่อไฟล์ใน index.html เป็น 1.1.5
if os.path.exists('index.html'):
    with open('index.html', 'r', encoding='utf-8', newline='\n') as f:
        html = f.read()
    html = re.sub(r'repository\.ryustream-\d+\.\d+\.\d+\.zip', zip_name, html)
    with open('index.html', 'w', encoding='utf-8', newline='\n') as f:
        f.write(html)

print("SUCCESS v1.1.5! MD5:", md5_hash)
print("Info URL:", raw_url + "addons.xml")
