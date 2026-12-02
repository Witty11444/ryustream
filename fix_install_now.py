import os
import re
import zipfile

# 1. เขียนไฟล์ plugin.video.ryustream/addon.xml ใหม่ให้ถูกต้อง 100% (xbmc.python ต้องเป็น 3.0.0)
addon_xml = '''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<addon id="plugin.video.ryustream" name="RyuStream" version="3.0.4" provider-name="RyuStream">
  <requires>
    <import addon="xbmc.python" version="3.0.0"/>
    <import addon="script.module.requests" version="2.22.0"/>
  </requires>
  <extension point="xbmc.python.pluginsource" library="default.py">
    <provides>video</provides>
  </extension>
  <extension point="xbmc.addon.metadata">
    <summary lang="en_GB">RyuStream - Lightweight Debrid &amp; Cloud Media Hub</summary>
    <description lang="en_GB">Fast, ultra-lightweight Kodi video addon with QR Device Auth, Internal Scrapers, and Multi-Debrid support.</description>
    <platform>all</platform>
    <assets>
      <icon>icon.png</icon>
      <fanart>fanart.jpg</fanart>
    </assets>
  </extension>
</addon>'''

with open('plugin.video.ryustream/addon.xml', 'w', encoding='utf-8') as f:
    f.write(addon_xml.strip() + '\n')

# 2. อัปเดตเลขเวอร์ชัน 3.0.4 ในหน้าจอ XML, addons.xml และ index.html
for path in ['addons.xml', 'index.html', 'plugin.video.ryustream/resources/skins/Default/1080i/ryu_home.xml']:
    if os.path.exists(path):
        with open(path, 'r', encoding='utf-8') as f:
            c = f.read()
        c = re.sub(r'3\.0\.\d+', '3.0.4', c)
        c = c.replace('addon="xbmc.python" version="3.0.4"', 'addon="xbmc.python" version="3.0.0"')
        with open(path, 'w', encoding='utf-8') as f:
            f.write(c)

# 3. แพ็กไฟล์ plugin.video.ryustream-3.0.4.zip โดยตรง (ป้องกัน build_all.py เขียนทับ)
zip_path = 'plugin.video.ryustream/plugin.video.ryustream-3.0.4.zip'
with zipfile.ZipFile(zip_path, 'w', zipfile.ZIP_DEFLATED) as zf:
    for root, dirs, files in os.walk('plugin.video.ryustream'):
        for file in files:
            if file.endswith('.zip'):
                continue
            full_path = os.path.join(root, file)
            rel_path = os.path.relpath(full_path, '.')
            zf.write(full_path, rel_path)

print("SUCCESS: Fixed xbmc.python=3.0.0 and packaged plugin.video.ryustream-3.0.4.zip!")
