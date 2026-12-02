import re

WORKER_URL = "https://workers.dev"

py_path = 'plugin.video.ryustream/default.py'
with open(py_path, 'r', encoding='utf-8') as f:
    py = f.read()

# เปลี่ยนเส้นทาง TMDb API และรูปปกหนังทั้งหมดให้วิ่งผ่าน Cloudflare Worker
py = py.replace('https://themoviedb.org', f'{WORKER_URL}/3/')
py = py.replace('https://tmdb.org', f'{WORKER_URL}/3/')
py = py.replace('https://tmdb.org', f'{WORKER_URL}/t/p/')

with open(py_path, 'w', encoding='utf-8') as f:
    f.write(py)

# บังคับเปลี่ยนเลขเวอร์ชัน 2.1.x ทั้งหมดให้เป็น 2.2.0 ในทุกไฟล์
for path in ['plugin.video.ryustream/addon.xml', 'addons.xml', 'build_all.py', 'index.html']:
    with open(path, 'r', encoding='utf-8') as f:
        c = f.read()
    c = re.sub(r'2\.1\.\d+', '2.2.0', c)
    with open(path, 'w', encoding='utf-8') as f:
        f.write(c)

print("SUCCESS: Updated all files to v2.2.0 with Cloudflare Worker!")
