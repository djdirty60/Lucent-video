# Lucent Video: werkafspraken voor Claude

Deze repo is de Kodi-add-on **Lucent Video** (`plugin.video.lucent`), het Kodi-repository-mapje `repo/` en **Lucent Trailers**.
De skin (`skin.lucent`) staat in een andere repo. Alleen de skin-chat publiceert de skin.

## Taal
- Schrijf tegen de maker altijd in gewoon Nederlands, stap voor stap.
- Teksten voor GitHub (issues, README) en Reddit schrijf je in het Engels.
- Elke tekst in de add-on heeft Nederlands én Engels (`util.T(nl, en)`, whatsnew, `<news>`).

## Hoe je werkt
- Doe alleen wat gevraagd is. Leg keuzes voor en beslis niet zelf.
- Bij een probleem dat hij meldt:
  - kijk eerst in zijn rapport (het log) en in de code;
  - geef hem of zijn instellingen nooit de schuld zonder bewijs;
  - zeg wat je echt hebt gecontroleerd en wat niet.
- Heb je hem om iets gevraagd (rapport, log, foto), wacht dan tot het er is. Verander in de tussentijd niets en publiceer niets.
- Kijk foto's en bijlagen echt goed na.
- Een opdracht van de skin-chat staat als `opdracht-…`-doc in het claude.ai-project. Het antwoord gaat in een `antwoord-…`-doc, met het versienummer erin.

## Privacy en sleutels (de repo is openbaar)
- Nooit geheime sleutels in de code. De enige uitzondering is de ingebouwde TMDB-sleutel (`keys.py`, gekopieerd naar Lucent Trailers).
- De MediUX Client ID is niet geheim. Een Client Secret komt nooit in de code of in een chat.
- In logs komen nooit adressen, sleutels, e-mail of inloggegevens. Ook geen echte inloggegevens in tests of docs.
- Zet niets op GitHub (issues, comments) zonder zijn OK. Antwoorden op issues mogen wel.

## Een nieuwe versie publiceren
Je mag nieuwe Lucent Video-versies publiceren zonder het te vragen, maar alleen na de tests. Meld het daarna.

1. Schrijf de nieuwsregels in een JSON-bestand en draai `python3 tools/release.py prepare NOTES.json`.
   - Dit zet de versie, `<news>` (EN en nl_NL), whatsnew.json en de README-regel.
   - Elke "at" in whatsnew is de echte UTC-tijd, en een hogere versie heeft altijd een latere tijd.
2. Draai `python3 tools/check_release.py`. Dat moet eindigen met **ALLES GOED**.
   - Het controleert: XML, het nieuws, de whatsnew-tijden, de README, pyflakes, de zeven tests in `tools/` en of er sleutels zijn toegevoegd.
3. Draai `python3 tools/release.py build`.
4. Commit en push: `git push https://github.com/djdirty60/Lucent-video.git main`.
5. Draai `python3 tools/release.py verify`. Die wacht 5 minuten (CDN van raw.githubusercontent) en vergelijkt de online zip.
   - Pas bij **ONLINE OK** zeg je dat de versie online staat.

De hook `.claude/hooks/before_push.py` houdt een push tegen als stap 2 niet goed is.

## Tests
- Alle tests draai je met `PYTHONPATH=tools/kodistub:plugin.video.lucent/resources/lib python3 tools/<test>.py`.
- `ranking_test.py`: de volgorde van bronnen.
- `name_test.py`: het lezen van release-namen.
- `aio_test.py`: AIOStreams-gegevens, met nep-antwoorden.
- `busy_test.py`: wat Lucent doet als Trakt te druk is (HTTP 429), en dat de kijkgeschiedenis alleen opnieuw gelezen wordt als er iets veranderd is, met nep-antwoorden.
- `drop_test.py`: een serie laten vallen en terughalen (Trakt, Simkl, MDBList), met nep-antwoorden.
- `speed_test.py`: de wekelijkse snelheidsmeting (nooit tijdens zoeken of kijken), met een klein eigen servertje.
- `skip_test.py`: intro en aftiteling via TheIntroDB en IntroDB, met nep-antwoorden.
- Test een rangorde altijd met een profiel dat echt sorteert (`ranking.presets()["fel"]` of `["best"]`). Het profiel "Zoals AIOStreams" laat de volgorde staan zoals hij binnenkomt.
- Niet op zijn kastje getest? Zeg dat er altijd bij.

## Schermen bekijken
- `tools/shots/run.sh estuary` (of `lucent`) opent Lucents eigen schermen in een echte Kodi 20.5 met verzonnen gegevens. De foto's komen in `/tmp/lucent-shots`.
- Laat hem een foto alleen zien als het het echte resultaat is. Zeg erbij dat het Kodi 20 op Linux is, niet zijn Cube met Kodi 22.
