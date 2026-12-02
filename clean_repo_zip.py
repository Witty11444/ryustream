import os
import hashlib
import zipfile

base_url = "https://" + "witty11444." + "github.io" + "/ryustream/"

# 1. ลบไฟล์ zip ของ repository เก่าทั้งหมด (ทั้งข้างนอกและข้างในโฟลเดอร์)
for root_dir in ['.', 'repository.ryustream']:
    if os.path.exists(root_dir):
        for fn in os.listdir(root_dir):
            if fn.startswith('repository.ryustream') and fn.endswith('.zip'):
                os.remove(os.path.join(root_dir, fn))

# 2. เขียน repository.ryustream/addon.xml (v1.0.4) แบบสะอาด
repo_xml = f'''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<addon id="repository.ryustream" name="RyuStream Repository" version="1.0.4" provider-name="RyuStream">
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

# 3. สร้าง addons.xml และ addons.xml.md5
blocks = list()
for folder in ['repository.ryustream', 'plugin.video.ryustream']:
    with open(os.path.join(folder, 'addon.xml'), 'r', encoding='utf-8') as f:
        lines = [line for line in f.read().strip().splitlines() if not line.strip().startswith('<?xml')]
        blocks.append('\n'.join(lines))

full_addons_xml = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<addons>\n' + '\n'.join(blocks) + '\n</addons>\n'
with open('addons.xml', 'w', encoding='utf-8', newline='\n') as f:
    f.write(full_addons_xml)

md5_val = hashlib.md5(full_addons_xml.encode('utf-8')).hexdigest()
with open('addons.xml.md5', 'w', encoding='utf-8', newline='\n') as f:
    f.write(md5_val)

# 4. แพ็ก repository.ryustream-1.0.4.zip โดยใช้เครื่องหมาย / มาตรฐานและไม่มีไฟล์ซ้อนข้างใน
with zipfile.ZipFile('repository.ryustream-1.0.4.zip', 'w', zipfile.ZIP_DEFLATED) as zf:
    for fn in ('addon.xml', 'icon.png'):
        src = os.path.join('repository.ryustream', fn)
        if os.path.exists(src):
            zf.write(src, f'repository.ryustream/{fn}')

print(f"SUCCESS: Created clean repository.ryustream-1.0.4.zip (MD5: {md5_val})!")
