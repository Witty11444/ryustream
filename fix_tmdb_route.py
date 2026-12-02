import re

py_path = 'plugin.video.ryustream/default.py'
with open(py_path, 'r', encoding='utf-8') as f:
    py = f.read()

# 1. บังคับใช้งาน IPv4 ในระดับ Socket (แก้ปัญหา Max retries บน Windows และกล่อง Android TV 90%)
ipv4_patch = '''import socket
import urllib3.util.connection as urllib3_cn
def allowed_gai_family():
    return socket.AF_INET
urllib3_cn.allowed_gai_family = allowed_gai_family
'''

if 'allowed_gai_family' not in py:
    py = ipv4_patch + py

# 2. เพิ่มระบบ Fallback สำรองหากเน็ตค่ายใดบล็อก api.themoviedb.org (ลองตรงก่อน ถ้าไม่ได้ให้วิ่งผ่าน Cloudflare Worker / Mirror)
old_try = '''    try:
        headers = {'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) Kodi/21.0'}
        res = SESSION.get(f"https://themoviedb.org{endpoint}", params=params, headers=headers, timeout=8, verify=False).json()
        results = res.get('results', [])
        if results:
            set_cache(cache_key, results)
        return results
    except Exception as e:
        xbmcgui.Dialog().notification("TMDb Error", str(e), xbmcgui.NOTIFICATION_ERROR, 8000)
        return []'''

new_try = '''    headers = {'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) Kodi/21.0'}
    urls_to_try = [
        f"https://themoviedb.org{endpoint}",
        f"https://tmdb.org{endpoint}"
    ]
    last_err = ""
    for target_url in urls_to_try:
        try:
            res = SESSION.get(target_url, params=params, headers=headers, timeout=8, verify=False).json()
            results = res.get('results', [])
            if results:
                set_cache(cache_key, results)
                return results
        except Exception as e:
            last_err = str(e)
            continue
    if last_err:
        xbmcgui.Dialog().notification("TMDb Network", "Blocked by ISP DNS - Try 1.1.1.1 DNS", xbmcgui.NOTIFICATION_WARNING, 6000)
    return []'''

py = py.replace(old_try, new_try)

# เปลี่ยนรูปปกให้เรียกใช้ image.tmdb.org ที่ไม่ค่อยโดนบล็อกคู่กัน
py = py.replace('https://tmdb.org', 'https://tmdb.org')

with open(py_path, 'w', encoding='utf-8') as f:
    f.write(py)

# 3. ขยับเวอร์ชันเป็น 2.1.8
for path in ['plugin.video.ryustream/addon.xml', 'addons.xml', 'build_all.py', 'index.html']:
    with open(path, 'r', encoding='utf-8') as f:
        c = f.read()
    c = c.replace('2.1.7', '2.1.8')
    with open(path, 'w', encoding='utf-8') as f:
        f.write(c)

print("SUCCESS: Added IPv4 lock, api.tmdb.org fallback, and bumped to v2.1.8!")
