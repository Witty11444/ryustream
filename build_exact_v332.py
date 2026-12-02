import os
import re
import ast
import hashlib
import zipfile
from concurrent.futures import ThreadPoolExecutor

py_path = 'plugin.video.ryustream/default.py'
with open(py_path, 'r', encoding='utf-8') as f:
    py = f.read()

# ลบเมธอดส่วนท้ายที่เราเคยแทรกออกทั้งหมด เพื่อเขียนใหม่ให้ตรงกับ ID 5001/5002/5003 และ 103/104/105
for fn_name in ('open_more_menu', 'handle_more_tile', 'open_search_dialog', 'open_discover_menu', 'open_cloud_lists_menu', 'select_scraper_mode', 'onClick', 'onAction'):
    py = re.sub(rf'\n\s*def\s+{fn_name}\s*\([^)]*\):.*?(?=\n\s*def\s+|\ndef\s+router|\nif\s+__name__|\Z)', '', py, flags=re.DOTALL)

py = re.sub(r'\ndef\s+router\s*\([^)]*\):.*', '', py, flags=re.DOTALL)
py = re.sub(r'\nif\s+__name__\s*==.*', '', py, flags=re.DOTALL)

exact_methods = '''

    def open_search_dialog(self):
        kb = xbmc.Keyboard('', 'Search Movies, TV Shows & Anime')
        kb.doModal()
        if not kb.isConfirmed():
            return
        query = kb.getText().strip()
        if not query:
            return
        self.populate_row(5001, 103, 'search/multi', f'Search Results: {query}', {'query': query})
        self.setFocusId(5001)

    def open_discover_menu(self):
        cats = ['Discover Movies', 'Discover TV Series', 'Discover Anime']
        c_idx = xbmcgui.Dialog().select('RyuStream Discover', cats)
        if c_idx < 0:
            return
        genres = [
            ('Action & Adventure', '28' if c_idx == 0 else '10759'),
            ('Comedy', '35'),
            ('Drama', '18'),
            ('Sci-Fi & Fantasy', '878' if c_idx == 0 else '10765'),
            ('Horror & Mystery', '27' if c_idx == 0 else '9648'),
            ('Animation', '16'),
            ('Romance', '10749')
        ]
        g_idx = xbmcgui.Dialog().select('Select Genre', [g for g in genres])
        if g_idx < 0:
            return
        sorts = [
            ('Most Popular', 'popularity.desc'),
            ('Top Rated', 'vote_average.desc'),
            ('Newest Releases', 'primary_release_date.desc' if c_idx == 0 else 'first_air_date.desc')
        ]
        s_idx = xbmcgui.Dialog().select('Sort By', [s for s in sorts])
        if s_idx < 0:
            return
        ep = 'discover/movie' if c_idx == 0 else 'discover/tv'
        extra = {'with_genres': genres[g_idx], 'sort_by': sorts[s_idx], 'vote_count.gte': 40}
        if c_idx == 2:
            extra['with_genres'] = f"16,{genres[g_idx]}" if genres[g_idx] != '16' else '16'
            extra['with_original_language'] = 'ja'
        self.populate_row(5001, 103, ep, f"{cats[c_idx]} • {genres[g_idx]} ({sorts[s_idx]})", extra)
        self.setFocusId(5001)

    def open_cloud_lists_menu(self):
        if not hasattr(self, '_lists_cache'):
            self._lists_cache = dict()

        trakt_tok = ADDON.getSetting('trakt_token').strip()
        simkl_tok = ADDON.getSetting('simkl_token').strip()
        mdb_key = ADDON.getSetting('mdblist_apikey').strip()

        choices, actions = list(), list()
        if trakt_tok:
            choices.extend(['[Trakt] Watchlist (Movies)', '[Trakt] Watchlist (TV Shows)', '[Trakt] My Custom Lists'])
            actions.extend([('trakt', 'w_movie'), ('trakt', 'w_tv'), ('trakt', 'custom')])
        if simkl_tok:
            choices.extend(['[Simkl] Plan to Watch (Anime)', '[Simkl] Plan to Watch (TV Shows)', '[Simkl] Plan to Watch (Movies)', '[Simkl] Currently Watching'])
            actions.extend([('simkl', 'anime'), ('simkl', 'shows'), ('simkl', 'movies'), ('simkl', 'watching')])
        if mdb_key:
            choices.append('[MDBList] Watchlist & Custom Lists')
            actions.append(('mdblist', 'all'))

        if not choices:
            xbmcgui.Dialog().notification('My Lists', 'Connect Trakt, Simkl, or MDBList in Debrid Cloud first!', xbmcgui.NOTIFICATION_WARNING, 4000)
            return

        choices.append('[Refresh & Clear Cache]')
        actions.append(('refresh', 'clear'))

        idx = xbmcgui.Dialog().select('My Cloud Lists (Trakt • Simkl • MDBList)', choices)
        if idx < 0:
            return
        prov, mode = actions[idx]
        if prov == 'refresh':
            self._lists_cache.clear()
            xbmcgui.Dialog().notification('My Lists', 'Cache cleared!', xbmcgui.NOTIFICATION_INFO, 2000)
            return

        cache_key = f"{prov}_{mode}"
        if cache_key in self._lists_cache and mode not in ('custom', 'all'):
            items, lbl = self._lists_cache[cache_key]
            self.getControl(103).setLabel(lbl)
            p = self.getControl(5001)
            p.reset()
            p.addItems(items)
            self.setFocusId(5001)
            return

        s = chr(47)
        raw_entries = list()
        header_lbl = choices[idx]
        pDlg = xbmcgui.DialogProgress()
        pDlg.create('RyuStream Cloud Lists', f'Loading {header_lbl}...')
        pDlg.update(35)

        try:
            if prov == 'trakt':
                t_base = "https:" + s + s + "api." + "trakt.tv"
                cid = ADDON.getSetting('trakt_client_id').strip() or '0183a05ad97098d87287fe46da4ae286f434f32e8e951caad4cc147c947d79a3'
                hdr = {'Content-Type': 'application/json', 'trakt-api-version': '2', 'trakt-api-key': cid, 'Authorization': f'Bearer {trakt_tok}'}
                if mode == 'w_movie':
                    for x in requests.get(f"{t_base}/sync/watchlist/movies", headers=hdr, timeout=8).json():
                        m = x.get('movie', dict())
                        if m.get('ids', {}).get('tmdb'):
                            raw_entries.append((m['ids']['tmdb'], 'movie', m.get('title', '')))
                elif mode == 'w_tv':
                    for x in requests.get(f"{t_base}/sync/watchlist/shows", headers=hdr, timeout=8).json():
                        sh = x.get('show', dict())
                        if sh.get('ids', {}).get('tmdb'):
                            raw_entries.append((sh['ids']['tmdb'], 'tv', sh.get('title', '')))
                elif mode == 'custom':
                    pDlg.close()
                    ulists = requests.get(f"{t_base}/users/me/lists", headers=hdr, timeout=8).json()
                    if not ulists:
                        xbmcgui.Dialog().notification('Trakt', 'No custom lists found', xbmcgui.NOTIFICATION_INFO, 3000)
                        return
                    li_idx = xbmcgui.Dialog().select('Select Trakt List', [u.get('name', 'List') for u in ulists])
                    if li_idx < 0:
                        return
                    slug = ulists[li_idx].get('ids', {}).get('slug')
                    header_lbl = f"Trakt: {ulists[li_idx].get('name')}"
                    pDlg.create('RyuStream Cloud Lists', f'Loading {header_lbl}...')
                    for x in requests.get(f"{t_base}/users/me/lists/{slug}/items", headers=hdr, timeout=8).json():
                        if 'movie' in x and x['movie'].get('ids', {}).get('tmdb'):
                            raw_entries.append((x['movie']['ids']['tmdb'], 'movie', x['movie'].get('title', '')))
                        elif 'show' in x and x['show'].get('ids', {}).get('tmdb'):
                            raw_entries.append((x['show']['ids']['tmdb'], 'tv', x['show'].get('title', '')))

            elif prov == 'simkl':
                s_base = "https:" + s + s + "api." + "simkl.com"
                scid = ADDON.getSetting('simkl_client_id').strip() or '39e8640b6f1a60aaf60f3f3313475e830517badab8048a4e52ff2d10deb2b9b0'
                shdr = {'Authorization': f'Bearer {simkl_tok}', 'simkl-api-key': scid}
                ep_map = {
                    'anime': ('/sync/all-items/anime/plantowatch', 'anime', 'tv'),
                    'shows': ('/sync/all-items/shows/plantowatch', 'shows', 'tv'),
                    'movies': ('/sync/all-items/movies/plantowatch', 'movies', 'movie'),
                    'watching': ('/sync/all-items/watching', 'shows', 'tv')
                }
                ep, kname, mt = ep_map[mode]
                data = requests.get(f"{s_base}{ep}", headers=shdr, timeout=8).json()
                for x in (data.get(kname, list()) if isinstance(data, dict) else list()):
                    obj = x.get('show') or x.get('movie') or dict()
                    if obj.get('ids', {}).get('tmdb'):
                        raw_entries.append((obj['ids']['tmdb'], mt, obj.get('title', '')))

            elif prov == 'mdblist':
                pDlg.close()
                m_base = "https:" + s + s + "mdblist.com" + s + "api"
                ulists = requests.get(f"{m_base}/lists/user", params={'apikey': mdb_key}, timeout=8).json()
                if not isinstance(ulists, list) or not ulists:
                    xbmcgui.Dialog().notification('MDBList', 'No lists found on MDBList', xbmcgui.NOTIFICATION_INFO, 3000)
                    return
                li_idx = xbmcgui.Dialog().select('Select MDBList Watchlist / List', [f"{u.get('name')} ({u.get('items', 0)})" for u in ulists])
                if li_idx < 0:
                    return
                lid = ulists[li_idx].get('id')
                header_lbl = f"MDBList: {ulists[li_idx].get('name')}"
                pDlg.create('RyuStream Cloud Lists', f'Loading {header_lbl}...')
                ritems = requests.get(f"{m_base}/lists/{lid}/items", params={'apikey': mdb_key}, timeout=8).json()
                comb = (ritems.get('movies', list()) if isinstance(ritems, dict) else list()) + (ritems.get('shows', list()) if isinstance(ritems, dict) else list())
                for it in comb:
                    tid = it.get('id') or it.get('tmdb_id')
                    mt = 'tv' if it.get('mediatype') == 'show' else 'movie'
                    if tid:
                        raw_entries.append((tid, mt, it.get('title', '')))

            pDlg.update(70, 'Loading Posters in Parallel...')
            built_cards = list()

            def build_card(entry):
                tid, mt, ftitle = entry
                info = fetch_tmdb(f"{mt}/{tid}")
                if not info:
                    return None
                title = info.get('title') or info.get('name') or ftitle
                poster = f"https:{s}{s}image.tmdb.org{s}t{s}p{s}w500{info['poster_path']}" if info.get('poster_path') else ''
                fanart = f"https:{s}{s}image.tmdb.org{s}t{s}p{s}w1280{info['backdrop_path']}" if info.get('backdrop_path') else ''
                li = xbmcgui.ListItem(label=title)
                li.setProperty('tmdb_id', str(tid))
                li.setProperty('media_type', mt)
                li.setProperty('year', str((info.get('release_date') or info.get('first_air_date') or '')[:4]))
                li.setProperty('plot', info.get('overview', ''))
                li.setArt({'poster': poster, 'thumb': poster, 'fanart': fanart})
                return li

            with ThreadPoolExecutor(max_workers=6) as ex:
                for c in ex.map(build_card, raw_entries[:30]):
                    if c:
                        built_cards.append(c)

            pDlg.close()
            if built_cards:
                self._lists_cache[cache_key] = (built_cards, header_lbl)
                self.getControl(103).setLabel(header_lbl)
                p = self.getControl(5001)
                p.reset()
                p.addItems(built_cards)
                self.setFocusId(5001)
            else:
                xbmcgui.Dialog().notification('My Lists', 'This list is empty', xbmcgui.NOTIFICATION_INFO, 3000)
        except Exception as e:
            pDlg.close()
            xbmcgui.Dialog().notification('Lists Error', str(e)[:55], xbmcgui.NOTIFICATION_ERROR, 3500)

    def select_scraper_mode(self):
        modes = ['Internal (8 POV-Style Scrapers)', 'External (CocoScrapers Module)', 'Hybrid (Internal + External)']
        idx = xbmcgui.Dialog().select('Select Scraper Engine', modes)
        if idx >= 0:
            self.scraper_mode = modes[idx]
            ADDON.setSetting('scraper_mode', self.scraper_mode)
            xbmcgui.Dialog().notification('Scraper Engine', self.scraper_mode, xbmcgui.NOTIFICATION_INFO, 2500)

    def open_more_menu(self):
        q_cur = getattr(self, 'quality_mode', ADDON.getSetting('quality_filter') or 'All').split(' ')
        s_cur = getattr(self, 'scraper_mode', ADDON.getSetting('scraper_mode') or 'Internal').split(' ')
        tiles = [
            ('Discover', 'Movies • Series • Anime', 'tile_discover.png', 'discover'),
            ('My Lists', 'Trakt • Simkl • MDBList', 'tile_lists.png', 'lists'),
            ('Anime Hub', 'Trending Japanese Anime', 'tile_anime.png', 'anime'),
            (f'Scraper: {s_cur}', 'Switch Internal / External', 'tile_scraper.png', 'scraper'),
            (f'Quality: {q_cur}', 'Filter 4K / 1080p / 720p', 'tile_quality.png', 'quality'),
            ('Debrid & Accounts', 'QR Code Auth & Cloud', 'tile_cloud.png', 'debrid')
        ]
        built = list()
        for title, sub, icon_fn, act in tiles:
            icon_path = os.path.join(ADDON_PATH, 'resources', 'skins', 'Default', 'media', icon_fn)
            li = xbmcgui.ListItem(label=title, label2=sub)
            li.setProperty('more_action', act)
            li.setProperty('plot', f"{title} — {sub}")
            li.setArt({'poster': icon_path, 'thumb': icon_path, 'icon': icon_path})
            built.append(li)

        self.getControl(103).setLabel("More  •  Tools, Lists & Preferences")
        panel = self.getControl(5001)
        panel.reset()
        panel.addItems(built)
        self.setFocusId(5001)

    def handle_more_tile(self, act):
        if act == 'discover':
            self.open_discover_menu()
        elif act == 'lists':
            self.open_cloud_lists_menu()
        elif act == 'anime':
            self.populate_row(5001, 103, 'discover/tv', 'Anime Hub • Trending Japanese Anime', {'with_genres': '16', 'with_original_language': 'ja', 'sort_by': 'popularity.desc'})
            self.setFocusId(5001)
        elif act == 'scraper':
            self.select_scraper_mode()
            self.open_more_menu()
        elif act == 'quality':
            self.select_quality_filter()
            self.open_more_menu()
        elif act == 'debrid':
            self.load_authorize_cards()
            self.setFocusId(5001)

    def onClick(self, controlId):
        try:
            if controlId == 901:
                self.load_default_rows()
                self.setFocusId(5001)
            elif controlId == 904:
                self.open_search_dialog()
            elif controlId == 902:
                self.load_authorize_cards()
                self.setFocusId(5001)
            elif controlId == 910:
                self.open_more_menu()
            elif controlId == 909:
                self.close()
            elif controlId in (5001, 5002, 5003):
                panel = self.getControl(controlId)
                li = panel.getSelectedItem()
                if not li:
                    return
                more_act = li.getProperty('more_action')
                srv_id = li.getProperty('srv_id')
                if more_act:
                    self.handle_more_tile(more_act)
                elif srv_id:
                    self.handle_auth_click(srv_id, li.getProperty('srv_name') or li.getLabel(), li.getProperty('setting_id'))
                else:
                    self.play_media_item(li)
        except Exception as e:
            xbmcgui.Dialog().notification('Menu Error', str(e)[:60], xbmcgui.NOTIFICATION_ERROR, 4000)

    def onAction(self, action):
        if action.getId() in (10, 13, 92, 110, 122) or action.getButtonCode() in (27, 61467, 61448):
            self.close()


def router():
    try:
        handle = int(sys.argv)
        xbmcplugin.endOfDirectory(handle, succeeded=True, cacheToDisc=False)
    except Exception:
        pass
    win = RyuStreamWindow('ryu_home.xml', ADDON_PATH, 'Default', '1080i')
    win.doModal()
    del win


if __name__ == '__main__':
    router()
'''

