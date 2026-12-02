import re

py_path = 'plugin.video.ryustream/default.py'
with open(py_path, 'r', encoding='utf-8') as f:
    py = f.read()

# 1. ลบโค้ด socket / urllib3 เก่าที่ทำให้เกิด Max retries ออกให้หมด
py = re.sub(r'import socket.*?urllib3_cn\.allowed_gai_family = allowed_gai_family', '', py, flags=re.DOTALL)
py = re.sub(r'import urllib3\nurllib3\.disable_warnings\(\)\n', '', py)

# 2. เพิ่ม import urllib.request และ ssl ที่ด้านบนสุด
if 'import urllib.request' not in py:
    py = 'import urllib.request\nimport ssl\n' + py

# 3. เขียนฟังก์ชัน fetch_tmdb ใหม่โดยใช้ urllib.request (ระบบเดียวกับที่ Kodi ใช้โหลดจาก GitHub)
urllib_fetch = '''def fetch_tmdb(endpoint, extra_params=None):
    raw_key = f"cm_v225_{endpoint}_{json.dumps(extra_params or {})}"
    cache_key = hashlib.md5(raw_key.encode()).hexdigest()
    cached = get_cache(cache_key)
    if cached is not None:
        return cached

    ctx = ssl._create_unverified_context()
    headers = {'User-Agent': 'Kodi/21.0 (Windows NT 10.0; Win64; x64)'}
    results = []

    try:
        if endpoint == 'search/multi' and extra_params and extra_params.get('query'):
            q = urllib.parse.quote(extra_params['query'])
            for m_type in ['movie', 'series']:
                url = f"https://strem.io{m_type}/top/search={q}.json"
                req = urllib.request.Request(url, headers=headers)
                with urllib.request.urlopen(req, context=ctx, timeout=10) as resp:
                    data = json.loads(resp.read().decode('utf-8'))
                    for item in data.get('metas', [])[:10]:
                        results.append({
                            'id': item.get('id', ''),
                            'media_type': 'tv' if m_type == 'series' else 'movie',
                            'title': item.get('name', ''),
                            'original_title': item.get('name', ''),
                            'release_date': str(item.get('releaseInfo', ''))[:4],
                            'vote_average': float(item.get('imdbRating') or 7.5),
                            'overview': item.get('description') or 'No overview available.',
                            'direct_poster': item.get('poster', ''),
                            'direct_fanart': item.get('background') or item.get('poster', '')
                        })
        else:
            cat_type = 'series' if 'tv' in endpoint else 'movie'
            url = f"https://strem.io{cat_type}/top.json"
            req = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(req, context=ctx, timeout=10) as resp:
                data = json.loads(resp.read().decode('utf-8'))
                for item in data.get('metas', [])[:25]:
                    results.append({
                        'id': item.get('id', ''),
                        'media_type': 'tv' if cat_type == 'series' else 'movie',
                        'title': item.get('name', ''),
                        'original_title': item.get('name', ''),
                        'release_date': str(item.get('releaseInfo', ''))[:4],
                        'vote_average': float(item.get('imdbRating') or 7.5),
                        'overview': item.get('description') or 'No overview available.',
                        'direct_poster': item.get('poster', ''),
                        'direct_fanart': item.get('background') or item.get('poster', '')
                    })
        if results:
            set_cache(cache_key, results)
    except Exception as e:
        xbmcgui.Dialog().notification("Fetch Error", str(e), xbmcgui.NOTIFICATION_ERROR, 6000)

    return results
'''

py = re.sub(r'def fetch_tmdb\(endpoint, extra_params=None\):.*?def fetch_tmdb_details', urllib_fetch + '\ndef fetch_tmdb_details', py, flags=re.DOTALL)

with open(py_path, 'w', encoding='utf-8') as f:
    f.write(py)

# 4. ขยับเวอร์ชันเป็น 2.2.5 ในทุกไฟล์
for path in ['plugin.video.ryustream/addon.xml', 'addons.xml', 'build_all.py', 'index.html']:
    with open(path, 'r', encoding='utf-8') as f:
        c = f.read()
    c = re.sub(r'2\.\d+\.\d+', '2.2.5', c)
    with open(path, 'w', encoding='utf-8') as f:
        f.write(c)

print("SUCCESS: Switched to native urllib + unverified SSL context (v2.2.5)!")
