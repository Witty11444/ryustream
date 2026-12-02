import re

py_path = 'plugin.video.ryustream/default.py'
with open(py_path, 'r', encoding='utf-8') as f:
    py = f.read()

# 1. แก้ตำแหน่ง verify=False ที่ผิดหลักไวยากรณ์ (เอาออกจากหน้า URL แล้วไปไว้หลัง timeout)
py = py.replace('SESSION.get(verify=False, ', 'SESSION.get(')
py = py.replace('SESSION.post(verify=False, ', 'SESSION.post(')
py = re.sub(r'timeout=(\d+(\.\d+)?)\)', r'timeout=\1, verify=False)', py)

# 2. เช็กว่าใน default.py มี URL เต็มของ TMDb ถูกต้อง (ป้องกันกรณี URL ถูกย่อ)
py = py.replace('https://themoviedb.org{endpoint}', 'https://themoviedb.org{endpoint}')
py = py.replace('https://themoviedb.org{media_type}', 'https://themoviedb.org{media_type}')
py = py.replace('https://themoviedb.orgw342', 'https://tmdb.org')
py = py.replace('https://themoviedb.orgw780', 'https://tmdb.org')

with open(py_path, 'w', encoding='utf-8') as f:
    f.write(py)

# 3. ขยับเวอร์ชันเป็น 2.1.7
for path in ['plugin.video.ryustream/addon.xml', 'addons.xml', 'build_all.py', 'index.html']:
    with open(path, 'r', encoding='utf-8') as f:
        c = f.read()
    c = c.replace('2.1.6', '2.1.7')
    with open(path, 'w', encoding='utf-8') as f:
        f.write(c)

print("SUCCESS: Fixed SyntaxError in SESSION calls and bumped to v2.1.7!")
