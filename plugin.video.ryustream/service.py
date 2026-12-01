import time
import urllib.parse

import xbmc
import xbmcaddon


ADDON = xbmcaddon.Addon()
PLUGIN_URL = 'plugin://plugin.video.ryustream/'


def _setting(name):
    return ADDON.getSetting(name).strip()


def _launch_on_kodi_start():
    if _setting('auto_start_on_boot') == 'true':
        xbmc.sleep(1500)
        xbmc.executebuiltin('RunAddon(plugin.video.ryustream)')


def _monitor_next_episode():
    monitor = xbmc.Monitor()
    player = xbmc.Player()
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
