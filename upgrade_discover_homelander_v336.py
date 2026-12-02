import os
import re
import ast
import hashlib
import zipfile

py_path = 'plugin.video.ryustream/default.py'
with open(py_path, 'r', encoding='utf-8') as f:
    py = f.read()

homelander_discover_code = '''    def open_discover_menu(self):
        try:
            # หน้าเมนูหลักเรียงลงมาเหมือน Homelander / Fen
            main_menu = [
                'Movies',
                'TV Shows',
                'Anime'
            ]
            m_idx = xbmcgui.Dialog().select('Discover', main_menu)
            if m_idx < 0:
                return

            cat_name = main_menu[m_idx]
            sub_menu = [
                'Trending Today',
                'Most Popular',
                'Top Rated',
                'New Releases',
                'Genres',
                'Years'
            ]
            s_idx = xbmcgui.Dialog().select(f'Discover • {cat_name}', sub_menu)
            if s_idx < 0:
                return

            sub_name = sub_menu[s_idx]
            is_movie = (m_idx == 0)
            is_anime = (m_idx == 2)
            m_type = 'movie' if is_movie else 'tv'

            # 1. Trending Today
            if s_idx == 0:
                if is_anime:
                    self.populate_row(5001, 103, 'discover/tv', 'Anime • Trending Today', {'with_genres': '16', 'with_original_language': 'ja', 'sort_by': 'popularity.desc'})
                else:
                    self.populate_row(5001, 103, f'trending/{m_type}/day', f'{cat_name} • Trending Today')
                self.setFocusId(5001)
                return

            # 2. Most Popular / Top Rated / New Releases
            if s_idx in (1, 2, 3):
                sort_map = {
                    1: ('Most Popular', 'popularity.desc'),
                    2: ('Top Rated', 'vote_average.desc'),
                    3: ('New Releases', 'primary_release_date.desc' if is_movie else 'first_air_date.desc')
                }
                lbl, sort_val = sort_map[s_idx]
                params = {'sort_by': sort_val, 'vote_count.gte': 40}
                if is_anime:
                    params['with_genres'] = '16'
                    params['with_original_language'] = 'ja'
                self.populate_row(5001, 103, f'discover/{m_type}', f'{cat_name} • {lbl}', params)
                self.setFocusId(5001)
                return

            # 3. Genres (เรียงรายการแนวหนังลงมาให้เลือก)
            if s_idx == 4:
                genres = [
                    ('Action & Adventure', '28' if is_movie else '10759'),
                    ('Animation', '16'),
                    ('Comedy', '35'),
                    ('Crime', '80'),
                    ('Documentary', '99'),
                    ('Drama', '18'),
                    ('Family', '10751'),
                    ('Horror & Mystery', '27' if is_movie else '9648'),
                    ('Romance', '10749'),
                    ('Sci-Fi & Fantasy', '878' if is_movie else '10765'),
                    ('Thriller', '53' if is_movie else '10768')
                ]
                g_idx = xbmcgui.Dialog().select(f'{cat_name} • Genres', [g[0] for g in genres])
                if g_idx < 0:
                    return
                g_label, g_id = genres[g_idx]
                params = {'with_genres': g_id, 'sort_by': 'popularity.desc', 'vote_count.gte': 30}
                if is_anime:
                    params['with_genres'] = f'16,{g_id}' if g_id != '16' else '16'
                    params['with_original_language'] = 'ja'
                self.populate_row(5001, 103, f'discover/{m_type}', f'{cat_name} • {g_label}', params)
                self.setFocusId(5001)
                return

            # 4. Years (เรียงรายการปีลงมาให้เลือก)
            if s_idx == 5:
                years = ['2026', '2025', '2024', '2023', '2022', '2021', '2020', '2019', '2018', '2015']
                y_idx = xbmcgui.Dialog().select(f'{cat_name} • Years', years)
                if y_idx < 0:
                    return
                yr = years[y_idx]
                yr_key = 'primary_release_year' if is_movie else 'first_air_date_year'
                params = {yr_key: yr, 'sort_by': 'popularity.desc', 'vote_count.gte': 20}
                if is_anime:
                    params['with_genres'] = '16'
                    params['with_original_language'] = 'ja'
                self.populate_row(5001, 103, f'discover/{m_type}', f'{cat_name} • Year {yr}', params)
                self.setFocusId(5001)
                return

        except Exception as e:
            xbmcgui.Dialog().notification('Discover Error', str(e)[:60], xbmcgui.NOTIFICATION_ERROR, 4000)
'''

py = re.sub(r'    def open_discover_menu\(self\):.*?(?=\n    def open_cloud_lists_menu)', homelander_discover_code + '\n', py, flags=re.DOTALL)

ast.parse(py)
with open(py_path, 'w', encoding='utf-8', newline='\n') as f:
    f.write(py.strip() + '\n')

# อัปเดตเวอร์ชันเป็น 3.3.6 ใน addon.xml, ryu_home.xml, index.html (ล็อก xbmc.python="3.0.0")
for path in ['plugin.video.ryustream/addon.xml', 'index.html', 'plugin.video.ryustream/resources/skins/Default/1080i/ryu_home.xml']:
    if os.path.exists(path):
        with open(path, 'r', encoding='utf-8') as f:
            c = f.read()
        c = re.sub(r'3\.3\.\d+', '3.3.6', c)
        c = re.sub(r'(<import\s+addon="xbmc\.python"[^>]*version=")[^"]+(")', r'\g<1>3.0.0\g<2>', c)
        with open(path, 'w', encoding='utf-8', newline='\n') as f:
            f.write(c)

# แพ็ก plugin.video.ryustream-3.3.6.zip ใหม่
for fn in os.listdir('plugin.video.ryustream'):
    if fn.endswith('.zip'):
        os.remove(os.path.join('plugin.video.ryustream', fn))

with zipfile.ZipFile('plugin.video.ryustream/plugin.video.ryustream-3.3.6.zip', 'w', zipfile.ZIP_DEFLATED) as zf:
    for root, dirs, files in os.walk('plugin.video.ryustream'):
        for file in files:
            if not file.endswith('.zip'):
                rel = os.path.relpath(os.path.join(root, file), '.').replace('\\', '/')
                zf.write(os.path.join(root, file), rel)

# สร้าง addons.xml และ addons.xml.md5 ใหม่ (v3.3.6)
blocks = list()
for folder in ['repository.ryustream', 'plugin.video.ryustream']:
    with open(os.path.join(folder, 'addon.xml'), 'r', encoding='utf-8') as f:
        lines = [line for line in f.read().strip().splitlines() if not line.strip().startswith('<?xml')]
        blocks.append('\n'.join(lines))

full_addons = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<addons>\n' + '\n'.join(blocks) + '\n</addons>\n'
with open('addons.xml', 'w', encoding='utf-8', newline='\n') as f:
    f.write(full_addons)

md5_hex = hashlib.md5(full_addons.encode('utf-8')).hexdigest()
with open('addons.xml.md5', 'w', encoding='utf-8', newline='\n') as f:
    f.write(md5_hex)

print(f"SUCCESS: Built v3.3.6 with Homelander-style Discover Menu (MD5: {md5_hex})!")
