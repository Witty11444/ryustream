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
    _osd_was_playing = False
    _osd_start_ts = 0.0
    _osd_intro_hidden = False
    _osd_last_toggle = 0.0
    while not monitor.abortRequested():
        try:
            _is_playing = player.isPlayingVideo()
            _cur_file = (player.getPlayingFile() or '') if _is_playing else ''
            _ryu_file = _setting('watched_track_path')
            if _is_playing and _ryu_file and _cur_file.lower().rstrip('/') == _ryu_file.lower().rstrip('/'):
                _now = time.monotonic()
                _info_on = xbmc.getCondVisibility('Player.ShowInfo')
                if not _osd_was_playing:
                    _osd_was_playing = True
                    _osd_start_ts = _now
                    _osd_intro_hidden = False
                    if not _info_on and (_now - _osd_last_toggle) >= 0.8:
                        xbmc.executebuiltin('Action(Info)')
                        _osd_last_toggle = _now
                else:
                    _paused = xbmc.getCondVisibility('Player.Paused')
                    if _paused:
                        _osd_intro_hidden = True
                        if not _info_on and (_now - _osd_last_toggle) >= 0.8:
                            xbmc.executebuiltin('Action(Info)')
                            _osd_last_toggle = _now
                    else:
                        if not _osd_intro_hidden:
                            if (_now - _osd_start_ts) >= 6.0:
                                _osd_intro_hidden = True
                                if _info_on and (_now - _osd_last_toggle) >= 0.8:
                                    xbmc.executebuiltin('Action(Info)')
                                    _osd_last_toggle = _now
                        elif _info_on and (_now - _osd_last_toggle) >= 0.8:
                            xbmc.executebuiltin('Action(Info)')
                            _osd_last_toggle = _now
            elif not _is_playing:
                _osd_was_playing = False
                _osd_intro_hidden = False
            if _setting('scrape_next_episode_prompt') == 'false' or not _is_playing:
                last_path = ''
                continue
            playing_path = _cur_file
            tracked_path = _setting('next_episode_track_path')
            if not playing_path or playing_path.lower() != tracked_path.lower():
                continue
            if playing_path != last_path:
                last_path = playing_path
            tmdb_id = _setting('next_episode_track_tmdb_id')
            season = _setting('next_episode_track_season')
            episode = _setting('next_episode_track_episode')
            if not (tmdb_id and season.isdigit() and episode.isdigit()):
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
                ADDON.setSetting('next_episode_prompted_path', playing_path)
                query = urllib.parse.urlencode({'action': 'ask_next_episode', 'tmdb_id': tmdb_id, 'season': season, 'episode': episode, 'title': _setting('next_episode_track_title') or 'TV Show'})
                xbmc.executebuiltin(f'RunPlugin({PLUGIN_URL}?{query})')
        except Exception as exc:
            xbmc.log(f'[RyuStream] next-episode monitor: {exc}', xbmc.LOGWARNING)
        finally:
            monitor.waitForAbort(0.25)


if __name__ == '__main__':
    _launch_on_kodi_start()
    _monitor_next_episode()