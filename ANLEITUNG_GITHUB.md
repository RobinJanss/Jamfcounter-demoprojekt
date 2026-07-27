# Anleitung: Vom Ordner zum professionellen GitHub-Repository
# (Diese Datei ist nur fuer dich - steht in der .gitignore und wird nicht gepusht)

Gesamtdauer: ca. 20-30 Minuten. Alle Befehle im Terminal ausfuehren
(Mac: Programm "Terminal"; Windows: "Git Bash" nach der Git-Installation).


## Schritt 0: Voraussetzungen (einmalig)

1. GitHub-Account: https://github.com/signup
   - Nutzername mit Bedacht waehlen - der steht spaeter in deiner Bewerbung.
     Gut: robinmueller, robin-dev. Schlecht: xX_robin_Xx
2. Git installieren:
   - Mac: Terminal oeffnen, `git --version` eingeben. Falls nicht installiert,
     bietet macOS die Installation automatisch an.
   - Windows: https://git-scm.com/download/win (Standardeinstellungen ok)
3. Git einmalig konfigurieren (Name erscheint in jedem Commit):
   ```
   git config --global user.name "Robin Nachname"
   git config --global user.email "deine@mail.de"
   ```
   Wichtig: Dieselbe Mail wie im GitHub-Account verwenden, sonst werden
   Commits nicht deinem Profil zugeordnet (gruene Kaestchen!).


## Schritt 1: Vorbereitung des Ordners

1. Diesen Ordner (jamf-counter-portfolio) an einen dauerhaften Ort legen,
   z.B. ~/Projekte/jamf-counter
2. LICENSE oeffnen und "Robin" durch deinen vollen Namen ersetzen
3. Sicherheits-Check (Pflicht!):
   - KEINE instanzen.txt im Ordner (nur instanzen.example.txt)
   - In keiner Datei echte Schul-URLs, Network-IDs, API-Keys oder das
     Cloud-Passwort
   - Schnelltest im Terminal (im Projektordner):
     ```
     grep -ri "kmz-kn" . ; grep -ri "MASTER_PASSWORT=" . | grep -v example
     ```
     Beide Befehle duerfen nichts Echtes finden.


## Schritt 2: Lokales Repository mit sauberer Commit-Historie

Im Projektordner:

```
git init
```

Statt alles in einen Riesen-Commit zu werfen, bauen wir die Historie so auf,
wie das Projekt wirklich entstanden ist - das wirkt professionell und ist
ehrlich, denn genau in dieser Reihenfolge hast du es entwickelt:

```
# Commit 1: Kernfunktion
git add jamf_counter.py instanzen.example.txt .gitignore LICENSE
git commit -m "feat: parallel device query across Jamf School instances"

# Commit 2: Start-Skripte fuer Endnutzer
git add "Start Windows.bat" "Start Mac.command"
git commit -m "feat: double-click launchers for Windows and macOS"

# Commit 3: Doku und Screenshots
git add README.md docs/
git commit -m "docs: README with problem statement, demo mode and screenshots"
```

Pruefen: `git log --oneline` sollte 3 saubere Commits zeigen.

Hinweis zu den Commit-Prefixes (Conventional Commits - merken, wird bei
CODE/Firmen ueberall benutzt):
- feat:     neue Funktion
- fix:      Fehlerbehebung
- docs:     nur Dokumentation
- refactor: Code umgebaut, Verhalten gleich
- chore:    Aufraeumarbeiten, Konfiguration


## Schritt 3: Repository auf GitHub anlegen

1. https://github.com/new
2. Repository name: `jamf-counter`
3. Description (das erste, was jeder liest):
   `Device fleet reporting across 87 school MDM instances - zero-dependency Python with a hand-built xlsx writer`
4. Public auswaehlen
5. WICHTIG: Alle Haekchen leer lassen (kein README, keine .gitignore,
   keine License von GitHub erzeugen lassen - du hast alles schon lokal)
6. "Create repository" klicken


## Schritt 4: Hochladen (Push)

GitHub zeigt dir nach dem Erstellen die Befehle an - sie lauten:

```
git remote add origin https://github.com/DEIN-NUTZERNAME/jamf-counter.git
git branch -M main
git push -u origin main
```

Beim ersten Push fragt Git nach Login: Benutzername = GitHub-Name,
Passwort = NICHT dein Kontopasswort, sondern ein "Personal Access Token":
- GitHub > Settings > Developer settings > Personal access tokens >
  Tokens (classic) > Generate new token > Haken bei "repo" > erzeugen
- Token kopieren und als Passwort einfuegen (Mac/Windows merken sich das)


## Schritt 5: Repo-Seite professionell einrichten (5 Minuten, grosser Effekt)

Auf deiner Repo-Seite auf GitHub:

1. Zahnrad neben "About" (rechts oben):
   - Description eintragen (siehe Schritt 3)
   - Topics hinzufuegen: `python` `jamf` `mdm` `xlsx` `automation`
     `education` `apple`
   - Haken bei "Releases" und "Packages" kannst du entfernen (ungenutzt)
2. Pruefen, ob die README sauber rendert - besonders die zwei Screenshots.
   (Falls Bilder fehlen: sind die PNGs im docs/-Ordner mitgepusht?)
3. Auf deinem Profil (github.com/DEIN-NUTZERNAME):
   "Customize your pins" > jamf-counter anpinnen, damit es ganz oben steht.


## Schritt 6: Der Profi-Check (aus Recruiter-Sicht)

Geh die Repo-Seite durch, als waerst du ein CODE-Interviewer:
- [ ] Beschreibung + Topics sichtbar?
- [ ] README erklaert in den ersten 3 Zeilen, WAS es ist und WARUM?
- [ ] Screenshots laden?
- [ ] `python3 jamf_counter.py --demo` funktioniert nach frischem
      `git clone` auf einem anderen Rechner? (Der ultimative Test -
      probier es einmal in einem leeren Ordner aus:
      `git clone https://github.com/DEIN-NUTZERNAME/jamf-counter.git`)
- [ ] git log liest sich wie eine Geschichte, nicht wie ein Unfall?


## Ab jetzt: So arbeitest du weiter am Repo

Wenn du spaeter etwas verbesserst (z.B. das Zeitverlauf-Feature):

```
git add jamf_counter.py
git commit -m "feat: fleet history across saved report runs"
git push
```

Jede echte Verbesserung als eigener Commit mit sinnvoller Message - genau
das laesst ein Repo lebendig und gepflegt aussehen. Ein Repo mit Commits
ueber mehrere Wochen wirkt staerker als ein einmaliger Upload.


## Haeufige Stolperfallen

- "Permission denied" beim Push -> Token statt Passwort verwenden (Schritt 4)
- Screenshots kaputt in der README -> Pfade sind case-sensitive:
  `docs/screenshot-overview.png` muss exakt so heissen
- Versehentlich instanzen.txt committed -> SOFORT: Datei loeschen reicht
  NICHT (Historie!). Alle betroffenen API-Keys in Jamf School neu erzeugen,
  dann Repo loeschen und frisch aufsetzen. Deshalb: Schritt 1.3 ernst nehmen.
- Umlaute kaputt im Terminal -> Dateien sind bewusst ohne Umlaute
  geschrieben, das ist ok so.
