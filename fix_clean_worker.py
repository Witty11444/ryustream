import re

WORKER_URL = "https://workers.dev"

py_path = 'plugin.video.ryustream/default.py'
with open(py_path, 'r', encoding='utf-8') as f:
    py = f.read()

# 1. ลบโค้ด doh_getaddrinfo เก่าที่ค้างอยู่ออกให้หมด (ตัวการทำให้ Request เพี้ยน)
py = re.sub(r'_DNS_CACHE = \{\}.*?socket\.getaddrinfo = doh_getaddrinfo', '', py, flags=re.DOTALL)

# 2. เขียนฟังก์ชัน fetch_tmdb แบบคลีนๆ ยิงตรงไปที่ Worker โดยใช้ requests มาตรฐาน
clean_fetch = f'''def fetch_tmdb(endpoint, extra_params=None):
    tmdb_key = get_tmdb_key()
    if not tmdb_key:
        return []
    lang_code = 'th-TH' if is_thai() else 'en-US'
    raw_key = f"tmdb_v222_{{endpoint}}_{{lang_code}}_{{json.dumps(extra_params or {{}})}}"
    cache_key = hashlib.md5(raw_key.encode()).hexdigest()

    cached = get_cache(cache_key)
    if cached is not None:
        return cached

    params = {{'api_key': tmdb_key, 'language': lang_code}}
    if extra_params:
        params.update(extra_params)

    try:
        r = requests.get(f"{WORKER_URL}/3/{{endpoint}}", params=params, timeout=10, verify=False)
        if r.status_code != 200:
            xbmcgui.Dialog().notification("TMDb Status", f"HTTP {{r.status_code}}: {{r.text[:60]}}", xbmcgui.NOTIFICATION_ERROR, 6000)
            return []
        results = r.json().get('results', [])
        if results:
            set_cache(cache_key, results)
        return results
    except Exception as e:
        xbmcgui.Dialog().notification("Worker Error", str(e), xbmcgui.NOTIFICATION_ERROR, 6000)
        return []
'''

py = re.sub(r'def fetch_tmdb\(endpoint, extra_params=None\):.*?def fetch_tmdb_details', clean_fetch + '\ndef fetch_tmdb_details', py, flags=re.DOTALL)

with open(py_path, 'w', encoding='utf-8') as f:
    f.write(py)

# 3. ขยับเวอร์ชันเป็น 2.2.2 ในทุกไฟล์
for path in ['plugin.video.ryustream/addon.xml', 'addons.xml', 'build_all.py', 'index.html']:
    with open(path, 'r', encoding='utf-8') as f:
        c = f.read()
    c = re.sub(r'2\.\d+\.\d+', '2.2.2', c)
    with open(path, 'w', encoding='utf-8') as f:
        f.write(c)

print("SUCCESS: Cleaned old DNS hooks and bumped to v2.2.2!")
