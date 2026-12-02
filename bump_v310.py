import os
import re
import hashlib
import zipfile

# 1. อัปเดตเวอร์ชันใน plugin.video.ryustream/addon.xml, index.html และ ryu_home.xml เป็น 3.1.0
for path in ['plugin.video.ryustream/addon.xml', 'index.html', 'plugin.video.ryustream/resources/skins/Default/1080i/ryu_home.xml']:
    if os.path.exists(path):
        with open(path, 'r', encoding='utf-8', newline='\n') as f:
            c = f.read()
        c = re.sub(r'plugin\.video\.ryustream-\d+\.\d+\.\d+\.zip', 'plugin.video.ryustream-3.1.0.zip', c)
        c = c.replace('version="1.0.2"', 'version="3.1.0"').replace('v1.0.2', 'v3.1.0')
        c = c.replace('addon="xbmc.python" version="3.1.0"', 'addon="xbmc.python" version="3.0.0"')
        with open(path, 'w', encoding='utf-8', newline='\n') as f:
            f.write(c)

# 2. ลบ zip เก่าในโฟลเดอร์ plugin.video.ryustream แล้วแพ็ก plugin.video.ryustream-3.1.0.zip ใหม่
for fn in os.listdir('plugin.video.ryustream'):
    if fn.endswith('.zip'):
        os.remove(os.path.join('plugin.video.ryustream', fn))

with zipfile.ZipFile('plugin.video.ryustream/plugin.video.ryustream-3.1.0.zip', 'w', zipfile.ZIP_DEFLATED) as zf:
    for root, dirs, files in os.walk('plugin.video.ryustream'):
        for file in files:
            if not file.endswith('.zip'):
                rel = os.path.relpath(os.path.join(root, file), '.').replace('\\', '/')
                zf.write(os.path.join(root, file), rel)

# 3. สร้าง addons.xml และ addons.xml.md5 ใหม่ (v3.1.0)
blocks = list()
for folder in ['repository.ryustream', 'plugin.video.ryustream']:
    with open(os.path.join(folder, 'addon.xml'), 'r', encoding='utf-8') as f:
        lines = [line for line in f.read().strip().splitlines() if not line.strip().startswith('<?xml')]
        blocks.append('\n'.join(lines))

full_addons_xml = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<addons>\n' + '\n'.join(blocks) + '\n</addons>\n'
with open('addons.xml', 'w', encoding='utf-8', newline='\n') as f:
    f.write(full_addons_xml)

with open('addons.xml', 'rb') as f:
    md5_val = hashlib.md5(f.read()).hexdigest()
with open('addons.xml.md5', 'w', encoding='utf-8', newline='\n') as f:
    f.write(md5_val)

print(f"SUCCESS: Bumped RyuStream to v3.1.0 & generated addons.xml (MD5: {md5_val})!")
