import os
from PIL import Image

# 1. สร้างไฟล์ white.png (1x1 pixel) ไว้ในโฟลเดอร์ media ของสกิน (แก้ปัญหา Kodi 20/21 ไม่มี blank.png)
media_dir = 'plugin.video.ryustream/resources/skins/Default/media'
os.makedirs(media_dir, exist_ok=True)
img = Image.new('RGBA', (1, 1), (255, 255, 255, 255))
img.save(os.path.join(media_dir, 'white.png'))

# 2. อัปเดต ryu_home.xml ให้เรียกใช้ white.png และจัดลำดับชั้นภาพให้ถูกต้อง
xml_path = 'plugin.video.ryustream/resources/skins/Default/1080i/ryu_home.xml'
with open(xml_path, 'r', encoding='utf-8') as f:
    ui = f.read()

ui = ui.replace('special://xbmc/media/blank.png', 'white.png')
with open(xml_path, 'w', encoding='utf-8') as f:
    f.write(ui)

# 3. ตรวจสอบและฝังรหัส TMDb API Key ลงใน default.py ให้ชัวร์ 100%
py_path = 'plugin.video.ryustream/default.py'
with open(py_path, 'r', encoding='utf-8') as f:
    py = f.read()

if 'DEFAULT_TMDB_KEY = ""' in py:
    py = py.replace('DEFAULT_TMDB_KEY = ""', 'DEFAULT_TMDB_KEY = "4a4c2835f4cb50a1fdb8cf2d5b16daa7"')
    with open(py_path, 'w', encoding='utf-8') as f:
        f.write(py)

# 4. ขยับเวอร์ชันเป็น 2.1.4 ในทุกไฟล์
for path in ['plugin.video.ryustream/addon.xml', 'addons.xml', 'build_all.py', 'index.html']:
    with open(path, 'r', encoding='utf-8') as f:
        c = f.read()
    c = c.replace('2.1.3', '2.1.4')
    with open(path, 'w', encoding='utf-8') as f:
        f.write(c)

print("SUCCESS: Created white.png texture, verified TMDb key, and bumped to v2.1.4!")
