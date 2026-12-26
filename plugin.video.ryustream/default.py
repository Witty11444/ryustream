import sys
import os
import json
import re
import time
import sqlite3
import hashlib
import base64
import threading
from concurrent.futures import ThreadPoolExecutor
import urllib.parse
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry
import xbmc
import xbmcgui
import xbmcplugin
import xbmcaddon
import xbmcvfs
ADDON = xbmcaddon.Addon()
ADDON_PATH = xbmcvfs.translatePath(ADDON.getAddonInfo('path'))
PROFILE_PATH = xbmcvfs.translatePath(ADDON.getAddonInfo('profile'))
MEDIA_PATH = os.path.join(ADDON_PATH, 'resources', 'media')
if not xbmcvfs.exists(PROFILE_PATH):
    xbmcvfs.mkdirs(PROFILE_PATH)
DB_PATH = os.path.join(PROFILE_PATH, 'ryustream_cache.db')
DB_LOCK = threading.Lock()
DEFAULT_TMDB_KEY = "4a4c2835f4cb50a1fdb8cf2d5b16daa7"
RD_CLIENT_ID = "X245A4XAIBGVM"
PM_CLIENT_ID = "888228107"
TRAKT_CLIENT_ID = "N2uItt-lTlCfWS_6U2j7JlH64nFMzP4AN_zvB1i7bX4"
SIMKL_CLIENT_ID = "39e8640b6f1a60aaf60f3f3313475e830517badab8048a4e52ff2d10deb2b9b0"
WETRAKR_CLIENT_ID = "8ac53de31ef0beb3aeaad25bd23cf7e6ce6ffee20869cb0f0cb65de8ae034da8"
MDBLIST_OAUTH_DEVICE_URL = 'https://api.mdblist.com/oauth/device-authorization/'
MDBLIST_OAUTH_TOKEN_URL = 'https://api.mdblist.com/oauth/token/'
MDBLIST_CLIENT_ID = "wljyp4BSg5RmRIfplIVZsWEIo8KmBZRY86LhqKR6"
SESSION = requests.Session()
_retries = Retry(total=3, connect=3, read=3, status=3, status_forcelist=(429, 500, 502, 503, 504), backoff_factor=0.3)
SESSION.mount('https://', HTTPAdapter(pool_maxsize=100, max_retries=_retries))
def get_tmdb_key():
    user_key = ADDON.getSetting('tmdb_apikey').strip()
    return user_key if user_key else DEFAULT_TMDB_KEY
def mdblist_request(method, endpoint, json_data=None, params=None, retry_auth=True):
    """Call MDBList with the OAuth token created by device authorization."""
    token = ADDON.getSetting('mdblist_token').strip()
    if not token:
        raise RuntimeError('Authorize MDBList with the QR code in Settings')
    request_params = dict(params or {})
    url = 'https://api.mdblist.com/' + endpoint.lstrip('/')
    headers = {'Authorization': f'Bearer {token}'}
    response = SESSION.request(method, url, headers=headers,
                               json=json_data, params=request_params, timeout=12)
    if response.status_code == 401 and retry_auth:
        refresh = ADDON.getSetting('mdblist_refresh').strip()
        client_id = (ADDON.getSetting('mdblist_client_id') or MDBLIST_CLIENT_ID).strip()
        if refresh and client_id:
            refreshed = SESSION.post(MDBLIST_OAUTH_TOKEN_URL, data={
                'grant_type': 'refresh_token', 'refresh_token': refresh, 'client_id': client_id
            }, timeout=12)
            if refreshed.status_code == 200:
                tokens = refreshed.json()
                ADDON.setSetting('mdblist_token', str(tokens.get('access_token') or ''))
                if tokens.get('refresh_token'):
                    ADDON.setSetting('mdblist_refresh', str(tokens['refresh_token']))
                return mdblist_request(method, endpoint, json_data, params, retry_auth=False)
    return response
LIST_SERVICE_ORDER = (
    ('mdblist', 'MDBList', 'mdblist_token'),
    ('trakt', 'Trakt', 'trakt_token'),
    ('simkl', 'Simkl', 'simkl_token'),
    ('wetrakr', 'WeTrakr', 'wetrakr_token'),
)
def is_list_service_authorized(service):
    """Only expose account actions when the user has actually connected that service."""
    token_setting = next((setting for key, _name, setting in LIST_SERVICE_ORDER if key == service), '')
    return bool(token_setting and ADDON.getSetting(token_setting).strip())
def get_trakt_client_id():
    """Use the user's Trakt app when configured, otherwise the bundled app ID."""
    return ADDON.getSetting('trakt_client_id').strip() or TRAKT_CLIENT_ID
def _mdblist_list_catalog(payload):
    """Normalize public and personal MDBList catalog responses to selectable list rows."""
    if isinstance(payload, list):
        rows = payload
    elif isinstance(payload, dict):
        rows = next((payload.get(key) for key in ('items', 'lists', 'liked', 'data', 'results')
                     if isinstance(payload.get(key), list)), [])
    else:
        rows = []
    normalized = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        ids = row.get('ids')
        list_id = row.get('id')
        if list_id in (None, '', 0, '0') and isinstance(ids, (list, tuple)):
            list_id = ids[0] if ids else None
        if list_id in (None, '', 0, '0'):
            continue
        item = dict(row)
        item['id'] = list_id
        normalized.append(item)
    return normalized
def _mdblist_media_kind(item, fallback=''):
    """Return movie/tv only when the MDBList row carries reliable type evidence."""
    if not isinstance(item, dict):
        return fallback
    for key in ('movie', 'show'):
        if isinstance(item.get(key), dict):
            return 'movie' if key == 'movie' else 'tv'
    ids = item.get('ids') if isinstance(item.get('ids'), dict) else {}
    value = str(item.get('mediatype') or item.get('media_type') or item.get('type') or '').strip().lower()
    if value in ('movie', 'movies', 'film'):
        return 'movie'
    if value in ('show', 'shows', 'tv', 'tvshow', 'tv_show', 'series', 'tv_series'):
        return 'tv'
    if value in ('episode', 'episodes'):
        return 'tv' if (item.get('show_tmdb') or item.get('show_id') or item.get('tvdb_id') or ids.get('tvdb')) else ''
    if item.get('tvdb_id') or ids.get('tvdb') or item.get('show_tmdb') or item.get('show_id'):
        return 'tv'
    # MDBList's typed buckets are authoritative when the unified row omits a discriminator.
    return fallback
def _mdblist_list_entries(payload, fallback_kind=''):
    """Normalize typed and unified MDBList list responses without guessing unknown rows."""
    rows = []
    unified = payload if isinstance(payload, list) else (payload.get('items') if isinstance(payload, dict) else None)
    if isinstance(unified, list) and unified:
        for item in unified:
            kind = _mdblist_media_kind(item, fallback_kind)
            if not kind:
                continue
            block = item.get('movie') if kind == 'movie' else item.get('show')
            block = block if isinstance(block, dict) else item
            ids = block.get('ids') if isinstance(block.get('ids'), dict) else {}
            tmdb_id = block.get('tmdb_id') or block.get('tmdb') or ids.get('tmdb') or item.get('tmdb_id') or item.get('id')
            if tmdb_id:
                rows.append((str(tmdb_id), kind, block.get('title') or item.get('title') or ''))
    # Prefer explicit buckets when present; they disambiguate rows even if a
    # unified response omitted its media-type field.
    if isinstance(payload, dict):
        for bucket, kind in (('movies', 'movie'), ('shows', 'tv')):
            for item in payload.get(bucket) or []:
                if not isinstance(item, dict):
                    continue
                block = item.get('movie' if kind == 'movie' else 'show')
                block = block if isinstance(block, dict) else item
                ids = block.get('ids') if isinstance(block.get('ids'), dict) else {}
                tmdb_id = block.get('tmdb_id') or block.get('tmdb') or ids.get('tmdb') or block.get('id')
                if tmdb_id:
                    rows.append((str(tmdb_id), kind, block.get('title') or item.get('title') or ''))
    # Dedupe MDBList payloads which expose the same row in both typed and unified forms.
    unique, seen = [], set()
    for row in rows:
        key = (row[0], row[1])
        if key not in seen:
            seen.add(key)
            unique.append(row)
    return unique
def _mdblist_watchlist_entries(payload, media_type):
    """Normalize MDBList watchlist responses, whose typed endpoint omits media type."""
    kind = 'movie' if media_type in ('movie', 'movies') else 'tv'
    rows = []
    if isinstance(payload, list):
        rows = payload
    elif isinstance(payload, dict):
        rows = next((payload.get(key) for key in ('items', 'results', 'watchlist', 'data')
                     if isinstance(payload.get(key), list)), None)
        if rows is None:
            bucket = 'movies' if kind == 'movie' else 'shows'
            rows = payload.get(bucket) if isinstance(payload.get(bucket), list) else []
    entries = []
    for row in rows or []:
        if not isinstance(row, dict):
            continue
        block = row.get('movie' if kind == 'movie' else 'show')
        block = block if isinstance(block, dict) else row
        ids = block.get('ids') if isinstance(block.get('ids'), dict) else {}
        tmdb_id = (block.get('tmdb_id') or block.get('tmdb') or ids.get('tmdb') or
                   row.get('tmdb_id') or row.get('tmdb'))
        if tmdb_id:
            entries.append((str(tmdb_id), kind, block.get('title') or row.get('title') or ''))
    return entries
def _mdblist_get_watchlist_entries(media_type):
    """Fetch all pages from the MDBList watchlist for one media type."""
    endpoint_type = 'movie' if media_type in ('movie', 'movies') else 'show'
    entries = []
    params = {'limit': 100, 'offset': 0}
    for _ in range(100):
        response = mdblist_request('GET', f'watchlist/items/{endpoint_type}', params=params)
        response.raise_for_status()
        payload = response.json()
        page = _mdblist_watchlist_entries(payload, endpoint_type)
        entries.extend(page)
        rows = payload if isinstance(payload, list) else None
        if isinstance(payload, dict):
            rows = next((payload.get(key) for key in ('items', 'results', 'watchlist', 'data')
                         if isinstance(payload.get(key), list)), None)
            if rows is None:
                rows = payload.get('movies' if endpoint_type == 'movie' else 'shows')
        page_count = len(rows) if isinstance(rows, list) else 0
        pagination = payload.get('pagination') if isinstance(payload, dict) else {}
        cursor = pagination.get('next_cursor') if isinstance(pagination, dict) else None
        has_more = pagination.get('has_more') if isinstance(pagination, dict) else None
        if cursor:
            params.pop('offset', None)
            params['cursor'] = cursor
            continue
        if has_more is False or page_count < int(params.get('limit', 100)):
            break
        params.pop('cursor', None)
        params['offset'] = int(params.get('offset', 0)) + int(params.get('limit', 100))
    return entries
def _mdblist_watchlist_contains(media_type, tmdb_id):
    """Return True/False for MDBList watchlist membership, or None on API failure."""
    try:
        entries = _mdblist_get_watchlist_entries(media_type)
        return any(entry[0] == str(tmdb_id) for entry in entries)
    except Exception as exc:
        xbmc.log(f'[RyuStream] MDBList watchlist status failed: {exc}', xbmc.LOGWARNING)
        return None
def init_db():
    with DB_LOCK:
        conn = sqlite3.connect(DB_PATH, timeout=15)
        c = conn.cursor()
        c.execute('CREATE TABLE IF NOT EXISTS cache (key TEXT PRIMARY KEY, data TEXT, expires INTEGER)')
        c.execute('CREATE TABLE IF NOT EXISTS watched_history (media_type TEXT NOT NULL, tmdb_id TEXT NOT NULL, watched_at INTEGER NOT NULL, PRIMARY KEY (media_type, tmdb_id))')
        c.execute('CREATE TABLE IF NOT EXISTS watched_episodes (tmdb_id TEXT NOT NULL, season_no INTEGER NOT NULL, episode_no INTEGER NOT NULL, watched_at INTEGER NOT NULL, PRIMARY KEY (tmdb_id, season_no, episode_no))')
        c.execute('CREATE TABLE IF NOT EXISTS playback_progress (media_type TEXT NOT NULL, tmdb_id TEXT NOT NULL, season INTEGER NOT NULL DEFAULT 0, episode INTEGER NOT NULL DEFAULT 0, resume_percent REAL NOT NULL DEFAULT 0, curr_time REAL NOT NULL DEFAULT 0, total_time REAL NOT NULL DEFAULT 0, updated_at INTEGER NOT NULL, PRIMARY KEY (media_type, tmdb_id, season, episode))')
        conn.commit()
        conn.close()
def get_cache(key):
    init_db()
    with DB_LOCK:
        conn = sqlite3.connect(DB_PATH, timeout=15)
        c = conn.cursor()
        c.execute('SELECT data, expires FROM cache WHERE key = ?', (key,))
        row = c.fetchone()
        conn.close()
    if row and row[1] > int(time.time()):
        return json.loads(row[0])
    return None
def set_cache(key, data, ttl=86400):
    init_db()
    with DB_LOCK:
        conn = sqlite3.connect(DB_PATH, timeout=15)
        c = conn.cursor()
        c.execute('REPLACE INTO cache (key, data, expires) VALUES (?, ?, ?)', (key, json.dumps(data), int(time.time()) + ttl))
        conn.commit()
        conn.close()
def get_opensubtitles_com(media_type, imdb_id, season=1, episode=1, release_name=''):
    if not imdb_id:
        return []
    api_key = ADDON.getSetting('os_apikey').strip()
    username = ADDON.getSetting('os_username').strip()
    password = ADDON.getSetting('os_password').strip()
    lang_mode = ADDON.getSetting('submaker_lang')

    if api_key and username and password:
        base_url = 'https://api.opensubtitles.com/api/v1'
        headers = {
            'Api-Key': api_key,
            'Content-Type': 'application/json',
            'Accept': 'application/json',
            'User-Agent': 'RyuStream v3.4.87'
        }
        try:
            login_res = SESSION.post(f'{base_url}/login', json={'username': username, 'password': password}, headers=headers, timeout=15)
            login_res.raise_for_status()
            token = login_res.json().get('token', '')
            if token:
                headers['Authorization'] = f'Bearer {token}'
                lang_map = {
                    '1': 'th', '2': 'en', '3': 'th,en', '4': 'ja', '5': 'ko',
                    '6': 'zh-cn,zh-tw', '7': 'es', '8': 'fr', '9': 'de',
                    '10': 'pt-pt,pt-br', '11': 'ru', '12': 'ar', '13': 'id', '14': 'vi', '15': 'hi'
                }
                langs = lang_map.get(lang_mode, 'th,en')
                imdb_num = re.sub(r'[^0-9]', '', str(imdb_id))
                params = {'imdb_id': int(imdb_num), 'languages': langs}
                if media_type == 'tv':
                    params['type'] = 'episode'
                    params['season_number'] = int(season)
                    params['episode_number'] = int(episode)
                else:
                    params['type'] = 'movie'
                if release_name:
                    params['query'] = release_name[:120]

                search_res = SESSION.get(f'{base_url}/subtitles', params=params, headers=headers, timeout=5)
                search_res.raise_for_status()
                items = search_res.json().get('data', [])
                if lang_mode == '3':
                    items.sort(key=lambda x: 0 if str(x.get('attributes', {}).get('language', '')).lower().startswith('th') else 1)

                subtitle_paths = []
                temp_dir = xbmcvfs.translatePath('special://temp')
                for idx, item in enumerate(items[:4]):
                    attrs = item.get('attributes', {})
                    files = attrs.get('files', [])
                    if not files:
                        continue
                    file_id = files[0].get('file_id')
                    lang_code = attrs.get('language', f'os{idx}')
                    if not file_id:
                        continue
                    dl_res = SESSION.post(f'{base_url}/download', json={'file_id': file_id}, headers=headers, timeout=15)
                    dl_res.raise_for_status()
                    dl_link = dl_res.json().get('link', '')
                    if not dl_link:
                        continue
                    srt_res = SESSION.get(dl_link, timeout=5)
                    srt_res.raise_for_status()
                    target = os.path.join(temp_dir, f'ryustream_os_api_{idx}_{lang_code}.srt')
                    fh = xbmcvfs.File(target, 'wb')
                    fh.write(srt_res.content)
                    fh.close()
                    subtitle_paths.append(target)
                _filtered_api = _ryu_filter_sub_paths(subtitle_paths, fallback_eng=True)
                if _filtered_api:
                    return _filtered_api
        except Exception as exc:
            xbmc.log(f'[RyuStream] OpenSubtitles API fallback to public: {exc}', xbmc.LOGWARNING)

    public_manifest = 'https://' + 'opensubtitles-v3.strem.io/manifest.json'
    xbmc.log(f'[RyuStream] Fetching OpenSubtitles Public for {imdb_id} S{season}E{episode}', xbmc.LOGINFO)
    _pub_subs = get_submaker_subtitles(public_manifest, media_type, imdb_id, season, episode, release_name)
    return _ryu_filter_sub_paths(_pub_subs, fallback_eng=True)

def get_submaker_subtitles(manifest_url, media_type, imdb_id, season=1, episode=1, release_name='', size_bytes=None, video_hash=''):
    """Download subtitle files from SubMaker ElfHosted: 1 match when submaker_lang matches, up to 3 fallback."""
    import time as _sub_time
    manifest_url = (manifest_url or '').strip()
    if not manifest_url or not imdb_id:
        return []
    parsed = urllib.parse.urlsplit(manifest_url)
    if parsed.scheme == 'stremio':
        parsed = parsed._replace(scheme='https')
    if parsed.scheme not in ('http', 'https') or not parsed.netloc:
        xbmc.log('[RyuStream] SubMaker URL must be an http(s) install/manifest URL', xbmc.LOGWARNING)
        return []
    base_path = parsed.path.rsplit('/manifest.json', 1)[0].rstrip('/')
    endpoint = urllib.parse.urlunsplit((parsed.scheme, parsed.netloc, base_path, '', '')).rstrip('/')
    content_type = 'series' if media_type == 'tv' else 'movie'
    resource_id = f'{imdb_id}:{int(season)}:{int(episode)}' if content_type == 'series' else imdb_id
    url = f'{endpoint}/subtitles/{content_type}/{urllib.parse.quote(resource_id, safe=":")}.json'
    params = {}
    if release_name:
        params['filename'] = release_name[:240]
    if size_bytes:
        params['videoSize'] = int(size_bytes)
    if video_hash:
        params['videoHash'] = str(video_hash).lower()
    try:
        response = SESSION.get(url, params=params, timeout=5)
        response.raise_for_status()
        subtitles = response.json().get('subtitles', [])
    except Exception as exc:
        xbmc.log(f'[RyuStream] SubMaker ElfHosted lookup failed: {exc}', xbmc.LOGWARNING)
        return []
    if not subtitles:
        xbmc.log('[RyuStream] SubMaker ElfHosted returned 0 subtitles for this title.', xbmc.LOGINFO)
        return []

    lang_mode = (ADDON.getSetting('submaker_lang') or '0').strip()
    lang_aliases = {
        '1': ('th', 'tha', 'thai'),
        '2': ('en', 'eng', 'english'),
        '3': ('th', 'tha', 'thai', 'en', 'eng', 'english'),
        '4': ('ja', 'jpn', 'japanese'),
        '5': ('ko', 'kor', 'korean'),
        '6': ('zh', 'chi', 'zho', 'chinese'),
        '7': ('es', 'spa', 'spanish'),
        '8': ('fr', 'fre', 'fra', 'french'),
        '9': ('de', 'ger', 'deu', 'german'),
    }

    def _sub_lang_text(s):
        return str(s.get('lang') or s.get('language') or s.get('id') or '').lower()

    matched_preferred_lang = False
    if lang_mode in lang_aliases:
        targets = lang_aliases[lang_mode]
        filtered = [s for s in subtitles if any(t in _sub_lang_text(s) for t in targets)]
        if filtered:
            filtered.sort(key=lambda s: next((i for i, t in enumerate(targets) if t in _sub_lang_text(s)), 99))
            subtitles = filtered
            matched_preferred_lang = True
    elif lang_mode and lang_mode != '0':
        custom_l = lang_mode.lower()
        filtered = [s for s in subtitles if custom_l in _sub_lang_text(s)]
        if filtered:
            subtitles = filtered
            matched_preferred_lang = True

    subtitle_paths = []
    temp_dir = xbmcvfs.translatePath('special://temp')
    max_subs_per_call = 1 if matched_preferred_lang else 3
    for index, subtitle in enumerate(subtitles[:max_subs_per_call]):
        subtitle_url = str(subtitle.get('url') or '')
        sub_parts = urllib.parse.urlsplit(subtitle_url)
        if sub_parts.scheme not in ('http', 'https') or not sub_parts.netloc:
            continue
        fmt = str(subtitle.get('format') or 'srt').lower()
        ext = fmt if fmt in ('srt', 'ass', 'ssa', 'vtt', 'sub') else 'srt'
        lang_tag = re.sub(r'[^a-zA-Z0-9_-]', '', str(subtitle.get('lang') or subtitle.get('language') or f'sub{index}'))[:15]
        target = os.path.join(temp_dir, f'ryustream_os_sub_{index}_{lang_tag}.{ext}')
        try:
            if index > 0:
                _sub_time.sleep(0.6)
            sub_response = SESSION.get(subtitle_url, timeout=5)
            sub_response.raise_for_status()
            content = sub_response.content
            if not content or len(content) > 8 * 1024 * 1024:
                continue
            preview_low = content[:512].decode('utf-8', errors='ignore').lower()
            if 'too many concurrent translations' in preview_low:
                xbmc.log('[RyuStream] SubMaker hit concurrent translation limit (3); stopping extra sub fetches.', xbmc.LOGWARNING)
                break
            file_handle = xbmcvfs.File(target, 'wb')
            file_handle.write(content)
            file_handle.close()
            subtitle_paths.append(target)
        except Exception as exc:
            xbmc.log(f'[RyuStream] SubMaker download failed: {exc}', xbmc.LOGWARNING)
    return subtitle_paths

def clear_db_cache(optimize=False):
    init_db()
    with DB_LOCK:
        conn = sqlite3.connect(DB_PATH, timeout=15)
        c = conn.cursor()
        c.execute('DELETE FROM cache')
        conn.commit()
        if optimize:
            c.execute('VACUUM')
        conn.close()
WATCHED_CACHE_TTL = 20 * 60
def clear_watched_cache(service=None):
    init_db()
    prefix = f'watched_tmdb_v1_{service}_' if service else 'watched_tmdb_v1_'
    with DB_LOCK:
        conn = sqlite3.connect(DB_PATH, timeout=15)
        conn.execute('DELETE FROM cache WHERE substr(key, 1, ?) = ?', (len(prefix), prefix))
        conn.commit()
        conn.close()

def _riyu_record_movie_watched(tmdb_id):
    tid = str(tmdb_id or "").strip()
    if not tid:
        return
    try:
        import sqlite3, time
        init_db()
        with DB_LOCK:
            conn = sqlite3.connect(DB_PATH, timeout=15)
            try:
                conn.execute("CREATE TABLE IF NOT EXISTS watched_movies (tmdb_id TEXT PRIMARY KEY, watched_at INTEGER NOT NULL)")
                now_ts = int(time.time())
                conn.execute("REPLACE INTO watched_movies (tmdb_id, watched_at) VALUES (?, ?)", (tid, now_ts))
                conn.execute("REPLACE INTO watched_history (media_type, tmdb_id, watched_at) VALUES (?, ?, ?)", ("movie", tid, now_ts))
                conn.commit()
            finally:
                conn.close()
            try:
                __import__("threading").Thread(target=_riyu_scrobble_worker, args=("movie", tid, 0, 0, now_ts), daemon=True).start()
            except Exception:
                xbmc.log('[RyuStream] scrobble_spawn_err_444: ' + __import__('traceback').format_exc(), xbmc.LOGWARNING)
    except Exception:
        pass

def get_local_watched_tmdb_ids(media_type):
    if media_type not in ('movie', 'tv'):
        return set()
    init_db()
    with DB_LOCK:
        conn = sqlite3.connect(DB_PATH, timeout=15)
        try:
            if media_type == 'movie':
                has_tbl = conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='watched_movies'").fetchone()
                if has_tbl:
                    m_rows = conn.execute('SELECT tmdb_id FROM watched_movies').fetchall()
                    if m_rows:
                        return {str(row[0]).strip() for row in m_rows if row and str(row[0]).strip()}
            rows = conn.execute('SELECT tmdb_id FROM watched_history WHERE media_type = ?', (media_type,)).fetchall()
        finally:
            conn.close()
    return {str(row[0]).strip() for row in rows if row and str(row[0]).strip()}
def get_hidden_tmdb_ids():
    raw = ADDON.getSetting('hidden_tmdb_items').strip()
    return {value.strip() for value in raw.split(',') if value.strip()}
def set_hidden_tmdb_ids(values):
    ADDON.setSetting('hidden_tmdb_items', ','.join(sorted({str(value) for value in values if str(value)})))
def is_item_watched(tmdb_id, media_type, synced_ids=None):
    tmdb_id = str(tmdb_id or '')
    if not tmdb_id:
        return False
    synced_ids = synced_ids if synced_ids is not None else get_watched_tmdb_ids(media_type)
    return (tmdb_id in synced_ids
            or tmdb_id in get_local_watched_tmdb_ids(media_type))

def is_resume_enabled(media_type='movie'):
    if media_type in ('tv', 'episode', 'season'):
        return ADDON.getSetting('tv_resume_mode') != '1'
    return ADDON.getSetting('movie_resume_mode') != '1'

def get_resume_progress(media_type, tmdb_id, season=0, episode=0):
    if not tmdb_id:
        return None
    p_type = 'episode' if media_type in ('tv', 'episode') else 'movie'
    if not is_resume_enabled(p_type):
        return None
    s_num = int(season) if str(season).isdigit() else 0
    e_num = int(episode) if str(episode).isdigit() else 0
    try:
        init_db()
        with DB_LOCK:
            conn = sqlite3.connect(DB_PATH, timeout=15)
            types_to_check = ('tv', 'episode') if media_type in ('tv', 'episode', 'show') else ('movie',)
            placeholders = ','.join('?' for _ in types_to_check)
            row = conn.execute(
                f'SELECT resume_percent, curr_time, total_time FROM playback_progress WHERE media_type IN ({placeholders}) AND tmdb_id = ? AND season = ? AND episode = ? ORDER BY updated_at DESC LIMIT 1',
                (*types_to_check, str(tmdb_id), s_num, e_num)
            ).fetchone()
            conn.close()
        if row and float(row[0] or 0) > 0:
            return {'percent': float(row[0]), 'curr_time': float(row[1] or 0), 'total_time': float(row[2] or 0)}
    except Exception:
        pass
    return None

# --- RYU_IS_WATCHED_UI_GATE ---
def _ryu_set_is_watched_ui(item, val):
    item.setProperty('is_watched', 'false')
# --- END RYU_IS_WATCHED_UI_GATE ---

def format_status_label(base_label, watched=False, resume_info=None, media_type='movie'):
    text = str(base_label or '')
    show_check = False
    show_ring = ADDON.getSetting('show_progress_ring') != 'false'
    resume_ok = is_resume_enabled(media_type)
    pct = int(round(float(resume_info.get('percent', 0)))) if (resume_ok and isinstance(resume_info, dict)) else 0

    suffixes = []
    if watched and show_check and 'WATCHED' not in text:
        suffixes.append('WATCHED')
    elif (not watched) and resume_ok and show_ring and pct > 0:
        tag = f'[{pct}%]'
        if tag not in text:
            suffixes.append(tag)

    if not suffixes:
        return text
    return f'{text} ' + ' '.join(suffixes)

def _ryu_parse_aired_date(raw_aired):
    if not raw_aired:
        return None
    s = str(raw_aired).strip()[:10]
    try:
        from datetime import date
        return date.fromisoformat(s)
    except Exception:
        return None

def _ryu_unaired_tag(raw_val):
    if not raw_val:
        return False, ''
    s = str(raw_val).strip()
    m_ymd = re.search(r'\b(\d{4}-\d{2}-\d{2})\b', s)
    if m_ymd:
        ymd = m_ymd.group(1)
        return _ryu_is_unaired(ymd), ymd
    m_yr = re.search(r'\b(20\d{2}|19\d{2})\b', s)
    if m_yr:
        yr = int(m_yr.group(1))
        try:
            from datetime import date
            cur_y = date.today().year
        except Exception:
            cur_y = 2026
        return (yr > cur_y), str(yr)
    return False, ''

def _ryu_is_unaired(raw_aired):
    d = _ryu_parse_aired_date(raw_aired)
    if not d:
        return False
    try:
        from datetime import date
        return d > date.today()
    except Exception:
        return False

def apply_listitem_status(li, base_label, tmdb_id, media_type='movie', season=0, episode=0, synced_ids=None, year=0, rating=0.0, plot='', **kwargs):
    aired = (kwargs.get('aired') or kwargs.get('premiered') or kwargs.get('first_aired') or '').strip()[:10]
    votes = kwargs.get('votes', 0)
    show_air_date = kwargs.get('show_air_date', True)
    unaired = _ryu_is_unaired(aired) if media_type in ('episode', 'tv') else False

    watched = False if unaired else is_item_watched(tmdb_id, media_type, synced_ids)
    resume_info = None if unaired else (get_resume_progress(media_type, tmdb_id, season=season, episode=episode) if not watched else None)

    label_src = base_label
    if media_type == 'episode' and show_air_date and aired and f'[{aired}]' not in str(label_src):
        label_src = f'[{aired}] {label_src}'

    display_label = format_status_label(label_src, watched=watched, resume_info=resume_info, media_type=media_type)
    if unaired:
        display_label = f'[COLOR red][I]{display_label}[/I][/COLOR]'

    li.setLabel(display_label)
    li.setProperty('status_badge', '' if unaired else ('WATCHED' if (watched and False) else (f"{int(round(float(resume_info.get('percent', 0))))}%" if resume_info else '')))
    if unaired:
        li.setProperty('is_unaired', 'true')
        _ryu_set_is_watched_ui(li, 'true' if (watched and False) else 'false')
    set_video_info(
        li,
        display_label,
        year=year,
        rating=rating,
        plot=plot,
        watched=watched,
        resume_info=resume_info,
        media_type=media_type,
        aired=aired,
        season=season,
        episode=episode,
        votes=votes,
    )
    return watched, resume_info

def _format_resume_clock(sec):
    try:
        s = max(0, int(float(sec or 0)))
    except Exception:
        s = 0
    h = s // 3600
    m = (s % 3600) // 60
    rem = s % 60
    return f"{h}:{m:02d}:{rem:02d}" if h > 0 else f"{m:02d}:{rem:02d}"

def _ryu_wait_resume_popup_closed(max_wait_ms=1500):
    try:
        xbmc.executebuiltin('Dialog.Close(busydialog,true)')
        step = 100
        waited = 0
        while waited < max_wait_ms:
            active = xbmc.getCondVisibility('Window.IsActive(ryu_resume_popup.xml)')
            if not active:
                break
            xbmc.sleep(step)
            waited += step
        xbmc.sleep(150)
    except Exception:
        pass

def _ask_resume_start_seconds(media_type, tmdb_id, title="", season=0, episode=0):
    info = get_resume_progress(media_type, tmdb_id, season=season, episode=episode)
    if not isinstance(info, dict):
        return 0.0
    curr = float(info.get("curr_time") or 0.0)
    pct = float(info.get("percent") or 0.0)
    if curr <= 0.0:
        return 0.0
    clk = _format_resume_clock(curr)
    pos = f"{clk} ({pct:.0f}%)" if pct > 0 else clk
    msg = f"{title[:48]} - Resume {pos}?" if title else f"Resume playback at {pos}?"
    try:
        res = ryu_show_resume_dialog(msg, timeout_sec=15.0)
        if res is not None:
            return curr if res else 0.0
    except Exception as ex:
        xbmc.log(f"[RyuStream][RESUME_POPUP_ERR] {ex}", xbmc.LOGWARNING)
    try:
        return curr if xbmcgui.Dialog().yesno("Resume Playback", msg, yeslabel="Resume", nolabel="Start Over", autoclose=15000) else 0.0
    except TypeError:
        try:
            return curr if xbmcgui.Dialog().yesno("Resume Playback", msg, "Start Over", "Resume") else 0.0
        except Exception as ex:
            xbmc.log(f"[RyuStream][RESUME_ASK_ERR] {ex}", xbmc.LOGERROR)
            return 0.0

def clear_all_resume_progress():
    try:
        init_db()
        with DB_LOCK:
            conn = sqlite3.connect(DB_PATH, timeout=15)
            conn.execute('DELETE FROM playback_progress')
            conn.commit()
            conn.close()
        return True
    except Exception:
        return False

def save_resume_progress(media_type, tmdb_id, curr_time, total_time, season=0, episode=0, min_seconds=15):
    try:
        curr = float(curr_time or 0.0)
        total = float(total_time or 0.0)
        if curr < float(min_seconds):
            return False
        pct = (curr / total * 100.0) if total > 0 else 0.0
        if total > 0 and pct >= 95.0:
            return False
        tid = str(tmdb_id or "").strip()
        if not tid:
            return False
        mt = "movie" if str(media_type).lower() == "movie" else "tv"
        s_no = int(season or 0) if mt == "tv" else 0
        e_no = int(episode or 0) if mt == "tv" else 0
        now_ts = int(__import__("time").time())
        init_db()
        with DB_LOCK:
            conn = sqlite3.connect(DB_PATH, timeout=15)
            conn.execute(
                """REPLACE INTO playback_progress
                   (media_type, tmdb_id, season, episode, resume_percent, curr_time, total_time, updated_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                (mt, tid, s_no, e_no, pct, curr, total, now_ts),
            )
            conn.commit()
            conn.close()
        return True
    except Exception as ex:
        try:
            xbmc.log(f"[RyuStream][RESUME_SAVE_ERR] {ex}", xbmc.LOGWARNING)
        except Exception:
            pass
        return False


def _riyu_safe_player_times(player=None):
    try:
        pl = player if player is not None else xbmc.Player()
        if not pl.isPlaying():
            return 0.0, 0.0
        cur = float(pl.getTime() or 0.0)
        tot = float(pl.getTotalTime() or 0.0)
        return (cur if cur > 0 else 0.0), (tot if tot > 0 else 0.0)
    except Exception:
        return 0.0, 0.0

def _riyu_monitor_playback_progress(media_type, tmdb_id, season=0, episode=0, wait_start_sec=25.0, interval_sec=10.0):
    try:
        import time as _t
        player = xbmc.Player()
        monitor = xbmc.Monitor()
        deadline = _t.time() + float(wait_start_sec)
        started = False
        while not monitor.abortRequested() and _t.time() < deadline:
            try:
                if player.isPlaying():
                    started = True
                    break
            except Exception:
                pass
            if monitor.waitForAbort(0.5):
                return
        if not started:
            return

        last_curr = 0.0
        last_total = 0.0
        last_save = 0.0
        while not monitor.abortRequested():
            try:
                if not player.isPlaying():
                    break
                curr = float(player.getTime() or 0.0)
                total = float(player.getTotalTime() or 0.0)
                if curr > 0:
                    last_curr = curr
                if total > 0:
                    last_total = total
                now = _t.time()
                if curr >= 15.0 and (now - last_save) >= float(interval_sec):
                    if save_resume_progress(media_type, tmdb_id, curr, total, season=season, episode=episode):
                        last_save = now
            except Exception:
                break
            if monitor.waitForAbort(1.0):
                break

        if last_curr >= 15.0:
            save_resume_progress(media_type, tmdb_id, last_curr, last_total, season=season, episode=episode)
    except Exception as ex:
        try:
            xbmc.log(f"[RyuStream][RESUME_MON_ERR] {ex}", xbmc.LOGWARNING)
        except Exception:
            pass

def _watched_ids_from_response(payload, service, media_type):
    ids = set()
    key = 'movies' if media_type == 'movie' else 'shows'
    if service == 'trakt':
        rows = payload if isinstance(payload, list) else []
        child = 'movie' if media_type == 'movie' else 'show'
        for row in rows:
            tmdb_id = (row.get(child) or {}).get('ids', {}).get('tmdb')
            if tmdb_id:
                ids.add(str(tmdb_id))
    else:
        rows = payload.get(key, []) if isinstance(payload, dict) else []
        child = 'movie' if media_type == 'movie' else 'show'
        for row in rows:
            tmdb_id = (row.get(child) or {}).get('ids', {}).get('tmdb')
            if tmdb_id:
                ids.add(str(tmdb_id))
    return ids
def get_watched_tmdb_ids(media_type, force_refresh=False):
    """Return cached watched TMDb IDs from connected Trakt and Simkl accounts."""
    if media_type not in ('movie', 'tv'):
        return set()
    watched = set()
    for service, token_setting in (('trakt', 'trakt_token'), ('simkl', 'simkl_token')):
        token = ADDON.getSetting(token_setting).strip()
        if not token:
            continue
        cache_key = f'watched_tmdb_v1_{service}_{media_type}'
        cached = None if force_refresh else get_cache(cache_key)
        if isinstance(cached, list):
            watched.update(str(value) for value in cached)
            continue
        try:
            if service == 'trakt':
                headers = {
                    'Content-Type': 'application/json', 'trakt-api-version': '2',
                    'trakt-api-key': get_trakt_client_id(),
                    'Authorization': f'Bearer {token}'
                }
                path = 'movies' if media_type == 'movie' else 'shows'
                response = SESSION.get(f'https://api.trakt.tv/sync/watched/{path}', headers=headers, timeout=7)
            else:
                headers = {
                    'Authorization': f'Bearer {token}',
                    'simkl-api-key': ADDON.getSetting('simkl_client_id').strip() or SIMKL_CLIENT_ID
                }
                path = 'movies' if media_type == 'movie' else 'shows'
                response = SESSION.get(f'https://api.simkl.com/sync/all-items/{path}/completed', headers=headers, timeout=7)
            response.raise_for_status()
            ids = _watched_ids_from_response(response.json(), service, media_type)
            set_cache(cache_key, sorted(ids), WATCHED_CACHE_TTL)
            watched.update(ids)
        except Exception as exc:
            xbmc.log(f'[RyuStream] {service} watched sync failed ({media_type}): {exc}', xbmc.LOGWARNING)
    return watched
def set_video_info(li, title, year=0, rating=0.0, plot='', watched=False, resume_info=None, media_type=None, **kwargs):
    aired = (kwargs.get('aired') or kwargs.get('premiered') or kwargs.get('first_aired') or '').strip()[:10]
    votes = kwargs.get('votes', 0)
    season = kwargs.get('season', 0)
    episode = kwargs.get('episode', 0)
    unaired = _ryu_is_unaired(aired) if media_type in ('episode', 'tv') else False
    eff_watched = False if unaired else bool(watched)

    if eff_watched:
        _ryu_set_is_watched_ui(li, 'true')
    try:
        li.setContentLookup(False)
    except Exception:
        pass
    try:
        tag = li.getVideoInfoTag()
        tag.setTitle(title)
        if year:
            tag.setYear(int(year))
        if aired:
            tag.setFirstAired(aired)
            if not year:
                try:
                    tag.setYear(int(aired[:4]))
                except Exception:
                    pass
        if media_type == 'episode':
            if season:
                tag.setSeason(int(season))
            if episode:
                tag.setEpisode(int(episode))
        if rating:
            tag.setRating(float(rating))
        if votes:
            try:
                tag.setVotes(int(votes))
            except Exception:
                pass
        if plot:
            tag.setPlot(plot)
        tag.setPlaycount(1 if eff_watched else 0)
        return
    except Exception:
        pass
    info = {'title': title}
    if year:
        info['year'] = int(year)
    if aired:
        info['premiered'] = aired
        info['aired'] = aired
    if media_type == 'episode':
        if season:
            info['season'] = int(season)
        if episode:
            info['episode'] = int(episode)
    if rating:
        info['rating'] = float(rating)
    if votes:
        info['votes'] = int(votes)
    if plot:
        info['plot'] = plot
    info['playcount'] = 1 if eff_watched else 0
    li.setInfo('video', info)
def fetch_tmdb(endpoint, extra_params=None):
    tmdb_key = get_tmdb_key()
    if not tmdb_key:
        return list()
    raw_key = f"tmdb_v300_{endpoint}_{json.dumps(extra_params or dict())}"
    cache_key = hashlib.md5(raw_key.encode()).hexdigest()
    cached = get_cache(cache_key)
    if cached is not None:
        return cached
    params = {'api_key': tmdb_key, 'language': 'en-US'}
    if extra_params:
        params.update(extra_params)
    try:
        url = "https://" + "api." + "themoviedb.org/3/" + endpoint
        res = SESSION.get(url, params=params, timeout=5)
        if res.ok:
            results = res.json().get('results', list())
            if results:
                set_cache(cache_key, results)
            return results
        return list()
    except Exception:
        return list()
def fetch_tmdb_detail(media_type, tmdb_id):
    tmdb_key = get_tmdb_key()
    if not tmdb_key or not tmdb_id:
        return None
    endpoint = f"{media_type}/{tmdb_id}"
    raw_key = f"tmdb_detail_v300_{endpoint}"
    cache_key = hashlib.md5(raw_key.encode()).hexdigest()
    cached = get_cache(cache_key)
    if cached is not None:
        return cached
    try:
        url = "https://" + "api." + "themoviedb.org/3/" + endpoint
        res = SESSION.get(url, params={'api_key': tmdb_key, 'language': 'en-US'}, timeout=5)
        if res.ok:
            data = res.json()
            if isinstance(data, dict) and data.get('id'):
                set_cache(cache_key, data)
                return data
    except Exception:
        pass
    return None
def fetch_tmdb_season(tmdb_id, season_number):
    """Fetch one TV season and its episodes from TMDb, using the shared cache."""
    tmdb_key = get_tmdb_key()
    if not tmdb_key or not tmdb_id:
        return None
    endpoint = f'tv/{tmdb_id}/season/{int(season_number)}'
    raw_key = f'tmdb_season_v300_{endpoint}'
    cache_key = hashlib.md5(raw_key.encode()).hexdigest()
    cached = get_cache(cache_key)
    if cached is not None:
        return cached
    try:
        url = 'https://api.themoviedb.org/3/' + endpoint
        response = SESSION.get(url, params={'api_key': tmdb_key, 'language': 'en-US'}, timeout=5)
        if response.ok:
            data = response.json()
            if isinstance(data, dict) and isinstance(data.get('episodes'), list):
                set_cache(cache_key, data)
                return data
    except Exception as exc:
        xbmc.log(f'[RyuStream] TMDb season lookup failed: {exc}', xbmc.LOGDEBUG)
    return None
def refresh_rd_token():
    client_id = ADDON.getSetting('rd_client_id').strip()
    client_secret = ADDON.getSetting('rd_client_secret').strip()
    refresh_token = ADDON.getSetting('rd_refresh_token').strip()
    if not (client_id and client_secret and refresh_token):
        return ''
    try:
        tok_url = 'https://api.real-debrid.com/oauth/v2/token'
        tok_data = {
            'client_id': client_id,
            'client_secret': client_secret,
            'code': refresh_token,
            'grant_type': 'http://oauth.net/grant_type/device/1.0'
        }
        res = SESSION.post(tok_url, data=tok_data, timeout=10)
        if res.status_code == 200:
            tokens = res.json()
            new_access = str(tokens.get('access_token') or '')
            if new_access:
                ADDON.setSetting('rd_apikey', new_access)
                if tokens.get('refresh_token'):
                    ADDON.setSetting('rd_refresh_token', str(tokens['refresh_token']))
                xbmc.log('[RyuStream] Real-Debrid token refreshed successfully', xbmc.LOGINFO)
                return new_access
    except Exception as exc:
        xbmc.log(f'[RyuStream] Real-Debrid token refresh failed: {exc}', xbmc.LOGWARNING)
    return ''

def fetch_tmdb_clearlogo(media_type, tmdb_id):
    tmdb_key = get_tmdb_key()
    if not tmdb_key or not tmdb_id or media_type not in ('movie', 'tv'):
        return ''
    cache_key = f'tmdb_clearlogo_v1_{media_type}_{tmdb_id}'
    cached = get_cache(cache_key)
    if isinstance(cached, str):
        return cached
    try:
        url = 'https://api.themoviedb.org/3/' + f'{media_type}/{tmdb_id}/images'
        res = SESSION.get(url, params={'api_key': tmdb_key, 'include_image_language': 'en,th,null'}, timeout=6)
        if res.ok:
            logos = res.json().get('logos') or []
            en_logos = [l for l in logos if l.get('iso_639_1') == 'en'] or logos
            if en_logos and en_logos[0].get('file_path'):
                logo_url = 'https://image.tmdb.org/t/p/original' + str(en_logos[0]['file_path'])
                set_cache(cache_key, logo_url)
                return logo_url
    except Exception:
        pass
    set_cache(cache_key, '')
    return ''

def rd_api_request(method, endpoint, retry_auth=True, **kwargs):
    api_bases = (
        'https://api.real-debrid.com/rest/1.0',
        'https://app.real-debrid.com/rest/1.0',
    )
    response = None
    for index, base in enumerate(api_bases):
        response = SESSION.request(method, f'{base}/{endpoint.lstrip("/")}', **kwargs)
        if response.status_code == 401 and retry_auth:
            new_token = refresh_rd_token()
            if new_token:
                headers = dict(kwargs.get('headers') or {})
                if 'Authorization' in headers:
                    headers['Authorization'] = f'Bearer {new_token}'
                    kwargs['headers'] = headers
                params = dict(kwargs.get('params') or {})
                if 'auth_token' in params:
                    params['auth_token'] = new_token
                    kwargs['params'] = params
                return rd_api_request(method, endpoint, retry_auth=False, **kwargs)
        if response.status_code != 451 or index == len(api_bases) - 1:
            return response
        xbmc.log('[RyuStream] Real-Debrid API host returned 451; retrying https://real-debrid.com', xbmc.LOGWARNING)
    return response
class FullscreenSeasonPickerDialog(xbmcgui.WindowDialog):
    """Show seasons as a horizontally navigable full-screen row of poster cards like Redlight."""
    def __init__(self, title, backdrop, seasons, watched_seasons=None):
        super().__init__()
        self.seasons = seasons
        self.watched_seasons = set(watched_seasons or [])
        self.selected_index = -1
        self.cursor_index = 0
        self.viewport_start = 0
        self.screen_w = xbmcgui.getScreenWidth()
        self.screen_h = xbmcgui.getScreenHeight()
        self.sx, self.sy = self.screen_w / 1920.0, self.screen_h / 1080.0
        white_tex = os.path.join(ADDON_PATH, 'resources', 'skins', 'Default', 'media', 'white.png')
        self.addControl(xbmcgui.ControlImage(0, 0, self.screen_w, self.screen_h, backdrop or white_tex))
        self.addControl(xbmcgui.ControlImage(0, 0, self.screen_w, self.screen_h, white_tex, colorDiffuse='D907111E'))
        self.addControl(xbmcgui.ControlImage(0, 0, self.screen_w, int(140 * self.sy), white_tex, colorDiffuse='E607111E'))
        self.header_label = xbmcgui.ControlLabel(
            int(48 * self.sx), int(28 * self.sy), self.screen_w - int(96 * self.sx), int(54 * self.sy),
            f'[B]{title}   |   Total: {len(seasons)} Seasons[/B]', font='font14', textColor='FFFFFFFF')
        self.addControl(self.header_label)
        self.addControl(xbmcgui.ControlLabel(
            int(48 * self.sx), int(92 * self.sy), self.screen_w - int(96 * self.sx), int(34 * self.sy),
            'LEFT / RIGHT browse seasons   |   ENTER select   |   BACK cancel',
            font='font12', textColor='FF10E6BC'))
        self.visible_slots = min(len(seasons), 5)
        self.card_w = int(190 * self.sx)
        self.card_h = int(350 * self.sy)
        self.poster_h = int(272 * self.sy)
        self.card_gap = int(18 * self.sx)
        self.row_x = int(48 * self.sx)
        self.row_y = int(240 * self.sy)
        self.focus_band = xbmcgui.ControlImage(
            self.row_x - int(6 * self.sx), self.row_y - int(6 * self.sy),
            self.card_w + int(12 * self.sx), self.card_h + int(12 * self.sy),
            white_tex, colorDiffuse='FF10E6BC')
        self.addControl(self.focus_band)
        self.card_backgrounds = []
        self.card_posters = []
        self.card_buttons = []
        self.card_labels = []
        for slot in range(self.visible_slots):
            x = self.row_x + slot * (self.card_w + self.card_gap)
            bg = xbmcgui.ControlImage(x, self.row_y, self.card_w, self.card_h, white_tex, colorDiffuse='E60B1526')
            self.card_backgrounds.append(bg)
            self.addControl(bg)
            poster_img = xbmcgui.ControlImage(x + int(6 * self.sx), self.row_y + int(6 * self.sy), self.card_w - int(12 * self.sx), self.poster_h, white_tex, aspectRatio=0)
            self.card_posters.append(poster_img)
            self.addControl(poster_img)
            button = xbmcgui.ControlButton(
                x, self.row_y, self.card_w, self.card_h, '', '', '', 0, 0, 0, 'font13',
                '0x00000000', '0x00000000', 0, '0x00000000', '0x00000000')
            self.card_buttons.append(button)
            self.addControl(button)
            label = xbmcgui.ControlLabel(
                x + int(8 * self.sx), self.row_y + self.poster_h + int(12 * self.sy),
                self.card_w - int(16 * self.sx), self.card_h - self.poster_h - int(16 * self.sy),
                '', font='font13', textColor='FFFFFFFF', alignment=2)
            self.card_labels.append(label)
            self.addControl(label)
        self.overview_label = xbmcgui.ControlLabel(
            int(80 * self.sx), self.row_y + self.card_h + int(30 * self.sy),
            self.screen_w - int(160 * self.sx), int(120 * self.sy), '',
            font='font13', textColor='FFCBD5E1', alignment=2)
        self.addControl(self.overview_label)
        self.page_label = xbmcgui.ControlLabel(
            int(48 * self.sx), self.screen_h - int(65 * self.sy),
            self.screen_w - int(96 * self.sx), int(38 * self.sy), '',
            font='font13', textColor='FF10E6BC', alignment=2)
        self.addControl(self.page_label)
        self._default_backdrop = backdrop or white_tex
        self._render_cards()
    def _render_cards(self):
        self.viewport_start = max(0, min(
            self.cursor_index - self.visible_slots // 2,
            len(self.seasons) - self.visible_slots))
        focused_slot = self.cursor_index - self.viewport_start
        self.focus_band.setPosition(
            self.row_x + focused_slot * (self.card_w + self.card_gap) - int(6 * self.sx),
            self.row_y - int(6 * self.sy))
        for slot, label in enumerate(self.card_labels):
            season_index = self.viewport_start + slot
            if season_index >= len(self.seasons):
                label.setLabel('')
                continue
            row = self.seasons[season_index]
            season_no = int(row.get('season_number') or 0)
            season_name = row.get('name') or ('Specials' if season_no == 0 else f'Season {season_no}')
            episode_count = int(row.get('episode_count') or 0)
            p_path = row.get('poster_path')
            poster_url = ('https://' + 'image.tmdb.' + 'org/t/p/w342' + str(p_path)) if p_path else self._default_backdrop
            self.card_posters[slot].setImage(poster_url)
            label.setLabel(f'[B]{season_name}[/B][CR][COLOR FF10E6BC]{episode_count} Episodes[/COLOR]')
        cur_row = self.seasons[self.cursor_index]
        ov = str(cur_row.get('overview') or '').strip()
        self.overview_label.setLabel(ov[:260] + ('...' if len(ov) > 260 else ''))
        self.page_label.setLabel(f'SEASON {self.cursor_index + 1} / {len(self.seasons)}')
        if hasattr(self, 'header_label'):
            self.header_label.setLabel(f'[B]Season {self.cursor_index + 1} of {len(self.seasons)}   |   Total: {len(self.seasons)} Seasons[/B]')
        self.setFocus(self.card_buttons[focused_slot])
    def _effective_visible_rows(self):
        pitch = max(1, int(self.item_h) + int(self.item_space))
        calc_rows = max(1, int(self.list_h) // pitch)
        if hasattr(self, "visible_rows") and self.visible_rows:
            return max(1, min(int(self.visible_rows), calc_rows))
        return calc_rows

    def _calc_viewport_with_margin(self, target, vis):
        total = len(self.streams)
        max_vp = max(0, total - vis)
        vp = getattr(self, "viewport_start", 0)
        vp = max(0, min(max_vp, vp))

        # ขยับโฟกัสลงจากจุดเริ่มหน้าต่างปัจจุบัน 4 บรรทัด เพื่อให้หน้าต่างดึงแถวล่างขึ้นมา
        step_down = min(4, max(1, vis - 1))

        if target < vp:
            vp = target
        elif target - vp >= step_down:
            vp = target - step_down

        return max(0, min(max_vp, vp))

    def _calc_viewport_4rows(self, target):
        vis = max(1, int(getattr(self, "visible_rows", 1) or 1))
        total = len(getattr(self, "streams", []) or [])
        max_vp = max(0, total - vis)
        vp = max(0, min(max_vp, int(getattr(self, "viewport_start", 0) or 0)))

        # ขยับโฟกัสลงมา 4 บรรทัดจากจุดเริ่มหน้าต่างปัจจุบัน ให้ดึงหน้าต่างขึ้น (แถวล่างสุดขยับขึ้นมา)
        step_down = min(4, max(1, vis - 1))

        if target < vp:
            vp = target
        elif target - vp >= step_down:
            vp = target - step_down

        return max(0, min(max_vp, vp))

    def _calc_viewport_4rows(self, target):
        vis = max(1, int(getattr(self, "visible_rows", 1) or 1))
        total = len(getattr(self, "streams", []) or [])
        max_vp = max(0, total - vis)
        vp = max(0, min(max_vp, int(getattr(self, "viewport_start", 0) or 0)))

        # ขยับโฟกัสลงมา 4 บรรทัดจากจุดเริ่มหน้าต่างปัจจุบัน ให้ดึงแถวล่างสุดขึ้นมา
        step_down = min(4, max(1, vis - 1))

        if target < vp:
            vp = target
        elif target - vp >= step_down:
            vp = target - step_down

        return max(0, min(max_vp, vp))

    def _calc_viewport_4rows(self, target):
        vis = max(1, int(getattr(self, "visible_rows", 1) or 1))
        total = len(getattr(self, "streams", []) or [])
        max_vp = max(0, total - vis)
        vp = max(0, min(max_vp, int(getattr(self, "viewport_start", 0) or 0)))

        # ขยับโฟกัสลงมา 4 บรรทัดจากจุดเริ่มหน้าต่างปัจจุบัน ให้ดึงหน้าต่างขึ้น (แถวล่างสุดขยับขึ้นมา)
        step_down = min(4, max(1, vis - 1))

        if target < vp:
            vp = target
        elif target - vp >= step_down:
            vp = target - step_down

        return max(0, min(max_vp, vp))

    def _move_selection(self, delta):
        total = len(getattr(self, "seasons", []) or [])
        if total <= 0:
            return
        self.cursor_index = max(0, min(total - 1, int(getattr(self, "cursor_index", 0) or 0) + int(delta)))
        self._render_cards()

    def onAction(self, action):
        action_id = action.getId()
        if action_id == 1:
            self._move_selection(-1)
        elif action_id == 2:
            self._move_selection(1)
        elif action_id == 7:
            self.selected_index = self.cursor_index
            self.close()
        elif action_id in (10, 13, 92, 110, 122, 27, 61467, 61448):
            self.close()
def select_fullscreen_season(title, backdrop, seasons, watched_seasons=None):
    picker = FullscreenSeasonPickerDialog(title, backdrop, seasons, watched_seasons=watched_seasons)
    picker.doModal()
    selected = picker.selected_index
    del picker
    return selected
def _ryu_clean_ep_text(s):
    s = s or ''
    s = re.sub(r'\[COLOR[^\]]*\]|\[/COLOR\]|\[(?:/?[BIU])\]', '', s, flags=re.I)
    s = re.sub(r'\s*\|\s*WATCHED\b', '', s, flags=re.I)
    s = re.sub(r'(?<!\[)\bWATCHED\b(?!\])', '', s, flags=re.I)
    s = re.sub(r'\s*\(\d{4}-\d{2}-\d{2}\)', '', s)
    s = re.sub(r'\s{2,}', ' ', s).strip(' |')
    return s

class FullscreenSeasonEpisodePicker(xbmcgui.WindowDialog):
    def __init__(self, title, backdrop, episodes, season_no=1, *args, **kwargs):
        super().__init__()
        self.episodes = episodes
        self.selected_index = -1
        self.screen_w = xbmcgui.getScreenWidth()
        self.screen_h = xbmcgui.getScreenHeight()
        self.sx, self.sy = self.screen_w / 1920.0, self.screen_h / 1080.0
        self.season_no = season_no
        self.tmdb_id = kwargs.get('tmdb_id')
        self.watched_episodes = kwargs.get('watched_episodes') or set()
        white_tex = os.path.join(ADDON_PATH, 'resources', 'skins', 'Default', 'media', 'white.png')
        self.addControl(xbmcgui.ControlImage(0, 0, self.screen_w, self.screen_h, backdrop or white_tex))
        self.addControl(xbmcgui.ControlImage(0, 0, self.screen_w, self.screen_h, white_tex, colorDiffuse='E607111E'))
        self.addControl(xbmcgui.ControlLabel(int(48 * self.sx), int(28 * self.sy), self.screen_w - int(96 * self.sx), int(50 * self.sy), f'[B]{title}[/B]', font='font14', textColor='FFFFFFFF'))
        self.addControl(xbmcgui.ControlLabel(int(48 * self.sx), int(84 * self.sy), self.screen_w - int(96 * self.sx), int(34 * self.sy), 'UP / DOWN browse episodes   |   ENTER select & scrape   |   BACK cancel', font='font12', textColor='FF10E6BC'))
        self.list_control = xbmcgui.ControlList(
            int(48 * self.sx), int(140 * self.sy),
            self.screen_w - int(96 * self.sx), int(840 * self.sy),
            'font13', 'FFB0BEC5', 'FF8B0000', white_tex, 'FF000000',
            int(110 * self.sx), int(62 * self.sy),
            int(16 * self.sx), int(18 * self.sy), int(76 * self.sy), int(8 * self.sy), 0
        )
        self.addControl(self.list_control)
        _ep_total = len(episodes or [])
        _watched_eps = set()
        for _w in (getattr(self, 'watched_episodes', None) or ()):
            try:
                _watched_eps.add(int(_w))
            except Exception:
                pass
        _tmdb_id = getattr(self, 'tmdb_id', None)
        if _tmdb_id:
            try:
                _s_sets, _ep_sets = riyu_build_watched_sets(
                    _tmdb_id, media_type='tv', season_no=season_no, total_episodes=max(_ep_total, 12)
                )
                if _ep_sets:
                    _watched_eps |= {int(x) for x in _ep_sets}
                elif int(season_no or 1) in {int(x) for x in (_s_sets or ())}:
                    _watched_eps |= set(range(1, max(_ep_total, 12) + 1))
            except Exception:
                pass
        for idx, ep in enumerate(episodes or [], 1):
            air = ''
            air_ymd = ''
            is_watched = False
            unaired = False
            ep_no = idx
            s_val = int(season_no or 1)
            rating_val = None
            if isinstance(ep, dict):
                ep_no = int(ep.get('episode_number') or idx)
                s_val = int(ep.get('season_number') or season_no or 1)
                ep_name = str(ep.get('name') or f'Episode {ep_no}')
                air_raw = str(ep.get('air_date') or ep.get('first_aired') or ep.get('aired') or '').strip()
                unaired, air = _ryu_unaired_tag(air_raw)
                air_ymd = air if len(air) == 10 else ''
                is_watched = (not unaired) and (ep_no in _watched_eps or bool(ep.get('watched')))
                rating_val = ep.get('vote_average')
                still = ep.get('still_path')
                thumb = ('https://' + 'image.tmdb.' + 'org/t/p/w300' + str(still)) if still else (backdrop or white_tex)
                base_lbl = f'S{s_val:02d}E{ep_no:02d}  |  {ep_name}'
            else:
                thumb = backdrop or white_tex
                raw_s = str(ep)
                has_w = ('WATCHED' in raw_s.upper())
                clean_s = re.sub(r'\[/?COLOR[^\]]*\]|\[[/?][BI]\]', '', raw_s)
                clean_s = re.sub(r'\s*\|\s*\[?WATCHED\]?\b.*$', '', clean_s, flags=re.I).strip()
                m_ep = re.search(r'S(\d+)E(\d+)', clean_s, re.I)
                if m_ep:
                    s_val, ep_no = int(m_ep.group(1)), int(m_ep.group(2))
                unaired, air = _ryu_unaired_tag(clean_s)
                air_ymd = air if len(air) == 10 else ''
                is_watched = (not unaired) and (ep_no in _watched_eps or has_w)
                base_lbl = clean_s

            air_txt = air_ymd or air or 'TBA'
            clean_base = re.sub(r'\s*\|\s*\[B\]WATCHED\b.*', '', base_lbl, flags=re.I)
            clean_base = re.sub(r'^\[WATCHED\]\s*', '', clean_base, flags=re.I).strip()
            if unaired:
                right_lbl = f'{air_txt}  UNAIRED'
                lbl = f'[COLOR red][I]{_ryu_clean_ep_text(base_lbl)}   [{air_txt} UNAIRED][/I][/COLOR]'
            elif is_watched:
                right_lbl = f'{air_txt}  WATCHED'
                lbl = f'{_ryu_clean_ep_text(base_lbl)}   ({air_txt})      [COLOR FF1B8A3E][B]WATCHED[/B][/COLOR]'
            else:
                right_lbl = air_txt
                lbl = f'{clean_base}   ({air_txt})'

            li = xbmcgui.ListItem(label=lbl[:240], label2=right_lbl[:90])
            li.setArt({'thumb': thumb, 'icon': thumb})
            try:
                tag = li.getVideoInfoTag()
                tag.setSeason(s_val)
                tag.setEpisode(ep_no)
                if air_ymd:
                    tag.setFirstAired(air_ymd)
                tag.setPlaycount(1 if is_watched else 0)
            except Exception:
                pass
            li.setProperty('is_unaired', 'true' if unaired else 'false')
            _ryu_set_is_watched_ui(li, 'true' if is_watched else 'false')
            li.setProperty('aired_date', air_txt)
            self.list_control.addItem(li)
        self.setFocus(self.list_control)
    def onAction(self, action):
        aid = action.getId()
        if aid in (7, 100):
            self.selected_index = self.list_control.getSelectedPosition()
            self.close()
        elif aid in (10, 13, 92, 110, 122, 27, 61467, 61448):
            self.close()
    def onClick(self, control_id):
        self.selected_index = self.list_control.getSelectedPosition()
        self.close()
    def choose(self):
        self.doModal()
        return self.selected_index
def riyu_build_watched_sets(tmdb_id, media_type='tv', seasons=None, season_no=None, **kwargs):
    tid = str(tmdb_id or '').strip()
    mtype = (media_type or 'tv').strip().lower()
    watched_seasons = set()
    watched_episodes = set()
    if not tid:
        return watched_seasons, watched_episodes

    is_show_watched = False

    # 1. Local watched_history (schema: media_type, tmdb_id, watched_at)
    has_ep_rows = False
    try:
        import sqlite3
        conn = sqlite3.connect(DB_PATH, timeout=5)
        try:
            conn.execute(
                'CREATE TABLE IF NOT EXISTS watched_episodes ('
                'tmdb_id TEXT NOT NULL, season_no INTEGER NOT NULL, episode_no INTEGER NOT NULL, '
                'watched_at INTEGER NOT NULL, PRIMARY KEY (tmdb_id, season_no, episode_no))'
            )
            if season_no is not None:
                ep_rows = conn.execute(
                    'SELECT episode_no FROM watched_episodes WHERE tmdb_id = ? AND season_no = ?',
                    (tid.strip(), int(season_no))
                ).fetchall()
                if ep_rows:
                    has_ep_rows = True
                    for (ep_no,) in ep_rows:
                        watched_episodes.add(int(ep_no))
            if not has_ep_rows:
                for mt in ({mtype, 'show' if mtype == 'tv' else mtype, 'tv' if mtype == 'show' else mtype}):
                    row = conn.execute(
                        'SELECT 1 FROM watched_history WHERE tmdb_id = ? AND media_type = ? LIMIT 1',
                        (tid, mt)
                    ).fetchone()
                    if row:
                        is_show_watched = True
                        break
        finally:
            conn.close()
    except Exception:
        pass

    # 2. External providers (Trakt / Simkl / MDBList) via get_watched_tmdb_ids
    try:
        ext_fn = globals().get('get_watched_tmdb_ids')
        if callable(ext_fn):
            for mt in (('shows', 'tv') if mtype in ('tv', 'show') else (mtype,)):
                try:
                    ext_ids = ext_fn(mt) or set()
                except TypeError:
                    ext_ids = set()
                if tid in {str(x).strip() for x in ext_ids}:
                    is_show_watched = True
                    break
    except Exception:
        pass

    if is_show_watched:
        if seasons:
            for s in seasons:
                sn = s.get('season_number')
                if sn is not None:
                    watched_seasons.add(int(sn))
        total_eps = kwargs.get('total_episodes')
        try:
            total_eps_int = int(total_eps)
        except (TypeError, ValueError):
            total_eps_int = 0
        if not has_ep_rows and season_no is not None and total_eps_int > 0:
            watched_episodes.update(range(1, total_eps_int + 1))

    return watched_seasons, watched_episodes

def select_fullscreen_row(title, backdrop, rows, watched_indices=None, tmdb_id=None, season_no=None, watched_episodes=None):
    _w_eps = {int(x) for x in (watched_episodes or ()) if str(x).isdigit()}
    _w_idx = {int(x) for x in (watched_indices or ()) if str(x).isdigit()}
    _rows_clean = []
    for i, r in enumerate(rows or []):
        if isinstance(r, dict):
            _rows_clean.append(r)
            continue
        _s = re.sub(r'[^\x20-\x7E\u0E00-\u0E7F]', '|', str(r))
        _is_un = ('UNAIRED' in _s.upper())
        _has_w = ('WATCHED' in _s.upper())
        _m_ep = re.search(r'S\d+E(\d+)', _s, re.I)
        _ep_no = int(_m_ep.group(1)) if _m_ep else None
        _is_w = (_ep_no in _w_eps) if (_w_eps and _ep_no is not None) else (i in _w_idx)
        if _is_un:
            _s = re.sub(r'\s*\|\s*\[COLOR[^\]]*\]\[B\]WATCHED\[/B\]\[/COLOR\]', '', _s, flags=re.I)
        elif _is_w and (not _has_w):
            _s = _s + '   [COLOR FF1B8A3E][B]WATCHED[/B][/COLOR]'
        _rows_clean.append(_s)
    rows = _rows_clean
    _ep_set = watched_episodes if watched_episodes is not None else watched_indices
    picker = FullscreenSeasonEpisodePicker(title, backdrop, rows, season_no=season_no or 1, tmdb_id=tmdb_id, watched_episodes=_ep_set)
    picker.doModal()
    selected = picker.selected_index
    del picker
    return selected
def get_imdb_id(tmdb_id, media_type='movie'):
    tmdb_key = get_tmdb_key()
    if not tmdb_key or not tmdb_id:
        return ''
    cache_key = hashlib.md5(f"imdb_id_v1_{media_type}_{tmdb_id}".encode()).hexdigest()
    cached = get_cache(cache_key)
    if isinstance(cached, str) and cached:
        return cached
    url = f"https://" + f"api.themoviedb.org/3/{media_type}/{tmdb_id}/external_ids"
    try:
        res = SESSION.get(url, params={'api_key': tmdb_key}, timeout=5).json()
        imdb_id = (res.get('imdb_id') or '').strip()
        if imdb_id:
            set_cache(cache_key, imdb_id)
        return imdb_id
    except Exception:
        return ''
def resolve_debrid_magnet(magnet_uri, provider=None, season=None, episode=None):
    ad_key = ADDON.getSetting('ad_apikey').strip() if ADDON.getSetting('enable_ad') != 'false' else ''
    rd_key = ADDON.getSetting('rd_apikey').strip() if ADDON.getSetting('enable_rd') != 'false' else ''
    pm_key = ADDON.getSetting('pm_apikey').strip() if ADDON.getSetting('enable_pm') != 'false' else ''
    tb_key = ADDON.getSetting('tb_apikey').strip() if ADDON.getSetting('enable_tb') != 'false' else ''
    # A picker row is tied to one debrid account. Never silently resolve it
    # through another provider; fallback is handled row-by-row by the caller.
    if provider:
        selected_provider = str(provider).lower()
        ad_key = ad_key if selected_provider in ('ad', 'alldebrid') else ''
        rd_key = rd_key if selected_provider in ('rd', 'real-debrid', 'realdebrid') else ''
        tb_key = tb_key if selected_provider in ('tb', 'torbox') else ''
        pm_key = pm_key if selected_provider in ('pm', 'premiumize', 'premiumize.me') else ''
    # 2. Real-Debrid Resolver (เน|เธ|เน|เน|เธ| Path เน|เธ|เน|เธก + เน|เธฅเธทเธญเธ|เน|เธ|เธฅเน|เธงเธดเธ|เธตเน|เธญเน|เธซเธ|เน|เธชเธธเธ|เธญเธฑเธ|เน|เธ|เธกเธฑเธ|เธด)
    if rd_key:
        try:
            headers = {'Authorization': f'Bearer {rd_key}'}
            # 1. เช็กก่อนว่ามี Hash นี้อยู่ในบัญชี Real-Debrid (My Torrents) แล้วหรือยัง เพื่อเลี่ยง HTTP 451
            ih_match = re.search(r'btih:([a-fA-F0-9]{40})', str(magnet_uri), re.I)
            target_hash = ih_match.group(1).lower() if ih_match else ''
            existing_tid = None
            if target_hash:
                try:
                    t_list_res = rd_api_request('GET', 'torrents', params={'limit': 100}, headers=headers, timeout=10)
                    if t_list_res.status_code == 200:
                        for t_item in t_list_res.json():
                            if str(t_item.get('hash', '')).lower() == target_hash and t_item.get('status') == 'downloaded' and t_item.get('links'):
                                existing_tid = t_item.get('id')
                                break
                except Exception:
                    pass

            if existing_tid:
                info_response = rd_api_request('GET', f'torrents/info/{existing_tid}', headers=headers, timeout=15)
                info_response.raise_for_status()
                info = info_response.json()
                links = info.get('links') or []
                if links:
                    unlock_response = rd_api_request('POST', 'unrestrict/link', data={'link': links[0]}, headers=headers, timeout=15)
                    unlock_response.raise_for_status()
                    unlocked = unlock_response.json()
                    if unlocked.get('download'):
                        return unlocked['download']

            # 2. หากยังไม่มีในบัญชี ค่อยสั่ง addMagnet ตามปกติ
            add_response = rd_api_request('POST', 'torrents/addMagnet', data={'magnet': magnet_uri}, headers=headers, timeout=20)
            add_response.raise_for_status()
            add_data = add_response.json()
            tid = add_data.get('id')
            if not tid:
                raise RuntimeError(add_data.get('error', 'Real-Debrid returned no torrent id'))
            info_response = rd_api_request('GET', f'torrents/info/{tid}', headers=headers, timeout=20)
            info_response.raise_for_status()
            info = info_response.json()
            video_exts = ('.mkv', '.mp4', '.avi', '.mov', '.ts', '.m2ts', '.webm')
            video_files = [f for f in info.get('files', []) if str(f.get('path', '')).lower().endswith(video_exts)]
            if not video_files:
                raise RuntimeError('No supported video file found in Real-Debrid torrent')
            # หากมีหลายไฟล์ (เช่น Season Pack) ให้ค้นหาไฟล์ที่ชื่อตรงกับเลขตอนที่เลือกก่อน
            ep_match_files = []
            if len(video_files) > 1 and season and episode:
                s_pad, e_pad = f'{int(season):02d}', f'{int(episode):02d}'
                ep_regex = re.compile(rf'(?:s{s_pad}e{e_pad}|s{int(season)}e{int(episode)}|{int(season)}x{e_pad}|e{e_pad}[^0-9]|ep?\s*{e_pad}[^0-9])', re.I)
                ep_match_files = [f for f in video_files if ep_regex.search(os.path.basename(str(f.get('path', ''))))]
            target_pool = ep_match_files if ep_match_files else video_files
            best_file = max(target_pool, key=lambda f: int(f.get('bytes', 0) or 0))
            selection = rd_api_request('POST', f'torrents/selectFiles/{tid}', data={'files': str(best_file['id'])}, headers=headers, timeout=20)
            selection.raise_for_status()
            for _ in range(1):
                xbmc.sleep(1000)
                info_response = rd_api_request('GET', f'torrents/info/{tid}', headers=headers, timeout=15)
                info_response.raise_for_status()
                info = info_response.json()
                links = info.get('links') or []
                selected_files = [f for f in info.get('files', []) if int(f.get('selected', 0) or 0) == 1]
                if links and selected_files:
                    unlock_response = rd_api_request('POST', 'unrestrict/link', data={'link': links[0]}, headers=headers, timeout=20)
                    unlock_response.raise_for_status()
                    unlocked = unlock_response.json()
                    if unlocked.get('download'):
                        ready_message = 'Account cached file ready' if info.get('status') == 'downloaded' else 'Stream resolved and ready'
                        xbmcgui.Dialog().notification('Real-Debrid', ready_message, xbmcgui.NOTIFICATION_INFO, 3500)
                        return unlocked['download']
                    raise RuntimeError(unlocked.get('error', 'Real-Debrid failed to unlock selected file'))
                if info.get('status') in ('error', 'virus', 'magnet_error', 'dead'):
                    raise RuntimeError(f"Real-Debrid torrent status: {info.get('status')}")
            raise RuntimeError(f"Torrent is not cached/ready (status: {info.get('status', 'unknown')})")
        except Exception as e:
            xbmc.log(f'[RyuStream] Real-Debrid resolve failed: {e}', xbmc.LOGWARNING)
            status_code = getattr(getattr(e, 'response', None), 'status_code', None)
            if status_code == 401:
                xbmcgui.Dialog().notification('Real-Debrid', 'Authorization expired or invalid. Reauthorize in Debrid Cloud.', xbmcgui.NOTIFICATION_ERROR, 6500)
            elif status_code == 451:
                xbmcgui.Dialog().notification('Real-Debrid', 'File blocked by DMCA (HTTP 451). Try another stream.', xbmcgui.NOTIFICATION_WARNING, 5000)
    # 1. AllDebrid Resolver (URL เน|เธ|เน|เธกเธ|เธฃเธ|เธ|เน|เธงเธ|)
    if ad_key:
        try:
            u1 = "https://" + "api." + "alldebrid.com" + "/v4/magnet/upload"
            r1 = SESSION.get(u1, params={'agent': 'RyuStream', 'apikey': ad_key, 'magnets[]': magnet_uri}, timeout=12).json()
            mags = r1.get('data', {}).get('magnets', list())
            if mags:
                mag_id = mags[0].get('id')
                u2 = "https://" + "api." + "alldebrid.com" + "/v4/magnet/status"
                r2 = SESSION.get(u2, params={'agent': 'RyuStream', 'apikey': ad_key, 'id': mag_id}, timeout=12).json()
                links = r2.get('data', {}).get('magnets', {}).get('links', list())
                if links:
                    best_link = max(links, key=lambda x: x.get('size', 0)).get('link')
                    u3 = "https://" + "api." + "alldebrid.com" + "/v4/link/unlock"
                    r3 = SESSION.get(u3, params={'agent': 'RyuStream', 'apikey': ad_key, 'link': best_link}, timeout=12).json()
                    stream_url = r3.get('data', {}).get('link')
                    if stream_url:
                        return stream_url
        except Exception as e:
            status_code = getattr(getattr(e, 'response', None), 'status_code', None)
            safe_error = f'HTTP {status_code}' if status_code else type(e).__name__
            xbmc.log(f'[RyuStream] AllDebrid resolve failed: {safe_error}', xbmc.LOGWARNING)
    # 3. Premiumize Resolver
    if pm_key:
        try:
            r1 = SESSION.post("https://" + "www.premiumize.me/api/transfer/directdl", data={'apikey': pm_key, 'src': magnet_uri}, timeout=15).json()
            content = r1.get('content', list())
            if content:
                best = max(content, key=lambda x: x.get('size', 0))
                if best.get('link'):
                    return best['link']
        except Exception:
            pass
    # 4. TorBox Resolver
    if tb_key:
        try:
            tb_headers = {'Authorization': f'Bearer {tb_key}', 'User-Agent': 'RyuStream/3.4.40'}
            tb_base = 'https://api.torbox.app/v1/api'
            create_response = SESSION.post(f'{tb_base}/torrents/createtorrent', data={'magnet': magnet_uri}, headers=tb_headers, timeout=15)
            create_response.raise_for_status()
            create_data = create_response.json()
            if not isinstance(create_data, dict) or create_data.get('success') is False:
                raise RuntimeError((create_data.get('detail') or create_data.get('error') or 'TorBox could not add this torrent') if isinstance(create_data, dict) else 'Invalid TorBox response')
            tid = (create_data.get('data') or {}).get('torrent_id')
            if not tid:
                raise RuntimeError('TorBox did not return a torrent ID')
            video_exts = ('.mkv', '.mp4', '.avi', '.mov', '.ts', '.m2ts', '.webm')
            torrent_info = {}
            video_files = []
            for _ in range(8):
                xbmc.sleep(750)
                info_response = SESSION.get(f'{tb_base}/torrents/mylist', params={'id': tid, 'bypass_cache': 'true'}, headers=tb_headers, timeout=5)
                info_response.raise_for_status()
                info_data = info_response.json()
                if isinstance(info_data, dict) and info_data.get('success') is False:
                    raise RuntimeError(info_data.get('detail') or info_data.get('error') or 'TorBox could not read torrent files')
                torrent_info = info_data.get('data') if isinstance(info_data, dict) else None
                torrent_info = torrent_info if isinstance(torrent_info, dict) else {}
                files = torrent_info.get('files') or []
                video_files = [item for item in files if str(item.get('short_name') or item.get('name') or item.get('path') or '').lower().endswith(video_exts) and item.get('id') is not None]
                if video_files:
                    break
            if not video_files:
                raise RuntimeError(f"TorBox has no playable video file yet (status: {torrent_info.get('download_state', 'unknown')})")
            best_file = max(video_files, key=lambda item: int(item.get('size', 0) or 0))
            link_response = SESSION.get(
                f'{tb_base}/torrents/requestdl',
                params={'token': tb_key, 'torrent_id': tid, 'file_id': best_file['id'], 'redirect': 'false'},
                headers=tb_headers,
                timeout=12
            )
            link_response.raise_for_status()
            try:
                link_data = link_response.json()
            except ValueError:
                link_data = link_response.text.strip()
            if isinstance(link_data, dict) and link_data.get('success') is False:
                raise RuntimeError(link_data.get('detail') or link_data.get('error') or 'TorBox could not create a playback link')
            stream_url = (link_data.get('data') if isinstance(link_data, dict) else link_data)
            if isinstance(stream_url, dict):
                stream_url = stream_url.get('url') or stream_url.get('download') or stream_url.get('link')
            if isinstance(stream_url, str) and stream_url.startswith('http'):
                xbmcgui.Dialog().notification('TorBox', 'Stream link ready', xbmcgui.NOTIFICATION_INFO, 3500)
                return stream_url
            raise RuntimeError('TorBox returned no playable link')
        except Exception as e:
            status_code = getattr(getattr(e, 'response', None), 'status_code', None)
            safe_error = f'TorBox API returned HTTP {status_code}' if status_code else str(e)[:90]
            xbmc.log(f'[RyuStream] TorBox resolve failed: {type(e).__name__}: {safe_error}', xbmc.LOGWARNING)
            if status_code == 401:
                xbmcgui.Dialog().notification('TorBox', 'API key invalid. Reauthorize in Debrid Cloud.', xbmcgui.NOTIFICATION_ERROR, 6000)
            elif status_code == 403:
                xbmc.log('[RyuStream] TorBox returned HTTP 403; continuing with next TorBox source', xbmc.LOGWARNING)
    return None
def search_internal_streams(imdb_id, media_type='movie', season=1, episode=1, quality_filter='All'):
    if not imdb_id: return list()
    strem_type = 'series' if media_type == 'tv' else 'movie'
    strem_id = f"{imdb_id}:{season}:{episode}" if media_type == 'tv' else imdb_id
    enabled = (('Torrentio', 'strem'), ('Comet', 'strem'), ('Torz', 'torz'))
    roots = {
        'Torrentio': 'https://' + 'torrentio.strem.' + 'fun',
        'Comet': ADDON.getSetting('internal_comet_url').strip().rstrip('/') or ('https://' + 'comet.feels.' + 'legal'),
        'Torz': 'https://' + 'stremthru.13377001.' + 'xyz',
    }
    def fetch_one(item):
        provider, api_type = item
        out = []
        url = f"{roots[provider]}/stream/{strem_type}/{strem_id}.json" if api_type == 'strem' else f"{roots[provider]}/v0/torrents?sid={urllib.parse.quote(strem_id, safe=':')}"
        try:
            res = SESSION.get(url, headers={'User-Agent': 'Mozilla/5.0'}, timeout=4)
            res.raise_for_status()
            payload = res.json()
            rows = payload.get('streams', []) if api_type == 'strem' else (payload.get('data') or {}).get('items', [])
            for row in rows:
                info_hash = (row.get('hash') or row.get('info_hash')) if api_type == 'torz' else (row.get('infoHash') or row.get('info_hash'))
                title_raw = (row.get('name') or 'Unknown') if api_type == 'torz' else (row.get('title') or row.get('name') or 'Unknown')
                if not info_hash: continue
                clean_line = str(title_raw).replace('\n', ' | ')[:95]
                out.append({'label': f"[INTERNAL / {provider}] {clean_line}", 'magnet': f"magnet:?xt=urn:btih:{str(info_hash).strip()}", 'source_type': 'Internal', 'scraper': provider, 'name': clean_line, 'title_raw': title_raw, 'size_bytes': row.get('size') or (row.get('behaviorHints') or {}).get('videoSize')})
        except Exception: pass
        return out
    sources = []
    with ThreadPoolExecutor(max_workers=3) as ex:
        for res_list in ex.map(fetch_one, enabled):
            sources.extend(res_list)
    return sources
def stream_quality_bucket(stream):
    quality = str(stream.get('quality', '')).lower()
    label = str(stream.get('label', stream.get('name', ''))).lower()
    text = quality + ' ' + label
    if '2160' in text or '4k' in text or 'uhd' in text:
        return '4K'
    if '1080' in text:
        return '1080p'
    if '720' in text:
        return '720p'
    return None
def quality_counts(streams):
    counts = {'4K': 0, '1080p': 0, '720p': 0}
    for stream in streams:
        if stream.get('source_type') == 'Action':
            btn_lbl = '[B][COLOR FFFF8C00]>> EXT SCRAPERS[/COLOR]  [COLOR FFFFE066][CocoScrapers][/COLOR][/B]'
            self.list_items.append(xbmcgui.ListItem(label=btn_lbl))
            continue
        bucket = stream_quality_bucket(stream)
        if bucket:
            counts[bucket] += 1
    return counts
def quality_counts_by_source(streams):
    """Nested counts split by source: {'Internal': {'4K': n, '1080p': n, '720p': n}, 'External': {...}}."""
    counts = {
        'Internal': {'4K': 0, '1080p': 0, '720p': 0},
        'External': {'4K': 0, '1080p': 0, '720p': 0},
    }
    for stream in streams:
        if stream.get('source_type') == 'Action':
            btn_lbl = '[B][COLOR FFFF8C00]>> EXT SCRAPERS[/COLOR]  [COLOR FFFFE066][CocoScrapers][/COLOR][/B]'
            self.list_items.append(xbmcgui.ListItem(label=btn_lbl))
            continue
        bucket = stream_quality_bucket(stream)
        if not bucket:
            continue
        srcs = [str(s).lower() for s in stream.get('sources', [])]
        if any(s.startswith('internal /') for s in srcs):
            counts['Internal'][bucket] += 1
        elif any(s.startswith('external /') for s in srcs):
            counts['External'][bucket] += 1
    return counts
def _stream_hash(stream):
    match = re.search(r'btih:([^&]+)', str(stream.get('magnet', '')), re.I)
    return normalize_btih(match.group(1)) if match else ''
def _provider_hash_cache(provider, token, hashes, check_func):
    """Use a short-lived per-account cache so repeated scrapes avoid extra API calls."""
    token_key = hashlib.sha1(token.encode('utf-8')).hexdigest()[:12]
    hash_key = hashlib.sha1(','.join(hashes).encode('ascii', 'ignore')).hexdigest()[:12]
    cache_key = 'server_cache_v1_%s_%s_%s' % (provider, token_key, hash_key)
    cached = get_cache(cache_key)
    if isinstance(cached, dict):
        return cached
    result = check_func(token, hashes)
    set_cache(cache_key, result, ttl=1800)
    return result
def _torbox_cache_check(token, hashes):
    result = {}
    headers = {'Authorization': 'Bearer ' + token}
    url = 'https://api.torbox.app/v1/api/torrents/checkcached'
    def is_available(value):
        if isinstance(value, bool):
            return value
        if isinstance(value, (list, tuple)):
            return bool(value)
        if isinstance(value, dict):
            for key in ('cached', 'availability', 'files', 'items'):
                if key in value:
                    return is_available(value[key])
            return str(value.get('status', '')).lower() in ('cached', 'ready', 'completed')
        return bool(value)
    # TorBox documents roughly 100 hashes per request; keep URLs small for TV boxes.
    for start in range(0, len(hashes), 80):
        batch = hashes[start:start + 80]
        response = SESSION.get(url, params=[('hash', value) for value in batch] + [('format', 'object')], headers=headers, timeout=5)
        response.raise_for_status()
        payload = response.json()
        data = payload.get('data', payload) if isinstance(payload, dict) else payload
        if isinstance(data, dict):
            for info_hash, value in data.items():
                result[normalize_btih(info_hash)] = is_available(value)
        elif isinstance(data, list):
            for i, value in enumerate(data[:len(batch)]):
                if isinstance(value, dict):
                    info_hash = value.get('hash') or value.get('infoHash') or batch[i]
                    is_cached = is_available(value)
                else:
                    info_hash, is_cached = batch[i], value
                result[normalize_btih(info_hash)] = is_available(is_cached)
    return result
def _premiumize_cache_check(token, hashes):
    result = {}
    url = 'https://www.premiumize.me/api/cache/check'
    headers = {'Authorization': 'Bearer ' + token}
    # Premiumize returns hit arrays in the same order as submitted items.
    for start in range(0, len(hashes), 80):
        batch = hashes[start:start + 80]
        magnets = ['magnet:?xt=urn:btih:' + value for value in batch]
        response = SESSION.post(url, data=[('items[]', value) for value in magnets], headers=headers, timeout=20)
        response.raise_for_status()
        payload = response.json()
        if payload.get('status') != 'success':
            raise RuntimeError(str(payload.get('message') or payload.get('error') or 'Premiumize cache check failed'))
        hits = payload.get('response', [])
        for index, info_hash in enumerate(batch):
            result[info_hash] = bool(hits[index]) if index < len(hits) else False
    return result
def real_debrid_cached_hashes():
    """Return completed hashes already in this account (not a global cache lookup)."""
    if not ADDON.getSettingBool('enable_rd'):
        return None
    token = ADDON.getSetting('rd_apikey').strip()
    if not token:
        return None
    headers = {'Authorization': f'Bearer {token}'}
    url = 'https://api.real-debrid.com/rest/1.0/torrents'
    cached = set()
    offset = 0
    while True:
        response = SESSION.get(url, params={'limit': 5000, 'offset': offset}, headers=headers, timeout=5)
        if response.status_code == 204:
            break
        response.raise_for_status()
        torrents = response.json()
        if not isinstance(torrents, list):
            raise RuntimeError('Unexpected Real-Debrid torrents response')
        for torrent in torrents:
            info_hash = normalize_btih(torrent.get('hash', ''))
            if info_hash and torrent.get('status') == 'downloaded':
                cached.add(info_hash)
        if len(torrents) < 5000:
            break
        offset += len(torrents)
    return cached
def normalize_btih(info_hash):
    value = str(info_hash or '').strip()
    if len(value) == 32:
        try:
            return base64.b32decode(value.upper() + '=' * ((8 - len(value) % 8) % 8)).hex()
        except Exception:
            pass
    return value.lower()
def _instant_cache_hashes(provider, token, imdb_id, media_type, season, episode):
    """Ask the same provider-aware stream sources used by RedLight for cached hashes."""
    kind = 'series' if media_type == 'tv' else 'movie'
    item_id = f'{imdb_id}:{season}:{episode}' if media_type == 'tv' else str(imdb_id)
    if provider == 'RD':
        base = f'https://torrentio.strem.fun/realdebrid={urllib.parse.quote(token, safe="")}'
        response = SESSION.get(f'{base}/stream/{kind}/{item_id}.json', headers={'User-Agent': 'Mozilla/5.0'}, timeout=12)
        response.raise_for_status()
        payload = response.json()
        hashes = set()
        for row in payload.get('streams', []):
            if '[RD+]' not in str(row.get('name', '')):
                continue
            match = re.search(r'\b[0-9a-fA-F]{40}\b', str(row.get('infoHash') or row.get('url', '')))
            if match:
                hashes.add(normalize_btih(match.group(0)))
        return hashes
    if provider == 'AD':
        user_data = {
            'enable_catalogs': False,
            'max_streams_per_resolution': 99,
            'torrent_sorting_priority': [],
            'certification_filter': ['Disable'],
            'nudity_filter': ['Disable'],
            'streaming_provider': {'token': token, 'service': 'alldebrid', 'only_show_cached_streams': True}
        }
        encoded = base64.b64encode(json.dumps(user_data).encode('utf-8')).decode('ascii')
        response = SESSION.get(
            f'https://mediafusion.elfhosted.com/alldebrid={urllib.parse.quote(token, safe="")}/stream/{kind}/{item_id}.json',
            headers={'encoded_user_data': encoded, 'User-Agent': 'Mozilla/5.0'}, timeout=12
        )
        response.raise_for_status()
        payload = response.json()
        hashes = set()
        for row in payload.get('streams', []):
            match = re.search(r'\b[0-9a-fA-F]{40}\b', str(row.get('infoHash') or row.get('url', '')))
            if match:
                hashes.add(normalize_btih(match.group(0)))
        return hashes
    raise ValueError(f'No instant-cache checker for provider {provider}')
def mark_provider_cache(streams, imdb_id='', media_type='movie', season=1, episode=1):
    """Annotate streams with verified provider server-cache hits before showing picker."""
    unique_hashes = sorted(set(_stream_hash(stream) for stream in streams if _stream_hash(stream)))
    for stream in streams:
        if stream.get('source_type') == 'Action':
            btn_lbl = '[B][COLOR FFFF8C00]>> EXT SCRAPERS[/COLOR]  [COLOR FFFFE066][CocoScrapers][/COLOR][/B]'
            self.list_items.append(xbmcgui.ListItem(label=btn_lbl))
            continue
        stream['server_cached_by'] = []
        stream['rd_account_cached'] = False
        stream['cache_providers_checked'] = []
    checked = []
    errors = []
    provider_status = {}
    adapters = (
        ('enable_ad', 'ad_apikey', 'AllDebrid', 'AD', None),
        ('enable_rd', 'rd_apikey', 'Real-Debrid', 'RD', None),
        ('enable_tb', 'tb_apikey', 'TorBox', 'TB', _torbox_cache_check),
        ('enable_pm', 'pm_apikey', 'Premiumize', 'PM', _premiumize_cache_check),
    )
    for enabled_id, token_id, name, badge, checker in adapters:
        token = ADDON.getSetting(token_id).strip()
        if not ADDON.getSettingBool(enabled_id):
            provider_status[name] = 'disabled'
            continue
        if not token:
            provider_status[name] = 'needs authorization'
            continue
        if not unique_hashes:
            provider_status[name] = 'no torrent hashes to check'
            continue
        try:
            if badge in ('RD', 'AD'):
                imdb_cache_key = hashlib.sha1(f'{imdb_id}:{media_type}:{season}:{episode}'.encode('utf-8')).hexdigest()[:12]
                token_key = hashlib.sha1(token.encode('utf-8')).hexdigest()[:12]
                cache_key = f'instant_cache_v1_{badge.lower()}_{token_key}_{imdb_cache_key}'
                cached_hashes = get_cache(cache_key)
                if not isinstance(cached_hashes, (set, list, tuple)):
                    cached_hashes = _instant_cache_hashes(badge, token, imdb_id, media_type, season, episode)
                    set_cache(cache_key, sorted(cached_hashes), ttl=900)
                cached_hashes = set(cached_hashes)
                hits = {value: value in cached_hashes for value in unique_hashes}
            else:
                hits = _provider_hash_cache(badge.lower(), token, unique_hashes, checker)
            checked.append(name)
            provider_status[name] = 'server cache checked'
            for stream in streams:
                if stream.get('source_type') == 'Action':
                    btn_lbl = '[B][COLOR FFFF8C00]>> EXT SCRAPERS[/COLOR]  [COLOR FFFFE066][CocoScrapers][/COLOR][/B]'
                    self.list_items.append(xbmcgui.ListItem(label=btn_lbl))
                    continue
                info_hash = _stream_hash(stream)
                stream['cache_providers_checked'].append(name)
                if info_hash and hits.get(info_hash) is True:
                    stream['server_cached_by'].append(badge)
        except Exception as e:
            errors.append(name)
            provider_status[name] = 'check failed'
            status_code = getattr(getattr(e, 'response', None), 'status_code', None)
            safe_error = f'HTTP {status_code}' if status_code else type(e).__name__
            xbmc.log(f'[RyuStream] {name} cache check failed: {safe_error}', xbmc.LOGWARNING)
    # Keep personal RD cloud matches available as an additional cache signal.
    try:
        rd_hashes = real_debrid_cached_hashes()
        if rd_hashes is not None:
            checked.append('Real-Debrid account')
            provider_status['Real-Debrid'] = 'server cache checked; account cloud checked'
            for stream in streams:
                if stream.get('source_type') == 'Action':
                    btn_lbl = '[B][COLOR FFFF8C00]>> EXT SCRAPERS[/COLOR]  [COLOR FFFFE066][CocoScrapers][/COLOR][/B]'
                    self.list_items.append(xbmcgui.ListItem(label=btn_lbl))
                    continue
                info_hash = _stream_hash(stream)
                stream['cache_providers_checked'].append('Real-Debrid')
                stream['rd_account_cached'] = bool(info_hash and info_hash in rd_hashes)
        elif ADDON.getSettingBool('enable_rd'):
            provider_status['Real-Debrid'] = 'needs authorization'
        else:
            provider_status['Real-Debrid'] = 'disabled'
    except Exception as e:
        errors.append('Real-Debrid')
        if str(provider_status.get('Real-Debrid', '')).startswith('server cache checked'):
            provider_status['Real-Debrid'] = 'server cache checked; account check failed'
        else:
            provider_status['Real-Debrid'] = 'account check failed'
        status_code = getattr(getattr(e, 'response', None), 'status_code', None)
        safe_error = f'HTTP {status_code}' if status_code else type(e).__name__
        xbmc.log(f'[RyuStream] Real-Debrid account-cache lookup failed: {safe_error}', xbmc.LOGWARNING)
    for stream in streams:
        if stream.get('source_type') == 'Action':
            btn_lbl = '[B][COLOR FFFF8C00]>> EXT SCRAPERS[/COLOR]  [COLOR FFFFE066][CocoScrapers][/COLOR][/B]'
            self.list_items.append(xbmcgui.ListItem(label=btn_lbl))
            continue
        stream['server_cached'] = bool(stream['server_cached_by'])
    # Match RedLight: a source becomes one row per authorized provider. Each
    # row carries only that provider's cache state and resolver identity.
    provider_rows = []
    provider_specs = (
        ('AD', 'AllDebrid', 'enable_ad', 'ad_apikey'),
        ('RD', 'Real-Debrid', 'enable_rd', 'rd_apikey'),
        ('TB', 'TorBox', 'enable_tb', 'tb_apikey'),
        ('PM', 'Premiumize', 'enable_pm', 'pm_apikey'),
    )
    for stream in streams:
        if stream.get('source_type') == 'Action':
            btn_lbl = '[B][COLOR FFFF8C00]>> EXT SCRAPERS[/COLOR]  [COLOR FFFFE066][CocoScrapers][/COLOR][/B]'
            self.list_items.append(xbmcgui.ListItem(label=btn_lbl))
            continue
        info_hash = _stream_hash(stream)
        for badge, name, enabled_id, token_id in provider_specs:
            if not ADDON.getSettingBool(enabled_id) or not ADDON.getSetting(token_id).strip():
                continue
            row = dict(stream)
            row['debrid_provider'] = badge
            row['provider_name'] = name
            row['server_cached_by'] = [badge] if badge in stream.get('server_cached_by', []) else []
            row['server_cached'] = bool(row['server_cached_by'])
            row['rd_account_cached'] = badge == 'RD' and bool(stream.get('rd_account_cached'))
            is_checked = name in stream.get('cache_providers_checked', [])
            check_failed = provider_status.get(name) in ('check failed', 'account check failed')
            row['cache_status'] = 'CACHED' if row['server_cached'] or row['rd_account_cached'] else ('UNCACHED' if is_checked or check_failed else 'UNCHECKED')
            provider_rows.append(row)
    streams[:] = provider_rows
    count = sum(1 for stream in provider_rows if stream.get('server_cached'))
    xbmc.log(f'[RyuStream] Provider rows={len(provider_rows)} server-cache hits={count} checked={checked} errors={errors}', xbmc.LOGINFO)
    return {'checked': checked, 'errors': errors, 'hits': count, 'providers': provider_status}
def apply_quality_filter(streams, quality_filter):
    if '1080p & 720p' in quality_filter:
        return [s for s in streams if stream_quality_bucket(s) in ('1080p', '720p')]
    if '1080p Full HD' in quality_filter:
        return [s for s in streams if stream_quality_bucket(s) == '1080p']
    if '4K UHD' in quality_filter:
        return [s for s in streams if stream_quality_bucket(s) == '4K']
    if '720p HD' in quality_filter:
        return [s for s in streams if stream_quality_bucket(s) == '720p']
    return streams
def balance_scraper_sources(streams, limit=None):
    """Put cached provider rows first, grouped by provider, quality, and file size."""
    quality_order = {'4K': 0, '1080p': 1, '720p': 2, None: 3}
    provider_order = {'AD': 0, 'RD': 1, 'TB': 2, 'PM': 3}
    def source_rank(item):
        return 0 if any(str(tag).lower().startswith('internal /') for tag in item.get('sources', [])) else 1
    def size_bytes(item):
        try:
            if item.get('size_bytes') is not None:
                return float(item['size_bytes'])
            raw = item.get('size') or 0
            if isinstance(raw, (int, float)) and raw > 0:
                return float(raw) * (1024 ** 3)
            text = str(raw) if raw else ' '.join(str(item.get(k, '')) for k in ('title_raw', 'name', 'label'))
            match = re.search(r'(\d+(?:[.,]\d+)?)\s*(TB|GB|GIB|MB|MIB)', text, re.I)
            if match:
                amount = float(match.group(1).replace(',', '.'))
                unit = match.group(2).upper()
                return amount * (1024 ** 4 if unit == 'TB' else 1024 ** 2 if unit in ('MB', 'MIB') else 1024 ** 3)
        except (TypeError, ValueError):
            pass
        return 0
    def cache_rank(item):
        return 0 if item.get('cache_status') == 'CACHED' else 1
    return sorted(streams, key=lambda item: (cache_rank(item), provider_order.get(item.get('debrid_provider'), 9), source_rank(item), quality_order.get(stream_quality_bucket(item), 3), -size_bytes(item), str(item.get('name', '')).lower()))
def stream_detail_fields(stream):
    name = str(stream.get('name') or stream.get('label') or '')
    metadata = ' '.join(str(stream.get(key, '')) for key in ('name', 'label', 'info', 'description', 'title_raw', 'size', 'size_bytes'))
    size_gb = None
    try:
        if stream.get('size_bytes') is not None:
            size_gb = float(stream['size_bytes']) / (1024 ** 3)
        elif isinstance(stream.get('size'), (int, float)):
            size_gb = float(stream['size'])  # CocoScrapers reports normalized GB values.
    except (TypeError, ValueError):
        pass
    if size_gb is None:
        match = re.search(r'(\d+(?:[.,]\d+)?)\s*(TB|GB|GIB|MB|MIB)', str(stream.get('size', '') or metadata), re.I)
        if match:
            amount = float(match.group(1).replace(',', '.'))
            unit = match.group(2).upper()
            size_gb = amount * (1024 if unit == 'TB' else 1 / 1024 if unit in ('MB', 'MIB') else 1)
    ext_match = re.search(r'\.(mkv|mp4|avi|mov|m2ts|ts|webm)(?:$|[\s?])', name, re.I)
    ext = ext_match.group(1).upper() if ext_match else ''
    container = ext if ext in ('MKV', 'MP4', 'AVI', 'MOV', 'TS', 'M2TS', 'WEBM') else 'N/A'
    def find(patterns):
        return next((value for pattern, value in patterns if re.search(pattern, metadata, re.I)), 'N/A')
    video = find(((r'\bAV1\b', 'AV1'), (r'\b(?:HEVC|H\.265|x265)\b', 'HEVC / H.265'), (r'\b(?:AVC|H\.264|x264)\b', 'AVC / H.264')))
    hdr = []
    for pattern, value in ((r'Dolby.?Vision|\bDV\b', 'Dolby Vision'), (r'HDR10\+', 'HDR10+'), (r'\bHDR10\b', 'HDR10'), (r'\bHDR\b', 'HDR')):
        if re.search(pattern, metadata, re.I) and value not in hdr:
            hdr.append(value)
    audio_parts = []
    if re.search(r'\bAtmos\b', metadata, re.I):
        audio_parts.append('Dolby Atmos')
    audio_codec = find(((r'TrueHD', 'TrueHD'), (r'DTS.?X', 'DTS:X'), (r'DTS.?HD.?MA|DTS-HD Master Audio', 'DTS-HD MA'), (r'\bDTS\b', 'DTS'), (r'DDP|EAC3|E-AC-3|DD\+', 'Dolby Digital Plus'), (r'\bAC3\b|\bDD\b', 'Dolby Digital'), (r'\bAAC\b', 'AAC'), (r'\bFLAC\b', 'FLAC')))
    if audio_codec != 'N/A':
        audio_parts.append(audio_codec)
    audio = ' / '.join(audio_parts) or 'N/A'
    channels = re.search(r'(?<!\d)(\d\.\d(?:\.\d)?)(?!\d)', metadata)
    # Combine audio format + channel layout for display (e.g. "Dolby Atmos 7.1", "TrueHD 5.1").
    if audio != 'N/A' and channels:
        audio_display = f'{audio} {channels.group(1)}'
    elif audio != 'N/A':
        audio_display = audio
    elif channels:
        audio_display = channels.group(1)
    else:
        audio_display = 'N/A'
    return (f'{size_gb:.2f} GB' if size_gb is not None and size_gb > 0 else 'N/A', container, video, ' / '.join(hdr) or 'N/A', audio_display, channels.group(1) if channels else 'N/A')
def search_external_streams(title, year, imdb_id, media_type='movie', season=1, episode=1):
    addon_roots = []
    appdata_path = os.environ.get('APPDATA', '')
    if appdata_path:
        addon_roots.append(os.path.join(appdata_path, 'Kodi', 'addons'))
    addon_roots.append(os.path.dirname(os.path.abspath(ADDON_PATH)))
    coco_lib = next((os.path.join(root, 'script.module.cocoscrapers', 'lib')
                     for root in addon_roots
                     if os.path.isdir(os.path.join(root, 'script.module.cocoscrapers', 'lib'))), '')
    if not coco_lib:
        raise RuntimeError('CocoScrapers module is not installed')
    if coco_lib not in sys.path:
        sys.path.insert(0, coco_lib)
    from cocoscrapers import sources as coco_sources
    data = {'title': title, 'year': str(year or '0'), 'imdb': imdb_id, 'aliases': [], 'timeout': 8}
    if media_type == 'tv':
        data.update({'tvshowtitle': title, 'season': str(season), 'episode': str(episode), 'packs': True})
    providers = coco_sources(['torrents'])
    if not providers:
        raise RuntimeError('CocoScrapers has no enabled torrent providers')
    def run_provider(item):
        provider, scraper = item
        out = []
        try:
            sc_inst = scraper()
            provider_results = list(sc_inst.sources(data, {}) or [])
            if media_type == 'tv' and hasattr(sc_inst, 'sources_packs'):
                try:
                    pack_res = sc_inst.sources_packs(data, {}) or []
                    for pr in pack_res:
                        pr['_is_pack'] = True
                    provider_results.extend(pack_res)
                except Exception:
                    pass
            for result in provider_results or []:
                url = result.get('url', '')
                if not url.startswith('magnet:?'):
                    continue
                name = result.get('name') or url
                quality = result.get('quality') or ''
                site_provider = result.get('provider') or provider
                pack_tag = ' [SEASON PACK]' if result.get('_is_pack') else ''
                label = f"[EXTERNAL / {provider} / {site_provider}]{pack_tag} {name}"
                if quality:
                    label += f" | {quality}"
                out.append({
                    'label': label[:220], 'magnet': url, 'quality': quality, 'name': ('[SEASON PACK] ' + name) if result.get('_is_pack') else name,
                    'source_type': 'External', 'scraper': str(provider), 'site_provider': str(site_provider),
                    'size': result.get('size'), 'info': result.get('info') or result.get('quality')
                })
        except Exception:
            pass
        return out
    streams, seen = [], set()
    ex = ThreadPoolExecutor(max_workers=15)
    futures = [ex.submit(run_provider, p) for p in providers]
    deadline = time.monotonic() + 6.0
    for fut in futures:
        rem = max(0.1, deadline - time.monotonic())
        try:
            res_list = fut.result(timeout=rem)
            for st in res_list:
                ih = st['magnet'].lower()
                if ih not in seen:
                    seen.add(ih)
                    streams.append(st)
        except Exception:
            pass
    ex.shutdown(wait=False)
    return streams
class ScrapeBackdropDialog(xbmcgui.WindowDialog):
    def __init__(self, title, backdrop):
        super().__init__()
        white_tex = os.path.join(ADDON_PATH, 'resources', 'skins', 'Default', 'media', 'white.png')
        self.status = xbmcgui.ControlLabel(150, 390, 1620, 70, '', font='font16', textColor='FFFFFFFF', alignment=2)
        self.details = xbmcgui.ControlLabel(150, 480, 1620, 90, '', font='font14', textColor='FF10E6BC', alignment=2)
        self.addControl(xbmcgui.ControlImage(0, 0, 1920, 1080, backdrop or white_tex, aspectRatio=2))
        self.addControl(xbmcgui.ControlImage(0, 0, 1920, 1080, white_tex, colorDiffuse='AA07111F'))
        self.addControl(xbmcgui.ControlLabel(160, 300, 1600, 60, f'[B]{title}[/B]', font='font16', textColor='FFFFFFFF', alignment=2))
        self.addControl(self.status)
        self.addControl(self.details)
    def update_status(self, status, details=''):
        self.status.setLabel(status)
        self.details.setLabel(details)
class StreamPickerDialog(xbmcgui.WindowDialog):
    def __init__(self, title, backdrop, counts, streams, total_count):
        super().__init__()
        self.title = title
        self.backdrop = backdrop
        self.streams = streams
        self.selected_index = -1
        self.closed = False
        white_tex = os.path.join(ADDON_PATH, 'resources', 'skins', 'Default', 'media', 'white.png')
        self.addControl(xbmcgui.ControlImage(0, 0, 1920, 1080, backdrop or white_tex))
        self.addControl(xbmcgui.ControlImage(0, 0, 1920, 1080, white_tex, colorDiffuse='C907111E'))
        self.addControl(xbmcgui.ControlImage(0, 0, 1920, 150, white_tex, colorDiffuse='E607111E'))
        self.addControl(xbmcgui.ControlLabel(90, 30, 1500, 58, f'[B]{title}[/B]', font='font16', textColor='FFFFFFFF'))
        self.addControl(xbmcgui.ControlLabel(90, 96, 1500, 34, 'AVAILABLE STREAM QUALITY', font='font12', textColor='FF10E6BC'))
        self.addControl(xbmcgui.ControlImage(70, 175, 340, 710, white_tex, colorDiffuse='A807111E'))
        self.addControl(xbmcgui.ControlLabel(95, 210, 290, 44, f"4K UHD     {counts['4K']}", font='font14', textColor='FF10E6BC'))
        self.addControl(xbmcgui.ControlLabel(95, 275, 290, 44, f"1080p HD   {counts['1080p']}", font='font14', textColor='FFFFFFFF'))
        self.addControl(xbmcgui.ControlLabel(95, 340, 290, 44, f"720p HD    {counts['720p']}", font='font14', textColor='FFFFFFFF'))
        self.addControl(xbmcgui.ControlLabel(95, 420, 290, 110, f'{total_count} streams found', font='font13', textColor='FFCBD5E1'))
        self.page_start = 0
        self.page_size = 9
        self.row_top = 175
        self.row_height = 82
        self.row_buttons = []
        self.row_labels = []
        self.addControl(xbmcgui.ControlImage(430, 160, 1440, 770, white_tex, colorDiffuse='9907111E'))
        self.focus_background = xbmcgui.ControlImage(445, self.row_top, 1410, 72, white_tex, colorDiffuse='6610B981')
        self.addControl(self.focus_background)
        for row in range(self.page_size):
            y = self.row_top + row * self.row_height
            button = xbmcgui.ControlButton(
                445, y, 1410, 72, '', '', '', 0, 0, 0, 'font13',
                '0x00FFFFFF', '0x00FFFFFF', 0, '0x00000000', '0x00FFFFFF'
            )
            self.row_buttons.append(button)
            self.addControl(button)
            label = xbmcgui.ControlLabel(465, y + 4, 1360, 66, '', font='font13', textColor='FFE2E8F0')
            self.row_labels.append(label)
            self.addControl(label)
        self.page_label = xbmcgui.ControlLabel(430, 940, 1440, 42, '', font='font12', textColor='FF10E6BC', alignment=2)
        self.addControl(self.page_label)
        self.addControl(xbmcgui.ControlLabel(90, 1010, 1760, 34, 'UP / DOWN to browse   |   ENTER to select   |   BACK to cancel', font='font12', textColor='FFCBD5E1'))
    def onInit(self):
        # The native Kodi select dialog owns stream navigation and selection.
        # Keep the fanart backdrop while hiding the custom controls behind it.
        self.focus_background.setVisible(False)
        self.page_label.setVisible(False)
        for label, button in zip(self.row_labels, self.row_buttons):
            label.setVisible(False)
            button.setVisible(False)
    def choose(self):
        self.show()
        try:
            labels = [str(stream.get('label') or stream.get('name') or 'Stream') for stream in self.streams]
            shown_counts = quality_counts(self.streams)
            heading = (
                f"Select Stream ({len(labels)} shown) | 4K {shown_counts['4K']}"
                f" | 1080p {shown_counts['1080p']} | 720p {shown_counts['720p']}"
            )
            xbmc.log(
                f"[RyuStream] opening native stream chooser items={len(labels)} "
                f"first={labels[0][:120] if labels else 'none'}",
                xbmc.LOGINFO
            )
            return xbmcgui.Dialog().select(heading, labels, useDetails=True)
        finally:
            self.close()
    def _render_page(self, page, focus_row=0):
        page_count = max(1, (len(self.streams) + self.page_size - 1) // self.page_size)
        self.page_start = max(0, min(page, page_count - 1)) * self.page_size
        visible_rows = min(self.page_size, max(0, len(self.streams) - self.page_start))
        for row, (label, button) in enumerate(zip(self.row_labels, self.row_buttons)):
            visible = row < visible_rows
            label.setVisible(visible)
            button.setVisible(visible)
            if visible:
                label.setLabel(str(self.streams[self.page_start + row].get('label', 'Stream'))[:150])
                button.controlUp(self.row_buttons[row - 1] if row > 0 else button)
                button.controlDown(self.row_buttons[row + 1] if row + 1 < visible_rows else button)
        self.page_label.setLabel(f'Page {self.page_start // self.page_size + 1} / {page_count}    |    Page Up / Page Down to change page')
        if visible_rows:
            focus_row = max(0, min(focus_row, visible_rows - 1))
            self.focus_background.setPosition(445, self.row_top + focus_row * self.row_height)
            self.setFocus(self.row_buttons[focus_row])
    def _choose_focused_stream(self):
        if self.closed:
            return
        try:
            row = self.row_buttons.index(self.getFocus())
        except (ValueError, RuntimeError):
            return
        index = self.page_start + row
        if index < len(self.streams):
            self.selected_index = index
            self.closed = True
            self.close()
    def onFocus(self, control_id):
        try:
            row = self.row_buttons.index(self.getFocus())
            self.focus_background.setPosition(445, self.row_top + row * self.row_height)
        except (ValueError, RuntimeError):
            pass
    def onClick(self, control_id):
        self._choose_focused_stream()
    def onAction(self, action):
        action_id = action.getId()
        if action_id in (10, 13, 92) or action.getButtonCode() in (27, 61467, 61448):
            self.selected_index = -1
            self.closed = True
            self.close()
        elif action_id == 7:
            self._choose_focused_stream()
        elif action_id in (3, 4):
            try:
                row = self.row_buttons.index(self.getFocus())
            except (ValueError, RuntimeError):
                return
            visible_rows = min(self.page_size, len(self.streams) - self.page_start)
            if action_id == 4 and row == visible_rows - 1 and self.page_start + visible_rows < len(self.streams):
                self._render_page(self.page_start // self.page_size + 1, 0)
            elif action_id == 3 and row == 0 and self.page_start > 0:
                self._render_page(self.page_start // self.page_size - 1, self.page_size - 1)
        elif action_id == 5 and self.page_start > 0:
            self._render_page(self.page_start // self.page_size - 1, self.page_size - 1)
        elif action_id == 6 and self.page_start + self.page_size < len(self.streams):
            self._render_page(self.page_start // self.page_size + 1, 0)
class QRAuthDialog(xbmcgui.WindowDialog):
    def __init__(self, title, qr_target_url, display_url, pin_code, instruction=None):
        super().__init__()
        self.cancelled = False
        self.qr_target_url = str(qr_target_url or '')
        self.display_url = str(display_url or '')
        self.pin_code = str(pin_code or '')
        self.instruction = instruction or ''
        white_tex = os.path.join(ADDON_PATH, 'resources', 'skins', 'Default', 'media', 'white.png')
        qr_img = ''
        if self.qr_target_url:
            qr_img = 'https://api.qrserver.com/v1/create-qr-code/?size=300x300&data=' + urllib.parse.quote(self.qr_target_url)
        try:
            if os.path.exists(white_tex):
                self.addControl(xbmcgui.ControlImage(440, 120, 1040, 480, white_tex, colorDiffuse='0xFF141820'))
            self.addControl(xbmcgui.ControlLabel(470, 140, 980, 45, str(title or 'Authorize'), font='font13', textColor='0xFFFFFFFF'))
            if qr_img:
                self.addControl(xbmcgui.ControlImage(500, 200, 320, 320, qr_img))
            info_text = f'URL: {self.display_url}\nCode: {self.pin_code}'
            if self.instruction:
                info_text = f'{self.instruction}\n' + info_text
            self.addControl(xbmcgui.ControlTextBox(850, 205, 580, 310, font='font12', textColor='0xFFE6EEF8')).setText(info_text)
            self.addControl(xbmcgui.ControlLabel(470, 540, 980, 35, 'Press Back / ESC to cancel', font='font12', textColor='0xFFB0C4DE'))
        except Exception as exc:
            xbmc.log(f'[RyuStream] QRAuthDialog UI error: {exc}', xbmc.LOGWARNING)
    def onAction(self, action):
        if action.getId() in (xbmcgui.ACTION_NAV_BACK, xbmcgui.ACTION_PREVIOUS_MENU, xbmcgui.ACTION_STOP, 92, 10):
            self.cancelled = True
            self.close()
# === RyuStream Resume / Fix Summary (2026-12-17) ===
# 1. Fixed NameError in authorize_service across AllDebrid, Real-Debrid,
#    Premiumize, Trakt, Simkl, TorBox, and Support (qr_target, verify_url, user_code).
# 2. Replaced TorBox manual API-key flow with OAuth Device Code Flow:
#    - Start: GET /v1/api/user/auth/device/start?app=RyuStream
#    - QR uses verification_url_complete; display uses friendly_verification_url
#    - Polls POST /v1/api/user/auth/device/token with interval/expires_in
#    - Auto-saves tb_apikey (manual Keyboard fallback only on failure)
# ===================================================
def authorize_service(srv_id, name, setting_id, on_success=None):
    monitor = xbmc.Monitor()
    try:
        if srv_id not in ('support', 'coffee') and setting_id:
            current_credential = ADDON.getSetting(setting_id).strip()
            if current_credential:
                confirmed = xbmcgui.Dialog().yesno(
                    f"Reauthorize {name}?",
                    f"{name} is already connected. Reauthorize and replace the saved credential?"
                )
                if not confirmed:
                    return
        if srv_id in ('support', 'coffee'):
            coffee_url = "https://" + "buymeacoffee.com" + "/ryustream"
            qr_dlg = QRAuthDialog('Support RyuStream Developer', coffee_url, 'buymeacoffee.com', 'THANK YOU!')
            xbmc.log(f'[RyuStream] QR show target={coffee_url} display=buymeacoffee.com code=NONE', xbmc.LOGINFO)
            xbmcgui.Dialog().notification('RyuStream QR', 'Scan QR for Buy Me a Coffee', xbmcgui.NOTIFICATION_INFO, 3000)
            qr_dlg.show()
            while not qr_dlg.cancelled and not monitor.abortRequested():
                xbmc.sleep(500)
            qr_dlg.close()
        elif srv_id == 'alldebrid':
            url = "https://" + "api." + "alldebrid.com" + "/v4/pin/get?agent=RyuStream"
            res = SESSION.get(url, headers={'User-Agent': 'RyuStream/3.0.0'}, timeout=5).json()
            data = res.get('data', dict())
            pin = data.get('pin', '')
            check = data.get('check', '')
            user_url = data.get('user_url') or ("https://" + "alldebrid.com" + "/pin/?pin=" + pin)
            base_url = data.get('base_url') or ("https://" + "alldebrid.com" + "/pin")
            if not pin:
                error = data.get('error') or res.get('error') or 'Authorization service returned no PIN'
                raise RuntimeError(f"AllDebrid: {error}")
            qr_dlg = QRAuthDialog('Authorize AllDebrid', user_url, base_url, pin)
            xbmc.log(f'[RyuStream] QR show target={user_url} display={base_url} code={pin}', xbmc.LOGINFO)
            xbmcgui.Dialog().notification('RyuStream QR', f'Code: {pin}', xbmcgui.NOTIFICATION_INFO, 3000)
            qr_dlg.show()
            for _ in range(60):
                if qr_dlg.cancelled or monitor.abortRequested():
                    break
                xbmc.sleep(2000)
                chk_url = "https://" + "api." + "alldebrid.com" + f"/v4/pin/check?agent=RyuStream&check={check}&pin={pin}"
                chk = SESSION.get(chk_url, headers={'User-Agent': 'RyuStream/3.0.0'}, timeout=8).json()
                if chk.get('data', dict()).get('activated'):
                    ADDON.setSetting('ad_apikey', chk.get('data', dict()).get('apikey', ''))
                    qr_dlg.close()
                    xbmcgui.Dialog().notification('AllDebrid', 'Connected via QR Code!', xbmcgui.NOTIFICATION_INFO, 4000)
                    if on_success:
                        on_success()
                    return
            qr_dlg.close()
        elif srv_id == 'realdebrid':
            url = "https://" + "api." + "real-debrid.com" + f"/oauth/v2/device/code?client_id={RD_CLIENT_ID}&new_credentials=yes"
            res = SESSION.get(url, timeout=5).json()
            dev_code = res.get('device_code', '')
            user_code = res.get('user_code', '')
            ver_url = res.get('verification_url') or ("https://" + "real-debrid.com" + "/device")
            direct_url = res.get('direct_verification_url') or ver_url
            if not dev_code:
                error = res.get('error') or res.get('error_description') or 'Authorization service returned no device code'
                raise RuntimeError(f"Real-Debrid: {error}")
            qr_dlg = QRAuthDialog('Authorize Real-Debrid', direct_url, ver_url, user_code)
            xbmc.log(f'[RyuStream] QR show target={direct_url} display={ver_url} code={user_code}', xbmc.LOGINFO)
            xbmcgui.Dialog().notification('RyuStream QR', f'Code: {user_code}', xbmcgui.NOTIFICATION_INFO, 3000)
            qr_dlg.show()
            for _ in range(60):
                if qr_dlg.cancelled or monitor.abortRequested():
                    break
                xbmc.sleep(2500)
                cred_url = "https://" + "api." + "real-debrid.com" + f"/oauth/v2/device/credentials?client_id={RD_CLIENT_ID}&code={dev_code}"
                cred_res = SESSION.get(cred_url, timeout=8)
                if cred_res.status_code == 200:
                    creds = cred_res.json()
                    tok_url = "https://" + "api." + "real-debrid.com" + "/oauth/v2/token"
                    tok_data = {
                        'client_id': creds['client_id'],
                        'client_secret': creds['client_secret'],
                        'code': dev_code,
                        'grant_type': 'http://' + 'oauth.net/grant_type/device/1.0'
                    }
                    tok_res = SESSION.post(tok_url, data=tok_data, timeout=8).json()
                    if tok_res.get('access_token'):
                        ADDON.setSetting('rd_apikey', str(tok_res['access_token']))
                        ADDON.setSetting('rd_client_id', str(creds.get('client_id') or ''))
                        ADDON.setSetting('rd_client_secret', str(creds.get('client_secret') or ''))
                        if tok_res.get('refresh_token'):
                            ADDON.setSetting('rd_refresh_token', str(tok_res['refresh_token']))
                        qr_dlg.close()
                        xbmcgui.Dialog().notification('Real-Debrid', 'Connected via QR Code!', xbmcgui.NOTIFICATION_INFO, 4000)
                        if on_success:
                            on_success()
                        return
            qr_dlg.close()
        elif srv_id == 'premiumize':
            url = "https://" + "www.premiumize.me/token"
            res = SESSION.post(url, data={'client_id': PM_CLIENT_ID, 'response_type': 'device_code'}, timeout=10).json()
            dev_code = res.get('device_code', '')
            user_code = res.get('user_code', '')
            ver_url = res.get('verification_uri') or ("https://" + "www.premiumize.me/device")
            if not dev_code:
                error = res.get('error') or 'Authorization service returned no device code'
                raise RuntimeError(f"Premiumize: {error}")
            qr_target, verify_url = f"{ver_url}?user_code={user_code}", ver_url
            qr_dlg = QRAuthDialog('Authorize Premiumize', qr_target, verify_url, user_code)
            xbmc.log(f'[RyuStream] QR show target={qr_target} display={verify_url} code={user_code}', xbmc.LOGINFO)
            xbmcgui.Dialog().notification('RyuStream QR', f'Code: {user_code}', xbmcgui.NOTIFICATION_INFO, 3000)
            qr_dlg.show()
            for _ in range(60):
                if qr_dlg.cancelled or monitor.abortRequested():
                    break
                xbmc.sleep(2500)
                tok_res = SESSION.post(url, data={'client_id': PM_CLIENT_ID, 'code': dev_code, 'grant_type': 'device_code'}, timeout=8).json()
                if tok_res.get('access_token'):
                    ADDON.setSetting('pm_apikey', tok_res['access_token'])
                    qr_dlg.close()
                    xbmcgui.Dialog().notification('Premiumize', 'Connected via QR Code!', xbmcgui.NOTIFICATION_INFO, 4000)
                    if on_success:
                        on_success()
                    return
            qr_dlg.close()
        elif srv_id == 'trakt':
            t_headers = {'Content-Type': 'application/json', 'trakt-api-version': '2', 'trakt-api-key': get_trakt_client_id()}
            url = "https://" + "api.trakt.tv/oauth/device/code"
            r = SESSION.post(url, json={'client_id': get_trakt_client_id()}, headers=t_headers, timeout=10)
            if not r.ok:
                raise RuntimeError(f"Trakt: HTTP {r.status_code}")
            res = r.json()
            dev_code = res.get('device_code', '')
            user_code = res.get('user_code', '')
            ver_url = res.get('verification_url') or ("https://" + "trakt.tv/activate")
            if not dev_code:
                raise RuntimeError("Trakt: Authorization service returned no device code")
            qr_target, verify_url = f"{ver_url}?code={user_code}", ver_url
            qr_dlg = QRAuthDialog('Authorize Trakt.tv', qr_target, verify_url, user_code)
            xbmc.log(f'[RyuStream] QR show target={qr_target} display={verify_url} code={user_code}', xbmc.LOGINFO)
            xbmcgui.Dialog().notification('RyuStream QR', f'Code: {user_code}', xbmcgui.NOTIFICATION_INFO, 3000)
            qr_dlg.show()
            for _ in range(60):
                if qr_dlg.cancelled or monitor.abortRequested():
                    break
                xbmc.sleep(3000)
                tok_url = "https://" + "api.trakt.tv/oauth/device/token"
                tok_res = SESSION.post(tok_url, json={'code': dev_code, 'client_id': get_trakt_client_id()}, headers=t_headers, timeout=8)
                if tok_res.status_code == 200:
                    ADDON.setSetting('trakt_token', tok_res.json().get('access_token', ''))
                    clear_watched_cache('trakt')
                    qr_dlg.close()
                    xbmcgui.Dialog().notification('Trakt.tv', 'Connected via QR Code!', xbmcgui.NOTIFICATION_INFO, 4000)
                    if on_success:
                        on_success()
                    return
            qr_dlg.close()
        elif srv_id == 'simkl':
            url = "https://" + "api." + "simkl.com" + f"/oauth/pin?client_id={SIMKL_CLIENT_ID}"
            res = SESSION.get(url, timeout=5).json()
            user_code = res.get('user_code', '')
            ver_url = res.get('verification_url') or ("https://" + "simkl.com" + "/pin")
            if not user_code:
                raise RuntimeError("Simkl: Authorization service returned no PIN")
            qr_target, verify_url = f"{ver_url}/{user_code}", ver_url
            qr_dlg = QRAuthDialog('Authorize Simkl', qr_target, verify_url, user_code)
            xbmc.log(f'[RyuStream] QR show target={qr_target} display={verify_url} code={user_code}', xbmc.LOGINFO)
            xbmcgui.Dialog().notification('RyuStream QR', f'Code: {user_code}', xbmcgui.NOTIFICATION_INFO, 3000)
            qr_dlg.show()
            for _ in range(60):
                if qr_dlg.cancelled or monitor.abortRequested():
                    break
                xbmc.sleep(3000)
                chk_url = "https://" + "api." + "simkl.com" + f"/oauth/pin/{user_code}?client_id={SIMKL_CLIENT_ID}"
                chk = SESSION.get(chk_url, timeout=8).json()
                if chk.get('result') == 'OK' and chk.get('access_token'):
                    ADDON.setSetting('simkl_token', chk['access_token'])
                    clear_watched_cache('simkl')
                    qr_dlg.close()
                    xbmcgui.Dialog().notification('Simkl', 'Connected via QR Code!', xbmcgui.NOTIFICATION_INFO, 4000)
                    if on_success:
                        on_success()
                    return
            qr_dlg.close()
        elif srv_id == 'wetrakr':
            api_base = 'https://api.wetrakr.com'
            qr_dlg = None
            failed = False
            try:
                code_response = SESSION.post(f'{api_base}/oauth/device/code', json={}, timeout=10)
                code_response.raise_for_status()
                code_data = code_response.json()
                device_code = str(code_data.get('device_code') or '')
                user_code = str(code_data.get('user_code') or '')
                verify_url = str(code_data.get('verification_url') or 'https://wetrakr.com/activate?platform=kodi')
                interval = max(2, min(15, int(code_data.get('interval') or 5)))
                expires_in = max(interval, min(900, int(code_data.get('expires_in') or 600)))
                if not device_code or not user_code:
                    raise RuntimeError('WeTrakr did not return a device code')
                separator = '&' if '?' in verify_url else '?'
                qr_target = f'{verify_url}{separator}code={urllib.parse.quote(user_code)}'
                qr_dlg = QRAuthDialog('Authorize WeTrakr', qr_target, verify_url, user_code)
                xbmc.log(f'[RyuStream] QR show target={qr_target} display={verify_url} code={user_code}', xbmc.LOGINFO)
                xbmcgui.Dialog().notification('RyuStream QR', f'Code: {user_code}', xbmcgui.NOTIFICATION_INFO, 3000)
                qr_dlg.show()
                deadline = time.time() + expires_in
                while time.time() < deadline and not qr_dlg.cancelled and not monitor.abortRequested():
                    xbmc.sleep(interval * 1000)
                    token_response = SESSION.post(f'{api_base}/oauth/device/token', json={'device_code': device_code}, timeout=8)
                    if token_response.status_code == 200:
                        access_token = str(token_response.json().get('access_token') or '')
                        if access_token:
                            ADDON.setSetting(setting_id, access_token)
                            qr_dlg.close()
                            xbmcgui.Dialog().notification('WeTrakr', 'Connected via device authorization!', xbmcgui.NOTIFICATION_INFO, 4000)
                            if on_success:
                                on_success()
                            return
                    else:
                        try:
                            token_error = token_response.json().get('error')
                        except Exception:
                            token_error = ''
                        if token_error not in ('authorization_pending', 'slow_down'):
                            raise RuntimeError(f'WeTrakr authorization: {token_error or token_response.status_code}')
                        if token_error == 'slow_down':
                            interval = min(15, interval + 2)
            except Exception as exc:
                xbmc.log(f'[RyuStream] WeTrakr device authorization failed: {exc}', xbmc.LOGWARNING)
                failed = True
            finally:
                if qr_dlg:
                    qr_dlg.close()
            if monitor.abortRequested():
                return
            if failed or (qr_dlg and not qr_dlg.cancelled):
                keyboard = xbmc.Keyboard(ADDON.getSetting(setting_id), 'Paste WeTrakr access token')
                keyboard.doModal()
                if keyboard.isConfirmed() and keyboard.getText().strip():
                    ADDON.setSetting(setting_id, keyboard.getText().strip())
                    xbmcgui.Dialog().notification('WeTrakr', 'Token saved. Watch history API is not available yet.', xbmcgui.NOTIFICATION_INFO, 4000)
                    if on_success:
                        on_success()
        elif srv_id == 'mdblist':
            client_id = (ADDON.getSetting('mdblist_client_id') or MDBLIST_CLIENT_ID).strip()
            if not client_id:
                keyboard = xbmc.Keyboard('', 'Enter MDBList OAuth Client ID (from your MDBList app)')
                keyboard.doModal()
                if not keyboard.isConfirmed() or not keyboard.getText().strip():
                    xbmcgui.Dialog().notification('MDBList', 'Client ID is required. Set it in MDBList settings first.', xbmcgui.NOTIFICATION_WARNING, 4500)
                    return
                client_id = keyboard.getText().strip()
                ADDON.setSetting('mdblist_client_id', client_id)
            code_response = SESSION.post(MDBLIST_OAUTH_DEVICE_URL, data={'client_id': client_id, 'scope': 'write'}, timeout=12)
            if not code_response.ok:
                detail = ''
                try:
                    body = code_response.json()
                    detail = body.get('error_description') or body.get('error') or body.get('message') or ''
                except Exception:
                    detail = (code_response.text or '').strip()
                raise RuntimeError(f'MDBList rejected Client ID (HTTP {code_response.status_code}) {detail}')
            device = code_response.json()
            device_code = str(device.get('device_code') or '')
            user_code = str(device.get('user_code') or '')
            verify_url = str(device.get('verification_uri') or device.get('verification_url') or 'https://mdblist.com/oauth/device').rstrip('/')
            interval = max(2, min(15, int(device.get('interval') or 5)))
            expires_in = max(interval, min(900, int(device.get('expires_in') or 300)))
            if not device_code or not user_code:
                raise RuntimeError('MDBList did not return an OAuth device code')
            qr_target = ''
            for key in ('verification_uri_complete', 'verification_url_complete', 'direct_verification_url', 'user_url'):
                value = str(device.get(key) or '').strip()
                if value.startswith(('https://', 'http://')):
                    qr_target = value
                    break
            if not qr_target:
                sep = '&' if '?' in verify_url else '?'
                qr_target = f'{verify_url}{sep}code={urllib.parse.quote(user_code)}' if user_code else verify_url
            qr_dlg = QRAuthDialog('Authorize MDBList', qr_target, verify_url, user_code, instruction=f'Open {verify_url} and enter code: {user_code}')
            xbmc.log(f'[RyuStream] QR show target={qr_target} display={verify_url} code={user_code}', xbmc.LOGINFO)
            xbmcgui.Dialog().notification('RyuStream QR', f'Code: {user_code}', xbmcgui.NOTIFICATION_INFO, 3000)
            qr_dlg.show()
            deadline = time.time() + expires_in
            try:
                while time.time() < deadline and not qr_dlg.cancelled and not monitor.abortRequested():
                    xbmc.sleep(interval * 1000)
                    token_response = SESSION.post(MDBLIST_OAUTH_TOKEN_URL, data={'grant_type': 'urn:ietf:params:oauth:grant-type:device_code', 'device_code': device_code, 'client_id': client_id}, timeout=10)
                    if token_response.status_code == 200:
                        tokens = token_response.json() or {}
                        access_token = str(tokens.get('access_token') or '').strip()
                        if access_token:
                            ADDON.setSetting('mdblist_token', access_token)
                            if tokens.get('refresh_token'):
                                ADDON.setSetting('mdblist_refresh', str(tokens.get('refresh_token') or ''))
                            user_label = 'MDBList User'
                            try:
                                profile_response = SESSION.get('https://api.mdblist.com/user', headers={'Authorization': f'Bearer {access_token}'}, timeout=12)
                                if profile_response.ok:
                                    profile = profile_response.json()
                                    if isinstance(profile, dict):
                                        user_label = str(profile.get('username') or profile.get('user_id') or 'MDBList User')
                            except Exception:
                                pass
                            ADDON.setSetting('mdblist_user', user_label)
                            qr_dlg.close()
                            xbmcgui.Dialog().notification('MDBList', 'Connected via device authorization!', xbmcgui.NOTIFICATION_INFO, 4000)
                            if on_success:
                                on_success()
                            return
                    else:
                        token_error = ''
                        try:
                            token_error = str((token_response.json() or {}).get('error') or '')
                        except Exception:
                            token_error = ''
                        if token_error == 'slow_down':
                            interval = min(15, interval + 2)
                        elif token_error not in ('authorization_pending', ''):
                            raise RuntimeError(f'MDBList authorization: {token_error or token_response.status_code}')
            finally:
                try:
                    qr_dlg.close()
                except Exception:
                    pass
            if not monitor.abortRequested() and not qr_dlg.cancelled:
                xbmcgui.Dialog().notification('MDBList', 'Authorization expired. Please try again.', xbmcgui.NOTIFICATION_WARNING, 4000)
        elif srv_id == 'torbox':
            api_base = 'https://api.torbox.app/v1/api'
            qr_dlg = None
            failed = False
            try:
                start_res = SESSION.get(f'{api_base}/user/auth/device/start?app=RyuStream', timeout=10)
                start_res.raise_for_status()
                body = start_res.json()
                data = body.get('data') if isinstance(body, dict) and isinstance(body.get('data'), dict) else body
                device_code = str(data.get('device_code') or '')
                user_code = str(data.get('code') or data.get('user_code') or '')
                base_verify = str(data.get('verification_url') or 'https://torbox.app/oauth/device?app=RyuStream')
                qr_target = str(data.get('verification_url_complete') or '')
                if not qr_target and user_code:
                    sep = '&' if '?' in base_verify else '?'
                    qr_target = f'{base_verify}{sep}code={urllib.parse.quote(user_code)}'
                if not qr_target:
                    qr_target = base_verify
                verify_url = str(data.get('friendly_verification_url') or base_verify)
                interval = max(2, min(15, int(data.get('interval') or 5)))
                expires_in = max(interval, min(900, int(data.get('expires_in') or 600)))
                if not device_code or not user_code:
                    raise RuntimeError(body.get('detail') or 'TorBox did not return a device code')
                qr_dlg = QRAuthDialog(
                    'Authorize TorBox', qr_target, verify_url, user_code,
                    instruction='Scan QR to open TorBox, then approve RyuStream.'
                )
                xbmc.log(f'[RyuStream] QR show target={qr_target} display={verify_url} code={user_code}', xbmc.LOGINFO)
                xbmcgui.Dialog().notification('RyuStream QR', f'Code: {user_code}', xbmcgui.NOTIFICATION_INFO, 3000)
                qr_dlg.show()
                deadline = time.time() + expires_in
                while time.time() < deadline and not qr_dlg.cancelled and not monitor.abortRequested():
                    xbmc.sleep(interval * 1000)
                    tok_res = SESSION.post(
                        f'{api_base}/user/auth/device/token',
                        json={'device_code': device_code},
                        timeout=10
                    )
                    if tok_res.status_code == 200:
                        tok_body = tok_res.json()
                        tok_data = tok_body.get('data') if isinstance(tok_body, dict) and isinstance(tok_body.get('data'), dict) else tok_body
                        api_key = str(tok_data.get('access_token') or tok_data.get('token') or '')
                        if api_key:
                            ADDON.setSetting(setting_id, api_key)
                            qr_dlg.close()
                            xbmcgui.Dialog().notification('TorBox', 'Connected via QR Code!', xbmcgui.NOTIFICATION_INFO, 4000)
                            if on_success:
                                on_success()
                            return
                    elif tok_res.status_code not in (400, 401, 403, 404, 429):
                        try:
                            detail = tok_res.json().get('detail') or tok_res.status_code
                        except Exception:
                            detail = tok_res.status_code
                        raise RuntimeError(f'TorBox authorization: {detail}')
            except Exception as exc:
                xbmc.log(f'[RyuStream] TorBox device authorization failed: {exc}', xbmc.LOGWARNING)
                failed = True
            finally:
                if qr_dlg:
                    qr_dlg.close()
            if monitor.abortRequested():
                return
            if failed:
                current = ADDON.getSetting(setting_id)
                kb = xbmc.Keyboard(current, f"Paste {name} API Key")
                kb.doModal()
                if kb.isConfirmed() and kb.getText().strip():
                    ADDON.setSetting(setting_id, kb.getText().strip())
                    xbmcgui.Dialog().notification(name, 'Saved Successfully!', xbmcgui.NOTIFICATION_INFO, 3000)
                    if on_success:
                        on_success()
    except Exception as e:
                xbmcgui.Dialog().notification(f'{name} Error', str(e)[:60], xbmcgui.NOTIFICATION_ERROR, 5000)
    except Exception as e:
        xbmcgui.Dialog().notification(f'{name} Error', str(e)[:60], xbmcgui.NOTIFICATION_ERROR, 5000)

class RyuHomeWindow(xbmcgui.WindowXMLDialog):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.loaded = False
        self.row1_mode = 'catalog'
        self.quality_mode = ADDON.getSetting('quality_filter') or 'All (4K / 1080p / 720p)'
    def onInit(self):
        xbmc.executebuiltin('Dialog.Close(busydialog)')
        xbmc.executebuiltin('Dialog.Close(busydialognocancel)')
        if ADDON.getSetting('asked_auto_start') != 'true':
            # Persist before showing the prompt so closing the window cannot cause repeat prompts.
            ADDON.setSetting('asked_auto_start', 'true')
            if xbmcgui.Dialog().yesno(
                    'Auto-Start RyuStream',
                    'Would you like RyuStream to launch automatically whenever Kodi starts? (You can change this later in RyuStream Settings > Startup.)'):
                ADDON.setSetting('auto_start_on_boot', 'true')
        try:
            self.getControl(102).setLabel(f"v{ADDON.getAddonInfo('version')}")
        except Exception:
            pass
        self.update_quality_button()
        if not self.loaded:
            self.loaded = True
            self.load_default_rows()
    def update_quality_button(self):
        pass
    def focus_panel_or_home(self, panel_id=5001):
        try:
            panel = self.getControl(panel_id)
            if panel.size() > 0:
                self.setFocusId(panel_id)
                return
        except Exception:
            pass
        self.setFocusId(901)
    def set_cloud_mode(self, enabled):
        if enabled:
            self.setProperty('cloud_mode', 'true')
        else:
            self.clearProperty('cloud_mode')
        self.getControl(8011).setVisible(not enabled)
        self.getControl(8010).setVisible(enabled)
        self.getControl(8012).setVisible(not enabled)
        self.set_provider_logos_visible(enabled)
    def set_provider_logos_visible(self, visible):
        for control_id in range(7001, 7019):
            try:
                self.getControl(control_id).setVisible(visible)
            except Exception:
                pass
    def populate_row(self, panel_id, label_id, endpoint, title, extra_params=None):
        if panel_id == 5001:
            self.row1_mode = 'catalog'
        self.getControl(label_id).setLabel(f"[B]{title}[/B]")
        params = dict(extra_params or {})
        anime_only = bool(params.pop('_anime_only', False))
        items = fetch_tmdb(endpoint, params)
        xbmc.log(f'[RYU-DBG] fetch_tmdb {endpoint} -> count={len(items) if isinstance(items, list) else type(items)}', xbmc.LOGINFO)
        hidden_ids = get_hidden_tmdb_ids()
        if anime_only:
            items = [item for item in items
                     if item.get('media_type') == 'tv'
                     and 16 in (item.get('genre_ids') or [])
                     and item.get('original_language') == 'ja']
        panel = self.getControl(panel_id)
        panel.reset()
        list_items = list()
        watched_ids = {}
        for watch_type in {item.get('media_type') or ('tv' if 'tv' in endpoint.lower() else 'movie') for item in items}:
            if watch_type in ('movie', 'tv'):
                watched_ids[watch_type] = get_watched_tmdb_ids(watch_type)
        for item in items:
            m_title = item.get('title') or item.get('name') or 'Unknown'
            year = (item.get('release_date') or item.get('first_air_date') or '')[:4]
            rating = str(round(float(item.get('vote_average', 0)), 1))
            plot = item.get('overview') or 'No overview available.'
            p_path = item.get('poster_path')
            b_path = item.get('backdrop_path')
            poster = ("https://" + "image." + "tmdb.org/t/p/w342" + p_path) if p_path else ''
            fanart = ("https://" + "image." + "tmdb.org/t/p/w1280" + b_path) if b_path else ''
            m_type = item.get('media_type') or ('tv' if 'tv' in endpoint else 'movie')
            if f'{m_type}:{item.get("id")}' in hidden_ids:
                continue
            li = xbmcgui.ListItem(label=str(m_title)[:145])
            li.setArt({'poster': poster, 'thumb': '', 'icon': poster, 'fanart': fanart})
            plot_text = str(item.get('overview') or '').strip()
            li.setProperty('subtitle', f"TMDb {rating}   |   {year}")
            li.setProperty('plot', plot_text)
            li.setProperty('year', year)
            li.setProperty('tmdb_id', str(item.get('id', '')))
            li.setProperty('media_type', m_type)
            watched, _res_info = apply_listitem_status(li, m_title, item.get('id'), media_type=m_type, synced_ids=watched_ids.get(m_type, set()), year=int(year) if str(year).isdigit() else 0, rating=float(rating) if str(rating).replace('.','',1).isdigit() else 0.0, plot=plot_text)

            list_items.append(li)
        xbmc.log(f'[RYU-DBG] panel={panel_id} built list_items={len(list_items)}', xbmc.LOGINFO)
        if list_items:
            panel.addItems(list_items)
    def load_default_rows(self):
        self.set_cloud_mode(False)
        self.populate_row(5001, 103, 'trending/all/week', 'TRENDING NOW')
        self.populate_row(5002, 104, 'movie/popular', 'POPULAR MOVIES')
        self.populate_row(5003, 105, 'discover/tv', 'POPULAR ANIME & SERIES', {'with_genres': '16', 'with_original_language': 'ja', 'sort_by': 'popularity.desc'})
        self.focus_panel_or_home(5001)
def _ryu_calc_next_episode(tmdb_id, season, episode):
    """Return the next aired/listed episode position, falling back to E+1."""
    next_season, next_episode = int(season), int(episode) + 1
    try:
        detail = fetch_tmdb_detail('tv', tmdb_id)
        season_count = int((detail or {}).get('number_of_seasons') or next_season)
        api_key = get_tmdb_key()
        url = f"https://api.themoviedb.org/3/tv/{tmdb_id}/season/{season}"
        response = SESSION.get(url, params={'api_key': api_key, 'language': 'en-US'}, timeout=8)
        if response.ok:
            season_data = response.json()
            episode_count = int(season_data.get('number_of_episodes') or len(season_data.get('episodes') or []))
            if episode_count and int(episode) >= episode_count and next_season < season_count:
                next_season, next_episode = next_season + 1, 1
    except Exception as exc:
        xbmc.log(f'[RyuStream] Could not determine next episode boundary: {exc}', xbmc.LOGDEBUG)
    return next_season, next_episode


    def get_next_episode(self, tmdb_id, season, episode):
        """Delegate next-episode calculation to shared helper."""
        return _ryu_calc_next_episode(tmdb_id, season, episode)
    def open_home_menu(self):
        self.set_cloud_mode(False)
        choices = [
            'Trending Movies', 'Trending TV Shows', 'Trending Anime',
            'Popular Movies', 'Popular TV Shows', 'Popular Anime'
        ]
        idx = xbmcgui.Dialog().select('Home', choices)
        if idx < 0:
            return
        self.open_home_category(idx)
    def open_home_category(self, idx):
        self.set_cloud_mode(False)
        catalog = [
            ('trending/movie/day', 'Trending Movies', {}),
            ('trending/tv/day', 'Trending TV Shows', {}),
            ('trending/tv/day', 'Trending Anime', {'_anime_only': True}),
            ('movie/popular', 'Popular Movies', {}),
            ('tv/popular', 'Popular TV Shows', {}),
            ('discover/tv', 'Popular Anime', {'with_genres': '16', 'with_original_language': 'ja', 'sort_by': 'popularity.desc'})
        ]
        endpoint, title, filters = catalog[idx]
        self.populate_row(5001, 103, endpoint, title, filters)
        for panel_id, label_id in ((5002, 104), (5003, 105)):
            self.getControl(panel_id).reset()
            self.getControl(label_id).setLabel('')
        self.focus_panel_or_home(5001)
    def open_settings_menu(self):
        self.set_cloud_mode(False)
        shortcuts = [
            ('Trending Movies', 'Home catalog', 'home:0', 'tile_discover_v4.png'),
            ('Trending TV Shows', 'Home catalog', 'home:1', 'tile_discover_v4.png'),
            ('Trending Anime', 'Home catalog', 'home:2', 'tile_anime_v4.png'),
            ('Popular Movies', 'Home catalog', 'home:3', 'tile_discover_v4.png'),
            ('Popular TV Shows', 'Home catalog', 'home:4', 'tile_discover_v4.png'),
            ('Popular Anime', 'Home catalog', 'home:5', 'tile_anime_v4.png'),
            ('Search Movies', 'Search', 'search:movie', 'tile_discover_v4.png'),
            ('Search TV Shows', 'Search', 'search:tv', 'tile_discover_v4.png'),
            ('Search Anime', 'Search', 'search:anime', 'tile_anime_v4.png'),
            ('Add-on Preferences', 'Debrid, subtitle and app settings', 'preferences', 'tile_quality_v4.png')
        ]
        built = []
        for title, subtitle, action, icon_name in shortcuts:
            icon_path = os.path.join(ADDON_PATH, 'resources', 'skins', 'Default', 'media', icon_name)
            item = xbmcgui.ListItem(label=title, label2=subtitle)
            item.setProperty('settings_action', action)
            item.setProperty('plot', f'{title} | {subtitle}')
            item.setArt({'poster': icon_path, 'thumb': icon_path, 'icon': icon_path})
            built.append(item)
        self.getControl(103).setLabel('[B]Settings | Shortcuts[/B]')
        for panel_id in (5001, 5002, 5003):
            self.getControl(panel_id).reset()
        self.getControl(5001).addItems(built)
        self.focus_panel_or_home(5001)
    def load_authorize_cards(self):
        self.set_cloud_mode(True)
        media_dir = MEDIA_PATH
        def make_card(srv_id, name, setting_id, img_name, is_key=False):
            val = ADDON.getSetting(setting_id).strip() if setting_id else ''
            status = 'Open support page' if srv_id == 'support' else ("CONNECTED" if val else ("Enter API Key" if is_key else "Scan QR Code"))
            icon_p = os.path.join(media_dir, img_name)
            li = xbmcgui.ListItem(label=name, label2=status)
            li.setProperty('srv_id', srv_id)
            li.setProperty('srv_icon', icon_p)
            li.setProperty('srv_name', name)
            li.setProperty('setting_id', setting_id)
            li.setProperty('plot', f"{name} โ| Status: {status}")
            li.setArt({'poster': icon_p, 'thumb': icon_p, 'icon': icon_p})
            return li
        # เน|เธ|เธงเธ|เธตเน| 1 (5001): Debrid Cloud Providers (4 เธ|เธฒเธฃเน|เธ|เธซเธฅเธฑเธ|)
        row1_cards = [
            make_card('alldebrid', 'AllDebrid', 'ad_apikey', 'alldebrid.png'),
            make_card('realdebrid', 'Real-Debrid', 'rd_apikey', 'realdebrid.png'),
            make_card('torbox', 'TorBox', 'tb_apikey', 'torbox.png'),
            make_card('premiumize', 'Premiumize', 'pm_apikey', 'premiumize.png')
        ]
        # Row 2 (6002): Watchlist providers plus the Buy Me a Coffee support card.
        row2_cards = [
            make_card('trakt', 'Trakt', 'trakt_token', 'trakt.png'),
            make_card('simkl', 'Simkl', 'simkl_token', 'simkl.png'),
            make_card('mdblist', 'MDBList', 'mdblist_token', 'mdblist.png'),
            make_card('wetrakr', 'WeTrakr', 'wetrakr_token', 'wetrakr.png'),
            make_card('support', 'Buy Me a Coffee', '', 'support.png')
        ]
        self.getControl(603).setLabel("Debrid Cloud Providers  |  Scan QR Code to Authorize")
        p1 = self.getControl(6001)
        p1.reset()
        p1.addItems(row1_cards)
        self.getControl(604).setLabel("Watchlist Sync & Support (Trakt | Simkl | MDBList | WeTrakr)")
        p2 = self.getControl(6002)
        p2.reset()
        p2.addItems(row2_cards)
        # เธ|เน|เธญเธ|เน|เธ|เธงเธ|เธตเน| 3 (5003) เธ|เธฑเน|เธงเธ|เธฃเธฒเธงเน|เธ|เธทเน|เธญเน|เธซเน|เน|เธ|เธ|เธฑเธชเธญเธขเธนเน|เน|เธ|เน| 2 เน|เธ|เธงเธ|เธตเน|เธชเธฐเธญเธฒเธ|เธ|เธฒ
        # Keep focus on the Debrid Cloud tab after rendering the provider rows.
    def handle_auth_click(self, srv_id, name, setting_id):
        authorize_service(srv_id, name, setting_id, on_success=self.load_authorize_cards)
    def play_media_item(self, li, episode_override=None, queue_after_current=False):
        m_title = li.getLabel()
        tmdb_id = li.getProperty('tmdb_id')
        m_type = li.getProperty('media_type') or 'movie'
        if m_type == 'episode':
            tmdb_id = li.getProperty('show_tmdb_id') or tmdb_id
            try:
                episode_override = (int(li.getProperty('season_number') or 1),
                                    int(li.getProperty('episode_number') or 1))
            except ValueError:
                episode_override = (1, 1)
            m_type = 'tv'
        # เธ|เธฃเธงเธ|เธชเธญเธ|เธงเน|เธฒเน|เธ|เธทเน|เธญเธกเธ|เน|เธญ Debrid เธญเธขเน|เธฒเธ|เธ|เน|เธญเธข 1 เธ|เธฃเธดเธ|เธฒเธฃเธซเธฃเธทเธญเธขเธฑเธ|
        has_debrid = any(
            ADDON.getSetting(k).strip() and ADDON.getSetting(en) != 'false'
            for k, en in (('ad_apikey', 'enable_ad'), ('rd_apikey', 'enable_rd'), ('pm_apikey', 'enable_pm'), ('tb_apikey', 'enable_tb'))
        )
        if not has_debrid:
            xbmcgui.Dialog().ok('Debrid Required', 'Please authorize AllDebrid, Real-Debrid, Premiumize, or TorBox in "Debrid Cloud (Authorize)" first.')
            self.load_authorize_cards()
            return
        season = 1
        episode = 1
        requested_episodes = [(season, episode)]
        if m_type == 'tv':
            if episode_override:
                season, episode = episode_override
            else:
                picker_backdrop = li.getArt('fanart') or li.getArt('poster')
                show_details = fetch_tmdb_detail('tv', tmdb_id) or {}
                seasons = [row for row in (show_details.get('seasons') or [])
                           if isinstance(row, dict) and int(row.get('episode_count') or 0) > 0]
                seasons.sort(key=lambda row: int(row.get('season_number') or 0))
                if not seasons:
                    xbmcgui.Dialog().notification('TV Episodes', 'Season information is unavailable for this show.',
                                                  xbmcgui.NOTIFICATION_WARNING, 3500)
                    return
                season_labels = []
                for row in seasons:
                    season_no = int(row.get('season_number') or 0)
                    season_name = row.get('name') or ('Specials' if season_no == 0 else f'Season {season_no}')
                    episode_count = int(row.get('episode_count') or 0)
                    season_labels.append(f'S{season_no:02d}  |  {season_name}  |  {episode_count} Episodes')
                _w_seasons, _w_indices = riyu_build_watched_sets(tmdb_id, 'tv', seasons)
                season_index = select_fullscreen_season(
                    f'{m_title}  |  | Select Season', picker_backdrop, seasons, watched_seasons=_w_seasons)
                if season_index < 0:
                    return
                season = int(seasons[season_index].get('season_number') or 0)
                season_details = fetch_tmdb_season(tmdb_id, season) or {}
                episodes = [row for row in (season_details.get('episodes') or [])
                            if isinstance(row, dict) and row.get('episode_number') is not None]
                episodes.sort(key=lambda row: int(row.get('episode_number') or 0))
                if not episodes:
                    xbmcgui.Dialog().notification('TV Episodes', 'Episode information is unavailable for this season.',
                                                  xbmcgui.NOTIFICATION_WARNING, 3500)
                    return
                episode_labels = []
                for row in episodes:
                    episode_no = int(row.get('episode_number') or 0)
                    episode_title = row.get('name') or f'Episode {episode_no}'
                    air_date = row.get('air_date') or ''
                    runtime = row.get('runtime')
                    detail_parts = []
                    if air_date:
                        _d = str(air_date).strip()
                        detail_parts.append(_d[:10] if len(_d) >= 10 else _d[:4])
                    if runtime:
                        detail_parts.append(f'{int(runtime)} min')
                    suffix = f"  |  {'  |  '.join(detail_parts)}" if detail_parts else ''
                    episode_labels.append(f'S{season:02d}E{episode_no:02d}  |  {episode_title}{suffix}')
                _tmdb_for_ep = locals().get('tmdb_id') or locals().get('tid') or ''
                _, _w_eps = riyu_build_watched_sets(_tmdb_for_ep, 'tv', season_no=season, total_episodes=len(episodes))
                _w_indices = [i for i, ep in enumerate(episodes) if int(ep.get('episode_number') or 0) in _w_eps]
                episode_index = select_fullscreen_row(
                    f'{m_title} | S{season:02d}',
                    picker_backdrop, episode_labels,
                    watched_indices=_w_eps, tmdb_id=_tmdb_for_ep, season_no=season, watched_episodes=_w_eps)
                if episode_index < 0:
                    return
                episode = int(episodes[episode_index].get('episode_number') or 1)
            requested_episodes = [(season, episode)]
        backdrop = li.getArt('fanart') or li.getArt('poster')
        internal_enabled = True
        external_allowed = ADDON.getSettingBool('enable_external_scraper')
        _scrape_heading = m_title
        try:
            if str(locals().get('m_type') or '').lower() == 'tv' and locals().get('tmdb_id'):
                _s_num = int(locals().get('season') or 0)
                _e_num = int(locals().get('episode') or 0)
                if _s_num > 0 and _e_num > 0:
                    _ep_title = ''
                    _s_details = locals().get('season_details')
                    if not isinstance(_s_details, dict) and 'fetch_tmdb_season' in globals():
                        _s_details = fetch_tmdb_season(locals().get('tmdb_id'), _s_num) or {}
                    if isinstance(_s_details, dict):
                        for _row in (_s_details.get('episodes') or []):
                            if isinstance(_row, dict) and int(_row.get('episode_number') or -1) == _e_num:
                                _ep_title = str(_row.get('name') or '').strip()
                                break
                    _ep_tag = f'S{_s_num:02d}E{_e_num:02d}'
                    if _ep_title:
                        _ep_tag += f' - {_ep_title}'
                    _scrape_heading = f'{m_title} | {_ep_tag}'
        except Exception:
            _scrape_heading = m_title
        scrape_dialog = ScrapeBackdropDialog(_scrape_heading, backdrop)
        scrape_dialog.update_status('Searching Internal Scrapers (Torrentio / Comet / Torz)...', '4K / 1080p / 720p')
        scrape_dialog.show()
        xbmc.sleep(50)
        result = {'streams': [], 'errors': [], 'cache_summary': None, 'phase': 'scrape'}
        def scrape(run_internal=True, run_external=False):
            global threading
            try:
                imdb_id = get_imdb_id(tmdb_id, m_type)
                if not imdb_id: raise RuntimeError('No IMDb ID')
                found = list(result['streams']) if run_external and not run_internal else []
                for s_no, e_no in requested_episodes:
                    ep_res = []
                    if run_internal:
                        ep_res.extend(search_internal_streams(imdb_id, m_type, s_no, e_no))
                    if run_external:
                        ep_res.extend(search_external_streams(m_title, li.getProperty('year'), imdb_id, m_type, s_no, e_no))
                    for st in ep_res:
                        st['_season'] = s_no
                        st['_episode'] = e_no
                    found.extend(ep_res)
                unique, seen = [], {}
                for st in found:
                    mag = st.get('magnet', '')
                    if not mag: continue
                    ih = re.search(r'btih:([^&]+)', mag, re.I)
                    dk = (str(st.get('source_type','')).lower(), ih.group(1).lower() if ih else mag.lower())
                    sn = f"{st.get('source_type','Scraper')} / {st.get('scraper','Unknown')}"
                    if dk in seen:
                        if sn not in unique[seen[dk]]['sources']: unique[seen[dk]]['sources'].append(sn)
                    else:
                        st['sources'] = [sn]; st['label'] = f"[{sn}] {st.get('name','Stream')}"[:220]
                        seen[dk] = len(unique); unique.append(st)
                result['streams'] = unique
            except Exception as e:
                result['errors'].append(str(e))
                xbmc.log(f'[RyuStream] next_ep scrape err={e!r}', xbmc.LOGWARNING)
            result['phase'] = 'cache'
            try: result['cache_summary'] = mark_provider_cache(result['streams'], get_imdb_id(tmdb_id, m_type), m_type, season, episode)
            except Exception as _ce:
                xbmc.log(f'[RyuStream] next_ep cache err={_ce!r}', xbmc.LOGWARNING)
                result['cache_summary'] = {'checked': [], 'errors': [], 'hits': 0, 'providers': {}}
            xbmc.log(f'[RyuStream] next_ep int done streams={len(result.get("streams") or [])} errs={result.get("errors")}', xbmc.LOGINFO)
        w = threading.Thread(target=scrape, args=(True, False), daemon=True); w.start()
        _w_deadline = time.monotonic() + 45.0
        _mon = xbmc.Monitor()
        while w.is_alive():
            if _mon.abortRequested(): break
            if time.monotonic() >= _w_deadline:
                scrape_dialog.update_status('Scraper timeout reached, finishing...', 'Using collected results')
                break
            xbmc.sleep(100)
        scrape_dialog.close()
        if w.is_alive():
            w.join(timeout=1.5)
        xbmc.log(f'[RyuStream] next_ep after_int alive={w.is_alive()} streams={len(result.get("streams") or [])}', xbmc.LOGINFO)
        ext_done = False
        while True:
            all_streams = result['streams']
            cache_summary = result.get('cache_summary') or {'checked': [], 'errors': [], 'hits': 0, 'providers': {}}
            counts = quality_counts(all_streams)
            source_counts = {'Internal': sum(1 for i in all_streams if any(s.startswith('Internal /') for s in i.get('sources',[]))), 'External': sum(1 for i in all_streams if any(s.startswith('External /') for s in i.get('sources',[])))}
            streams = balance_scraper_sources(apply_quality_filter(all_streams, self.quality_mode))
            streams.sort(key=lambda s: (0 if s.get('cache_status') == 'CACHED' else 1, 0 if ('[SEASON PACK]' in str(s.get('name', '')) or '[SEASON PACK]' in str(s.get('label', ''))) else 1))
            if not streams and ext_done:
                xbmcgui.Dialog().notification('RyuStream', 'No streams found.', xbmcgui.NOTIFICATION_INFO, 4000); return
            picker = None
            if not streams and not ext_done: sel = -2
            else:
                ext_st = 'Click top item / Press RIGHT' if not ext_done else str(source_counts['External'])
                display_streams = list(streams)
                has_ext_btn = False
                if not ext_done:
                    has_ext_btn = True
                    display_streams.insert(0, {'label': '[B][COLOR FFFFD700]+ Search External Scrapers (CocoScrapers)[/COLOR][/B]', 'name': '+ Search External Scrapers (CocoScrapers)', 'source_type': 'Action', 'scraper': 'External', 'sources': ['Action'], 'quality': '4K', 'size_gb': 0})
                picker = FullscreenStreamPickerDialog(m_title, backdrop, counts, display_streams, source_counts, ext_st, len(all_streams), all_streams=all_streams, cache_summary=cache_summary, can_search_external=(not ext_done))
                sel = picker.choose()
                if has_ext_btn and sel == 0:
                    sel = -2
                elif has_ext_btn and sel > 0:
                    sel -= 1
                if sel == -2:
                    ADDON.setSettingBool('enable_external_scraper', True)
                    if picker is not None: del picker
                    ext_done = True
                    xbmc.log(f'[RyuStream] next_ep ext start title={m_title!r} s={season} e={episode}', xbmc.LOGINFO)
                    ed = ScrapeBackdropDialog(m_title, backdrop); ed.update_status('Searching External Scrapers...', 'CocoScrapers'); ed.show()
                    ew = threading.Thread(target=scrape, args=(False, True), daemon=True); ew.start()
                    _ew_deadline = time.monotonic() + 30.0
                    _emon = xbmc.Monitor()
                    while ew.is_alive():
                        if _emon.abortRequested():
                            break
                        if time.monotonic() >= _ew_deadline:
                            ed.update_status('External scraper timeout reached...', 'Using collected results')
                            break
                        xbmc.sleep(100)
                    ed.close()
                    xbmc.log(f'[RyuStream] next_ep ext done rows={len(result.get("streams") or [])}', xbmc.LOGINFO)
                    continue
                if sel < 0: del picker; return
                break
        picker.show(); picker.show_resolving()
        stream_url = None
        resolved_stream_index = -1
        selected_provider = streams[sel].get('debrid_provider')
        attempt_indices = [sel]
        attempt_indices.extend([index for index, row in enumerate(streams) if index != sel and row.get('debrid_provider') == selected_provider][:4])
        attempt_indices.extend(index for index, row in enumerate(streams) if row.get('debrid_provider') != selected_provider)
        for attempt_number, curr_idx in enumerate(attempt_indices[:3], 1):
            target_stream = streams[curr_idx]
            provider_label = target_stream.get('provider_name') or target_stream.get('debrid_provider') or 'Debrid'
            source_labels = target_stream.get('sources') or []
            source_label = ' / '.join(str(label) for label in source_labels) or str(target_stream.get('source_type') or 'Scraper')
            picker.update_resolve_status(
                f'SOURCE: {source_label}  |  {provider_label}  |  {attempt_number}/{len(attempt_indices)}'
            )
            xbmc.sleep(50)
            try:
                stream_url = resolve_debrid_magnet(target_stream['magnet'], target_stream.get('debrid_provider'), target_stream.get('_season', season), target_stream.get('_episode', episode))
            except Exception as e:
                xbmc.log(f"[RyuStream] {provider_label} source index={curr_idx} resolve exception: {e}", xbmc.LOGWARNING)
                stream_url = None
            if stream_url:
                resolved_stream_index = curr_idx
                break
            else:
                xbmc.log(f'[RyuStream] {provider_label} source index={curr_idx} failed; continuing provider-priority fallback', xbmc.LOGWARNING)
        picker.close()
        del picker
        if not stream_url:
            xbmcgui.Dialog().notification('Debrid Error', 'All attempted stream sources failed to resolve', xbmcgui.NOTIFICATION_ERROR, 5000)
            return
        selected_stream = streams[resolved_stream_index]
        _ask_s = int(selected_stream.get('_season', season) or 0) if m_type == 'tv' else 0
        _ask_e = int(selected_stream.get('_episode', episode) or 0) if m_type == 'tv' else 0
        resume_start_sec = _ask_resume_start_seconds(m_type, tmdb_id, title=m_title, season=_ask_s, episode=_ask_e)
        _ryu_wait_resume_popup_closed()
        play_li = xbmcgui.ListItem(label=m_title, path=stream_url)
        set_video_info(play_li, m_title)
        sub_provider = ADDON.getSetting('subtitle_provider')
        manifest_url = ADDON.getSetting('submaker_url').strip()
        has_os = True
        if (sub_provider in ('0', '2') and manifest_url) or (sub_provider in ('1', '2') and has_os):
            try:
                subtitle_imdb_id = get_imdb_id(tmdb_id, m_type)
                stream_size = selected_stream.get('size_bytes')
                if stream_size is None and isinstance(selected_stream.get('size'), (int, float)):
                    stream_size = int(float(selected_stream['size']) * (1024 ** 3))
                hash_match = re.search(r'btih:([^&]+)', str(selected_stream.get('magnet') or ''), re.I)
                selected_season = int(selected_stream.get('_season', season))
                selected_episode = int(selected_stream.get('_episode', episode))
                rel_name = selected_stream.get('name') or selected_stream.get('label') or m_title
                subtitle_paths = []
                if sub_provider in ('1', '2') and has_os:
                    subtitle_paths.extend(get_opensubtitles_com(m_type, subtitle_imdb_id, selected_season, selected_episode, rel_name))
                if sub_provider in ('0', '2') and manifest_url:
                    subtitle_paths.extend(get_submaker_subtitles(
                        manifest_url, m_type, subtitle_imdb_id, selected_season, selected_episode,
                        rel_name, stream_size, hash_match.group(1) if hash_match else ''
                    ))
                if subtitle_paths:
                    _target_lang = _ryu_target_sub_lang()
                    subtitle_paths = _ryu_prepare_subtitles(subtitle_paths, _target_lang)
                    play_li.setSubtitles(subtitle_paths)
                    sub_names = ', '.join([os.path.basename(p) for p in subtitle_paths[:2]])
                    _src_lbl = 'OpenSubtitles' if sub_provider == '1' else ('SubMaker' if sub_provider == '0' else 'OpenSubtitles+SubMaker')
                    xbmcgui.Dialog().notification('RyuStream', f'{_src_lbl} subtitle ({_ryu_submaker_lang_code()}) load', xbmcgui.NOTIFICATION_INFO, 3500)
                    xbmc.log(f'[RyuStream] attached {len(subtitle_paths)} {_src_lbl} subtitle(s)', xbmc.LOGINFO)
            except Exception as exc:
                xbmc.log(f'[RyuStream] Could not attach subtitles: {exc}', xbmc.LOGWARNING)
        try:
            _logo_url = fetch_tmdb_clearlogo(m_type, tmdb_id)
            _poster_url = ''
            try:
                _tkey = get_tmdb_key()
                if _tkey and tmdb_id and m_type in ('movie', 'tv'):
                    _ck = f'tmdb_poster_v1_{m_type}_{tmdb_id}'
                    _cp = get_cache(_ck)
                    if isinstance(_cp, str):
                        _poster_url = _cp
                    else:
                        _resp = requests.get('https://api.themoviedb.org/3/' + f'{m_type}/{tmdb_id}', params={'api_key': _tkey}, timeout=6)
                        if _resp.ok:
                            _pp = (_resp.json() or {}).get('poster_path') or ''
                            if _pp:
                                _poster_url = 'https://image.tmdb.org/t/p/w500' + _pp
                        set_cache(_ck, _poster_url, ttl=86400)
            except Exception:
                pass
            _art = {}
            if _logo_url:
                _art['clearlogo'] = _logo_url
                _art['tvshow.clearlogo'] = _logo_url
            if _poster_url:
                _art['poster'] = _poster_url
                _art['tvshow.poster'] = _poster_url
                _art['thumb'] = _poster_url
                _art['icon'] = _poster_url
            if _art:
                play_li.setArt(_art)
            ADDON.setSetting('now_playing_clearlogo', _logo_url or '')
            ADDON.setSetting('now_playing_poster', _poster_url or '')
        except Exception:
            pass
        play_li.setProperty('media_type', m_type)
        play_li.setProperty('tmdb_id', str(tmdb_id or ''))
        _play_imdb_id = ''
        try:
            _raw_imdb = get_imdb_id(tmdb_id, m_type)
            if _raw_imdb:
                _play_imdb_id = str(_raw_imdb).strip()
                if _play_imdb_id.isdigit():
                    _play_imdb_id = 'tt' + _play_imdb_id
        except Exception:
            _play_imdb_id = ''
        if _play_imdb_id:
            try:
                _vtag = play_li.getVideoInfoTag()
                if _vtag:
                    _vtag.setUniqueIDs({'imdb': _play_imdb_id, 'tmdb': str(tmdb_id or '')}, 'imdb')
            except Exception:
                pass
            play_li.setProperty('imdb_id', _play_imdb_id)
            play_li.setProperty('imdbnumber', _play_imdb_id)
            try:
                xbmcgui.Window(10000).setProperty('ryustream.playing.imdb_id', _play_imdb_id)
            except Exception:
                pass
        ADDON.setSetting('watched_track_tmdb_id', str(tmdb_id or ''))
        ADDON.setSetting('watched_track_media_type', m_type)
        ADDON.setSetting('watched_track_path', stream_url)
        if m_type == 'tv':
            play_li.setProperty('season', str(season))
            play_li.setProperty('episode', str(episode))
        video_playlist = xbmc.PlayList(xbmc.PLAYLIST_VIDEO)
        if queue_after_current:
            video_playlist.add(stream_url, play_li)
        else:
            video_playlist.clear()
            video_playlist.add(stream_url, play_li)
            if m_type == 'tv' and ADDON.getSetting('scrape_next_episode_prompt') != 'false':
                ADDON.setSetting('next_episode_track_tmdb_id', str(tmdb_id or ''))
                ADDON.setSetting('next_episode_track_path', str(stream_url or ''))
            try:

                _tid_watch = str(tmdb_id or '').strip()
                if _tid_watch:
                    def _riyu_watch_worker(tid_val, _s_watch=0, _e_watch=0):
                        try:
                            _mon = xbmc.Monitor()
                            _pl = xbmc.Player()
                            _seen = False
                            _dur = 0.0
                            _pos = 0.0
                            for _ in range(15):
                                if _mon.abortRequested(): return
                                if _pl.isPlayingVideo():
                                    _seen = True
                                    break
                                _mon.waitForAbort(1.0)
                            if not _seen: return
                            while not _mon.abortRequested():
                                if not _pl.isPlayingVideo(): break
                                try:
                                    _p, _d = _riyu_safe_player_times(_pl)
                                    if _d > 0: _dur = _d
                                    if _p > 0: _pos = _p
                                except Exception:
                                    pass
                                _mon.waitForAbort(2.0)
                            if _dur <= 0 or (_pos / _dur) >= 0.80:
                                if str(tid_val or "").strip():
                                    _sq = __import__("sqlite3"); _os = __import__("os"); _tm = __import__("time")
                                    _dbp = _os.path.join(xbmcvfs.translatePath('special://userdata/addon_data/plugin.video.ryustream'), 'ryustream_cache.db')
                                    _conn = _sq.connect(_dbp, timeout=15)
                                    try:
                                        _now_ts = int(_tm.time())
                                        _tid_s = str(tid_val).strip()
                                        _conn.execute('REPLACE INTO watched_history (media_type, tmdb_id, watched_at) VALUES (?, ?, ?)', ('tv', _tid_s, _now_ts))
                                        _conn.execute(
                                            'CREATE TABLE IF NOT EXISTS watched_episodes ('
                                            'tmdb_id TEXT NOT NULL, season_no INTEGER NOT NULL, episode_no INTEGER NOT NULL, '
                                            'watched_at INTEGER NOT NULL, PRIMARY KEY (tmdb_id, season_no, episode_no))'
                                        )
                                        _conn.execute(
                                            'REPLACE INTO watched_episodes (tmdb_id, season_no, episode_no, watched_at) VALUES (?, ?, ?, ?)',
                                            (_tid_s, int(_s_watch), int(_e_watch), _now_ts)
                                        )
                                        _conn.commit()
                                        try:
                                            if '_riyu_scrobble_worker' in globals():
                                                _tid_w2988 = str(_tid_s).strip()
                                                if _tid_w2988:
                                                    _mt_w2988 = 'tv' if str('tv').lower() in ('tv', 'episode', 'show') else 'movie'
                                                    _ts_w2988 = int(_now_ts or 0)
                                                    __import__('threading').Thread(target=_riyu_scrobble_worker, args=(_mt_w2988, _tid_w2988, 0, 0, _ts_w2988), daemon=True).start()
                                        except Exception as _e_w2988:
                                            try:
                                                xbmc.log('[RyuStream] scrobble_spawn_err_w2988: %s' % _e_w2988, xbmc.LOGWARNING)
                                            except Exception:
                                                pass
                                    finally:
                                        _conn.close()
                        except Exception:
                            pass
                    _s_watch = int(season or 0)
                    _e_watch = int(episode or 0)
                    threading.Thread(target=_riyu_watch_worker, args=(_tid_watch, _s_watch, _e_watch), daemon=True).start()
            except Exception:
                pass
            if m_type == 'tv' and ADDON.getSetting('scrape_next_episode_prompt') != 'false':
                ADDON.setSetting('next_episode_track_tmdb_id', str(tmdb_id or ''))
                ADDON.setSetting('next_episode_track_season', str(season))
                ADDON.setSetting('next_episode_track_episode', str(episode))
                ADDON.setSetting('next_episode_track_title', m_title)
                ADDON.setSetting('next_episode_track_path', str(stream_url or ''))
                ADDON.setSetting('next_episode_prompted_path', '')
            ADDON.setSetting('next_episode_prompted_ep', '')
            try:
                _mon = xbmc.Monitor()
                _pl = xbmc.Player()
                _seen_play = False
                _dur = 0.0
                _pos = 0.0
                while not _mon.abortRequested():
                    if _pl.isPlayingVideo():
                        _seen_play = True
                        try:
                            _p, _d = _riyu_safe_player_times(_pl)
                            if _d > 0:
                                _dur = _d
                            if _p > 0:
                                _pos = _p
                        except Exception:
                            pass
                    elif _seen_play:
                        break
                    _mon.waitForAbort(1.0)
                if _seen_play and (_dur <= 0 or (_pos / _dur) >= 0.80):
                    _tid_tv = str(locals().get("tmdb_id") or locals().get("tid") or globals().get("tmdb_id") or globals().get("tid") or "").strip()
                    if _tid_tv:
                        _sq = __import__("sqlite3"); _os = __import__("os"); _tm = __import__("time")
                        _dbp = _os.path.join(xbmcvfs.translatePath('special://userdata/addon_data/plugin.video.ryustream'), 'ryustream_cache.db')
                        _conn = _sq.connect(_dbp, timeout=15)
                        try:
                            _now_ts = int(_tm.time())
                            _mt_tv = str(locals().get('media_type') or globals().get('media_type') or '').strip().lower()
                            _s_tv = int(locals().get('season') or globals().get('season') or 0)
                            _e_tv = int(locals().get('episode') or globals().get('episode') or 0)
                            if _s_tv <= 0 or _e_tv <= 0:
                                for _k_s, _k_e in (('last_played_season', 'last_played_episode'), ('watched_track_season', 'watched_track_episode'), ('next_episode_track_season', 'next_episode_track_episode')):
                                    try:
                                        _ts_v = int(ADDON.getSetting(_k_s) or 0)
                                        _te_v = int(ADDON.getSetting(_k_e) or 0)
                                        if _ts_v > 0 and _te_v > 0:
                                            _s_tv, _e_tv = _ts_v, _te_v
                                            break
                                    except Exception:
                                        pass
                            _is_tv = _riyu_is_tv_session(_mt_tv, _s_tv, _e_tv, locals(), globals())
                            if not _is_tv:
                                _conn.execute('REPLACE INTO watched_history (media_type, tmdb_id, watched_at) VALUES (?, ?, ?)', ('movie', _tid_tv, _now_ts))
                                _conn.execute('CREATE TABLE IF NOT EXISTS watched_movies (tmdb_id TEXT PRIMARY KEY, watched_at INTEGER NOT NULL)')
                                _conn.execute('REPLACE INTO watched_movies (tmdb_id, watched_at) VALUES (?, ?)', (_tid_tv, _now_ts))
                                _sc_mt = 'movie'
                            else:
                                _conn.execute('REPLACE INTO watched_history (media_type, tmdb_id, watched_at) VALUES (?, ?, ?)', ('tv', _tid_tv, _now_ts))
                                _conn.execute('CREATE TABLE IF NOT EXISTS watched_episodes (tmdb_id TEXT NOT NULL, season_no INTEGER NOT NULL, episode_no INTEGER NOT NULL, watched_at INTEGER NOT NULL, PRIMARY KEY (tmdb_id, season_no, episode_no))')
                                _conn.execute('REPLACE INTO watched_episodes (tmdb_id, season_no, episode_no, watched_at) VALUES (?, ?, ?, ?)', (_tid_tv, _s_tv, _e_tv, _now_ts))
                                _sc_mt = 'tv'
                            _conn.commit()
                        finally:
                            _conn.close()
                        try:
                            __import__('threading').Thread(target=_riyu_scrobble_worker, args=(_sc_mt, _tid_tv, _s_tv, _e_tv, _now_ts), daemon=True).start()
                        except Exception:
                                xbmc.log(f'[RyuStream] scrobble_spawn_err: {__import__("traceback").format_exc()}', xbmc.LOGWARNING)
            except Exception:
                pass
            else:
                ADDON.setSetting('next_episode_track_tmdb_id', '')
                ADDON.setSetting('next_episode_track_path', '')
        # Keep the selected episode in Kodi's video playlist so a scraped next
        # episode can be queued and start automatically when this one ends.
        if not queue_after_current:
            self.close()
        xbmc.sleep(150)
        if not queue_after_current:
            xbmc.log(f'[RyuStream] TV_PLAY_2972 q={queue_after_current} size={video_playlist.size()}', xbmc.LOGINFO)
            xbmc.Player().play(video_playlist)
            if resume_start_sec > 0:
                for _ in range(45):
                    xbmc.sleep(300)
                    if xbmc.Player().isPlayingVideo():
                        try:
                            if _riyu_safe_player_times()[0] >= 0.4:
                                xbmc.Player().seekTime(float(resume_start_sec))
                                break
                        except Exception:
                            pass
            if manifest_url:
                for _ in range(25):
                    xbmc.sleep(300)
                    if xbmc.Player().isPlayingVideo():
                        try:
                            xbmc.Player().showSubtitles(True)
                            subs = xbmc.Player().getAvailableSubtitleStreams() or []
                            if subs:
                                xbmc.Player().setSubtitleStream(len(subs) - 1)
                        except Exception:
                            pass
                        break
        elif m_type == 'tv':
            ADDON.setSetting('next_episode_track_tmdb_id', str(tmdb_id or ''))
            ADDON.setSetting('next_episode_track_path', str(stream_url or ''))
            ADDON.setSetting('next_episode_prompted_path', '')
            ADDON.setSetting('next_episode_prompted_ep', '')
            try:

                _tid_watch = str(tmdb_id or '').strip()
                if _tid_watch:
                    def _riyu_watch_worker(tid_val, _s_watch=0, _e_watch=0):
                        try:
                            _mon = xbmc.Monitor()
                            _pl = xbmc.Player()
                            _seen = False
                            _dur = 0.0
                            _pos = 0.0
                            for _ in range(15):
                                if _mon.abortRequested(): return
                                if _pl.isPlayingVideo():
                                    _seen = True
                                    break
                                _mon.waitForAbort(1.0)
                            if not _seen: return
                            while not _mon.abortRequested():
                                if not _pl.isPlayingVideo(): break
                                try:
                                    _p, _d = _riyu_safe_player_times(_pl)
                                    if _d > 0: _dur = _d
                                    if _p > 0: _pos = _p
                                except Exception:
                                    pass
                                _mon.waitForAbort(2.0)
                            if _dur <= 0 or (_pos / _dur) >= 0.80:
                                if str(tid_val or "").strip():
                                    _sq = __import__("sqlite3"); _os = __import__("os"); _tm = __import__("time")
                                    _dbp = _os.path.join(xbmcvfs.translatePath('special://userdata/addon_data/plugin.video.ryustream'), 'ryustream_cache.db')
                                    _conn = _sq.connect(_dbp, timeout=15)
                                    try:
                                        _now_ts = int(_tm.time())
                                        _tid_s = str(tid_val).strip()
                                        _s_num = int(_s_watch or 0)
                                        _e_num = int(_e_watch or 0)
                                        _mt_watch = 'tv' if (_s_num > 0 or _e_num > 0) else 'movie'
                                        if _mt_watch == 'movie' or (_mt_watch != 'tv' and _s_num <= 0 and _e_num <= 0):
                                            _conn.execute('REPLACE INTO watched_history (media_type, tmdb_id, watched_at) VALUES (?, ?, ?)', ('movie', _tid_s, _now_ts))
                                            _conn.execute('CREATE TABLE IF NOT EXISTS watched_movies (tmdb_id TEXT PRIMARY KEY, watched_at INTEGER NOT NULL)')
                                            _conn.execute('REPLACE INTO watched_movies (tmdb_id, watched_at) VALUES (?, ?)', (_tid_s, _now_ts))
                                        else:
                                            _conn.execute('REPLACE INTO watched_history (media_type, tmdb_id, watched_at) VALUES (?, ?, ?)', ('tv', _tid_s, _now_ts))
                                            _conn.execute('CREATE TABLE IF NOT EXISTS watched_episodes (tmdb_id TEXT NOT NULL, season_no INTEGER NOT NULL, episode_no INTEGER NOT NULL, watched_at INTEGER NOT NULL, PRIMARY KEY (tmdb_id, season_no, episode_no))')
                                            _conn.execute('REPLACE INTO watched_episodes (tmdb_id, season_no, episode_no, watched_at) VALUES (?, ?, ?, ?)', (_tid_s, _s_num, _e_num, _now_ts))
                                        _conn.commit()
                                    finally:
                                        _conn.close()
                                    try:
                                        _sc_mt_57 = 'movie' if _mt_watch == 'movie' else 'tv'
                                        _sc_s_57 = 0 if _sc_mt_57 == 'movie' else int(locals().get('_s_num') or season or 0)
                                        _sc_e_57 = 0 if _sc_mt_57 == 'movie' else int(locals().get('_e_num') or episode or 0)
                                        __import__('threading').Thread(target=_riyu_scrobble_worker, args=(_sc_mt_57, _tid_s, _sc_s_57, _sc_e_57, _now_ts), daemon=True).start()
                                    except Exception:
                                            xbmc.log(f'[RyuStream] scrobble_spawn_err: {__import__("traceback").format_exc()}', xbmc.LOGWARNING)
                        except Exception:
                            pass
                    try:
                        _s_watch = int(season or 0)
                        _e_watch = int(episode or 0)
                    except Exception:
                        _s_watch, _e_watch = 0, 0
                    threading.Thread(target=_riyu_watch_worker, args=(_tid_watch, _s_watch, _e_watch), daemon=True).start()
            except Exception:
                pass
            ADDON.setSetting('next_episode_track_season', str(season))
            ADDON.setSetting('next_episode_track_episode', str(episode))
            ADDON.setSetting('next_episode_track_title', m_title)
            ADDON.setSetting('next_episode_track_path', stream_url)
            ADDON.setSetting('next_episode_prompted_path', '')
            ADDON.setSetting('next_episode_prompted_ep', '')
            try:
                _mon = xbmc.Monitor()
                _pl = xbmc.Player()
                _seen_play = False
                _dur = 0.0
                _pos = 0.0
                while not _mon.abortRequested():
                    if _pl.isPlayingVideo():
                        _seen_play = True
                        try:
                            _p, _d = _riyu_safe_player_times(_pl)
                            if _d > 0:
                                _dur = _d
                            if _p > 0:
                                _pos = _p
                        except Exception:
                            pass
                    elif _seen_play:
                        break
                    _mon.waitForAbort(1.0)
                if _seen_play and (_dur <= 0 or (_pos / _dur) >= 0.80):
                    _tid_tv = str(locals().get("tmdb_id") or locals().get("tid") or globals().get("tmdb_id") or globals().get("tid") or "").strip()
                    if _tid_tv:
                        _sq = __import__("sqlite3"); _os = __import__("os"); _tm = __import__("time")
                        _now_ts = int(_tm.time())
                        _mt_tv = str(locals().get('media_type') or globals().get('media_type') or '').strip().lower()
                        _s_tv = int(locals().get('season') or globals().get('season') or 0)
                        _e_tv = int(locals().get('episode') or globals().get('episode') or 0)
                        _is_tv = _riyu_is_tv_session(_mt_tv, _s_tv, _e_tv, locals(), globals())
                        _sc_mt = 'tv' if _is_tv else 'movie'
                        _dbp = _os.path.join(xbmcvfs.translatePath('special://userdata/addon_data/plugin.video.ryustream'), 'ryustream_cache.db')
                        _conn = _sq.connect(_dbp, timeout=15)
                        try:
                            _conn.execute('REPLACE INTO watched_history (media_type, tmdb_id, watched_at) VALUES (?, ?, ?)', (_sc_mt, _tid_tv, _now_ts))
                            if not _is_tv:
                                _conn.execute('CREATE TABLE IF NOT EXISTS watched_movies (tmdb_id TEXT PRIMARY KEY, watched_at INTEGER NOT NULL)')
                                _conn.execute('REPLACE INTO watched_movies (tmdb_id, watched_at) VALUES (?, ?)', (_tid_tv, _now_ts))
                            else:
                                _conn.execute('CREATE TABLE IF NOT EXISTS watched_episodes (tmdb_id TEXT NOT NULL, season_no INTEGER NOT NULL, episode_no INTEGER NOT NULL, watched_at INTEGER NOT NULL, PRIMARY KEY (tmdb_id, season_no, episode_no))')
                                _conn.execute('REPLACE INTO watched_episodes (tmdb_id, season_no, episode_no, watched_at) VALUES (?, ?, ?, ?)', (_tid_tv, _s_tv, _e_tv, _now_ts))
                            _conn.commit()
                        finally:
                            _conn.close()
                        try:
                            __import__('threading').Thread(target=_riyu_scrobble_worker, args=(_sc_mt, _tid_tv, _s_tv, _e_tv, _now_ts), daemon=True).start()
                        except Exception:
                                xbmc.log(f'[RyuStream] scrobble_spawn_err: {__import__("traceback").format_exc()}', xbmc.LOGWARNING)
            except Exception:
                pass
    
# === RIYU_SCROBBLE_HELPER_V1 ===
import time
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
import json

def riyu_is_tv_session(media_type, season_val, episode_val, locals_map=None, globals_map=None):
    loc, glb = locals_map or {}, globals_map or {}
    mt = str(media_type or "").strip().lower()
    if mt in ("tv", "show", "episode", "series", "tvshow"): return True
    if mt in ("movie", "movies"): return False
    for k in ("tvshowtitle", "show_title", "season_no", "episode_no"):
        if loc.get(k) not in (None, "", 0, "0") or glb.get(k) not in (None, "", 0, "0"): return True
    try:
        return int(season_val or 0) > 0 or int(episode_val or 0) > 0
    except Exception:
        return False

def riyu_post(url, payload, headers, timeout=8):
    req = Request(url, data=json.dumps(payload).encode("utf-8"), headers=headers, method="POST")
    try:
        with urlopen(req, timeout=timeout) as r:
            return 200 <= int(getattr(r, "status", 200)) < 300
    except HTTPError as e:
        return False
    except (URLError, Exception):
        return False

def riyu_build_req(prov, mt, tid, s_no, e_no, ts, get_set):
    tv = int(tid) if str(tid).isdigit() else str(tid)
    if prov == "trakt":
        tok = get_set(["trakt_token", "trakt_access_token"])
        cid = get_set(["trakt_client_id", "trakt_api_key"])
        if not cid:
            try:
                fn = globals().get("get_trakt_client_id")
                cid = str(fn() if callable(fn) else (globals().get("TRAKT_CLIENT_ID") or "")).strip()
            except Exception:
                cid = ""
        if not (tok and cid): return None
        iso = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(ts))
        body = {"movies": [{"ids": {"tmdb": tv}, "watched_at": iso}]} if mt == "movie" else {"shows": [{"ids": {"tmdb": tv}, "seasons": [{"number": s_no, "episodes": [{"number": e_no, "watched_at": iso}]}]}]}
        return ("https://api.trakt.tv/sync/history", body, {"Content-Type": "application/json", "Authorization": f"Bearer {tok}", "trakt-api-version": "2", "trakt-api-key": cid, "User-Agent": "RyuStream-Kodi"})
    if prov == "simkl":
        tok = get_set(["simkl_token", "simkl_access_token"])
        cid = get_set(["simkl_client_id", "simkl_api_key"])
        if not cid:
            try:
                cid = str(globals().get("SIMKL_CLIENT_ID") or "").strip()
            except Exception:
                cid = ""
        if not (tok and cid): return None
        sql = time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime(ts))
        body = {"movies": [{"ids": {"tmdb": str(tid)}, "watched_at": sql}]} if mt == "movie" else {"shows": [{"ids": {"tmdb": str(tid)}, "episodes": [{"season": s_no, "episode": e_no}]}]}
        return (f"https://api.simkl.com/sync/history?client_id={cid}", body, {"Content-Type": "application/json", "Authorization": f"Bearer {tok}", "User-Agent": "RyuStream-Kodi"})
    if prov == "mdblist":
        tok = get_set(["mdblist_token", "mdblist_api_key"])
        if not tok: return None
        body = {"movies": [{"ids": {"tmdb": tv}}]} if mt == "movie" else {"shows": [{"ids": {"tmdb": tv}, "seasons": [{"number": s_no, "episodes": [{"number": e_no}]}]}]}
        headers = {"Content-Type": "application/json", "User-Agent": "RyuStream-Kodi"}
        if len(tok) > 40 or "." in tok or bool(get_set(["mdblist_refresh"])):
            headers["Authorization"] = f"Bearer {tok}"
            return ("https://api.mdblist.com/sync/watched", body, headers)
        return (f"https://api.mdblist.com/sync/watched?apikey={tok}", body, headers)
    if prov == "wetrakr":
        tok = get_set(["wetrakr_token", "wetrakr_access_token"])
        if not tok: return None
        cid = get_set(["wetrakr_client_id", "wetrakr_api_key"])
        if not cid:
            try:
                cid = str(globals().get("WETRAKR_CLIENT_ID") or "").strip()
            except Exception:
                cid = ""
        iso = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(ts))
        body = {"movies": [{"ids": {"tmdb": tv}, "watched_at": iso}]} if mt == "movie" else {"shows": [{"ids": {"tmdb": tv}, "seasons": [{"number": s_no, "episodes": [{"number": e_no, "watched_at": iso}]}]}]}
        headers = {"Content-Type": "application/json", "Authorization": f"Bearer {tok}", "wetrakr-api-version": "1", "User-Agent": "RyuStream"}
        if cid:
            headers["wetrakr-api-key"] = cid
        return ("https://api.wetrakr.com/sync/history", body, headers)
    return None

def _riyu_is_tv_session(media_type, season_val, episode_val, locals_map=None, globals_map=None):
    return riyu_is_tv_session(media_type, season_val, episode_val, locals_map, globals_map)

def _riyu_scrobble_worker(media_type, tmdb_id, season_no=0, episode_no=0, watched_at=None):
    import os, sqlite3, time
    try:
        pass
        tid = str(tmdb_id or "").strip()
        if not tid: return
        mt = "tv" if str(media_type or "").strip().lower() == "tv" else "movie"
        ts, s_no, e_no = int(watched_at or time.time()), int(season_no or 0), int(episode_no or 0)
        try:
            import threading as _th_sg
            global _RYU_SCROBBLE_LAST_TV, _RYU_SCROBBLE_LOCK
            if '_RYU_SCROBBLE_LOCK' not in globals():
                _RYU_SCROBBLE_LOCK = _th_sg.Lock()
            if '_RYU_SCROBBLE_LAST_TV' not in globals():
                _RYU_SCROBBLE_LAST_TV = {}
            _now_sg = time.time()
            with _RYU_SCROBBLE_LOCK:
                if mt == 'tv':
                    _RYU_SCROBBLE_LAST_TV[tid] = _now_sg
                elif mt == 'movie' and (_now_sg - _RYU_SCROBBLE_LAST_TV.get(tid, 0.0)) < 10.0:
                    return
        except Exception:
            pass
        def get_set(keys):
            for k in keys:
                try:
                    v = ADDON.getSetting(k)
                    if v and str(v).strip(): return str(v).strip()
                except Exception: pass
            return ""
        try:
            _base_dir = xbmc.translatePath("special://userdata/addon_data/plugin.video.ryustream") if hasattr(xbmc, "translatePath") else xbmcvfs.translatePath("special://userdata/addon_data/plugin.video.ryustream")
        except Exception:
            _base_dir = xbmcvfs.translatePath("special://userdata/addon_data/plugin.video.ryustream")
        dbp = os.path.join(_base_dir, "ryustream_cache.db")
        try:
            xbmc.log("[RyuStream] scrobble_worker start mt=%s tid=%s s=%s e=%s db=%s" % (mt, tid, s_no, e_no, dbp), xbmc.LOGINFO)
        except Exception:
            pass
        conn = sqlite3.connect(dbp, timeout=15)
        try:
            conn.execute("CREATE TABLE IF NOT EXISTS scrobble_queue (id INTEGER PRIMARY KEY AUTOINCREMENT, provider TEXT, media_type TEXT, tmdb_id TEXT, season_no INTEGER DEFAULT 0, episode_no INTEGER DEFAULT 0, watched_at INTEGER, attempts INTEGER DEFAULT 0, created_at INTEGER)")
            queued = conn.execute("SELECT id, provider, media_type, tmdb_id, season_no, episode_no, watched_at, attempts FROM scrobble_queue WHERE attempts < 5 ORDER BY id ASC LIMIT 10").fetchall()
            conn.commit()
        finally:
            conn.close()
        _sc_lock = getattr(globals(), "_RIYU_SC_LOCK", None)
        if _sc_lock is None:
            _sc_lock = __import__("threading").Lock()
            globals()["_RIYU_SC_LOCK"] = _sc_lock
        _sc_seen = globals().get("_RIYU_SC_SEEN")
        if _sc_seen is None:
            _sc_seen = {}
            globals()["_RIYU_SC_SEEN"] = _sc_seen
        _sc_key = (mt, str(tid), int(s_no or 0), int(e_no or 0))
        _sc_now = time.time()
        with _sc_lock:
            _prev = _sc_seen.get(_sc_key, 0.0)
            if _sc_now - _prev < 20.0:
                xbmc.log("[RyuStream] scrobble_dedup_skip key=%s dt=%.1fs" % (_sc_key, _sc_now - _prev), xbmc.LOGINFO)
                return
            _sc_seen[_sc_key] = _sc_now
        done, bump, failed, skipped = [], [], [], []
        for qid, prov, qmt, qtid, qs, qe, qts, qatt in queued:
            spec = riyu_build_req(prov, qmt, qtid, int(qs or 0), int(qe or 0), int(qts or ts), get_set)
            if not spec:
                skipped.append(prov)
                continue
            try:
                ok = bool(riyu_post(*spec))
            except Exception as _pe:
                ok = False
                xbmc.log("[RyuStream] scrobble_post_err prov=%s qid=%s err=%s" % (prov, qid, _pe), xbmc.LOGWARNING)
            if ok:
                done.append(qid)
            else:
                bump.append((int(qatt or 0) + 1, qid))
        for prov in ("trakt", "simkl", "mdblist", "wetrakr"):
            spec = riyu_build_req(prov, mt, tid, s_no, e_no, ts, get_set)
            if not spec:
                skipped.append(prov)
                continue
            try:
                ok = bool(riyu_post(*spec))
            except Exception as _pe:
                ok = False
                xbmc.log("[RyuStream] scrobble_post_err prov=%s mt=%s tid=%s err=%s" % (prov, mt, tid, _pe), xbmc.LOGWARNING)
            if not ok:
                failed.append(prov)
        conn = sqlite3.connect(dbp, timeout=15)
        try:
            for qid in done:
                conn.execute("DELETE FROM scrobble_queue WHERE id = ?", (qid,))
            for na, qid in bump:
                conn.execute("UPDATE scrobble_queue SET attempts = ? WHERE id = ?", (na, qid))
            now_ts = int(time.time())
            enqueued = 0
            for prov in failed:
                exists = conn.execute(
                    "SELECT 1 FROM scrobble_queue WHERE provider=? AND media_type=? AND tmdb_id=? AND season_no=? AND episode_no=? AND attempts < 5 LIMIT 1",
                    (prov, mt, tid, s_no, e_no),
                ).fetchone()
                if not exists:
                    conn.execute(
                        "INSERT INTO scrobble_queue (provider, media_type, tmdb_id, season_no, episode_no, watched_at, attempts, created_at) VALUES (?,?,?,?,?,?,1,?)",
                        (prov, mt, tid, s_no, e_no, ts, now_ts),
                    )
                    enqueued += 1
            conn.commit()
        finally:
            conn.close()
        xbmc.log("[RyuStream] scrobble_summary mt=%s tid=%s done=%d bump=%d failed=%s enq=%d skip=%s" % (mt, tid, len(done), len(bump), failed, enqueued, sorted(set(skipped))), xbmc.LOGINFO)
    except Exception as e:
        try:
            xbmc.log("[RyuStream] scrobble_worker err: %s" % e, xbmc.LOGWARNING)
        except Exception:
            pass
# === END RIYU_SCROBBLE_HELPER_V1 ===

    def select_quality_filter(self):
        options = (
            'All (4K / 1080p / 720p)',
            '1080p & 720p Only (No 4K - Low RAM TV)',
            '1080p Full HD Only',
            '4K UHD / HDR Only',
            '720p HD Only (Fastest)'
        )
        idx = xbmcgui.Dialog().select('Select Preferred Video Quality', list(options))
        if idx >= 0:
            self.quality_mode = options[idx]
            ADDON.setSetting('quality_filter', self.quality_mode)
            self.update_quality_button()
            xbmcgui.Dialog().notification('Quality Filter', self.quality_mode, xbmcgui.NOTIFICATION_INFO, 3000)
    def open_search_dialog(self, mode=None):
        self.set_cloud_mode(False)
        modes = ['Search Movies', 'Search TV Shows', 'Search Anime']
        mode_idx = {'movie': 0, 'tv': 1, 'anime': 2}.get(mode, -1)
        if mode_idx < 0:
            mode_idx = xbmcgui.Dialog().select('Search', modes)
            if mode_idx < 0:
                return
        mode = ('movie', 'tv', 'anime')[mode_idx]
        kb = xbmc.Keyboard('', modes[mode_idx])
        kb.doModal()
        if not kb.isConfirmed():
            return
        query = kb.getText().strip()
        if not query:
            return
        endpoint = 'search/movie' if mode == 'movie' else ('search/tv' if mode == 'tv' else 'search/multi')
        params = {'query': query}
        if mode == 'anime':
            params['_anime_only'] = True
        self.populate_row(5001, 103, endpoint, f'{modes[mode_idx]}: {query}', params)
        self.focus_panel_or_home(5001)
    def open_discover_menu(self):
        self.set_cloud_mode(False)
        try:
            # เธซเธ|เน|เธฒเน|เธกเธ|เธนเธซเธฅเธฑเธ|เน|เธฃเธตเธขเธ|เธฅเธ|เธกเธฒเน|เธซเธกเธทเธญเธ| Homelander / Fen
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
            s_idx = xbmcgui.Dialog().select(f'Discover | {cat_name}', sub_menu)
            if s_idx < 0:
                return
            sub_name = sub_menu[s_idx]
            is_movie = (m_idx == 0)
            is_anime = (m_idx == 2)
            m_type = 'movie' if is_movie else 'tv'
            # 1. Trending Today
            if s_idx == 0:
                if is_anime:
                    self.populate_row(5001, 103, 'discover/tv', 'Anime | Trending Today', {'with_genres': '16', 'with_original_language': 'ja', 'sort_by': 'popularity.desc'})
                else:
                    self.populate_row(5001, 103, f'trending/{m_type}/day', f'{cat_name} | Trending Today')
                self.focus_panel_or_home(5001)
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
                self.populate_row(5001, 103, f'discover/{m_type}', f'{cat_name} | {lbl}', params)
                self.focus_panel_or_home(5001)
                return
            # 3. Genres (เน|เธฃเธตเธขเธ|เธฃเธฒเธขเธ|เธฒเธฃเน|เธ|เธงเธซเธ|เธฑเธ|เธฅเธ|เธกเธฒเน|เธซเน|เน|เธฅเธทเธญเธ|)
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
                g_idx = xbmcgui.Dialog().select(f'{cat_name} | Genres', [g[0] for g in genres])
                if g_idx < 0:
                    return
                g_label, g_id = genres[g_idx]
                params = {'with_genres': g_id, 'sort_by': 'popularity.desc', 'vote_count.gte': 30}
                if is_anime:
                    params['with_genres'] = f'16,{g_id}' if g_id != '16' else '16'
                    params['with_original_language'] = 'ja'
                self.populate_row(5001, 103, f'discover/{m_type}', f'{cat_name} | {g_label}', params)
                self.focus_panel_or_home(5001)
                return
            # 4. Years (เน|เธฃเธตเธขเธ|เธฃเธฒเธขเธ|เธฒเธฃเธ|เธตเธฅเธ|เธกเธฒเน|เธซเน|เน|เธฅเธทเธญเธ|)
            if s_idx == 5:
                years = ['2026', '2025', '2024', '2023', '2022', '2021', '2020', '2019', '2018', '2015']
                y_idx = xbmcgui.Dialog().select(f'{cat_name} | Years', years)
                if y_idx < 0:
                    return
                yr = years[y_idx]
                yr_key = 'primary_release_year' if is_movie else 'first_air_date_year'
                params = {yr_key: yr, 'sort_by': 'popularity.desc', 'vote_count.gte': 20}
                if is_anime:
                    params['with_genres'] = '16'
                    params['with_original_language'] = 'ja'
                self.populate_row(5001, 103, f'discover/{m_type}', f'{cat_name} | Year {yr}', params)
                self.focus_panel_or_home(5001)
                return
        except Exception as e:
            xbmcgui.Dialog().notification('Discover Error', str(e)[:60], xbmcgui.NOTIFICATION_ERROR, 4000)
    def open_cloud_lists_menu(self):
        self.set_cloud_mode(False)
        if not hasattr(self, '_lists_cache'):
            self._lists_cache = dict()
        trakt_tok = ADDON.getSetting('trakt_token').strip()
        simkl_tok = ADDON.getSetting('simkl_token').strip()
        mdb_token = ADDON.getSetting('mdblist_token').strip()
        wetrakr_tok = ADDON.getSetting('wetrakr_token').strip()
        # Follow the attached menu tree: choose an authorized service first,
        # then its own list/status categories. Keep this list lightweight and
        # avoid exposing disconnected accounts.
        service_order = (
            ('mdblist', 'MDBList'), ('trakt', 'Trakt'),
            ('simkl', 'Simkl'), ('wetrakr', 'WeTrakr')
        )
        services = [(key, name) for key, name in service_order if is_list_service_authorized(key)]
        if not services:
            xbmcgui.Dialog().notification('My Lists', 'Authorize an account in Tools > Settings > Accounts first.', xbmcgui.NOTIFICATION_WARNING, 4000)
            return
        service_idx = xbmcgui.Dialog().select('My Lists', [f'[{name}]' for _, name in services] + ['[Refresh & Clear Cache]'])
        if service_idx < 0:
            return
        if service_idx == len(services):
            self._lists_cache.clear()
            clear_watched_cache()
            xbmcgui.Dialog().notification('My Lists', 'Cache cleared!', xbmcgui.NOTIFICATION_INFO, 2000)
            return
        prov, service_name = services[service_idx]
        if prov == 'mdblist':
            categories = [('My Watchlist (Movies)', 'watchlist_movie'),
                          ('My Watchlist (TV Shows)', 'watchlist_tv'),
                          ('My Library (Movies)', 'library_movie'),
                          ('My Library (TV Shows)', 'library_tv'),
                          ('My Lists', 'lists/user'), ('Liked Lists', 'lists/liked'),
                          ('Top / Popular Lists', 'lists/top'), ('Search MDBList', 'lists/search')]
            cat_idx = xbmcgui.Dialog().select('MDBList', [name for name, _ in categories])
            if cat_idx < 0:
                return
            mode = categories[cat_idx][1]
        elif prov == 'trakt':
            categories = [
                ('My Lists: Watchlist (Movies)', 'w_movie'), ('My Lists: Watchlist (TV Shows)', 'w_tv'),
                ('My Lists: Collection (Movies)', 'c_movie'), ('My Lists: Collection (TV Shows)', 'c_tv'),
                ('My Lists: Custom Lists', 'custom'), ('Liked Lists', 'liked'),
                ('Trending Lists', 'trending'), ('Popular Lists', 'popular'),
                ('Recommendations (Movies)', 'rec_movie'), ('Recommendations (TV Shows)', 'rec_tv'),
                ('History / Progress: Next Episodes', 'next_episodes'),
                ('History / Progress: In Progress Episodes', 'inprogress_episodes'),
                ('History / Progress: Watched Movies', 'watched_movie'),
                ('History / Progress: Watched TV Shows', 'watched_tv')]
            cat_idx = xbmcgui.Dialog().select('Trakt', [name for name, _ in categories])
            if cat_idx < 0:
                return
            mode = categories[cat_idx][1]
        elif prov == 'simkl':
            media = [('Movies', 'movies'), ('TV Shows', 'shows'), ('Anime', 'anime')]
            media_idx = xbmcgui.Dialog().select('Simkl', [name for name, _ in media])
            if media_idx < 0:
                return
            media_name, media_key = media[media_idx]
            statuses = [('Plan to Watch', 'plantowatch'), ('Watching', 'watching'),
                        ('On Hold', 'hold'), ('Completed', 'completed'), ('Dropped', 'dropped')]
            status_idx = xbmcgui.Dialog().select(f'Simkl: {media_name}', [name for name, _ in statuses])
            if status_idx < 0:
                return
            mode = f'{media_key}:{statuses[status_idx][1]}'
        else:
            media = [('Movies', 'movies'), ('TV Shows', 'shows'), ('Anime', 'anime')]
            media_idx = xbmcgui.Dialog().select('WeTrakr', [name for name, _ in media])
            if media_idx < 0:
                return
            media_name, media_key = media[media_idx]
            statuses = [('Watchlist', 'planning'), ('Watching', 'watching'), ('On Hold', 'waiting'),
                        ('In Progress', 'playing'), ('Watched', 'watched'), ('Dropped', 'dropped'),
                        ('Favorites', 'favorites'), ('Custom Lists', 'custom')]
            status_idx = xbmcgui.Dialog().select(f'WeTrakr: {media_name}', [name for name, _ in statuses])
            if status_idx < 0:
                return
            mode = f'{media_key}:{statuses[status_idx][1]}'
        header_lbl = f'{service_name}: {mode}'
        cache_key = f"{prov}_{mode}"
        if cache_key in self._lists_cache and mode not in ('custom', 'lists/user', 'lists/liked', 'lists/top', 'lists/search'):
            items, lbl = self._lists_cache[cache_key]
            self.getControl(103).setLabel(lbl)
            p = self.getControl(5001)
            p.reset()
            p.addItems(items)
            self.focus_panel_or_home(5001)
            return
        s = chr(47)
        raw_entries = list()
        raw_episode_entries = list()
        pDlg = xbmcgui.DialogProgress()
        pDlg.create('RyuStream Cloud Lists', f'Loading {header_lbl}...')
        pDlg.update(35)
        try:
            if prov == 'trakt':
                t_base = "https:" + s + s + "api." + "trakt.tv"
                cid = get_trakt_client_id()
                hdr = {'Content-Type': 'application/json', 'trakt-api-version': '2', 'trakt-api-key': cid, 'Authorization': f'Bearer {trakt_tok}'}
                if mode == 'w_movie':
                    for x in SESSION.get(f"{t_base}/sync/watchlist/movies", headers=hdr, timeout=8).json():
                        m = x.get('movie', dict())
                        if m.get('ids', {}).get('tmdb'):
                            raw_entries.append((m['ids']['tmdb'], 'movie', m.get('title', '')))
                elif mode == 'w_tv':
                    for x in SESSION.get(f"{t_base}/sync/watchlist/shows", headers=hdr, timeout=8).json():
                        sh = x.get('show', dict())
                        if sh.get('ids', {}).get('tmdb'):
                            raw_entries.append((sh['ids']['tmdb'], 'tv', sh.get('title', '')))
                elif mode in ('c_movie', 'c_tv'):
                    media_path = 'movies' if mode == 'c_movie' else 'shows'
                    for x in SESSION.get(f"{t_base}/sync/collection/{media_path}", headers=hdr, timeout=8).json():
                        obj = x.get('movie') or x.get('show') or {}
                        if obj.get('ids', {}).get('tmdb'):
                            raw_entries.append((obj['ids']['tmdb'], 'movie' if media_path == 'movies' else 'tv', obj.get('title', '')))
                elif mode in ('next_episodes', 'inprogress_episodes'):
                    if mode == 'inprogress_episodes':
                        response = SESSION.get(f'{t_base}/sync/playback/episodes', headers=hdr, timeout=5)
                        response.raise_for_status()
                        playback_rows = response.json() or []
                        for row in playback_rows if isinstance(playback_rows, list) else []:
                            episode_obj, show_obj = row.get('episode') or {}, row.get('show') or {}
                            show_id = (show_obj.get('ids') or {}).get('tmdb')
                            episode_id = (episode_obj.get('ids') or {}).get('tmdb')
                            if show_id and episode_obj.get('season') is not None and episode_obj.get('number') is not None:
                                raw_episode_entries.append({
                                    'show_id': str(show_id), 'episode_id': str(episode_id or ''),
                                    'season': int(episode_obj.get('season') or 0),
                                    'episode': int(episode_obj.get('number') or 0),
                                    'episode_title': episode_obj.get('title') or '',
                                    'show_title': show_obj.get('title') or '',
                                    'trakt_show_id': str((show_obj.get('ids') or {}).get('trakt') or ''),
                                    'progress': row.get('progress')
                                })
                    else:
                        # Trakt paginates watched shows and only returns season detail
                        # when extended=progress is requested.
                        page = 1
                        while page <= 10:
                            response = SESSION.get(
                                f'{t_base}/sync/watched/shows', headers=hdr,
                                params={'page': page, 'limit': 100, 'extended': 'progress'}, timeout=12
                            )
                            response.raise_for_status()
                            watched_rows = response.json() or []
                            if not isinstance(watched_rows, list) or not watched_rows:
                                break
                            for row in watched_rows:
                                show_obj = row.get('show') or {}
                                show_id = (show_obj.get('ids') or {}).get('tmdb')
                                progress = row.get('progress') or show_obj.get('progress') or row
                                next_ep = progress.get('next_episode') or show_obj.get('next_episode')
                                season_no = int((next_ep or {}).get('season') or 0)
                                episode_no = int((next_ep or {}).get('number') or 0)
                                if not season_no or not episode_no:
                                    seasons = progress.get('seasons') or row.get('seasons') or []
                                    for season_row in sorted(seasons, key=lambda value: int(value.get('number') or 0)):
                                        season_no = int(season_row.get('number') or 0)
                                        aired = int(season_row.get('aired') or 0)
                                        completed = int(season_row.get('completed') or 0)
                                        if season_no <= 0 or aired <= completed:
                                            continue
                                        episode_rows = sorted(season_row.get('episodes') or [], key=lambda value: int(value.get('number') or 0))
                                        first_unwatched = next((ep for ep in episode_rows if int(ep.get('plays') or 0) <= 0), None)
                                        episode_no = int((first_unwatched or {}).get('number') or (completed + 1))
                                        if episode_no <= 0 or episode_no > aired:
                                            episode_no = 0
                                        if episode_no:
                                            break
                                    if not episode_no:
                                        continue
                                if show_id:
                                    raw_episode_entries.append({
                                        'show_id': str(show_id), 'episode_id': str(((next_ep or {}).get('ids') or {}).get('tmdb') or ''),
                                        'season': season_no, 'episode': episode_no,
                                        'episode_title': (next_ep or {}).get('title') or '',
                                        'show_title': show_obj.get('title') or '',
                                        'trakt_show_id': str((show_obj.get('ids') or {}).get('trakt') or '')
                                    })
                            page_count = response.headers.get('X-Pagination-Page-Count')
                            if len(watched_rows) < 100 or (page_count and page >= int(page_count)):
                                break
                            page += 1
                    header_lbl = f"Trakt: {'Next Episodes' if mode == 'next_episodes' else 'In Progress Episodes'}"
                elif mode in ('rec_movie', 'rec_tv', 'watched_movie', 'watched_tv'):
                    media_path = 'movies' if mode.endswith('movie') else 'shows'
                    endpoint = ('recommendations/' if mode.startswith('rec_') else 'sync/watched/') + media_path
                    for x in SESSION.get(f"{t_base}/{endpoint}", headers=hdr, timeout=8).json():
                        obj = x.get('movie') or x.get('show') or x
                        if obj.get('ids', {}).get('tmdb'):
                            raw_entries.append((obj['ids']['tmdb'], 'movie' if media_path == 'movies' else 'tv', obj.get('title', '')))
                elif mode in ('liked', 'trending', 'popular'):
                    list_path = {'liked': 'users/likes/lists', 'trending': 'lists/trending', 'popular': 'lists/popular'}[mode]
                    response = SESSION.get(f"{t_base}/{list_path}", headers=hdr, params={'limit': 50}, timeout=8)
                    response.raise_for_status()
                    lists = response.json() or []
                    if mode == 'liked':
                        lists = [row.get('list', row) for row in lists]
                    pDlg.close()
                    if not lists:
                        xbmcgui.Dialog().notification('Trakt', 'No lists found', xbmcgui.NOTIFICATION_INFO, 3000)
                        return
                    li_idx = xbmcgui.Dialog().select(f'Trakt {mode.title()} Lists', [row.get('name', 'List') for row in lists])
                    if li_idx < 0:
                        return
                    row = lists[li_idx]
                    slug = (row.get('ids') or {}).get('slug')
                    user_slug = ((row.get('user') or {}).get('ids') or {}).get('slug')
                    if not slug or not user_slug:
                        return
                    header_lbl = f"Trakt: {row.get('name', mode.title())}"
                    pDlg.create('RyuStream Cloud Lists', f'Loading {header_lbl}...')
                    for x in SESSION.get(f"{t_base}/users/{user_slug}/lists/{slug}/items", headers=hdr, timeout=8).json():
                        obj = x.get('movie') or x.get('show') or {}
                        if obj.get('ids', {}).get('tmdb'):
                            raw_entries.append((obj['ids']['tmdb'], 'movie' if x.get('movie') else 'tv', obj.get('title', '')))
                elif mode == 'custom':
                    pDlg.close()
                    ulists = SESSION.get(f"{t_base}/users/me/lists", headers=hdr, timeout=8).json()
                    if not isinstance(ulists, list) or not ulists:
                        xbmcgui.Dialog().notification('Trakt', 'No custom lists found', xbmcgui.NOTIFICATION_INFO, 3000)
                        return
                    li_idx = xbmcgui.Dialog().select('Select Trakt List', [u.get('name', 'List') for u in ulists])
                    if li_idx < 0:
                        return
                    slug = ulists[li_idx].get('ids', {}).get('slug')
                    header_lbl = f"Trakt: {ulists[li_idx].get('name')}"
                    pDlg.create('RyuStream Cloud Lists', f'Loading {header_lbl}...')
                    for x in SESSION.get(f"{t_base}/users/me/lists/{slug}/items", headers=hdr, timeout=8).json():
                        if 'movie' in x and x['movie'].get('ids', {}).get('tmdb'):
                            raw_entries.append((x['movie']['ids']['tmdb'], 'movie', x['movie'].get('title', '')))
                        elif 'show' in x and x['show'].get('ids', {}).get('tmdb'):
                            raw_entries.append((x['show']['ids']['tmdb'], 'tv', x['show'].get('title', '')))
            elif prov == 'simkl':
                s_base = "https:" + s + s + "api." + "simkl.com"
                scid = ADDON.getSetting('simkl_client_id').strip() or SIMKL_CLIENT_ID
                shdr = {'Authorization': f'Bearer {simkl_tok}', 'simkl-api-key': scid}
                media_key, status = mode.split(':', 1) if ':' in mode else (mode, 'plantowatch')
                api_media_key = 'shows' if media_key == 'anime' else media_key
                ep = f'/sync/all-items/{api_media_key}/{status}'
                kname, mt = media_key, ('movie' if media_key == 'movies' else 'tv')
                data = SESSION.get(f"{s_base}{ep}", headers=shdr, timeout=8).json()
                simkl_rows = (data.get(kname) or data.get('shows') or data.get('anime') or []) if isinstance(data, dict) else []
                for x in simkl_rows:
                    obj = x.get('show') or x.get('anime') or x.get('movie') or dict()
                    if obj.get('ids', {}).get('tmdb'):
                        raw_entries.append((obj['ids']['tmdb'], mt, obj.get('title', '')))
            elif prov == 'wetrakr':
                wt_client = ADDON.getSetting('wetrakr_client_id').strip() or WETRAKR_CLIENT_ID
                wt_headers = {'Authorization': f'Bearer {wetrakr_tok}', 'Content-Type': 'application/json',
                              'User-Agent': 'RyuStream', 'wetrakr-api-key': wt_client, 'wetrakr-api-version': '1'}
                media_key, status = mode.split(':', 1)
                api_media_key = 'shows' if media_key == 'anime' else media_key
                if status == 'custom':
                    response = SESSION.get('https://api.wetrakr.com/sync/lists', headers=wt_headers,
                                           params={'sort': 'name', 'dir': 'asc'}, timeout=10)
                    response.raise_for_status()
                    lists = response.json()
                    if isinstance(lists, dict):
                        lists = lists.get('items') or lists.get('lists') or lists.get('results') or []
                    lists = [row for row in lists if isinstance(row, dict) and row.get('id') is not None]
                    if not lists:
                        xbmcgui.Dialog().notification('WeTrakr', 'No custom lists found', xbmcgui.NOTIFICATION_INFO, 3000)
                        return
                    pDlg.close()
                    list_idx = xbmcgui.Dialog().select('WeTrakr Custom Lists', [str(x.get('name') or f"List {x.get('id')}") for x in lists])
                    if list_idx < 0:
                        return
                    list_id = lists[list_idx].get('id')
                    # WeTrakr's list endpoint accepts `movies` or `all`; show
                    # views must request `all` and filter the returned typed rows.
                    list_target = 'movies' if api_media_key == 'movies' else 'all'
                    list_rows = []
                    for page in range(1, 51):
                        response = SESSION.get(
                            f'https://api.wetrakr.com/lists/{list_id}/items/{list_target}',
                            headers=wt_headers, params={'page': page, 'limit': 100}, timeout=10)
                        response.raise_for_status()
                        page_rows = response.json()
                        if isinstance(page_rows, dict):
                            page_rows = page_rows.get('items') or page_rows.get('results') or page_rows.get(list_target) or []
                        if not isinstance(page_rows, list) or not page_rows:
                            break
                        list_rows.extend(page_rows)
                        page_count = response.headers.get('X-Pagination-Page-Count')
                        if page_count and page >= int(page_count):
                            break
                        if not page_count and len(page_rows) < 100:
                            break
                    response = None
                else:
                    status_path = 'favorites' if status == 'favorites' else f'tracking/{status}'
                    response = SESSION.get(f'https://api.wetrakr.com/sync/{status_path}/{api_media_key}', headers=wt_headers, timeout=5)
                    response.raise_for_status()
                    data = response.json()
                    if isinstance(data, dict):
                        data = data.get('items') or data.get('results') or data.get(api_media_key) or []
                    list_rows = data if isinstance(data, list) else []
                for row in list_rows:
                    if not isinstance(row, dict):
                        continue
                    row_type = str(row.get('type') or '').lower()
                    obj = row.get('movie') or row.get('show') or row
                    if row_type in ('season', 'episode'):
                        continue
                    if row_type in ('movie', 'show') and row_type != ('movie' if media_key == 'movies' else 'show'):
                        continue
                    ids = obj.get('ids') or {}
                    tid = ids.get('tmdb') or obj.get('tmdb_id') or row.get('tmdb_id')
                    if not tid and row_type in ('season', 'episode'):
                        tid = (row.get('show') or {}).get('ids', {}).get('tmdb')
                    if tid:
                        raw_entries.append((tid, 'movie' if media_key == 'movies' else 'tv', obj.get('title') or row.get('title') or ''))
            elif prov == 'mdblist':
                pDlg.close()
                if mode in ('watchlist_movie', 'watchlist_tv'):
                    media_kind = 'movie' if mode == 'watchlist_movie' else 'show'
                    header_lbl = f"MDBList: My Watchlist ({'Movies' if media_kind == 'movie' else 'TV Shows'})"
                    pDlg.create('MDBList', f'Loading {header_lbl}...')
                    raw_entries.extend(_mdblist_get_watchlist_entries(media_kind))
                    pDlg.update(70, 'Loading posters...')
                elif mode in ('library_movie', 'library_tv'):
                    media_kind = 'movie' if mode == 'library_movie' else 'show'
                    header_lbl = f"MDBList: My Library ({'Movies' if media_kind == 'movie' else 'TV Shows'})"
                    pDlg.create('MDBList', f'Loading {header_lbl}...')
                    library_response = mdblist_request('GET', 'sync/collection',
                                                       params={'mediatype': media_kind, 'limit': 1000})
                    library_response.raise_for_status()
                    raw_entries.extend(entry for entry in _mdblist_list_entries(library_response.json(), media_kind)
                                       if entry[1] == media_kind)
                    pDlg.update(70, 'Loading posters...')
                else:
                    category_name = {'lists/user': 'My Lists', 'lists/liked': 'Liked Lists',
                                     'lists/top': 'Top / Popular Lists', 'lists/search': 'Search MDBList'}.get(mode, 'My Lists')
                    endpoint, params = mode, {}
                    if mode == 'lists/search':
                        query = xbmcgui.Dialog().input('Search public MDBList lists')
                        if not query or not query.strip():
                            return
                        params = {'query': query.strip()}
                    pDlg.create('MDBList', f'Loading {category_name}...')
                    ulists_response = mdblist_request('GET', endpoint, params=params)
                    ulists_response.raise_for_status()
                    ulists = _mdblist_list_catalog(ulists_response.json())
                    pDlg.close()
                    if not ulists:
                        xbmcgui.Dialog().notification('MDBList', f'No lists found in {category_name}', xbmcgui.NOTIFICATION_INFO, 3000)
                        return
                    li_idx = xbmcgui.Dialog().select(category_name, [
                        f"{u.get('name') or u.get('title') or 'MDBList'} ({u.get('items') or u.get('item_count') or 0})"
                        for u in ulists
                    ])
                    if li_idx < 0:
                        return
                    lid = ulists[li_idx].get('id')
                    list_name = ulists[li_idx].get('name') or ulists[li_idx].get('title') or str(lid)
                    header_lbl = f"MDBList: {category_name} / {list_name}"
                    pDlg.create('RyuStream Cloud Lists', f'Loading {header_lbl}...')
                    response = mdblist_request('GET', f'lists/{lid}/items', params={'unified': 'true'})
                    response.raise_for_status()
                    ritems = response.json()
                    mdb_entries = _mdblist_list_entries(ritems)
                    available = {entry[1] for entry in mdb_entries}
                    pDlg.close()
                    if not available:
                        xbmcgui.Dialog().notification('MDBList', 'List has no typed movie or TV entries', xbmcgui.NOTIFICATION_INFO, 3500)
                        return
                    kind_choices, kind_values = [], []
                    if 'movie' in available:
                        kind_choices.append('Movies')
                        kind_values.append('movie')
                    if 'tv' in available:
                        kind_choices.append('TV Shows')
                        kind_values.append('tv')
                    if len(kind_choices) > 1:
                        kind_idx = xbmcgui.Dialog().select('Open Custom List', kind_choices)
                        if kind_idx < 0:
                            return
                        chosen_kind = kind_values[kind_idx]
                    else:
                        chosen_kind = kind_values[0]
                    header_lbl = f"MDBList: {list_name} ({'Movies' if chosen_kind == 'movie' else 'TV Shows'})"
                    raw_entries.extend((tid, kind, title) for tid, kind, title in mdb_entries if kind == chosen_kind)
                    pDlg.create('RyuStream Cloud Lists', f'Loading {header_lbl}...')
            pDlg.update(70, 'Loading Posters in Parallel...')
            built_cards = list()
            watched_ids = {}
            for watch_type in {entry[1] for entry in raw_entries if entry[1] in ('movie', 'tv')}:
                watched_ids[watch_type] = get_watched_tmdb_ids(watch_type)
                watched_ids[watch_type].update(get_local_watched_tmdb_ids(watch_type))
            def build_card(entry):
                tid, mt, ftitle = entry
                info = fetch_tmdb_detail(mt, tid)
                if not info:
                    return None
                title = info.get('title') or info.get('name') or ftitle
                year = str((info.get('release_date') or info.get('first_air_date') or '')[:4])
                rating = str(round(float(info.get('vote_average', 0) or 0), 1))
                plot = info.get('overview') or 'No overview available.'
                poster = f"https:{s}{s}image.tmdb.org{s}t{s}p{s}w500{info['poster_path']}" if info.get('poster_path') else ''
                fanart = f"https:{s}{s}image.tmdb.org{s}t{s}p{s}w1280{info['backdrop_path']}" if info.get('backdrop_path') else ''
                li = xbmcgui.ListItem(label=str(title)[:145])
                li.setProperty('tmdb_id', str(tid))
                li.setProperty('media_type', mt)
                li.setProperty('year', year)
                li.setProperty('subtitle', f"TMDb {rating}   |   {year}")
                li.setProperty('plot', plot)
                li.setArt({'poster': poster, 'thumb': poster, 'icon': poster, 'fanart': fanart})
                watched = str(tid) in watched_ids.get(mt, set())
                if watched:
                    _ryu_set_is_watched_ui(li, 'true')
                    try:
                        _lbl = li.getLabel() or str(title)[:145]
                        if '✓' not in _lbl:
                            li.setLabel('✓ ' + _lbl)
                    except Exception:
                        pass
                set_video_info(li, title, int(year) if year.isdigit() else 0, float(rating), plot, watched=watched)
                return li
            def build_episode_card(entry):
                show_id = entry['show_id']
                season_no = entry['season']
                episode_no = entry['episode']
                show_info = fetch_tmdb_detail('tv', show_id) or {}
                season_info = fetch_tmdb_season(show_id, season_no) or {}
                episode_info = next((row for row in season_info.get('episodes', [])
                                     if int(row.get('episode_number') or 0) == episode_no), {})
                show_title = show_info.get('name') or entry.get('show_title') or 'TV Show'
                episode_title = episode_info.get('name') or entry.get('episode_title') or f'Episode {episode_no}'
                label = f'{show_title}  S{season_no:02d}E{episode_no:02d}  |  {episode_title}'
                year = str((show_info.get('first_air_date') or '')[:4])
                rating = float(show_info.get('vote_average') or 0)
                show_poster = show_info.get('poster_path')
                poster = f'https://image.tmdb.org/t/p/w500{show_poster}' if show_poster else ''
                fanart_path = show_info.get('backdrop_path')
                fanart = f'https://image.tmdb.org/t/p/w1280{fanart_path}' if fanart_path else ''
                still_path = episode_info.get('still_path')
                still = f'https://image.tmdb.org/t/p/w500{still_path}' if still_path else poster
                episode_tmdb_id = str(episode_info.get('id') or entry.get('episode_id') or '')
                plot = episode_info.get('overview') or show_info.get('overview') or ''
                li = xbmcgui.ListItem(label=str(label)[:145])
                li.setProperty('tmdb_id', str(show_id))
                li.setProperty('show_tmdb_id', str(show_id))
                li.setProperty('trakt_show_id', str(entry.get('trakt_show_id') or ''))
                li.setProperty('episode_tmdb_id', episode_tmdb_id)
                li.setProperty('media_type', 'episode')
                li.setProperty('season_number', str(season_no))
                li.setProperty('episode_number', str(episode_no))
                li.setProperty('year', year)
                _aired = str(episode_info.get('air_date') or entry.get('air_date') or '').strip()[:10]
                _ep_rating = float(episode_info.get('vote_average') or rating or 0.0)
                _votes = int(episode_info.get('vote_count') or 0)
                _unaired = _ryu_is_unaired(_aired)
                _date_prefix = f'[{_aired}] ' if _aired else ''
                _base_ep_label = f'{_date_prefix}{label}'[:145]
                _disp_label = f'[COLOR red][I]{_base_ep_label}[/I][/COLOR]' if _unaired else _base_ep_label
                li.setLabel(_disp_label)
                li.setProperty('aired', _aired)
                li.setProperty('firstaired', _aired)
                li.setProperty('is_unaired', 'true' if _unaired else 'false')
                li.setProperty('subtitle', f'S{season_no:02d}E{episode_no:02d}  |  {_aired or "TBA"}  |  TMDb {_ep_rating:.1f}')
                li.setProperty('plot', plot)
                li.setArt({'poster': poster, 'thumb': poster, 'icon': poster, 'fanart': fanart})
                _ep_watched = False if _unaired else bool(entry.get('watched') or is_item_watched(episode_tmdb_id or show_id, 'episode'))
                if _unaired:
                    _ryu_set_is_watched_ui(li, 'true' if (watched and False) else 'false')
                    li.setProperty('status_badge', '')
                set_video_info(li, _disp_label, int(year) if str(year).isdigit() else 0, _ep_rating, plot, watched=_ep_watched, media_type='episode', aired=_aired, season=season_no, episode=episode_no, votes=_votes)
                return li
            with ThreadPoolExecutor(max_workers=6) as ex:
                card_builder = build_episode_card if raw_episode_entries else build_card
                entries_to_build = raw_episode_entries[:30] if raw_episode_entries else raw_entries[:30]
                for c in ex.map(card_builder, entries_to_build):
                    if c:
                        built_cards.append(c)
            pDlg.close()
            if built_cards:
                self._lists_cache[cache_key] = (built_cards, header_lbl)
                self.getControl(103).setLabel(header_lbl)
                p = self.getControl(5001)
                p.reset()
                p.addItems(built_cards)
                self.focus_panel_or_home(5001)
            else:
                xbmcgui.Dialog().notification('My Lists', 'This list is empty', xbmcgui.NOTIFICATION_INFO, 3000)
        except Exception as e:
            pDlg.close()
            error_text = str(e)
            response = getattr(e, 'response', None)
            if response is not None:
                if prov == 'wetrakr' and response.status_code == 401:
                    error_text = 'WeTrakr authorization expired or rejected; authorize WeTrakr again in Settings > Accounts.'
                else:
                    detail = ''
                    try:
                        body = response.json()
                        if isinstance(body, dict):
                            detail = body.get('detail') or body.get('message') or body.get('error') or ''
                    except Exception:
                        detail = ''
                    if not detail:
                        detail = (getattr(response, 'text', '') or '').strip()
                    error_text = f'HTTP {response.status_code}' + (f': {detail}' if detail else '')
            xbmc.log(f'[RyuStream] {prov} My Lists failed: {error_text}', xbmc.LOGWARNING)
            xbmcgui.Dialog().notification('Lists Error', ' '.join(error_text.split())[:110],
                                          xbmcgui.NOTIFICATION_ERROR, 4500)
    def select_scraper_mode(self):
        cur = ADDON.getSettingBool('enable_external_scraper')
        new_val = not cur
        ADDON.setSettingBool('enable_external_scraper', new_val)
        status = 'ENABLED (Press RIGHT/E in picker to search)' if new_val else 'DISABLED (Internal 3 sources only)'
        xbmcgui.Dialog().notification('External Scraper', status, xbmcgui.NOTIFICATION_INFO, 3000)
    def open_more_menu(self):
        self.set_cloud_mode(False)
        q_cur = (getattr(self, 'quality_mode', '') or ADDON.getSetting('quality_filter') or 'All').split(' ')[0]
        ext_cur = 'ON' if ADDON.getSettingBool('enable_external_scraper') else 'OFF'
        tiles = [
            ('Discover', 'Movies | Series | Anime', 'tile_discover_v4.png', 'discover'),
            ('My Lists', 'Connected services: Trakt | Simkl | MDBList | WeTrakr', 'tile_lists_v4.png', 'lists'),
            ('Anime Hub', 'Trending Japanese Anime', 'tile_anime_v4.png', 'anime'),
            (f'Quality: {q_cur}', 'Filter 4K / 1080p / 720p', 'tile_quality_v4.png', 'quality')
        ]
        built = list()
        for title, sub, icon_fn, act in tiles:
            icon_path = os.path.join(ADDON_PATH, 'resources', 'skins', 'Default', 'media', icon_fn)
            li = xbmcgui.ListItem(label=title, label2=sub)
            li.setProperty('more_action', act)
            li.setProperty('plot', f"{title} | {sub}")
            li.setArt({'poster': icon_path, 'thumb': icon_path, 'icon': icon_path})
            built.append(li)
        self.getControl(103).setLabel("More  |  Tools, Lists & Preferences")
        panel = self.getControl(5001)
        panel.reset()
        panel.addItems(built)
        self.focus_panel_or_home(5001)
    def handle_more_tile(self, act):
        if act == 'discover':
            self.open_discover_menu()
        elif act == 'lists':
            self.open_cloud_lists_menu()
        elif act == 'anime':
            self.populate_row(5001, 103, 'discover/tv', 'Anime Hub | Trending Japanese Anime', {'with_genres': '16', 'with_original_language': 'ja', 'sort_by': 'popularity.desc'})
            self.focus_panel_or_home(5001)
        elif act == 'scraper':
            self.select_scraper_mode()
            self.open_more_menu()
        elif act == 'quality':
            self.select_quality_filter()
            self.open_more_menu()
    def _context_add_to_service(self, service, media_type, tmdb_id, title, target='watchlist',
                                operation='add', status='plantowatch'):
        """Add or remove a Home item in a connected service."""
        try:
                    bucket = 'movies' if media_type == 'movie' else 'shows'
                    payload = {bucket: [{'ids': {'tmdb': int(tmdb_id)}}]}
                    if service == 'mdblist':
                        endpoint = (f'watchlist/items/{operation}' if target == 'watchlist'
                                    else ('sync/collection/remove' if operation == 'remove' else 'sync/collection'))
                        response = mdblist_request('POST', endpoint, json_data=payload)
                        data = response.json() if response.content else {}
                        added = (data.get('added') or {}) if isinstance(data, dict) else {}
                        existing = (data.get('existing') or {}) if isinstance(data, dict) else {}
                        updated = (data.get('updated') or {}) if isinstance(data, dict) else {}
                        removed = (data.get('removed') or {}) if isinstance(data, dict) else {}
                        changed = (removed if operation == 'remove' else
                                   (added if target == 'watchlist' else updated))
                        success = response.ok and (operation == 'remove' or int(changed.get(bucket, 0) or 0) > 0)
                        already = response.ok and int(existing.get(bucket, 0) or 0) > 0
                        if success and target in ('watchlist', 'collection') and hasattr(self, '_lists_cache'):
                            suffix = 'movie' if media_type == 'movie' else 'tv'
                            cache_key = f"mdblist_{'watchlist' if target == 'watchlist' else 'library'}_{suffix}"
                            self._lists_cache.pop(cache_key, None)
                    elif service == 'trakt':
                        token = ADDON.getSetting('trakt_token').strip()
                        client_id = get_trakt_client_id()
                        headers = {
                            'Content-Type': 'application/json', 'trakt-api-version': '2',
                            'trakt-api-key': client_id, 'Authorization': f'Bearer {token}'
                        }
                        endpoint = 'watchlist' if target == 'watchlist' else 'collection'
                        if operation == 'remove':
                            endpoint += '/remove'
                        response = SESSION.post(f'https://api.trakt.tv/sync/{endpoint}', headers=headers,
                                                json=payload, timeout=12)
                        data = response.json() if response.content else {}
                        counts = (data.get('added') or {}) if isinstance(data, dict) else {}
                        existing = (data.get('existing') or {}) if isinstance(data, dict) else {}
                        # Trakt reports collected TV show items under episodes, as in
                        # RedLight's add_to_collection result handling.
                        result_buckets = ('movies', 'episodes') if target == 'collection' else (bucket,)
                        success = response.ok and (operation == 'remove' or any(int(counts.get(key, 0) or 0) > 0 for key in result_buckets))
                        already = response.ok and any(int(existing.get(key, 0) or 0) > 0 for key in result_buckets)
                    elif service == 'simkl':
                        token = ADDON.getSetting('simkl_token').strip()
                        client_id = ADDON.getSetting('simkl_client_id').strip() or SIMKL_CLIENT_ID
                        headers = {'Authorization': f'Bearer {token}', 'simkl-api-key': client_id,
                                   'Content-Type': 'application/json'}
                        directive = {'from': status} if operation == 'remove' else {'to': status}
                        response = SESSION.post(f'https://api.simkl.com/sync/{"remove-from-list" if operation == "remove" else "add-to-list"}', headers=headers,
                                                json={bucket: [{**directive, 'ids': {'tmdb': int(tmdb_id)}}]}, timeout=12)
                        data = response.json() if response.content else {}
                        added = (data.get('added') or {}) if isinstance(data, dict) else {}
                        success = response.ok and (operation == 'remove' or bool(added.get(bucket)))
                        already = False
                    else:  # WeTrakr tracking statuses use the service's sync endpoint.
                        token = ADDON.getSetting('wetrakr_token').strip()
                        client_id = ADDON.getSetting('wetrakr_client_id').strip() or WETRAKR_CLIENT_ID
                        headers = {'Authorization': f'Bearer {token}', 'Content-Type': 'application/json',
                                   'User-Agent': 'RyuStream', 'wetrakr-api-key': client_id,
                                   'wetrakr-api-version': '1'}
                        payload = {bucket: [{'ids': {'tmdb': int(tmdb_id)}, 'status': status}]}
                        response = (SESSION.delete('https://api.wetrakr.com/sync/tracking', headers=headers,
                                                   json=payload, timeout=12) if operation == 'remove' else
                                    SESSION.post('https://api.wetrakr.com/sync/tracking', headers=headers,
                                                 json=payload, timeout=12))
                        success = response.ok
                        already = False
                    if success:
                        if hasattr(self, '_lists_cache'):
                            self._lists_cache.clear()
                        verb = 'Removed from' if operation == 'remove' else 'Added to'
                        target_name = ('Watchlist' if target == 'watchlist' else
                                       ('Library' if target == 'collection' else status.replace('_', ' ').title()))
                        xbmcgui.Dialog().notification(service.upper(), f'{verb} {target_name}: {title}', xbmcgui.NOTIFICATION_INFO, 2500)
                    elif already:
                        xbmcgui.Dialog().notification(service.upper(), 'Already in list', xbmcgui.NOTIFICATION_INFO, 2500)
                    else:
                        try:
                            error_data = response.json()
                            error_detail = (error_data.get('detail') or error_data.get('error') or error_data.get('message')
                                            if isinstance(error_data, dict) else '')
                        except Exception:
                            error_detail = ''
                        if not error_detail:
                            error_detail = (getattr(response, 'text', '') or '').strip()
                        error_detail = ' '.join(str(error_detail).split())[:110]
                        message = f'HTTP {response.status_code}' + (f': {error_detail}' if error_detail else '')
                        xbmc.log(f'[RyuStream] {service} add rejected: {message}', xbmc.LOGWARNING)
                        xbmcgui.Dialog().notification(service.upper(), message, xbmcgui.NOTIFICATION_ERROR, 5000)
        except Exception as exc:
            xbmc.log(f'[RyuStream] context add failed ({service}): {exc}', xbmc.LOGWARNING)
            xbmcgui.Dialog().notification(service.upper(), 'Request failed; check account authorization', xbmcgui.NOTIFICATION_ERROR, 3500)
    def _context_remote_ids(self, payload):
        """Collect TMDb ids from tracker list responses."""
        found = set()
        def walk(value):
            if isinstance(value, dict):
                ids = value.get('ids')
                if isinstance(ids, dict) and ids.get('tmdb'):
                    found.add(str(ids['tmdb']))
                if value.get('tmdb_id'):
                    found.add(str(value['tmdb_id']))
                for child in value.values():
                    if isinstance(child, (dict, list)):
                        walk(child)
            elif isinstance(value, list):
                for child in value:
                    walk(child)
        walk(payload)
        return found
    def _context_member(self, service, media_type, tmdb_id, target, status=''):
        """Read membership from the connected service before showing Add or Remove."""
        bucket = 'movies' if media_type == 'movie' else 'shows'
        try:
            if service == 'mdblist':
                if target == 'watchlist':
                    return _mdblist_watchlist_contains(media_type, tmdb_id)
                endpoint = 'sync/collection'
                response = mdblist_request('GET', endpoint, params={'mediatype': 'movie' if media_type == 'movie' else 'show', 'limit': 1000})
            elif service == 'trakt':
                headers = {'Content-Type': 'application/json', 'trakt-api-version': '2',
                           'trakt-api-key': get_trakt_client_id(),
                           'Authorization': f"Bearer {ADDON.getSetting('trakt_token').strip()}"}
                path = 'watchlist' if target == 'watchlist' else ('collection' if target == 'collection' else 'watched')
                suffix = '/'+bucket if path in ('watchlist', 'collection', 'watched') else ''
                response = SESSION.get(f'https://api.trakt.tv/sync/{path}{suffix}', headers=headers, timeout=5)
            elif service == 'simkl':
                headers = {'Authorization': f"Bearer {ADDON.getSetting('simkl_token').strip()}",
                           'simkl-api-key': ADDON.getSetting('simkl_client_id').strip() or SIMKL_CLIENT_ID}
                response = SESSION.get(f'https://api.simkl.com/sync/all-items/{bucket}/{status}', headers=headers, timeout=5)
            else:
                headers = {'Authorization': f"Bearer {ADDON.getSetting('wetrakr_token').strip()}",
                           'Content-Type': 'application/json', 'User-Agent': 'RyuStream',
                           'wetrakr-api-key': ADDON.getSetting('wetrakr_client_id').strip() or WETRAKR_CLIENT_ID,
                           'wetrakr-api-version': '1'}
                response = SESSION.get(f'https://api.wetrakr.com/sync/tracking/{status}/{bucket}', headers=headers, timeout=5)
            response.raise_for_status()
            return str(tmdb_id) in self._context_remote_ids(response.json())
        except Exception as exc:
            xbmc.log(f'[RyuStream] {service} membership check failed ({target}/{status}): {exc}', xbmc.LOGWARNING)
            return None
    def _context_episode_watched(self, service, item):
        """Read episode watched status for services that expose episode history."""
        episode_id = item.getProperty('episode_tmdb_id').strip()
        show_id = item.getProperty('show_tmdb_id').strip() or item.getProperty('tmdb_id').strip()
        try:
            if service == 'trakt':
                headers = {'Content-Type': 'application/json', 'trakt-api-version': '2',
                           'trakt-api-key': get_trakt_client_id(),
                           'Authorization': f"Bearer {ADDON.getSetting('trakt_token').strip()}"}
                season_no = int(item.getProperty('season_number') or 0)
                episode_no = int(item.getProperty('episode_number') or 0)
                trakt_show_id = item.getProperty('trakt_show_id').strip()
                if trakt_show_id:
                    response = SESSION.get(
                        f'https://api.trakt.tv/shows/{trakt_show_id}/progress/watched',
                        headers=headers, params={'hidden': 'false', 'specials': 'false'}, timeout=10)
                    response.raise_for_status()
                    progress = response.json() or {}
                    for season in progress.get('seasons') or []:
                        if int(season.get('number') or 0) == season_no:
                            for episode in season.get('episodes') or []:
                                if int(episode.get('number') or 0) == episode_no:
                                    return int(episode.get('plays') or 0) > 0
                if episode_id:
                    for page in range(1, 11):
                        response = SESSION.get('https://api.trakt.tv/sync/watched/episodes', headers=headers,
                                               params={'page': page, 'limit': 250}, timeout=10)
                        response.raise_for_status()
                        rows = response.json() or []
                        if episode_id in self._context_remote_ids(rows):
                            return True
                        page_count = response.headers.get('X-Pagination-Page-Count')
                        if not rows or len(rows) < 250 or (page_count and page >= int(page_count)):
                            return False
                    return None
                return None
            headers = {'Authorization': f"Bearer {ADDON.getSetting(service + '_token').strip()}",
                       'Content-Type': 'application/json'}
            if service == 'simkl':
                headers['simkl-api-key'] = ADDON.getSetting('simkl_client_id').strip() or SIMKL_CLIENT_ID
                url = 'https://api.simkl.com/sync/all-items/episodes/completed'
            else:
                headers['User-Agent'] = 'RyuStream'
                headers['wetrakr-api-key'] = ADDON.getSetting('wetrakr_client_id').strip() or WETRAKR_CLIENT_ID
                headers['wetrakr-api-version'] = '1'
                url = 'https://api.wetrakr.com/sync/tracking/watched/episodes'
            response = SESSION.get(url, headers=headers, timeout=5)
            response.raise_for_status()
            return bool(episode_id and episode_id in self._context_remote_ids(response.json()))
        except Exception as exc:
            xbmc.log(f'[RyuStream] {service} episode status failed: {exc}', xbmc.LOGWARNING)
            return None
    def _open_context_service_manager(self, service, media_type, tmdb_id, title, item):
        """Open the service branch in the attached context-menu flowchart."""
        service_names = {'mdblist': 'MDBList', 'trakt': 'Trakt', 'simkl': 'Simkl', 'wetrakr': 'WeTrakr'}
        actions = []
        if media_type == 'episode':
            is_watched = self._context_episode_watched(service, item)
            if is_watched is None:
                actions.append(('Episode watched status unavailable', 'status_error', 'episode', ''))
            else:
                actions.append(('Mark Episode as Unwatched' if is_watched else 'Mark Episode as Watched',
                                'episode_unwatch' if is_watched else 'episode_watch', 'episode', ''))
            if service in ('trakt', 'wetrakr'):
                actions.append((f'Rate Episode on {service_names[service]}...', 'rate_episode', 'episode', ''))
            selected = xbmcgui.Dialog().select(f'{service_names[service]} Episode Options: {title}',
                                               [action[0] for action in actions])
            if selected < 0:
                return
            operation = actions[selected][1]
            if operation in ('episode_watch', 'episode_unwatch'):
                watched = operation == 'episode_watch'
                if self._context_mark_remote_watched(service, 'episode', tmdb_id, title, watched, item):
                    _ryu_set_is_watched_ui(item, 'true' if watched else 'false')
                    item.setInfo('video', {'playcount': 1 if watched else 0})
            elif operation == 'rate_episode':
                self._context_rate_item(service, 'episode', item.getProperty('episode_tmdb_id') or tmdb_id, title)
            elif operation == 'status_error':
                xbmcgui.Dialog().notification(service_names[service], 'Could not read episode status. Check authorization and retry.',
                                              xbmcgui.NOTIFICATION_WARNING, 4000)
            return
        if service == 'mdblist':
            watchlisted = self._context_member('mdblist', media_type, tmdb_id, 'watchlist')
            collected = self._context_member('mdblist', media_type, tmdb_id, 'collection')
            actions.append((('Remove from Watchlist' if watchlisted else 'Add to Watchlist') if watchlisted is not None else 'Watchlist status unavailable',
                            ('remove' if watchlisted else 'add') if watchlisted is not None else 'status_error', 'watchlist', 'plantowatch'))
            actions.append((('Remove from Library' if collected else 'Add to Library') if collected is not None else 'Library status unavailable',
                            ('remove' if collected else 'add') if collected is not None else 'status_error', 'collection', 'plantowatch'))
            try:
                response = mdblist_request('GET', 'lists/user')
                response.raise_for_status()
                lists = _mdblist_list_catalog(response.json())
            except Exception as exc:
                xbmc.log(f'[RyuStream] MDBList custom list lookup failed: {exc}', xbmc.LOGWARNING)
                lists = []
            if lists:
                actions.append(('Add / Remove from Static List...', 'list', 'static', ''))
        elif service == 'trakt':
            watchlisted = self._context_member('trakt', media_type, tmdb_id, 'watchlist')
            collected = self._context_member('trakt', media_type, tmdb_id, 'collection')
            actions.extend([
                (('Remove from Watchlist' if watchlisted else 'Add to Watchlist') if watchlisted is not None else 'Watchlist status unavailable', ('remove' if watchlisted else 'add') if watchlisted is not None else 'status_error', 'watchlist', 'plantowatch'),
                (('Remove from Collection' if collected else 'Add to Collection') if collected is not None else 'Collection status unavailable', ('remove' if collected else 'add') if collected is not None else 'status_error', 'collection', 'plantowatch'),
            ])
            actions.append(('Add / Remove from Custom List...', 'list', 'custom', ''))
            actions.append(('Create New Trakt List...', 'create', 'custom', ''))
            is_watched = self._context_member('trakt', media_type, tmdb_id, 'watched')
            actions.append(('Mark as Unwatched' if is_watched else 'Mark as Watched',
                            'unwatch' if is_watched else 'watch', 'history', ''))
            actions.append(('Rate on Trakt...', 'rate', 'rating', ''))
        elif service == 'simkl':
            statuses = [('Plan to Watch', 'plantowatch'), ('Watching', 'watching'),
                        ('On Hold', 'hold'), ('Completed', 'completed'), ('Dropped', 'dropped')]
            current = []
            status_read_failed = False
            for label, status in statuses:
                if media_type == 'movie' and status in ('watching', 'hold', 'dropped'):
                    continue
                membership = self._context_member('simkl', media_type, tmdb_id, 'status', status)
                if membership is None:
                    status_read_failed = True
                elif membership:
                    current.append((label, status))
            if status_read_failed:
                actions.append(('Simkl status unavailable', 'status_error', 'simkl', ''))
            else:
                actions.extend((('Move to ' if current else 'Add to ') + label,
                                'set_status', 'simkl', status) for label, status in statuses
                               if media_type != 'movie' or status not in ('watching', 'hold', 'dropped'))
            if current and not status_read_failed:
                actions.append(('Remove from Simkl', 'remove_all', 'simkl', ''))
        else:
            statuses = [('Watchlist', 'planning'), ('Watching', 'watching'), ('On Hold', 'waiting'),
                        ('In Progress', 'playing'), ('Watched', 'watched'), ('Dropped', 'dropped'),
                        ('Paused', 'paused')]
            current = []
            status_read_failed = False
            for label, status in statuses:
                if media_type == 'movie' and status in ('watching', 'waiting', 'playing', 'paused'):
                    continue
                membership = self._context_member('wetrakr', media_type, tmdb_id, 'status', status)
                if membership is None:
                    status_read_failed = True
                elif membership:
                    current.append((label, status))
            if status_read_failed:
                actions.append(('WeTrakr status unavailable', 'status_error', 'wetrakr', ''))
            else:
                actions.extend((('Move to ' if current else 'Add to ') + label,
                                'set_status', 'wetrakr', status) for label, status in statuses
                               if media_type != 'movie' or status not in ('watching', 'waiting', 'playing', 'paused'))
            if current and not status_read_failed:
                actions.append(('Remove from WeTrakr', 'remove_all', 'wetrakr', ''))
            if not status_read_failed:
                is_watched = any(status == 'watched' for _label, status in current)
                actions.append(('Mark as Unwatched' if is_watched else 'Mark as Watched',
                                'set_status', 'wetrakr', 'planning' if is_watched else 'watched'))
            actions.append(('Rate on WeTrakr...', 'rate', 'rating', ''))
        if service == 'mdblist' and any(a[2] == 'static' for a in actions):
            labels = [a[0] for a in actions]
        else:
            labels = [a[0] for a in actions]
        selected = xbmcgui.Dialog().select(f'{service_names[service]} Manager: {title}', labels)
        if selected < 0:
            return
        operation, target, status = actions[selected][1:]
        if operation in ('add', 'remove'):
            self._context_add_to_service(service, media_type, tmdb_id, title, target,
                                         operation=operation, status=status)
        elif operation == 'set_status':
            if service in ('simkl', 'wetrakr'):
                transition_statuses = (
                    ('plantowatch', 'watching', 'hold', 'completed', 'dropped')
                    if service == 'simkl' else
                    ('planning', 'watching', 'waiting', 'playing', 'watched', 'dropped', 'paused', 'favorites')
                )
                for existing_status in transition_statuses:
                    if existing_status != status and self._context_member(
                            service, media_type, tmdb_id, 'status', existing_status) is True:
                        self._context_add_to_service(service, media_type, tmdb_id, title, 'status',
                                                     operation='remove', status=existing_status)
            self._context_add_to_service(service, media_type, tmdb_id, title, 'status', status=status)
        elif operation == 'remove_all':
            statuses = (['plantowatch', 'watching', 'hold', 'completed', 'dropped']
                        if service == 'simkl' else
                        ['planning', 'watching', 'waiting', 'playing', 'watched', 'dropped', 'paused', 'favorites'])
            for status in statuses:
                if self._context_member(service, media_type, tmdb_id, 'status', status) is True:
                    self._context_add_to_service(service, media_type, tmdb_id, title, 'status', 'remove', status)
        elif operation == 'list':
            if service == 'mdblist':
                self._open_mdblist_list_manager(media_type, tmdb_id, title)
            else:
                self._open_trakt_list_manager(media_type, tmdb_id, title)
        elif operation == 'create':
            self._create_trakt_list_with_item(media_type, tmdb_id, title)
        elif operation in ('watch', 'unwatch'):
            self._context_mark_remote_watched(service, media_type, tmdb_id, title, operation == 'watch')
            _ryu_set_is_watched_ui(item, 'true' if operation == 'watch' else 'false')
            item.setInfo('video', {'playcount': 1 if operation == 'watch' else 0})
        elif operation == 'rate':
            self._context_rate_item(service, media_type, tmdb_id, title)
        elif operation == 'status_error':
            xbmcgui.Dialog().notification(service_names[service], 'Could not read account status. Check authorization and retry.',
                                          xbmcgui.NOTIFICATION_WARNING, 4000)
    def _open_mdblist_list_manager(self, media_type, tmdb_id, title):
        try:
            response = mdblist_request('GET', 'lists/user')
            response.raise_for_status()
            lists = _mdblist_list_catalog(response.json())
            if not lists:
                xbmcgui.Dialog().notification('MDBList', 'No personal lists found', xbmcgui.NOTIFICATION_INFO, 3000)
                return
            index = xbmcgui.Dialog().select('MDBList Static Lists', [str(x.get('name') or x.get('title') or x.get('id')) for x in lists])
            if index < 0:
                return
            row = lists[index]
            list_id = row.get('id')
            response = mdblist_request('GET', f'lists/{list_id}/items', params={'unified': 'true'})
            response.raise_for_status()
            exists = any(entry[0] == str(tmdb_id) and entry[1] == media_type
                         for entry in _mdblist_list_entries(response.json()))
            action = 'remove' if exists else 'add'
            payload = {'movies' if media_type == 'movie' else 'shows': [{'ids': {'tmdb': int(tmdb_id)}}]}
            result = mdblist_request('POST', f'lists/{list_id}/items/{action}', json_data=payload)
            result.raise_for_status()
            if hasattr(self, '_lists_cache'):
                self._lists_cache.clear()
            xbmcgui.Dialog().notification('MDBList', f'{"Removed from" if exists else "Added to"} {row.get("name") or "list"}', xbmcgui.NOTIFICATION_INFO, 2500)
        except Exception as exc:
            xbmcgui.Dialog().notification('MDBList', f'List update failed: {str(exc)[:70]}', xbmcgui.NOTIFICATION_ERROR, 4000)
    def _open_trakt_list_manager(self, media_type, tmdb_id, title):
        try:
            client_id = get_trakt_client_id()
            headers = {'Content-Type': 'application/json', 'trakt-api-version': '2',
                       'trakt-api-key': client_id, 'Authorization': f"Bearer {ADDON.getSetting('trakt_token').strip()}"}
            response = SESSION.get('https://api.trakt.tv/users/me/lists', headers=headers, timeout=5)
            response.raise_for_status()
            lists = response.json()
            if not isinstance(lists, list) or not lists:
                xbmcgui.Dialog().notification('Trakt', 'No custom lists found', xbmcgui.NOTIFICATION_INFO, 3000)
                return
            index = xbmcgui.Dialog().select('Trakt Custom Lists', [str(row.get('name') or 'List') for row in lists])
            if index < 0:
                return
            row = lists[index]
            slug = (row.get('ids') or {}).get('slug')
            if not slug:
                return
            list_url = f'https://api.trakt.tv/users/me/lists/{slug}'
            response = SESSION.get(f'{list_url}/items', headers=headers, timeout=5)
            response.raise_for_status()
            expected_type = 'movie' if media_type == 'movie' else 'show'
            exists = any(
                str(((entry.get(expected_type) or {}).get('ids') or {}).get('tmdb') or '') == str(tmdb_id)
                for entry in (response.json() or []) if isinstance(entry, dict)
            )
            payload = {'movies' if media_type == 'movie' else 'shows': [{'ids': {'tmdb': int(tmdb_id)}}]}
            suffix = '/remove' if exists else ''
            update = SESSION.post(f'{list_url}/items{suffix}', headers=headers, json=payload, timeout=12)
            if update:
                update.raise_for_status()
                self._lists_cache.clear()
                xbmcgui.Dialog().notification('Trakt', f'{"Removed from" if exists else "Added to"} {row.get("name") or "list"}', xbmcgui.NOTIFICATION_INFO, 2500)
        except Exception as exc:
            xbmcgui.Dialog().notification('Trakt', f'List update failed: {str(exc)[:70]}', xbmcgui.NOTIFICATION_ERROR, 4000)
    def _create_trakt_list_with_item(self, media_type, tmdb_id, title):
        name = xbmcgui.Dialog().input('New Trakt List Name')
        if not name or not name.strip():
            return
        try:
            client_id = get_trakt_client_id()
            headers = {'Content-Type': 'application/json', 'trakt-api-version': '2',
                       'trakt-api-key': client_id, 'Authorization': f"Bearer {ADDON.getSetting('trakt_token').strip()}"}
            response = SESSION.post('https://api.trakt.tv/users/me/lists', headers=headers,
                                    json={'name': name.strip(), 'privacy': 'private'}, timeout=12)
            response.raise_for_status()
            row = response.json().get('ids') or {}
            slug = row.get('slug')
            if not slug:
                raise RuntimeError('Trakt did not return a list ID')
            payload = {'movies' if media_type == 'movie' else 'shows': [{'ids': {'tmdb': int(tmdb_id)}}]}
            add = SESSION.post(f'https://api.trakt.tv/users/me/lists/{slug}/items', headers=headers, json=payload, timeout=12)
            add.raise_for_status()
            self._lists_cache.clear()
            xbmcgui.Dialog().notification('Trakt', f'Created list and added {title}', xbmcgui.NOTIFICATION_INFO, 3000)
        except Exception as exc:
            xbmcgui.Dialog().notification('Trakt', f'Could not create list: {str(exc)[:70]}', xbmcgui.NOTIFICATION_ERROR, 4000)
    def _context_mark_remote_watched(self, service, media_type, tmdb_id, title, watched, item=None):
        if media_type == 'episode':
            item = item or xbmcgui.ListItem()
            show_id = item.getProperty('show_tmdb_id') or str(tmdb_id)
            episode_id = item.getProperty('episode_tmdb_id').strip()
            season_no = int(item.getProperty('season_number') or 0)
            episode_no = int(item.getProperty('episode_number') or 0)
            if not show_id or not season_no or not episode_no:
                xbmcgui.Dialog().notification(service.upper(), 'Episode identifiers are missing; update was not sent.',
                                              xbmcgui.NOTIFICATION_ERROR, 3500)
                return False
            if episode_id:
                payload = {'episodes': [{'ids': {'tmdb': int(episode_id)}}]}
            else:
                payload = {'shows': [{'ids': {'tmdb': int(show_id)}, 'seasons': [
                    {'number': season_no, 'episodes': [{'number': episode_no}]}
                ]}]}
            try:
                if service == 'trakt':
                    client_id = get_trakt_client_id()
                    headers = {'Content-Type': 'application/json', 'trakt-api-version': '2',
                               'trakt-api-key': client_id,
                               'Authorization': f"Bearer {ADDON.getSetting('trakt_token').strip()}"}
                    endpoint = 'history' if watched else 'history/remove'
                    response = SESSION.post(f'https://api.trakt.tv/sync/{endpoint}', headers=headers,
                                            json=payload, timeout=12)
                elif service == 'simkl':
                    headers = {'Authorization': f"Bearer {ADDON.getSetting('simkl_token').strip()}",
                               'simkl-api-key': ADDON.getSetting('simkl_client_id').strip() or SIMKL_CLIENT_ID,
                               'Content-Type': 'application/json'}
                    endpoint = 'history' if watched else 'history/remove'
                    response = SESSION.post(f'https://api.simkl.com/sync/{endpoint}', headers=headers,
                                            json=payload, timeout=12)
                else:
                    headers = {'Authorization': f"Bearer {ADDON.getSetting('wetrakr_token').strip()}",
                               'Content-Type': 'application/json', 'User-Agent': 'RyuStream',
                               'wetrakr-api-key': ADDON.getSetting('wetrakr_client_id').strip() or WETRAKR_CLIENT_ID,
                               'wetrakr-api-version': '1'}
                    tracking_payload = payload
                    if 'episodes' in tracking_payload:
                        tracking_payload['episodes'][0]['status'] = 'watched'
                    else:
                        tracking_payload['shows'][0]['status'] = 'watched'
                    response = (SESSION.post('https://api.wetrakr.com/sync/tracking', headers=headers,
                                             json=tracking_payload, timeout=12) if watched else
                                SESSION.delete('https://api.wetrakr.com/sync/tracking', headers=headers,
                                               json=tracking_payload, timeout=12))
                response.raise_for_status()
            except Exception as exc:
                xbmcgui.Dialog().notification(service.upper(), f'Episode update failed: {str(exc)[:70]}',
                                              xbmcgui.NOTIFICATION_ERROR, 4000)
                return
            tmdb_id = episode_id or f'{show_id}:{season_no}:{episode_no}'
        elif service == 'trakt':
            client_id = get_trakt_client_id()
            headers = {'Content-Type': 'application/json', 'trakt-api-version': '2',
                       'trakt-api-key': client_id, 'Authorization': f"Bearer {ADDON.getSetting('trakt_token').strip()}"}
            bucket = 'movies' if media_type == 'movie' else 'shows'
            endpoint = 'history' if watched else 'history/remove'
            payload = {bucket: [{'ids': {'tmdb': int(tmdb_id)}}]}
            try:
                response = SESSION.post(f'https://api.trakt.tv/sync/{endpoint}', headers=headers, json=payload, timeout=12)
                response.raise_for_status()
            except Exception as exc:
                xbmcgui.Dialog().notification('Trakt', f'Watched update failed: {str(exc)[:70]}', xbmcgui.NOTIFICATION_ERROR, 4000)
                return
        if watched:
            init_db()
            with DB_LOCK:
                conn = sqlite3.connect(DB_PATH, timeout=15)
                conn.execute('REPLACE INTO watched_history (media_type, tmdb_id, watched_at) VALUES (?, ?, ?)',
                             (media_type, str(tmdb_id), int(time.time())))
                conn.commit()
                try:
                    if '_riyu_scrobble_worker' in globals():
                        _tid_w4487 = str(tid_s if 'tid_s' in locals() else tmdb_id).strip()
                        if _tid_w4487:
                            _mt_w4487 = 'tv' if str(media_type).lower() in ('tv', 'episode', 'show') else 'movie'
                            _ts_w4487 = int(now_ts if 'now_ts' in locals() else int(time.time()) or 0)
                            __import__('threading').Thread(target=_riyu_scrobble_worker, args=(_mt_w4487, _tid_w4487, 0, 0, _ts_w4487), daemon=True).start()
                except Exception as _e_w4487:
                    try:
                        xbmc.log('[RyuStream] scrobble_spawn_err_w4487: %s' % _e_w4487, xbmc.LOGWARNING)
                    except Exception:
                        pass
                conn.close()
        else:
            init_db()
            with DB_LOCK:
                conn = sqlite3.connect(DB_PATH, timeout=15)
                conn.execute('DELETE FROM watched_history WHERE media_type=? AND tmdb_id=?', (media_type, str(tmdb_id)))
                if media_type == 'movie' and str(tmdb_id).strip():
                    if watched:
                        conn.execute('CREATE TABLE IF NOT EXISTS watched_movies (tmdb_id TEXT PRIMARY KEY, watched_at INTEGER NOT NULL)')
                        conn.execute('REPLACE INTO watched_movies (tmdb_id, watched_at) VALUES (?, ?)', (str(tmdb_id).strip(), int(time.time())))
                    else:
                        conn.execute('DELETE FROM watched_movies WHERE tmdb_id=?', (str(tmdb_id).strip(),))
                conn.commit()
                conn.close()
        xbmcgui.Dialog().notification(service.upper(), f'{"Marked watched" if watched else "Marked unwatched"}: {title}', xbmcgui.NOTIFICATION_INFO, 2500)
        return True
    def _context_rate_item(self, service, media_type, tmdb_id, title):
        score = xbmcgui.Dialog().select(f'Rate {title}', [str(value) for value in range(1, 11)])
        if score < 0:
            return
        rating = score + 1
        if media_type == 'episode' and not str(tmdb_id).isdigit():
            xbmcgui.Dialog().notification(service.upper(), 'TMDb episode ID is unavailable for rating.',
                                          xbmcgui.NOTIFICATION_WARNING, 3000)
            return
        bucket = 'movies' if media_type == 'movie' else ('episodes' if media_type == 'episode' else 'shows')
        payload = {bucket: [{'rating': rating, 'ids': {'tmdb': int(tmdb_id)}}]}
        try:
            if service == 'trakt':
                client_id = get_trakt_client_id()
                headers = {'Content-Type': 'application/json', 'trakt-api-version': '2',
                           'trakt-api-key': client_id, 'Authorization': f"Bearer {ADDON.getSetting('trakt_token').strip()}"}
                response = SESSION.post('https://api.trakt.tv/sync/ratings', headers=headers, json=payload, timeout=12)
            else:
                headers = {'Authorization': f"Bearer {ADDON.getSetting('wetrakr_token').strip()}",
                           'Content-Type': 'application/json', 'User-Agent': 'RyuStream',
                           'wetrakr-api-key': ADDON.getSetting('wetrakr_client_id').strip() or WETRAKR_CLIENT_ID,
                           'wetrakr-api-version': '1'}
                response = SESSION.post('https://api.wetrakr.com/sync/ratings', headers=headers, json=payload, timeout=12)
            response.raise_for_status()
            xbmcgui.Dialog().notification(service.upper(), f'Rated {title}: {rating}/10', xbmcgui.NOTIFICATION_INFO, 2500)
        except Exception as exc:
            xbmcgui.Dialog().notification(service.upper(), f'Rating failed: {str(exc)[:70]}', xbmcgui.NOTIFICATION_ERROR, 4000)
    def open_home_item_context(self, control_id):
        """RedLight-inspired context actions for catalog posters on every Home row."""
        try:
            item = self.getControl(control_id).getSelectedItem()
        except Exception:
            item = None
        if not item:
            return
        tmdb_id = item.getProperty('tmdb_id').strip()
        media_type = item.getProperty('media_type').strip().lower()
        if media_type == 'episode':
            tmdb_id = item.getProperty('show_tmdb_id').strip() or tmdb_id
        if not tmdb_id or media_type not in ('movie', 'tv', 'episode'):
            return
        title = item.getLabel() or 'Selected title'
        actions = [('Play / Select Source', 'play'), ('View Details', 'details')]
        if media_type != 'episode':
            actions.extend([('Browse Recommended', 'recommended'), ('Browse Similar', 'similar')])
        for service, service_name, _setting in LIST_SERVICE_ORDER:
            if is_list_service_authorized(service) and not (media_type == 'episode' and service == 'mdblist'):
                actions.append((f'{service_name} Manager...', f'manager_{service}'))
        if media_type != 'episode' and is_list_service_authorized('trakt'):
            actions.append(('Trakt: Add / Remove from Watchlist', 'trakt_watchlist'))
        if media_type != 'episode':
            is_watched = item.getProperty('is_watched').strip().lower() == 'true'
            actions.append(('Mark as Unwatched' if is_watched else 'Mark as Watched',
                            'unwatched' if is_watched else 'watched'))
        hidden_key = f"{'tv' if media_type == 'episode' else media_type}:{tmdb_id}"
        actions.append(('Show this title on Home' if hidden_key in get_hidden_tmdb_ids() else 'Hide this title from Home',
                        'toggle_hidden'))
        actions.append(('Refresh Home', 'refresh'))
        selected = xbmcgui.Dialog().contextmenu([label for label, _ in actions])
        if selected < 0:
            return
        action = actions[selected][1]
        if action.startswith('manager_'):
            self._open_context_service_manager(action[len('manager_'):], media_type, tmdb_id, title, item)
        elif action == 'trakt_watchlist':
            membership = self._context_member('trakt', media_type, tmdb_id, 'watchlist')
            if membership is None:
                xbmcgui.Dialog().notification('Trakt', 'Could not read Watchlist status; check authorization and retry.',
                                              xbmcgui.NOTIFICATION_WARNING, 3500)
            else:
                self._context_add_to_service('trakt', media_type, tmdb_id, title, 'watchlist',
                                             operation='remove' if membership else 'add')
        elif action == 'play':
            self.play_media_item(item)
        elif action in ('recommended', 'similar'):
            self.populate_row(5001, 103, f'{media_type}/{tmdb_id}/{action}', f'{action.title()} โ| {title}')
            self.focus_panel_or_home(5001)
        elif action == 'details':
            if media_type == 'episode':
                season_no = int(item.getProperty('season_number') or 0)
                episode_no = int(item.getProperty('episode_number') or 0)
                season_data = fetch_tmdb_season(tmdb_id, season_no) or {}
                info = next((row for row in season_data.get('episodes', [])
                             if int(row.get('episode_number') or 0) == episode_no), {})
                plot = info.get('overview') or item.getProperty('plot') or 'No overview available.'
                xbmcgui.Dialog().textviewer(title, f'S{season_no:02d}E{episode_no:02d}  |  TMDb Episode {item.getProperty("episode_tmdb_id") or "N/A"}\n\n{plot}')
            else:
                info = fetch_tmdb_detail(media_type, tmdb_id) or {}
                year = (info.get('release_date') or info.get('first_air_date') or '')[:4]
                rating = info.get('vote_average', 'N/A')
                plot = info.get('overview') or 'No overview available.'
                xbmcgui.Dialog().textviewer(title, f'{media_type.upper()}  |  {year}  |  TMDb {rating}\n\n{plot}')
        elif action == 'toggle_hidden':
            hidden = get_hidden_tmdb_ids()
            if hidden_key in hidden:
                hidden.remove(hidden_key)
                message = 'Title restored to Home'
            else:
                hidden.add(hidden_key)
                message = 'Title hidden from Home'
            set_hidden_tmdb_ids(hidden)
            self.load_default_rows()
            xbmcgui.Dialog().notification('RyuStream', message, xbmcgui.NOTIFICATION_INFO, 2500)
        elif action in ('watched', 'unwatched'):
            init_db()
            with DB_LOCK:
                conn = sqlite3.connect(DB_PATH, timeout=15)
                try:
                    now_ts = int(time.time())
                    tid_s = str(tmdb_id).strip()
                    if action == 'watched':
                        conn.execute('REPLACE INTO watched_history (media_type, tmdb_id, watched_at) VALUES (?, ?, ?)',
                                     (media_type, tid_s, now_ts))
                        if media_type == 'movie' and tid_s:
                            conn.execute('CREATE TABLE IF NOT EXISTS watched_movies (tmdb_id TEXT PRIMARY KEY, watched_at INTEGER NOT NULL)')
                            conn.execute('REPLACE INTO watched_movies (tmdb_id, watched_at) VALUES (?, ?)', (tid_s, now_ts))
                    else:
                        conn.execute('DELETE FROM watched_history WHERE media_type=? AND tmdb_id=?',
                                     (media_type, tid_s))
                        if media_type == 'movie' and tid_s:
                            conn.execute('DELETE FROM watched_movies WHERE tmdb_id=?', (tid_s,))
                    conn.commit()
                    try:
                        if '_riyu_scrobble_worker' in globals() and tid_s:
                            _mt_7166 = 'tv' if str(media_type).lower() in ('tv', 'episode', 'show') else 'movie'
                            __import__('threading').Thread(target=_riyu_scrobble_worker, args=(_mt_7166, tid_s, 0, 0, now_ts), daemon=True).start()
                    except Exception as _e_7166:
                        try:
                            xbmc.log('[RyuStream] scrobble_spawn_err_7166: %s' % _e_7166, xbmc.LOGWARNING)
                        except Exception:
                            pass
                finally:
                    conn.close()
            _ryu_set_is_watched_ui(item, 'true' if action == 'watched' else 'false')
            if action != 'watched':
                try:
                    if 'clear_watched_cache' in globals():
                        clear_watched_cache()
                except Exception as _e_wc:
                    try:
                        xbmc.log('[RyuStream] clear_watched_cache_err: %s' % _e_wc, xbmc.LOGWARNING)
                    except Exception:
                        pass
                try:
                    if not xbmc.Player().isPlaying():
                        xbmc.executebuiltin('Container.Refresh')
                except Exception:
                    pass
            item.setInfo('video', {'playcount': 1 if action == 'watched' else 0})
            xbmcgui.Dialog().notification('RyuStream', 'Watched status updated', xbmcgui.NOTIFICATION_INFO, 2000)
        elif action == 'refresh':
            self._lists_cache = {}
            self.load_default_rows()
    def _context_add_to_trakt_collection(self, media_type, tmdb_id, title):
        token = ADDON.getSetting('trakt_token').strip()
        client_id = get_trakt_client_id()
        bucket = 'movies' if media_type == 'movie' else 'shows'
        headers = {'Content-Type': 'application/json', 'trakt-api-version': '2',
                   'trakt-api-key': client_id, 'Authorization': f'Bearer {token}'}
        try:
            response = SESSION.post('https://api.trakt.tv/sync/collection', headers=headers,
                                    json={bucket: [{'ids': {'tmdb': int(tmdb_id)}}]}, timeout=12)
            xbmcgui.Dialog().notification('Trakt', 'Added to Library' if response.ok else f'Could not add (HTTP {response.status_code})',
                                          xbmcgui.NOTIFICATION_INFO if response.ok else xbmcgui.NOTIFICATION_ERROR, 3000)
        except Exception as exc:
            xbmc.log(f'[RyuStream] Trakt collection failed: {exc}', xbmc.LOGWARNING)
            xbmcgui.Dialog().notification('Trakt', 'Request failed; check account authorization', xbmcgui.NOTIFICATION_ERROR, 3500)
    def onClick(self, controlId):
        try:
            if controlId == 901:
                self.open_home_menu()
            elif controlId == 904:
                self.open_search_dialog()
            elif controlId == 902:
                self.load_authorize_cards()
                self.setFocusId(902)
            elif controlId == 910:
                self.open_more_menu()
            elif controlId == 911:
                self.open_settings_menu()
            elif controlId == 909:
                self.close()
            elif controlId == 7018:
                self.handle_auth_click('support', 'Buy Me a Coffee', '')
            elif 7001 <= controlId <= 7016:
                providers = [
                    ('alldebrid', 'AllDebrid', 'ad_apikey'),
                    ('realdebrid', 'Real-Debrid', 'rd_apikey'),
                    ('torbox', 'TorBox', 'tb_apikey'),
                    ('premiumize', 'Premiumize', 'pm_apikey'),
                    ('trakt', 'Trakt', 'trakt_token'),
                    ('simkl', 'Simkl', 'simkl_token'),
                    ('mdblist', 'MDBList', 'mdblist_token'),
                    ('wetrakr', 'WeTrakr', 'wetrakr_token'),
                ]
                provider_index = controlId - 7001 if controlId <= 7008 else controlId - 7009
                provider = providers[provider_index]
                xbmc.log(f"[RyuStream] provider control={controlId} id={provider[0]}", xbmc.LOGINFO)
                xbmcgui.Dialog().notification('RyuStream', f"{provider[1]} selected", xbmcgui.NOTIFICATION_INFO, 1500)
                self.handle_auth_click(*provider)
            elif controlId in (5001, 5002, 5003, 6001, 6002):
                panel = self.getControl(controlId)
                li = panel.getSelectedItem()
                if not li:
                    return
                more_act = li.getProperty('more_action')
                settings_act = li.getProperty('settings_action')
                srv_id = li.getProperty('srv_id')
                if settings_act:
                    if settings_act.startswith('home:'):
                        self.open_home_category(int(settings_act.split(':', 1)[1]))
                    elif settings_act.startswith('search:'):
                        self.open_search_dialog(settings_act.split(':', 1)[1])
                    elif settings_act == 'preferences':
                        ADDON.openSettings()
                elif more_act:
                    self.handle_more_tile(more_act)
                elif srv_id:
                    self.handle_auth_click(srv_id, li.getProperty('srv_name') or li.getLabel(), li.getProperty('setting_id'))
                else:
                    self.play_media_item(li)
        except Exception as e:
            xbmc.log(f'[RyuStream] menu click failed control={controlId}: {e}', xbmc.LOGERROR)
            xbmcgui.Dialog().notification('Menu Error', str(e)[:60], xbmcgui.NOTIFICATION_ERROR, 4000)
    def onAction(self, action):
        action_id = action.getId()
        if action_id in (101, 108, 117) and self.getFocusId() in (5001, 5002, 5003):
            self.open_home_item_context(self.getFocusId())
            return
        if action_id in (10, 13, 92, 110, 122) or action.getButtonCode() in (27, 61467, 61448):
            self.close()
class QRAuthDialog(xbmcgui.WindowDialog):
    def __init__(self, title, qr_target_url, display_url, pin_code, instruction=None):
        super().__init__()
        self.cancelled = False
        white_tex = os.path.join(ADDON_PATH, 'resources', 'skins', 'Default', 'media', 'white.png')
        qr_img_url = "https://" + "api." + "qrserver.com" + "/v1/create-qr-code/?size=320x320&data=" + urllib.parse.quote(qr_target_url)
        self.addControl(xbmcgui.ControlImage(0, 0, 1280, 720, white_tex, colorDiffuse='CC000000'))
        self.addControl(xbmcgui.ControlImage(340, 80, 600, 560, white_tex, colorDiffuse='FF0F172A'))
        self.addControl(xbmcgui.ControlLabel(360, 100, 560, 40, f"[B]{title}[/B]", font='font14', textColor='FF10B981', alignment=2))
        self.addControl(xbmcgui.ControlLabel(360, 140, 560, 42, instruction or "Scan QR Code with your phone camera", font='font12', textColor='FFE2E8F0', alignment=2))
        self.addControl(xbmcgui.ControlImage(528, 228, 224, 224, qr_img_url))
        self.addControl(xbmcgui.ControlLabel(360, 515, 560, 30, f"URL: [COLOR cyan]{display_url}[/COLOR]", font='font12', textColor='FFFFFFFF', alignment=2))
        self.addControl(xbmcgui.ControlLabel(360, 545, 560, 35, f"CODE: [COLOR lime][B]{pin_code}[/B][/COLOR]", font='font14', textColor='FFFFFFFF', alignment=2))
        self.addControl(xbmcgui.ControlLabel(360, 595, 560, 30, "Press ESC or Back to Close", font='font12', textColor='FF94A3B8', alignment=2))
    def onAction(self, action):
        action_id = action.getId()
        if action_id in (10, 13, 92, 110, 122) or action.getButtonCode() in (27, 61467, 61448):
            self.cancelled = True
            self.close()
def authorize_service(srv_id, name, setting_id, on_success=None):
    monitor = xbmc.Monitor()
    try:
        if srv_id not in ('support', 'coffee') and setting_id:
            current_credential = ADDON.getSetting(setting_id).strip()
            if current_credential:
                confirmed = xbmcgui.Dialog().yesno(
                    f"Reauthorize {name}?",
                    f"{name} is already connected. Reauthorize and replace the saved credential?"
                )
                if not confirmed:
                    return
        if srv_id in ('support', 'coffee'):
            coffee_url = "https://" + "buymeacoffee.com" + "/ryustream"
            qr_target, verify_url, user_code = coffee_url, 'buymeacoffee.com', 'THANK YOU!'
            qr_dlg = QRAuthDialog('Support RyuStream Developer', qr_target, verify_url, user_code)
            xbmc.log(f'[RyuStream] QR show target={qr_target} display={verify_url} code={user_code}', xbmc.LOGINFO)
            xbmcgui.Dialog().notification('RyuStream QR', f'Code: {user_code}', xbmcgui.NOTIFICATION_INFO, 3000)
            qr_dlg.show()
            while not qr_dlg.cancelled and not monitor.abortRequested():
                xbmc.sleep(500)
            qr_dlg.close()
        elif srv_id == 'alldebrid':
            url = "https://" + "api." + "alldebrid.com" + "/v4/pin/get?agent=RyuStream"
            res = SESSION.get(url, headers={'User-Agent': 'RyuStream/3.0.0'}, timeout=5).json()
            data = res.get('data', dict())
            pin = data.get('pin', '')
            check = data.get('check', '')
            user_url = data.get('user_url') or ("https://" + "alldebrid.com" + "/pin/?pin=" + pin)
            base_url = data.get('base_url') or ("https://" + "alldebrid.com" + "/pin")
            if not pin:
                error = data.get('error') or res.get('error') or 'Authorization service returned no PIN'
                raise RuntimeError(f"AllDebrid: {error}")
            qr_target, verify_url, user_code = user_url, base_url, pin
            qr_dlg = QRAuthDialog('Authorize AllDebrid', qr_target, verify_url, user_code)
            xbmc.log(f'[RyuStream] QR show target={qr_target} display={verify_url} code={user_code}', xbmc.LOGINFO)
            xbmcgui.Dialog().notification('RyuStream QR', f'Code: {user_code}', xbmcgui.NOTIFICATION_INFO, 3000)
            qr_dlg.show()
            for _ in range(60):
                if qr_dlg.cancelled or monitor.abortRequested():
                    break
                xbmc.sleep(2000)
                chk_url = "https://" + "api." + "alldebrid.com" + f"/v4/pin/check?agent=RyuStream&check={check}&pin={pin}"
                chk = SESSION.get(chk_url, headers={'User-Agent': 'RyuStream/3.0.0'}, timeout=8).json()
                if chk.get('data', dict()).get('activated'):
                    ADDON.setSetting('ad_apikey', chk.get('data', dict()).get('apikey', ''))
                    qr_dlg.close()
                    xbmcgui.Dialog().notification('AllDebrid', 'Connected via QR Code!', xbmcgui.NOTIFICATION_INFO, 4000)
                    if on_success:
                        on_success()
                    return
            qr_dlg.close()
        elif srv_id == 'realdebrid':
            url = "https://" + "api." + "real-debrid.com" + f"/oauth/v2/device/code?client_id={RD_CLIENT_ID}&new_credentials=yes"
            res = SESSION.get(url, timeout=5).json()
            dev_code = res.get('device_code', '')
            user_code = res.get('user_code', '')
            ver_url = res.get('verification_url') or ("https://" + "real-debrid.com" + "/device")
            direct_url = res.get('direct_verification_url') or ver_url
            if not dev_code:
                error = res.get('error') or res.get('error_description') or 'Authorization service returned no device code'
                raise RuntimeError(f"Real-Debrid: {error}")
            qr_target, verify_url = direct_url, ver_url
            qr_dlg = QRAuthDialog('Authorize Real-Debrid', qr_target, verify_url, user_code)
            xbmc.log(f'[RyuStream] QR show target={qr_target} display={verify_url} code={user_code}', xbmc.LOGINFO)
            xbmcgui.Dialog().notification('RyuStream QR', f'Code: {user_code}', xbmcgui.NOTIFICATION_INFO, 3000)
            qr_dlg.show()
            for _ in range(60):
                if qr_dlg.cancelled or monitor.abortRequested():
                    break
                xbmc.sleep(2500)
                cred_url = "https://" + "api." + "real-debrid.com" + f"/oauth/v2/device/credentials?client_id={RD_CLIENT_ID}&code={dev_code}"
                cred_res = SESSION.get(cred_url, timeout=8)
                if cred_res.status_code == 200:
                    creds = cred_res.json()
                    tok_url = "https://" + "api." + "real-debrid.com" + "/oauth/v2/token"
                    tok_data = {
                        'client_id': creds['client_id'],
                        'client_secret': creds['client_secret'],
                        'code': dev_code,
                        'grant_type': 'http://' + 'oauth.net/grant_type/device/1.0'
                    }
                    tok_res = SESSION.post(tok_url, data=tok_data, timeout=8).json()
                    if tok_res.get('access_token'):
                        ADDON.setSetting('rd_apikey', str(tok_res['access_token']))
                        ADDON.setSetting('rd_client_id', str(creds.get('client_id') or ''))
                        ADDON.setSetting('rd_client_secret', str(creds.get('client_secret') or ''))
                        if tok_res.get('refresh_token'):
                            ADDON.setSetting('rd_refresh_token', str(tok_res['refresh_token']))
                        qr_dlg.close()
                        xbmcgui.Dialog().notification('Real-Debrid', 'Connected via QR Code!', xbmcgui.NOTIFICATION_INFO, 4000)
                        if on_success:
                            on_success()
                        return
            qr_dlg.close()
        elif srv_id == 'premiumize':
            url = "https://" + "www.premiumize.me/token"
            res = SESSION.post(url, data={'client_id': PM_CLIENT_ID, 'response_type': 'device_code'}, timeout=10).json()
            dev_code = res.get('device_code', '')
            user_code = res.get('user_code', '')
            ver_url = res.get('verification_uri') or ("https://" + "www.premiumize.me/device")
            if not dev_code:
                error = res.get('error') or 'Authorization service returned no device code'
                raise RuntimeError(f"Premiumize: {error}")
            qr_target, verify_url = f"{ver_url}?user_code={user_code}", ver_url
            qr_dlg = QRAuthDialog('Authorize Premiumize', qr_target, verify_url, user_code)
            xbmc.log(f'[RyuStream] QR show target={qr_target} display={verify_url} code={user_code}', xbmc.LOGINFO)
            xbmcgui.Dialog().notification('RyuStream QR', f'Code: {user_code}', xbmcgui.NOTIFICATION_INFO, 3000)
            qr_dlg.show()
            for _ in range(60):
                if qr_dlg.cancelled or monitor.abortRequested():
                    break
                xbmc.sleep(2500)
                tok_res = SESSION.post(url, data={'client_id': PM_CLIENT_ID, 'code': dev_code, 'grant_type': 'device_code'}, timeout=8).json()
                if tok_res.get('access_token'):
                    ADDON.setSetting('pm_apikey', tok_res['access_token'])
                    qr_dlg.close()
                    xbmcgui.Dialog().notification('Premiumize', 'Connected via QR Code!', xbmcgui.NOTIFICATION_INFO, 4000)
                    if on_success:
                        on_success()
                    return
            qr_dlg.close()
        elif srv_id == 'trakt':
            t_headers = {'Content-Type': 'application/json', 'trakt-api-version': '2', 'trakt-api-key': get_trakt_client_id()}
            url = "https://" + "api.trakt.tv/oauth/device/code"
            r = SESSION.post(url, json={'client_id': get_trakt_client_id()}, headers=t_headers, timeout=10)
            if not r.ok:
                raise RuntimeError(f"Trakt: HTTP {r.status_code}")
            res = r.json()
            dev_code = res.get('device_code', '')
            user_code = res.get('user_code', '')
            ver_url = res.get('verification_url') or ("https://" + "trakt.tv/activate")
            if not dev_code:
                raise RuntimeError("Trakt: Authorization service returned no device code")
            qr_target, verify_url = f"{ver_url}?code={user_code}", ver_url
            qr_dlg = QRAuthDialog('Authorize Trakt.tv', qr_target, verify_url, user_code)
            xbmc.log(f'[RyuStream] QR show target={qr_target} display={verify_url} code={user_code}', xbmc.LOGINFO)
            xbmcgui.Dialog().notification('RyuStream QR', f'Code: {user_code}', xbmcgui.NOTIFICATION_INFO, 3000)
            qr_dlg.show()
            for _ in range(60):
                if qr_dlg.cancelled or monitor.abortRequested():
                    break
                xbmc.sleep(3000)
                tok_url = "https://" + "api.trakt.tv/oauth/device/token"
                tok_res = SESSION.post(tok_url, json={'code': dev_code, 'client_id': get_trakt_client_id()}, headers=t_headers, timeout=8)
                if tok_res.status_code == 200:
                    ADDON.setSetting('trakt_token', tok_res.json().get('access_token', ''))
                    clear_watched_cache('trakt')
                    qr_dlg.close()
                    xbmcgui.Dialog().notification('Trakt.tv', 'Connected via QR Code!', xbmcgui.NOTIFICATION_INFO, 4000)
                    if on_success:
                        on_success()
                    return
            qr_dlg.close()
        elif srv_id == 'simkl':
            url = "https://" + "api." + "simkl.com" + f"/oauth/pin?client_id={SIMKL_CLIENT_ID}"
            res = SESSION.get(url, timeout=5).json()
            user_code = res.get('user_code', '')
            ver_url = res.get('verification_url') or ("https://" + "simkl.com" + "/pin")
            if not user_code:
                raise RuntimeError("Simkl: Authorization service returned no PIN")
            qr_target, verify_url = f"{ver_url}/{user_code}", ver_url
            qr_dlg = QRAuthDialog('Authorize Simkl', qr_target, verify_url, user_code)
            xbmc.log(f'[RyuStream] QR show target={qr_target} display={verify_url} code={user_code}', xbmc.LOGINFO)
            xbmcgui.Dialog().notification('RyuStream QR', f'Code: {user_code}', xbmcgui.NOTIFICATION_INFO, 3000)
            qr_dlg.show()
            for _ in range(60):
                if qr_dlg.cancelled or monitor.abortRequested():
                    break
                xbmc.sleep(3000)
                chk_url = "https://" + "api." + "simkl.com" + f"/oauth/pin/{user_code}?client_id={SIMKL_CLIENT_ID}"
                chk = SESSION.get(chk_url, timeout=8).json()
                if chk.get('result') == 'OK' and chk.get('access_token'):
                    ADDON.setSetting('simkl_token', chk['access_token'])
                    clear_watched_cache('simkl')
                    qr_dlg.close()
                    xbmcgui.Dialog().notification('Simkl', 'Connected via QR Code!', xbmcgui.NOTIFICATION_INFO, 4000)
                    if on_success:
                        on_success()
                    return
            qr_dlg.close()
        elif srv_id == 'wetrakr':
            api_base = 'https://api.wetrakr.com'
            qr_dlg = None
            failed = False
            try:
                code_response = SESSION.post(f'{api_base}/oauth/device/code', json={}, timeout=10)
                code_response.raise_for_status()
                code_data = code_response.json()
                device_code = str(code_data.get('device_code') or '')
                user_code = str(code_data.get('user_code') or '')
                verify_url = str(code_data.get('verification_url') or 'https://wetrakr.com/activate?platform=kodi')
                interval = max(2, min(15, int(code_data.get('interval') or 5)))
                expires_in = max(interval, min(900, int(code_data.get('expires_in') or 600)))
                if not device_code or not user_code:
                    raise RuntimeError('WeTrakr did not return a device code')
                separator = '&' if '?' in verify_url else '?'
                qr_target = f'{verify_url}{separator}code={urllib.parse.quote(user_code)}'
                qr_dlg = QRAuthDialog('Authorize WeTrakr', qr_target, verify_url, user_code)
                xbmc.log(f'[RyuStream] QR show target={qr_target} display={verify_url} code={user_code}', xbmc.LOGINFO)
                xbmcgui.Dialog().notification('RyuStream QR', f'Code: {user_code}', xbmcgui.NOTIFICATION_INFO, 3000)
                qr_dlg.show()
                deadline = time.time() + expires_in
                while time.time() < deadline and not qr_dlg.cancelled and not monitor.abortRequested():
                    xbmc.sleep(interval * 1000)
                    token_response = SESSION.post(f'{api_base}/oauth/device/token', json={'device_code': device_code}, timeout=8)
                    if token_response.status_code == 200:
                        access_token = str(token_response.json().get('access_token') or '')
                        if access_token:
                            ADDON.setSetting(setting_id, access_token)
                            qr_dlg.close()
                            xbmcgui.Dialog().notification('WeTrakr', 'Connected via device authorization!', xbmcgui.NOTIFICATION_INFO, 4000)
                            if on_success:
                                on_success()
                            return
                    else:
                        try:
                            token_error = token_response.json().get('error')
                        except Exception:
                            token_error = ''
                        if token_error not in ('authorization_pending', 'slow_down'):
                            raise RuntimeError(f'WeTrakr authorization: {token_error or token_response.status_code}')
                        if token_error == 'slow_down':
                            interval = min(15, interval + 2)
            except Exception as exc:
                xbmc.log(f'[RyuStream] WeTrakr device authorization failed: {exc}', xbmc.LOGWARNING)
                failed = True
            finally:
                if qr_dlg:
                    qr_dlg.close()
            if monitor.abortRequested():
                return
            if failed or (qr_dlg and not qr_dlg.cancelled):
                keyboard = xbmc.Keyboard(ADDON.getSetting(setting_id), 'Paste WeTrakr access token')
                keyboard.doModal()
                if keyboard.isConfirmed() and keyboard.getText().strip():
                    ADDON.setSetting(setting_id, keyboard.getText().strip())
                    xbmcgui.Dialog().notification('WeTrakr', 'Token saved. Watch history API is not available yet.', xbmcgui.NOTIFICATION_INFO, 4000)
                    if on_success:
                        on_success()
        elif srv_id == 'mdblist':
            client_id = (ADDON.getSetting('mdblist_client_id') or MDBLIST_CLIENT_ID).strip()
            if not client_id:
                keyboard = xbmc.Keyboard('', 'Enter MDBList OAuth Client ID (from your MDBList app)')
                keyboard.doModal()
                if not keyboard.isConfirmed() or not keyboard.getText().strip():
                    xbmcgui.Dialog().notification('MDBList', 'Client ID is required. Set it in MDBList settings first.', xbmcgui.NOTIFICATION_WARNING, 4500)
                    return
                client_id = keyboard.getText().strip()
                ADDON.setSetting('mdblist_client_id', client_id)
            code_response = SESSION.post(MDBLIST_OAUTH_DEVICE_URL,
                                         data={'client_id': client_id, 'scope': 'write'}, timeout=12)
            if not code_response.ok:
                detail = ''
                try:
                    body = code_response.json()
                    detail = body.get('error_description') or body.get('error') or body.get('message') or ''
                except Exception:
                    detail = (code_response.text or '').strip()
                raise RuntimeError(f'MDBList rejected Client ID (HTTP {code_response.status_code}) {detail}')
            device = code_response.json()
            device_code = str(device.get('device_code') or '')
            user_code = str(device.get('user_code') or '')
            verify_url = str(device.get('verification_uri') or device.get('verification_url') or
                             'https://mdblist.com/oauth/device').rstrip('/')
            interval = max(2, min(15, int(device.get('interval') or 5)))
            expires_in = max(interval, min(900, int(device.get('expires_in') or 300)))
            if not device_code or not user_code:
                raise RuntimeError('MDBList did not return an OAuth device code')
            # Match RedLight's device authorization behavior: prefer the provider's
            # complete approval URL; otherwise open its approval page with the code
            # filled in, so scanning the QR does not require a separate API-key step.
            qr_target = ''
            for key in ('verification_uri_complete', 'verification_url_complete',
                        'direct_verification_url', 'user_url'):
                value = str(device.get(key) or '').strip()
                if value.startswith(('https://', 'http://')):
                    qr_target = value
                    break
            if not qr_target:
                separator = '&' if '?' in verify_url else '?'
                qr_target = f'{verify_url}{separator}code={urllib.parse.quote(user_code)}'
            qr_dlg = QRAuthDialog(
                'Authorize MDBList', qr_target, verify_url, user_code,
                instruction='Scan QR to open MDBList, then approve RyuStream.'
            )
            xbmc.log(f'[RyuStream] QR show target={qr_target} display={verify_url} code={user_code}', xbmc.LOGINFO)
            xbmcgui.Dialog().notification('RyuStream QR', f'Code: {user_code}', xbmcgui.NOTIFICATION_INFO, 3000)
            qr_dlg.show()
            deadline = time.time() + expires_in
            while time.time() < deadline and not qr_dlg.cancelled and not monitor.abortRequested():
                xbmc.sleep(interval * 1000)
                token_response = SESSION.post(MDBLIST_OAUTH_TOKEN_URL, data={
                    'grant_type': 'urn:ietf:params:oauth:grant-type:device_code',
                    'device_code': device_code, 'client_id': client_id
                }, timeout=10)
                if token_response.status_code == 200:
                    tokens = token_response.json()
                    access_token = str(tokens.get('access_token') or '')
                    if access_token:
                        # Do not claim authorization succeeded just because the token
                        # endpoint returned 200. Confirm the new token can access the
                        # account before persisting it (otherwise writes fail later with
                        # MDBList's vague "Client not valid" response).
                        profile_response = SESSION.get(
                            'https://api.mdblist.com/user',
                            headers={'Authorization': f'Bearer {access_token}'}, timeout=12)
                        if not profile_response.ok:
                            try:
                                profile_error = profile_response.json()
                                profile_error = (profile_error.get('detail') or profile_error.get('error') or
                                                 profile_error.get('message') or '')
                            except Exception:
                                profile_error = ''
                            if not profile_error:
                                profile_error = (profile_response.text or '').strip()
                            qr_dlg.close()
                            raise RuntimeError(
                                f'MDBList token check failed (HTTP {profile_response.status_code}) '
                                f'{" ".join(str(profile_error).split())[:100]}')
                        profile = profile_response.json()
                        if not isinstance(profile, dict) or not (profile.get('username') or profile.get('user_id')):
                            qr_dlg.close()
                            raise RuntimeError('MDBList token check returned no account profile')
                        ADDON.setSetting('mdblist_token', access_token)
                        ADDON.setSetting('mdblist_refresh', str(tokens.get('refresh_token') or ''))
                        ADDON.setSetting('mdblist_user', str(profile.get('username') or profile.get('user_id')))
                        qr_dlg.close()
                        xbmcgui.Dialog().notification('MDBList', 'Connected via device authorization!', xbmcgui.NOTIFICATION_INFO, 4000)
                        if on_success:
                            on_success()
                        return
                else:
                    try:
                        token_error = token_response.json().get('error')
                    except Exception:
                        token_error = ''
                    if token_error == 'slow_down':
                        interval = min(15, interval + 2)
                    elif token_error not in ('authorization_pending', ''):
                        raise RuntimeError(f'MDBList authorization: {token_error or token_response.status_code}')
            qr_dlg.close()
            if not monitor.abortRequested() and not (qr_dlg and qr_dlg.cancelled):
                xbmcgui.Dialog().notification('MDBList', 'Authorization expired. Please try again.', xbmcgui.NOTIFICATION_WARNING, 4000)
        elif srv_id == 'torbox':
            api_base = 'https://api.torbox.app/v1/api'
            qr_dlg = None
            failed = False
            try:
                start_res = SESSION.get(f'{api_base}/user/auth/device/start?app=RyuStream', timeout=10)
                start_res.raise_for_status()
                body = start_res.json()
                data = body.get('data') if isinstance(body, dict) and isinstance(body.get('data'), dict) else body
                device_code = str(data.get('device_code') or '')
                user_code = str(data.get('code') or data.get('user_code') or '')
                qr_target = str(data.get('verification_url') or 'https://torbox.app/oauth/device')
                verify_url = str(data.get('friendly_verification_url') or qr_target)
                if not device_code or not user_code:
                    raise RuntimeError(body.get('detail') or 'TorBox did not return a device code')
                qr_dlg = QRAuthDialog(
                    'Authorize TorBox', qr_target, verify_url, user_code,
                    instruction='Scan QR to open TorBox, then approve RyuStream.'
                )
                xbmc.log(f'[RyuStream] QR show target={qr_target} display={verify_url} code={user_code}', xbmc.LOGINFO)
                xbmcgui.Dialog().notification('RyuStream QR', f'Code: {user_code}', xbmcgui.NOTIFICATION_INFO, 3000)
                qr_dlg.show()
                deadline = time.time() + 600
                while time.time() < deadline and not qr_dlg.cancelled and not monitor.abortRequested():
                    xbmc.sleep(3000)
                    tok_res = SESSION.post(
                        f'{api_base}/user/auth/device/token',
                        json={'device_code': device_code},
                        timeout=10
                    )
                    if tok_res.status_code == 200:
                        tok_body = tok_res.json()
                        tok_data = tok_body.get('data') if isinstance(tok_body, dict) and isinstance(tok_body.get('data'), dict) else tok_body
                        api_key = str(tok_data.get('access_token') or tok_data.get('token') or '')
                        if api_key:
                            ADDON.setSetting(setting_id, api_key)
                            qr_dlg.close()
                            xbmcgui.Dialog().notification('TorBox', 'Connected via QR Code!', xbmcgui.NOTIFICATION_INFO, 4000)
                            if on_success:
                                on_success()
                            return
                    elif tok_res.status_code not in (400, 401, 403, 404, 429):
                        try:
                            detail = tok_res.json().get('detail') or tok_res.status_code
                        except Exception:
                            detail = tok_res.status_code
                        raise RuntimeError(f'TorBox authorization: {detail}')
            except Exception as exc:
                xbmc.log(f'[RyuStream] TorBox device authorization failed: {exc}', xbmc.LOGWARNING)
                failed = True
            finally:
                if qr_dlg:
                    qr_dlg.close()
            if monitor.abortRequested():
                return
            if failed:
                current = ADDON.getSetting(setting_id)
                kb = xbmc.Keyboard(current, f"Paste {name} API Key")
                kb.doModal()
                if kb.isConfirmed() and kb.getText().strip():
                    ADDON.setSetting(setting_id, kb.getText().strip())
                    xbmcgui.Dialog().notification(name, 'Saved Successfully!', xbmcgui.NOTIFICATION_INFO, 3000)
                    if on_success:
                        on_success()
    except Exception as e:
        xbmcgui.Dialog().notification(f'{name} Error', str(e)[:60], xbmcgui.NOTIFICATION_ERROR, 5000)
class RyuHomeWindow(xbmcgui.WindowXMLDialog):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.loaded = False
        self.row1_mode = 'catalog'
        self.quality_mode = ADDON.getSetting('quality_filter') or 'All (4K / 1080p / 720p)'
    def onInit(self):
        xbmc.executebuiltin('Dialog.Close(busydialog)')
        xbmc.executebuiltin('Dialog.Close(busydialognocancel)')
        if ADDON.getSetting('asked_auto_start') != 'true':
            # Persist before showing the prompt so closing the window cannot cause repeat prompts.
            ADDON.setSetting('asked_auto_start', 'true')
            if xbmcgui.Dialog().yesno(
                    'Auto-Start RyuStream',
                    'Would you like RyuStream to launch automatically whenever Kodi starts? (You can change this later in RyuStream Settings > Startup.)'):
                ADDON.setSetting('auto_start_on_boot', 'true')
        try:
            self.getControl(102).setLabel(f"v{ADDON.getAddonInfo('version')}")
        except Exception:
            pass
        self.update_quality_button()
        if not self.loaded:
            self.loaded = True
            self.load_default_rows()
    def update_quality_button(self):
        pass
    def focus_panel_or_home(self, panel_id=5001):
        try:
            panel = self.getControl(panel_id)
            if panel.size() > 0:
                self.setFocusId(panel_id)
                return
        except Exception:
            pass
        self.setFocusId(901)
    def set_cloud_mode(self, enabled):
        if enabled:
            self.setProperty('cloud_mode', 'true')
        else:
            self.clearProperty('cloud_mode')
        self.getControl(8011).setVisible(not enabled)
        self.getControl(8010).setVisible(enabled)
        self.getControl(8012).setVisible(not enabled)
        self.set_provider_logos_visible(enabled)
    def set_provider_logos_visible(self, visible):
        for control_id in range(7001, 7019):
            try:
                self.getControl(control_id).setVisible(visible)
            except Exception:
                pass
    def populate_row(self, panel_id, label_id, endpoint, title, extra_params=None):
        if panel_id == 5001:
            self.row1_mode = 'catalog'
        self.getControl(label_id).setLabel(f"[B]{title}[/B]")
        params = dict(extra_params or {})
        anime_only = bool(params.pop('_anime_only', False))
        items = fetch_tmdb(endpoint, params)
        xbmc.log(f'[RYU-DBG] fetch_tmdb {endpoint} -> count={len(items) if isinstance(items, list) else type(items)}', xbmc.LOGINFO)
        hidden_ids = get_hidden_tmdb_ids()
        if anime_only:
            items = [item for item in items
                     if item.get('media_type') == 'tv'
                     and 16 in (item.get('genre_ids') or [])
                     and item.get('original_language') == 'ja']
        panel = self.getControl(panel_id)
        panel.reset()
        list_items = list()
        watched_ids = {}
        for watch_type in {item.get('media_type') or ('tv' if 'tv' in endpoint.lower() else 'movie') for item in items}:
            if watch_type in ('movie', 'tv'):
                watched_ids[watch_type] = get_watched_tmdb_ids(watch_type)
        for item in items:
            m_title = item.get('title') or item.get('name') or 'Unknown'
            year = (item.get('release_date') or item.get('first_air_date') or '')[:4]
            rating = str(round(float(item.get('vote_average', 0)), 1))
            plot = item.get('overview') or 'No overview available.'
            p_path = item.get('poster_path')
            b_path = item.get('backdrop_path')
            poster = ("https://" + "image." + "tmdb.org/t/p/w342" + p_path) if p_path else ''
            fanart = ("https://" + "image." + "tmdb.org/t/p/w1280" + b_path) if b_path else ''
            m_type = item.get('media_type') or ('tv' if 'tv' in endpoint else 'movie')
            if f'{m_type}:{item.get("id")}' in hidden_ids:
                continue
            li = xbmcgui.ListItem(label=str(m_title)[:145])
            li.setArt({'poster': poster, 'thumb': '', 'icon': poster, 'fanart': fanart})
            plot_text = str(item.get('overview') or '').strip()
            li.setProperty('subtitle', f"TMDb {rating}   |   {year}")
            li.setProperty('plot', plot_text)
            li.setProperty('year', year)
            li.setProperty('tmdb_id', str(item.get('id', '')))
            li.setProperty('media_type', m_type)
            watched, _res_info = apply_listitem_status(li, m_title, item.get('id'), media_type=m_type, synced_ids=watched_ids.get(m_type, set()), year=int(year) if str(year).isdigit() else 0, rating=float(rating) if str(rating).replace('.','',1).isdigit() else 0.0, plot=plot_text)

            list_items.append(li)
        xbmc.log(f'[RYU-DBG] panel={panel_id} built list_items={len(list_items)}', xbmc.LOGINFO)
        if list_items:
            panel.addItems(list_items)
    def load_default_rows(self):
        self.set_cloud_mode(False)
        self.populate_row(5001, 103, 'trending/all/week', 'TRENDING NOW')
        self.populate_row(5002, 104, 'movie/popular', 'POPULAR MOVIES')
        self.populate_row(5003, 105, 'discover/tv', 'POPULAR ANIME & SERIES', {'with_genres': '16', 'with_original_language': 'ja', 'sort_by': 'popularity.desc'})
        self.focus_panel_or_home(5001)
    def get_next_episode(self, tmdb_id, season, episode):
        """Delegate next-episode calculation to shared helper."""
        return _ryu_calc_next_episode(tmdb_id, season, episode)
    def open_home_menu(self):
        self.set_cloud_mode(False)
        choices = [
            'Trending Movies', 'Trending TV Shows', 'Trending Anime',
            'Popular Movies', 'Popular TV Shows', 'Popular Anime'
        ]
        idx = xbmcgui.Dialog().select('Home', choices)
        if idx < 0:
            return
        self.open_home_category(idx)
    def open_home_category(self, idx):
        self.set_cloud_mode(False)
        catalog = [
            ('trending/movie/day', 'Trending Movies', {}),
            ('trending/tv/day', 'Trending TV Shows', {}),
            ('trending/tv/day', 'Trending Anime', {'_anime_only': True}),
            ('movie/popular', 'Popular Movies', {}),
            ('tv/popular', 'Popular TV Shows', {}),
            ('discover/tv', 'Popular Anime', {'with_genres': '16', 'with_original_language': 'ja', 'sort_by': 'popularity.desc'})
        ]
        endpoint, title, filters = catalog[idx]
        self.populate_row(5001, 103, endpoint, title, filters)
        for panel_id, label_id in ((5002, 104), (5003, 105)):
            self.getControl(panel_id).reset()
            self.getControl(label_id).setLabel('')
        self.focus_panel_or_home(5001)
    def open_settings_menu(self):
        self.set_cloud_mode(False)
        shortcuts = [
            ('Trending Movies', 'Home catalog', 'home:0', 'tile_discover_v4.png'),
            ('Trending TV Shows', 'Home catalog', 'home:1', 'tile_discover_v4.png'),
            ('Trending Anime', 'Home catalog', 'home:2', 'tile_anime_v4.png'),
            ('Popular Movies', 'Home catalog', 'home:3', 'tile_discover_v4.png'),
            ('Popular TV Shows', 'Home catalog', 'home:4', 'tile_discover_v4.png'),
            ('Popular Anime', 'Home catalog', 'home:5', 'tile_anime_v4.png'),
            ('Search Movies', 'Search', 'search:movie', 'tile_discover_v4.png'),
            ('Search TV Shows', 'Search', 'search:tv', 'tile_discover_v4.png'),
            ('Search Anime', 'Search', 'search:anime', 'tile_anime_v4.png'),
            ('Add-on Preferences', 'Debrid, subtitle and app settings', 'preferences', 'tile_quality_v4.png')
        ]
        built = []
        for title, subtitle, action, icon_name in shortcuts:
            icon_path = os.path.join(ADDON_PATH, 'resources', 'skins', 'Default', 'media', icon_name)
            item = xbmcgui.ListItem(label=title, label2=subtitle)
            item.setProperty('settings_action', action)
            item.setProperty('plot', f'{title} | {subtitle}')
            item.setArt({'poster': icon_path, 'thumb': icon_path, 'icon': icon_path})
            built.append(item)
        self.getControl(103).setLabel('[B]Settings | Shortcuts[/B]')
        for panel_id in (5001, 5002, 5003):
            self.getControl(panel_id).reset()
        self.getControl(5001).addItems(built)
        self.focus_panel_or_home(5001)
    def load_authorize_cards(self):
        self.set_cloud_mode(True)
        media_dir = MEDIA_PATH
        def make_card(srv_id, name, setting_id, img_name, is_key=False):
            val = ADDON.getSetting(setting_id).strip() if setting_id else ''
            status = 'Open support page' if srv_id == 'support' else ("CONNECTED" if val else ("Enter API Key" if is_key else "Scan QR Code"))
            icon_p = os.path.join(media_dir, img_name)
            li = xbmcgui.ListItem(label=name, label2=status)
            li.setProperty('srv_id', srv_id)
            li.setProperty('srv_icon', icon_p)
            li.setProperty('srv_name', name)
            li.setProperty('setting_id', setting_id)
            li.setProperty('plot', f"{name} โ| Status: {status}")
            li.setArt({'poster': icon_p, 'thumb': icon_p, 'icon': icon_p})
            return li
        # เน|เธ|เธงเธ|เธตเน| 1 (5001): Debrid Cloud Providers (4 เธ|เธฒเธฃเน|เธ|เธซเธฅเธฑเธ|)
        row1_cards = [
            make_card('alldebrid', 'AllDebrid', 'ad_apikey', 'alldebrid.png'),
            make_card('realdebrid', 'Real-Debrid', 'rd_apikey', 'realdebrid.png'),
            make_card('torbox', 'TorBox', 'tb_apikey', 'torbox.png'),
            make_card('premiumize', 'Premiumize', 'pm_apikey', 'premiumize.png')
        ]
        # Row 2 (6002): Watchlist providers plus the Buy Me a Coffee support card.
        row2_cards = [
            make_card('trakt', 'Trakt', 'trakt_token', 'trakt.png'),
            make_card('simkl', 'Simkl', 'simkl_token', 'simkl.png'),
            make_card('mdblist', 'MDBList', 'mdblist_token', 'mdblist.png'),
            make_card('wetrakr', 'WeTrakr', 'wetrakr_token', 'wetrakr.png'),
            make_card('support', 'Buy Me a Coffee', '', 'support.png')
        ]
        self.getControl(603).setLabel("Debrid Cloud Providers  |  Scan QR Code to Authorize")
        p1 = self.getControl(6001)
        p1.reset()
        p1.addItems(row1_cards)
        self.getControl(604).setLabel("Watchlist Sync & Support (Trakt | Simkl | MDBList | WeTrakr)")
        p2 = self.getControl(6002)
        p2.reset()
        p2.addItems(row2_cards)
        # เธ|เน|เธญเธ|เน|เธ|เธงเธ|เธตเน| 3 (5003) เธ|เธฑเน|เธงเธ|เธฃเธฒเธงเน|เธ|เธทเน|เธญเน|เธซเน|เน|เธ|เธ|เธฑเธชเธญเธขเธนเน|เน|เธ|เน| 2 เน|เธ|เธงเธ|เธตเน|เธชเธฐเธญเธฒเธ|เธ|เธฒ
        # Keep focus on the Debrid Cloud tab after rendering the provider rows.
    def handle_auth_click(self, srv_id, name, setting_id):
        authorize_service(srv_id, name, setting_id, on_success=self.load_authorize_cards)
    def play_media_item(self, li, episode_override=None, queue_after_current=False):
        m_title = li.getLabel()
        tmdb_id = li.getProperty('tmdb_id')
        m_type = li.getProperty('media_type') or 'movie'
        if m_type == 'episode':
            tmdb_id = li.getProperty('show_tmdb_id') or tmdb_id
            try:
                episode_override = (int(li.getProperty('season_number') or 1),
                                    int(li.getProperty('episode_number') or 1))
            except ValueError:
                episode_override = (1, 1)
            m_type = 'tv'
        # เธ|เธฃเธงเธ|เธชเธญเธ|เธงเน|เธฒเน|เธ|เธทเน|เธญเธกเธ|เน|เธญ Debrid เธญเธขเน|เธฒเธ|เธ|เน|เธญเธข 1 เธ|เธฃเธดเธ|เธฒเธฃเธซเธฃเธทเธญเธขเธฑเธ|
        has_debrid = any(
            ADDON.getSetting(k).strip() and ADDON.getSetting(en) != 'false'
            for k, en in (('ad_apikey', 'enable_ad'), ('rd_apikey', 'enable_rd'), ('pm_apikey', 'enable_pm'), ('tb_apikey', 'enable_tb'))
        )
        if not has_debrid:
            xbmcgui.Dialog().ok('Debrid Required', 'Please authorize AllDebrid, Real-Debrid, Premiumize, or TorBox in "Debrid Cloud (Authorize)" first.')
            self.load_authorize_cards()
            return
        season = 1
        episode = 1
        requested_episodes = [(season, episode)]
        if m_type == 'tv':
            if episode_override:
                season, episode = episode_override
            else:
                picker_backdrop = li.getArt('fanart') or li.getArt('poster')
                show_details = fetch_tmdb_detail('tv', tmdb_id) or {}
                seasons = [row for row in (show_details.get('seasons') or [])
                           if isinstance(row, dict) and int(row.get('episode_count') or 0) > 0]
                seasons.sort(key=lambda row: int(row.get('season_number') or 0))
                if not seasons:
                    xbmcgui.Dialog().notification('TV Episodes', 'Season information is unavailable for this show.',
                                                  xbmcgui.NOTIFICATION_WARNING, 3500)
                    return
                season_labels = []
                for row in seasons:
                    season_no = int(row.get('season_number') or 0)
                    season_name = row.get('name') or ('Specials' if season_no == 0 else f'Season {season_no}')
                    episode_count = int(row.get('episode_count') or 0)
                    season_labels.append(f'S{season_no:02d}  |  {season_name}  |  {episode_count} Episodes')
                _w_seasons, _w_indices = riyu_build_watched_sets(tmdb_id, 'tv', seasons)
                season_index = select_fullscreen_season(
                    f'{m_title}  |  | Select Season', picker_backdrop, seasons, watched_seasons=_w_seasons)
                if season_index < 0:
                    return
                season = int(seasons[season_index].get('season_number') or 0)
                season_details = fetch_tmdb_season(tmdb_id, season) or {}
                episodes = [row for row in (season_details.get('episodes') or [])
                            if isinstance(row, dict) and row.get('episode_number') is not None]
                episodes.sort(key=lambda row: int(row.get('episode_number') or 0))
                if not episodes:
                    xbmcgui.Dialog().notification('TV Episodes', 'Episode information is unavailable for this season.',
                                                  xbmcgui.NOTIFICATION_WARNING, 3500)
                    return
                episode_labels = []
                for row in episodes:
                    episode_no = int(row.get('episode_number') or 0)
                    episode_title = row.get('name') or f'Episode {episode_no}'
                    air_date = row.get('air_date') or ''
                    runtime = row.get('runtime')
                    detail_parts = []
                    if air_date:
                        _d = str(air_date).strip()
                        detail_parts.append(_d[:10] if len(_d) >= 10 else _d[:4])
                    if runtime:
                        detail_parts.append(f'{int(runtime)} min')
                    suffix = f"  |  {'  |  '.join(detail_parts)}" if detail_parts else ''
                    episode_labels.append(f'S{season:02d}E{episode_no:02d}  |  {episode_title}{suffix}')
                _tmdb_for_ep = locals().get('tmdb_id') or locals().get('tid') or ''
                _, _w_eps = riyu_build_watched_sets(_tmdb_for_ep, 'tv', season_no=season, total_episodes=len(episodes))
                _w_indices = [i for i, ep in enumerate(episodes) if int(ep.get('episode_number') or 0) in _w_eps]
                episode_index = select_fullscreen_row(
                    f'{m_title} | S{season:02d}',
                    picker_backdrop, episode_labels,
                    watched_indices=_w_eps, tmdb_id=_tmdb_for_ep, season_no=season, watched_episodes=_w_eps)
                if episode_index < 0:
                    return
                episode = int(episodes[episode_index].get('episode_number') or 1)
            requested_episodes = [(season, episode)]
        backdrop = li.getArt('fanart') or li.getArt('poster')
        internal_enabled = True
        external_allowed = ADDON.getSettingBool('enable_external_scraper')
        scrape_dialog = ScrapeBackdropDialog(m_title, backdrop)
        scrape_dialog.update_status('Searching Internal Scrapers (Torrentio / Comet / Torz)...', '4K / 1080p / 720p')
        scrape_dialog.show()
        xbmc.sleep(50)
        result = {'streams': [], 'errors': [], 'cache_summary': None, 'phase': 'scrape'}
        def scrape(run_internal=True, run_external=False):
            global threading
            try:
                imdb_id = get_imdb_id(tmdb_id, m_type)
                if not imdb_id: raise RuntimeError('No IMDb ID')
                found = list(result['streams']) if run_external and not run_internal else []
                for s_no, e_no in requested_episodes:
                    ep_res = []
                    if run_internal:
                        ep_res.extend(search_internal_streams(imdb_id, m_type, s_no, e_no))
                    if run_external:
                        ep_res.extend(search_external_streams(m_title, li.getProperty('year'), imdb_id, m_type, s_no, e_no))
                    for st in ep_res:
                        st['_season'] = s_no
                        st['_episode'] = e_no
                    found.extend(ep_res)
                unique, seen = [], {}
                for st in found:
                    mag = st.get('magnet', '')
                    if not mag: continue
                    ih = re.search(r'btih:([^&]+)', mag, re.I)
                    dk = (str(st.get('source_type','')).lower(), ih.group(1).lower() if ih else mag.lower())
                    sn = f"{st.get('source_type','Scraper')} / {st.get('scraper','Unknown')}"
                    if dk in seen:
                        if sn not in unique[seen[dk]]['sources']: unique[seen[dk]]['sources'].append(sn)
                    else:
                        st['sources'] = [sn]; st['label'] = f"[{sn}] {st.get('name','Stream')}"[:220]
                        seen[dk] = len(unique); unique.append(st)
                result['streams'] = unique
            except Exception as e:
                result['errors'].append(str(e))
                xbmc.log(f'[RyuStream] next_ep scrape err={e!r}', xbmc.LOGWARNING)
            result['phase'] = 'cache'
            try: result['cache_summary'] = mark_provider_cache(result['streams'], get_imdb_id(tmdb_id, m_type), m_type, season, episode)
            except Exception as _ce:
                xbmc.log(f'[RyuStream] next_ep cache err={_ce!r}', xbmc.LOGWARNING)
                result['cache_summary'] = {'checked': [], 'errors': [], 'hits': 0, 'providers': {}}
            xbmc.log(f'[RyuStream] next_ep int done streams={len(result.get("streams") or [])} errs={result.get("errors")}', xbmc.LOGINFO)
        w = threading.Thread(target=scrape, args=(True, False), daemon=True); w.start()
        _w_deadline = time.monotonic() + 45.0
        _mon = xbmc.Monitor()
        while w.is_alive():
            if _mon.abortRequested(): break
            if time.monotonic() >= _w_deadline:
                scrape_dialog.update_status('Scraper timeout reached, finishing...', 'Using collected results')
                break
            xbmc.sleep(100)
        scrape_dialog.close()
        if w.is_alive():
            w.join(timeout=1.5)
        xbmc.log(f'[RyuStream] next_ep after_int alive={w.is_alive()} streams={len(result.get("streams") or [])}', xbmc.LOGINFO)
        ext_done = False
        while True:
            all_streams = result['streams']
            cache_summary = result.get('cache_summary') or {'checked': [], 'errors': [], 'hits': 0, 'providers': {}}
            counts = quality_counts(all_streams)
            source_counts = {'Internal': sum(1 for i in all_streams if any(s.startswith('Internal /') for s in i.get('sources',[]))), 'External': sum(1 for i in all_streams if any(s.startswith('External /') for s in i.get('sources',[])))}
            streams = balance_scraper_sources(apply_quality_filter(all_streams, self.quality_mode))
            streams.sort(key=lambda s: (0 if s.get('cache_status') == 'CACHED' else 1, 0 if ('[SEASON PACK]' in str(s.get('name', '')) or '[SEASON PACK]' in str(s.get('label', ''))) else 1))
            picker = None
            if not streams and ext_done:
                xbmcgui.Dialog().notification('RyuStream', 'No streams found.', xbmcgui.NOTIFICATION_INFO, 4000); return
            if not streams and not ext_done:
                sel = -2
            else:
                ext_st = 'Click top item / Press RIGHT' if not ext_done else str(source_counts['External'])
                display_streams = list(streams)
                has_ext_btn = False
                if not ext_done:
                    has_ext_btn = True
                    display_streams.insert(0, {'label': '[B][COLOR FFFFD700]+ Search External Scrapers (CocoScrapers)[/COLOR][/B]', 'name': '+ Search External Scrapers (CocoScrapers)', 'source_type': 'Action', 'scraper': 'External', 'sources': ['Action'], 'quality': '4K', 'size_gb': 0})
                picker = FullscreenStreamPickerDialog(m_title, backdrop, counts, display_streams, source_counts, ext_st, len(all_streams), all_streams=all_streams, cache_summary=cache_summary, can_search_external=(not ext_done))
                sel = picker.choose()
                if has_ext_btn and sel == 0:
                    sel = -2
                elif has_ext_btn and sel > 0:
                    sel -= 1
            if sel == -2:
                ADDON.setSettingBool('enable_external_scraper', True)
                if picker is not None: del picker
                ext_done = True
                ed = ScrapeBackdropDialog(m_title, backdrop); ed.update_status('Searching External Scrapers...', 'CocoScrapers'); ed.show()
                xbmc.log(f'[RyuStream] next_ep ext start title={m_title!r} s={season} e={episode}', xbmc.LOGINFO)
                ew = threading.Thread(target=scrape, args=(False, True), daemon=True); ew.start()
                _ew_deadline = time.monotonic() + 30.0
                _ew_mon = xbmc.Monitor()
                while ew.is_alive():
                    if _ew_mon.abortRequested():
                        xbmc.log('[RyuStream] next_ep ext abort requested', xbmc.LOGWARNING)
                        break
                    if time.monotonic() >= _ew_deadline:
                        ed.update_status('External scraper timeout reached...', 'Using collected results')
                        xbmc.log('[RyuStream] next_ep ext timeout reached', xbmc.LOGWARNING)
                        break
                    xbmc.sleep(100)
                ew.join(timeout=1.5)
                xbmc.log(f'[RyuStream] next_ep ext done alive={ew.is_alive()} total={len(result.get("streams") or [])}', xbmc.LOGINFO)
                ed.close(); continue
            if sel < 0:
                if picker is not None: del picker
                return
            break
        picker.show(); picker.show_resolving()
        stream_url = None
        resolved_stream_index = -1
        selected_provider = streams[sel].get('debrid_provider')
        attempt_indices = [sel]
        attempt_indices.extend([index for index, row in enumerate(streams) if index != sel and row.get('debrid_provider') == selected_provider][:4])
        attempt_indices.extend(index for index, row in enumerate(streams) if row.get('debrid_provider') != selected_provider)
        for attempt_number, curr_idx in enumerate(attempt_indices[:3], 1):
            target_stream = streams[curr_idx]
            provider_label = target_stream.get('provider_name') or target_stream.get('debrid_provider') or 'Debrid'
            source_labels = target_stream.get('sources') or []
            source_label = ' / '.join(str(label) for label in source_labels) or str(target_stream.get('source_type') or 'Scraper')
            picker.update_resolve_status(
                f'SOURCE: {source_label}  |  {provider_label}  |  {attempt_number}/{len(attempt_indices)}'
            )
            xbmc.sleep(50)
            try:
                stream_url = resolve_debrid_magnet(target_stream['magnet'], target_stream.get('debrid_provider'), target_stream.get('_season', season), target_stream.get('_episode', episode))
            except Exception as e:
                xbmc.log(f"[RyuStream] {provider_label} source index={curr_idx} resolve exception: {e}", xbmc.LOGWARNING)
                stream_url = None
            if stream_url:
                resolved_stream_index = curr_idx
                break
            else:
                xbmc.log(f'[RyuStream] {provider_label} source index={curr_idx} failed; continuing provider-priority fallback', xbmc.LOGWARNING)
        picker.close()
        del picker
        if not stream_url:
            xbmcgui.Dialog().notification('Debrid Error', 'All attempted stream sources failed to resolve', xbmcgui.NOTIFICATION_ERROR, 5000)
            return
        selected_stream = streams[resolved_stream_index]
        _ask_s = int(selected_stream.get('_season', season) or 0) if m_type == 'tv' else 0
        _ask_e = int(selected_stream.get('_episode', episode) or 0) if m_type == 'tv' else 0
        resume_start_sec = _ask_resume_start_seconds(m_type, tmdb_id, title=m_title, season=_ask_s, episode=_ask_e)
        _ryu_wait_resume_popup_closed()
        play_li = xbmcgui.ListItem(label=m_title, path=stream_url)
        set_video_info(play_li, m_title)
        sub_provider = ADDON.getSetting('subtitle_provider')
        manifest_url = ADDON.getSetting('submaker_url').strip()
        has_os = True
        if (sub_provider in ('0', '2') and manifest_url) or (sub_provider in ('1', '2') and has_os):
            try:
                subtitle_imdb_id = get_imdb_id(tmdb_id, m_type)
                stream_size = selected_stream.get('size_bytes')
                if stream_size is None and isinstance(selected_stream.get('size'), (int, float)):
                    stream_size = int(float(selected_stream['size']) * (1024 ** 3))
                hash_match = re.search(r'btih:([^&]+)', str(selected_stream.get('magnet') or ''), re.I)
                selected_season = int(selected_stream.get('_season', season))
                selected_episode = int(selected_stream.get('_episode', episode))
                rel_name = selected_stream.get('name') or selected_stream.get('label') or m_title
                subtitle_paths = []
                _sub_tasks = []
                if sub_provider in ('1', '2') and has_os:
                    _sub_tasks.append(('os', lambda: get_opensubtitles_com(m_type, subtitle_imdb_id, selected_season, selected_episode, rel_name)))
                if sub_provider in ('0', '2') and manifest_url:
                    _sub_tasks.append(('sm', lambda: get_submaker_subtitles(manifest_url, m_type, subtitle_imdb_id, selected_season, selected_episode, rel_name, stream_size, hash_match.group(1) if hash_match else '')))
                if _sub_tasks:
                    if m_type != 'movie' and len(_sub_tasks) > 1:
                        from concurrent.futures import ThreadPoolExecutor, as_completed, TimeoutError as _FutureTimeout
                        _ex = ThreadPoolExecutor(max_workers=2)
                        _futs = [_ex.submit(fn) for _, fn in _sub_tasks]
                        try:
                            for _f in as_completed(_futs, timeout=3.5):
                                try:
                                    _res = _f.result(timeout=0.1)
                                    if _res:
                                        subtitle_paths.extend(_res)
                                except Exception:
                                    pass
                        except _FutureTimeout:
                            pass
                        finally:
                            for _f in _futs:
                                _f.cancel()
                            _ex.shutdown(wait=False)
                    else:
                        for _, fn in _sub_tasks:
                            subtitle_paths.extend(fn())
                    subtitle_paths = list(dict.fromkeys([x for x in subtitle_paths if x]))
                    _raw_sub_count = len(subtitle_paths)
                    try:
                        subtitle_paths = (globals().get('_ryu_filter_sub_paths') or _ryu_filter_sub_paths)(subtitle_paths, fallback_eng=True)
                    except Exception as _f_exc:
                        xbmc.log(f'[RyuStream] _ryu_filter_sub_paths failed in play block: {_f_exc}', xbmc.LOGWARNING)
                    _sub_label = 'OpenSubtitles' if sub_provider == '1' else ('SubMaker' if sub_provider == '0' else 'OpenSubtitles+SubMaker')
                    if subtitle_paths:
                        play_li.setSubtitles(subtitle_paths)
                        sub_names = ', '.join([os.path.basename(p) for p in subtitle_paths[:2]])
                        xbmcgui.Dialog().notification('RyuStream', f'{_sub_label} subtitle ({_ryu_normalize_lang(_ryu_submaker_lang_code()).upper()}) load', xbmcgui.NOTIFICATION_INFO, 3500)
                        xbmc.log(f'[RyuStream] attached {len(subtitle_paths)}/{_raw_sub_count} {_sub_label} subtitle(s): {sub_names}', xbmc.LOGINFO)
                    else:
                        xbmc.log(f'[RyuStream] no matching {_sub_label} subtitle(s) to attach (raw={_raw_sub_count}, lang={_ryu_normalize_lang(_ryu_submaker_lang_code()).upper()})', xbmc.LOGINFO)
            except Exception as exc:
                xbmc.log(f'[RyuStream] Could not attach subtitles: {exc}', xbmc.LOGWARNING)
        try:
            _logo_url = fetch_tmdb_clearlogo(m_type, tmdb_id)
            _poster_url = ''
            try:
                _tkey = get_tmdb_key()
                if _tkey and tmdb_id and m_type in ('movie', 'tv'):
                    _ck = f'tmdb_poster_v1_{m_type}_{tmdb_id}'
                    _cp = get_cache(_ck)
                    if isinstance(_cp, str):
                        _poster_url = _cp
                    else:
                        _resp = requests.get('https://api.themoviedb.org/3/' + f'{m_type}/{tmdb_id}', params={'api_key': _tkey}, timeout=6)
                        if _resp.ok:
                            _pp = (_resp.json() or {}).get('poster_path') or ''
                            if _pp:
                                _poster_url = 'https://image.tmdb.org/t/p/w500' + _pp
                        set_cache(_ck, _poster_url, ttl=86400)
            except Exception:
                pass
            _art = {}
            if _logo_url:
                _art['clearlogo'] = _logo_url
                _art['tvshow.clearlogo'] = _logo_url
            if _poster_url:
                _art['poster'] = _poster_url
                _art['tvshow.poster'] = _poster_url
                _art['thumb'] = _poster_url
                _art['icon'] = _poster_url
            if _art:
                play_li.setArt(_art)
            ADDON.setSetting('now_playing_clearlogo', _logo_url or '')
            ADDON.setSetting('now_playing_poster', _poster_url or '')
        except Exception:
            pass
        play_li.setProperty('media_type', m_type)
        play_li.setProperty('tmdb_id', str(tmdb_id or ''))
        _play_imdb_id = ''
        try:
            _raw_imdb = get_imdb_id(tmdb_id, m_type)
            if _raw_imdb:
                _play_imdb_id = str(_raw_imdb).strip()
                if _play_imdb_id.isdigit():
                    _play_imdb_id = 'tt' + _play_imdb_id
        except Exception:
            _play_imdb_id = ''
        if _play_imdb_id:
            try:
                _vtag = play_li.getVideoInfoTag()
                if _vtag:
                    _vtag.setUniqueIDs({'imdb': _play_imdb_id, 'tmdb': str(tmdb_id or '')}, 'imdb')
            except Exception:
                pass
            play_li.setProperty('imdb_id', _play_imdb_id)
            play_li.setProperty('imdbnumber', _play_imdb_id)
            try:
                xbmcgui.Window(10000).setProperty('ryustream.playing.imdb_id', _play_imdb_id)
            except Exception:
                pass
        ADDON.setSetting('watched_track_tmdb_id', str(tmdb_id or ''))
        ADDON.setSetting('watched_track_media_type', m_type)
        ADDON.setSetting('watched_track_path', stream_url)
        if m_type == 'tv':
            play_li.setProperty('season', str(season))
            play_li.setProperty('episode', str(episode))
        video_playlist = xbmc.PlayList(xbmc.PLAYLIST_VIDEO)
        if queue_after_current:
            video_playlist.add(stream_url, play_li)
        else:
            video_playlist.clear()
            video_playlist.add(stream_url, play_li)
            if m_type == 'tv' and ADDON.getSetting('scrape_next_episode_prompt') != 'false':
                ADDON.setSetting('next_episode_track_tmdb_id', str(tmdb_id or ''))
                ADDON.setSetting('next_episode_track_season', str(season))
                ADDON.setSetting('next_episode_track_episode', str(episode))
                ADDON.setSetting('next_episode_track_title', str(m_title or ''))
                ADDON.setSetting('next_episode_track_path', str(stream_url or ''))
                ADDON.setSetting('next_episode_prompted_path', '')
                ADDON.setSetting('next_episode_prompted_ep', '')
            try:

                _tid_watch = str(tmdb_id or '').strip()
                if _tid_watch:
                    def _riyu_watch_worker(tid_val, _s_watch=0, _e_watch=0):
                        try:
                            _mon = xbmc.Monitor()
                            _pl = xbmc.Player()
                            _seen = False
                            _dur = 0.0
                            _pos = 0.0
                            for _ in range(15):
                                if xbmc.Monitor().abortRequested(): return
                                if _pl.isPlayingVideo():
                                    _seen = True
                                    break
                                xbmc.Monitor().waitForAbort(1.0)
                            if not _seen: return
                            while not xbmc.Monitor().abortRequested():
                                if not _pl.isPlayingVideo(): break
                                try:
                                    _p, _d = _riyu_safe_player_times(_pl)
                                    if _d > 0: _dur = _d
                                    if _p > 0: _pos = _p
                                except Exception:
                                    pass
                                xbmc.Monitor().waitForAbort(2.0)
                            if _dur <= 0 or (_pos / _dur) >= 0.80:
                                if str(tid_val or "").strip():
                                    _sq = __import__("sqlite3"); _os = __import__("os"); _tm = __import__("time")
                                    _dbp = _os.path.join(xbmcvfs.translatePath('special://userdata/addon_data/plugin.video.ryustream'), 'ryustream_cache.db')
                                    _conn = _sq.connect(_dbp, timeout=15)
                                    try:
                                        _now_ts = int(_tm.time())
                                        _tid_s = str(tid_val).strip()
                                        _s_num = int(_s_watch or 0)
                                        _e_num = int(_e_watch or 0)
                                        _mt_watch = 'tv' if (_s_num > 0 or _e_num > 0) else 'movie'
                                        if _mt_watch == 'movie' or (_mt_watch != 'tv' and _s_num <= 0 and _e_num <= 0):
                                            _conn.execute('REPLACE INTO watched_history (media_type, tmdb_id, watched_at) VALUES (?, ?, ?)', ('movie', _tid_s, _now_ts))
                                            _conn.execute('CREATE TABLE IF NOT EXISTS watched_movies (tmdb_id TEXT PRIMARY KEY, watched_at INTEGER NOT NULL)')
                                            _conn.execute('REPLACE INTO watched_movies (tmdb_id, watched_at) VALUES (?, ?)', (_tid_s, _now_ts))
                                        else:
                                            _conn.execute('REPLACE INTO watched_history (media_type, tmdb_id, watched_at) VALUES (?, ?, ?)', ('tv', _tid_s, _now_ts))
                                            _conn.execute('CREATE TABLE IF NOT EXISTS watched_episodes (tmdb_id TEXT NOT NULL, season_no INTEGER NOT NULL, episode_no INTEGER NOT NULL, watched_at INTEGER NOT NULL, PRIMARY KEY (tmdb_id, season_no, episode_no))')
                                            _conn.execute('REPLACE INTO watched_episodes (tmdb_id, season_no, episode_no, watched_at) VALUES (?, ?, ?, ?)', (_tid_s, _s_num, _e_num, _now_ts))
                                        _conn.commit()
                                        try:
                                            if '_riyu_scrobble_worker' in globals():
                                                _tid_w5737 = str(_tid_s).strip()
                                                if _tid_w5737:
                                                    _mt_w5737 = 'tv' if str('tv').lower() in ('tv', 'episode', 'show') else 'movie'
                                                    _ts_w5737 = int(_now_ts or 0)
                                                    __import__('threading').Thread(target=_riyu_scrobble_worker, args=(_mt_w5737, _tid_w5737, 0, 0, _ts_w5737), daemon=True).start()
                                        except Exception as _e_w5737:
                                            try:
                                                xbmc.log('[RyuStream] scrobble_spawn_err_w5737: %s' % _e_w5737, xbmc.LOGWARNING)
                                            except Exception:
                                                pass
                                        # try:  # empty try block disabled
# [disabled dup movie spawn]                                             if '_riyu_scrobble_worker' in globals():
# [disabled dup movie spawn]                                                 _tid_w5733 = str(_tid_s).strip()
# [disabled dup movie spawn]                                                 if _tid_w5733:
# [disabled dup movie spawn]                                                     _mt_w5733 = 'tv' if str('movie').lower() in ('tv', 'episode', 'show') else 'movie'
# [disabled dup movie spawn]                                                     _ts_w5733 = int(_now_ts or 0)
# [disabled dup movie spawn]                                                     __import__('threading').Thread(target=_riyu_scrobble_worker, args=(_mt_w5733, _tid_w5733, 0, 0, _ts_w5733), daemon=True).start()
# [disabled dup movie spawn]                                         except Exception as _e_w5733:
# [disabled dup movie spawn]                                             try:
# [disabled dup movie spawn]                                                 xbmc.log('[RyuStream] scrobble_spawn_err_w5733: %s' % _e_w5733, xbmc.LOGWARNING)
# [disabled dup movie spawn]                                             except Exception:
# [disabled dup movie spawn]                                                 pass
                                    finally:
                                        _conn.close()
                        except Exception:
                            pass
                    try:
                        _s_watch = int(season or 0)
                        _e_watch = int(episode or 0)
                    except Exception:
                        _s_watch, _e_watch = 0, 0
                    threading.Thread(target=_riyu_watch_worker, args=(_tid_watch, _s_watch, _e_watch), daemon=True).start()
            except Exception:
                pass
            pass  # unblocked Player().play; watched_history handled by _riyu_watch_worker
            try:
                _mon_mt = str(locals().get('m_type') or 'tv')
                _mon_tid = locals().get('tmdb_id') or locals().get('_tid_watch') or ''
                _mon_s = int(locals().get('_ask_s') or locals().get('_s_watch') or 0)
                _mon_e = int(locals().get('_ask_e') or locals().get('_e_watch') or 0)
                if _mon_tid:
                    threading.Thread(target=_riyu_monitor_playback_progress, args=(_mon_mt, _mon_tid, _mon_s, _mon_e), daemon=True).start()
            except Exception:
                pass
            if str(locals().get('m_type') or '') != 'tv':
                ADDON.setSetting('next_episode_track_tmdb_id', '')
                ADDON.setSetting('next_episode_track_path', '')
        # Keep the selected episode in Kodi's video playlist so a scraped next
        # episode can be queued and start automatically when this one ends.
        if not queue_after_current:
            self.close()
        xbmc.sleep(150)
        if not queue_after_current:
            xbmc.log(f'[RyuStream] TV_PLAY q={queue_after_current} size={video_playlist.size()} url_ok={bool(stream_url)}', xbmc.LOGINFO)
            xbmc.Player().play(video_playlist)
            if resume_start_sec > 0:
                for _ in range(45):
                    xbmc.sleep(300)
                    if xbmc.Player().isPlayingVideo():
                        try:
                            if _riyu_safe_player_times()[0] >= 0.4:
                                xbmc.Player().seekTime(float(resume_start_sec))
                                break
                        except Exception:
                            pass
            if manifest_url:
                for _ in range(25):
                    xbmc.sleep(300)
                    if xbmc.Player().isPlayingVideo():
                        try:
                            xbmc.Player().showSubtitles(True)
                            subs = xbmc.Player().getAvailableSubtitleStreams() or []
                            if subs:
                                xbmc.Player().setSubtitleStream(len(subs) - 1)
                        except Exception:
                            pass
                        break
        elif m_type == 'tv':
            ADDON.setSetting('next_episode_track_tmdb_id', str(tmdb_id or ''))
            ADDON.setSetting('next_episode_track_path', str(stream_url or ''))
            ADDON.setSetting('next_episode_prompted_path', '')
            ADDON.setSetting('next_episode_prompted_ep', '')
            try:

                _tid_watch = str(tmdb_id or '').strip()
                if _tid_watch:
                    def _riyu_watch_worker(tid_val, _s_watch=0, _e_watch=0):
                        try:
                            _mon = xbmc.Monitor()
                            _pl = xbmc.Player()
                            _seen = False
                            _dur = 0.0
                            _pos = 0.0
                            for _ in range(15):
                                if _mon.abortRequested(): return
                                if _pl.isPlayingVideo():
                                    _seen = True
                                    break
                                _mon.waitForAbort(1.0)
                            if not _seen: return
                            while not _mon.abortRequested():
                                if not _pl.isPlayingVideo(): break
                                try:
                                    _p, _d = _riyu_safe_player_times(_pl)
                                    if _d > 0: _dur = _d
                                    if _p > 0: _pos = _p
                                except Exception:
                                    pass
                                _mon.waitForAbort(2.0)
                            if _dur <= 0 or (_pos / _dur) >= 0.80:
                                if str(tid_val or "").strip():
                                    _sq = __import__("sqlite3"); _os = __import__("os"); _tm = __import__("time")
                                    _dbp = _os.path.join(xbmcvfs.translatePath('special://userdata/addon_data/plugin.video.ryustream'), 'ryustream_cache.db')
                                    _conn = _sq.connect(_dbp)
                                    try:
                                        _conn.execute('REPLACE INTO watched_history (media_type, tmdb_id, watched_at) VALUES (?, ?, ?)', ('tv', str(tid_val).strip(), int(_tm.time())))
                                        _conn.commit()
                                        try:
                                            if '_riyu_scrobble_worker' in globals():
                                                _tid_w5827 = str(tid_val).strip()
                                                if _tid_w5827:
                                                    _mt_w5827 = 'tv' if str('tv').lower() in ('tv', 'episode', 'show') else 'movie'
                                                    _ts_w5827 = int(int(time.time()) or 0)
                                                    __import__('threading').Thread(target=_riyu_scrobble_worker, args=(_mt_w5827, _tid_w5827, 0, 0, _ts_w5827), daemon=True).start()
                                        except Exception as _e_w5827:
                                            try:
                                                xbmc.log('[RyuStream] scrobble_spawn_err_w5827: %s' % _e_w5827, xbmc.LOGWARNING)
                                            except Exception:
                                                pass
                                    finally:
                                        _conn.close()
                        except Exception:
                            pass
                    threading.Thread(target=_riyu_watch_worker, args=(_tid_watch,), daemon=True).start()
            except Exception:
                pass
            ADDON.setSetting('next_episode_track_season', str(season))
            ADDON.setSetting('next_episode_track_episode', str(episode))
            ADDON.setSetting('next_episode_track_title', m_title)
            ADDON.setSetting('next_episode_track_path', stream_url)
            ADDON.setSetting('next_episode_prompted_path', '')
            ADDON.setSetting('next_episode_prompted_ep', '')
            try:
                _mon = xbmc.Monitor()
                _pl = xbmc.Player()
                _seen_play = False
                _dur = 0.0
                _pos = 0.0
                while not _mon.abortRequested():
                    if _pl.isPlayingVideo():
                        _seen_play = True
                        try:
                            _p, _d = _riyu_safe_player_times(_pl)
                            if _d > 0:
                                _dur = _d
                            if _p > 0:
                                _pos = _p
                        except Exception:
                            pass
                    elif _seen_play:
                        break
                    _mon.waitForAbort(1.0)
                if _seen_play and (_dur <= 0 or (_pos / _dur) >= 0.80):
                    _tid_tv = str(locals().get("tmdb_id") or locals().get("tid") or globals().get("tmdb_id") or globals().get("tid") or "").strip()
                    if _tid_tv:
                        _sq = __import__("sqlite3"); _os = __import__("os"); _tm = __import__("time")
                        _dbp = _os.path.join(xbmcvfs.translatePath('special://userdata/addon_data/plugin.video.ryustream'), 'ryustream_cache.db')
                        _now_ts = int(_tm.time())
                        _s_tv = int(locals().get('season') or globals().get('season') or 0)
                        _e_tv = int(locals().get('episode') or globals().get('episode') or 0)
                        _conn = _sq.connect(_dbp, timeout=15)
                        try:
                            _conn.execute('REPLACE INTO watched_history (media_type, tmdb_id, watched_at) VALUES (?, ?, ?)', ('tv', _tid_tv, _now_ts))
                            _conn.commit()
                        finally:
                            _conn.close()
                        try:
                            __import__('threading').Thread(target=_riyu_scrobble_worker, args=('tv', _tid_tv, _s_tv, _e_tv, _now_ts), daemon=True).start()
                        except Exception:
                                xbmc.log(f'[RyuStream] scrobble_spawn_err: {__import__("traceback").format_exc()}', xbmc.LOGWARNING)
            except Exception:
                pass
    def select_quality_filter(self):
        options = (
            'All (4K / 1080p / 720p)',
            '1080p & 720p Only (No 4K - Low RAM TV)',
            '1080p Full HD Only',
            '4K UHD / HDR Only',
            '720p HD Only (Fastest)'
        )
        idx = xbmcgui.Dialog().select('Select Preferred Video Quality', list(options))
        if idx >= 0:
            self.quality_mode = options[idx]
            ADDON.setSetting('quality_filter', self.quality_mode)
            self.update_quality_button()
            xbmcgui.Dialog().notification('Quality Filter', self.quality_mode, xbmcgui.NOTIFICATION_INFO, 3000)
    def open_search_dialog(self, mode=None):
        self.set_cloud_mode(False)
        modes = ['Search Movies', 'Search TV Shows', 'Search Anime']
        mode_idx = {'movie': 0, 'tv': 1, 'anime': 2}.get(mode, -1)
        if mode_idx < 0:
            mode_idx = xbmcgui.Dialog().select('Search', modes)
            if mode_idx < 0:
                return
        mode = ('movie', 'tv', 'anime')[mode_idx]
        kb = xbmc.Keyboard('', modes[mode_idx])
        kb.doModal()
        if not kb.isConfirmed():
            return
        query = kb.getText().strip()
        if not query:
            return
        endpoint = 'search/movie' if mode == 'movie' else ('search/tv' if mode == 'tv' else 'search/multi')
        params = {'query': query}
        if mode == 'anime':
            params['_anime_only'] = True
        self.populate_row(5001, 103, endpoint, f'{modes[mode_idx]}: {query}', params)
        self.focus_panel_or_home(5001)
    def open_discover_menu(self):
        self.set_cloud_mode(False)
        try:
            # เธซเธ|เน|เธฒเน|เธกเธ|เธนเธซเธฅเธฑเธ|เน|เธฃเธตเธขเธ|เธฅเธ|เธกเธฒเน|เธซเธกเธทเธญเธ| Homelander / Fen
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
            s_idx = xbmcgui.Dialog().select(f'Discover | {cat_name}', sub_menu)
            if s_idx < 0:
                return
            sub_name = sub_menu[s_idx]
            is_movie = (m_idx == 0)
            is_anime = (m_idx == 2)
            m_type = 'movie' if is_movie else 'tv'
            # 1. Trending Today
            if s_idx == 0:
                if is_anime:
                    self.populate_row(5001, 103, 'discover/tv', 'Anime | Trending Today', {'with_genres': '16', 'with_original_language': 'ja', 'sort_by': 'popularity.desc'})
                else:
                    self.populate_row(5001, 103, f'trending/{m_type}/day', f'{cat_name} | Trending Today')
                self.focus_panel_or_home(5001)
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
                self.populate_row(5001, 103, f'discover/{m_type}', f'{cat_name} | {lbl}', params)
                self.focus_panel_or_home(5001)
                return
            # 3. Genres (เน|เธฃเธตเธขเธ|เธฃเธฒเธขเธ|เธฒเธฃเน|เธ|เธงเธซเธ|เธฑเธ|เธฅเธ|เธกเธฒเน|เธซเน|เน|เธฅเธทเธญเธ|)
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
                g_idx = xbmcgui.Dialog().select(f'{cat_name} | Genres', [g[0] for g in genres])
                if g_idx < 0:
                    return
                g_label, g_id = genres[g_idx]
                params = {'with_genres': g_id, 'sort_by': 'popularity.desc', 'vote_count.gte': 30}
                if is_anime:
                    params['with_genres'] = f'16,{g_id}' if g_id != '16' else '16'
                    params['with_original_language'] = 'ja'
                self.populate_row(5001, 103, f'discover/{m_type}', f'{cat_name} | {g_label}', params)
                self.focus_panel_or_home(5001)
                return
            # 4. Years (เน|เธฃเธตเธขเธ|เธฃเธฒเธขเธ|เธฒเธฃเธ|เธตเธฅเธ|เธกเธฒเน|เธซเน|เน|เธฅเธทเธญเธ|)
            if s_idx == 5:
                years = ['2026', '2025', '2024', '2023', '2022', '2021', '2020', '2019', '2018', '2015']
                y_idx = xbmcgui.Dialog().select(f'{cat_name} | Years', years)
                if y_idx < 0:
                    return
                yr = years[y_idx]
                yr_key = 'primary_release_year' if is_movie else 'first_air_date_year'
                params = {yr_key: yr, 'sort_by': 'popularity.desc', 'vote_count.gte': 20}
                if is_anime:
                    params['with_genres'] = '16'
                    params['with_original_language'] = 'ja'
                self.populate_row(5001, 103, f'discover/{m_type}', f'{cat_name} | Year {yr}', params)
                self.focus_panel_or_home(5001)
                return
        except Exception as e:
            xbmcgui.Dialog().notification('Discover Error', str(e)[:60], xbmcgui.NOTIFICATION_ERROR, 4000)
    def open_cloud_lists_menu(self):
        self.set_cloud_mode(False)
        if not hasattr(self, '_lists_cache'):
            self._lists_cache = dict()
        trakt_tok = ADDON.getSetting('trakt_token').strip()
        simkl_tok = ADDON.getSetting('simkl_token').strip()
        mdb_token = ADDON.getSetting('mdblist_token').strip()
        wetrakr_tok = ADDON.getSetting('wetrakr_token').strip()
        # Follow the attached menu tree: choose an authorized service first,
        # then its own list/status categories. Keep this list lightweight and
        # avoid exposing disconnected accounts.
        service_order = (
            ('mdblist', 'MDBList'), ('trakt', 'Trakt'),
            ('simkl', 'Simkl'), ('wetrakr', 'WeTrakr')
        )
        services = [(key, name) for key, name in service_order if is_list_service_authorized(key)]
        if not services:
            xbmcgui.Dialog().notification('My Lists', 'Authorize an account in Tools > Settings > Accounts first.', xbmcgui.NOTIFICATION_WARNING, 4000)
            return
        service_idx = xbmcgui.Dialog().select('My Lists', [f'[{name}]' for _, name in services] + ['[Refresh & Clear Cache]'])
        if service_idx < 0:
            return
        if service_idx == len(services):
            self._lists_cache.clear()
            clear_watched_cache()
            xbmcgui.Dialog().notification('My Lists', 'Cache cleared!', xbmcgui.NOTIFICATION_INFO, 2000)
            return
        prov, service_name = services[service_idx]
        if prov == 'mdblist':
            categories = [('My Watchlist (Movies)', 'watchlist_movie'),
                          ('My Watchlist (TV Shows)', 'watchlist_tv'),
                          ('My Library (Movies)', 'library_movie'),
                          ('My Library (TV Shows)', 'library_tv'),
                          ('My Lists', 'lists/user'), ('Liked Lists', 'lists/liked'),
                          ('Top / Popular Lists', 'lists/top'), ('Search MDBList', 'lists/search')]
            cat_idx = xbmcgui.Dialog().select('MDBList', [name for name, _ in categories])
            if cat_idx < 0:
                return
            mode = categories[cat_idx][1]
        elif prov == 'trakt':
            categories = [
                ('My Lists: Watchlist (Movies)', 'w_movie'), ('My Lists: Watchlist (TV Shows)', 'w_tv'),
                ('My Lists: Collection (Movies)', 'c_movie'), ('My Lists: Collection (TV Shows)', 'c_tv'),
                ('My Lists: Custom Lists', 'custom'), ('Liked Lists', 'liked'),
                ('Trending Lists', 'trending'), ('Popular Lists', 'popular'),
                ('Recommendations (Movies)', 'rec_movie'), ('Recommendations (TV Shows)', 'rec_tv'),
                ('History / Progress: Next Episodes', 'next_episodes'),
                ('History / Progress: In Progress Episodes', 'inprogress_episodes'),
                ('History / Progress: Watched Movies', 'watched_movie'),
                ('History / Progress: Watched TV Shows', 'watched_tv')]
            cat_idx = xbmcgui.Dialog().select('Trakt', [name for name, _ in categories])
            if cat_idx < 0:
                return
            mode = categories[cat_idx][1]
        elif prov == 'simkl':
            media = [('Movies', 'movies'), ('TV Shows', 'shows'), ('Anime', 'anime')]
            media_idx = xbmcgui.Dialog().select('Simkl', [name for name, _ in media])
            if media_idx < 0:
                return
            media_name, media_key = media[media_idx]
            statuses = [('Plan to Watch', 'plantowatch'), ('Watching', 'watching'),
                        ('On Hold', 'hold'), ('Completed', 'completed'), ('Dropped', 'dropped')]
            status_idx = xbmcgui.Dialog().select(f'Simkl: {media_name}', [name for name, _ in statuses])
            if status_idx < 0:
                return
            mode = f'{media_key}:{statuses[status_idx][1]}'
        else:
            media = [('Movies', 'movies'), ('TV Shows', 'shows'), ('Anime', 'anime')]
            media_idx = xbmcgui.Dialog().select('WeTrakr', [name for name, _ in media])
            if media_idx < 0:
                return
            media_name, media_key = media[media_idx]
            statuses = [('Watchlist', 'planning'), ('Watching', 'watching'), ('On Hold', 'waiting'),
                        ('In Progress', 'playing'), ('Watched', 'watched'), ('Dropped', 'dropped'),
                        ('Favorites', 'favorites'), ('Custom Lists', 'custom')]
            status_idx = xbmcgui.Dialog().select(f'WeTrakr: {media_name}', [name for name, _ in statuses])
            if status_idx < 0:
                return
            mode = f'{media_key}:{statuses[status_idx][1]}'
        header_lbl = f'{service_name}: {mode}'
        cache_key = f"{prov}_{mode}"
        if cache_key in self._lists_cache and mode not in ('custom', 'lists/user', 'lists/liked', 'lists/top', 'lists/search'):
            items, lbl = self._lists_cache[cache_key]
            self.getControl(103).setLabel(lbl)
            p = self.getControl(5001)
            p.reset()
            p.addItems(items)
            self.focus_panel_or_home(5001)
            return
        s = chr(47)
        raw_entries = list()
        raw_episode_entries = list()
        pDlg = xbmcgui.DialogProgress()
        pDlg.create('RyuStream Cloud Lists', f'Loading {header_lbl}...')
        pDlg.update(35)
        try:
            if prov == 'trakt':
                t_base = "https:" + s + s + "api." + "trakt.tv"
                cid = get_trakt_client_id()
                hdr = {'Content-Type': 'application/json', 'trakt-api-version': '2', 'trakt-api-key': cid, 'Authorization': f'Bearer {trakt_tok}'}
                if mode == 'w_movie':
                    for x in SESSION.get(f"{t_base}/sync/watchlist/movies", headers=hdr, timeout=8).json():
                        m = x.get('movie', dict())
                        if m.get('ids', {}).get('tmdb'):
                            raw_entries.append((m['ids']['tmdb'], 'movie', m.get('title', '')))
                elif mode == 'w_tv':
                    for x in SESSION.get(f"{t_base}/sync/watchlist/shows", headers=hdr, timeout=8).json():
                        sh = x.get('show', dict())
                        if sh.get('ids', {}).get('tmdb'):
                            raw_entries.append((sh['ids']['tmdb'], 'tv', sh.get('title', '')))
                elif mode in ('c_movie', 'c_tv'):
                    media_path = 'movies' if mode == 'c_movie' else 'shows'
                    for x in SESSION.get(f"{t_base}/sync/collection/{media_path}", headers=hdr, timeout=8).json():
                        obj = x.get('movie') or x.get('show') or {}
                        if obj.get('ids', {}).get('tmdb'):
                            raw_entries.append((obj['ids']['tmdb'], 'movie' if media_path == 'movies' else 'tv', obj.get('title', '')))
                elif mode in ('next_episodes', 'inprogress_episodes'):
                    if mode == 'inprogress_episodes':
                        response = SESSION.get(f'{t_base}/sync/playback/episodes', headers=hdr, timeout=5)
                        response.raise_for_status()
                        playback_rows = response.json() or []
                        for row in playback_rows if isinstance(playback_rows, list) else []:
                            episode_obj, show_obj = row.get('episode') or {}, row.get('show') or {}
                            show_id = (show_obj.get('ids') or {}).get('tmdb')
                            episode_id = (episode_obj.get('ids') or {}).get('tmdb')
                            if show_id and episode_obj.get('season') is not None and episode_obj.get('number') is not None:
                                raw_episode_entries.append({
                                    'show_id': str(show_id), 'episode_id': str(episode_id or ''),
                                    'season': int(episode_obj.get('season') or 0),
                                    'episode': int(episode_obj.get('number') or 0),
                                    'episode_title': episode_obj.get('title') or '',
                                    'show_title': show_obj.get('title') or '',
                                    'trakt_show_id': str((show_obj.get('ids') or {}).get('trakt') or ''),
                                    'progress': row.get('progress')
                                })
                    else:
                        # Trakt paginates watched shows and only returns season detail
                        # when extended=progress is requested.
                        page = 1
                        while page <= 10:
                            response = SESSION.get(
                                f'{t_base}/sync/watched/shows', headers=hdr,
                                params={'page': page, 'limit': 100, 'extended': 'progress'}, timeout=12
                            )
                            response.raise_for_status()
                            watched_rows = response.json() or []
                            if not isinstance(watched_rows, list) or not watched_rows:
                                break
                            for row in watched_rows:
                                show_obj = row.get('show') or {}
                                show_id = (show_obj.get('ids') or {}).get('tmdb')
                                progress = row.get('progress') or show_obj.get('progress') or row
                                next_ep = progress.get('next_episode') or show_obj.get('next_episode')
                                season_no = int((next_ep or {}).get('season') or 0)
                                episode_no = int((next_ep or {}).get('number') or 0)
                                if not season_no or not episode_no:
                                    seasons = progress.get('seasons') or row.get('seasons') or []
                                    for season_row in sorted(seasons, key=lambda value: int(value.get('number') or 0)):
                                        season_no = int(season_row.get('number') or 0)
                                        aired = int(season_row.get('aired') or 0)
                                        completed = int(season_row.get('completed') or 0)
                                        if season_no <= 0 or aired <= completed:
                                            continue
                                        episode_rows = sorted(season_row.get('episodes') or [], key=lambda value: int(value.get('number') or 0))
                                        first_unwatched = next((ep for ep in episode_rows if int(ep.get('plays') or 0) <= 0), None)
                                        episode_no = int((first_unwatched or {}).get('number') or (completed + 1))
                                        if episode_no <= 0 or episode_no > aired:
                                            episode_no = 0
                                        if episode_no:
                                            break
                                    if not episode_no:
                                        continue
                                if show_id:
                                    raw_episode_entries.append({
                                        'show_id': str(show_id), 'episode_id': str(((next_ep or {}).get('ids') or {}).get('tmdb') or ''),
                                        'season': season_no, 'episode': episode_no,
                                        'episode_title': (next_ep or {}).get('title') or '',
                                        'show_title': show_obj.get('title') or '',
                                        'trakt_show_id': str((show_obj.get('ids') or {}).get('trakt') or '')
                                    })
                            page_count = response.headers.get('X-Pagination-Page-Count')
                            if len(watched_rows) < 100 or (page_count and page >= int(page_count)):
                                break
                            page += 1
                    header_lbl = f"Trakt: {'Next Episodes' if mode == 'next_episodes' else 'In Progress Episodes'}"
                elif mode in ('rec_movie', 'rec_tv', 'watched_movie', 'watched_tv'):
                    media_path = 'movies' if mode.endswith('movie') else 'shows'
                    endpoint = ('recommendations/' if mode.startswith('rec_') else 'sync/watched/') + media_path
                    for x in SESSION.get(f"{t_base}/{endpoint}", headers=hdr, timeout=8).json():
                        obj = x.get('movie') or x.get('show') or x
                        if obj.get('ids', {}).get('tmdb'):
                            raw_entries.append((obj['ids']['tmdb'], 'movie' if media_path == 'movies' else 'tv', obj.get('title', '')))
                elif mode in ('liked', 'trending', 'popular'):
                    list_path = {'liked': 'users/likes/lists', 'trending': 'lists/trending', 'popular': 'lists/popular'}[mode]
                    response = SESSION.get(f"{t_base}/{list_path}", headers=hdr, params={'limit': 50}, timeout=8)
                    response.raise_for_status()
                    lists = response.json() or []
                    if mode == 'liked':
                        lists = [row.get('list', row) for row in lists]
                    pDlg.close()
                    if not lists:
                        xbmcgui.Dialog().notification('Trakt', 'No lists found', xbmcgui.NOTIFICATION_INFO, 3000)
                        return
                    li_idx = xbmcgui.Dialog().select(f'Trakt {mode.title()} Lists', [row.get('name', 'List') for row in lists])
                    if li_idx < 0:
                        return
                    row = lists[li_idx]
                    slug = (row.get('ids') or {}).get('slug')
                    user_slug = ((row.get('user') or {}).get('ids') or {}).get('slug')
                    if not slug or not user_slug:
                        return
                    header_lbl = f"Trakt: {row.get('name', mode.title())}"
                    pDlg.create('RyuStream Cloud Lists', f'Loading {header_lbl}...')
                    for x in SESSION.get(f"{t_base}/users/{user_slug}/lists/{slug}/items", headers=hdr, timeout=8).json():
                        obj = x.get('movie') or x.get('show') or {}
                        if obj.get('ids', {}).get('tmdb'):
                            raw_entries.append((obj['ids']['tmdb'], 'movie' if x.get('movie') else 'tv', obj.get('title', '')))
                elif mode == 'custom':
                    pDlg.close()
                    ulists = SESSION.get(f"{t_base}/users/me/lists", headers=hdr, timeout=8).json()
                    if not isinstance(ulists, list) or not ulists:
                        xbmcgui.Dialog().notification('Trakt', 'No custom lists found', xbmcgui.NOTIFICATION_INFO, 3000)
                        return
                    li_idx = xbmcgui.Dialog().select('Select Trakt List', [u.get('name', 'List') for u in ulists])
                    if li_idx < 0:
                        return
                    slug = ulists[li_idx].get('ids', {}).get('slug')
                    header_lbl = f"Trakt: {ulists[li_idx].get('name')}"
                    pDlg.create('RyuStream Cloud Lists', f'Loading {header_lbl}...')
                    for x in SESSION.get(f"{t_base}/users/me/lists/{slug}/items", headers=hdr, timeout=8).json():
                        if 'movie' in x and x['movie'].get('ids', {}).get('tmdb'):
                            raw_entries.append((x['movie']['ids']['tmdb'], 'movie', x['movie'].get('title', '')))
                        elif 'show' in x and x['show'].get('ids', {}).get('tmdb'):
                            raw_entries.append((x['show']['ids']['tmdb'], 'tv', x['show'].get('title', '')))
            elif prov == 'simkl':
                s_base = "https:" + s + s + "api." + "simkl.com"
                scid = ADDON.getSetting('simkl_client_id').strip() or SIMKL_CLIENT_ID
                shdr = {'Authorization': f'Bearer {simkl_tok}', 'simkl-api-key': scid}
                media_key, status = mode.split(':', 1) if ':' in mode else (mode, 'plantowatch')
                api_media_key = 'shows' if media_key == 'anime' else media_key
                ep = f'/sync/all-items/{api_media_key}/{status}'
                kname, mt = media_key, ('movie' if media_key == 'movies' else 'tv')
                data = SESSION.get(f"{s_base}{ep}", headers=shdr, timeout=8).json()
                simkl_rows = (data.get(kname) or data.get('shows') or data.get('anime') or []) if isinstance(data, dict) else []
                for x in simkl_rows:
                    obj = x.get('show') or x.get('anime') or x.get('movie') or dict()
                    if obj.get('ids', {}).get('tmdb'):
                        raw_entries.append((obj['ids']['tmdb'], mt, obj.get('title', '')))
            elif prov == 'wetrakr':
                wt_client = ADDON.getSetting('wetrakr_client_id').strip() or WETRAKR_CLIENT_ID
                wt_headers = {'Authorization': f'Bearer {wetrakr_tok}', 'Content-Type': 'application/json',
                              'User-Agent': 'RyuStream', 'wetrakr-api-key': wt_client, 'wetrakr-api-version': '1'}
                media_key, status = mode.split(':', 1)
                api_media_key = 'shows' if media_key == 'anime' else media_key
                if status == 'custom':
                    response = SESSION.get('https://api.wetrakr.com/sync/lists', headers=wt_headers,
                                           params={'sort': 'name', 'dir': 'asc'}, timeout=10)
                    response.raise_for_status()
                    lists = response.json()
                    if isinstance(lists, dict):
                        lists = lists.get('items') or lists.get('lists') or lists.get('results') or []
                    lists = [row for row in lists if isinstance(row, dict) and row.get('id') is not None]
                    if not lists:
                        xbmcgui.Dialog().notification('WeTrakr', 'No custom lists found', xbmcgui.NOTIFICATION_INFO, 3000)
                        return
                    pDlg.close()
                    list_idx = xbmcgui.Dialog().select('WeTrakr Custom Lists', [str(x.get('name') or f"List {x.get('id')}") for x in lists])
                    if list_idx < 0:
                        return
                    list_id = lists[list_idx].get('id')
                    # WeTrakr's list endpoint accepts `movies` or `all`; show
                    # views must request `all` and filter the returned typed rows.
                    list_target = 'movies' if api_media_key == 'movies' else 'all'
                    list_rows = []
                    for page in range(1, 51):
                        response = SESSION.get(
                            f'https://api.wetrakr.com/lists/{list_id}/items/{list_target}',
                            headers=wt_headers, params={'page': page, 'limit': 100}, timeout=10)
                        response.raise_for_status()
                        page_rows = response.json()
                        if isinstance(page_rows, dict):
                            page_rows = page_rows.get('items') or page_rows.get('results') or page_rows.get(list_target) or []
                        if not isinstance(page_rows, list) or not page_rows:
                            break
                        list_rows.extend(page_rows)
                        page_count = response.headers.get('X-Pagination-Page-Count')
                        if page_count and page >= int(page_count):
                            break
                        if not page_count and len(page_rows) < 100:
                            break
                    response = None
                else:
                    status_path = 'favorites' if status == 'favorites' else f'tracking/{status}'
                    response = SESSION.get(f'https://api.wetrakr.com/sync/{status_path}/{api_media_key}', headers=wt_headers, timeout=5)
                    response.raise_for_status()
                    data = response.json()
                    if isinstance(data, dict):
                        data = data.get('items') or data.get('results') or data.get(api_media_key) or []
                    list_rows = data if isinstance(data, list) else []
                for row in list_rows:
                    if not isinstance(row, dict):
                        continue
                    row_type = str(row.get('type') or '').lower()
                    obj = row.get('movie') or row.get('show') or row
                    if row_type in ('season', 'episode'):
                        continue
                    if row_type in ('movie', 'show') and row_type != ('movie' if media_key == 'movies' else 'show'):
                        continue
                    ids = obj.get('ids') or {}
                    tid = ids.get('tmdb') or obj.get('tmdb_id') or row.get('tmdb_id')
                    if not tid and row_type in ('season', 'episode'):
                        tid = (row.get('show') or {}).get('ids', {}).get('tmdb')
                    if tid:
                        raw_entries.append((tid, 'movie' if media_key == 'movies' else 'tv', obj.get('title') or row.get('title') or ''))
            elif prov == 'mdblist':
                pDlg.close()
                if mode in ('watchlist_movie', 'watchlist_tv'):
                    media_kind = 'movie' if mode == 'watchlist_movie' else 'show'
                    header_lbl = f"MDBList: My Watchlist ({'Movies' if media_kind == 'movie' else 'TV Shows'})"
                    pDlg.create('MDBList', f'Loading {header_lbl}...')
                    raw_entries.extend(_mdblist_get_watchlist_entries(media_kind))
                    pDlg.update(70, 'Loading posters...')
                elif mode in ('library_movie', 'library_tv'):
                    media_kind = 'movie' if mode == 'library_movie' else 'show'
                    header_lbl = f"MDBList: My Library ({'Movies' if media_kind == 'movie' else 'TV Shows'})"
                    pDlg.create('MDBList', f'Loading {header_lbl}...')
                    library_response = mdblist_request('GET', 'sync/collection',
                                                       params={'mediatype': media_kind, 'limit': 1000})
                    library_response.raise_for_status()
                    raw_entries.extend(entry for entry in _mdblist_list_entries(library_response.json(), media_kind)
                                       if entry[1] == media_kind)
                    pDlg.update(70, 'Loading posters...')
                else:
                    category_name = {'lists/user': 'My Lists', 'lists/liked': 'Liked Lists',
                                     'lists/top': 'Top / Popular Lists', 'lists/search': 'Search MDBList'}.get(mode, 'My Lists')
                    endpoint, params = mode, {}
                    if mode == 'lists/search':
                        query = xbmcgui.Dialog().input('Search public MDBList lists')
                        if not query or not query.strip():
                            return
                        params = {'query': query.strip()}
                    pDlg.create('MDBList', f'Loading {category_name}...')
                    ulists_response = mdblist_request('GET', endpoint, params=params)
                    ulists_response.raise_for_status()
                    ulists = _mdblist_list_catalog(ulists_response.json())
                    pDlg.close()
                    if not ulists:
                        xbmcgui.Dialog().notification('MDBList', f'No lists found in {category_name}', xbmcgui.NOTIFICATION_INFO, 3000)
                        return
                    li_idx = xbmcgui.Dialog().select(category_name, [
                        f"{u.get('name') or u.get('title') or 'MDBList'} ({u.get('items') or u.get('item_count') or 0})"
                        for u in ulists
                    ])
                    if li_idx < 0:
                        return
                    lid = ulists[li_idx].get('id')
                    list_name = ulists[li_idx].get('name') or ulists[li_idx].get('title') or str(lid)
                    header_lbl = f"MDBList: {category_name} / {list_name}"
                    pDlg.create('RyuStream Cloud Lists', f'Loading {header_lbl}...')
                    response = mdblist_request('GET', f'lists/{lid}/items', params={'unified': 'true'})
                    response.raise_for_status()
                    ritems = response.json()
                    mdb_entries = _mdblist_list_entries(ritems)
                    available = {entry[1] for entry in mdb_entries}
                    pDlg.close()
                    if not available:
                        xbmcgui.Dialog().notification('MDBList', 'List has no typed movie or TV entries', xbmcgui.NOTIFICATION_INFO, 3500)
                        return
                    kind_choices, kind_values = [], []
                    if 'movie' in available:
                        kind_choices.append('Movies')
                        kind_values.append('movie')
                    if 'tv' in available:
                        kind_choices.append('TV Shows')
                        kind_values.append('tv')
                    if len(kind_choices) > 1:
                        kind_idx = xbmcgui.Dialog().select('Open Custom List', kind_choices)
                        if kind_idx < 0:
                            return
                        chosen_kind = kind_values[kind_idx]
                    else:
                        chosen_kind = kind_values[0]
                    header_lbl = f"MDBList: {list_name} ({'Movies' if chosen_kind == 'movie' else 'TV Shows'})"
                    raw_entries.extend((tid, kind, title) for tid, kind, title in mdb_entries if kind == chosen_kind)
                    pDlg.create('RyuStream Cloud Lists', f'Loading {header_lbl}...')
            pDlg.update(70, 'Loading Posters in Parallel...')
            built_cards = list()
            watched_ids = {}
            for watch_type in {entry[1] for entry in raw_entries if entry[1] in ('movie', 'tv')}:
                watched_ids[watch_type] = get_watched_tmdb_ids(watch_type)
                watched_ids[watch_type].update(get_local_watched_tmdb_ids(watch_type))
            def build_card(entry):
                tid, mt, ftitle = entry
                info = fetch_tmdb_detail(mt, tid)
                if not info:
                    return None
                title = info.get('title') or info.get('name') or ftitle
                year = str((info.get('release_date') or info.get('first_air_date') or '')[:4])
                rating = str(round(float(info.get('vote_average', 0) or 0), 1))
                plot = info.get('overview') or 'No overview available.'
                poster = f"https:{s}{s}image.tmdb.org{s}t{s}p{s}w500{info['poster_path']}" if info.get('poster_path') else ''
                fanart = f"https:{s}{s}image.tmdb.org{s}t{s}p{s}w1280{info['backdrop_path']}" if info.get('backdrop_path') else ''
                li = xbmcgui.ListItem(label=str(title)[:145])
                li.setProperty('tmdb_id', str(tid))
                li.setProperty('media_type', mt)
                li.setProperty('year', year)
                li.setProperty('subtitle', f"TMDb {rating}   |   {year}")
                li.setProperty('plot', plot)
                li.setArt({'poster': poster, 'thumb': poster, 'icon': poster, 'fanart': fanart})
                watched = str(tid) in watched_ids.get(mt, set())
                if watched:
                    _ryu_set_is_watched_ui(li, 'true')
                    try:
                        _lbl = li.getLabel() or str(title)[:145]
                        if '✓' not in _lbl:
                            li.setLabel('✓ ' + _lbl)
                    except Exception:
                        pass
                set_video_info(li, title, int(year) if year.isdigit() else 0, float(rating), plot, watched=watched)
                return li
            def build_episode_card(entry):
                show_id = entry['show_id']
                season_no = entry['season']
                episode_no = entry['episode']
                show_info = fetch_tmdb_detail('tv', show_id) or {}
                season_info = fetch_tmdb_season(show_id, season_no) or {}
                episode_info = next((row for row in season_info.get('episodes', [])
                                     if int(row.get('episode_number') or 0) == episode_no), {})
                show_title = show_info.get('name') or entry.get('show_title') or 'TV Show'
                episode_title = episode_info.get('name') or entry.get('episode_title') or f'Episode {episode_no}'
                label = f'{show_title}  S{season_no:02d}E{episode_no:02d}  |  {episode_title}'
                year = str((show_info.get('first_air_date') or '')[:4])
                rating = float(show_info.get('vote_average') or 0)
                show_poster = show_info.get('poster_path')
                poster = f'https://image.tmdb.org/t/p/w500{show_poster}' if show_poster else ''
                fanart_path = show_info.get('backdrop_path')
                fanart = f'https://image.tmdb.org/t/p/w1280{fanart_path}' if fanart_path else ''
                still_path = episode_info.get('still_path')
                still = f'https://image.tmdb.org/t/p/w500{still_path}' if still_path else poster
                episode_tmdb_id = str(episode_info.get('id') or entry.get('episode_id') or '')
                plot = episode_info.get('overview') or show_info.get('overview') or ''
                li = xbmcgui.ListItem(label=str(label)[:145])
                li.setProperty('tmdb_id', str(show_id))
                li.setProperty('show_tmdb_id', str(show_id))
                li.setProperty('trakt_show_id', str(entry.get('trakt_show_id') or ''))
                li.setProperty('episode_tmdb_id', episode_tmdb_id)
                li.setProperty('media_type', 'episode')
                li.setProperty('season_number', str(season_no))
                li.setProperty('episode_number', str(episode_no))
                li.setProperty('year', year)
                li.setProperty('subtitle', f'S{season_no:02d}E{episode_no:02d}  |  TMDb {rating:.1f}')
                li.setProperty('plot', plot)
                li.setArt({'poster': poster, 'thumb': still, 'icon': poster, 'fanart': fanart})
                set_video_info(li, label, int(year) if year.isdigit() else 0, rating, plot)
                return li
            with ThreadPoolExecutor(max_workers=6) as ex:
                card_builder = build_episode_card if raw_episode_entries else build_card
                entries_to_build = raw_episode_entries[:30] if raw_episode_entries else raw_entries[:30]
                for c in ex.map(card_builder, entries_to_build):
                    if c:
                        built_cards.append(c)
            pDlg.close()
            if built_cards:
                self._lists_cache[cache_key] = (built_cards, header_lbl)
                self.getControl(103).setLabel(header_lbl)
                p = self.getControl(5001)
                p.reset()
                p.addItems(built_cards)
                self.focus_panel_or_home(5001)
            else:
                xbmcgui.Dialog().notification('My Lists', 'This list is empty', xbmcgui.NOTIFICATION_INFO, 3000)
        except Exception as e:
            pDlg.close()
            error_text = str(e)
            response = getattr(e, 'response', None)
            if response is not None:
                if prov == 'wetrakr' and response.status_code == 401:
                    error_text = 'WeTrakr authorization expired or rejected; authorize WeTrakr again in Settings > Accounts.'
                else:
                    detail = ''
                    try:
                        body = response.json()
                        if isinstance(body, dict):
                            detail = body.get('detail') or body.get('message') or body.get('error') or ''
                    except Exception:
                        detail = ''
                    if not detail:
                        detail = (getattr(response, 'text', '') or '').strip()
                    error_text = f'HTTP {response.status_code}' + (f': {detail}' if detail else '')
            xbmc.log(f'[RyuStream] {prov} My Lists failed: {error_text}', xbmc.LOGWARNING)
            xbmcgui.Dialog().notification('Lists Error', ' '.join(error_text.split())[:110],
                                          xbmcgui.NOTIFICATION_ERROR, 4500)
    def select_scraper_mode(self):
        cur = ADDON.getSettingBool('enable_external_scraper')
        new_val = not cur
        ADDON.setSettingBool('enable_external_scraper', new_val)
        status = 'ENABLED (Press RIGHT/E in picker to search)' if new_val else 'DISABLED (Internal 3 sources only)'
        xbmcgui.Dialog().notification('External Scraper', status, xbmcgui.NOTIFICATION_INFO, 3000)
    def open_more_menu(self):
        self.set_cloud_mode(False)
        q_cur = (getattr(self, 'quality_mode', '') or ADDON.getSetting('quality_filter') or 'All').split(' ')[0]
        ext_cur = 'ON' if ADDON.getSettingBool('enable_external_scraper') else 'OFF'
        tiles = [
            ('Discover', 'Movies | Series | Anime', 'tile_discover_v4.png', 'discover'),
            ('My Lists', 'Connected services: Trakt | Simkl | MDBList | WeTrakr', 'tile_lists_v4.png', 'lists'),
            ('Anime Hub', 'Trending Japanese Anime', 'tile_anime_v4.png', 'anime'),
            (f'Quality: {q_cur}', 'Filter 4K / 1080p / 720p', 'tile_quality_v4.png', 'quality')
        ]
        built = list()
        for title, sub, icon_fn, act in tiles:
            icon_path = os.path.join(ADDON_PATH, 'resources', 'skins', 'Default', 'media', icon_fn)
            li = xbmcgui.ListItem(label=title, label2=sub)
            li.setProperty('more_action', act)
            li.setProperty('plot', f"{title} | {sub}")
            li.setArt({'poster': icon_path, 'thumb': icon_path, 'icon': icon_path})
            built.append(li)
        self.getControl(103).setLabel("More  |  Tools, Lists & Preferences")
        panel = self.getControl(5001)
        panel.reset()
        panel.addItems(built)
        self.focus_panel_or_home(5001)
    def handle_more_tile(self, act):
        if act == 'discover':
            self.open_discover_menu()
        elif act == 'lists':
            self.open_cloud_lists_menu()
        elif act == 'anime':
            self.populate_row(5001, 103, 'discover/tv', 'Anime Hub | Trending Japanese Anime', {'with_genres': '16', 'with_original_language': 'ja', 'sort_by': 'popularity.desc'})
            self.focus_panel_or_home(5001)
        elif act == 'scraper':
            self.select_scraper_mode()
            self.open_more_menu()
        elif act == 'quality':
            self.select_quality_filter()
            self.open_more_menu()
    def _context_add_to_service(self, service, media_type, tmdb_id, title, target='watchlist',
                                operation='add', status='plantowatch'):
        """Add or remove a Home item in a connected service."""
        try:
                bucket = 'movies' if media_type == 'movie' else 'shows'
                payload = {bucket: [{'ids': {'tmdb': int(tmdb_id)}}]}
                if service == 'mdblist':
                    endpoint = (f'watchlist/items/{operation}' if target == 'watchlist'
                                else ('sync/collection/remove' if operation == 'remove' else 'sync/collection'))
                    response = mdblist_request('POST', endpoint, json_data=payload)
                    data = response.json() if response.content else {}
                    added = (data.get('added') or {}) if isinstance(data, dict) else {}
                    existing = (data.get('existing') or {}) if isinstance(data, dict) else {}
                    updated = (data.get('updated') or {}) if isinstance(data, dict) else {}
                    removed = (data.get('removed') or {}) if isinstance(data, dict) else {}
                    changed = (removed if operation == 'remove' else
                               (added if target == 'watchlist' else updated))
                    success = response.ok and (operation == 'remove' or int(changed.get(bucket, 0) or 0) > 0)
                    already = response.ok and int(existing.get(bucket, 0) or 0) > 0
                    if success and target in ('watchlist', 'collection') and hasattr(self, '_lists_cache'):
                        suffix = 'movie' if media_type == 'movie' else 'tv'
                        cache_key = f"mdblist_{'watchlist' if target == 'watchlist' else 'library'}_{suffix}"
                        self._lists_cache.pop(cache_key, None)
                elif service == 'trakt':
                    token = ADDON.getSetting('trakt_token').strip()
                    client_id = get_trakt_client_id()
                    headers = {
                        'Content-Type': 'application/json', 'trakt-api-version': '2',
                        'trakt-api-key': client_id, 'Authorization': f'Bearer {token}'
                    }
                    endpoint = 'watchlist' if target == 'watchlist' else 'collection'
                    if operation == 'remove':
                        endpoint += '/remove'
                    response = SESSION.post(f'https://api.trakt.tv/sync/{endpoint}', headers=headers,
                                            json=payload, timeout=12)
                    data = response.json() if response.content else {}
                    counts = (data.get('added') or {}) if isinstance(data, dict) else {}
                    existing = (data.get('existing') or {}) if isinstance(data, dict) else {}
                    # Trakt reports collected TV show items under episodes, as in
                    # RedLight's add_to_collection result handling.
                    result_buckets = ('movies', 'episodes') if target == 'collection' else (bucket,)
                    success = response.ok and (operation == 'remove' or any(int(counts.get(key, 0) or 0) > 0 for key in result_buckets))
                    already = response.ok and any(int(existing.get(key, 0) or 0) > 0 for key in result_buckets)
                elif service == 'simkl':
                    token = ADDON.getSetting('simkl_token').strip()
                    client_id = ADDON.getSetting('simkl_client_id').strip() or SIMKL_CLIENT_ID
                    headers = {'Authorization': f'Bearer {token}', 'simkl-api-key': client_id,
                               'Content-Type': 'application/json'}
                    directive = {'from': status} if operation == 'remove' else {'to': status}
                    response = SESSION.post(f'https://api.simkl.com/sync/{"remove-from-list" if operation == "remove" else "add-to-list"}', headers=headers,
                                            json={bucket: [{**directive, 'ids': {'tmdb': int(tmdb_id)}}]}, timeout=12)
                    data = response.json() if response.content else {}
                    added = (data.get('added') or {}) if isinstance(data, dict) else {}
                    success = response.ok and (operation == 'remove' or bool(added.get(bucket)))
                    already = False
                else:  # WeTrakr tracking statuses use the service's sync endpoint.
                    token = ADDON.getSetting('wetrakr_token').strip()
                    client_id = ADDON.getSetting('wetrakr_client_id').strip() or WETRAKR_CLIENT_ID
                    headers = {'Authorization': f'Bearer {token}', 'Content-Type': 'application/json',
                               'User-Agent': 'RyuStream', 'wetrakr-api-key': client_id,
                               'wetrakr-api-version': '1'}
                    payload = {bucket: [{'ids': {'tmdb': int(tmdb_id)}, 'status': status}]}
                    response = (SESSION.delete('https://api.wetrakr.com/sync/tracking', headers=headers,
                                               json=payload, timeout=12) if operation == 'remove' else
                                SESSION.post('https://api.wetrakr.com/sync/tracking', headers=headers,
                                             json=payload, timeout=12))
                    success = response.ok
                    already = False
                if success:
                    if hasattr(self, '_lists_cache'):
                        self._lists_cache.clear()
                    verb = 'Removed from' if operation == 'remove' else 'Added to'
                    target_name = ('Watchlist' if target == 'watchlist' else
                                   ('Library' if target == 'collection' else status.replace('_', ' ').title()))
                    xbmcgui.Dialog().notification(service.upper(), f'{verb} {target_name}: {title}', xbmcgui.NOTIFICATION_INFO, 2500)
                elif already:
                    xbmcgui.Dialog().notification(service.upper(), 'Already in list', xbmcgui.NOTIFICATION_INFO, 2500)
                else:
                    try:
                        error_data = response.json()
                        error_detail = (error_data.get('detail') or error_data.get('error') or error_data.get('message')
                                        if isinstance(error_data, dict) else '')
                    except Exception:
                        error_detail = ''
                    if not error_detail:
                        error_detail = (getattr(response, 'text', '') or '').strip()
                    error_detail = ' '.join(str(error_detail).split())[:110]
                    message = f'HTTP {response.status_code}' + (f': {error_detail}' if error_detail else '')
                    xbmc.log(f'[RyuStream] {service} add rejected: {message}', xbmc.LOGWARNING)
                    xbmcgui.Dialog().notification(service.upper(), message, xbmcgui.NOTIFICATION_ERROR, 5000)
        except Exception as exc:
            xbmc.log(f'[RyuStream] context add failed ({service}): {exc}', xbmc.LOGWARNING)
            xbmcgui.Dialog().notification(service.upper(), 'Request failed; check account authorization', xbmcgui.NOTIFICATION_ERROR, 3500)
    def _context_remote_ids(self, payload):
        """Collect TMDb ids from tracker list responses."""
        found = set()
        def walk(value):
            if isinstance(value, dict):
                ids = value.get('ids')
                if isinstance(ids, dict) and ids.get('tmdb'):
                    found.add(str(ids['tmdb']))
                if value.get('tmdb_id'):
                    found.add(str(value['tmdb_id']))
                for child in value.values():
                    if isinstance(child, (dict, list)):
                        walk(child)
            elif isinstance(value, list):
                for child in value:
                    walk(child)
        walk(payload)
        return found
    def _context_member(self, service, media_type, tmdb_id, target, status=''):
        """Read membership from the connected service before showing Add or Remove."""
        bucket = 'movies' if media_type == 'movie' else 'shows'
        try:
            if service == 'mdblist':
                if target == 'watchlist':
                    return _mdblist_watchlist_contains(media_type, tmdb_id)
                endpoint = 'sync/collection'
                response = mdblist_request('GET', endpoint, params={'mediatype': 'movie' if media_type == 'movie' else 'show', 'limit': 1000})
            elif service == 'trakt':
                headers = {'Content-Type': 'application/json', 'trakt-api-version': '2',
                           'trakt-api-key': get_trakt_client_id(),
                           'Authorization': f"Bearer {ADDON.getSetting('trakt_token').strip()}"}
                path = 'watchlist' if target == 'watchlist' else ('collection' if target == 'collection' else 'watched')
                suffix = '/'+bucket if path in ('watchlist', 'collection', 'watched') else ''
                response = SESSION.get(f'https://api.trakt.tv/sync/{path}{suffix}', headers=headers, timeout=5)
            elif service == 'simkl':
                headers = {'Authorization': f"Bearer {ADDON.getSetting('simkl_token').strip()}",
                           'simkl-api-key': ADDON.getSetting('simkl_client_id').strip() or SIMKL_CLIENT_ID}
                response = SESSION.get(f'https://api.simkl.com/sync/all-items/{bucket}/{status}', headers=headers, timeout=5)
            else:
                headers = {'Authorization': f"Bearer {ADDON.getSetting('wetrakr_token').strip()}",
                           'Content-Type': 'application/json', 'User-Agent': 'RyuStream',
                           'wetrakr-api-key': ADDON.getSetting('wetrakr_client_id').strip() or WETRAKR_CLIENT_ID,
                           'wetrakr-api-version': '1'}
                response = SESSION.get(f'https://api.wetrakr.com/sync/tracking/{status}/{bucket}', headers=headers, timeout=5)
            response.raise_for_status()
            return str(tmdb_id) in self._context_remote_ids(response.json())
        except Exception as exc:
            xbmc.log(f'[RyuStream] {service} membership check failed ({target}/{status}): {exc}', xbmc.LOGWARNING)
            return None
    def _context_episode_watched(self, service, item):
        """Read episode watched status for services that expose episode history."""
        episode_id = item.getProperty('episode_tmdb_id').strip()
        show_id = item.getProperty('show_tmdb_id').strip() or item.getProperty('tmdb_id').strip()
        try:
            if service == 'trakt':
                headers = {'Content-Type': 'application/json', 'trakt-api-version': '2',
                           'trakt-api-key': get_trakt_client_id(),
                           'Authorization': f"Bearer {ADDON.getSetting('trakt_token').strip()}"}
                season_no = int(item.getProperty('season_number') or 0)
                episode_no = int(item.getProperty('episode_number') or 0)
                trakt_show_id = item.getProperty('trakt_show_id').strip()
                if trakt_show_id:
                    response = SESSION.get(
                        f'https://api.trakt.tv/shows/{trakt_show_id}/progress/watched',
                        headers=headers, params={'hidden': 'false', 'specials': 'false'}, timeout=10)
                    response.raise_for_status()
                    progress = response.json() or {}
                    for season in progress.get('seasons') or []:
                        if int(season.get('number') or 0) == season_no:
                            for episode in season.get('episodes') or []:
                                if int(episode.get('number') or 0) == episode_no:
                                    return int(episode.get('plays') or 0) > 0
                if episode_id:
                    for page in range(1, 11):
                        response = SESSION.get('https://api.trakt.tv/sync/watched/episodes', headers=headers,
                                               params={'page': page, 'limit': 250}, timeout=10)
                        response.raise_for_status()
                        rows = response.json() or []
                        if episode_id in self._context_remote_ids(rows):
                            return True
                        page_count = response.headers.get('X-Pagination-Page-Count')
                        if not rows or len(rows) < 250 or (page_count and page >= int(page_count)):
                            return False
                    return None
                return None
            headers = {'Authorization': f"Bearer {ADDON.getSetting(service + '_token').strip()}",
                       'Content-Type': 'application/json'}
            if service == 'simkl':
                headers['simkl-api-key'] = ADDON.getSetting('simkl_client_id').strip() or SIMKL_CLIENT_ID
                url = 'https://api.simkl.com/sync/all-items/episodes/completed'
            else:
                headers['User-Agent'] = 'RyuStream'
                headers['wetrakr-api-key'] = ADDON.getSetting('wetrakr_client_id').strip() or WETRAKR_CLIENT_ID
                headers['wetrakr-api-version'] = '1'
                url = 'https://api.wetrakr.com/sync/tracking/watched/episodes'
            response = SESSION.get(url, headers=headers, timeout=5)
            response.raise_for_status()
            return bool(episode_id and episode_id in self._context_remote_ids(response.json()))
        except Exception as exc:
            xbmc.log(f'[RyuStream] {service} episode status failed: {exc}', xbmc.LOGWARNING)
            return None
    def _open_context_service_manager(self, service, media_type, tmdb_id, title, item):
        """Open the service branch in the attached context-menu flowchart."""
        service_names = {'mdblist': 'MDBList', 'trakt': 'Trakt', 'simkl': 'Simkl', 'wetrakr': 'WeTrakr'}
        actions = []
        if media_type == 'episode':
            is_watched = self._context_episode_watched(service, item)
            if is_watched is None:
                actions.append(('Episode watched status unavailable', 'status_error', 'episode', ''))
            else:
                actions.append(('Mark Episode as Unwatched' if is_watched else 'Mark Episode as Watched',
                                'episode_unwatch' if is_watched else 'episode_watch', 'episode', ''))
            if service in ('trakt', 'wetrakr'):
                actions.append((f'Rate Episode on {service_names[service]}...', 'rate_episode', 'episode', ''))
            selected = xbmcgui.Dialog().select(f'{service_names[service]} Episode Options: {title}',
                                               [action[0] for action in actions])
            if selected < 0:
                return
            operation = actions[selected][1]
            if operation in ('episode_watch', 'episode_unwatch'):
                watched = operation == 'episode_watch'
                if self._context_mark_remote_watched(service, 'episode', tmdb_id, title, watched, item):
                    _ryu_set_is_watched_ui(item, 'true' if watched else 'false')
                    item.setInfo('video', {'playcount': 1 if watched else 0})
            elif operation == 'rate_episode':
                self._context_rate_item(service, 'episode', item.getProperty('episode_tmdb_id') or tmdb_id, title)
            elif operation == 'status_error':
                xbmcgui.Dialog().notification(service_names[service], 'Could not read episode status. Check authorization and retry.',
                                              xbmcgui.NOTIFICATION_WARNING, 4000)
            return
        if service == 'mdblist':
            watchlisted = self._context_member('mdblist', media_type, tmdb_id, 'watchlist')
            collected = self._context_member('mdblist', media_type, tmdb_id, 'collection')
            actions.append((('Remove from Watchlist' if watchlisted else 'Add to Watchlist') if watchlisted is not None else 'Watchlist status unavailable',
                            ('remove' if watchlisted else 'add') if watchlisted is not None else 'status_error', 'watchlist', 'plantowatch'))
            actions.append((('Remove from Library' if collected else 'Add to Library') if collected is not None else 'Library status unavailable',
                            ('remove' if collected else 'add') if collected is not None else 'status_error', 'collection', 'plantowatch'))
            try:
                response = mdblist_request('GET', 'lists/user')
                response.raise_for_status()
                lists = _mdblist_list_catalog(response.json())
            except Exception as exc:
                xbmc.log(f'[RyuStream] MDBList custom list lookup failed: {exc}', xbmc.LOGWARNING)
                lists = []
            if lists:
                actions.append(('Add / Remove from Static List...', 'list', 'static', ''))
        elif service == 'trakt':
            watchlisted = self._context_member('trakt', media_type, tmdb_id, 'watchlist')
            collected = self._context_member('trakt', media_type, tmdb_id, 'collection')
            actions.extend([
                (('Remove from Watchlist' if watchlisted else 'Add to Watchlist') if watchlisted is not None else 'Watchlist status unavailable', ('remove' if watchlisted else 'add') if watchlisted is not None else 'status_error', 'watchlist', 'plantowatch'),
                (('Remove from Collection' if collected else 'Add to Collection') if collected is not None else 'Collection status unavailable', ('remove' if collected else 'add') if collected is not None else 'status_error', 'collection', 'plantowatch'),
            ])
            actions.append(('Add / Remove from Custom List...', 'list', 'custom', ''))
            actions.append(('Create New Trakt List...', 'create', 'custom', ''))
            is_watched = self._context_member('trakt', media_type, tmdb_id, 'watched')
            actions.append(('Mark as Unwatched' if is_watched else 'Mark as Watched',
                            'unwatch' if is_watched else 'watch', 'history', ''))
            actions.append(('Rate on Trakt...', 'rate', 'rating', ''))
        elif service == 'simkl':
            statuses = [('Plan to Watch', 'plantowatch'), ('Watching', 'watching'),
                        ('On Hold', 'hold'), ('Completed', 'completed'), ('Dropped', 'dropped')]
            current = []
            status_read_failed = False
            for label, status in statuses:
                if media_type == 'movie' and status in ('watching', 'hold', 'dropped'):
                    continue
                membership = self._context_member('simkl', media_type, tmdb_id, 'status', status)
                if membership is None:
                    status_read_failed = True
                elif membership:
                    current.append((label, status))
            if status_read_failed:
                actions.append(('Simkl status unavailable', 'status_error', 'simkl', ''))
            else:
                actions.extend((('Move to ' if current else 'Add to ') + label,
                                'set_status', 'simkl', status) for label, status in statuses
                               if media_type != 'movie' or status not in ('watching', 'hold', 'dropped'))
            if current and not status_read_failed:
                actions.append(('Remove from Simkl', 'remove_all', 'simkl', ''))
        else:
            statuses = [('Watchlist', 'planning'), ('Watching', 'watching'), ('On Hold', 'waiting'),
                        ('In Progress', 'playing'), ('Watched', 'watched'), ('Dropped', 'dropped'),
                        ('Paused', 'paused')]
            current = []
            status_read_failed = False
            for label, status in statuses:
                if media_type == 'movie' and status in ('watching', 'waiting', 'playing', 'paused'):
                    continue
                membership = self._context_member('wetrakr', media_type, tmdb_id, 'status', status)
                if membership is None:
                    status_read_failed = True
                elif membership:
                    current.append((label, status))
            if status_read_failed:
                actions.append(('WeTrakr status unavailable', 'status_error', 'wetrakr', ''))
            else:
                actions.extend((('Move to ' if current else 'Add to ') + label,
                                'set_status', 'wetrakr', status) for label, status in statuses
                               if media_type != 'movie' or status not in ('watching', 'waiting', 'playing', 'paused'))
            if current and not status_read_failed:
                actions.append(('Remove from WeTrakr', 'remove_all', 'wetrakr', ''))
            if not status_read_failed:
                is_watched = any(status == 'watched' for _label, status in current)
                actions.append(('Mark as Unwatched' if is_watched else 'Mark as Watched',
                                'set_status', 'wetrakr', 'planning' if is_watched else 'watched'))
            actions.append(('Rate on WeTrakr...', 'rate', 'rating', ''))
        if service == 'mdblist' and any(a[2] == 'static' for a in actions):
            labels = [a[0] for a in actions]
        else:
            labels = [a[0] for a in actions]
        selected = xbmcgui.Dialog().select(f'{service_names[service]} Manager: {title}', labels)
        if selected < 0:
            return
        operation, target, status = actions[selected][1:]
        if operation in ('add', 'remove'):
            self._context_add_to_service(service, media_type, tmdb_id, title, target,
                                         operation=operation, status=status)
        elif operation == 'set_status':
            if service in ('simkl', 'wetrakr'):
                transition_statuses = (
                    ('plantowatch', 'watching', 'hold', 'completed', 'dropped')
                    if service == 'simkl' else
                    ('planning', 'watching', 'waiting', 'playing', 'watched', 'dropped', 'paused', 'favorites')
                )
                for existing_status in transition_statuses:
                    if existing_status != status and self._context_member(
                            service, media_type, tmdb_id, 'status', existing_status) is True:
                        self._context_add_to_service(service, media_type, tmdb_id, title, 'status',
                                                     operation='remove', status=existing_status)
            self._context_add_to_service(service, media_type, tmdb_id, title, 'status', status=status)
        elif operation == 'remove_all':
            statuses = (['plantowatch', 'watching', 'hold', 'completed', 'dropped']
                        if service == 'simkl' else
                        ['planning', 'watching', 'waiting', 'playing', 'watched', 'dropped', 'paused', 'favorites'])
            for status in statuses:
                if self._context_member(service, media_type, tmdb_id, 'status', status) is True:
                    self._context_add_to_service(service, media_type, tmdb_id, title, 'status', 'remove', status)
        elif operation == 'list':
            if service == 'mdblist':
                self._open_mdblist_list_manager(media_type, tmdb_id, title)
            else:
                self._open_trakt_list_manager(media_type, tmdb_id, title)
        elif operation == 'create':
            self._create_trakt_list_with_item(media_type, tmdb_id, title)
        elif operation in ('watch', 'unwatch'):
            self._context_mark_remote_watched(service, media_type, tmdb_id, title, operation == 'watch')
            _ryu_set_is_watched_ui(item, 'true' if operation == 'watch' else 'false')
            item.setInfo('video', {'playcount': 1 if operation == 'watch' else 0})
        elif operation == 'rate':
            self._context_rate_item(service, media_type, tmdb_id, title)
        elif operation == 'status_error':
            xbmcgui.Dialog().notification(service_names[service], 'Could not read account status. Check authorization and retry.',
                                          xbmcgui.NOTIFICATION_WARNING, 4000)
    def _open_mdblist_list_manager(self, media_type, tmdb_id, title):
        try:
            response = mdblist_request('GET', 'lists/user')
            response.raise_for_status()
            lists = _mdblist_list_catalog(response.json())
            if not lists:
                xbmcgui.Dialog().notification('MDBList', 'No personal lists found', xbmcgui.NOTIFICATION_INFO, 3000)
                return
            index = xbmcgui.Dialog().select('MDBList Static Lists', [str(x.get('name') or x.get('title') or x.get('id')) for x in lists])
            if index < 0:
                return
            row = lists[index]
            list_id = row.get('id')
            response = mdblist_request('GET', f'lists/{list_id}/items', params={'unified': 'true'})
            response.raise_for_status()
            exists = any(entry[0] == str(tmdb_id) and entry[1] == media_type
                         for entry in _mdblist_list_entries(response.json()))
            action = 'remove' if exists else 'add'
            payload = {'movies' if media_type == 'movie' else 'shows': [{'ids': {'tmdb': int(tmdb_id)}}]}
            result = mdblist_request('POST', f'lists/{list_id}/items/{action}', json_data=payload)
            result.raise_for_status()
            if hasattr(self, '_lists_cache'):
                self._lists_cache.clear()
            xbmcgui.Dialog().notification('MDBList', f'{"Removed from" if exists else "Added to"} {row.get("name") or "list"}', xbmcgui.NOTIFICATION_INFO, 2500)
        except Exception as exc:
            xbmcgui.Dialog().notification('MDBList', f'List update failed: {str(exc)[:70]}', xbmcgui.NOTIFICATION_ERROR, 4000)
    def _open_trakt_list_manager(self, media_type, tmdb_id, title):
        try:
            client_id = get_trakt_client_id()
            headers = {'Content-Type': 'application/json', 'trakt-api-version': '2',
                       'trakt-api-key': client_id, 'Authorization': f"Bearer {ADDON.getSetting('trakt_token').strip()}"}
            response = SESSION.get('https://api.trakt.tv/users/me/lists', headers=headers, timeout=5)
            response.raise_for_status()
            lists = response.json()
            if not isinstance(lists, list) or not lists:
                xbmcgui.Dialog().notification('Trakt', 'No custom lists found', xbmcgui.NOTIFICATION_INFO, 3000)
                return
            index = xbmcgui.Dialog().select('Trakt Custom Lists', [str(row.get('name') or 'List') for row in lists])
            if index < 0:
                return
            row = lists[index]
            slug = (row.get('ids') or {}).get('slug')
            if not slug:
                return
            list_url = f'https://api.trakt.tv/users/me/lists/{slug}'
            response = SESSION.get(f'{list_url}/items', headers=headers, timeout=5)
            response.raise_for_status()
            expected_type = 'movie' if media_type == 'movie' else 'show'
            exists = any(
                str(((entry.get(expected_type) or {}).get('ids') or {}).get('tmdb') or '') == str(tmdb_id)
                for entry in (response.json() or []) if isinstance(entry, dict)
            )
            payload = {'movies' if media_type == 'movie' else 'shows': [{'ids': {'tmdb': int(tmdb_id)}}]}
            suffix = '/remove' if exists else ''
            update = SESSION.post(f'{list_url}/items{suffix}', headers=headers, json=payload, timeout=12)
            if update:
                update.raise_for_status()
                self._lists_cache.clear()
                xbmcgui.Dialog().notification('Trakt', f'{"Removed from" if exists else "Added to"} {row.get("name") or "list"}', xbmcgui.NOTIFICATION_INFO, 2500)
        except Exception as exc:
            xbmcgui.Dialog().notification('Trakt', f'List update failed: {str(exc)[:70]}', xbmcgui.NOTIFICATION_ERROR, 4000)
    def _create_trakt_list_with_item(self, media_type, tmdb_id, title):
        name = xbmcgui.Dialog().input('New Trakt List Name')
        if not name or not name.strip():
            return
        try:
            client_id = get_trakt_client_id()
            headers = {'Content-Type': 'application/json', 'trakt-api-version': '2',
                       'trakt-api-key': client_id, 'Authorization': f"Bearer {ADDON.getSetting('trakt_token').strip()}"}
            response = SESSION.post('https://api.trakt.tv/users/me/lists', headers=headers,
                                    json={'name': name.strip(), 'privacy': 'private'}, timeout=12)
            response.raise_for_status()
            row = response.json().get('ids') or {}
            slug = row.get('slug')
            if not slug:
                raise RuntimeError('Trakt did not return a list ID')
            payload = {'movies' if media_type == 'movie' else 'shows': [{'ids': {'tmdb': int(tmdb_id)}}]}
            add = SESSION.post(f'https://api.trakt.tv/users/me/lists/{slug}/items', headers=headers, json=payload, timeout=12)
            add.raise_for_status()
            self._lists_cache.clear()
            xbmcgui.Dialog().notification('Trakt', f'Created list and added {title}', xbmcgui.NOTIFICATION_INFO, 3000)
        except Exception as exc:
            xbmcgui.Dialog().notification('Trakt', f'Could not create list: {str(exc)[:70]}', xbmcgui.NOTIFICATION_ERROR, 4000)
    def _context_mark_remote_watched(self, service, media_type, tmdb_id, title, watched, item=None):
        if media_type == 'episode':
            item = item or xbmcgui.ListItem()
            show_id = item.getProperty('show_tmdb_id') or str(tmdb_id)
            episode_id = item.getProperty('episode_tmdb_id').strip()
            season_no = int(item.getProperty('season_number') or 0)
            episode_no = int(item.getProperty('episode_number') or 0)
            if not show_id or not season_no or not episode_no:
                xbmcgui.Dialog().notification(service.upper(), 'Episode identifiers are missing; update was not sent.',
                                              xbmcgui.NOTIFICATION_ERROR, 3500)
                return False
            if episode_id:
                payload = {'episodes': [{'ids': {'tmdb': int(episode_id)}}]}
            else:
                payload = {'shows': [{'ids': {'tmdb': int(show_id)}, 'seasons': [
                    {'number': season_no, 'episodes': [{'number': episode_no}]}
                ]}]}
            try:
                if service == 'trakt':
                    client_id = get_trakt_client_id()
                    headers = {'Content-Type': 'application/json', 'trakt-api-version': '2',
                               'trakt-api-key': client_id,
                               'Authorization': f"Bearer {ADDON.getSetting('trakt_token').strip()}"}
                    endpoint = 'history' if watched else 'history/remove'
                    response = SESSION.post(f'https://api.trakt.tv/sync/{endpoint}', headers=headers,
                                            json=payload, timeout=12)
                elif service == 'simkl':
                    headers = {'Authorization': f"Bearer {ADDON.getSetting('simkl_token').strip()}",
                               'simkl-api-key': ADDON.getSetting('simkl_client_id').strip() or SIMKL_CLIENT_ID,
                               'Content-Type': 'application/json'}
                    endpoint = 'history' if watched else 'history/remove'
                    response = SESSION.post(f'https://api.simkl.com/sync/{endpoint}', headers=headers,
                                            json=payload, timeout=12)
                else:
                    headers = {'Authorization': f"Bearer {ADDON.getSetting('wetrakr_token').strip()}",
                               'Content-Type': 'application/json', 'User-Agent': 'RyuStream',
                               'wetrakr-api-key': ADDON.getSetting('wetrakr_client_id').strip() or WETRAKR_CLIENT_ID,
                               'wetrakr-api-version': '1'}
                    tracking_payload = payload
                    if 'episodes' in tracking_payload:
                        tracking_payload['episodes'][0]['status'] = 'watched'
                    else:
                        tracking_payload['shows'][0]['status'] = 'watched'
                    response = (SESSION.post('https://api.wetrakr.com/sync/tracking', headers=headers,
                                             json=tracking_payload, timeout=12) if watched else
                                SESSION.delete('https://api.wetrakr.com/sync/tracking', headers=headers,
                                               json=tracking_payload, timeout=12))
                response.raise_for_status()
            except Exception as exc:
                xbmcgui.Dialog().notification(service.upper(), f'Episode update failed: {str(exc)[:70]}',
                                              xbmcgui.NOTIFICATION_ERROR, 4000)
                return
            tmdb_id = episode_id or f'{show_id}:{season_no}:{episode_no}'
        elif service == 'trakt':
            client_id = get_trakt_client_id()
            headers = {'Content-Type': 'application/json', 'trakt-api-version': '2',
                       'trakt-api-key': client_id, 'Authorization': f"Bearer {ADDON.getSetting('trakt_token').strip()}"}
            bucket = 'movies' if media_type == 'movie' else 'shows'
            endpoint = 'history' if watched else 'history/remove'
            payload = {bucket: [{'ids': {'tmdb': int(tmdb_id)}}]}
            try:
                response = SESSION.post(f'https://api.trakt.tv/sync/{endpoint}', headers=headers, json=payload, timeout=12)
                response.raise_for_status()
            except Exception as exc:
                xbmcgui.Dialog().notification('Trakt', f'Watched update failed: {str(exc)[:70]}', xbmcgui.NOTIFICATION_ERROR, 4000)
                return
        if watched:
            init_db()
            with DB_LOCK:
                conn = sqlite3.connect(DB_PATH, timeout=15)
                conn.execute('REPLACE INTO watched_history (media_type, tmdb_id, watched_at) VALUES (?, ?, ?)',
                             (media_type, str(tmdb_id), int(time.time())))
                conn.commit()
                try:
                    if '_riyu_scrobble_worker' in globals():
                        _tid_w7041 = str(tid_s if 'tid_s' in locals() else tmdb_id).strip()
                        if _tid_w7041:
                            _mt_w7041 = 'tv' if str(media_type).lower() in ('tv', 'episode', 'show') else 'movie'
                            _ts_w7041 = int(now_ts if 'now_ts' in locals() else int(time.time()) or 0)
                            __import__('threading').Thread(target=_riyu_scrobble_worker, args=(_mt_w7041, _tid_w7041, 0, 0, _ts_w7041), daemon=True).start()
                except Exception as _e_w7041:
                    try:
                        xbmc.log('[RyuStream] scrobble_spawn_err_w7041: %s' % _e_w7041, xbmc.LOGWARNING)
                    except Exception:
                        pass
                conn.close()
        else:
            init_db()
            with DB_LOCK:
                conn = sqlite3.connect(DB_PATH, timeout=15)
                conn.execute('DELETE FROM watched_history WHERE media_type=? AND tmdb_id=?', (media_type, str(tmdb_id)))
                conn.commit()
                conn.close()
        xbmcgui.Dialog().notification(service.upper(), f'{"Marked watched" if watched else "Marked unwatched"}: {title}', xbmcgui.NOTIFICATION_INFO, 2500)
        return True
    def _context_rate_item(self, service, media_type, tmdb_id, title):
        score = xbmcgui.Dialog().select(f'Rate {title}', [str(value) for value in range(1, 11)])
        if score < 0:
            return
        rating = score + 1
        if media_type == 'episode' and not str(tmdb_id).isdigit():
            xbmcgui.Dialog().notification(service.upper(), 'TMDb episode ID is unavailable for rating.',
                                          xbmcgui.NOTIFICATION_WARNING, 3000)
            return
        bucket = 'movies' if media_type == 'movie' else ('episodes' if media_type == 'episode' else 'shows')
        payload = {bucket: [{'rating': rating, 'ids': {'tmdb': int(tmdb_id)}}]}
        try:
            if service == 'trakt':
                client_id = get_trakt_client_id()
                headers = {'Content-Type': 'application/json', 'trakt-api-version': '2',
                           'trakt-api-key': client_id, 'Authorization': f"Bearer {ADDON.getSetting('trakt_token').strip()}"}
                response = SESSION.post('https://api.trakt.tv/sync/ratings', headers=headers, json=payload, timeout=12)
            else:
                headers = {'Authorization': f"Bearer {ADDON.getSetting('wetrakr_token').strip()}",
                           'Content-Type': 'application/json', 'User-Agent': 'RyuStream',
                           'wetrakr-api-key': ADDON.getSetting('wetrakr_client_id').strip() or WETRAKR_CLIENT_ID,
                           'wetrakr-api-version': '1'}
                response = SESSION.post('https://api.wetrakr.com/sync/ratings', headers=headers, json=payload, timeout=12)
            response.raise_for_status()
            xbmcgui.Dialog().notification(service.upper(), f'Rated {title}: {rating}/10', xbmcgui.NOTIFICATION_INFO, 2500)
        except Exception as exc:
            xbmcgui.Dialog().notification(service.upper(), f'Rating failed: {str(exc)[:70]}', xbmcgui.NOTIFICATION_ERROR, 4000)
    def open_home_item_context(self, control_id):
        """RedLight-inspired context actions for catalog posters on every Home row."""
        try:
            item = self.getControl(control_id).getSelectedItem()
        except Exception:
            item = None
        if not item:
            return
        tmdb_id = item.getProperty('tmdb_id').strip()
        media_type = item.getProperty('media_type').strip().lower()
        if media_type == 'episode':
            tmdb_id = item.getProperty('show_tmdb_id').strip() or tmdb_id
        if not tmdb_id or media_type not in ('movie', 'tv', 'episode'):
            return
        title = item.getLabel() or 'Selected title'
        actions = [('Play / Select Source', 'play'), ('View Details', 'details')]
        if media_type != 'episode':
            actions.extend([('Browse Recommended', 'recommended'), ('Browse Similar', 'similar')])
        for service, service_name, _setting in LIST_SERVICE_ORDER:
            if is_list_service_authorized(service) and not (media_type == 'episode' and service == 'mdblist'):
                actions.append((f'{service_name} Manager...', f'manager_{service}'))
        if media_type != 'episode' and is_list_service_authorized('trakt'):
            actions.append(('Trakt: Add / Remove from Watchlist', 'trakt_watchlist'))
        if media_type != 'episode':
            is_watched = item.getProperty('is_watched').strip().lower() == 'true'
            actions.append(('Mark as Unwatched' if is_watched else 'Mark as Watched',
                            'unwatched' if is_watched else 'watched'))
        hidden_key = f"{'tv' if media_type == 'episode' else media_type}:{tmdb_id}"
        actions.append(('Show this title on Home' if hidden_key in get_hidden_tmdb_ids() else 'Hide this title from Home',
                        'toggle_hidden'))
        actions.append(('Refresh Home', 'refresh'))
        selected = xbmcgui.Dialog().contextmenu([label for label, _ in actions])
        if selected < 0:
            return
        action = actions[selected][1]
        if action.startswith('manager_'):
            self._open_context_service_manager(action[len('manager_'):], media_type, tmdb_id, title, item)
        elif action == 'trakt_watchlist':
            membership = self._context_member('trakt', media_type, tmdb_id, 'watchlist')
            if membership is None:
                xbmcgui.Dialog().notification('Trakt', 'Could not read Watchlist status; check authorization and retry.',
                                              xbmcgui.NOTIFICATION_WARNING, 3500)
            else:
                self._context_add_to_service('trakt', media_type, tmdb_id, title, 'watchlist',
                                             operation='remove' if membership else 'add')
        elif action == 'play':
            self.play_media_item(item)
        elif action in ('recommended', 'similar'):
            self.populate_row(5001, 103, f'{media_type}/{tmdb_id}/{action}', f'{action.title()} โ| {title}')
            self.focus_panel_or_home(5001)
        elif action == 'details':
            if media_type == 'episode':
                season_no = int(item.getProperty('season_number') or 0)
                episode_no = int(item.getProperty('episode_number') or 0)
                season_data = fetch_tmdb_season(tmdb_id, season_no) or {}
                info = next((row for row in season_data.get('episodes', [])
                             if int(row.get('episode_number') or 0) == episode_no), {})
                plot = info.get('overview') or item.getProperty('plot') or 'No overview available.'
                xbmcgui.Dialog().textviewer(title, f'S{season_no:02d}E{episode_no:02d}  |  TMDb Episode {item.getProperty("episode_tmdb_id") or "N/A"}\n\n{plot}')
            else:
                info = fetch_tmdb_detail(media_type, tmdb_id) or {}
                year = (info.get('release_date') or info.get('first_air_date') or '')[:4]
                rating = info.get('vote_average', 'N/A')
                plot = info.get('overview') or 'No overview available.'
                xbmcgui.Dialog().textviewer(title, f'{media_type.upper()}  |  {year}  |  TMDb {rating}\n\n{plot}')
        elif action == 'toggle_hidden':
            hidden = get_hidden_tmdb_ids()
            if hidden_key in hidden:
                hidden.remove(hidden_key)
                message = 'Title restored to Home'
            else:
                hidden.add(hidden_key)
                message = 'Title hidden from Home'
            set_hidden_tmdb_ids(hidden)
            self.load_default_rows()
            xbmcgui.Dialog().notification('RyuStream', message, xbmcgui.NOTIFICATION_INFO, 2500)
        elif action in ('watched', 'unwatched'):
            init_db()
            with DB_LOCK:
                conn = sqlite3.connect(DB_PATH, timeout=15)
                try:
                    now_ts = int(time.time())
                    tid_s = str(tmdb_id).strip()
                    if action == 'watched':
                        conn.execute('REPLACE INTO watched_history (media_type, tmdb_id, watched_at) VALUES (?, ?, ?)',
                                     (media_type, tid_s, now_ts))
                        if media_type == 'movie' and tid_s:
                            conn.execute('CREATE TABLE IF NOT EXISTS watched_movies (tmdb_id TEXT PRIMARY KEY, watched_at INTEGER NOT NULL)')
                            conn.execute('REPLACE INTO watched_movies (tmdb_id, watched_at) VALUES (?, ?)', (tid_s, now_ts))
                    else:
                        conn.execute('DELETE FROM watched_history WHERE media_type=? AND tmdb_id=?',
                                     (media_type, tid_s))
                        if media_type == 'movie' and tid_s:
                            conn.execute('DELETE FROM watched_movies WHERE tmdb_id=?', (tid_s,))
                    conn.commit()
                    try:
                        if '_riyu_scrobble_worker' in globals() and tid_s:
                            _mt_7166 = 'tv' if str(media_type).lower() in ('tv', 'episode', 'show') else 'movie'
                            __import__('threading').Thread(target=_riyu_scrobble_worker, args=(_mt_7166, tid_s, 0, 0, now_ts), daemon=True).start()
                    except Exception as _e_7166:
                        try:
                            xbmc.log('[RyuStream] scrobble_spawn_err_7166: %s' % _e_7166, xbmc.LOGWARNING)
                        except Exception:
                            pass
                finally:
                    conn.close()
            _ryu_set_is_watched_ui(item, 'true' if action == 'watched' else 'false')
            item.setInfo('video', {'playcount': 1 if action == 'watched' else 0})
            xbmcgui.Dialog().notification('RyuStream', 'Watched status updated', xbmcgui.NOTIFICATION_INFO, 2000)
        elif action == 'refresh':
            self._lists_cache = {}
            self.load_default_rows()
    def _context_add_to_trakt_collection(self, media_type, tmdb_id, title):
        token = ADDON.getSetting('trakt_token').strip()
        client_id = get_trakt_client_id()
        bucket = 'movies' if media_type == 'movie' else 'shows'
        headers = {'Content-Type': 'application/json', 'trakt-api-version': '2',
                   'trakt-api-key': client_id, 'Authorization': f'Bearer {token}'}
        try:
            response = SESSION.post('https://api.trakt.tv/sync/collection', headers=headers,
                                    json={bucket: [{'ids': {'tmdb': int(tmdb_id)}}]}, timeout=12)
            xbmcgui.Dialog().notification('Trakt', 'Added to Library' if response.ok else f'Could not add (HTTP {response.status_code})',
                                          xbmcgui.NOTIFICATION_INFO if response.ok else xbmcgui.NOTIFICATION_ERROR, 3000)
        except Exception as exc:
            xbmc.log(f'[RyuStream] Trakt collection failed: {exc}', xbmc.LOGWARNING)
            xbmcgui.Dialog().notification('Trakt', 'Request failed; check account authorization', xbmcgui.NOTIFICATION_ERROR, 3500)
    def onClick(self, controlId):
        try:
            if controlId == 901:
                self.open_home_menu()
            elif controlId == 904:
                self.open_search_dialog()
            elif controlId == 902:
                self.load_authorize_cards()
                self.setFocusId(902)
            elif controlId == 910:
                self.open_more_menu()
            elif controlId == 911:
                self.open_settings_menu()
            elif controlId == 909:
                self.close()
            elif controlId == 7018:
                self.handle_auth_click('support', 'Buy Me a Coffee', '')
            elif 7001 <= controlId <= 7016:
                providers = [
                    ('alldebrid', 'AllDebrid', 'ad_apikey'),
                    ('realdebrid', 'Real-Debrid', 'rd_apikey'),
                    ('torbox', 'TorBox', 'tb_apikey'),
                    ('premiumize', 'Premiumize', 'pm_apikey'),
                    ('trakt', 'Trakt', 'trakt_token'),
                    ('simkl', 'Simkl', 'simkl_token'),
                    ('mdblist', 'MDBList', 'mdblist_token'),
                    ('wetrakr', 'WeTrakr', 'wetrakr_token'),
                ]
                provider_index = controlId - 7001 if controlId <= 7008 else controlId - 7009
                provider = providers[provider_index]
                xbmc.log(f"[RyuStream] provider control={controlId} id={provider[0]}", xbmc.LOGINFO)
                xbmcgui.Dialog().notification('RyuStream', f"{provider[1]} selected", xbmcgui.NOTIFICATION_INFO, 1500)
                self.handle_auth_click(*provider)
            elif controlId in (5001, 5002, 5003, 6001, 6002):
                panel = self.getControl(controlId)
                li = panel.getSelectedItem()
                if not li:
                    return
                more_act = li.getProperty('more_action')
                settings_act = li.getProperty('settings_action')
                srv_id = li.getProperty('srv_id')
                if settings_act:
                    if settings_act.startswith('home:'):
                        self.open_home_category(int(settings_act.split(':', 1)[1]))
                    elif settings_act.startswith('search:'):
                        self.open_search_dialog(settings_act.split(':', 1)[1])
                    elif settings_act == 'preferences':
                        ADDON.openSettings()
                elif more_act:
                    self.handle_more_tile(more_act)
                elif srv_id:
                    self.handle_auth_click(srv_id, li.getProperty('srv_name') or li.getLabel(), li.getProperty('setting_id'))
                else:
                    self.play_media_item(li)
        except Exception as e:
            xbmc.log(f'[RyuStream] menu click failed control={controlId}: {e}', xbmc.LOGERROR)
            xbmcgui.Dialog().notification('Menu Error', str(e)[:60], xbmcgui.NOTIFICATION_ERROR, 4000)
    def onAction(self, action):
        action_id = action.getId()
        if action_id in (101, 108, 117) and self.getFocusId() in (5001, 5002, 5003):
            self.open_home_item_context(self.getFocusId())
            return
        if action_id in (10, 13, 92, 110, 122) or action.getButtonCode() in (27, 61467, 61448):
            self.close()
class FullscreenStreamPickerDialog(xbmcgui.WindowDialog):
    def __init__(self, title, backdrop, counts, streams, source_counts, external_status, total_found, all_streams=None, cache_summary=None, can_search_external=False, *args, **kwargs):
        self.can_search_external = can_search_external
        super().__init__()
        self.streams = streams
        self.source_counts = source_counts
        self.external_status = external_status
        self.total_found = total_found
        self.cache_summary = cache_summary or {'checked': [], 'errors': [], 'hits': 0}
        self.provider_colors = {'RD': 'FF10E6BC', 'AD': 'FF65D98A', 'TB': 'FF65B8FF', 'PM': 'FFFFC857'}
        self.selected_index = -1
        self.screen_w = xbmcgui.getScreenWidth()
        self.screen_h = xbmcgui.getScreenHeight()
        self.sx = self.screen_w / 1920.0
        self.sy = self.screen_h / 1080.0
        poster_x = int(34 * self.sx)
        poster_y = int(102 * self.sy)
        poster_w = int(468 * self.sx)
        poster_h = int(690 * self.sy)
        right_gap = int(28 * self.sx)
        self.list_x = poster_x + poster_w + right_gap
        self.list_y = int(166 * self.sy)
        self.list_w = max(int(600 * self.sx), self.screen_w - self.list_x - int(24 * self.sx))
        self.list_h = int(821 * self.sy)
        self.item_h = int(70 * self.sy)
        self.item_space = int(3 * self.sy)
        self.row_pitch = self.item_h + self.item_space
        visible_rows = max(2, int(self.list_h // max(1, self.row_pitch)))
        self.visible_rows = visible_rows
        self.viewport_start = 0
        self.page_step = max(1, self.visible_rows - 1)
        self.last_page_action = 0.0
        white_tex = os.path.join(ADDON_PATH, 'resources', 'skins', 'Default', 'media', 'white.png')
        poster_art = (kwargs.get('poster') or kwargs.get('thumb') or '').strip()
        _art_tid = ''
        _art_mtype = 'tv'
        try:
            _sys_argv = ' '.join(getattr(sys, 'argv', []) or [])
            _mt = re.search(r'[?&]tmdb_id=(\d+)', _sys_argv)
            _mm = re.search(r'[?&]media_type=([a-zA-Z]+)', _sys_argv)
            if _mm:
                _art_mtype = _mm.group(1).lower()
            _art_tid = (_mt.group(1) if _mt else '') or (ADDON.getSetting('next_episode_pending_tmdb_id') or '').strip()
            if not poster_art and _art_tid:
                for _ck in (
                    f'tmdb_poster_{_art_mtype}_{_art_tid}',
                    f'tmdb_tv_poster_{_art_tid}',
                    f'tmdb_movie_poster_{_art_tid}',
                ):
                    if 'get_cache' in globals():
                        _cached_p = get_cache(_ck)
                        if isinstance(_cached_p, str) and _cached_p.startswith('http'):
                            poster_art = _cached_p
                            break
                if not poster_art:
                    for _fn_name in ('fetch_tmdb_details', 'get_tmdb_details', 'tmdb_details'):
                        _fn = globals().get(_fn_name)
                        if callable(_fn):
                            try:
                                _det = _fn(_art_tid, _art_mtype) or {}
                            except TypeError:
                                _det = _fn(_art_tid) or {}
                            if isinstance(_det, dict):
                                _pp = str(_det.get('poster_path') or '').strip()
                                if _pp:
                                    poster_art = _pp if _pp.startswith('http') else ('https://image.tmdb.org/t/p/w500' + (_pp if _pp.startswith('/') else '/' + _pp))
                                    break
                if not poster_art and _art_mtype == 'tv' and 'fetch_tmdb_season' in globals():
                    _s_argv = re.search(r'[?&]season=(\d+)', _sys_argv)
                    _s_num = int(_s_argv.group(1)) if _s_argv else 1
                    _sd = fetch_tmdb_season(_art_tid, _s_num) or {}
                    if isinstance(_sd, dict):
                        _sp = str(_sd.get('poster_path') or '').strip()
                        if _sp:
                            poster_art = _sp if _sp.startswith('http') else ('https://image.tmdb.org/t/p/w500' + (_sp if _sp.startswith('/') else '/' + _sp))
        except Exception:
            pass
        if not poster_art:
            poster_art = (
                xbmc.getInfoLabel('ListItem.Art(poster)')
                or xbmc.getInfoLabel('ListItem.Art(thumb)')
                or backdrop
                or white_tex
            )
        try:
            xbmc.log(f'[RyuStream][DBG] picker art tid={_art_tid!r} mtype={_art_mtype!r} poster={poster_art!r}', xbmc.LOGINFO)
        except Exception:
            pass
        # Keep focus off the native ControlList; it otherwise applies its own page movement
        # in addition to the explicit one-item navigation handled below.
        self.navigation_trap = xbmcgui.ControlButton(
            0, 0, 2, 2, '', '', '', 0, 0, 0, 'font13',
            '0x00000000', '0x00000000', 0, '0x00000000', '0x00000000'
        )
        self.addControl(self.navigation_trap)
        self.addControl(xbmcgui.ControlImage(0, 0, self.screen_w, self.screen_h, backdrop or white_tex))
        self.addControl(xbmcgui.ControlImage(0, 0, self.screen_w, self.screen_h, white_tex, colorDiffuse='B807111E'))
        self.addControl(xbmcgui.ControlImage(0, 0, self.screen_w, int(155 * self.sy), white_tex, colorDiffuse='E607111E'))
        summary_x = self.list_x
        summary_w = self.list_w
        self.addControl(xbmcgui.ControlImage(
            poster_x - int(6 * self.sx), poster_y - int(6 * self.sy),
            poster_w + int(12 * self.sx), poster_h + int(76 * self.sy),
            white_tex, colorDiffuse='CC0D1B2A'
        ))
        self.addControl(xbmcgui.ControlImage(
            poster_x, poster_y, poster_w, poster_h,
            poster_art, aspectRatio=0
        ))
        self.addControl(xbmcgui.ControlLabel(
            poster_x, poster_y + poster_h + int(10 * self.sy), poster_w, int(52 * self.sy),
            f'[B]{title}[/B]', font='font14', textColor='FFFFFFFF', alignment=2
        ))
        _ep_hdr = ''
        _tid_p = ''
        _s_p = ''
        _e_p = ''
        try:
            _tid_p = (ADDON.getSetting('next_episode_pending_tmdb_id') or '').strip()
            _s_p = (ADDON.getSetting('next_episode_pending_season') or '').strip()
            _e_p = (ADDON.getSetting('next_episode_pending_episode') or '').strip()
            _t_p = (ADDON.getSetting('next_episode_pending_title') or '').strip()
            _t_low = str(title or '').lower()
            _match_t = (not _t_p) or (_t_p.lower() in _t_low) or (_t_low in _t_p.lower())
            if _s_p.isdigit() and _e_p.isdigit() and _match_t:
                _s_i, _e_i = int(_s_p), int(_e_p)
                _ep_name = ''
                if _tid_p and 'fetch_tmdb_season' in globals():
                    _sd = fetch_tmdb_season(_tid_p, _s_i) or {}
                    for _row in (_sd.get('episodes') or []):
                        if isinstance(_row, dict) and int(_row.get('episode_number') or -1) == _e_i:
                            _ep_name = str(_row.get('name') or '').strip()
                            break
                _ep_hdr = f'S{_s_i:02d}E{_e_i:02d}' + (f' - {_ep_name}' if _ep_name else '')
        except Exception:
            _ep_hdr = ''
        if not _ep_hdr:
            try:
                _sys_argv = ' '.join(getattr(sys, 'argv', []) or [])
                _m_s = re.search(r'[?&]season=(\d+)', _sys_argv)
                _m_e = re.search(r'[?&]episode=(\d+)', _sys_argv)
                _m_t = re.search(r'[?&]tmdb_id=(\d+)', _sys_argv)
                if _m_s and _m_e:
                    _s_i, _e_i = int(_m_s.group(1)), int(_m_e.group(1))
                    _ep_name = ''
                    if _m_t and 'fetch_tmdb_season' in globals():
                        _sd = fetch_tmdb_season(_m_t.group(1), _s_i) or {}
                        for _row in (_sd.get('episodes') or []):
                            if isinstance(_row, dict) and int(_row.get('episode_number') or -1) == _e_i:
                                _ep_name = str(_row.get('name') or '').strip()
                                break
                    _ep_hdr = f'S{_s_i:02d}E{_e_i:02d}' + (f' - {_ep_name}' if _ep_name else '')
            except Exception:
                pass
        _hdr_text = f'[B]{title}[/B]' + (f'[CR][COLOR FF10E6BC]{_ep_hdr}[/COLOR]' if _ep_hdr else '')
        try:
            xbmc.log(f'[RyuStream][DBG] picker hdr={_hdr_text!r} tid_p={_tid_p!r} s_p={_s_p!r} e_p={_e_p!r}', xbmc.LOGINFO)
        except Exception:
            pass
        self.addControl(xbmcgui.ControlLabel(
            int(28 * self.sx), int(25 * self.sy), max(int(200 * self.sx), summary_x - int(48 * self.sx)), int(104 * self.sy),
            _hdr_text, font='font16', textColor='FFFFFFFF'
        ))
        self.list_control = xbmcgui.ControlList(
            self.list_x, self.list_y, self.list_w, self.list_h,
            'font10', '0xFFE2E8F0', '', '', '0xFFFFC857',
            0, 0, int(8 * self.sx), 0, self.item_h, self.item_space, 4
        )
        self.addControl(self.list_control)
        self.focus_band = xbmcgui.ControlImage(self.list_x, self.list_y, self.list_w, self.item_h, white_tex, colorDiffuse='3310E6BC')
        self.focus_top = xbmcgui.ControlImage(self.list_x, self.list_y, self.list_w, max(3, int(4 * self.sy)), white_tex, colorDiffuse='FFFFC857')
        self.focus_bottom = xbmcgui.ControlImage(self.list_x, self.list_y + self.item_h - max(3, int(4 * self.sy)), self.list_w, max(3, int(4 * self.sy)), white_tex, colorDiffuse='FFFFC857')
        self.addControl(self.focus_band)
        self.addControl(self.focus_top)
        self.addControl(self.focus_bottom)
        self.list_items = []
        for stream in streams:
            if stream.get('source_type') == 'Action':
                btn_lbl = '[B][COLOR FFFF8C00]>> EXT SCRAPERS[/COLOR]  [COLOR FFFFE066][CocoScrapers][/COLOR][/B]'
                self.list_items.append(xbmcgui.ListItem(label=btn_lbl))
                continue
            source_tags = {'internal': [], 'external': [], 'other': []}
            for source in stream.get('sources', []):
                source_text = str(source)
                lowered_source = source_text.lower()
                if lowered_source.startswith('internal /'):
                    source_tags['internal'].append(f'[COLOR FF10E6BC][B]{source_text.upper()}[/B][/COLOR]')
                elif lowered_source.startswith('external /'):
                    source_tags['external'].append(f'[COLOR FFFC9A45][B]{source_text.upper()}[/B][/COLOR]')
                else:
                    source_tags['other'].append(f'[COLOR FFCBD5E1][B]{source_text.upper()}[/B][/COLOR]')
            stream_name = str(stream.get('name') or stream.get('label') or 'Stream').replace('\n', ' | ')
            stream_name = ''.join(char for char in stream_name if ord(char) < 0x10000 and not 0xE000 <= ord(char) <= 0xF8FF and char.isprintable())
            stream_name = re.sub(r'\s+', ' ', stream_name).strip()[:95]
            quality = stream_quality_bucket(stream) or 'SD'
            quality_color = {'4K': 'FFBE8CFF', '1080p': 'FFFFC857', '720p': 'FF65D98A'}.get(quality, 'FFCBD5E1')
            quality_tag = f'[COLOR {quality_color}][B]{quality.upper()}[/B][/COLOR]'
            internal_text = ' / '.join(source_tags['internal'])
            external_text = ' / '.join(source_tags['external'])
            other_text = ' / '.join(source_tags['other'])
            source_text = internal_text or external_text or other_text or '[COLOR FFCBD5E1]SCRAPER / UNKNOWN[/COLOR]'
            provider = str(stream.get('debrid_provider') or '')
            provider_color = self.provider_colors.get(provider, 'FFCBD5E1')
            provider_tag = f'  |  [COLOR {provider_color}][B][{provider}][/B][/COLOR]' if provider else ''
            cache_hits = stream.get('server_cached_by', [])
            cache_state = stream.get('cache_status', 'UNCACHED')
            cache_color = 'FF65D98A' if cache_state == 'CACHED' else 'FFFFC857'
            cache_tag = f'  |  [COLOR {cache_color}][B]{cache_state}[/B][/COLOR]'
            size, container, video, hdr, audio, channels = stream_detail_fields(stream)
            line1 = f'{quality_tag}  |  {source_text}{cache_tag}{provider_tag}'
            line2 = f'SIZE: {size}  |  FILE: {container}  |  VIDEO: {video}  |  HDR: {hdr}'
            line3 = f'AUDIO: {audio}  |  CHANNELS: {channels}  |  {stream_name}'
            label = f'{line1}[CR]{line2}[CR]{line3}'
            item = xbmcgui.ListItem(label=label[:500])
            self.list_items.append(item)
        self.list_control.addItems(self.list_items)
        footer_y = int(985 * self.sy)
        self.addControl(xbmcgui.ControlLabel(self.list_x, footer_y, self.screen_w - int(560 * self.sx), int(38 * self.sy), 'UP / DOWN browse   |   PAGE UP / DOWN next result   |   ENTER select   |   BACK cancel', font='font12', textColor='FFCBD5E1', alignment=2))
        self.page_label = xbmcgui.ControlLabel(self.screen_w - int(470 * self.sx), footer_y, int(400 * self.sx), int(38 * self.sy), '', font='font12', textColor='FF10E6BC', alignment=1)
        self.addControl(self.page_label)
        self.summary_panel = xbmcgui.ControlImage(summary_x, int(10 * self.sy), summary_w, int(145 * self.sy), white_tex, colorDiffuse='E607111E')
        self.addControl(self.summary_panel)
        
        src_q = quality_counts_by_source(all_streams if all_streams is not None else streams)
        ext_summary = (
            "[COLOR FFFC9A45]EXTERNAL unavailable[/COLOR]"
            if external_status == 'unavailable'
            else f"[COLOR FFFC9A45]EXTERNAL 4K:{src_q['External']['4K']} 1080p:{src_q['External']['1080p']} 720p:{src_q['External']['720p']}[/COLOR]"
        )
        self.source_summary = xbmcgui.ControlLabel(
            summary_x + int(14 * self.sx), int(16 * self.sy), summary_w - int(28 * self.sx), int(78 * self.sy),
            f"[COLOR FF10E6BC]INTERNAL  4K:{src_q['Internal']['4K']}  1080p:{src_q['Internal']['1080p']}  720p:{src_q['Internal']['720p']}[/COLOR][CR]{ext_summary}",
            font='font13', textColor='FFFFFFFF', alignment=0
        )
        provider_status = self.cache_summary.get('providers', {})
        cache_items = all_streams if all_streams is not None else streams
        provider_labels = {'AD': 'AllDebrid', 'RD': 'Real-Debrid', 'TB': 'TorBox', 'PM': 'Premiumize'}
        cache_parts = []
        for badge, name in provider_labels.items():
            provider_rows = [item for item in cache_items if item.get('debrid_provider') == badge]
            if provider_rows:
                cached_count = sum(1 for item in provider_rows if item.get('cache_status') == 'CACHED')
                cache_parts.append(f'{badge} CACHED {cached_count}/{len(provider_rows)}')
        cache_counts_text = ''
        self.total_summary = xbmcgui.ControlLabel(
            summary_x + int(14 * self.sx), int(94 * self.sy), summary_w - int(28 * self.sx), int(58 * self.sy),
            f"[B]TOTAL {total_found}[/B]   |   4K {counts['4K']}   |   1080p {counts['1080p']}   |   720p {counts['720p']}",
            font='font12', textColor='FFFFFFFF', alignment=0
        )
        self.resolve_status = xbmcgui.ControlLabel(
            summary_x + int(14 * self.sx), int(126 * self.sy), summary_w - int(28 * self.sx), int(38 * self.sy),
            '', font='font12', textColor='FF10E6BC', alignment=0
        )
        self.addControl(self.source_summary)
        self.addControl(self.total_summary)
        self.addControl(self.resolve_status)

    def show_resolving(self):
        """Turn the picker into a compact status view while resolving the selected row."""
        for control in (self.list_control, self.focus_band, self.focus_top, self.focus_bottom, self.page_label):
            try:
                control.setVisible(False)
            except Exception:
                pass
        self.resolve_status.setVisible(True)
        self.update_resolve_status('Resolving selected source...')

    def update_resolve_status(self, label):
        try:
            self.resolve_status.setLabel(f'[B]CURRENT SOURCE[/B]  {label}')
        except Exception:
            pass

    def onInit(self):
        if self.list_items:
            self.list_control.selectItem(0)
        self.setFocus(self.navigation_trap)
        self._update_focus_band()
        self._update_page_label()
        xbmc.log(f'[RyuStream] fullscreen ControlList ready items={len(self.list_items)} focus={self.list_control.getSelectedPosition()} screen={self.screen_w}x{self.screen_h} internal={self.source_counts["Internal"]} external={self.external_status} total={self.total_found}', xbmc.LOGINFO)

    def onClick(self, control_id):
        self._select_current()

    def _select_current(self):
        index = self.list_control.getSelectedPosition()
        if 0 <= index < len(self.streams):
            xbmc.log(f'[RyuStream] stream selected index={index}', xbmc.LOGINFO)
            self.selected_index = index
            self.close()

    def _update_page_label(self):
        index = max(0, self.list_control.getSelectedPosition())
        self.page_label.setLabel(f'Item {min(len(self.streams), index + 1)} / {len(self.streams)}')

    def _calc_viewport_4rows(self, target):
        vis = max(1, int(getattr(self, "visible_rows", 1) or 1))
        total = len(getattr(self, "streams", []) or [])
        max_vp = max(0, total - vis)
        vp = max(0, min(max_vp, int(getattr(self, "viewport_start", 0) or 0)))

        # ขยับลงมาถึงแถวที่ 4 (offset >= 4) แล้วดึงหน้าต่างขึ้นทีละขั้น
        step_down = min(4, max(1, vis - 1))

        if target < vp:
            vp = target
        elif target - vp >= step_down:
            vp = target - step_down

        return max(0, min(max_vp, vp))

    def _apply_focus_visuals(self, index):
        vis = max(1, int(getattr(self, "visible_rows", 1) or 1))
        vp = int(getattr(self, "viewport_start", 0) or 0)
        row = max(0, min(vis - 1, index - vp))
        row_y = self.list_y + row * self.row_pitch
        self.focus_band.setPosition(self.list_x, row_y)
        self.focus_top.setPosition(self.list_x, row_y)
        self.focus_bottom.setPosition(self.list_x, row_y + self.item_h - max(3, int(4 * self.sy)))

    def _move_selection(self, delta):
        if not self.streams:
            return
        total = len(self.streams)
        current = int(getattr(self, "_logical_index", -1))
        if current < 0:
            pos = self.list_control.getSelectedPosition()
            current = pos if pos >= 0 else 0
        current = max(0, min(total - 1, current))

        target = max(0, min(total - 1, current + delta))
        self._logical_index = target

        prev_vp = int(getattr(self, "viewport_start", 0) or 0)
        new_vp = self._calc_viewport_4rows(target)
        self.viewport_start = new_vp

        try:
            self.setFocus(self.list_control)
        except Exception:
            pass

        # ขยับมุมมอง ControlList ตามการเปลี่ยนแปลงของ viewport_start โดยไม่ทำให้ index คลาดเคลื่อน
        if new_vp > prev_vp:
            try:
                jump_idx = min(total - 1, new_vp + max(0, int(getattr(self, "visible_rows", 1) or 1)) - 1)
                self.list_control.selectItem(jump_idx)
            except Exception:
                pass
        elif new_vp < prev_vp:
            try:
                self.list_control.selectItem(new_vp)
            except Exception:
                pass

        try:
            self.list_control.selectItem(target)
        except Exception:
            pass

        self._apply_focus_visuals(target)
        self._update_page_label()
        xbmc.log(
            f"[RyuStream] stream navigation delta={delta} target={target} actual={self.list_control.getSelectedPosition()} vp={self.viewport_start} vis={self.visible_rows}",
            xbmc.LOGINFO,
        )

    def _update_focus_band(self):
        index = int(getattr(self, "_logical_index", -1))
        if index < 0:
            pos = self.list_control.getSelectedPosition()
            index = pos if pos >= 0 else 0
        self.viewport_start = self._calc_viewport_4rows(index)
        self._apply_focus_visuals(index)

    def onAction(self, action):
        action_id = action.getId()
        button_code = action.getButtonCode()
        xbmc.log(f'[RyuStream] picker action id={action_id} button={button_code}', xbmc.LOGDEBUG)
        if action_id == 7:
            self._select_current()
        elif action_id == 3:
            self._move_selection(-1)
        elif action_id == 4:
            self._move_selection(1)
        elif action_id == 5 or button_code == 33:
            now = time.monotonic()
            if now - self.last_page_action >= 0.12:
                self.last_page_action = now
                self._move_selection(-self.page_step)
        elif action_id == 6 or button_code == 34:
            now = time.monotonic()
            if now - self.last_page_action >= 0.12:
                self.last_page_action = now
                self._move_selection(self.page_step)
        elif action_id in (10, 13, 92, 110, 122) or action.getButtonCode() in (27, 61467, 61448):
            self.selected_index = -1
            self.close()

    def choose(self):
        self.doModal()
        return self.selected_index


def manage_external_scraper():
    """Open CocoScrapers in Kodi and confirm when its module has been installed."""
    addon_xml = 'special://home/addons/script.module.cocoscrapers/addon.xml'
    installed = xbmcvfs.exists(addon_xml)
    enabled = ADDON.getSettingBool('enable_external_scraper')
    if installed:
        ADDON.setSettingBool('enable_external_scraper', True)
        message = (
            'Add external scraper complete. CocoScrapers is installed and enabled.'
            if not enabled else 'CocoScrapers is already installed and enabled.'
        )
        xbmcgui.Dialog().ok('External Scraper', message)
        return
    repo_xml = 'special://home/addons/repository.cocoscrapers/addon.xml'
    if not xbmcvfs.exists(repo_xml):
        xbmcgui.Dialog().ok(
            'CocoScrapers Repository missing',
            'Install the CocoScrapers Repository first. Then use Add / Check External Scraper again.'
        )
        return
    xbmcgui.Dialog().ok(
        'Install CocoScrapers',
        'Kodi will open the repository list.[CR]Choose CocoScrapers Repository > Program add-ons > CocoScrapers Module > Install.[CR][CR]Leave Kodi Add-ons open until RyuStream confirms installation.'
    )
    xbmc.executebuiltin('ActivateWindow(AddonBrowser,addons://repos/)')
    # Keep this plugin action alive while Kodi's add-on browser is used so we can
    # confirm the module install and turn on external scraping automatically.
    deadline = time.monotonic() + 300
    browser_seen = False
    inactive_since = None
    while time.monotonic() < deadline:
        if xbmcvfs.exists(addon_xml):
            xbmc.sleep(1200)
            if not xbmcvfs.exists(addon_xml):
                continue
            ADDON.setSettingBool('enable_external_scraper', True)
            xbmcgui.Dialog().ok('External Scraper', 'Add external scraper complete. CocoScrapers is installed and enabled.')
            return
        browser_active = bool(xbmc.getCondVisibility('Window.IsActive(AddonBrowser)'))
        if browser_active:
            browser_seen = True
            inactive_since = None
        elif browser_seen:
            inactive_since = inactive_since or time.monotonic()
            if time.monotonic() - inactive_since > 30:
                break
        xbmc.sleep(500)
    xbmcgui.Dialog().notification(
        'External Scraper',
        'CocoScrapers was not detected. Finish installing it, then press Add / Check again.',
        xbmcgui.NOTIFICATION_WARNING,
        5000
    )
# RYU_CORNER_POPUP_START
import xbmc as _ryu_xbmc, xbmcgui as _ryu_xbmcgui, xbmcaddon as _ryu_xbmcaddon

class NextEpisodeCornerPopup(_ryu_xbmcgui.WindowXMLDialog):
    def __init__(self, *args, **kwargs):
        self.confirmed = False
        self.msg_text = str(kwargs.pop('msg_text', 'Play next episode?'))
        self.art_thumb = str(kwargs.pop('thumb', '') or '')
        self.art_poster = str(kwargs.pop('poster', '') or '')
        self.art_fanart = str(kwargs.pop('fanart', '') or '')
        self.yes_label = str(kwargs.pop('yes_label', 'Play') or 'Play')
        self.no_label = str(kwargs.pop('no_label', 'Cancel') or 'Cancel')
        super().__init__(*args, **kwargs)

    def onInit(self):
        try:
            self.setProperty('thumb', self.art_thumb or self.art_poster)
            self.setProperty('poster', self.art_poster or self.art_thumb)
            self.setProperty('fanart', self.art_fanart or self.art_thumb)
        except Exception:
            pass
        _ryu_xbmc.log(f'[RyuStream][DBG] popup art thumb={self.art_thumb!r} poster={self.art_poster!r} fanart={self.art_fanart!r}', _ryu_xbmc.LOGINFO)
        for cid, img in ((3000, self.art_fanart or self.art_thumb), (3004, self.art_thumb or self.art_poster)):
            if img:
                try:
                    ctrl = self.getControl(cid)
                    if hasattr(ctrl, 'setImage'):
                        ctrl.setImage(img)
                        _ryu_xbmc.log(f'[RyuStream][DBG] popup setImage cid={cid} ok={img[:80]!r}', _ryu_xbmc.LOGINFO)
                except Exception:
                    pass
        try:
            _c3002 = self.getControl(3002)
            _c3002.setLabel(self.msg_text)
            _ryu_xbmc.log(f"[RyuStream][DBG] popup setLabel id=3002 lbl={self.msg_text!r}", _ryu_xbmc.LOGINFO)
        except Exception as _e3002:
            _ryu_xbmc.log(f"[RyuStream][DBG] popup setLabel ERR id=3002 err={_e3002!r}", _ryu_xbmc.LOGWARNING)
        for _cid, _lbl in ((3001, self.yes_label), (3003, self.no_label)):
            try:
                _c = self.getControl(_cid)
                _c.setLabel(_lbl)
                _ryu_xbmc.log(f"[RyuStream][DBG] popup setLabel id={_cid} lbl={_lbl!r}", _ryu_xbmc.LOGINFO)
            except Exception as _e:
                _ryu_xbmc.log(f"[RyuStream][DBG] popup setLabel ERR id={_cid} err={_e!r}", _ryu_xbmc.LOGWARNING)
        try:
            self.getControl(3003).setLabel(self.no_label)
        except Exception:
            pass
        try:
            self.setFocusId(3001)
        except Exception:
            pass

    def onClick(self, controlId):
        if controlId == 3001:
            self.confirmed = True
            self.close()
        elif controlId == 3003:
            self.confirmed = False
            self.close()

    def onAction(self, action):
        if action.getId() in (9, 10, 92, 110):
            self.confirmed = False
            self.close()

def ryu_show_next_ep_dialog(heading, line1, thumb='', poster='', fanart=''):
    addon_path = _ryu_xbmcaddon.Addon().getAddonInfo('path')
    text_out = (str(heading or '') + ' - ' + str(line1 or '')).strip(' -')
    try:
        if not _ryu_xbmc.Player().isPlayingVideo():
            return False
        try:
            _ryu_xbmc.executebuiltin('Dialog.Close(seekbar,true)')
            _ryu_xbmc.executebuiltin('Dialog.Close(videoosd,true)')
        except Exception:
            pass
        win = NextEpisodeCornerPopup(
            'ryu_next_ep_popup.xml', addon_path, 'Default', '1080i',
            msg_text=text_out, thumb=thumb, poster=poster, fanart=fanart,
            yes_label='Play', no_label='Cancel'
        )
        win.doModal()
        res = bool(win.confirmed) and bool(_ryu_xbmc.Player().isPlayingVideo())
        del win
        return res
    except Exception as e:
        _ryu_xbmc.log('RyuStream CornerPopup error: ' + str(e), _ryu_xbmc.LOGWARNING)
        return False
# RYU_CORNER_POPUP_END
# RYU_RESUME_POPUP_START
import threading as _ryu_threading, time as _ryu_time

class ResumeCornerPopup(_ryu_xbmcgui.WindowXMLDialog):
    def __init__(self, *args, **kwargs):
        self.confirmed = False
        self.base_msg = str(kwargs.pop('msg_text', 'Resume playback?'))
        self.timeout_sec = float(kwargs.pop('timeout_sec', 15.0))
        self._closed = False
        super().__init__(*args, **kwargs)

    def _set_countdown_label(self, sec_left):
        sec_int = max(0, int(sec_left))
        try:
            self.getControl(3002).setLabel(f"{self.base_msg}\nAuto start over in {sec_int}s")
        except Exception:
            pass

    def _auto_close_worker(self):
        deadline = _ryu_time.monotonic() + self.timeout_sec
        last_shown = None
        while not self._closed:
            now = _ryu_time.monotonic()
            rem = max(0.0, deadline - now)
            sec_int = int(rem + 0.999) if rem > 0 else 0
            if sec_int != last_shown:
                last_shown = sec_int
                self._set_countdown_label(sec_int)
            if rem <= 0.0:
                self._closed = True
                try:
                    self.confirmed = False
                    self.close()
                except Exception:
                    pass
                return
            _ryu_time.sleep(0.2)

    def onInit(self):
        self._set_countdown_label(int(self.timeout_sec))
        try:
            _art = getattr(self, 'thumb', '') or getattr(self, 'poster', '') or getattr(self, 'fanart', '') or ''
            if _art:
                self.setProperty('thumb', _art)
                try:
                    self.getControl(3004).setImage(_art)
                except Exception:
                    pass
        except Exception:
            pass
        try:
            self.setFocusId(3001)
        except Exception:
            pass
        try:
            t = _ryu_threading.Thread(target=self._auto_close_worker, daemon=True)
            t.start()
        except Exception:
            pass

    def onClick(self, controlId):
        self._closed = True
        if controlId == 3001:
            self.confirmed = True
            self.close()
        elif controlId == 3003:
            self.confirmed = False
            self.close()

    def onAction(self, action):
        if action.getId() in (9, 10, 92, 110):
            self._closed = True
            self.confirmed = False
            self.close()

def ryu_show_resume_dialog(msg_text, timeout_sec=15.0):
    addon_path = _ryu_xbmcaddon.Addon().getAddonInfo('path')
    try:
        win = ResumeCornerPopup('ryu_resume_popup.xml', addon_path, 'Default', '1080i', msg_text=msg_text, timeout_sec=timeout_sec)
        win.doModal()
        res = bool(win.confirmed)
        del win
        return res
    except Exception as e:
        _ryu_xbmc.log('RyuStream ResumePopup error: ' + str(e), _ryu_xbmc.LOGWARNING)
        return None
# RYU_RESUME_POPUP_END
# RYU_SUB_LABEL_HELPER_START
def _ryu_submaker_lang_code(*args, **kwargs):
    try:
        return _ryu_target_sub_lang()
    except Exception:
        return 'th'

def router():
    params = {}
    if len(sys.argv) > 2 and sys.argv[2]:
        params = dict(urllib.parse.parse_qsl(sys.argv[2].lstrip('?')))
    action = params.get('action')
    try:
        handle = int(sys.argv[1])
        xbmcplugin.endOfDirectory(handle, succeeded=True, cacheToDisc=False)
    except Exception:
        pass
    if action == 'play':
        media_type = str(params.get('media_type', 'tv')).strip() or 'tv'
        tmdb_id = str(params.get('tmdb_id', '')).strip()
        title = str(params.get('title', 'TV Show')).strip()
        try:
            season = int(params.get('season', '1'))
            episode = int(params.get('episode', '1'))
        except ValueError:
            season, episode = 1, 1
        xbmc.log(f'[RyuStream] top-level play route mt={media_type} tid={tmdb_id} s={season} e={episode}', xbmc.LOGINFO)
        if not tmdb_id:
            return
        try:
            li = xbmcgui.ListItem(label=title)
            li_type = 'episode' if media_type == 'tv' else media_type
            li.setProperty('tmdb_id', tmdb_id)
            li.setProperty('show_tmdb_id', tmdb_id)
            li.setProperty('media_type', li_type)
            li.setProperty('season_number', str(season))
            li.setProperty('episode_number', str(episode))
            li.setProperty('season', str(season))
            li.setProperty('episode', str(episode))
            li.setProperty('title', title)
            try:
                _art = {}
                _detail = fetch_tmdb(f"{'tv' if media_type in ('tv', 'episode') else 'movie'}/{tmdb_id}") or {}
                if _detail.get('poster_path'):
                    _poster = f"https://image.tmdb.org/t/p/w500{_detail['poster_path']}"
                    _art['poster'] = _poster
                    _art['thumb'] = _poster
                    li.setProperty('poster', _poster)
                if _detail.get('backdrop_path'):
                    _fanart = f"https://image.tmdb.org/t/p/original{_detail['backdrop_path']}"
                    _art['fanart'] = _fanart
                    li.setProperty('fanart', _fanart)
                if _art:
                    li.setArt(_art)
            except Exception as _art_exc:
                xbmc.log(f'[RyuStream] top-level play route art err={_art_exc!r}', xbmc.LOGWARNING)
            win = RyuHomeWindow('ryu_home.xml', ADDON_PATH, 'Default', '1080i')
            win.play_media_item(li, episode_override=(season, episode))
            del win
        except Exception as exc:
            xbmc.log(f'[RyuStream] top-level play route err={exc!r}', xbmc.LOGERROR)
        return
    if action == 'auth_alldebrid':
        authorize_service('alldebrid', 'AllDebrid', 'ad_apikey')
        return
    if action == 'auth_trakt':
        authorize_service('trakt', 'Trakt', 'trakt_token')
        return
    if action == 'auth_simkl':
        authorize_service('simkl', 'Simkl', 'simkl_token')
        return
    if action == 'auth_mdblist':
        authorize_service('mdblist', 'MDBList', 'mdblist_token')
        return
    if action == 'auth_wetrakr':
        authorize_service('wetrakr', 'WeTrakr', 'wetrakr_token')
        return
    if action == 'config_cocoscrapers':
        xbmc.executebuiltin('Dialog.Close(all,true)')
        xbmc.sleep(200)
        xbmc.executebuiltin('Addon.OpenSettings(script.module.cocoscrapers)')
        return
    if action == 'manage_external_scraper':
        manage_external_scraper()
        return
    if action == 'clear_resume_progress':
        clear_all_resume_progress()
        xbmcgui.Dialog().notification('RyuStream', 'Cleared local resume progress', xbmcgui.NOTIFICATION_INFO, 2500)
        sys.exit(0)

        ctype = params.get('type', 'all')
        if ctype in ('tmdb', 'all'):
            clear_db_cache(optimize=(ctype == 'all'))
        xbmcgui.Dialog().notification('RyuStream Cache', f'Cleared ({ctype})', xbmcgui.NOTIFICATION_INFO, 3000)
        return
    if action == "ask_next_episode":
        import time as _ryu_time
        tmdb_id = params.get("tmdb_id", "")
        title = params.get("title", "TV Show")
        try:
            season, episode = int(params.get("season", "1")), int(params.get("episode", "1"))
        except ValueError:
            return
        try:
            cur_playing = xbmc.Player().getPlayingFile() if xbmc.Player().isPlayingVideo() else ""
        except Exception:
            cur_playing = ""
        track_path = ADDON.getSetting("next_episode_track_path") or cur_playing or ""
        already_prompted = (ADDON.getSetting("next_episode_prompted_path") or "").strip().lower()
        prompted_ep = (ADDON.getSetting("next_episode_prompted_ep") or "").strip()
        cur_low = (cur_playing or track_path or "").strip().lower()
        cur_ep_key = f"{tmdb_id}:{season}:{episode}"
        if (cur_low and already_prompted == cur_low) or (cur_ep_key and prompted_ep == cur_ep_key):
            return
        if cur_low:
            ADDON.setSetting("next_episode_prompted_path", cur_low)
        if cur_ep_key:
            ADDON.setSetting("next_episode_prompted_ep", cur_ep_key)
        ADDON.setSetting("next_episode_last_prompt_ts", str(_ryu_time.time()))
        next_season, next_episode = RyuHomeWindow.get_next_episode(None, tmdb_id, season, episode)
        _thumb = _poster = _fanart = ''
        _resolved_title = (title or 'TV Show').strip()
        _tid_chk = str(tmdb_id or '').strip()
        _track_tid = (ADDON.getSetting("next_episode_track_tmdb_id") or "").strip()
        if _tid_chk and _track_tid and _track_tid != _tid_chk:
            ADDON.setSetting("next_episode_track_tmdb_id", _tid_chk)
            ADDON.setSetting("next_episode_track_season", str(season))
            ADDON.setSetting("next_episode_track_episode", str(episode))
            ADDON.setSetting("next_episode_track_title", (title or "TV Show").strip())
        _prev_pend_tid = (ADDON.getSetting("next_episode_pending_tmdb_id") or "").strip()
        if _prev_pend_tid and _tid_chk and _prev_pend_tid != _tid_chk:
            ADDON.setSetting("next_episode_pending", "false")
            ADDON.setSetting("next_episode_pending_tmdb_id", "")
            ADDON.setSetting("next_episode_pending_title", "")
            ADDON.setSetting("next_episode_pending_season", "")
            ADDON.setSetting("next_episode_pending_episode", "")
            ADDON.setSetting("next_episode_pending_source", "")
        try:
            _tid = _tid_chk
            if _tid:
                if 'fetch_tmdb_detail' in globals():
                    _show_info = fetch_tmdb_detail('tv', _tid) or {}
                    _tmdb_name = (_show_info.get('name') or _show_info.get('original_name') or '').strip()
                    if _tmdb_name:
                        _resolved_title = _tmdb_name
                    _p = _show_info.get('poster_path') or ''
                    _b = _show_info.get('backdrop_path') or ''
                    if _p:
                        _poster = _p if str(_p).startswith('http') else f'https://image.tmdb.org/t/p/w500{_p}'
                    if _b:
                        _fanart = _b if str(_b).startswith('http') else f'https://image.tmdb.org/t/p/w1280{_b}'
                _ep_title = ''
                _ep_air = ''
                if 'fetch_tmdb_season' in globals():
                    _season_info = fetch_tmdb_season(_tid, int(next_season)) or {}
                    _eps = _season_info.get('episodes') or []
                    for _ep in _eps:
                        if int(_ep.get('episode_number') or -1) == int(next_episode):
                            _ep_title = str(_ep.get('name') or '').strip()
                            _ep_air = str(_ep.get('air_date') or '').strip()[:10]
                            _still = _ep.get('still_path') or ''
                            if _still:
                                _thumb = _still if str(_still).startswith('http') else f'https://image.tmdb.org/t/p/w780{_still}'
                            break
        except Exception as _art_e:
            xbmc.log(f'[RyuStream] next_ep art err={_art_e!r}', xbmc.LOGWARNING)
        _ep_meta = f'S{next_season:02d}E{next_episode:02d}'
        if _ep_title:
            _ep_meta += f' - {_ep_title}'
        xbmc.log(f'[RyuStream] ask_next_ep tid={tmdb_id} s={season} e={episode} -> {_ep_meta!r} show={_resolved_title!r} (raw={title!r})', xbmc.LOGINFO)
        confirmed = ryu_show_next_ep_dialog(
            f'Next Episode: S{next_season:02d}E{next_episode:02d}',
            f'{_resolved_title} | {_ep_meta}',
            thumb=_thumb or _poster, poster=_poster or _thumb, fanart=_fanart or _thumb
        )
        if not confirmed:
            ADDON.setSetting("next_episode_pending", "false")
            ADDON.setSetting("next_episode_pending_tmdb_id", "")
            ADDON.setSetting("next_episode_pending_title", "")
            ADDON.setSetting("next_episode_pending_season", "")
            ADDON.setSetting("next_episode_pending_episode", "")
            ADDON.setSetting("next_episode_pending_source", "")
            ADDON.setSetting("next_episode_track_path", "")
            return
        prev_source = track_path or cur_playing or ""
        ADDON.setSetting("next_episode_pending", "true")
        ADDON.setSetting("next_episode_pending_tmdb_id", str(tmdb_id))
        ADDON.setSetting("next_episode_pending_title", str(_resolved_title))
        ADDON.setSetting("next_episode_pending_season", str(next_season))
        ADDON.setSetting("next_episode_pending_episode", str(next_episode))
        ADDON.setSetting("next_episode_pending_source", str(prev_source))
        return

    win = RyuHomeWindow('ryu_home.xml', ADDON_PATH, 'Default', '1080i')
    win.doModal()
    del win
# === RYU_UNIVERSAL_LANG_MAP ===
_RYU_LANG_GROUPS = (
    ('th', ('th', 'tha', 'thai')),
    ('en', ('en', 'eng', 'english')),
    ('ja', ('ja', 'jpn', 'japanese')),
    ('ko', ('ko', 'kor', 'korean')),
    ('zh', ('zh', 'zho', 'chi', 'zht', 'zhs', 'chs', 'cht', 'chinese', 'mandarin', 'cantonese', 'yue')),
    ('ru', ('ru', 'rus', 'russian')),
    ('ar', ('ar', 'ara', 'arabic')),
    ('es', ('es', 'spa', 'spanish')),
    ('fr', ('fr', 'fra', 'fre', 'french')),
    ('de', ('de', 'deu', 'ger', 'german')),
    ('pt', ('pt', 'por', 'portuguese', 'pb', 'pob')),
    ('it', ('it', 'ita', 'italian')),
    ('nl', ('nl', 'nld', 'dut', 'dutch')),
    ('sv', ('sv', 'swe', 'swedish')),
    ('no', ('no', 'nob', 'nno', 'nor', 'norwegian')),
    ('da', ('da', 'dan', 'danish')),
    ('fi', ('fi', 'fin', 'finnish')),
    ('pl', ('pl', 'pol', 'polish')),
    ('cs', ('cs', 'ces', 'cze', 'czech')),
    ('hu', ('hu', 'hun', 'hungarian')),
    ('ro', ('ro', 'ron', 'rum', 'romanian')),
    ('el', ('el', 'ell', 'gre', 'greek')),
    ('he', ('he', 'heb', 'hebrew')),
    ('hi', ('hi', 'hin', 'hindi')),
    ('bn', ('bn', 'ben', 'bengali')),
    ('ta', ('ta', 'tam', 'tamil')),
    ('te', ('te', 'tel', 'telugu')),
    ('ml', ('ml', 'mal', 'malayalam')),
    ('mr', ('mr', 'mar', 'marathi')),
    ('ur', ('ur', 'urd', 'urdu')),
    ('fa', ('fa', 'fas', 'per', 'persian', 'farsi')),
    ('tr', ('tr', 'tur', 'turkish')),
    ('uk', ('uk', 'ukr', 'ukrainian')),
    ('bg', ('bg', 'bul', 'bulgarian')),
    ('hr', ('hr', 'hrv', 'croatian')),
    ('sr', ('sr', 'srp', 'serbian')),
    ('sk', ('sk', 'slk', 'slo', 'slovak')),
    ('sl', ('sl', 'slv', 'slovenian')),
    ('et', ('et', 'est', 'estonian')),
    ('lv', ('lv', 'lav', 'latvian')),
    ('lt', ('lt', 'lit', 'lithuanian')),
    ('id', ('id', 'ind', 'indonesian')),
    ('ms', ('ms', 'msa', 'may', 'malay')),
    ('vi', ('vi', 'vie', 'vietnamese')),
    ('tl', ('tl', 'tgl', 'fil', 'tagalog', 'filipino')),
    ('km', ('km', 'khm', 'khmer')),
    ('lo', ('lo', 'lao', 'laotian')),
    ('my', ('my', 'mya', 'bur', 'burmese')),
    ('ka', ('ka', 'kat', 'geo', 'georgian')),
    ('hy', ('hy', 'hye', 'arm', 'armenian')),
    ('az', ('az', 'aze', 'azerbaijani')),
    ('kk', ('kk', 'kaz', 'kazakh')),
    ('uz', ('uz', 'uzb', 'uzbek')),
    ('sw', ('sw', 'swa', 'swahili')),
    ('af', ('af', 'afr', 'afrikaans')),
)

_RYU_ALIAS_TO_CANON = {}
_RYU_CANON_TO_ALIASES = {}
for _canon, _grp in _RYU_LANG_GROUPS:
    _all = tuple(dict.fromkeys((_canon,) + _grp))
    _RYU_CANON_TO_ALIASES[_canon] = _all
    for _tok in _all:
        _RYU_ALIAS_TO_CANON[_tok] = _canon

_RYU_NUMERIC_MODE_MAP = {
    '0': 'off',
    '1': 'th',
    '2': 'en',
    '3': 'th+en',
    '4': 'ja',
    '5': 'ko',
    '6': 'zh',
    '7': 'es',
    '8': 'fr',
    '9': 'de',
    '10': 'pt',
    '11': 'ru',
    '12': 'ar',
    '13': 'vi',
    '14': 'id',
    '15': 'ms',
    '16': 'it',
    '17': 'nl',
    '18': 'tr',
    '19': 'hi',
    '20': 'uk',
    '21': 'pl',
    '22': 'sv',
    '23': 'no',
    '24': 'da',
    '25': 'fi',
}

def _ryu_settings_enum_map(setting_id='submaker_lang'):
    try:
        addon_dir = ADDON.getAddonInfo('path')
        xml_path = os.path.join(addon_dir, 'resources', 'settings.xml')
        if not os.path.isfile(xml_path):
            return {}
        import xml.etree.ElementTree as ET
        root = ET.parse(xml_path).getroot()
        for elem in root.iter('setting'):
            if elem.attrib.get('id') != setting_id:
                continue
            vals = elem.attrib.get('values', '')
            if not vals:
                continue
            out = {}
            for idx, part in enumerate(vals.split('|')):
                low = part.strip().lower()
                if not low:
                    continue
                for k, v in _RYU_ALIAS_TO_CANON.items():
                    if low == k or low.startswith(k + ' ') or low.startswith(k + '(') or k in low:
                        out[str(idx)] = v
                        break
            return out
    except Exception:
        return {}
    return {}

def _ryu_normalize_lang(val):
    raw = str(val or '').strip().lower()
    if not raw:
        return 'th'
    if raw in ('off', 'none', 'disabled', '0'):
        return 'off'
    if raw.isdigit():
        dyn = _ryu_settings_enum_map('submaker_lang')
        if raw in dyn:
            return dyn[raw]
        if raw in _RYU_NUMERIC_MODE_MAP:
            return _RYU_NUMERIC_MODE_MAP[raw]
    if '+' in raw:
        parts = [_ryu_normalize_lang(x) for x in raw.split('+') if x.strip()]
        return '+'.join(dict.fromkeys([p for p in parts if p]))
    base = re.split(r'[-_@]', raw)[0]
    return _RYU_ALIAS_TO_CANON.get(raw) or _RYU_ALIAS_TO_CANON.get(base) or base

def _ryu_lang_aliases(val):
    norm = _ryu_normalize_lang(val)
    if norm == 'off':
        return ()
    out = []
    for part in norm.split('+'):
        grp = _RYU_CANON_TO_ALIASES.get(part)
        if grp:
            out.extend(grp)
        elif part:
            out.append(part)
    return tuple(dict.fromkeys(out))


def _ryu_filter_sub_paths(sub_paths, target_lang=None, fallback_eng=False):
    if not sub_paths:
        return []
    raw_lang = (target_lang or _ryu_target_sub_lang() or 'th')
    norm_lang = _ryu_normalize_lang(raw_lang)
    aliases = _ryu_lang_aliases(norm_lang)
    cleaned = [str(x).strip() for x in sub_paths if x and str(x).strip()]
    if not cleaned:
        return []

    def _matches_aliases(path_str, alias_tuple):
        name = os.path.basename(path_str).lower()
        return any(
            re.search(rf'(?:^|[._\-]){re.escape(a)}(?:[._\-]|$)', name)
            for a in alias_tuple if a
        )

    matched = [x for x in cleaned if aliases and _matches_aliases(x, aliases)]
    if matched:
        return matched
    if fallback_eng and 'en' not in norm_lang.split('+'):
        en_matched = [x for x in cleaned if _matches_aliases(x, _ryu_lang_aliases('en'))]
        if en_matched:
            xbmc.log(f'[RyuStream] No subtitles matched target_lang={raw_lang} ({norm_lang}); using English fallback ({len(en_matched)} file(s)).', xbmc.LOGINFO)
            return en_matched
    xbmc.log(f'[RyuStream] No subtitles matched target_lang={raw_lang} ({norm_lang}); using raw fallback ({len(cleaned)} file(s)).', xbmc.LOGINFO)
    return cleaned

def _ryu_target_sub_lang():
    keys = (
        'subtitle_lang', 'sub_lang', 'preferred_subtitle_lang',
        'submaker_lang', 'subtitles_lang', 'subtitle_language',
        'sub_language', 'pref_sub_lang'
    )
    mapping = {
        'thai': 'th', 'th': 'th', 'tha': 'th',
        'english': 'en', 'en': 'en', 'eng': 'en',
        'japanese': 'ja', 'ja': 'ja', 'jpn': 'ja',
        'korean': 'ko', 'ko': 'ko', 'kor': 'ko',
        'chinese': 'zh', 'zh': 'zh', 'chi': 'zh', 'zho': 'zh',
        'portuguese': 'pt', 'pt': 'pt', 'por': 'pt',
    }
    for k in keys:
        try:
            raw = (ADDON.getSetting(k) or '').strip().lower()
            if raw:
                return mapping.get(raw, raw)
        except Exception:
            pass
    return 'th'


def _ryu_prepare_subtitles(sub_paths, target_lang=None):
    if not sub_paths:
        return []
    lang = (target_lang or _ryu_target_sub_lang() or 'th').strip().lower()
    aliases = _ryu_lang_aliases(lang)
    scored = []
    for idx, raw_path in enumerate(sub_paths):
        sp = str(raw_path or '').strip()
        if not sp:
            continue
        low_name = os.path.basename(sp).lower()
        _ext_tokens = ('.srt', '.ass', '.ssa', '.vtt', '.sub')
        matched = any(
            (
                f'.{a}.' in low_name or f'_{a}.' in low_name or f'-{a}.' in low_name
                or f'_{a}_' in low_name or f'-{a}-' in low_name
                or any(low_name.endswith(f'{sep}{a}{ext}') for sep in ('.', '_', '-') for ext in _ext_tokens)
                or any(f'{sep}{a}-' in low_name or f'{sep}{a}_' in low_name for sep in ('.', '_', '-'))
            )
            for a in aliases if a
        )
        out_path = sp
        if matched and os.path.isfile(sp):
            root, ext = os.path.splitext(sp)
            if f'.{lang}' not in os.path.basename(root).lower():
                renamed = f"{root}.{lang}{ext}"
                try:
                    if not os.path.exists(renamed):
                        shutil.copy2(sp, renamed)
                    out_path = renamed
                except Exception:
                    out_path = sp
        rank = 0 if matched else 1
        scored.append((rank, idx, out_path))
    scored.sort(key=lambda item: (item[0], item[1]))
    return [item[2] for item in scored]


if __name__ == '__main__':
    router()





