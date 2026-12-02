import os
import sqlite3
import time
import urllib.parse

import xbmc
import xbmcaddon
import xbmcvfs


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
        conn.execute('INSERT OR REPLACE INTO watched_history (media_type, tmdb_id, watched_at) VALUES (?, ?, ?)',
                     (media_type, str(tmdb_id), int(time.time())))
        conn.commit()
        conn.close()
        xbmc.log(f'[RyuStream] saved local watched item {media_type}:{tmdb_id}', xbmc.LOGINFO)
    except Exception as exc:
        xbmc.log(f'[RyuStream] could not save local watched item: {exc}', xbmc.LOGWARNING)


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
            expected_path = _setting('watched_track_path')
            if self.tracked_path.lower().rstrip('/') != expected_path.lower().rstrip('/'):
                self.tmdb_id = ''
                self.media_type = ''
        except Exception as exc:
            xbmc.log(f'[RyuStream] watched playback start: {exc}', xbmc.LOGDEBUG)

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
        except Exception as exc:
            xbmc.log(f'[RyuStream] watched playback finish: {exc}', xbmc.LOGDEBUG)

    def onPlayBackEnded(self):
        self._save_if_completed(ended=True)

    def onPlayBackStopped(self):
        self._save_if_completed()


def _monitor_next_episode():
    monitor = xbmc.Monitor()
    player = RyuPlayer()
    last_path = ''
    while not monitor.abortRequested():
        try:
            if _setting('scrape_next_episode_prompt') == 'false' or not player.isPlayingVideo():
                last_path = ''
                monitor.waitForAbort(1.0)
                continue

            playing_path = player.getPlayingFile()
            tracked_path = _setting('next_episode_track_path')
            if not playing_path or playing_path.lower() != tracked_path.lower():
                monitor.waitForAbort(1.0)
                continue
            if playing_path != last_path:
                last_path = playing_path

            tmdb_id = _setting('next_episode_track_tmdb_id')
            season = _setting('next_episode_track_season')
            episode = _setting('next_episode_track_episode')
            if not (tmdb_id and season.isdigit() and episode.isdigit()):
                monitor.waitForAbort(1.0)
                continue
            try:
                choice = max(0, min(7, int(_setting('scrape_next_episode_minutes') or '3')))
            except ValueError:
                choice = 3
            minutes = (1, 2, 3, 5, 10, 15, 20, 30)[choice]

            total = player.getTotalTime()
            current = player.getTime()
            remaining = total - current
            already_prompted = _setting('next_episode_prompted_path') == playing_path
            if total > 0 and 0 < remaining <= minutes * 60 and not already_prompted:
                # Mark before dispatch so the one-second monitor loop cannot open duplicates.
                ADDON.setSetting('next_episode_prompted_path', playing_path)
                query = urllib.parse.urlencode({
                    'action': 'ask_next_episode',
                    'tmdb_id': tmdb_id,
                    'season': season,
                    'episode': episode,
                    'title': _setting('next_episode_track_title') or 'TV Show',
                })
                xbmc.executebuiltin(f'RunPlugin({PLUGIN_URL}?{query})')
        except Exception as exc:
            xbmc.log(f'[RyuStream] next-episode monitor: {exc}', xbmc.LOGWARNING)
        monitor.waitForAbort(1.0)


if __name__ == '__main__':
    _launch_on_kodi_start()
    _monitor_next_episode()
