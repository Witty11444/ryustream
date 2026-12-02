import os
import re
import ast
import hashlib
import zipfile

py_path = 'plugin.video.ryustream/default.py'
with open(py_path, 'r', encoding='utf-8') as f:
    py = f.read()

# หาชื่อคลาสหลักที่สืบทอดมาจาก WindowXML / WindowXMLDialog ใน default.py
m_cls = re.search(r'class\s+(\w+)\s*\(\s*xbmcgui\.WindowXML', py)
main_win_cls = m_cls.group(1) if m_cls else 'RyuStreamWindow'

# ลบส่วนท้ายไฟล์ที่อาจขาดหายตั้งแต่ if __name__ ลงไป แล้วเขียนใหม่ให้ครบสมบูรณ์
py = re.sub(r'\nif\s+__name__\s*==\s*[\'"]__main__[\'"]\s*:.*', '', py, flags=re.DOTALL)

# ตรวจสอบว่าในคลาสหลักมี def onAction ปิดท้ายคลาสหรือยัง
if '    def onAction(self, action):' not in py:
    py += '''

    def onAction(self, action):
        if action.getId() in (10, 13, 92, 110, 122) or action.getButtonCode() in (27, 61467, 61448):
            self.close()
'''

# กู้คืน def router() และจุดเริ่มต้นโปรแกรม (__main__) ให้สมบูรณ์ 100%
if 'def router(' not in py:
    py += f'''

def router():
    try:
        handle = int(sys.argv)
        xbmcplugin.endOfDirectory(handle, succeeded=True, cacheToDisc=False)
    except Exception:
        pass
    win = {main_win_cls}('ryu_home.xml', ADDON_PATH, 'Default', '1080i')
    win.doModal()
    del win

if __name__ == '__main__':
    router()
'''
else:
    py += '''

if __name__ == '__main__':
    router()
'''

# ตรวจสอบไวยากรณ์ (Syntax) ให้ผ่าน 100% ก่อนบันทึก
ast.parse(py)
with open(py_path, 'w', encoding='utf-8', newline='\n') as f:
    f.write(py.strip() + '\n')

# อัปเดตเวอร์ชันเป็น 3.3.0 ใน addon.xml, ryu_home.xml, index.html (ล็อก xbmc.python="3.0.0")
for path in ['plugin.video.ryustream/addon.xml', 'index.html', 'plugin.video.ryustream/resources/skins/Default/1080i/ryu_home.xml']:
    if os.path.exists(path):
        with open(path, 'r', encoding='utf-8') as f:
            c = f.read()
        c = re.sub(r'3\.\d+\.\d+', '3.3.0', c)
        c = re.sub(r'(<import\s+addon="xbmc\.python"[^>]*version=")[^"]+(")', r'\g<1>3.0.0\g<2>', c)
        with open(path, 'w', encoding='utf-8', newline='\n') as f:
            f.write(c)

# ลบ zip เก่าและแพ็ก plugin.video.ryustream-3.3.0.zip ใหม่
for fn in os.listdir('plugin.video.ryustream'):
    if fn.endswith('.zip'):
        os.remove(os.path.join('plugin.video.ryustream', fn))

with zipfile.ZipFile('plugin.video.ryustream/plugin.video.ryustream-3.3.0.zip', 'w', zipfile.ZIP_DEFLATED) as zf:
    for root, dirs, files in os.walk('plugin.video.ryustream'):
        for file in files:
            if not file.endswith('.zip'):
                rel = os.path.relpath(os.path.join(root, file), '.').replace('\\', '/')
                zf.write(os.path.join(root, file), rel)

# สร้าง addons.xml และ addons.xml.md5 ใหม่ (v3.3.0)
blocks = list()
for folder in ['repository.ryustream', 'plugin.video.ryustream']:
    with open(os.path.join(folder, 'addon.xml'), 'r', encoding='utf-8') as f:
        lines = [line for line in f.read().strip().splitlines() if not line.strip().startswith('<?xml')]
        blocks.append('\n'.join(lines))

full_addons = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<addons>\n' + '\n'.join(blocks) + '\n</addons>\n'
with open('addons.xml', 'w', encoding='utf-8', newline='\n') as f:
    f.write(full_addons)

md5_hex = hashlib.md5(full_addons.encode('utf-8')).hexdigest()
with open('addons.xml.md5', 'w', encoding='utf-8', newline='\n') as f:
    f.write(md5_hex)

print(f"SUCCESS: Restored router() for class '{main_win_cls}' & built clean v3.3.0 (MD5: {md5_hex})!")
