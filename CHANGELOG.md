## v3.4.91 (2026-12-12)
- Added auto-show poster & clearlogo player overlay

## v3.4.91 (2026-12-12)
- Bug fixes and performance improvements

## v3.4.90 (2026-12-12)
- Bug fixes and performance improvements

## v3.4.89 (2026-12-12)
- Bug fixes and performance improvements

## v3.4.89 (2026-12-12)
- ข้อความอัปเดต (Changelog Note)

## [3.4.59] - 2026-12-05

### Improved
- Split MDBList watchlist, collection, and custom list browsing into separate Movies and TV Shows entries.
- Split Trakt personal custom lists by Movies and TV Shows and load all pages of selected lists.

## [3.4.58] - 2026-12-05

### Added
- Expanded My Lists with Trakt watchlist, collection, watched movies/shows, and custom lists.
- Added Simkl Plan to Watch, Watching, Completed, On Hold, and Dropped shelves for shows/anime, plus completed movies.
- Added WeTrakr planning, watching, waiting, playing, paused, watched, dropped, favorites, and custom lists.
- Added MDBList watchlist, collection, and custom-list access with cursor pagination.
- Added WeTrakr API key/version headers and paginated status/custom-list retrieval, following RedLight's API behavior.

## [3.4.52] - 2026-12-04

### Improved
- Cache summary shows cached / checked hash counts separately for AD, RD, TB, and PM.
- Disabled, unauthorized, and failed providers have explicit status labels.

### Fixed
- AllDebrid instant-cache lookup now POSTs hashes in BetterPOV's API request format.
- Real-Debrid cache lookup checks the account instant-availability endpoint, with BetterPOV's Torrentio and Debrid Media Manager checks as fallbacks.
- TorBox cache checks use BetterPOV's POST JSON request format and parse the provider's cached-hash list.
- Cache checks use a new namespace so stale results cannot hide hits.

### Added
- Real-Debrid cache detection uses BetterPOV's Torrentio and Debrid Media Manager availability checks.
- Enabled providers show independent CACHED / UNCACHED rows for each stream.

## [3.4.51] - 2026-12-04

### Fixed
- TorBox torrent creation now uses the API-required `multipart/form-data` request format.

### Improved
- TorBox HTTP errors include the API's response detail when available, making 403 account/plan restrictions distinguishable from request errors.

## [3.4.50] - 2026-12-04

### Fixed
- Playback now hands the resolved URL and Kodi ListItem directly to the player, following BetterPOV's playback flow.
- The video playlist remains populated so next-episode queueing continues to work.

## [3.4.49] - 2026-12-04

### Fixed
- Playback fallback exhausts the selected provider's sources before moving to the next provider.
- Resolution progress is shown without repeated provider error popups.

## [3.4.48] - 2026-12-04

### Fixed
- External scraping now checks Kodi's translated add-ons directory, and missing CocoScrapers is reported clearly.
- New installations default to Hybrid mode to search internal and external sources.
- Cached provider rows fall back to other enabled Debrid providers when the selected provider cannot resolve the link.

## [3.4.47] - 2026-12-04

### Improved
- Provider rows display the simpler `CACHED / AD` or `UNCACHED / TB` status labels.
- Provider API failures remain visible in the summary; affected `UNCACHED` labels mean no cache was confirmed by the check.

## [3.4.46] - 2026-12-04

### Fixed
- Each authorized provider now gets its own stream row with explicit `CACHED / AD`, `UNCACHED / RD`, `CHECK FAILED / TB`, or equivalent status.
- Selecting a provider row resolves only through that provider, matching the provider shown in the row.
- Real-Debrid cache labels clarify that the check covers the user's account cloud; the public global instant-availability check is unavailable.

## [3.4.45] - 2026-12-04

### Fixed
- Removed the global provider badge list from every stream row. Each verified cached result now shows only its own provider, and multi-provider hits remain separate selectable rows.
- Uncached results now show cache verification status instead of misleading RD/AD/TB badges.

## [3.4.44] - 2026-12-04

### Fixed
- Cached hits from multiple Debrid accounts now show as separate selectable entries labeled AD, RD, TB, or PM, instead of appearing combined on a single source.

### Added
- AllDebrid instant availability checking that does not add magnets to the user's cloud.
- Cached entries sort first by provider (AD, RD, TB, PM), then by 4K, 1080p, and 720p; entries at the same quality sort by file size, largest first.

v3.4.38 (2026-12-02)
- Fixed: TorBox ([TB]) cache check and stream link resolution error
- Improved: Debrid resolver error handling and stability

## [3.4.41] - 2026-12-02

### Added / Improved
- **Auto-Fallback Source Playback**: When selecting a stream source whose link fails to resolve (HTTP 403, uncached, or invalid link), RyuStream now displays a brief notification ("Link failed, trying next source...") and automatically falls back to resolve and play the next available source in the list (up to 5 subsequent sources).
- **TorBox API v1 Fixes (HTTP 403)**: Added proper `User-Agent` headers (`RyuStream/3.4.40+`) and verified endpoint token verification for TorBox v1 API (`createtorrent`, `mylist`, `requestdl`) to prevent HTTP 403 Forbidden errors.


