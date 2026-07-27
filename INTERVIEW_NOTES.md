# Interview-Notizen: Jamf Counter (nur fuer dich, nicht ins Repo pushen)

## Die Story in 60 Sekunden (Deutsch)

"Im FSJ Digital am KreisMedienzentrum Konstanz betreuen wir die iPads von
Schulen im ganzen Landkreis - 87 eigenstaendige Jamf-School-Instanzen, jede
Schule hat ihre eigene. Es gibt kein zentrales Dashboard. Die simple Frage
'Wie viele Geraete verwalten wir eigentlich insgesamt?' bedeutete: sich in 87
Web-Konsolen einzeln einloggen und Zahlen abtippen. Ich habe ein Python-Tool
gebaut, das alle 87 Instanzen parallel ueber die API abfragt und daraus
automatisch einen Excel-Report mit Diagrammen erzeugt - Geraeteklassen,
Modelle, OS-Versionen. Die Instanzen-Liste synchronisiert sich aus einer
zentralen Cloud-Datei, neue Schulen traegt man einmal zentral ein. Aus
Stunden Handarbeit wurde ein Doppelklick."

## The story in 60 seconds (English)

"During my voluntary social year at the district media center in Konstanz we
manage iPads for schools across the whole district - 87 independent Jamf
School MDM instances, one per school, with no central dashboard. Answering
'how many devices do we actually manage?' meant logging into 87 web consoles
by hand. I built a Python tool that queries all 87 instances in parallel via
their APIs and generates an Excel report with charts - device classes,
models, OS versions. The instance list syncs from a central cloud file, so a
new school is added once, centrally. Hours of manual work became a
double-click."

## Technische Highlights (wenn nachgefragt wird)

1. **Zero Dependencies als bewusste Design-Entscheidung**
   Das Tool geht per Mail an nicht-technische Kollegen. "pip install" war
   keine Option. Alles laeuft mit der Python-Standardbibliothek - inklusive
   Excel-Export.

2. **Selbstgebauter xlsx-Writer**
   Eine .xlsx ist ein Zip-Archiv aus XML-Dateien. Ich erzeuge Workbook,
   Sheets, Styles und die Diagramme (OOXML DrawingML) direkt als XML - echte,
   in Excel editierbare Charts, keine eingebetteten Bilder. Details, die ich
   erklaeren kann: Donut mit Segment-Farben pro Datenpunkt, Labels unter 3%
   werden ausgeblendet, manuelles Plot-Area-Layout gegen abgeschnittene
   Achsenbeschriftungen.

3. **Parallelisierung mit Augenmass**
   ThreadPoolExecutor, aber auf 15 gleichzeitige Verbindungen gedeckelt -
   87 parallele Requests waeren unnoetig aggressiv gegenueber den Servern.

4. **Zentrale Liste mit Cloud-Sync**
   Passwortgeschuetzte Nextcloud-Freigabe; das Tool laedt die Liste beim
   Start ueber den public-WebDAV-Endpunkt (Freigabe-Token als Username),
   vergleicht, meldet Aenderungen und aktualisiert die lokale Datei mit
   Backup. Offline laeuft es mit dem letzten bekannten Stand.

5. **Defensive Datenverarbeitung**
   Die 87 Instanzen antworten in mindestens zwei API-Formaten. Geraetetypen
   kommen als "ipad", "iPad", "MacBook Air" oder gar nicht - Normalisierung
   ueber Schluesselwoerter, sonst zaehlt dieselbe Klasse doppelt.

## Fehler, aus denen ich gelernt habe (ehrlich erzaehlen - kommt gut an)

- **Stilles Verschlucken von Konfiguration:** Die erste Version las die
  Instanzen-Nummern 1,2,3,... und brach bei der ersten Luecke kommentarlos
  ab. Neue Eintraege wurden ignoriert, ohne Fehlermeldung. Lehre: Ein Tool
  muss laut sagen, was es ignoriert. Jetzt gibt es Warnungen fuer Duplikate,
  Luecken und sogar fuer als RTF gespeicherte Konfigs (TextEdit-Falle am Mac).
- **CSV mit Excel ist ein Minenfeld** (Trennzeichen haengt von der
  Regions-Einstellung ab) - deshalb der Umstieg auf echtes xlsx.
- **Versteckte Dateien (.env) am Mac** haben Nutzer verwirrt - Umbenennung
  in sichtbare instanzen.txt, Tool akzeptiert beide.

## Moegliche Fragen + Kurzantworten

**Warum kein pandas/openpyxl?**
Verteilung ohne Installation war Anforderung. Und ehrlich: den xlsx-Standard
selbst zu implementieren hat mir mehr beigebracht als eine Library zu nutzen.

**Warum Threads statt async?**
87 blockierende HTTP-Requests, I/O-bound, kein Streaming - ThreadPool ist
die einfachste korrekte Loesung. asyncio haette Komplexitaet ohne Mehrwert
gebracht (urllib ist nicht async; aiohttp waere eine Dependency).

**Wie geht ihr mit den API-Keys um?**
Zentrale Datei liegt in einer passwortgeschuetzten Nextcloud-Freigabe, nur
berechtigte Kollegen kennen Link+Passwort. Keys sind nie im Code, nie im
Repo (.gitignore), und die Freigabe laesst sich durch Passwortwechsel
jederzeit sperren.

**Was wuerdest du als naechstes bauen?**
Zeitverlauf ueber die gespeicherten Laeufe (Bestand pro Schule ueber Monate),
automatischer Monatslauf per Scheduler, Update-Ampel fuer veraltete
OS-Versionen.

## Repo aufsetzen (einmalig)

```bash
cd jamf-counter-portfolio
git init
git add .
git commit -m "feat: parallel Jamf School fleet query with Excel report"
# Danach sinnvolle Historie simulieren ist NICHT noetig - ein sauberer
# Initial-Commit plus echte zukuenftige Commits wirken authentischer.
```

Auf GitHub: Repo-Beschreibung "Device fleet reporting across 87 school MDM
instances - zero-dependency Python, hand-built xlsx writer" + Topics:
python, jamf, mdm, xlsx, automation, education.

WICHTIG vor dem Push pruefen:
- instanzen.txt ist NICHT dabei (nur instanzen.example.txt)
- Keine echten URLs/Network-IDs/Keys in irgendeiner Datei
- Diese Notiz-Datei (INTERVIEW_NOTES.md) NICHT mitpushen
