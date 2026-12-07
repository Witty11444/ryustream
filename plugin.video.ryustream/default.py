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
TRAKT_CLIENT_ID = "JDrHMM-AU-1msykJqheYXyVFoTJk6XJHXbAN2RDj70s"
SIMKL_CLIENT_ID = "39e8640b6f1a60aaf60f3f3313475e830517badab8048a4e52ff2d10deb2b9b0"
WETRAKR_CLIENT_ID = "8ac53de31ef0beb3aeaad25bd23cf7e6ce6ffee20869cb0f0cb65de8ae034da8"
MDBLIST_OAUTH_DEVICE_URL = 'https://api.mdblist.com/oauth/device-authorization/'
MDBLIST_OAUTH_TOKEN_URL = 'https://api.mdblist.com/oauth/token/'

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
        client_id = ADDON.getSetting('mdblist_client_id').strip()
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

def get_submaker_subtitles(manifest_url, media_type, imdb_id, season=1, episode=1, release_name='', size_bytes=None, video_hash=''):
    """Download subtitle files from a configured Stremio subtitle manifest."""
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
        response = SESSION.get(url, params=params, timeout=12)
        response.raise_for_status()
        subtitles = response.json().get('subtitles', [])
    except Exception as exc:
        xbmc.log(f'[RyuStream] SubMaker lookup failed: {exc}', xbmc.LOGWARNING)
        return []

    subtitle_paths = []
    temp_dir = xbmcvfs.translatePath('special://temp')
    for index, subtitle in enumerate(subtitles[:6]):
        subtitle_url = str(subtitle.get('url') or '')
        sub_parts = urllib.parse.urlsplit(subtitle_url)
        if sub_parts.scheme not in ('http', 'https') or not sub_parts.netloc:
            continue
        fmt = str(subtitle.get('format') or 'srt').lower()
        ext = fmt if fmt in ('srt', 'ass', 'ssa', 'vtt', 'sub') else 'srt'
        target = os.path.join(temp_dir, f'ryustream_submaker_{index}.{ext}')
        try:
            sub_response = SESSION.get(subtitle_url, timeout=20)
            sub_response.raise_for_status()
            content = sub_response.content
            if not content or len(content) > 8 * 1024 * 1024:
                continue
            file_handle = xbmcvfs.File(target, 'wb')
            file_handle.write(content)
            file_handle.close()
            subtitle_paths.append(target)
        except Exception as exc:
            xbmc.log(f'[RyuStream] SubMaker subtitle download failed: {exc}', xbmc.LOGWARNING)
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

def get_local_watched_tmdb_ids(media_type):
    if media_type not in ('movie', 'tv'):
        return set()
    init_db()
    with DB_LOCK:
        conn = sqlite3.connect(DB_PATH, timeout=15)
        rows = conn.execute('SELECT tmdb_id FROM watched_history WHERE media_type = ?', (media_type,)).fetchall()
        conn.close()
    return {str(row[0]) for row in rows if row and row[0]}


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
                    'trakt-api-key': ADDON.getSetting('trakt_client_id').strip() or TRAKT_CLIENT_ID,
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

def set_video_info(li, title, year=0, rating=0.0, plot='', watched=False):
    if watched:
        li.setProperty('is_watched', 'true')
    try:
        tag = li.getVideoInfoTag()
        tag.setTitle(title)
        if year:
            tag.setYear(int(year))
        if rating:
            tag.setRating(float(rating))
        if plot:
            tag.setPlot(plot)
        if watched:
            tag.setPlaycount(1)
        return
    except Exception:
        pass
    info = {'title': title}
    if year:
        info['year'] = int(year)
    if rating:
        info['rating'] = float(rating)
    if plot:
        info['plot'] = plot
    if watched:
        info['playcount'] = 1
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
        res = SESSION.get(url, params=params, timeout=10)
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
        res = SESSION.get(url, params={'api_key': tmdb_key, 'language': 'en-US'}, timeout=10)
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
        response = SESSION.get(url, params={'api_key': tmdb_key, 'language': 'en-US'}, timeout=10)
        if response.ok:
            data = response.json()
            if isinstance(data, dict) and isinstance(data.get('episodes'), list):
                set_cache(cache_key, data)
                return data
    except Exception as exc:
        xbmc.log(f'[RyuStream] TMDb season lookup failed: {exc}', xbmc.LOGDEBUG)
    return None


def rd_api_request(method, endpoint, **kwargs):
    """Try RedLight's alternate Real-Debrid host when the API host returns HTTP 451."""
    api_bases = (
        'https://api.real-debrid.com/rest/1.0',
        'https://app.real-debrid.com/rest/1.0',
    )
    response = None
    for index, base in enumerate(api_bases):
        response = SESSION.request(method, f'{base}/{endpoint.lstrip("/")}', **kwargs)
        if response.status_code != 451 or index == len(api_bases) - 1:
            return response
        xbmc.log('[RyuStream] Real-Debrid API host returned 451; retrying app.real-debrid.com', xbmc.LOGWARNING)
    return response


class FullscreenSeasonPickerDialog(xbmcgui.WindowDialog):
    """Show seasons as a horizontally navigable full-screen row of cards."""
    def __init__(self, title, backdrop, seasons):
        super().__init__()
        self.seasons = seasons
        self.selected_index = -1
        self.cursor_index = 0
        self.viewport_start = 0
        self.screen_w = xbmcgui.getScreenWidth()
        self.screen_h = xbmcgui.getScreenHeight()
        self.sx, self.sy = self.screen_w / 1920.0, self.screen_h / 1080.0
        white_tex = os.path.join(ADDON_PATH, 'resources', 'skins', 'Default', 'media', 'white.png')
        self.addControl(xbmcgui.ControlImage(0, 0, self.screen_w, self.screen_h, backdrop or white_tex))
        self.addControl(xbmcgui.ControlImage(0, 0, self.screen_w, self.screen_h, white_tex, colorDiffuse='D907111E'))
        self.addControl(xbmcgui.ControlImage(0, 0, self.screen_w, int(150 * self.sy), white_tex, colorDiffuse='E607111E'))
        self.addControl(xbmcgui.ControlLabel(
            int(48 * self.sx), int(34 * self.sy), self.screen_w - int(96 * self.sx), int(58 * self.sy),
            f'[B]{title}[/B]', font='font16', textColor='FFFFFFFF'))
        self.addControl(xbmcgui.ControlLabel(
            int(48 * self.sx), int(104 * self.sy), self.screen_w - int(96 * self.sx), int(36 * self.sy),
            'LEFT / RIGHT to browse seasons   |   ENTER to select   |   BACK to cancel',
            font='font12', textColor='FF10E6BC'))

        self.visible_slots = min(len(seasons), max(3, min(7, int((self.screen_w - int(96 * self.sx)) / max(1, 310 * self.sx)))))
        self.card_w = min(int(310 * self.sx), int((self.screen_w - int(96 * self.sx)) / self.visible_slots))
        self.card_h = int(300 * self.sy)
        self.card_gap = int(14 * self.sx)
        row_w = self.visible_slots * self.card_w + (self.visible_slots - 1) * self.card_gap
        self.row_x = (self.screen_w - row_w) // 2
        self.row_y = (self.screen_h - self.card_h) // 2
        self.focus_band = xbmcgui.ControlImage(
            self.row_x, self.row_y, self.card_w, self.card_h, white_tex, colorDiffuse='5510E6BC')
        self.addControl(self.focus_band)
        self.card_backgrounds = []
        self.card_buttons = []
        self.card_labels = []
        for slot in range(self.visible_slots):
            x = self.row_x + slot * (self.card_w + self.card_gap)
            bg = xbmcgui.ControlImage(x, self.row_y, self.card_w, self.card_h, white_tex, colorDiffuse='AA07111E')
            self.card_backgrounds.append(bg)
            self.addControl(bg)
            button = xbmcgui.ControlButton(
                x, self.row_y, self.card_w, self.card_h, '', '', '', 0, 0, 0, 'font13',
                '0x00000000', '0x00000000', 0, '0x00000000', '0x00000000')
            self.card_buttons.append(button)
            self.addControl(button)
            label = xbmcgui.ControlLabel(
                x + int(12 * self.sx), self.row_y + int(28 * self.sy),
                self.card_w - int(24 * self.sx), self.card_h - int(56 * self.sy),
                '', font='font14', textColor='FFFFFFFF', alignment=2)
            self.card_labels.append(label)
            self.addControl(label)
        self.page_label = xbmcgui.ControlLabel(
            int(48 * self.sx), self.row_y + self.card_h + int(36 * self.sy),
            self.screen_w - int(96 * self.sx), int(38 * self.sy), '',
            font='font13', textColor='FF10E6BC', alignment=2)
        self.addControl(self.page_label)
        self._render_cards()

    def _render_cards(self):
        self.viewport_start = max(0, min(
            self.cursor_index - self.visible_slots // 2,
            len(self.seasons) - self.visible_slots))
        focused_slot = self.cursor_index - self.viewport_start
        self.focus_band.setPosition(
            self.row_x + focused_slot * (self.card_w + self.card_gap), self.row_y)
        for slot, label in enumerate(self.card_labels):
            season_index = self.viewport_start + slot
            if season_index >= len(self.seasons):
                label.setLabel('')
                continue
            row = self.seasons[season_index]
            season_no = int(row.get('season_number') or 0)
            season_name = row.get('name') or ('Specials' if season_no == 0 else f'Season {season_no}')
            episode_count = int(row.get('episode_count') or 0)
            label.setLabel(f'[B]SEASON {season_no:02d}[/B][CR][CR]{season_name}[CR][CR]{episode_count} EPISODES')
        self.page_label.setLabel(f'SEASON {self.cursor_index + 1} / {len(self.seasons)}')
        self.setFocus(self.card_buttons[focused_slot])

    def _move_selection(self, delta):
        target = max(0, min(len(self.seasons) - 1, self.cursor_index + delta))
        if target != self.cursor_index:
            self.cursor_index = target
            self._render_cards()

    def onClick(self, control_id):
        for slot, button in enumerate(self.card_buttons):
            if control_id == button.getId():
                self.selected_index = self.viewport_start + slot
                self.close()
                return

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