## [3.4.40] - 2026-12-02

### Fixed & Improved
- Verified and fully aligned TorBox cache check (`/torrents/checkcached` with `?hash=...&format=object` and `Authorization: Bearer <token>`) and link resolution pipeline (`/torrents/createtorrent` -> `/torrents/mylist` -> `/torrents/requestdl`) with TorBox API v1.
- Enhanced TorBox API error handling: API `detail` messages are now clearly displayed on Kodi screen and logged to `xbmc.log`.
- Updated add-on version to 3.4.40.

## [3.4.39] - 2026-12-02

### Added
- Restored the Buy Me a Coffee card in Debrid Cloud, including keyboard focus and a QR code to https://buymeacoffee.com/ryustream.

## [3.4.38] - 2026-12-02

### Fixed
- Fixed TorBox playback by retrieving the added torrent's file list and requesting a download link for the selected video file.

### Updated
- Clarified that WeTrakr does not expose watched history to add-ons. Watched badges use RyuStream's local playback history, Trakt, and Simkl.

v3.4.37 (2026-12-01)
- Added: Visual watched badge (✓ WATCHED) directly on poster cards in custom WindowXML UI
- Added: Automatic local watch history tracking in SQLite (works even with WeTrakr)
- Fixed: Simkl and Trakt watched indicators sync across Home and Cloud Lists
- Improved: Marked CocoScrapers strictly optional in repository metadata

# RyuStream Changelog

Updates are listed from newest to oldest. / บันทึกการอัปเดตเรียงจากเวอร์ชันล่าสุด

## [3.4.37]

### Added

- Show a watched badge on watched movie and TV posters.
- Mark home and cloud list items from Simkl, Trakt, or local watched history.
- Save completed RyuStream playback to local watched history.

## [3.4.36]

### Updated

- Check server cache for enabled TorBox and Premiumize accounts; confirmed hits appear first.
- Run provider cache checks in the background to keep Kodi responsive.

## [3.4.34]

### Added

- **Debrid provider badges:** Stream rows show badges for enabled and authorized Real-Debrid, AllDebrid, TorBox, and Premiumize accounts.
- **Watched indicators:** Trakt and Simkl watched movies and shows can display Kodi's native watched checkmark. Results use a short SQLite cache to keep browsing responsive.
- **WeTrakr authorization:** Added a WeTrakr card and QR device authorization to the Watchlist Sync area.
- **Next episode prompt:** RyuStream can ask a configurable number of minutes before a TV episode ends whether to scrape its next episode. Confirming opens the stream picker and queues the selected stream to play after the current episode. Choosing No dismisses the prompt and leaves the current episode playing.
- **Kodi startup launch:** On first opening RyuStream, users are asked once whether it should launch when Kodi starts. The choice can be changed later in Settings → Startup; it is off by default unless enabled.

### Settings

Open **Kodi → Add-ons → My add-ons → Video add-ons → RyuStream → Configure → Startup** to change automatic launch. Open **Playback & Scraper** to enable or disable the next episode prompt and choose when it appears (1, 2, 3, 5, 10, 15, 20, or 30 minutes before the end).

### ภาษาไทย

- **ป้ายผู้ให้บริการ Debrid:** แสดงป้าย Real-Debrid, AllDebrid, TorBox และ Premiumize ที่เปิดใช้และเชื่อมต่อแล้วในแต่ละรายการสตรีม
- **สัญลักษณ์ดูแล้ว:** รองรับเครื่องหมายดูแล้วของ Kodi จากประวัติ Trakt และ Simkl โดยเก็บผลไว้ชั่วคราวใน SQLite เพื่อให้เลื่อนดูรายการได้รวดเร็ว
- **เชื่อมต่อ WeTrakr:** เพิ่มการ์ดและการยืนยันบัญชีด้วย QR Code ในส่วน Watchlist Sync
- **ถามก่อนจบตอน:** ตั้งให้ถามว่าจะ scrape ตอนถัดไปก่อนตอนปัจจุบันจบกี่นาทีได้ เมื่อเลือก Yes จะเปิดหน้ารายการสตรีมและเพิ่มสตรีมที่เลือกเข้าคิวเพื่อเล่นหลังตอนปัจจุบัน ส่วน No จะปิดคำถามและเล่นตอนปัจจุบันต่อ

ตั้งค่าได้ที่ **Kodi → Add-ons → My add-ons → Video add-ons → RyuStream → Configure → Playback & Scraper** เลือกเปิดหรือปิดคำถาม และกำหนดเวลา 1, 2, 3, 5, 10, 15, 20 หรือ 30 นาทีก่อนจบตอน
