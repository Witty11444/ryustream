import re

py_path = 'plugin.video.ryustream/default.py'
with open(py_path, 'r', encoding='utf-8') as f:
    py = f.read()

# 1. ลบโค้ด POV_SESSION ตัวเก่าที่พิมพ์ตกออกให้หมด
py = re.sub(r'from requests\.adapters import HTTPAdapter.*?def fetch_tmdb_details', 'def fetch_tmdb_details', py, flags=re.DOTALL)

# 2. ใส่โครงสร้าง Session + HTTPAdapter + Retry ที่สมบูรณ์ 100% แบบ BetterPOV
pov_clean = '''from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

POV_SESSION = requests.Session()
_retries = Retry(total=3, connect=3, read=3, status=3, status_forcelist=[429, 500, 502, 503, 504], backoff_factor=0.3)
POV_SESSION.mount('https://', HTTPAdapter(pool_maxsize=100, max_retries=_retries))

def fetch_tmdb(endpoint, extra_params=None):
    tmdb_key = get_tmdb_key()
    if not tmdb_key:
        return []
    lang_code = 'th-TH' if is_thai() else 'en-US'
    raw_key = f"pov_v228_{endpoint}_{lang_code}_{json.dumps(extra_params or {})}"
    cache_key = hashlib.md5(raw_key.encode()).hexdigest()

    cached = get_cache(cache_key)
    if cached is not None:
        return cached

    params = {'api_key': tmdb_key, 'language': lang_code}
    if extra_params:
        params.update(extra_params)

    try:
        url = f"https://themoviedb.org{endpoint}"
        response = POV_SESSION.get(url, params=params, timeout=10)
        if response.ok:
            results = response.json().get('results', [])
            if results:
                set_cache(cache_key, results)
            return results
        else:
            xbmcgui.Dialog().notification("TMDb Error", f"{response.reason} ({response.status_code})", xbmcgui.NOTIFICATION_ERROR, 6000)
            return []
    except Exception as e:
        xbmcgui.Dialog().notification("TMDb Error", str(e)[:80], xbmcgui.NOTIFICATION_ERROR, 6000)
        return []
'''

py = py.replace('def fetch_tmdb_details', pov_clean + '\ndef fetch_tmdb_details')

with open(py_path, 'w', encoding='utf-8') as f:
    f.write(py)

# 3. ขยับเวอร์ชันเป็น 2.2.8 ในทุกไฟล์
for path in ['plugin.video.ryustream/addon.xml', 'addons.xml', 'build_all.py', 'index.html']:
    with open(path, 'r', encoding='utf-8') as f:
        c = f.read()
    c = re.sub(r'2\.\d+\.\d+', '2.2.8', c)
    with open(path, 'w', encoding='utf-8') as f:
        f.write(c)

print("SUCCESS: Fixed POV HTTPAdapter syntax and bumped to v2.2.8!")
