import os
import re
import hashlib
import zipfile

# 1. บังคับแก้เลขเวอร์ชันใน plugin.video.ryustream/addon.xml เป็น 3.2.3
p_xml = 'plugin.video.ryustream/addon.xml'
with open(p_xml, 'r', encoding='utf-8') as f:
    s = f.read()
s = re.sub(r'(<addon\s+id="plugin\.video\.ryustream"[^>]*version=")[^"]+(")', r'\g<1>3.2.3\g<2>', s)
with open(p_xml, 'w', encoding='utf-8', newline='\n') as f:
    f.write(s.strip() + '\n')

# 2. อัปเดตเวอร์ชันใน ryu_home.xml และ index.html เป็น 3.2.3
for path in ['index.html', 'plugin.video.ryustream/resources/skins/Default/1080i/ryu_home.xml']:
    if os.path.exists(path):
        with open(path, 'r', encoding='utf-8') as f:
            c = f.read()
        c = re.sub(r'3\.\d+\.\d+', '3.2.3', c)
        with open(path, 'w', encoding='utf-8', newline='\n') as f:
            f.write(c)

# 3. ลบ zip เก่าในโฟลเดอร์ plugin.video.ryustream แล้วแพ็ก plugin.video.ryustream-3.2.3.zip ใหม่
for fn in os.listdir('plugin.video.ryustream'):
    if fn.endswith('.zip'):
        os.remove(os.path.join('plugin.video.ryustream', fn))

with zipfile.ZipFile('plugin.video.ryustream/plugin.video.ryustream-3.2.3.zip', 'w', zipfile.ZIP_DEFLATED) as zf:
    for root, dirs, files in os.walk('plugin.video.ryustream'):
        for file in files:
            if not file.endswith('.zip'):
                rel = os.path.relpath(os.path.join(root, file), '.').replace('\\', '/')
                zf.write(os.path.join(root, file), rel)

# 4. สร้าง addons.xml และ addons.xml.md5 ใหม่จากไฟล์จริง (3.2.3)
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

print("SUCCESS! Forced v3.2.3 across all files. MD5:", md5_hex)
