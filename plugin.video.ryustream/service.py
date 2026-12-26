import os, sqlite3, time, urllib.parse
import xbmc
import xbmcaddon
import threading
_CONSUME_LOCK = threading.Lock()

ADDON = xbmcaddon.Addon()
PLUGIN_URL = 'plugin://plugin.video.ryustream/'

def _setting(name):
    return ADDON.getSetting(name).strip()

def _launch_on_kodi_start():
    if _setting('auto_start_on_boot') == 'true':
        xbmc.sleep(1500)
        xbmc.executebuiltin('RunAddon(plugin.video.ryustream)')

def _mark_local_watched(tmdb_id, media_type):
    if not tmdb_id or media_type not in ('movie', 'tv'):
        return
    profile = xbmcvfs.translatePath(ADDON.getAddonInfo('profile'))
    if not xbmcvfs.exists(profile):
        xbmcvfs.mkdirs(profile)
    db_path = os.path.join(profile, 'ryustream_cache.db')
    try:
        conn = sqlite3.connect(db_path, timeout=15)
        conn.execute('CREATE TABLE IF NOT EXISTS watched_history (media_type TEXT NOT NULL, tmdb_id TEXT NOT NULL, watched_at INTEGER NOT NULL, PRIMARY KEY (media_type, tmdb_id))')
        conn.execute('INSERT OR REPLACE INTO watched_history (media_type, tmdb_id, watched_at) VALUES (?, ?, ?)', (media_type, str(tmdb_id), int(time.time())))
        conn.commit()
        conn.close()
    except Exception as _exc:
        pass

class RyuPlayerArtOverlay:
    def __init__(self):
        self._win = None
        self._controls = []
        self._visible = False
        self._hide_at = 0.0

    def show(self, duration=0):
        try:
            if xbmcgui.getCurrentWindowId() != 12005:
                return
            logo = _setting('now_playing_clearlogo')
            poster = _setting('now_playing_poster')
            if not logo and not poster:
                return
            self.hide()
            self._win = xbmcgui.Window(12005)
            if poster:
                c_p = xbmcgui.ControlImage(42, 550, 195, 292, poster, aspectRatio=2)
                self._win.addControl(c_p)
                self._controls.append(c_p)
            if logo:
                lx = 260 if poster else 42
                c_l = xbmcgui.ControlImage(lx, 672, 520, 170, logo, aspectRatio=2)
                self._win.addControl(c_l)
                self._controls.append(c_l)
            self._visible = True
            self._hide_at = (time.time() + duration) if duration > 0 else 0.0
        except Exception as _exc:
            pass

    def hide(self):
        if self._win and self._controls:
            for c in self._controls:
                try:
                    self._win.removeControl(c)
                except Exception as _exc:
                    pass
        self._controls = []
        self._win = None
        self._visible = False
        self._hide_at = 0.0

    def tick(self):
        if self._visible:
            if xbmcgui.getCurrentWindowId() != 12005 or not xbmc.Player().isPlayingVideo():
                self.hide()
            elif self._hide_at > 0 and time.time() >= self._hide_at:
                self.hide()

_RYU_OVERLAY = RyuPlayerArtOverlay()

def _consume_pending_next_episode():
    if not _CONSUME_LOCK.acquire(blocking=False):
        return
    try:
        addon = xbmcaddon.Addon()
        if (addon.getSetting('next_episode_pending') or '').strip().lower() != 'true':
            return
        tid = (addon.getSetting('next_episode_pending_tmdb_id') or '').strip()
        title = (addon.getSetting('next_episode_pending_title') or 'TV Show').strip()
        season = (addon.getSetting('next_episode_pending_season') or '').strip()
        episode = (addon.getSetting('next_episode_pending_episode') or '').strip()
        for k in (
            'next_episode_pending',
            'next_episode_pending_tmdb_id',
            'next_episode_pending_title',
            'next_episode_pending_season',
            'next_episode_pending_episode',
            'next_episode_pending_source',
        ):
            addon.setSetting(k, 'false' if k == 'next_episode_pending' else '')
        if not (tid and season.isdigit() and episode.isdigit()):
            xbmc.log(f'[RyuStream] next_ep consume skip invalid tid={tid!r} s={season!r} e={episode!r}', xbmc.LOGWARNING)
            return
        from urllib.parse import urlencode
        q = urlencode({
            'action': 'play',
            'media_type': 'tv',
            'tmdb_id': tid,
            'title': title,
            'season': season,
            'episode': episode,
        })
        cmd = f'RunPlugin(plugin://plugin.video.ryustream/?{q})'
        xbmc.log(f'[RyuStream] next_ep consume cmd={cmd}', xbmc.LOGINFO)
        xbmc.sleep(600)
        xbmc.executebuiltin(cmd)
    except Exception as exc:
        xbmc.log(f'[RyuStream] next_ep consume err={exc!r}', xbmc.LOGWARNING)
    finally:
        _CONSUME_LOCK.release()

