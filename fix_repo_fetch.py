import os
import hashlib
import zipfile

base_url = "https://" + "witty11444." + "github.io" + "/ryustream/"

# 1. เขียนไฟล์ repository.ryustream/addon.xml ใหม่ให้ชี้ลิงก์ไปที่ GitHub Pages ของคุณโดยตรง 100%
repo_xml = f'''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<addon id="repository.ryustream" name="RyuStream Repository" version="1.0.1" provider-name="RyuStream">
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

with open('repository.ryustream/addon.xml', 'w', encoding='utf-8') as f:
    f.write(repo_xml.strip() + '\n')

# 2. รวมข้อมูลล่าสุดของทั้ง repository.ryustream (1.0.1) และ plugin.video.ryustream (1.0.2) ลงใน addons.xml
blocks = list()
for folder in ['repository.ryustream', 'plugin.video.ryustream']:
    ax_path = os.path.join(folder, 'addon.xml')
    with open(ax_path, 'r', encoding='utf-8') as f:
        lines = [line for line in f.read().strip().splitlines() if not line.strip().startswith('<?xml')]
        blocks.append('\n'.join(lines))

full_addons_xml = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<addons>\n' + '\n'.join(blocks) + '\n</addons>\n'
with open('addons.xml', 'w', encoding='utf-8') as f:
    f.write(full_addons_xml)

# 3. สร้างไฟล์ addons.xml.md5 จาก addons.xml ตัวใหม่นี้แบบ 100%
md5_val = hashlib.md5(full_addons_xml.encode('utf-8')).hexdigest()
with open('addons.xml.md5', 'w', encoding='utf-8') as f:
    f.write(md5_val)

# 4. ลบ repository zip เก่า แล้วแพ็ก repository.ryustream-1.0.1.zip ใหม่
for f_name in os.listdir('.'):
    if f_name.startswith('repository.ryustream') and f_name.endswith('.zip'):
        os.remove(f_name)

with zipfile.ZipFile('repository.ryustream-1.0.1.zip', 'w', zipfile.ZIP_DEFLATED) as zf:
    for root, dirs, files in os.walk('repository.ryustream'):
        for file in files:
            zf.write(os.path.join(root, file), os.path.relpath(os.path.join(root, file), '.'))

# 5. อัปเดตชื่อไฟล์ repository ใน index.html เป็น 1.0.1
if os.path.exists('index.html'):
    with open('index.html', 'r', encoding='utf-8') as f:
        html = f.read()
    html = html.replace('repository.ryustream-1.0.0.zip', 'repository.ryustream-1.0.1.zip')
    with open('index.html', 'w', encoding='utf-8') as f:
        f.write(html)

print(f"SUCCESS: Fixed Repository URLs & generated repository.ryustream-1.0.1.zip (MD5: {md5_val})!")
