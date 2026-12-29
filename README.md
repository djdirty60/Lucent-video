<p align="center">
  <img src="plugin.video.lucent/icon.png" width="128" alt="Lucent Video icon">
</p>

<h1 align="center">Lucent Video</h1>

<p align="center">
  Movies and series for Kodi – made for the <a href="https://github.com/djdirty60/Lucent">Lucent</a> skin, working in any skin.<br>
  <b>1.0.46</b> · Kodi 20 and newer · MIT licence
</p>

<p align="center">
  <img src="docs/sources.jpg" width="820" alt="Choosing a source">
</p>

---

## What it does

**Browse**
- Trending, popular, top rated, now playing, decades, genres, studios and awards (Oscars, Emmys, Palme d'Or) – all from TMDB.
- Streaming services, a calendar of new episodes, new seasons announced, and *coming soon* from your watchlist.
- Collections, films and series per country (22 countries), and your TMDB account's own lists.
- **Kompas** learns from your ratings and suggests what to watch. *What shall we watch?* helps when you can't decide.
- **Dolby Vision FEL films:** the public FEL lists, with *On your lists in FEL* first, and an optional notice when a film from your lists turns out to be FEL.
- **Cinema night:** say how much time you have, and Lucent pairs a film from your watchlist with a short episode before it, like a short film before the main feature.

**Play**
- With your own sources: an AIOStreams address (with its debrid, Easynews and Usenet results), Easynews (also its own search), TorBox, Real-Debrid, AllDebrid, Premiumize, or the scraper packs CocoScrapers, FenomScrapers and OpenScrapers. Lucent Video ships no sources of its own.
- **Usenet, built in.** Your own Newznab indexers and NNTP providers (with up to three backup providers, asked in the order you set: a block account can be the last resort), no download client needed: the film plays straight from Usenet while it streams, also from RAR and 7z releases.
  - Before you choose, the best releases are checked at your provider: *✓ complete* or *97% complete*, and the audio and subtitle languages that are really inside the file.
  - Season packs play the right episode straight from the pack.
  - The optional fast reader **vfs.lucent** (Android, Linux including CoreELEC / LibreELEC, and Windows) reads in parallel, skips at once using the film's own index, and lets chapter pictures wait for the film.
  - A statistics screen shows per provider and per indexer the data, speed, latency, missing articles and searches.
- **Smart ranking.** Picture comes first (resolution, Dolby Vision, HDR, IMAX), then sound (Atmos, TrueHD, channels). Dolby Vision with HDR goes above Dolby Vision only, a season pack above an equal single episode, dubbed releases below the original language, and red flags always to the bottom. *Why on top?* explains the choice, and you can set your own order.
- **Reads release names well:** all common spellings of sound and picture (TrueHD, DTS-HD MA, DTS:X, DD+ Atmos/DDPA, E-AC-3, FLAC, PCM, BD-REMUX, DVDRip, 2CH/6CH/8CH …) become clear badges.
- **Knows what is really in the file.** For Blu-ray files with Dolby Vision, Lucent reads the start of the file and labels it **FEL** or **MEL** – for Usenet, Easynews and AIOStreams (cached debrid, and Easynews and Usenet through AIOStreams). When AIOStreams has read a file itself, its real audio and subtitle languages and its Dolby Vision profile become badges too.
- Easynews waits a moment and tries again when it is busy, instead of giving no sources.
- Sources for the next episode, or for *tonight*, are looked up beforehand, so playback starts at once.

**While watching**
- **Skip intro, recap, preview and credits** with [TheIntroDB](https://theintrodb.org) and [IntroDB](https://introdb.app), and a button to report a missing intro.
- **Stay seated:** a card tells you when a film has a scene during or after the credits.
- **Pause recap:** after a long pause it shows the last lines that were said.
- **Next episode** card at the credits.
- **Built-in subtitles** from OpenSubtitles and SubDL, with no separate subtitle add-on needed. It picks one by itself, can show two at once, and has *What did they say?* (10 seconds back, with subtitles).

**Keep track**
- Trakt, Simkl, PunchPlay or MDBList as your account: scrobbling, watched, resume points, watchlist, ratings, continue watching and next up. Moving from one to the other is built in. Without an account it keeps track on this device only.
- MDBList and Floppy lists, and you choose which lists you see.
- Rows for your Home screen in any skin, filled and refreshed by themselves.

**Kodi library**
- Put films and series in Kodi's own library, kept up to date by themselves. Lucent writes standard .nfo files with only the TMDB address, like other add-ons, so Kodi's own scraper fetches titles, plots, posters and episodes online. Lucent never refreshes them behind your back: artwork you choose yourself stays.
- In the library's menu: choose a source, watched, watchlist, *Ready for tonight*, the marathon planner and *Get the season ready*. In the Lucent skin these sit at the top of the menu.

**Extras**
- **Homey movie night:** lights down when a film starts, slowly up at the credits. See [README-HOMEY.md](README-HOMEY.md) (Nederlands: [LEESMIJ-HOMEY.md](LEESMIJ-HOMEY.md)).
- Type with your phone, a marathon planner, and backups of your settings.
- **Your year of watching:** hours watched, and how much of it was Dolby Vision, FEL and HDR.
- **What's new** lists every update, in English and Dutch.

<p align="center">
  <img src="docs/skip-intro.jpg" width="400" alt="Skip intro">
  <img src="docs/stay-seated.jpg" width="400" alt="Stay seated: a scene after the credits">
  <br>
  <img src="docs/pause-recap.jpg" width="400" alt="Pause recap">
  <img src="docs/next-episode.jpg" width="400" alt="Next episode">
</p>

---

## Install

**The easy way: add a source in Kodi**
1. In Kodi go to **Settings → File manager → Add source**.
2. Choose **<None>**, type `https://djdirty60.github.io/Lucent/`, and name it **Lucent**.
3. Go to **Add-ons → Install from zip file → Lucent → repository.lucent.zip**.
4. Go to **Add-ons → Install from repository → Lucent Repository → Video add-ons → Lucent Video → Install**.

**Or with the zip file**
1. Download [`repository.lucent.zip`](https://github.com/djdirty60/Lucent/raw/main/repository.lucent.zip) and copy it to your device.
2. In Kodi go to **Add-ons → Install from zip file** and choose `repository.lucent.zip`.
3. Go to **Add-ons → Install from repository → Lucent Repository → Video add-ons → Lucent Video → Install**.

Installing from zip needs **Settings → System → Add-ons → Unknown sources** switched on.

When you open Lucent Video, a setup assistant walks you through the TMDB key, your sources and your account. Kodi keeps Lucent Video up to date through the Lucent Repository.

**You need:**
- a free TMDB API key;
- at least one source from the list above;
- optionally a Trakt or Simkl account.

## Other skins

Lucent Video is made for the Lucent skin, but its own windows (choosing a source, skip intro, subtitles …) also work in other skins. Outside Lucent they use fixed colours and common fonts, so they look a little simpler.

This is how it looks in **Estuary**, Kodi's default skin:

<p align="center">
  <img src="docs/estuary-sources.jpg" width="400" alt="Choosing a source in Estuary">
  <img src="docs/estuary-skip-intro.jpg" width="400" alt="Skip intro in Estuary">
  <br>
  <img src="docs/estuary-stay-seated.jpg" width="400" alt="Stay seated in Estuary">
  <img src="docs/estuary-next-episode.jpg" width="400" alt="Next episode in Estuary">
  <br>
  <img src="docs/estuary-pause-recap.jpg" width="400" alt="Pause recap in Estuary">
</p>

## Privacy

Lucent Video runs on your own device and has no server. Keys and sign-in tokens stay in Kodi's add-on data folder and are never written to the log.

Lucent uses Trakt but is not endorsed or certified by Trakt. Film and series data come from TMDB; this product uses the TMDB API but is not endorsed or certified by TMDB.

## Feedback

Please report bugs and ideas in the [issues of this repository](https://github.com/djdirty60/Lucent-video/issues). *Make an error report* in the settings makes a report you can attach; it holds no keys or addresses.

## Made with AI

Lucent Video is designed and tested by Wilfried van der Voort (djdirty60). The code was written with the help of Claude, an AI by Anthropic.

---

<details>
<summary><b>For developers</b></summary>

- `plugin.video.lucent/` – the add-on itself.
- `repo/` – the Kodi repository folder that the Lucent Repository reads (also holds the vfs.lucent builds).
- vfs.lucent (GPL-2.0-or-later, based on Angelitto's vfs.tmdbm) is built by GitHub Actions on the `vfs-lucent-build` branch: Android (armv7, arm64), Linux (armv7, aarch64, x86-64) and Windows (x86-64), each for Kodi 21 and Kodi 22.
- The public actions for other add-ons and skins are listed in [plugin.video.lucent/README.md](plugin.video.lucent/README.md).

**Publishing a new version**

1. Put the new add-on folder (with `icon.png`) somewhere, for example `/tmp/plugin.video.lucent`.
2. Run `python3 tools/build_repo.py /tmp/plugin.video.lucent .`. This copies the source and rebuilds `repo/`.
3. Check that no keys or tokens are in the change, then commit and push to `main`.
4. Kodi picks up the new version through the Lucent Repository by itself.

</details>