class RyuPlayer(xbmc.Player):
    def __init__(self):
        super().__init__()
        self.tracked_path = ''
        self.tmdb_id = ''
        self.media_type = ''

    def onPlayBackStarted(self):
        try:
            self.tracked_path = self.getPlayingFile() or ''
            self.tmdb_id = _setting('watched_track_tmdb_id')
            self.media_type = _setting('watched_track_media_type')
            if self.tracked_path.lower().rstrip('/') != _setting('watched_track_path').lower().rstrip('/'):
                self.tmdb_id = ''
                self.media_type = ''
        except Exception as _exc:
            pass

    def onAVStarted(self):
        xbmc.sleep(500)
        _RYU_OVERLAY.show(duration=6)

    def onPlayBackPaused(self):
        _RYU_OVERLAY.show(duration=0)

    def onPlayBackResumed(self):
        _RYU_OVERLAY.hide()

    def _save_if_completed(self, ended=False):
        if not self.tmdb_id or not self.tracked_path:
            return
        try:
            total = float(self.getTotalTime() or 0)
            current = float(self.getTime() or 0)
            if ended or (total > 0 and current / total >= 0.9):
                _mark_local_watched(self.tmdb_id, self.media_type)
                self.tmdb_id = ''
                self.media_type = ''
                self.tracked_path = ''
        except Exception as _exc:
            pass

    def onPlayBackEnded(self):
        _RYU_OVERLAY.hide()
        self._save_if_completed(ended=True)
        _consume_pending_next_episode()

    def onPlayBackStopped(self):
        _RYU_OVERLAY.hide()
        self._save_if_completed()
        _consume_pending_next_episode()

def _monitor_next_episode():
    monitor = xbmc.Monitor()
    player = RyuPlayer()
    while not monitor.abortRequested():
        try:
            _RYU_OVERLAY.tick()
            if _setting('scrape_next_episode_prompt') != 'false' and player.isPlayingVideo():
                playing_path = player.getPlayingFile()
                _track_path = _setting('next_episode_track_path')
                _track_tid  = _setting('next_episode_track_tmdb_id')
                tmdb_id = ''
                season = ''
                episode = ''
                if playing_path and _track_path and playing_path.lower() == _track_path.lower():
                    tmdb_id = _track_tid or tmdb_id
                    season = _setting('next_episode_track_season') or season
                    episode = _setting('next_episode_track_episode') or episode
                    if tmdb_id and season.isdigit() and episode.isdigit():
                        try:
                            choice = max(0, min(2, int(_setting('scrape_next_episode_minutes') or '2')))
                        except ValueError:
                            choice = 2
                        minutes = (1, 3, 5)[choice]
                        total = player.getTotalTime()
                        remaining = total - player.getTime()
                        xbmc.log(f"[RyuStream][DBG] total={total:.1f} rem={remaining:.1f} min={minutes} p_eq={playing_path.lower()==_setting('next_episode_track_path').lower()} ep={tmdb_id}:{season}:{episode} pr_ep={_setting('next_episode_prompted_ep')}", xbmc.LOGINFO)
                        if total > 0 and 0 < remaining <= minutes * 60 and (_setting('next_episode_prompted_path') or '').lower() != playing_path.lower() and _setting('next_episode_prompted_ep') != f'{tmdb_id}:{season}:{episode}':
                            q = urllib.parse.urlencode({'action': 'ask_next_episode', 'tmdb_id': tmdb_id, 'season': season, 'episode': episode, 'title': _setting('next_episode_track_title') or 'TV Show'})
                            xbmc.executebuiltin(f'RunPlugin({PLUGIN_URL}?{q})')
        except Exception as _exc:
            pass
        monitor.waitForAbort(0.5)

if __name__ == '__main__':
    _launch_on_kodi_start()
    _monitor_next_episode()



