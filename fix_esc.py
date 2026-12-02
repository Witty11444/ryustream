import re

py_path = 'plugin.video.ryustream/default.py'
with open(py_path, 'r', encoding='utf-8') as f:
    py = f.read()

# เพิ่มการดักจับทั้ง Action ID และ Button Code (ESC / Backspace / Remote Back)
old_action = """    def onAction(self, action):
        if action.getId() in (10, 92, 110):
            self.close()"""

new_action = """    def onAction(self, action):
        act_id = action.getId()
        btn_code = action.getButtonCode()
        if act_id in (10, 13, 92, 110, 122) or btn_code in (27, 61467, 61448):
            self.close()
            return"""

py = py.replace(old_action, new_action)

with open(py_path, 'w', encoding='utf-8') as f:
    f.write(py)

# ขยับเวอร์ชันเป็น 2.4.1 เพื่อให้ Kodi โหลดไฟล์ใหม่ทับทันที
for path in ['plugin.video.ryustream/addon.xml', 'addons.xml', 'build_all.py', 'index.html']:
    with open(path, 'r', encoding='utf-8') as f:
        c = f.read()
    c = re.sub(r'2\.\d+\.\d+', '2.4.1', c)
    with open(path, 'w', encoding='utf-8') as f:
        f.write(c)

print("SUCCESS: Fixed ESC & Back button exit (v2.4.1)!")
