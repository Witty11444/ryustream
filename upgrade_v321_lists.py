import os
import re
import hashlib
import zipfile
from concurrent.futures import ThreadPoolExecutor

py_path = 'plugin.video.ryustream/default.py'
with open(py_path, 'r', encoding='utf-8') as f:
    py = f.read()

# แทนที่ฟังก์ชัน open_mdblist_watchlists เดิมด้วยศูนย์รวม Trakt + Simkl + MDBList แบบมี RAM Cache & Multi-Threading
unified_lists_code = '''    def open_mdblist_watchlists(self):
        if not hasattr(self, '_lists_cache'):
            self._lists_cache = dict()

        trakt_tok = ADDON.getSetting('trakt_token').strip()
        simkl_tok = ADDON.getSetting('simkl_token').strip()
        mdb_key = ADDON.getSetting('mdblist_apikey').strip()

        menu_choices = list()
        menu_actions = list()

        if trakt_tok:
            menu_choices.extend(['[Trakt] Watchlist (Movies)', '[Trakt] Watchlist (TV Shows)', '[Trakt] My Custom Lists'])
            menu_actions.extend([('trakt', 'watchlist_movies'), ('trakt', 'watchlist_shows'), ('trakt', 'custom_lists')])
        if simkl_tok:
            menu_choices.extend(['[Simkl] Plan to Watch (Anime)', '[Simkl] Plan to Watch (TV Shows)', '[Simkl] Plan to Watch (Movies)', '[Simkl] Currently Watching'])
            menu_actions.extend([('simkl', 'anime_ptw'), ('simkl', 'shows_ptw'), ('simkl', 'movies_ptw'), ('simkl', 'watching')])
        if mdb_key:
            menu_choices.append('[MDBList] Watchlist & Custom Lists')
            menu_actions.append(('mdblist', 'all'))

        if not menu_choices:
            xbmcgui.Dialog().notification('My Lists', 'Connect Trakt, Simkl, or MDBList in Debrid Cloud first!', xbmcgui.NOTIFICATION_WARNING, 4000)
            return

        menu_choices.append('[Clear Cache & Refresh Lists]')
        menu_actions.append(('refresh', 'clear'))

        idx = xbmcgui.Dialog().select('My Cloud Lists (Trakt • Simkl • MDBList)', menu_choices)
        if idx < 0:
            return

        provider, mode = menu_actions[idx]
        if provider == 'refresh':
            self._lists_cache.clear()
            xbmcgui.Dialog().notification('My Lists', 'List cache cleared!', xbmcgui.NOTIFICATION_INFO, 2000)
            return

        cache_key = f"{provider}_{mode}"
        if cache_key in self._lists_cache and provider != 'mdblist' and mode != 'custom_lists':
            cached_items, title_label = self._lists_cache[cache_key]
            self._apply_list_to_row(cached_items, title_label)
            return

        pDlg = xbmcgui.DialogProgress()
        pDlg.create('RyuStream Cloud Lists', f'Fast-loading {menu_choices[idx]}...')
        pDlg.update(35)

        raw_entries = list()  # เก็บ tuple (tmdb_id, media_type, fallback_title)
        header_title = menu_choices[idx]

        try:
            # 1. TRAKT ENGINE
            if provider == 'trakt':
                t_headers = {'Content-Type': 'application/json', 'trakt-api-version': '2', 'trakt-api-key': TRAKT_CLIENT_ID, 'Authorization': f'Bearer {trakt_tok}'}
                s = chr(47)
                t_base = "https:" + s + s + "api." + "trakt.tv"
                if mode == 'watchlist_movies':
                    data = SESSION.get(f"{t_base}/sync/watchlist/movies", headers=t_headers, timeout=8).json()
                    for x in data:
                        m = x.get('movie', dict())
                        tid = m.get('ids', {}).get('tmdb')
                        if tid:
                            raw_entries.append((tid, 'movie', m.get('title', '')))
                elif mode == 'watchlist_shows':
                    data = SESSION.get(f"{t_base}/sync/watchlist/shows", headers=t_headers, timeout=8).json()
                    for x in data:
                        sh = x.get('show', dict())
                        tid = sh.get('ids', {}).get('tmdb')
                        if tid:
                            raw_entries.append((tid, 'tv', sh.get('title', '')))
                elif mode == 'custom_lists':
                    pDlg.close()
                    ulists = SESSION.get(f"{t_base}/users/me/lists", headers=t_headers, timeout=8).json()
                    if not ulists:
                        xbmcgui.Dialog().notification('Trakt', 'No custom lists found', xbmcgui.NOTIFICATION_INFO, 3000)
                        return
                    l_idx = xbmcgui.Dialog().select('Select Trakt Custom List', [u.get('name', 'List') for u in ulists])
                    if l_idx < 0:
                        return
                    slug = ulists[l_idx].get('ids', {}).get('slug')
                    header_title = f"Trakt: {ulists[l_idx].get('name')}"
                    pDlg.create('RyuStream Cloud Lists', f'Loading {header_title}...')
                    items_data = SESSION.get(f"{t_base}/users/me/lists/{slug}/items", headers=t_headers, timeout=8).json()
                    for x in items_data:
                        if 'movie' in x:
                            tid = x['movie'].get('ids', {}).get('tmdb')
                            if tid:
                                raw_entries.append((tid, 'movie', x['movie'].get('title', '')))
                        elif 'show' in x:
                            tid = x['show'].get('ids', {}).get('tmdb')
                            if tid:
                                raw_entries.append((tid, 'tv', x['show'].get('title', '')))

            # 2. SIMKL ENGINE
            elif provider == 'simkl':
                s = chr(47)
                s_base = "https:" + s + s + "api." + "simkl.com"
                s_headers = {'Authorization': f'Bearer {simkl_tok}', 'simkl-api-key': SIMKL_CLIENT_ID}
                ep_map = {
                    'anime_ptw': ('/sync/all-items/anime/plantowatch', 'anime', 'tv'),
                    'shows_ptw': ('/sync/all-items/shows/plantowatch', 'shows', 'tv'),
                    'movies_ptw': ('/sync/all-items/movies/plantowatch', 'movies', 'movie'),
                    'watching': ('/sync/all-items/watching', 'shows', 'tv')
                }
                ep, key_name, mt = ep_map[mode]
                data = SESSION.get(f"{s_base}{ep}", headers=s_headers, timeout=8).json()
                arr = data.get(key_name, list()) if isinstance(data, dict) else list()
                for x in arr:
                    obj = x.get('show') or x.get('movie') or dict()
                    tid = obj.get('ids', {}).get('tmdb')
                    if tid:
                        raw_entries.append((tid, mt, obj.get('title', '')))

            # 3. MDBLIST ENGINE
            elif provider == 'mdblist':
                pDlg.close()
                s = chr(47)
                m_base = "https:" + s + s + "mdblist.com" + s + "api"
                u_lists = SESSION.get(f"{m_base}/lists/user", params={'apikey': mdb_key}, timeout=8).json()
                if not isinstance(u_lists, list) or not u_lists:
                    xbmcgui.Dialog().notification('MDBList', 'No lists found on MDBList', xbmcgui.NOTIFICATION_INFO, 3000)
                    return
                l_idx = xbmcgui.Dialog().select('Select MDBList Watchlist / List', [f"{x.get('name')} ({x.get('items', 0)})" for x in u_lists])
                if l_idx < 0:
                    return
                lid = u_lists[l_idx].get('id')
                header_title = f"MDBList: {u_lists[l_idx].get('name')}"
                pDlg.create('RyuStream Cloud Lists', f'Loading {header_title}...')
                raw_items = SESSION.get(f"{m_base}/lists/{lid}/items", params={'apikey': mdb_key}, timeout=8).json()
                comb = (raw_items.get('movies', list()) if isinstance(raw_items, dict) else list()) + (raw_items.get('shows', list()) if isinstance(raw_items, dict) else list())
                for it in comb:
                    tid = it.get('id') or it.get('tmdb_id')
                    mt = 'tv' if it.get('mediatype') == 'show' else 'movie'
                    if tid:
                        raw_entries.append((tid, mt, it.get('title', '')))

            # ดึงรูปโปสเตอร์และ Fanart จาก TMDb แบบ Multi-Thread (พร้อมกัน 6 เรื่องต่อรอบ เร็วมาก ไม่ค้าง)
            pDlg.update(70, 'Fetching HD Posters in Parallel...')
            built_items = list()

            def fetch_tmdb_card(entry):
                tid, mt, f_title = entry
                try:
                    s = chr(47)
                    t_api = "https:" + s + s + "api." + "themoviedb.org" + s + "3" + s + mt + s + str(tid)
                    info = SESSION.get(t_api, params={'api_key': TMDB_KEY}, timeout=5).json()
                    title = info.get('title') or info.get('name') or f_title
                    poster = f"https:{s}{s}image.tmdb.org{s}t{s}p{s}w500{info['poster_path']}" if info.get('poster_path') else ''
                    fanart = f"https:{s}{s}image.tmdb.org{s}t{s}p{s}w1280{info['backdrop_path']}" if info.get('backdrop_path') else ''
                    li = xbmcgui.ListItem(label=title)
                    li.setProperty('tmdb_id', str(tid))
                    li.setProperty('media_type', mt)
                    li.setArt({'poster': poster, 'thumb': poster, 'fanart': fanart})
                    li.getVideoInfoTag().setTitle(title)
                    li.getVideoInfoTag().setPlot(info.get('overview', ''))
                    return li
                except Exception:
                    return None

            with ThreadPoolExecutor(max_workers=6) as ex:
                for card in ex.map(fetch_tmdb_card, raw_entries[:30]):
                    if card:
                        built_items.append(card)

            pDlg.close()
            if built_items:
                self._lists_cache[cache_key] = (built_items, header_title)
                self._apply_list_to_row(built_items, header_title)
            else:
                xbmcgui.Dialog().notification('My Lists', 'This list is currently empty', xbmcgui.NOTIFICATION_INFO, 3000)
        except Exception as e:
            pDlg.close()
            xbmcgui.Dialog().notification('Cloud Lists Error', str(e)[:55], xbmcgui.NOTIFICATION_ERROR, 3500)

    def _apply_list_to_row(self, items, title_label):
        self.getControl(201).setLabel(title_label)
        ctrl = self.getControl(1001)
        ctrl.reset()
        ctrl.addItems(items)
        self.setFocusId(1001)'''