def select_fullscreen_season(title, backdrop, seasons):
    picker = FullscreenSeasonPickerDialog(title, backdrop, seasons)
    picker.doModal()
    selected = picker.selected_index
    del picker
    return selected


class FullscreenSeasonEpisodePicker(xbmcgui.WindowDialog):
    """Full-screen, scrollable season/episode list matching the stream picker."""
    def __init__(self, title, backdrop, rows):
        super().__init__()
        self.selected_index = -1
        self.screen_w = xbmcgui.getScreenWidth()
        self.screen_h = xbmcgui.getScreenHeight()
        sx, sy = self.screen_w / 1920.0, self.screen_h / 1080.0
        white_tex = os.path.join(ADDON_PATH, 'resources', 'skins', 'Default', 'media', 'white.png')
        self.addControl(xbmcgui.ControlImage(0, 0, self.screen_w, self.screen_h, backdrop or white_tex))
        self.addControl(xbmcgui.ControlImage(0, 0, self.screen_w, self.screen_h, white_tex, colorDiffuse='D907111E'))
        self.addControl(xbmcgui.ControlImage(0, 0, self.screen_w, int(150 * sy), white_tex, colorDiffuse='E607111E'))
        self.addControl(xbmcgui.ControlLabel(
            int(48 * sx), int(34 * sy), self.screen_w - int(96 * sx), int(58 * sy),
            f'[B]{title}[/B]', font='font16', textColor='FFFFFFFF'))
        self.addControl(xbmcgui.ControlLabel(
            int(50 * sx), int(104 * sy), self.screen_w - int(100 * sx), int(36 * sy),
            'Use UP / DOWN to browse   |   ENTER to select   |   BACK to cancel',
            font='font12', textColor='FF10E6BC'))
        x, y = int(48 * sx), int(165 * sy)
        w, h = self.screen_w - int(96 * sx), self.screen_h - int(235 * sy)
        self.list_control = xbmcgui.ControlList(
            x, y, w, h, 'font14', '0xFFE2E8F0', '', '', '0xFF10E6BC',
            0, 0, int(12 * sx), 0, int(70 * sy), int(5 * sy), 4)
        self.addControl(self.list_control)
        self.list_control.addItems([xbmcgui.ListItem(label=str(row)) for row in rows])
        self.setFocus(self.list_control)

    def onClick(self, control_id):
        if control_id == self.list_control.getId():
            self.selected_index = self.list_control.getSelectedPosition()
            self.close()

    def onAction(self, action):
        if action.getId() in (10, 13, 92, 110, 122, 27, 61467, 61448):
            self.close()


def select_fullscreen_row(title, backdrop, rows):
    picker = FullscreenSeasonEpisodePicker(title, backdrop, rows)
    picker.doModal()
    selected = picker.selected_index
    del picker
    return selected

def get_imdb_id(tmdb_id, media_type='movie'):
    tmdb_key = get_tmdb_key()
    url = f"https://" + f"api.themoviedb.org/3/{media_type}/{tmdb_id}/external_ids"
    try:
        res = SESSION.get(url, params={'api_key': tmdb_key}, timeout=8).json()
        return res.get('imdb_id', '')
    except Exception:
        return ''
def resolve_debrid_magnet(magnet_uri):
    ad_key = ADDON.getSetting('ad_apikey').strip() if ADDON.getSetting('enable_ad') != 'false' else ''
    rd_key = ADDON.getSetting('rd_apikey').strip() if ADDON.getSetting('enable_rd') != 'false' else ''
    pm_key = ADDON.getSetting('pm_apikey').strip() if ADDON.getSetting('enable_pm') != 'false' else ''
    tb_key = ADDON.getSetting('tb_apikey').strip() if ADDON.getSetting('enable_tb') != 'false' else ''

    # 2. Real-Debrid Resolver (แก้ไข Path เต็ม + เลือกไฟล์วิดีโอใหญ่สุดอัตโนมัติ)
    if rd_key:
        try:
            headers = {'Authorization': f'Bearer {rd_key}'}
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
            best_file = max(video_files, key=lambda f: int(f.get('bytes', 0) or 0))
            selection = rd_api_request('POST', f'torrents/selectFiles/{tid}', data={'files': str(best_file['id'])}, headers=headers, timeout=20)
            selection.raise_for_status()
            for _ in range(15):
                xbmc.sleep(1000)
                info_response = rd_api_request('GET', f'torrents/info/{tid}', headers=headers, timeout=20)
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
            else:
                xbmcgui.Dialog().notification('Real-Debrid', str(e)[:90] + ' - trying next provider', xbmcgui.NOTIFICATION_WARNING, 4500)

    # 1. AllDebrid Resolver (URL เต็มครบถ้วน)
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
            xbmcgui.Dialog().notification('AllDebrid Error', str(e)[:60], xbmcgui.NOTIFICATION_ERROR, 4000)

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
                info_response = SESSION.get(f'{tb_base}/torrents/mylist', params={'id': tid, 'bypass_cache': 'true'}, headers=tb_headers, timeout=10)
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
                xbmcgui.Dialog().notification('TorBox', 'HTTP 403 Forbidden - Check Token / User-Agent', xbmcgui.NOTIFICATION_WARNING, 4500)
            else:
                xbmcgui.Dialog().notification('TorBox', safe_error + ' - trying next provider', xbmcgui.NOTIFICATION_WARNING, 4500)

    return None

