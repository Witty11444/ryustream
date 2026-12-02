import os
import shutil
import zipfile

base_url = "https://" + "witty11444." + "github.io" + "/ryustream/"

# 1. เขียน repository.ryustream/addon.xml (v1.0.6) โดยตัด <checksum> ออก (ไม่ให้ติดปัญหา MD5 เพี้ยนบน GitHub)
repo_xml = f'''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<addon id="repository.ryustream" name="RyuStream Repository" version="1.0.6" provider-name="RyuStream">
  <requires>
    <import addon="xbmc.addon" version="12.0.0"/>
  </requires>
  <extension point="xbmc.addon.repository" name="RyuStream Repository">
    <dir>
      <info compressed="false">{base_url}addons.xml</info>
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

# 2. สร้าง addons.xml ใหม่รวมทั้ง repository.ryustream (1.0.6) และ plugin.video.ryustream (1.0.2)
blocks = list()
for folder in ['repository.ryustream', 'plugin.video.ryustream']:
    with open(os.path.join(folder, 'addon.xml'), 'r', encoding='utf-8') as f:
        lines = [line for line in f.read().strip().splitlines() if not line.strip().startswith('<?xml')]
        blocks.append('\n'.join(lines))

full_addons_xml = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<addons>\n' + '\n'.join(blocks) + '\n</addons>\n'
with open('addons.xml', 'w', encoding='utf-8', newline='\n') as f:
    f.write(full_addons_xml)

# 3. ลบ zip ของ repository เก่าทั้งหมด แล้วสร้าง repository.ryustream-1.0.6.zip ใหม่ (ข้างในไม่มีไฟล์ zip ซ้อน)
for root_dir in ['.', 'repository.ryustream']:
    if os.path.exists(root_dir):
        for fn in os.listdir(root_dir):
            if fn.startswith('repository.ryustream') and fn.endswith('.zip'):
                os.remove(os.path.join(root_dir, fn))

zip_name = 'repository.ryustream-1.0.6.zip'
with zipfile.ZipFile(zip_name, 'w', zipfile.ZIP_DEFLATED) as zf:
    for fn in ('addon.xml', 'icon.png'):
        src = os.path.join('repository.ryustream', fn)
        if os.path.exists(src):
            zf.write(src, f'repository.ryustream/{fn}')

# คัดลอกไฟล์ zip ไปไว้ในโฟลเดอร์ repository.ryustream/ ด้วย (หลังจากบีบอัดเสร็จแล้ว เพื่อไม่ให้ซ้อนข้างใน zip)
shutil.copy2(zip_name, os.path.join('repository.ryustream', zip_name))

# 4. อัปเดตชื่อไฟล์ใน index.html เป็น 1.0.6
if os.path.exists('index.html'):
    with open('index.html', 'r', encoding='utf-8', newline='\n') as f:
        html = f.read()
    for old_v in ('1.0.0', '1.0.1', '1.0.2', '1.0.3', '1.0.4', '1.0.5'):
        html = html.replace(f'repository.ryustream-{old_v}.zip', zip_name)
    with open('index.html', 'w', encoding='utf-8', newline='\n') as f:
        f.write(html)

print("SUCCESS: Built repository.ryustream-1.0.6.zip (No-MD5 check + Dual path ready)!")
