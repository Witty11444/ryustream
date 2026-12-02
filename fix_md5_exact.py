import os
import hashlib
import zipfile

user = "witty11444"
repo = "ryustream"
base_url = f"https://{user}.github.io/{repo}/"

# 1. เขียน repository.ryustream/addon.xml (v1.0.5) ให้ URL ถูกต้อง 100%
repo_xml = f'''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<addon id="repository.ryustream" name="RyuStream Repository" version="1.0.5" provider-name="RyuStream">
  <requires>
    <import addon="xbmc.addon" version="12.0.0"/>
  </requires>
  <extension point="xbmc.addon.repository" name="RyuStream Repository">
    <dir>
      <info compressed="false">{base_url}addons.xml</info>
      <checksum>{base_url}addons.xml.md5</checksum>
      <datadir zip="true">{base_url}</datadir>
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

# 2. สร้าง addons.xml ใหม่จากทั้ง repository.ryustream (1.0.5) และ plugin.video.ryustream (1.0.2)
blocks = list()
for folder in ['repository.ryustream', 'plugin.video.ryustream']:
    with open(os.path.join(folder, 'addon.xml'), 'r', encoding='utf-8') as f:
        lines = [line for line in f.read().strip().splitlines() if not line.strip().startswith('<?xml')]
        blocks.append('\n'.join(lines))

full_addons_xml = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<addons>\n' + '\n'.join(blocks) + '\n</addons>\n'
with open('addons.xml', 'w', encoding='utf-8', newline='\n') as f:
    f.write(full_addons_xml)

# 3. คำนวณค่า MD5 จากไฟล์ addons.xml ที่เพิ่งเขียนลงดิสก์จริงๆ
with open('addons.xml', 'rb') as f:
    md5_val = hashlib.md5(f.read()).hexdigest()

with open('addons.xml.md5', 'w', encoding='utf-8', newline='\n') as f:
    f.write(md5_val)

# 4. ลบ zip เก่าและสร้าง repository.ryustream-1.0.5.zip ใหม่
for fn in os.listdir('.'):
    if fn.startswith('repository.ryustream') and fn.endswith('.zip'):
        os.remove(fn)

with zipfile.ZipFile('repository.ryustream-1.0.5.zip', 'w', zipfile.ZIP_DEFLATED) as zf:
    for fn in ('addon.xml', 'icon.png'):
        src = os.path.join('repository.ryustream', fn)
        if os.path.exists(src):
            zf.write(src, f'repository.ryustream/{fn}')

# 5. อัปเดตชื่อไฟล์ใน index.html เป็น 1.0.5
with open('index.html', 'r', encoding='utf-8', newline='\n') as f:
    html = f.read()
for old_v in ('1.0.0', '1.0.1', '1.0.2', '1.0.3', '1.0.4'):
    html = html.replace(f'repository.ryustream-{old_v}.zip', 'repository.ryustream-1.0.5.zip')
with open('index.html', 'w', encoding='utf-8', newline='\n') as f:
    f.write(html)

print(f"SUCCESS: Built repository.ryustream-1.0.5.zip | URL: {base_url} | MD5: {md5_val}")
