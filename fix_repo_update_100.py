import os
import shutil
import hashlib
import zipfile

base_url = "https://github.io"

# 1. เขียน repository.ryustream/addon.xml (v1.0.3) แบบมาตรฐาน LF
repo_xml = f'''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<addon id="repository.ryustream" name="RyuStream Repository" version="1.0.3" provider-name="RyuStream">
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

# 2. รวมข้อมูลทั้ง repository.ryustream (1.0.3) และ plugin.video.ryustream (1.0.2) ลงใน addons.xml แบบ LF
blocks = list()
for folder in ['repository.ryustream', 'plugin.video.ryustream']:
    ax_path = os.path.join(folder, 'addon.xml')
    with open(ax_path, 'r', encoding='utf-8') as f:
        lines = [line for line in f.read().strip().splitlines() if not line.strip().startswith('<?xml')]
        blocks.append('\n'.join(lines))

full_addons_xml = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<addons>\n' + '\n'.join(blocks) + '\n</addons>\n'
with open('addons.xml', 'w', encoding='utf-8', newline='\n') as f:
    f.write(full_addons_xml)

# 3. คำนวณค่า MD5 จากไฟล์ addons.xml แบบ LF โดยตรง (ตรงกับ GitHub 100%)
md5_val = hashlib.md5(full_addons_xml.encode('utf-8')).hexdigest()
with open('addons.xml.md5', 'w', encoding='utf-8', newline='\n') as f:
    f.write(md5_val)

# 4. ลบไฟล์ repository zip เก่าทั้งหมด แล้วสร้าง repository.ryustream-1.0.3.zip ไว้ทั้งหน้าแรกและในโฟลเดอร์ย่อย
for root_dir in ['.', 'repository.ryustream']:
    for fn in os.listdir(root_dir):
        if fn.startswith('repository.ryustream') and fn.endswith('.zip'):
            os.remove(os.path.join(root_dir, fn))

zip_root = 'repository.ryustream-1.0.3.zip'
with zipfile.ZipFile(zip_root, 'w', zipfile.ZIP_DEFLATED) as zf:
    for root, dirs, files in os.walk('repository.ryustream'):
        for file in files:
            if not file.endswith('.zip'):
                zf.write(os.path.join(root, file), os.path.relpath(os.path.join(root, file), '.'))

# คัดลอกไปไว้ในโฟลเดอร์ repository.ryustream/ ด้วย เผื่อ Kodi สั่งอัปเดตตัว Repo เอง
shutil.copy2(zip_root, os.path.join('repository.ryustream', zip_root))

# 5. อัปเดตชื่อไฟล์ใน index.html เป็น 1.0.3
if os.path.exists('index.html'):
    with open('index.html', 'r', encoding='utf-8', newline='\n') as f:
        html = f.read()
    for old_v in ('1.0.0', '1.0.1', '1.0.2'):
        html = html.replace(f'repository.ryustream-{old_v}.zip', 'repository.ryustream-1.0.3.zip')
    with open('index.html', 'w', encoding='utf-8', newline='\n') as f:
        f.write(html)

print(f"SUCCESS: Built repository.ryustream-1.0.3.zip with LF-matched MD5 ({md5_val})!")