py = re.sub(r'    def open_mdblist_watchlists\(self\):.*?(?=\n    def select_scraper_mode)', unified_lists_code + '\n', py, flags=re.DOTALL)

with open(py_path, 'w', encoding='utf-8', newline='\n') as f:
    f.write(py)

# อัปเดตเป็น v3.2.1 และแพ็กไฟล์ zip + addons.xml + md5
for path in ['plugin.video.ryustream/addon.xml', 'index.html', 'plugin.video.ryustream/resources/skins/Default/1080i/ryu_home.xml']:
    if os.path.exists(path):
        with open(path, 'r', encoding='utf-8') as f:
            c = f.read()
        c = c.replace('3.2.0', '3.2.1')
        with open(path, 'w', encoding='utf-8', newline='\n') as f:
            f.write(c)

for fn in os.listdir('plugin.video.ryustream'):
    if fn.endswith('.zip'):
        os.remove(os.path.join('plugin.video.ryustream', fn))

with zipfile.ZipFile('plugin.video.ryustream/plugin.video.ryustream-3.2.1.zip', 'w', zipfile.ZIP_DEFLATED) as zf:
    for root, dirs, files in os.walk('plugin.video.ryustream'):
        for file in files:
            if not file.endswith('.zip'):
                rel = os.path.relpath(os.path.join(root, file), '.').replace('\\', '/')
                zf.write(os.path.join(root, file), rel)

blocks = list()
for folder in ['repository.ryustream', 'plugin.video.ryustream']:
    with open(os.path.join(folder, 'addon.xml'), 'r', encoding='utf-8') as f:
        lines = [line for line in f.read().strip().splitlines() if not line.strip().startswith('<?xml')]
        blocks.append('\n'.join(lines))

full_addons = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<addons>\n' + '\n'.join(blocks) + '\n</addons>\n'
with open('addons.xml', 'w', encoding='utf-8', newline='\n') as f:
    f.write(full_addons)
with open('addons.xml.md5', 'w', encoding='utf-8', newline='\n') as f:
    f.write(hashlib.md5(full_addons.encode('utf-8')).hexdigest())

print("SUCCESS: Upgraded My Lists to full Trakt + Simkl + MDBList with RAM Cache & Threading (v3.2.1)!")
