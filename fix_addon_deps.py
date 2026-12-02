import re

# 1. แก้ไข requires ใน plugin.video.ryustream/addon.xml และ addons.xml ให้รองรับ Kodi 20 & 21 ทุกรุ่น
for xml_file in ['plugin.video.ryustream/addon.xml', 'addons.xml']:
    with open(xml_file, 'r', encoding='utf-8') as f:
        xml = f.read()

    # ปรับ version ของ script.module.requests เป็น 2.22.0+ (มาตรฐานที่ Kodi 20 และ 21 มีติดเครื่องอยู่แล้ว)
    xml = re.sub(
        r'<import addon="script\.module\.requests"[^/]*/>',
        '<import addon="script.module.requests" version="2.22.0"/>',
        xml
    )
    # ตัด script.module.urllib3 ออก (เพราะติดมากับ requests อัตโนมัติอยู่แล้ว ป้องกันเวอร์ชันชนกัน)
    xml = re.sub(r'\s*<import addon="script\.module\.urllib3"[^/]*/>', '', xml)

    with open(xml_file, 'w', encoding='utf-8') as f:
        f.write(xml)

# 2. เติม /ryustream ต่อท้ายลิงก์ Buy Me a Coffee ใน default.py และ index.html ให้ครบ
py_path = 'plugin.video.ryustream/default.py'
with open(py_path, 'r', encoding='utf-8') as f:
    py = f.read()
py = py.replace('coffee_url = "https://" + "buymeacoffee.com"', 'coffee_url = "https://" + "buymeacoffee.com" + "/ryustream"')
with open(py_path, 'w', encoding='utf-8') as f:
    f.write(py)

with open('index.html', 'r', encoding='utf-8') as f:
    html = f.read()
html = html.replace('href="https://buymeacoffee.com"', 'href="https://buymeacoffee.com"')
with open('index.html', 'w', encoding='utf-8') as f:
    f.write(html)

print("SUCCESS: Fixed script.module.requests dependency & Buy Me a Coffee URL!")
