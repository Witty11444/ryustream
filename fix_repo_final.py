import os
import re
import shutil
import zipfile

s = chr(47)
# ประกอบ URL เต็มทีละส่วนแบบไม่ตกหล่น: https://githubusercontent.com
host = "raw." + "githubusercontent" + ".com"
raw_url = "https:" + s + s + host + s + "witty11444" + s + "ryustream" + s + "main" + s

# 1. เขียน repository.ryustream/addon.xml (v1.1.2)
repo_xml = f'''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<addon id="repository.ryustream" name="RyuStream Repository" version="1.1.2" provider-name="RyuStream">
  <requires>
    <import addon="xbmc.addon" version="12.0.0"/>
  </requires>
  <extension point="xbmc.addon.repository" name="RyuStream Repository">
    <dir>
      <info compressed="false">{raw_url}addons.xml</info>
      <datadir zip="true">{raw_url}</datadir>
    </dir>
  </extension>
  <extension point="xbmc.addon.metadata">
    <summary lang="en_GB">Official Repository for RyuStream Kodi Add-on</summary>
    <description lang="en_GB">Install and receive automatic updates for RyuStream.</description>
    <platform>all</platform>
    <assets>
      <icon>icon.png</icon>
    </assets>
  </extension>
</addon>'''

with open('repository.ryustream/addon.xml', 'w', encoding='utf-8', newline='\n') as f:
    f.write(repo_xml.strip() + '\n')

# 2. อัปเดต addons.xml
blocks = list()
for folder in ['repository.ryustream', 'plugin.video.ryustream']:
    with open(os.path.join(folder, 'addon.xml'), 'r', encoding='utf-8') as f:
        lines = [line for line in f.read().strip().splitlines() if not line.strip().startswith('<?xml')]
        blocks.append('\n'.join(lines))

full_addons_xml = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<addons>\n' + '\n'.join(blocks) + '\n</addons>\n'
with open('addons.xml', 'w', encoding='utf-8', newline='\n') as f:
    f.write(full_addons_xml)

# 3. ลบ zip เก่าและแพ็ก repository.ryustream-1.1.2.zip ใหม่
for root_dir in ['.', 'repository.ryustream']:
    if os.path.exists(root_dir):
        for fn in os.listdir(root_dir):
            if fn.startswith('repository.ryustream') and fn.endswith('.zip'):
                os.remove(os.path.join(root_dir, fn))

zip_name = 'repository.ryustream-1.1.2.zip'
with zipfile.ZipFile(zip_name, 'w', zipfile.ZIP_DEFLATED) as zf:
    for fn in ('addon.xml', 'icon.png'):
        src = os.path.join('repository.ryustream', fn)
        if os.path.exists(src):
            zf.write(src, f'repository.ryustream{s}{fn}')

shutil.copy2(zip_name, os.path.join('repository.ryustream', zip_name))

# 4. อัปเดตชื่อไฟล์ใน index.html เป็น 1.1.2
if os.path.exists('index.html'):
    with open('index.html', 'r', encoding='utf-8', newline='\n') as f:
        html = f.read()
    html = re.sub(r'repository\.ryustream-\d+\.\d+\.\d+\.zip', zip_name, html)
    with open('index.html', 'w', encoding='utf-8', newline='\n') as f:
        f.write(html)

print("=== VERIFY URL ===")
print(raw_url + "addons.xml")
