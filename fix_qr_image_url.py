import re

py_path = 'plugin.video.ryustream/default.py'
with open(py_path, 'r', encoding='utf-8') as f:
    py = f.read()

# 1. เติม Path เต็มของ QR Code API (/v1/create-qr-code/?size=320x320&data=) ให้ครบ
py = py.replace(
    'qr_img_url = "https://" + "api." + "qrserver.com" + urllib.parse.quote(qr_target_url)',
    'qr_img_url = "https://" + "api." + "qrserver.com" + "/v1/create-qr-code/?size=320x320&data=" + urllib.parse.quote(qr_target_url)'
)

# 2. เช็กความชัวร์ของลิงก์ Buy Me a Coffee ให้มี /ryustream ครบถ้วน
py = re.sub(
    r'coffee_url\s*=\s*.*',
    'coffee_url = "https://" + "buymeacoffee.com" + "/ryustream"',
    py
)

with open(py_path, 'w', encoding='utf-8') as f:
    f.write(py)

# 3. ขยับเวอร์ชันเป็น 3.0.1 ในทุกไฟล์
for path in ['plugin.video.ryustream/addon.xml', 'addons.xml', 'build_all.py', 'index.html', 'plugin.video.ryustream/resources/skins/Default/1080i/ryu_home.xml']:
    with open(path, 'r', encoding='utf-8') as f:
        c = f.read()
    c = re.sub(r'3\.\d+\.\d+', '3.0.1', c)
    with open(path, 'w', encoding='utf-8') as f:
        f.write(c)

print("SUCCESS: Fixed QR Code image URL for Buy Me a Coffee & all services (v3.0.1)!")
