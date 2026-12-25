> [!NOTE]
> This is a plugin for Libre Panel, all credits for the app belong to them.
> You can install it here: https://github.com/syntensa/libre-panel

# Music Player

Puts the song you are playing on a Libre Panel screen: the Spotify Canvas looping in the
square on the left, the words in time on the right, and under them the record, the progress
and the time left. Built for the 8.8" bar (1920x480) but it draws at any size.

*KEY FEATURES*
- Line-synced lyrics from multiple providers (lrclib.net, then NetEase) — no account, no key, cached on disk.
- Spotify Canvas video when you give it your `sp_dc` cookie; the album cover rests there when a song has no Canvas.
- Light colour follows the artwork (tested on the Lian Li Universal Screen 8.8" only).
- Clean, minimal, Spotify-inspired layout in the Spotify font when you drop it in.
- Takes the screen over while something plays, and gives it back the moment you pick another theme in the app.
- Lightweight: about 100 MB of RAM for the whole plugin host.

*EXAMPLE IMAGES*

<img width="1580" height="640" alt="1798234548677" src="https://github.com/user-attachments/assets/95b7909a-e50f-4941-9d58-fb94addf9761" />
<img width="1580" height="640" alt="1798235216769" src="https://github.com/user-attachments/assets/aeadd32f-ae90-4fb9-ab25-68d23cb512da" />
<img width="1580" height="640" alt="1798235265688" src="https://github.com/user-attachments/assets/d3424883-0dbe-4bf5-9523-a4ee597ee1ba" />

## Install

You need Libre Panel itself running with a panel connected, and the Spotify desktop app:
the plugin reads the system's "what is playing" report, so it shows whatever SMTC reports.

**One line**, in PowerShell (quit Libre Panel first):

```powershell
iwr -useb https://raw.githubusercontent.com/jackychan4891-2/Music-Player-Plugin-for-Libre-Panel/main/scripts/install-online.ps1 | iex
```

It downloads the archive of the version named inside the script, copies the plugin into
Libre Panel's settings folder, and writes an empty secrets file if you have none. Read the
script before piping it: [scripts/install-online.ps1](scripts/install-online.ps1).

**Or by hand**, from the release download
([Music-Player-v1.0.0.zip](https://github.com/jackychan4891-2/Music-Player-Plugin-for-Libre-Panel/releases/download/v1.0.0/Music-Player-v1.0.0.zip),
which unpacks to one folder):

1. Unzip it, and quit Libre Panel (tray icon -> Quit). The plugin host caches Python, so a
   running app keeps old code.
2. `powershell -ExecutionPolicy Bypass -File scripts\install.ps1`
3. Turn the service on: Settings -> Services -> `spotify_canvas`, or in `config.toml`

   ```toml
   [services]
   enabled = ["spotify_canvas"]
   ```

4. Start Libre Panel again and play something. Settings -> Themes shows **Music Player**;
   pick it to keep it up, or let the plugin bring it up itself.

`install.ps1` copies `plugin\spotify_canvas` into the settings folder (the one holding
`config.toml`; `libre-panel config path` prints it). Doing that yourself is all installing
is: `<settings>\plugins\spotify_canvas\plugin.toml`, and the package beside it.

To check it landed: `libre-panel plugins` lists the plugin and says whether it loads, and
`libre-panel preview spotify-canvas --live -o now.png` draws one frame to a file.

## Lyrics

Nothing to configure. Words are looked up by title, artist, album and length — lrclib.net
first, NetEase (`music.163.com`) when lrclib has nothing — and the file that answered is kept
in the plugin's data folder, so a song played again is on the panel at once.

Lines that are credits rather than words (`作词 : …`, `Guitar: …`) are dropped, as is a title
written as the first line. When neither source has the track, the panel shows the song without
words and the log says so.

Which sources are used, and in what order, is an option:

```toml
[services.spotify_canvas]
lyrics_sources = ["lrclib", "netease"]
lyrics = true
```

## Canvas video

Optional, and the only part that needs keys. Without it the square holds the album cover and
everything else works.

1. Put your Spotify keys in `<settings>\private\spotify.toml` (the installer creates the file).
   Never put them in `config.toml`: that file is copied into backups and settings exports.

   ```toml
   sp_dc = "..."          # open.spotify.com's cookie: browser DevTools -> Application -> Cookies
   client_id = "..."      # a Personal-tier app at developer.spotify.com
   client_secret = "..."
   ```

2. Have `ffmpeg` available. Libre Panel's own download usually carries it next to the app; the
   plugin looks there first and then in `PATH`.

The Canvas itself comes from Spotify's own `canvaz-cache` endpoint. `sp_dc` alone mints an
account token but no Web API quota, so the track's `spotify:track:` id is looked up with your
Personal app keys by title, artist and length; a track whose id was found once is kept on disk.
Frames are decoded once per track at `[services.spotify_canvas] fps`/`size` and the five most
recent tracks are kept, so a song played again is instant.

The desktop token is minted from `sp_dc` with Spotify's rotating TOTP seed, which the plugin
reads from a community mirror ([xyloflake/spot-secrets-go](https://github.com/xyloflake/spot-secrets-go))
instead of shipping a copy that goes stale; it needs no key of yours, and only that one file
is fetched.

```toml
[services.spotify_canvas]
canvas = true
fps = 12
size = 432
```

## The takeover, and how to stop it

While a song plays, the plugin asks the panel to show Music Player. Thirty seconds after
Spotify stops, it lets go.

Pick another theme in the app at any time and the plugin steps down at once — the change you
just made is what you want, so it stays out of the way until you pick **Music Player** there
again or restart. Nothing to unbind. To turn the takeover off entirely:

```toml
[services.spotify_canvas]
theme = false
```

## Light ring

While the theme is up, the LEDs follow the colour the screen paints its backdrop with — the
artwork's own, per track. The Lian Li ring only reads `[services.lightring]` from
`config.toml`, so that is where the colour goes; the plugin puts the section back as it found
it when the theme lets go and writes nothing while it is not showing. Turn it off with
`ring = false`. Tested only on the Lian Li Universal Screen 8.8"; on other hardware nothing is
connected to that section, and the plugin just edits a file the app ignores.

## The font

The layout is drawn in Spotify's Circular font, and the three `CircularSpotifyText-*.otf` files
are **not** in this repository — Circular belongs to Spotify and cannot be shipped with a plugin.
If you have a licence for it, drop the files into
`plugin\spotify_canvas\spotify_canvas\themes\spotify-canvas\fonts\` and restart. Without them
the theme falls back to the font Libre Panel draws with by default: same layout, plainer words.

## Options

All of them live under `[services.spotify_canvas]` in `config.toml` (or in Settings -> Services):

| option | default | |
|---|---|---|
| `theme` | `true` | bring Music Player up while a song plays |
| `lyrics` | `true` | look words up at all |
| `lyrics_sources` | `["lrclib", "netease"]` | which sources, in order |
| `canvas` | `true` | fetch Canvas videos (needs the keys above) |
| `fps` | `12` | frames decoded per second of Canvas, 4 to 30 |
| `size` | `432` | the square's side in pixels |
| `ring` | `true` | follow the backdrop colour with the LEDs |

## Uninstall

```powershell
powershell -ExecutionPolicy Bypass -File scripts\uninstall.ps1
```

It removes the plugin folder and leaves your secrets alone. Take `spotify_canvas` out of
`[services] enabled` if you put it there by hand, and restart. If the app was killed rather
than quit while the ring was following a colour, the `[services.lightring]` section may still
say `mode = "color"` with that colour: set it back to your own and the ring forgets it.

## Troubleshooting

- **Nothing shows.** Is the service enabled? Is Spotify desktop running and playing? The plugin
  follows the system media session, not the browser.
- **The square shows the cover, never a video.** No `sp_dc`, no `client_id`/`client_secret`, or
  no `ffmpeg`. The log names which.
- **No words for a song.** Expected when neither source has that track; the log says
  `no synced lyrics for <artist> — <title>`.
- **It looks wrong on my panel.** The layout is built for 1920x480; `theme.json` holds the
  widget boxes and the screen's `options` hold the square's size and position.
- **Log.** `<settings>\logs\libre-panel.log` — the plugin writes what it found there:
  `lyrics: lrclib, 44 lines`, `canvas: ...`, `theme: the app asks for ... — the takeover lets go`.

## Licence

GPL-3.0-or-later, to match Libre Panel. Spotify, Circular and the Canvas name belong to
Spotify AB; this plugin is not affiliated with or endorsed by them, and it talks to your own
account with your own cookie. Your secrets stay in `private\spotify.toml`, which this plugin
never copies into `config.toml`, the log, or anywhere else.
