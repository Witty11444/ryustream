import re

py_path = 'plugin.video.ryustream/default.py'
with open(py_path, 'r', encoding='utf-8') as f:
    py = f.read()

# 1. ลบโค้ดดัดแปลงเก่า (xbmcvfs / Cinemeta / urllib) ออกทั้งหมด
py = re.sub(r'import urllib\.request\nimport ssl\n', '', py)
py = re.sub(r'def fetch_url_kodi\(url\):.*?def fetch_tmdb_details', 'def fetch_tmdb_details', py, flags=re.DOTALL)

# 2. สร้าง Session + HTTPAdapter + Retry แบบเดียวกับ BetterPOV (tmdb_api.pyc) 100%
pov_engine = '''from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

POV_SESSION = requests.Session()
_retries = Retry(total=3, connect=3, read=3, status=3, status_forcelist=[429, 500, 502, 503, 504], backoff_factor=0.3)
POV_SESSION.mount('https://', HTTPAdapter(pool_maxsize=100, max_retries=_retries))

def fetch_tmdb(endpoint, extra_params=None):
    tmdb_key = get_tmdb_key()
    if not tmdb_key:
        return []
    lang_code = 'th-TH' if is_thai() else 'en-US'
    raw_key = f"pov_v227_{endpoint}_{lang_code}_{json.dumps(extra_params or {})}"
    cache_key = hashlib.md5(raw_key.encode()).hexdigest()

    cached = get_cache(cache_key)
    if cached is not None:
        return cached

    params = {'api_key': tmdb_key, 'language': lang_code}
    if extra_params:
        params.update(extra_params)

    try:
        url = f"https://themoviedb.org{endpoint}"
        response = POV_SESSION.request('get', url, params=params, timeout=10)
        if response.ok:
            results = response.json().get('results', [])
            if results:
                set_cache(cache_key, results)
            return results
        else:
            xbmcgui.Dialog().notification("TMDb Error", f"{response.reason} ({response.status_code})", xbmcgui.NOTIFICATION_ERROR, 5000)
            return []
    except Exception as e:
        xbmcgui.Dialog().notification("TMDb Error", str(e), xbmcgui.NOTIFICATION_ERROR, 5000)
        return []
'''

py = py.replace('def fetch_tmdb_details', pov_engine + '\ndef fetch_tmdb_details')

# 3. คืนค่าลิงก์รูปปกมาตรฐานแบบเดียวกับ BetterPOV (https://image.tmdb.org/t/p/...)
py = re.sub(r'poster = item\.get\(\'direct_poster\'\).*?fanart = .*?\n',
            "            poster = f\"https://tmdb.org{item['poster_path']}\" if item.get('poster_path') else ''\n"
            "            fanart = f\"https://tmdb.org{item['backdrop_path']}\" if item.get('backdrop_path') else ''\n",
            py, flags=re.DOTALL)

with open(py_path, 'w', encoding='utf-8') as f:
    f.write(py)

# 4. ขยับเวอร์ชันเป็น 2.2.7 ในทุกไฟล์
for path in ['plugin.video.ryustream/addon.xml', 'addons.xml', 'build_all.py', 'index.html']:
    with open(path, 'r', encoding='utf-8') as f:
        c = f.read()
    c = re.sub(r'2\.\d+\.\d+', '2.2.7', c)
    with open(path, 'w', encoding='utf-8') as f:
        f.write(c)

print("SUCCESS: Applied BetterPOV HTTPAdapter & Retry engine (v2.2.7)!")