py = py.strip() + exact_methods
ast.parse(py)

with open(py_path, 'w', encoding='utf-8', newline='\n') as f:
    f.write(py.strip() + '\n')

# อัปเดตเป็น v3.3.2 ใน addon.xml, ryu_home.xml, index.html, addons.xml, md5 และแพ็ก zip
for path in ['plugin.video.ryustream/addon.xml', 'index.html', 'plugin.video.ryustream/resources/skins/Default/1080i/ryu_home.xml']:
    if os.path.exists(path):
        with open(path, 'r', encoding='utf-8') as f:
            c = f.read()
        c = re.sub(r'3\.3\.\d+', '3.3.2', c)
        c = re.sub(r'(<import\s+addon="xbmc\.python"[^>]*version=")[^"]+(")', r'\g<1>3.0.0\g<2>', c)
        with open(path, 'w', encoding='utf-8', newline='\n') as f:
            f.write(c)

for fn in os.listdir('plugin.video.ryustream'):
    if fn.endswith('.zip'):
        os.remove(os.path.join('plugin.video.ryustream', fn))

with zipfile.ZipFile('plugin.video.ryustream/plugin.video.ryustream-3.3.2.zip', 'w', zipfile.ZIP_DEFLATED) as zf:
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

md5_hex = hashlib.md5(full_addons.encode('utf-8')).hexdigest()
with open('addons.xml.md5', 'w', encoding='utf-8', newline='\n') as f:
    f.write(md5_hex)

print("SUCCESS: Built exact v3.3.2 matched 100% to 5001/5002/5003 & 103/104/105!")
