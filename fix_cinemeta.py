import re

py_path = 'plugin.video.ryustream/default.py'
with open(py_path, 'r', encoding='utf-8') as f:
    py = f.read()

# 1. เปลี่ยนระบบดึงรายการหนัง/ซีรีส์และการค้นหาให้ใช้ Cinemeta API (ไม่โดนบล็อกในไทย 100% และไม่ต้องใช้คีย์)
cinemeta_fetch = '''def fetch_tmdb(endpoint, extra_params=None):
    raw_key = f"cm_v224_{endpoint}_{json.dumps(extra_params or {})}"
    cache_key = hashlib.md5(raw_key.encode()).hexdigest()
    cached = get_cache(cache_key)
    if cached is not None:
        return cached

    headers = {'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) Kodi/21.0'}
    results = []

    try:
        if endpoint == 'search/multi' and extra_params and extra_params.get('query'):
            q = urllib.parse.quote(extra_params['query'])
            for m_type in ['movie', 'series']:
                r = requests.get(f"https://strem.io{m_type}/top/search={q}.json", headers=headers, timeout=6).json()
                for item in r.get('metas', [])[:10]:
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
            r = requests.get(f"https://strem.io{cat_type}/top.json", headers=headers, timeout=6).json()
            for item in r.get('metas', [])[:25]:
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
        xbmcgui.Dialog().notification("Catalog Error", str(e), xbmcgui.NOTIFICATION_ERROR, 5000)

    return results
'''

py = re.sub(r'def fetch_tmdb\(endpoint, extra_params=None\):.*?def fetch_tmdb_details', cinemeta_fetch + '\ndef fetch_tmdb_details', py, flags=re.DOTALL)

# 2. อัปเดตการรับลิงก์รูปปกตรง (direct_poster / direct_fanart) และส่ง IMDb ID เข้า Debrid Cloud ทันที
old_art = """            poster = f"https://wsrv.nl{item['poster_path']}" if item.get('poster_path') else ''
            fanart = f"https://wsrv.nl{item['backdrop_path']}" if item.get('backdrop_path') else ''"""

new_art = """            poster = item.get('direct_poster') or (f"https://tmdb.org{item['poster_path']}" if item.get('poster_path') else '')
            fanart = item.get('direct_fanart') or (f"https://tmdb.org{item['backdrop_path']}" if item.get('backdrop_path') else '')"""

py = py.replace(old_art, new_art)

# 3. ให้ปุ่มกดเล่นส่ง IMDb ID (tt...) จาก Cinemeta ไปค้นหาซับ SubMaker ได้ทันทีโดยไม่ต้องรอ TMDb
old_click = """                if choice == 0:
                    detail = fetch_tmdb_details(tmdb_id, m_type) or {}
                    imdb_id = detail.get('external_ids', {}).get('imdb_id', '')
                    self.close()"""

new_click = """                if choice == 0:
                    imdb_id = tmdb_id if str(tmdb_id).startswith('tt') else ''
                    if not imdb_id:
                        detail = fetch_tmdb_details(tmdb_id, m_type) or {}
                        imdb_id = detail.get('external_ids', {}).get('imdb_id', '')
                    self.close()"""

py = py.replace(old_click, new_click)

with open(py_path, 'w', encoding='utf-8') as f:
    f.write(py)

# 4. ขยับเวอร์ชันเป็น 2.2.4 ในทุกไฟล์
for path in ['plugin.video.ryustream/addon.xml', 'addons.xml', 'build_all.py', 'index.html']:
    with open(path, 'r', encoding='utf-8') as f:
        c = f.read()
    c = re.sub(r'2\.\d+\.\d+', '2.2.4', c)
    with open(path, 'w', encoding='utf-8') as f:
        f.write(c)

print("SUCCESS: Switched catalog & search to Cinemeta CDN (v2.2.4)!")
