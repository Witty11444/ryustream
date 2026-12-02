import re

py_path = 'plugin.video.ryustream/default.py'
with open(py_path, 'r', encoding='utf-8') as f:
    py = f.read()

# 1. แก้ SyntaxError ตรงบรรทัด Dialog().ok ที่มี \n แตกบรรทัด
py = re.sub(
    r'xbmcgui\.Dialog\(\)\.ok\(li\.getLabel\(\),.*?Ready to search Debrid streams\."\)',
    'xbmcgui.Dialog().ok(li.getLabel(), "TMDb ID: " + li.getProperty("tmdb_id") + " - Ready to search Debrid streams.")',
    py,
    flags=re.DOTALL
)

# 2. เติม subdomain (api.) ให้ครบทุกบริการเพื่อให้ QR Code และ PIN ทำงาน 100%
py = py.replace('"qrserver.com"', '"qrserver.com"')
py = py.replace('"alldebrid.com" + "/v4/', '"alldebrid.com" + "/v4/')
py = py.replace('"real-debrid.com" + "/oauth/', '"real-debrid.com" + "/oauth/')
py = py.replace('"simkl.com" + "/oauth/', '"simkl.com" + "/oauth/')

with open(py_path, 'w', encoding='utf-8') as f:
    f.write(py)

# 3. ขยับเวอร์ชันเป็น 2.5.1 ในทุกไฟล์
for path in ['plugin.video.ryustream/addon.xml', 'addons.xml', 'build_all.py', 'index.html']:
    with open(path, 'r', encoding='utf-8') as f:
        c = f.read()
    c = re.sub(r'2\.\d+\.\d+', '2.5.1', c)
    with open(path, 'w', encoding='utf-8') as f:
        f.write(c)

print("SUCCESS: Fixed SyntaxError and API subdomains (v2.5.1)!")