def search_internal_streams(imdb_id, media_type='movie', season=1, episode=1, quality_filter='All'):
    if not imdb_id:
        return list()
    strem_type = 'series' if media_type == 'tv' else 'movie'
    strem_id = f"{imdb_id}:{season}:{episode}" if media_type == 'tv' else imdb_id

    sources = list()
    scrapers = (
        ("Torrentio", "https://" + f"torrentio.strem.fun/stream/{strem_type}/{strem_id}.json"),
        ("MediaFusion", "https://mediafusion.elfhosted.com/stream/" + f"{strem_type}/{strem_id}.json")
    )

    for provider, url in scrapers:
        try:
            res = SESSION.get(url, headers={'User-Agent': 'Mozilla/5.0'}, timeout=8).json()
            for s in res.get('streams', list()):
                title_raw = s.get('title') or s.get('name') or 'Unknown Stream'
                info_hash = s.get('infoHash', '')
                if not info_hash:
                    continue

                clean_line = title_raw.replace('\n', ' | ')[:95]
                magnet = f"magnet:?xt=urn:btih:{info_hash}&dn={urllib.parse.quote(clean_line[:40])}"
                sources.append({
                    'label': f"[INTERNAL / {provider}] {clean_line}",
                    'magnet': magnet,
                    'source_type': 'Internal',
                    'scraper': provider,
                    'name': clean_line,
                    'title_raw': title_raw,
                    'size_bytes': s.get('size') or (s.get('behaviorHints') or {}).get('videoSize')
                })
            xbmc.log(f'[RyuStream] internal scraper {provider}: {len(res.get("streams", []))} results', xbmc.LOGINFO)
        except Exception as e:
            xbmc.log(f'[RyuStream] internal scraper {provider} failed: {e}', xbmc.LOGWARNING)
            continue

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
        response = SESSION.get(url, params=[('hash', value) for value in batch] + [('format', 'object')], headers=headers, timeout=15)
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
        response = SESSION.get(url, params={'limit': 5000, 'offset': offset}, headers=headers, timeout=15)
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


