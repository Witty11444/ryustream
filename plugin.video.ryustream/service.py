import os, sqlite3, time, urllib.parse
import xbmc, xbmcaddon, xbmcgui, xbmcvfs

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
    except Exception:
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
        except Exception:
            pass

    def hide(self):
        if self._win and self._controls:
            for c in self._controls:
                try:
                    self._win.removeControl(c)
                except Exception:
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
        except Exception:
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
        except Exception:
            pass

    def onPlayBackEnded(self):
        _RYU_OVERLAY.hide()
        self._save_if_completed(ended=True)

    def onPlayBackStopped(self):
        _RYU_OVERLAY.hide()
        self._save_if_completed()

def _monitor_next_episode():
    monitor = xbmc.Monitor()
    player = RyuPlayer()
    while not monitor.abortRequested():
        try:
            _RYU_OVERLAY.tick()
            if _setting('scrape_next_episode_prompt') != 'false' and player.isPlayingVideo():
                playing_path = player.getPlayingFile()
                if playing_path and playing_path.lower() == _setting('next_episode_track_path').lower():
                    tmdb_id = _setting('next_episode_track_tmdb_id')
                    season = _setting('next_episode_track_season')
                    episode = _setting('next_episode_track_episode')
                    if tmdb_id and season.isdigit() and episode.isdigit():
                        try:
                            choice = max(0, min(7, int(_setting('scrape_next_episode_minutes') or '3')))
                        except ValueError:
                            choice = 3
                        minutes = (1, 2, 3, 5, 10, 15, 20, 30)[choice]
                        total = player.getTotalTime()
                        remaining = total - player.getTime()
                        if total > 0 and 0 < remaining <= minutes * 60 and _setting('next_episode_prompted_path') != playing_path:
                            ADDON.setSetting('next_episode_prompted_path', playing_path)
                            q = urllib.parse.urlencode({'action': 'ask_next_episode', 'tmdb_id': tmdb_id, 'season': season, 'episode': episode, 'title': _setting('next_episode_track_title') or 'TV Show'})
                            xbmc.executebuiltin(f'RunPlugin({PLUGIN_URL}?{q})')
        except Exception:
            pass
        monitor.waitForAbort(0.5)

if __name__ == '__main__':
    _launch_on_kodi_start()
    _monitor_next_episode()