import re

WORKER_URL = "https://workers.dev"

py_path = 'plugin.video.ryustream/default.py'
with open(py_path, 'r', encoding='utf-8') as f:
    py = f.read()

# 1. เปลี่ยนลิงก์รูปปกและ API ทั้งหมดในไฟล์ให้ชี้ไปที่ Worker 100%
py = py.replace('https://themoviedb.org', f'{WORKER_URL}/3/')
py = py.replace('https://tmdb.org', f'{WORKER_URL}/3/')
py = py.replace('https://tmdb.org', f'{WORKER_URL}/t/p/')

# 2. เขียนทับฟังก์ชัน fetch_tmdb ใหม่ทั้งหมด (ตัดโค้ดเก่าที่ขึ้นแจ้งเตือน ISP DNS ออก)
new_fetch_tmdb = f'''def fetch_tmdb(endpoint, extra_params=None):
    tmdb_key = get_tmdb_key()
    if not tmdb_key:
        return []
    lang_code = 'th-TH' if is_thai() else 'en-US'
    raw_key = f"tmdb_v221_{{endpoint}}_{{lang_code}}_{{json.dumps(extra_params or {{}})}}"
    cache_key = hashlib.md5(raw_key.encode()).hexdigest()

    cached = get_cache(cache_key)
    if cached is not None:
        return cached

    params = {{'api_key': tmdb_key, 'language': lang_code}}
    if extra_params:
        params.update(extra_params)

    try:
        headers = {{'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) Kodi/21.0'}}
        res = SESSION.get(f"{WORKER_URL}/3/{{endpoint}}", params=params, headers=headers, timeout=10, verify=False).json()
        results = res.get('results', [])
        if results:
            set_cache(cache_key, results)
        return results
    except Exception as e:
        xbmcgui.Dialog().notification("Worker Error", str(e), xbmcgui.NOTIFICATION_ERROR, 6000)
        return []
'''

py = re.sub(r'def fetch_tmdb\(endpoint, extra_params=None\):.*?def fetch_tmdb_details', new_fetch_tmdb + '\ndef fetch_tmdb_details', py, flags=re.DOTALL)

with open(py_path, 'w', encoding='utf-8') as f:
    f.write(py)

# 3. ขยับเวอร์ชันเป็น 2.2.1 ในทุกไฟล์
for path in ['plugin.video.ryustream/addon.xml', 'addons.xml', 'build_all.py', 'index.html']:
    with open(path, 'r', encoding='utf-8') as f:
        c = f.read()
    c = re.sub(r'2\.\d+\.\d+', '2.2.1', c)
    with open(path, 'w', encoding='utf-8') as f:
        f.write(c)

print("SUCCESS: Replaced fetch_tmdb with Cloudflare Worker v2.2.1!")