def mark_provider_cache(streams):
    """Annotate streams with verified provider server-cache hits before showing picker."""
    unique_hashes = sorted(set(_stream_hash(stream) for stream in streams if _stream_hash(stream)))
    for stream in streams:
        stream['server_cached_by'] = []
        stream['rd_account_cached'] = False
        stream['cache_providers_checked'] = []
    checked = []
    errors = []
    provider_status = {}

    adapters = (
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
            hits = _provider_hash_cache(badge.lower(), token, unique_hashes, checker)
            checked.append(name)
            provider_status[name] = 'server cache checked'
            for stream in streams:
                info_hash = _stream_hash(stream)
                stream['cache_providers_checked'].append(name)
                if info_hash and hits.get(info_hash) is True:
                    stream['server_cached_by'].append(badge)
        except Exception as e:
            errors.append(name)
            provider_status[name] = 'check failed'
            xbmc.log(f'[RyuStream] {name} cache check failed: {e}', xbmc.LOGWARNING)

    # Real-Debrid exposes account torrents but its public instant-availability endpoint
    # is disabled. Keep account hits distinct from a global server-cache result.
    try:
        rd_hashes = real_debrid_cached_hashes()
        if rd_hashes is not None:
            checked.append('Real-Debrid account')
            provider_status['Real-Debrid'] = 'account cloud checked'
            for stream in streams:
                info_hash = _stream_hash(stream)
                stream['cache_providers_checked'].append('Real-Debrid')
                stream['rd_account_cached'] = bool(info_hash and info_hash in rd_hashes)
        elif ADDON.getSettingBool('enable_rd'):
            provider_status['Real-Debrid'] = 'needs authorization'
        else:
            provider_status['Real-Debrid'] = 'disabled'
    except Exception as e:
        errors.append('Real-Debrid')
        provider_status['Real-Debrid'] = 'account check failed'
        xbmc.log(f'[RyuStream] Real-Debrid account-cache lookup failed: {e}', xbmc.LOGWARNING)

    # AllDebrid's documented ready flag comes from magnet/upload, which creates a
    # cloud magnet. Do not mutate the user's cloud during background scrape checks.
    if ADDON.getSettingBool('enable_ad') and ADDON.getSetting('ad_apikey').strip():
        provider_status['AllDebrid'] = 'resolve on selection'
        xbmc.log('[RyuStream] AllDebrid server-cache check skipped: documented endpoint adds magnets to account', xbmc.LOGINFO)
    elif ADDON.getSettingBool('enable_ad'):
        provider_status['AllDebrid'] = 'needs authorization'
    else:
        provider_status['AllDebrid'] = 'disabled'

    for stream in streams:
        stream['server_cached'] = bool(stream['server_cached_by'])
    count = sum(1 for stream in streams if stream.get('server_cached'))
    xbmc.log(f'[RyuStream] Server-cache hits={count}/{len(streams)} checked={checked} errors={errors}', xbmc.LOGINFO)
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
    """Put verified server-cache hits first, then account hits, grouped by source/quality/size."""
    quality_order = {'4K': 0, '1080p': 1, '720p': 2, None: 3}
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
        return 0 if item.get('server_cached') else (1 if item.get('rd_account_cached') else 2)
    return sorted(streams, key=lambda item: (cache_rank(item), source_rank(item), quality_order.get(stream_quality_bucket(item), 3), -size_bytes(item), str(item.get('name', '')).lower()))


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

    data = {'title': title, 'year': str(year or '0'), 'imdb': imdb_id, 'aliases': [], 'timeout': 7}
    if media_type == 'tv':
        data.update({'tvshowtitle': title, 'season': str(season), 'episode': str(episode)})

    streams, seen, failures = [], set(), []
    providers = coco_sources(['torrents'])
    for provider, scraper in providers:
        try:
            # CocoScrapers returns scraper classes; POV instantiates each source before calling it.
            provider_results = scraper().sources(data, {})
            xbmc.log(f'[RyuStream] external scraper {provider}: {len(provider_results or [])} results', xbmc.LOGINFO)
            for result in provider_results or []:
                url = result.get('url', '')
                if not url.startswith('magnet:?'):
                    continue
                info_hash = result.get('hash') or url.lower()
                if info_hash in seen:
                    continue
                seen.add(info_hash)
                name = result.get('name') or url
                quality = result.get('quality') or ''
                site_provider = result.get('provider') or provider
                label = f"[EXTERNAL / {provider} / {site_provider}] {name}"
                if quality:
                    label += f" | {quality}"
                streams.append({
                    'label': label[:220], 'magnet': url, 'quality': quality, 'name': name,
                    'source_type': 'External', 'scraper': str(provider), 'site_provider': str(site_provider),
                    'size': result.get('size'), 'info': result.get('info') or result.get('quality')
                })
        except Exception as e:
            failures.append((provider, str(e)))
            xbmc.log(f'[RyuStream] external scraper {provider} failed: {e}', xbmc.LOGWARNING)
    if not providers:
        raise RuntimeError('CocoScrapers has no enabled torrent providers')
    if not streams and failures and len(failures) == len(providers):
        raise RuntimeError('All CocoScrapers providers failed: ' + failures[0][1])
    return streams


class ScrapeBackdropDialog(xbmcgui.WindowDialog):
    def __init__(self, title, backdrop):
        super().__init__()
        white_tex = os.path.join(ADDON_PATH, 'resources', 'skins', 'Default', 'media', 'white.png')
        self.status = xbmcgui.ControlLabel(150, 390, 1620, 70, '', font='font16', textColor='FFFFFFFF', alignment=2)
        self.details = xbmcgui.ControlLabel(150, 480, 1620, 90, '', font='font14', textColor='FF10E6BC', alignment=2)
        self.addControl(xbmcgui.ControlImage(0, 0, 1920, 1080, backdrop or white_tex, aspectRatio=0))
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
        self.page_label.setLabel(f'Page {self.page_start // self.page_size + 1} / {page_count}    •    Page Up / Page Down to change page')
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
            qr_dlg = QRAuthDialog('Support RyuStream Developer', coffee_url, 'buymeacoffee.com', 'THANK YOU!')
            qr_dlg.show()
            while not qr_dlg.cancelled and not monitor.abortRequested():
                xbmc.sleep(500)
            qr_dlg.close()

        elif srv_id == 'alldebrid':
            url = "https://" + "api." + "alldebrid.com" + "/v4/pin/get?agent=RyuStream"
            res = SESSION.get(url, headers={'User-Agent': 'RyuStream/3.0.0'}, timeout=10).json()
            data = res.get('data', dict())
            pin = data.get('pin', '')
            check = data.get('check', '')
            user_url = data.get('user_url') or ("https://" + "alldebrid.com" + "/pin/?pin=" + pin)
            base_url = data.get('base_url') or ("https://" + "alldebrid.com" + "/pin")
            if not pin:
                error = data.get('error') or res.get('error') or 'Authorization service returned no PIN'
                raise RuntimeError(f"AllDebrid: {error}")
            qr_dlg = QRAuthDialog('Authorize AllDebrid', user_url, base_url, pin)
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
            res = SESSION.get(url, timeout=10).json()
            dev_code = res.get('device_code', '')
            user_code = res.get('user_code', '')
            ver_url = res.get('verification_url') or ("https://" + "real-debrid.com" + "/device")
            direct_url = res.get('direct_verification_url') or ver_url
            if not dev_code:
                error = res.get('error') or res.get('error_description') or 'Authorization service returned no device code'
                raise RuntimeError(f"Real-Debrid: {error}")
            qr_dlg = QRAuthDialog('Authorize Real-Debrid', direct_url, ver_url, user_code)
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
                        ADDON.setSetting('rd_apikey', tok_res['access_token'])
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
            qr_dlg = QRAuthDialog('Authorize Premiumize', f"{ver_url}?user_code={user_code}", ver_url, user_code)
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
            t_headers = {'Content-Type': 'application/json', 'trakt-api-version': '2', 'trakt-api-key': TRAKT_CLIENT_ID}
            url = "https://" + "api.trakt.tv/oauth/device/code"
            r = SESSION.post(url, json={'client_id': TRAKT_CLIENT_ID}, headers=t_headers, timeout=10)
            if not r.ok:
                raise RuntimeError(f"Trakt: HTTP {r.status_code}")
            res = r.json()
            dev_code = res.get('device_code', '')
            user_code = res.get('user_code', '')
            ver_url = res.get('verification_url') or ("https://" + "trakt.tv/activate")
            if not dev_code:
                raise RuntimeError("Trakt: Authorization service returned no device code")
            qr_dlg = QRAuthDialog('Authorize Trakt.tv', f"{ver_url}?code={user_code}", ver_url, user_code)
            qr_dlg.show()
            for _ in range(60):
                if qr_dlg.cancelled or monitor.abortRequested():
                    break
                xbmc.sleep(3000)
                tok_url = "https://" + "api.trakt.tv/oauth/device/token"
                tok_res = SESSION.post(tok_url, json={'code': dev_code, 'client_id': TRAKT_CLIENT_ID}, headers=t_headers, timeout=8)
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
            res = SESSION.get(url, timeout=10).json()
            user_code = res.get('user_code', '')
            ver_url = res.get('verification_url') or ("https://" + "simkl.com" + "/pin")
            if not user_code:
                raise RuntimeError("Simkl: Authorization service returned no PIN")
            qr_dlg = QRAuthDialog('Authorize Simkl', f"{ver_url}/{user_code}", ver_url, user_code)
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
            client_id = ADDON.getSetting('mdblist_client_id').strip()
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
            web_url = 'https://torbox.app/settings'
            qr_dlg = QRAuthDialog(f"{name} API Key", web_url, web_url, "SCAN QR -> COPY API KEY")
            qr_dlg.show()
            while not qr_dlg.cancelled and not monitor.abortRequested():
                xbmc.sleep(500)
            qr_dlg.close()
            if monitor.abortRequested():
                return
            current = ADDON.getSetting(setting_id)
            kb = xbmc.Keyboard(current, f"Paste {name} API Key")
            kb.doModal()
            if kb.isConfirmed():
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

            li = xbmcgui.ListItem(label=m_title)
            li.setArt({'poster': poster, 'thumb': '', 'icon': poster, 'fanart': fanart})
            li.setProperty('subtitle', f"TMDb {rating}   |   {year}")
            li.setProperty('year', year)
            li.setProperty('tmdb_id', str(item.get('id', '')))
            li.setProperty('media_type', m_type)
            watched = is_item_watched(item.get('id'), m_type, watched_ids.get(m_type, set()))
            if watched:
                li.setProperty('is_watched', 'true')
            set_video_info(li, m_title, int(year) if year.isdigit() else 0, float(rating), plot,
                           watched=watched)
            list_items.append(li)

        if list_items:
            panel.addItems(list_items)

    def load_default_rows(self):
        self.set_cloud_mode(False)
        self.populate_row(5001, 103, 'trending/all/week', 'TRENDING NOW')
        self.populate_row(5002, 104, 'movie/popular', 'POPULAR MOVIES')
        self.populate_row(5003, 105, 'discover/tv', 'POPULAR ANIME & SERIES', {'with_genres': '16', 'with_original_language': 'ja', 'sort_by': 'popularity.desc'})
        self.focus_panel_or_home(5001)

    def get_next_episode(self, tmdb_id, season, episode):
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
            item.setProperty('plot', f'{title} • {subtitle}')
            item.setArt({'poster': icon_path, 'thumb': icon_path, 'icon': icon_path})
            built.append(item)
        self.getControl(103).setLabel('[B]Settings • Shortcuts[/B]')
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
            li.setProperty('plot', f"{name} — Status: {status}")
            li.setArt({'poster': icon_p, 'thumb': icon_p, 'icon': icon_p})
            return li

        # แถวที่ 1 (5001): Debrid Cloud Providers (4 การ์ดหลัก)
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

        self.getControl(603).setLabel("Debrid Cloud Providers  •  Scan QR Code to Authorize")
        p1 = self.getControl(6001)
        p1.reset()
        p1.addItems(row1_cards)

        self.getControl(604).setLabel("Watchlist Sync & Support (Trakt • Simkl • MDBList • WeTrakr)")
        p2 = self.getControl(6002)
        p2.reset()
        p2.addItems(row2_cards)

        # ซ่อนแถวที่ 3 (5003) ชั่วคราวเพื่อให้โฟกัสอยู่แค่ 2 แถวนี้สะอาดตา
        # Keep focus on the Debrid Cloud tab after rendering the provider rows.


    def handle_auth_click(self, srv_id, name, setting_id):
        authorize_service(srv_id, name, setting_id, on_success=self.load_authorize_cards)

    def play_media_item(self, li, episode_override=None, queue_after_current=False):
        m_title = li.getLabel()
        tmdb_id = li.getProperty('tmdb_id')
        m_type = li.getProperty('media_type') or 'movie'

        # ตรวจสอบว่าเชื่อมต่อ Debrid อย่างน้อย 1 บริการหรือยัง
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
                    season_labels.append(f'S{season_no:02d}  •  {season_name}  •  {episode_count} Episodes')
                season_index = select_fullscreen_season(
                    f'{m_title}  •  Select Season', picker_backdrop, seasons)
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
                        detail_parts.append(air_date[:4])
                    if runtime:
                        detail_parts.append(f'{int(runtime)} min')
                    suffix = f"  •  {'  •  '.join(detail_parts)}" if detail_parts else ''
                    episode_labels.append(f'S{season:02d}E{episode_no:02d}  •  {episode_title}{suffix}')
                episode_index = select_fullscreen_row(
                    f'{m_title}  •  Season {season:02d}  •  Select Episode',
                    picker_backdrop, episode_labels)
                if episode_index < 0:
                    return
                episode = int(episodes[episode_index].get('episode_number') or 1)
            requested_episodes = [(season, episode)]

        backdrop = li.getArt('fanart') or li.getArt('poster')
        scraper_mode = getattr(self, 'scraper_mode', ADDON.getSetting('scraper_mode') or 'Internal')
        internal_enabled = 'Internal' in scraper_mode or 'Hybrid' in scraper_mode
        external_enabled = 'External' in scraper_mode or 'Hybrid' in scraper_mode
        mode_label = 'Internal + External' if internal_enabled and external_enabled else ('External' if external_enabled else 'Internal')
        scrape_dialog = ScrapeBackdropDialog(m_title, backdrop)
        scrape_dialog.update_status(f'Searching with {mode_label} scraper...', 'Gathering available 4K / 1080p / 720p streams')
        scrape_dialog.show()
        xbmc.sleep(250)

        result = {'streams': [], 'errors': [], 'cache_summary': None}

        def scrape():
            try:
                imdb_id = get_imdb_id(tmdb_id, m_type)
                if not imdb_id:
                    raise RuntimeError('Could not find IMDb ID for this title')
                found = []
                for scrape_season, scrape_episode in requested_episodes:
                    episode_results = []
                    if internal_enabled:
                        try:
                            internal_results = search_internal_streams(imdb_id, m_type, scrape_season, scrape_episode, 'All (4K / 1080p / 720p)')
                            episode_results.extend(internal_results)
                            xbmc.log(f'[RyuStream] internal scraper S{scrape_season:02d}E{scrape_episode:02d} total={len(internal_results)}', xbmc.LOGINFO)
                        except Exception as e:
                            xbmc.log(f'[RyuStream] internal scraper failed: {e}', xbmc.LOGWARNING)
                            result['errors'].append(f'Internal S{scrape_season:02d}E{scrape_episode:02d}: {e}')
                    if external_enabled:
                        try:
                            external_results = search_external_streams(m_title, li.getProperty('year'), imdb_id, m_type, scrape_season, scrape_episode)
                            episode_results.extend(external_results)
                            xbmc.log(f'[RyuStream] external scraper S{scrape_season:02d}E{scrape_episode:02d} total={len(external_results)}', xbmc.LOGINFO)
                        except Exception as e:
                            xbmc.log(f'[RyuStream] external scraper failed: {e}', xbmc.LOGWARNING)
                            result['errors'].append(f'External S{scrape_season:02d}E{scrape_episode:02d}: {e}')
                    for stream in episode_results:
                        stream['_season'] = scrape_season
                        stream['_episode'] = scrape_episode
                        if len(requested_episodes) > 1:
                            ep_tag = f"S{scrape_season:02d}E{scrape_episode:02d}"
                            stream['name'] = f"[{ep_tag}] {stream.get('name') or stream.get('label') or 'Stream'}"
                    found.extend(episode_results)
                unique, seen = [], {}
                for stream in found:
                    magnet = stream.get('magnet', '')
                    if not magnet:
                        continue
                    info_hash = re.search(r'btih:([^&]+)', magnet, re.IGNORECASE)
                    source_type = str(stream.get('source_type', 'Scraper')).lower()
                    episode_key = (stream.get('_season'), stream.get('_episode'))
                    dedupe_key = (source_type, info_hash.group(1).lower() if info_hash else magnet.lower(), episode_key)
                    source_name = f"{stream.get('source_type', 'Scraper')} / {stream.get('scraper', 'Unknown')}"
                    if dedupe_key in seen:
                        existing = unique[seen[dedupe_key]]
                        if source_name not in existing['sources']:
                            existing['sources'].append(source_name)
                            existing['label'] = f"[{', '.join(existing['sources'])}] {existing.get('name') or 'Stream'}"[:220]
                    else:
                        stream['sources'] = [source_name]
                        stream['label'] = f"[{source_name}] {stream.get('name') or stream.get('label') or 'Stream'}"[:220]
                        seen[dedupe_key] = len(unique)
                        unique.append(stream)
                result['streams'] = unique
            except Exception as e:
                result['errors'].append(f'Scrape: {e}')

            try:
                result['cache_summary'] = mark_provider_cache(result['streams'])
            except Exception as e:
                xbmc.log(f'RyuStream provider cache check failed: {e}', xbmc.LOGWARNING)
                result['cache_summary'] = {'checked': [], 'errors': ['Provider cache check failed'], 'hits': 0, 'providers': {}}

        worker = threading.Thread(target=scrape, name='RyuStreamScraper', daemon=True)
        worker.start()
        while worker.is_alive():
            xbmc.sleep(100)
        all_streams = result['streams']
        cache_summary = result.get('cache_summary') or {'checked': [], 'errors': [], 'hits': 0, 'providers': {}}
        counts = quality_counts(all_streams)
        count_label = f"Available: 4K {counts['4K']}   |   1080p {counts['1080p']}   |   720p {counts['720p']}"
        scrape_dialog.update_status('Scrape complete', count_label)
        xbmc.sleep(1800)
        scrape_dialog.close()
        source_counts = {
            'Internal': sum(1 for item in all_streams if any(source.startswith('Internal /') for source in item.get('sources', []))),
            'External': sum(1 for item in all_streams if any(source.startswith('External /') for source in item.get('sources', [])))
        }
        total_found = len(all_streams)
        filtered_streams = apply_quality_filter(all_streams, self.quality_mode)
        streams = balance_scraper_sources(filtered_streams)
        xbmc.log(f'[RyuStream] picker source mix internal={sum(any(str(src).lower().startswith("internal /") for src in item.get("sources", [])) for item in streams)} external={sum(any(str(src).lower().startswith("external /") for src in item.get("sources", [])) for item in streams)} shown={len(streams)}', xbmc.LOGINFO)

        if not streams:
            message = '; '.join(result['errors']) or 'Try changing Quality Filter to "All"'
            xbmcgui.Dialog().notification('No Streams Found', message[:100], xbmcgui.NOTIFICATION_WARNING, 5000)
            return

        external_status = 'unavailable' if external_enabled and source_counts['External'] == 0 and any(error.startswith('External:') for error in result['errors']) else str(source_counts['External'])
        picker = FullscreenStreamPickerDialog(m_title, backdrop, counts, streams, source_counts, external_status, total_found, all_streams=all_streams, cache_summary=cache_summary)
        sel = picker.choose()
        del picker
        if sel < 0:
            return

        stream_url = None
        resolved_stream_index = -1
        max_attempts = 6  # 1 selected + up to 5 subsequent sources

        for attempt_offset in range(max_attempts):
            curr_idx = sel + attempt_offset
            if curr_idx >= len(streams):
                break

            target_stream = streams[curr_idx]
            if attempt_offset > 0:
                xbmcgui.Dialog().notification('RyuStream', 'Link failed, trying next source...', xbmcgui.NOTIFICATION_INFO, 2500)
                xbmc.sleep(500)

            pDlg = xbmcgui.DialogProgress()
            pDlg.create('RyuStream Debrid Engine', f'Resolving stream {curr_idx + 1}/{len(streams)}...')
            pDlg.update(50)
            try:
                stream_url = resolve_debrid_magnet(target_stream['magnet'])
            except Exception as e:
                xbmc.log(f'[RyuStream] Auto-fallback resolve exception at index {curr_idx}: {e}', xbmc.LOGWARNING)
                stream_url = None
            pDlg.close()

            if stream_url:
                resolved_stream_index = curr_idx
                break
            else:
                xbmc.log(f'[RyuStream] Source at index {curr_idx} failed to resolve, trying next...', xbmc.LOGWARNING)

        if not stream_url:
            xbmcgui.Dialog().notification('Debrid Error', 'All attempted stream sources failed to resolve', xbmcgui.NOTIFICATION_ERROR, 5000)
            return

        selected_stream = streams[resolved_stream_index]
        play_li = xbmcgui.ListItem(label=m_title, path=stream_url)
        set_video_info(play_li, m_title)
        manifest_url = ADDON.getSetting('submaker_url').strip()
        if manifest_url:
            try:
                subtitle_imdb_id = get_imdb_id(tmdb_id, m_type)
                stream_size = selected_stream.get('size_bytes')
                if stream_size is None and isinstance(selected_stream.get('size'), (int, float)):
                    stream_size = int(float(selected_stream['size']) * (1024 ** 3))
                hash_match = re.search(r'btih:([^&]+)', str(selected_stream.get('magnet') or ''), re.I)
                selected_season = int(selected_stream.get('_season', season))
                selected_episode = int(selected_stream.get('_episode', episode))
                subtitle_paths = get_submaker_subtitles(
                    manifest_url, m_type, subtitle_imdb_id, selected_season, selected_episode,
                    selected_stream.get('name') or selected_stream.get('label') or m_title,
                    stream_size, hash_match.group(1) if hash_match else ''
                )
                if subtitle_paths:
                    play_li.setSubtitles(subtitle_paths)
                    xbmc.log(f'[RyuStream] attached {len(subtitle_paths)} SubMaker subtitle(s)', xbmc.LOGINFO)
            except Exception as exc:
                xbmc.log(f'[RyuStream] Could not attach SubMaker subtitles: {exc}', xbmc.LOGWARNING)
        play_li.setProperty('media_type', m_type)
        play_li.setProperty('tmdb_id', str(tmdb_id or ''))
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
                ADDON.setSetting('next_episode_track_title', m_title)
                ADDON.setSetting('next_episode_track_path', stream_url)
                ADDON.setSetting('next_episode_prompted_path', '')
            else:
                ADDON.setSetting('next_episode_track_tmdb_id', '')
                ADDON.setSetting('next_episode_track_path', '')
        # Keep the selected episode in Kodi's video playlist so a scraped next
        # episode can be queued and start automatically when this one ends.
        if not queue_after_current:
            self.close()
        xbmc.sleep(150)
        if not queue_after_current:
            xbmc.Player().play(video_playlist)
        elif m_type == 'tv':
            ADDON.setSetting('next_episode_track_tmdb_id', str(tmdb_id or ''))
            ADDON.setSetting('next_episode_track_season', str(season))
            ADDON.setSetting('next_episode_track_episode', str(episode))
            ADDON.setSetting('next_episode_track_title', m_title)
            ADDON.setSetting('next_episode_track_path', stream_url)
            ADDON.setSetting('next_episode_prompted_path', '')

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
                self.populate_row(5001, 103, f'discover/{m_type}', f'{cat_name} • {lbl}', params)
                self.focus_panel_or_home(5001)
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
                self.focus_panel_or_home(5001)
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
        pDlg = xbmcgui.DialogProgress()
        pDlg.create('RyuStream Cloud Lists', f'Loading {header_lbl}...')
        pDlg.update(35)

        try:
            if prov == 'trakt':
                t_base = "https:" + s + s + "api." + "trakt.tv"
                cid = ADDON.getSetting('trakt_client_id').strip() or TRAKT_CLIENT_ID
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
                        lists = lists.get('items') or lists.get('lists') or []
                    if not lists:
                        xbmcgui.Dialog().notification('WeTrakr', 'No custom lists found', xbmcgui.NOTIFICATION_INFO, 3000)
                        return
                    pDlg.close()
                    list_idx = xbmcgui.Dialog().select('WeTrakr Custom Lists', [x.get('name', 'List') for x in lists])
                    if list_idx < 0:
                        return
                    list_id = lists[list_idx].get('id')
                    response = SESSION.get(f'https://api.wetrakr.com/lists/{list_id}/items/{api_media_key}', headers=wt_headers, timeout=10)
                else:
                    status_path = 'favorites' if status == 'favorites' else f'tracking/{status}'
                    response = SESSION.get(f'https://api.wetrakr.com/sync/{status_path}/{api_media_key}', headers=wt_headers, timeout=10)
                response.raise_for_status()
                data = response.json()
                if isinstance(data, dict):
                    data = data.get('items') or data.get('results') or data.get(api_media_key) or []
                for row in data if isinstance(data, list) else []:
                    obj = row.get('movie') or row.get('show') or row
                    ids = obj.get('ids') or {}
                    tid = ids.get('tmdb') or obj.get('tmdb_id') or row.get('tmdb_id')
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
                li = xbmcgui.ListItem(label=title)
                li.setProperty('tmdb_id', str(tid))
                li.setProperty('media_type', mt)
                li.setProperty('year', year)
                li.setProperty('subtitle', f"TMDb {rating}   |   {year}")
                li.setProperty('plot', plot)
                li.setArt({'poster': poster, 'thumb': poster, 'icon': poster, 'fanart': fanart})
                watched = str(tid) in watched_ids.get(mt, set())
                if watched:
                    li.setProperty('is_watched', 'true')
                set_video_info(li, title, int(year) if year.isdigit() else 0, float(rating), plot, watched=watched)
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
                self.focus_panel_or_home(5001)
            else:
                xbmcgui.Dialog().notification('My Lists', 'This list is empty', xbmcgui.NOTIFICATION_INFO, 3000)
        except Exception as e:
            pDlg.close()
            xbmcgui.Dialog().notification('Lists Error', str(e)[:55], xbmcgui.NOTIFICATION_ERROR, 3500)

    def select_scraper_mode(self):
        modes = ['Internal (Torrentio + MediaFusion)', 'External (CocoScrapers / POV)', 'Hybrid (Internal + External)']
        idx = xbmcgui.Dialog().select('Select Scraper Engine', modes)
        if idx >= 0:
            self.scraper_mode = modes[idx]
            ADDON.setSetting('scraper_mode', self.scraper_mode)
            xbmcgui.Dialog().notification('Scraper Engine', self.scraper_mode, xbmcgui.NOTIFICATION_INFO, 2500)

    def open_more_menu(self):
        self.set_cloud_mode(False)
        q_cur = (getattr(self, 'quality_mode', '') or ADDON.getSetting('quality_filter') or 'All').split(' ')[0]
        s_cur = (getattr(self, 'scraper_mode', '') or ADDON.getSetting('scraper_mode') or 'Internal').split(' ')[0]
        tiles = [
            ('Discover', 'Movies • Series • Anime', 'tile_discover_v4.png', 'discover'),
            ('My Lists', 'Connected services: Trakt • Simkl • MDBList • WeTrakr', 'tile_lists_v4.png', 'lists'),
            ('Anime Hub', 'Trending Japanese Anime', 'tile_anime_v4.png', 'anime'),
            (f'Scraper: {s_cur}', 'Switch Internal / External', 'tile_scraper_v4.png', 'scraper'),
            (f'Quality: {q_cur}', 'Filter 4K / 1080p / 720p', 'tile_quality_v4.png', 'quality')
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
        self.focus_panel_or_home(5001)

    def handle_more_tile(self, act):
        if act == 'discover':
            self.open_discover_menu()
        elif act == 'lists':
            self.open_cloud_lists_menu()
        elif act == 'anime':
            self.populate_row(5001, 103, 'discover/tv', 'Anime Hub • Trending Japanese Anime', {'with_genres': '16', 'with_original_language': 'ja', 'sort_by': 'popularity.desc'})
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
                client_id = ADDON.getSetting('trakt_client_id').strip() or TRAKT_CLIENT_ID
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
                           'trakt-api-key': ADDON.getSetting('trakt_client_id').strip() or TRAKT_CLIENT_ID,
                           'Authorization': f"Bearer {ADDON.getSetting('trakt_token').strip()}"}
                path = 'watchlist' if target == 'watchlist' else ('collection' if target == 'collection' else 'watched')
                suffix = '/'+bucket if path in ('watchlist', 'collection', 'watched') else ''
                response = SESSION.get(f'https://api.trakt.tv/sync/{path}{suffix}', headers=headers, timeout=10)
            elif service == 'simkl':
                headers = {'Authorization': f"Bearer {ADDON.getSetting('simkl_token').strip()}",
                           'simkl-api-key': ADDON.getSetting('simkl_client_id').strip() or SIMKL_CLIENT_ID}
                response = SESSION.get(f'https://api.simkl.com/sync/all-items/{bucket}/{status}', headers=headers, timeout=10)
            else:
                headers = {'Authorization': f"Bearer {ADDON.getSetting('wetrakr_token').strip()}",
                           'Content-Type': 'application/json', 'User-Agent': 'RyuStream',
                           'wetrakr-api-key': ADDON.getSetting('wetrakr_client_id').strip() or WETRAKR_CLIENT_ID,
                           'wetrakr-api-version': '1'}
                response = SESSION.get(f'https://api.wetrakr.com/sync/tracking/{status}/{bucket}', headers=headers, timeout=10)
            response.raise_for_status()
            return str(tmdb_id) in self._context_remote_ids(response.json())
        except Exception as exc:
            xbmc.log(f'[RyuStream] {service} membership check failed ({target}/{status}): {exc}', xbmc.LOGWARNING)
            return None

    def _open_context_service_manager(self, service, media_type, tmdb_id, title, item):
        """Open the service branch in the attached context-menu flowchart."""
        service_names = {'mdblist': 'MDBList', 'trakt': 'Trakt', 'simkl': 'Simkl', 'wetrakr': 'WeTrakr'}
        actions = []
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
            self._context_add_to_service(service, media_type, tmdb_id, title, 'status', status=status)
        elif operation == 'remove_all':
            if service == 'simkl':
                statuses = ['plantowatch', 'watching', 'hold', 'completed', 'dropped']
                for status in statuses:
                    if self._context_member(service, media_type, tmdb_id, 'status', status):
                        self._context_add_to_service(service, media_type, tmdb_id, title, 'status', 'remove', status)
            else:
                self._context_add_to_service(service, media_type, tmdb_id, title, 'status', 'remove', 'planning')
        elif operation == 'list':
            if service == 'mdblist':
                self._open_mdblist_list_manager(media_type, tmdb_id, title)
            else:
                self._open_trakt_list_manager(media_type, tmdb_id, title)
        elif operation == 'create':
            self._create_trakt_list_with_item(media_type, tmdb_id, title)
        elif operation in ('watch', 'unwatch'):
            self._context_mark_remote_watched(service, media_type, tmdb_id, title, operation == 'watch')
            item.setProperty('is_watched', 'true' if operation == 'watch' else 'false')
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
            verb = 'Remove from' if exists else 'Add to'
            if not xbmcgui.Dialog().yesno('MDBList', f'{verb} "{title}" {"from" if exists else "to"} {row.get("name") or "this list"}?'):
                return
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
            client_id = ADDON.getSetting('trakt_client_id').strip() or TRAKT_CLIENT_ID
            headers = {'Content-Type': 'application/json', 'trakt-api-version': '2',
                       'trakt-api-key': client_id, 'Authorization': f"Bearer {ADDON.getSetting('trakt_token').strip()}"}
            response = SESSION.get('https://api.trakt.tv/users/me/lists', headers=headers, timeout=10)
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
            response = SESSION.get(f'{list_url}/items', headers=headers, timeout=10)
            response.raise_for_status()
            exists = str(tmdb_id) in self._context_remote_ids(response.json())
            remove = xbmcgui.Dialog().yesno('Trakt', f'{"Remove" if exists else "Add"} "{title}" {"from" if exists else "to"} {row.get("name") or "this list"}?')
            payload = {'movies' if media_type == 'movie' else 'shows': [{'ids': {'tmdb': int(tmdb_id)}}]}
            suffix = '/remove' if exists else ''
            update = SESSION.post(f'{list_url}/items{suffix}', headers=headers, json=payload, timeout=12) if remove else None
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
            client_id = ADDON.getSetting('trakt_client_id').strip() or TRAKT_CLIENT_ID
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

    def _context_mark_remote_watched(self, service, media_type, tmdb_id, title, watched):
        if service == 'trakt':
            client_id = ADDON.getSetting('trakt_client_id').strip() or TRAKT_CLIENT_ID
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
                conn.close()
        else:
            init_db()
            with DB_LOCK:
                conn = sqlite3.connect(DB_PATH, timeout=15)
                conn.execute('DELETE FROM watched_history WHERE media_type=? AND tmdb_id=?', (media_type, str(tmdb_id)))
                conn.commit()
                conn.close()
        xbmcgui.Dialog().notification(service.upper(), f'{"Marked watched" if watched else "Marked unwatched"}: {title}', xbmcgui.NOTIFICATION_INFO, 2500)

    def _context_rate_item(self, service, media_type, tmdb_id, title):
        score = xbmcgui.Dialog().select(f'Rate {title}', [str(value) for value in range(1, 11)])
        if score < 0:
            return
        rating = score + 1
        bucket = 'movies' if media_type == 'movie' else 'shows'
        payload = {bucket: [{'rating': rating, 'ids': {'tmdb': int(tmdb_id)}}]}
        try:
            if service == 'trakt':
                client_id = ADDON.getSetting('trakt_client_id').strip() or TRAKT_CLIENT_ID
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
        if not tmdb_id or media_type not in ('movie', 'tv'):
            return
        title = item.getLabel() or 'Selected title'
        actions = [('Play / Select Source', 'play'), ('View Details', 'details'),
                   ('Browse Recommended', 'recommended'), ('Browse Similar', 'similar')]
        service_auth = {
            'mdblist': ('MDBList', 'mdblist_token'),
            'trakt': ('Trakt', 'trakt_token'),
            'simkl': ('Simkl', 'simkl_token'),
            'wetrakr': ('WeTrakr', 'wetrakr_token'),
        }
        authorized_services = [
            (service, service_name) for service, service_name, _setting in LIST_SERVICE_ORDER
            if is_list_service_authorized(service)
        ]
        for service, service_name, _setting in LIST_SERVICE_ORDER:
            if is_list_service_authorized(service):
                actions.append((f'{service_name} Manager...', f'manager_{service}'))
            else:
                actions.append((f'Authorize {service_name}', f'authorize_{service}'))
        is_watched = item.getProperty('is_watched').strip().lower() == 'true'
        actions.append(('Mark as Unwatched' if is_watched else 'Mark as Watched',
                        'unwatched' if is_watched else 'watched'))
        hidden_key = f'{media_type}:{tmdb_id}'
        actions.append(('Show this title on Home' if hidden_key in get_hidden_tmdb_ids() else 'Hide this title from Home',
                        'toggle_hidden'))
        actions.append(('Refresh Home', 'refresh'))
        selected = xbmcgui.Dialog().contextmenu([label for label, _ in actions])
        if selected < 0:
            return
        action = actions[selected][1]
        if action.startswith('authorize_'):
            service = action[len('authorize_'):]
            service_name, token_setting = service_auth[service]
            authorize_service(service, service_name, token_setting)
        elif action.startswith('manager_'):
            self._open_context_service_manager(action[len('manager_'):], media_type, tmdb_id, title, item)
        elif action == 'play':
            self.play_media_item(item)
        elif action in ('recommended', 'similar'):
            self.populate_row(5001, 103, f'{media_type}/{tmdb_id}/{action}', f'{action.title()} — {title}')
            self.focus_panel_or_home(5001)
        elif action == 'details':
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
                if action == 'watched':
                    conn.execute('REPLACE INTO watched_history (media_type, tmdb_id, watched_at) VALUES (?, ?, ?)',
                                 (media_type, str(tmdb_id), int(time.time())))
                else:
                    conn.execute('DELETE FROM watched_history WHERE media_type=? AND tmdb_id=?',
                                 (media_type, str(tmdb_id)))
                conn.commit()
                conn.close()
            item.setProperty('is_watched', 'true' if action == 'watched' else 'false')
            item.setInfo('video', {'playcount': 1 if action == 'watched' else 0})
            xbmcgui.Dialog().notification('RyuStream', 'Watched status updated', xbmcgui.NOTIFICATION_INFO, 2000)
        elif action == 'refresh':
            self._lists_cache = {}
            self.load_default_rows()

    def _context_add_to_trakt_collection(self, media_type, tmdb_id, title):
        token = ADDON.getSetting('trakt_token').strip()
        client_id = ADDON.getSetting('trakt_client_id').strip() or TRAKT_CLIENT_ID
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
    def __init__(self, title, backdrop, counts, streams, source_counts, external_status, total_found, all_streams=None, cache_summary=None):
        super().__init__()
        self.streams = streams
        self.source_counts = source_counts
        self.external_status = external_status
        self.total_found = total_found
        self.cache_summary = cache_summary or {'checked': [], 'errors': [], 'hits': 0}
        self.provider_badges = []
        for enabled_id, token_id, badge, color in (
            ('enable_rd', 'rd_apikey', 'RD', 'FF10E6BC'),
            ('enable_ad', 'ad_apikey', 'AD', 'FF65D98A'),
            ('enable_tb', 'tb_apikey', 'TB', 'FF65B8FF'),
            ('enable_pm', 'pm_apikey', 'PM', 'FFFFC857')
        ):
            if ADDON.getSettingBool(enabled_id) and ADDON.getSetting(token_id).strip():
                self.provider_badges.append(f'[COLOR {color}][B][{badge}][/B][/COLOR]')
        self.selected_index = -1
        self.screen_w = xbmcgui.getScreenWidth()
        self.screen_h = xbmcgui.getScreenHeight()
        self.sx = self.screen_w / 1920.0
        self.sy = self.screen_h / 1080.0
        self.list_x = int(24 * self.sx)
        self.list_y = int(165 * self.sy)
        self.list_w = self.screen_w - int(48 * self.sx)
        self.list_h = int(790 * self.sy)
        self.item_h = int(108 * self.sy)
        self.item_space = int(8 * self.sy)
        self.row_pitch = self.item_h + self.item_space
        visible_rows = max(2, int(self.list_h // max(1, self.row_pitch)))
        self.visible_rows = visible_rows
        self.viewport_start = 0
        self.page_step = max(1, self.visible_rows - 1)
        self.last_page_action = 0.0
        white_tex = os.path.join(ADDON_PATH, 'resources', 'skins', 'Default', 'media', 'white.png')
        # Keep focus off the native ControlList; it otherwise applies its own page movement
        # in addition to the explicit one-item navigation handled below.
        self.navigation_trap = xbmcgui.ControlButton(
            0, 0, 2, 2, '', '', '', 0, 0, 0, 'font13',
            '0x00000000', '0x00000000', 0, '0x00000000', '0x00000000'
        )
        self.addControl(self.navigation_trap)
        self.addControl(xbmcgui.ControlImage(0, 0, self.screen_w, self.screen_h, backdrop or white_tex))
        self.addControl(xbmcgui.ControlImage(0, 0, self.screen_w, self.screen_h, white_tex, colorDiffuse='B807111E'))
        self.addControl(xbmcgui.ControlImage(0, 0, self.screen_w, int(160 * self.sy), white_tex, colorDiffuse='E607111E'))
        summary_w = min(int(1400 * self.sx), int(self.screen_w * 0.74))
        summary_x = self.screen_w - int(24 * self.sx) - summary_w
        self.addControl(xbmcgui.ControlLabel(
            int(18 * self.sx), int(25 * self.sy), summary_x - int(38 * self.sx), int(58 * self.sy),
            f'[B]{title}[/B]', font='font16', textColor='FFFFFFFF'
        ))
        self.focus_band = xbmcgui.ControlImage(self.list_x, self.list_y, self.list_w, self.item_h, white_tex, colorDiffuse='5510E6BC')
        self.addControl(self.focus_band)
        self.list_control = xbmcgui.ControlList(
            self.list_x, self.list_y, self.list_w, self.list_h,
            'font14', '0xFFE2E8F0', '', '', '0xFF10E6BC',
            0, 0, int(8 * self.sx), 0, self.item_h, self.item_space, 4
        )
        self.addControl(self.list_control)
        self.focus_top = xbmcgui.ControlImage(self.list_x, self.list_y, self.list_w, max(3, int(4 * self.sy)), white_tex, colorDiffuse='FF10E6BC')
        self.focus_bottom = xbmcgui.ControlImage(self.list_x, self.list_y + self.item_h - max(3, int(4 * self.sy)), self.list_w, max(3, int(4 * self.sy)), white_tex, colorDiffuse='FF10E6BC')
        self.addControl(self.focus_top)
        self.addControl(self.focus_bottom)
        self.list_items = []
        for stream in streams:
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
            stream_name = re.sub(r'\s+', ' ', stream_name).strip()[:180]
            quality = stream_quality_bucket(stream) or 'SD'
            quality_color = {'4K': 'FFBE8CFF', '1080p': 'FFFFC857', '720p': 'FF65D98A'}.get(quality, 'FFCBD5E1')
            quality_tag = f'[COLOR {quality_color}][B]{quality.upper()}[/B][/COLOR]'
            internal_text = ' / '.join(source_tags['internal'])
            external_text = ' / '.join(source_tags['external'])
            other_text = ' / '.join(source_tags['other'])
            source_text = internal_text or external_text or other_text or '[COLOR FFCBD5E1]SCRAPER / UNKNOWN[/COLOR]'
            cache_hits = stream.get('server_cached_by', [])
            cache_tag = ('  |  [COLOR FF65D98A][B]' + ' + '.join(cache_hits) + ' CACHED[/B][/COLOR]') if cache_hits else ''
            if not cache_hits and stream.get('rd_account_cached'):
                cache_tag = '  |  [COLOR FF65D98A][B]RD ACCOUNT CACHED[/B][/COLOR]'
            provider_tag = ('  |  ' + ' '.join(self.provider_badges)) if self.provider_badges else ''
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
        self.summary_panel = xbmcgui.ControlImage(summary_x, int(10 * self.sy), summary_w, int(160 * self.sy), white_tex, colorDiffuse='E607111E')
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
        checked_hits = {
            'TorBox': sum(1 for item in cache_items if 'TB' in item.get('server_cached_by', [])),
            'Premiumize': sum(1 for item in cache_items if 'PM' in item.get('server_cached_by', [])),
            'Real-Debrid account': sum(1 for item in cache_items if item.get('rd_account_cached')),
        }
        cache_parts = []
        if provider_status.get('TorBox') == 'server cache checked':
            cache_parts.append(f"TB CACHE {checked_hits['TorBox']}")
        elif provider_status.get('TorBox') not in (None, 'disabled'):
            cache_parts.append('TB ' + provider_status['TorBox'].upper())
        if provider_status.get('Premiumize') == 'server cache checked':
            cache_parts.append(f"PM CACHE {checked_hits['Premiumize']}")
        elif provider_status.get('Premiumize') not in (None, 'disabled'):
            cache_parts.append('PM ' + provider_status['Premiumize'].upper())
        if provider_status.get('Real-Debrid') == 'account cloud checked':
            cache_parts.append(f"RD ACCOUNT CACHE {checked_hits['Real-Debrid account']} / RESOLVE ON SELECT")
        elif provider_status.get('Real-Debrid') not in (None, 'disabled'):
            cache_parts.append('RD ' + provider_status['Real-Debrid'].upper())
        if provider_status.get('AllDebrid') not in (None, 'disabled'):
            cache_parts.append('AD ' + provider_status['AllDebrid'].upper())
        cache_counts_text = 'CACHE: ' + ('  |  '.join(cache_parts) if cache_parts else 'NO PROVIDERS ENABLED')
        self.total_summary = xbmcgui.ControlLabel(
            summary_x + int(14 * self.sx), int(94 * self.sy), summary_w - int(28 * self.sx), int(58 * self.sy),
            f"[B]TOTAL {total_found}[/B]   |   4K {counts['4K']}   |   1080p {counts['1080p']}   |   720p {counts['720p']}[CR]{cache_counts_text}",
            font='font12', textColor='FFFFFFFF', alignment=0
        )
        self.addControl(self.source_summary)
        self.addControl(self.total_summary)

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

    def _move_selection(self, delta):
        if not self.streams:
            return
        current = self.list_control.getSelectedPosition()
        if current < 0:
            current = 0
        target = max(0, min(len(self.streams) - 1, current + delta))
        if target < self.viewport_start:
            self.viewport_start = target
        elif target >= self.viewport_start + self.visible_rows:
            self.viewport_start = target - self.visible_rows + 1
        self.list_control.selectItem(target)
        self.setFocus(self.navigation_trap)
        self._update_focus_band()
        self._update_page_label()
        xbmc.log(f'[RyuStream] stream navigation delta={delta} selected={target}', xbmc.LOGDEBUG)

    def _update_focus_band(self):
        index = max(0, self.list_control.getSelectedPosition())
        row = max(0, min(self.visible_rows - 1, index - self.viewport_start))
        row_y = self.list_y + row * self.row_pitch
        self.focus_band.setPosition(self.list_x, row_y)
        self.focus_top.setPosition(self.list_x, row_y)
        self.focus_bottom.setPosition(self.list_x, row_y + self.item_h - max(3, int(4 * self.sy)))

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
    if action == 'clear_cache':
        ctype = params.get('type', 'all')
        if ctype in ('tmdb', 'all'):
            clear_db_cache(optimize=(ctype == 'all'))
        xbmcgui.Dialog().notification('RyuStream Cache', f'Cleared ({ctype})', xbmcgui.NOTIFICATION_INFO, 3000)
        return
    if action == 'ask_next_episode':
        tmdb_id = params.get('tmdb_id', '')
        title = params.get('title', 'TV Show')
        try:
            season, episode = int(params.get('season', '1')), int(params.get('episode', '1'))
        except ValueError:
            return
        if not xbmcgui.Dialog().yesno(
            'Scrape Next Episode?',
            f'{title}: scrape the next episode now? Selecting a stream will queue it after the current episode.'
        ):
            return
        next_season, next_episode = RyuHomeWindow.get_next_episode(None, tmdb_id, season, episode)
        li = xbmcgui.ListItem(label=title)
        li.setProperty('tmdb_id', str(tmdb_id))
        li.setProperty('media_type', 'tv')
        win = RyuHomeWindow('ryu_home.xml', ADDON_PATH, 'Default', '1080i')
        win.play_media_item(li, episode_override=(next_season, next_episode), queue_after_current=True)
        return

    win = RyuHomeWindow('ryu_home.xml', ADDON_PATH, 'Default', '1080i')
    win.doModal()
    del win


if __name__ == '__main__':
    router()
