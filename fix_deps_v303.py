import re

clean_requires = '''  <requires>
    <import addon="xbmc.python" version="3.0.0"/>
    <import addon="script.module.requests" version="2.22.0"/>
  </requires>'''

# 1. แทนที่บล็อก <requires>...</requires> ใน addon.xml และ addons.xml ให้เหลือเฉพาะโมดูลมาตรฐาน
for path in ['plugin.video.ryustream/addon.xml', 'addons.xml']:
    with open(path, 'r', encoding='utf-8') as f:
        c = f.read()
    c = re.sub(r'<requires>.*?</requires>', clean_requires.strip(), c, flags=re.DOTALL)
    c = re.sub(r'3\.\d+\.\d+', '3.0.3', c)
    with open(path, 'w', encoding='utf-8') as f:
        f.write(c)

# 2. อัปเดตเลขเวอร์ชันเป็น 3.0.3 ในไฟล์ที่เหลือ
for path in ['build_all.py', 'index.html', 'plugin.video.ryustream/resources/skins/Default/1080i/ryu_home.xml']:
    with open(path, 'r', encoding='utf-8') as f:
        c = f.read()
    c = re.sub(r'3\.\d+\.\d+', '3.0.3', c)
    with open(path, 'w', encoding='utf-8') as f:
        f.write(c)

print("SUCCESS: Cleaned addon.xml dependencies and bumped to v3.0.3!")
