import re

xml_path = 'plugin.video.ryustream/resources/skins/Default/1080i/ryu_home.xml'
with open(xml_path, 'r', encoding='utf-8') as f:
    ui = f.read()

# ลดการซูมจาก 115% เหลือ 106% และใช้ font13 ให้ดูพอดีตา
ui = ui.replace('end="115"', 'end="106"')
ui = ui.replace('<font>font14</font><align>center</align>', '<font>font13</font><align>center</align>')

with open(xml_path, 'w', encoding='utf-8') as f:
    f.write(ui)

for path in ['plugin.video.ryustream/addon.xml', 'addons.xml', 'build_all.py', 'index.html']:
    with open(path, 'r', encoding='utf-8') as f:
        c = f.read()
    c = re.sub(r'2\.\d+\.\d+', '2.7.8', c)
    with open(path, 'w', encoding='utf-8') as f:
        f.write(c)

print("SUCCESS: Adjusted top menu zoom to subtle 106% (v2.7.8)!")
