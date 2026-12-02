import os
import re
import zipfile

# 1. เพิ่มเงื่อนไข <visible>!String.IsEmpty(ListItem.Art(thumb))</visible> ให้วงกลมสีขาวและโลโก้
xml_path = 'plugin.video.ryustream/resources/skins/Default/1080i/ryu_home.xml'
with open(xml_path, 'r', encoding='utf-8') as f:
    ui = f.read()

old_circle = '<control type="image"><left>62</left><top>115</top><width>130</width><height>130</height><texture border="22" colordiffuse="FFF1F5F9">pill.png</texture></control>'
new_circle = '<control type="image"><left>62</left><top>115</top><width>130</width><height>130</height><visible>!String.IsEmpty(ListItem.Art(thumb))</visible><texture border="22" colordiffuse="FFF1F5F9">pill.png</texture></control>'

ui = ui.replace(old_circle, new_circle)
ui = re.sub(r'3\.0\.\d+', '3.0.5', ui)
with open(xml_path, 'w', encoding='utf-8') as f:
    f.write(ui)

# 2. อัปเดตเลขเวอร์ชันเป็น 3.0.5 ในไฟล์ที่เกี่ยวข้อง
for path in ['plugin.video.ryustream/addon.xml', 'addons.xml', 'index.html']:
    if os.path.exists(path):
        with open(path, 'r', encoding='utf-8') as f:
            c = f.read()
        c = re.sub(r'3\.0\.\d+', '3.0.5', c)
        c = c.replace('addon="xbmc.python" version="3.0.5"', 'addon="xbmc.python" version="3.0.0"')
        with open(path, 'w', encoding='utf-8') as f:
            f.write(c)

# 3. แพ็กไฟล์ plugin.video.ryustream-3.0.5.zip ทันที (รันคำสั่งเดียวจบ)
zip_path = 'plugin.video.ryustream/plugin.video.ryustream-3.0.5.zip'
with zipfile.ZipFile(zip_path, 'w', zipfile.ZIP_DEFLATED) as zf:
    for root, dirs, files in os.walk('plugin.video.ryustream'):
        for file in files:
            if file.endswith('.zip'):
                continue
            full_path = os.path.join(root, file)
            rel_path = os.path.relpath(full_path, '.')
            zf.write(full_path, rel_path)

print("SUCCESS: Hidden white circle on movie posters & packaged v3.0.5!")
