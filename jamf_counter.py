# Jamf School Geraete-Counter
# Nur Python-Standardbibliothek - kein pip install erforderlich.
# Funktioniert per Doppelklick (Windows/Mac) oder im Terminal.
from __future__ import annotations

import argparse
import base64
import json
import logging
import os
import re
import sys
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional

# Basisordner = Ordner, in dem dieses Skript liegt.
# Damit wird die .env immer gefunden, egal von wo das Programm gestartet wird.
BASE_DIR = Path(__file__).resolve().parent

# Konsole auf UTF-8 stellen (verhindert kaputte Umlaute unter Windows)
for stream in (sys.stdout, sys.stderr):
    try:
        stream.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)-8s  %(message)s",
    datefmt="%H:%M:%S",
)
log = logging.getLogger(__name__)


@dataclass
class JamfInstance:
    name: str
    url: str
    network_id: str
    api_key: str

    def __post_init__(self) -> None:
        self.url = self.url.rstrip("/")
        self.network_id = self._sanitize_network_id(self.network_id)

    @staticmethod
    def _sanitize_network_id(raw: str) -> str:
        # Falls versehentlich eine Enrollment-URL statt der ID eingetragen wurde
        match = re.search(r"[?&]network=([^&]+)", raw)
        if match:
            extracted = match.group(1)
            log.warning(
                "network_id als URL erkannt - ID extrahiert: '%s' -> '%s'",
                raw, extracted,
            )
            return extracted
        return raw

    @property
    def auth_header(self) -> str:
        token = base64.b64encode(
            f"{self.network_id}:{self.api_key}".encode()
        ).decode()
        return f"Basic {token}"

    @property
    def devices_endpoint(self) -> str:
        return f"{self.url}/api/devices"


@dataclass
class DeviceResult:
    instance_name: str
    success: bool
    total: int = 0
    by_type: Dict[str, int] = field(default_factory=dict)
    by_model: Dict[str, int] = field(default_factory=dict)
    error: Optional[str] = None
    queried_at: str = field(default_factory=lambda: datetime.now().isoformat())


def fetch_devices_sync(instance: JamfInstance, timeout: float) -> DeviceResult:
    req = urllib.request.Request(
        url=instance.devices_endpoint,
        headers={
            "Accept": "application/json",
            "Authorization": instance.auth_header,
            "X-Server-Protocol-Version": "3",
        },
    )
    log.info("Verbinde: %s", instance.name)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as response:
            data = json.loads(response.read().decode("utf-8"))

        device_list = data if isinstance(data, list) else data.get("devices", [])

        by_type: Dict[str, int] = {}
        by_model: Dict[str, int] = {}
        for device in device_list:
            model_info = device.get("model")

            # Modell-Klartextname (Jamf School liefert model oft als String)
            if isinstance(model_info, dict):
                model_name = model_info.get("name") or model_info.get("identifier") or ""
            elif isinstance(model_info, str):
                model_name = model_info
            else:
                model_name = ""
            if not model_name:
                model_name = "Unbekanntes Modell"

            # Geraeteklasse: erst API-Felder versuchen, sonst aus dem
            # Modellnamen ableiten
            dtype = device.get("type")
            if not dtype and isinstance(model_info, dict):
                dtype = model_info.get("type")
            if not dtype:
                dtype = device.get("class")
            if not dtype:
                m = model_name.lower()
                if "ipad" in m:
                    dtype = "iPad"
                elif "macbook" in m or "imac" in m or "mac mini" in m \
                        or "mac studio" in m or m.startswith("mac"):
                    dtype = "Mac"
                elif "apple tv" in m or "appletv" in m:
                    dtype = "Apple TV"
                elif "iphone" in m:
                    dtype = "iPhone"
                elif "ipod" in m:
                    dtype = "iPod"
                else:
                    dtype = "Unbekannt"

            # Vereinheitlichen ueber Schluesselwoerter, damit auch
            # Modellnamen im type-Feld ("MacBook Air", "iMac", ...) in
            # der richtigen Klasse landen
            low = str(dtype).strip().lower()
            if "ipad" in low:
                dtype = "iPad"
            elif "iphone" in low:
                dtype = "iPhone"
            elif "ipod" in low:
                dtype = "iPod"
            elif "watch" in low:
                dtype = "Apple Watch"
            elif "tv" in low:
                dtype = "Apple TV"
            elif "vision" in low:
                dtype = "Vision Pro"
            elif "mac" in low or "imac" in low:
                dtype = "Mac"
            elif low in ("unbekannt", "unknown", ""):
                dtype = "Unbekannt"
            else:
                dtype = str(dtype).strip()
            by_type[dtype] = by_type.get(dtype, 0) + 1

            # OS-Version, falls vorhanden
            os_info = device.get("os")
            if isinstance(os_info, dict):
                os_text = " ".join(
                    str(x) for x in (os_info.get("prefix"), os_info.get("version")) if x
                )
            elif isinstance(os_info, str):
                os_text = os_info
            else:
                os_text = ""

            key = f"{model_name}|{os_text}"
            by_model[key] = by_model.get(key, 0) + 1

        log.info("Abgeschlossen: %s  (%d Geraet(e))", instance.name, len(device_list))
        return DeviceResult(
            instance_name=instance.name,
            success=True,
            total=len(device_list),
            by_type=by_type,
            by_model=by_model,
        )

    except TimeoutError:
        msg = "Zeitlimit ueberschritten"
        log.warning("Verbindungsfehler: %s  -  %s", instance.name, msg)
        return DeviceResult(instance_name=instance.name, success=False, error=msg)

    except urllib.error.HTTPError as exc:
        if exc.code == 401:
            msg = "HTTP 401: Zugangsdaten falsch (Network-ID oder API-Key pruefen)"
        elif exc.code == 403:
            msg = "HTTP 403: API-Key hat keine Berechtigung (in Jamf School pruefen)"
        elif exc.code == 404:
            msg = "HTTP 404: URL falsch (muss z.B. https://schule.jamfcloud.com sein)"
        else:
            msg = f"HTTP {exc.code}: {exc.reason}"
        log.warning("Verbindungsfehler: %s  -  %s", instance.name, msg)
        return DeviceResult(instance_name=instance.name, success=False, error=msg)

    except urllib.error.URLError as exc:
        msg = f"Verbindungsfehler: {exc.reason}"
        log.warning("Verbindungsfehler: %s  -  %s", instance.name, msg)
        return DeviceResult(instance_name=instance.name, success=False, error=msg)

    except Exception as exc:
        msg = f"Unbekannter Fehler: {exc}"
        log.error("Fehler: %s  -  %s", instance.name, msg, exc_info=True)
        return DeviceResult(instance_name=instance.name, success=False, error=msg)


def query_all(instances: List[JamfInstance], timeout: float = 30.0) -> List[DeviceResult]:
    # Max. 15 parallele Anfragen, sonst werden bei vielen Instanzen
    # zu viele Threads/Verbindungen gleichzeitig geoeffnet
    workers = min(len(instances), 15)
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = [pool.submit(fetch_devices_sync, inst, timeout) for inst in instances]
        return [f.result() for f in futures]


def aggregate(results: List[DeviceResult]) -> Dict:
    grand_total, successful = 0, 0
    all_types: Dict[str, int] = {}

    for r in results:
        if r.success:
            successful += 1
            grand_total += r.total
            for dtype, count in r.by_type.items():
                all_types[dtype] = all_types.get(dtype, 0) + count

    return {
        "queried_at": datetime.now().isoformat(),
        "total_instances": len(results),
        "successful_instances": successful,
        "failed_instances": len(results) - successful,
        "grand_total": grand_total,
        "all_device_types": dict(sorted(all_types.items())),
        "details": [
            {
                "instance": r.instance_name,
                "success": r.success,
                "total": r.total,
                "by_type": r.by_type,
                "by_model": r.by_model,
                "error": r.error,
                "queried_at": r.queried_at,
            }
            for r in results
        ],
    }


def print_summary(summary: Dict) -> None:
    W = 64
    SEP = "-" * W

    print()
    print(SEP)
    print("  Jamf School  |  Geraete-Auswertung")
    print(SEP)
    print(f"  Zeitpunkt              {summary['queried_at']}")
    print(f"  Instanzen gesamt       {summary['total_instances']}")
    print(f"  Erfolgreich            {summary['successful_instances']}")
    print(f"  Fehlgeschlagen         {summary['failed_instances']}")
    print(f"  Geraete gesamt         {summary['grand_total']}")

    if summary["all_device_types"]:
        print()
        print(f"  {'Geraetetyp':<28}  {'Anzahl':>8}")
        print(f"  {'-'*28}  {'-'*8}")
        for dtype, count in summary["all_device_types"].items():
            print(f"  {dtype:<28}  {count:>8}")

    print()
    print(SEP)
    print("  Details pro Instanz")
    print(SEP)

    for detail in summary["details"]:
        status = "Abgeschlossen" if detail["success"] else "Fehlgeschlagen"
        print()
        print(f"  Instanz       {detail['instance']}")
        print(f"  Status        {status}")
        if detail["success"]:
            print(f"  Geraete       {detail['total']}")
            if detail["by_type"]:
                print(f"  {'Typ':<28}  {'Anzahl':>8}")
                for dtype, count in detail["by_type"].items():
                    print(f"    {dtype:<28}  {count:>8}")
        else:
            print(f"  Fehler        {detail['error']}")

    print()
    print(SEP)
    print()


def export_json(summary: Dict, path: Path) -> None:
    path.write_text(json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8")
    log.info("Ergebnisse exportiert nach: %s", path)


def export_xlsx(summary: Dict, path: Path) -> None:
    """Erzeugt eine echte Excel-Datei (.xlsx) nur mit Python-Bordmitteln.
    Eine xlsx ist ein Zip-Archiv mit XML-Dateien - kein openpyxl noetig."""
    import zipfile
    from xml.sax.saxutils import escape

    all_types = sorted(summary["all_device_types"].keys())
    header = ["Instanz", "Status", "Geraete gesamt", *all_types, "Fehler"]

    # Zeilen aufbauen: (wert, typ) - typ: "s"=Text, "n"=Zahl, "f"=Formel
    rows: List[List[tuple]] = [[(h, "s") for h in header]]
    for d in summary["details"]:
        if d["success"]:
            row = [(d["instance"], "s"), ("OK", "s"), (d["total"], "n")]
            row += [(d["by_type"].get(t, 0), "n") for t in all_types]
            row += [("", "s")]
        else:
            row = [(d["instance"], "s"), ("Fehler", "s"), ("", "s")]
            row += [("", "s") for _ in all_types]
            row += [(d["error"] or "", "s")]
        rows.append(row)

    # GESAMT-Zeile mit echten SUMMEN-Formeln (rechnet in Excel automatisch nach)
    first_data, last_data = 2, len(rows)
    total_row_idx = len(rows) + 1

    def col_letter(idx: int) -> str:
        letters = ""
        while idx >= 0:
            letters = chr(idx % 26 + 65) + letters
            idx = idx // 26 - 1
        return letters

    gesamt = [("GESAMT", "s"), ("", "s")]
    for col in range(2, 3 + len(all_types)):
        c = col_letter(col)
        gesamt.append((f"SUM({c}{first_data}:{c}{last_data})", "f"))
    fehl = summary["failed_instances"]
    gesamt.append((f"{fehl} Instanz(en) fehlgeschlagen" if fehl else "", "s"))
    rows.append(gesamt)

    def build_sheet_xml(sheet_rows_data: List[List[tuple]],
                        bold_rows: set, col_defs: str) -> str:
        xml_rows = []
        for r_idx, row in enumerate(sheet_rows_data, start=1):
            cells = []
            style = ' s="1"' if r_idx in bold_rows else ""
            for c_idx, (value, vtype) in enumerate(row):
                ref = f"{col_letter(c_idx)}{r_idx}"
                if vtype == "n" and value != "":
                    cells.append(f'<c r="{ref}"{style}><v>{value}</v></c>')
                elif vtype == "f":
                    cells.append(f'<c r="{ref}"{style}><f>{escape(str(value))}</f></c>')
                elif value != "":
                    cells.append(
                        f'<c r="{ref}"{style} t="inlineStr">'
                        f'<is><t xml:space="preserve">{escape(str(value))}</t></is></c>'
                    )
            xml_rows.append(f'<row r="{r_idx}">{"".join(cells)}</row>')
        return (
            '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
            '<sheetViews><sheetView workbookViewId="0">'
            '<pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/>'
            '</sheetView></sheetViews>'
            f'<cols>{col_defs}</cols>'
            f'<sheetData>{"".join(xml_rows)}</sheetData>'
            '</worksheet>'
        )

    # Blatt 1: Uebersicht
    n_cols = len(header)
    col_defs_1 = (
        '<col min="1" max="1" width="45" customWidth="1"/>'
        f'<col min="2" max="{n_cols - 1}" width="14" customWidth="1"/>'
        f'<col min="{n_cols}" max="{n_cols}" width="50" customWidth="1"/>'
    )
    sheet_xml = build_sheet_xml(rows, {1, total_row_idx}, col_defs_1)

    # Blatt 2: Modelle (lange Liste: Instanz | Modell | OS | Anzahl)
    model_rows: List[List[tuple]] = [[
        ("Instanz", "s"), ("Modell", "s"), ("OS", "s"), ("Anzahl", "s"),
    ]]
    for d in summary["details"]:
        if not d["success"]:
            continue
        for key, count in sorted(d.get("by_model", {}).items()):
            model_name, _, os_text = key.partition("|")
            model_rows.append([
                (d["instance"], "s"), (model_name, "s"),
                (os_text, "s"), (count, "n"),
            ])
    col_defs_2 = (
        '<col min="1" max="1" width="45" customWidth="1"/>'
        '<col min="2" max="2" width="35" customWidth="1"/>'
        '<col min="3" max="3" width="16" customWidth="1"/>'
        '<col min="4" max="4" width="10" customWidth="1"/>'
    )
    sheet2_xml = build_sheet_xml(model_rows, {1}, col_defs_2)

    # Blatt 3: OS-Versionen ueber alle Instanzen aggregiert
    os_counts: Dict[str, int] = {}
    for d in summary["details"]:
        if not d["success"]:
            continue
        for key, count in d.get("by_model", {}).items():
            _, _, os_text = key.partition("|")
            os_text = os_text or "Unbekannt"
            os_counts[os_text] = os_counts.get(os_text, 0) + count
    os_rows: List[List[tuple]] = [[("OS-Version", "s"), ("Anzahl Geraete", "s")]]
    for os_text, count in sorted(os_counts.items(),
                                 key=lambda kv: kv[1], reverse=True):
        os_rows.append([(os_text, "s"), (count, "n")])
    col_defs_3 = (
        '<col min="1" max="1" width="28" customWidth="1"/>'
        '<col min="2" max="2" width="16" customWidth="1"/>'
    )
    sheet3_xml = build_sheet_xml(os_rows, {1}, col_defs_3)

    # ---- Diagramme (Blatt 4) ----
    C_NS = ('xmlns:c="http://schemas.openxmlformats.org/drawingml/2006/chart" '
            'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
            'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"')

    def data_xml(cat_ref, cats, val_ref, vals):
        cat_pts = "".join(
            f'<c:pt idx="{i}"><c:v>{escape(str(c))}</c:v></c:pt>'
            for i, c in enumerate(cats))
        val_pts = "".join(
            f'<c:pt idx="{i}"><c:v>{v}</c:v></c:pt>'
            for i, v in enumerate(vals))
        return (
            f'<c:cat><c:strRef><c:f>{escape(cat_ref)}</c:f>'
            f'<c:strCache><c:ptCount val="{len(cats)}"/>{cat_pts}</c:strCache>'
            f'</c:strRef></c:cat>'
            f'<c:val><c:numRef><c:f>{escape(val_ref)}</c:f>'
            f'<c:numCache><c:formatCode>General</c:formatCode>'
            f'<c:ptCount val="{len(vals)}"/>{val_pts}</c:numCache>'
            f'</c:numRef></c:val>')

    def title_xml(text):
        return (f'<c:title><c:tx><c:rich><a:bodyPr/><a:lstStyle/>'
                f'<a:p><a:r><a:t>{escape(text)}</a:t></a:r></a:p>'
                f'</c:rich></c:tx><c:overlay val="0"/></c:title>'
                f'<c:autoTitleDeleted val="0"/>')

    # Farbpalette (kraeftig, gut unterscheidbar)
    PALETTE = ["4E79A7", "F28E2B", "59A14F", "E15759", "76B7B2",
               "EDC948", "B07AA1", "FF9DA7", "9C755F", "BAB0AC"]

    def _fill(hexcolor):
        return f'<a:solidFill><a:srgbClr val="{hexcolor}"/></a:solidFill>'

    def _txpr(size, color="595959", bold=""):
        b = ' b="1"' if bold else ""
        return (f'<c:txPr><a:bodyPr/><a:lstStyle/><a:p><a:pPr>'
                f'<a:defRPr sz="{size}"{b}>{_fill(color)}'
                f'<a:latin typeface="Arial"/></a:defRPr></a:pPr>'
                f'<a:endParaRPr lang="de-DE"/></a:p></c:txPr>')

    def styled_title(text):
        return (f'<c:title><c:tx><c:rich><a:bodyPr/><a:lstStyle/><a:p>'
                f'<a:r><a:rPr lang="de-DE" sz="1400" b="1">{_fill("333333")}'
                f'<a:latin typeface="Arial"/></a:rPr>'
                f'<a:t>{escape(text)}</a:t></a:r></a:p>'
                f'</c:rich></c:tx><c:overlay val="0"/></c:title>'
                f'<c:autoTitleDeleted val="0"/>')

    CHART_FRAME = ('<c:spPr><a:solidFill><a:srgbClr val="FFFFFF"/>'
                   '</a:solidFill><a:ln><a:noFill/></a:ln></c:spPr>')

    def pie_chart_xml(title, cat_ref, cats, val_ref, vals):
        # Donut mit eigener Farbe pro Segment und weissen Trennlinien
        dpts = "".join(
            f'<c:dPt><c:idx val="{i}"/><c:bubble3D val="0"/>'
            f'<c:spPr>{_fill(PALETTE[i % len(PALETTE)])}'
            f'<a:ln w="28575"><a:solidFill><a:srgbClr val="FFFFFF"/>'
            f'</a:solidFill></a:ln></c:spPr></c:dPt>'
            for i in range(len(cats)))
        # Labels fuer Segmente unter 3% ausblenden (wuerden ueberlappen)
        total_sum = sum(vals) or 1
        hidden = "".join(
            f'<c:dLbl><c:idx val="{i}"/><c:delete val="1"/></c:dLbl>'
            for i, v in enumerate(vals) if v / total_sum < 0.03)
        dlbls = (
            '<c:dLbls>'
            + hidden +
            '<c:numFmt formatCode="0%" sourceLinked="0"/>'
            '<c:txPr><a:bodyPr/><a:lstStyle/><a:p><a:pPr>'
            '<a:defRPr sz="1000" b="1"><a:solidFill>'
            '<a:srgbClr val="FFFFFF"/></a:solidFill>'
            '<a:latin typeface="Arial"/></a:defRPr></a:pPr>'
            '<a:endParaRPr lang="de-DE"/></a:p></c:txPr>'
            '<c:showLegendKey val="0"/><c:showVal val="0"/>'
            '<c:showCatName val="0"/><c:showSerName val="0"/>'
            '<c:showPercent val="1"/><c:showBubbleSize val="0"/></c:dLbls>')
        return (
            f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            f'<c:chartSpace {C_NS}><c:chart>{styled_title(title)}'
            f'<c:plotArea><c:layout/>'
            f'<c:doughnutChart><c:varyColors val="1"/>'
            f'<c:ser><c:idx val="0"/><c:order val="0"/>'
            f'{dpts}{dlbls}'
            f'{data_xml(cat_ref, cats, val_ref, vals)}</c:ser>'
            f'<c:firstSliceAng val="0"/><c:holeSize val="58"/>'
            f'</c:doughnutChart></c:plotArea>'
            f'<c:legend><c:legendPos val="b"/><c:overlay val="0"/>'
            f'{_txpr(1100, "404040")}</c:legend>'
            f'<c:plotVisOnly val="1"/></c:chart>'
            f'{CHART_FRAME}</c:chartSpace>')

    def bar_chart_xml(title, cat_ref, cats, val_ref, vals):
        # Horizontale Balken (lange Versionsnamen bleiben lesbar),
        # Wert am Balkenende, keine Wertachse noetig
        dlbls = (
            '<c:dLbls>'
            '<c:txPr><a:bodyPr/><a:lstStyle/><a:p><a:pPr>'
            '<a:defRPr sz="1000" b="1"><a:solidFill>'
            '<a:srgbClr val="404040"/></a:solidFill>'
            '<a:latin typeface="Arial"/></a:defRPr></a:pPr>'
            '<a:endParaRPr lang="de-DE"/></a:p></c:txPr>'
            '<c:dLblPos val="outEnd"/>'
            '<c:showLegendKey val="0"/><c:showVal val="1"/>'
            '<c:showCatName val="0"/><c:showSerName val="0"/>'
            '<c:showPercent val="0"/><c:showBubbleSize val="0"/></c:dLbls>')
        ser_style = (
            f'<c:spPr>{_fill("4E79A7")}'
            f'<a:ln><a:noFill/></a:ln></c:spPr>')
        return (
            f'<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            f'<c:chartSpace {C_NS}><c:chart>{styled_title(title)}'
            f'<c:plotArea><c:layout><c:manualLayout>'
            f'<c:layoutTarget val="inner"/>'
            f'<c:xMode val="edge"/><c:yMode val="edge"/>'
            f'<c:x val="0.24"/><c:y val="0.1"/>'
            f'<c:w val="0.72"/><c:h val="0.86"/>'
            f'</c:manualLayout></c:layout>'
            f'<c:barChart><c:barDir val="bar"/><c:grouping val="clustered"/>'
            f'<c:varyColors val="0"/>'
            f'<c:ser><c:idx val="0"/><c:order val="0"/>'
            f'{ser_style}{dlbls}'
            f'{data_xml(cat_ref, cats, val_ref, vals)}</c:ser>'
            f'<c:gapWidth val="60"/>'
            f'<c:axId val="111111111"/><c:axId val="222222222"/></c:barChart>'
            f'<c:catAx><c:axId val="111111111"/>'
            f'<c:scaling><c:orientation val="maxMin"/></c:scaling>'
            f'<c:delete val="0"/><c:axPos val="l"/>'
            f'<c:majorTickMark val="none"/><c:minorTickMark val="none"/>'
            f'<c:tickLblPos val="nextTo"/>'
            f'<c:spPr><a:ln><a:solidFill><a:srgbClr val="D9D9D9"/>'
            f'</a:solidFill></a:ln></c:spPr>'
            f'{_txpr(1000, "404040")}'
            f'<c:crossAx val="222222222"/></c:catAx>'
            f'<c:valAx><c:axId val="222222222"/>'
            f'<c:scaling><c:orientation val="minMax"/></c:scaling>'
            f'<c:delete val="1"/><c:axPos val="b"/>'
            f'<c:crossAx val="111111111"/></c:valAx>'
            f'</c:plotArea><c:plotVisOnly val="1"/></c:chart>'
            f'{CHART_FRAME}</c:chartSpace>')

    # Daten fuer Kreisdiagramm: Geraeteklassen aus der GESAMT-Zeile (Blatt 1)
    typ_names = all_types
    typ_vals = [summary["all_device_types"][tname] for tname in typ_names]
    first_typ_col = col_letter(3)
    last_typ_col = col_letter(2 + len(typ_names))
    pie_cat_ref = f"'Jamf Geraete'!${first_typ_col}$1:${last_typ_col}$1"
    pie_val_ref = (f"'Jamf Geraete'!${first_typ_col}${total_row_idx}:"
                   f"${last_typ_col}${total_row_idx}")
    chart1 = pie_chart_xml("Geraeteverteilung nach Klasse",
                           pie_cat_ref, typ_names, pie_val_ref, typ_vals)

    # Daten fuer Balkendiagramm: die 15 haeufigsten OS-Versionen (Blatt 3)
    top_os = sorted(os_counts.items(), key=lambda kv: kv[1], reverse=True)[:15]
    os_names = [k for k, _ in top_os]
    os_vals = [v for _, v in top_os]
    bar_cat_ref = f"'OS-Versionen'!$A$2:$A${1 + len(os_names)}"
    bar_val_ref = f"'OS-Versionen'!$B$2:$B${1 + len(os_names)}"
    chart2 = bar_chart_xml("Geraete nach OS-Version (Top 15)",
                           bar_cat_ref, os_names, bar_val_ref, os_vals)

    def anchor(chart_rid, row_from, row_to, frame_id):
        return (
            f'<xdr:twoCellAnchor>'
            f'<xdr:from><xdr:col>0</xdr:col><xdr:colOff>0</xdr:colOff>'
            f'<xdr:row>{row_from}</xdr:row><xdr:rowOff>0</xdr:rowOff></xdr:from>'
            f'<xdr:to><xdr:col>13</xdr:col><xdr:colOff>0</xdr:colOff>'
            f'<xdr:row>{row_to}</xdr:row><xdr:rowOff>0</xdr:rowOff></xdr:to>'
            f'<xdr:graphicFrame macro="">'
            f'<xdr:nvGraphicFramePr>'
            f'<xdr:cNvPr id="{frame_id}" name="Diagramm {frame_id}"/>'
            f'<xdr:cNvGraphicFramePr/></xdr:nvGraphicFramePr>'
            f'<xdr:xfrm><a:off x="0" y="0"/><a:ext cx="0" cy="0"/></xdr:xfrm>'
            f'<a:graphic><a:graphicData '
            f'uri="http://schemas.openxmlformats.org/drawingml/2006/chart">'
            f'<c:chart xmlns:c="http://schemas.openxmlformats.org/drawingml/2006/chart" '
            f'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" '
            f'r:id="{chart_rid}"/></a:graphicData></a:graphic>'
            f'</xdr:graphicFrame><xdr:clientData/></xdr:twoCellAnchor>')

    drawing_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<xdr:wsDr '
        'xmlns:xdr="http://schemas.openxmlformats.org/drawingml/2006/spreadsheetDrawing" '
        'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main">'
        + anchor("rId1", 0, 24, 2) + anchor("rId2", 26, 52, 3)
        + '</xdr:wsDr>')

    drawing_rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" '
        'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/chart" '
        'Target="../charts/chart1.xml"/>'
        '<Relationship Id="rId2" '
        'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/chart" '
        'Target="../charts/chart2.xml"/>'
        '</Relationships>')

    sheet4_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
        '<sheetViews><sheetView workbookViewId="0" showGridLines="0"/></sheetViews>'
        '<sheetData/><drawing r:id="rId1"/></worksheet>')

    sheet4_rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" '
        'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/drawing" '
        'Target="../drawings/drawing1.xml"/>'
        '</Relationships>')

    styles_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        '<fonts count="2">'
        '<font><sz val="11"/><name val="Arial"/></font>'
        '<font><b/><sz val="11"/><name val="Arial"/></font>'
        '</fonts>'
        '<fills count="2"><fill><patternFill patternType="none"/></fill>'
        '<fill><patternFill patternType="gray125"/></fill></fills>'
        '<borders count="1"><border/></borders>'
        '<cellStyleXfs count="1"><xf/></cellStyleXfs>'
        '<cellXfs count="2">'
        '<xf fontId="0" applyFont="1"/>'
        '<xf fontId="1" applyFont="1"/>'
        '</cellXfs>'
        '<cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles>'
        '</styleSheet>'
    )

    workbook_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
        '<sheets><sheet name="Jamf Geraete" sheetId="1" r:id="rId1"/>'
        '<sheet name="Modelle" sheetId="2" r:id="rId3"/>'
        '<sheet name="OS-Versionen" sheetId="3" r:id="rId4"/>'
        '<sheet name="Diagramme" sheetId="4" r:id="rId5"/></sheets>'
        '</workbook>'
    )

    wb_rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" '
        'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" '
        'Target="worksheets/sheet1.xml"/>'
        '<Relationship Id="rId3" '
        'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" '
        'Target="worksheets/sheet2.xml"/>'
        '<Relationship Id="rId4" '
        'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" '
        'Target="worksheets/sheet3.xml"/>'
        '<Relationship Id="rId5" '
        'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" '
        'Target="worksheets/sheet4.xml"/>'
        '<Relationship Id="rId2" '
        'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" '
        'Target="styles.xml"/>'
        '</Relationships>'
    )

    root_rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" '
        'Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" '
        'Target="xl/workbook.xml"/>'
        '</Relationships>'
    )

    content_types = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" '
        'ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/xl/workbook.xml" ContentType='
        '"application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
        '<Override PartName="/xl/worksheets/sheet1.xml" ContentType='
        '"application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
        '<Override PartName="/xl/worksheets/sheet2.xml" ContentType='
        '"application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
        '<Override PartName="/xl/worksheets/sheet3.xml" ContentType='
        '"application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
        '<Override PartName="/xl/worksheets/sheet4.xml" ContentType='
        '"application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
        '<Override PartName="/xl/charts/chart1.xml" ContentType='
        '"application/vnd.openxmlformats-officedocument.drawingml.chart+xml"/>'
        '<Override PartName="/xl/charts/chart2.xml" ContentType='
        '"application/vnd.openxmlformats-officedocument.drawingml.chart+xml"/>'
        '<Override PartName="/xl/drawings/drawing1.xml" ContentType='
        '"application/vnd.openxmlformats-officedocument.drawing+xml"/>'
        '<Override PartName="/xl/styles.xml" ContentType='
        '"application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>'
        '</Types>'
    )

    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", content_types)
        z.writestr("_rels/.rels", root_rels)
        z.writestr("xl/workbook.xml", workbook_xml)
        z.writestr("xl/_rels/workbook.xml.rels", wb_rels)
        z.writestr("xl/styles.xml", styles_xml)
        z.writestr("xl/worksheets/sheet1.xml", sheet_xml)
        z.writestr("xl/worksheets/sheet2.xml", sheet2_xml)
        z.writestr("xl/worksheets/sheet3.xml", sheet3_xml)
        z.writestr("xl/worksheets/sheet4.xml", sheet4_xml)
        z.writestr("xl/worksheets/_rels/sheet4.xml.rels", sheet4_rels)
        z.writestr("xl/drawings/drawing1.xml", drawing_xml)
        z.writestr("xl/drawings/_rels/drawing1.xml.rels", drawing_rels)
        z.writestr("xl/charts/chart1.xml", chart1)
        z.writestr("xl/charts/chart2.xml", chart2)

    log.info("Ergebnisse exportiert nach: %s", path)


def fetch_master_list(url: str, password: str = "") -> Optional[str]:
    """Laedt die zentrale Instanzen-Liste aus der Cloud.
    Unterstuetzt Nextcloud-Freigabelinks (auch passwortgeschuetzt)."""
    candidates: List[tuple] = []  # (url, auth_header oder None)

    nc_match = re.match(r"(https?://[^/]+)(?:/index\.php)?/s/([A-Za-z0-9]+)/?$", url.strip())
    if nc_match and password:
        # Passwortgeschuetzte Nextcloud-Freigabe: WebDAV-Endpunkt mit
        # Freigabe-Token als Benutzername und Freigabe-Passwort
        base, token = nc_match.groups()
        auth = base64.b64encode(f"{token}:{password}".encode()).decode()
        # Einzeldatei-Freigabe: Wurzel liefert die Datei direkt.
        # Ordner-Freigabe: Datei instanzen.txt darin versuchen.
        candidates.append((f"{base}/public.php/webdav/", f"Basic {auth}"))
        candidates.append((f"{base}/public.php/webdav/instanzen.txt", f"Basic {auth}"))
    if nc_match:
        candidates.append((url.rstrip("/") + "/download", None))
    candidates.append((url, None))

    for try_url, auth in candidates:
        req = urllib.request.Request(try_url, headers={"User-Agent": "JamfCounter"})
        if auth:
            req.add_header("Authorization", auth)
        try:
            with urllib.request.urlopen(req, timeout=15) as resp:
                content = resp.read().decode("utf-8-sig", errors="replace")
        except Exception as exc:
            log.debug("Master-Abruf fehlgeschlagen (%s): %s", try_url, exc)
            continue
        # HTML-Seite statt Rohdatei? Dann war es die falsche URL-Variante
        if "<html" in content[:500].lower():
            continue
        if "INSTANCE_" in content:
            return content
    return None


def sync_with_master(env_path: Path, values: Dict[str, str]) -> Dict[str, str]:
    """Vergleicht die lokale Liste mit der zentralen Master-Liste aus der
    Cloud, uebernimmt Aenderungen und aktualisiert die lokale Datei."""
    url = values.get("MASTER_URL", "").strip()
    if not url:
        return values

    log.info("Pruefe zentrale Instanzen-Liste: %s", url)
    content = fetch_master_list(url, values.get("MASTER_PASSWORT", "").strip())
    if content is None:
        log.warning(
            "Zentrale Liste nicht erreichbar - verwende lokale Liste "
            "(zuletzt bekannter Stand)."
        )
        return values

    # Master-Inhalt in temporaere Datei schreiben und mit demselben
    # Parser einlesen wie die lokale Datei
    tmp = env_path.with_suffix(".master_tmp")
    tmp.write_text(content, encoding="utf-8")
    master_values = load_env_file(tmp)
    tmp.unlink(missing_ok=True)

    if not master_values:
        log.warning("Zentrale Liste unlesbar - verwende lokale Liste.")
        return values

    master_inst = load_instances(master_values)
    if not master_inst:
        log.warning(
            "Zentrale Liste enthaelt keine gueltigen Instanzen - "
            "verwende lokale Liste (Schutz vor versehentlichem Leeren)."
        )
        return values

    # Vergleich fuer die Meldung: welche Namen sind neu / entfallen?
    def names(v: Dict[str, str]) -> set:
        return {
            val for key, val in v.items()
            if re.match(r"INSTANCE_\d+_NAME$", key) and val
        }

    lokal, zentral = names(values), names(master_values)
    neu, entfernt = sorted(zentral - lokal), sorted(lokal - zentral)
    if neu:
        log.info("Neue Instanz(en) aus zentraler Liste: %s", ", ".join(neu))
    if entfernt:
        log.info("Nicht mehr in zentraler Liste: %s", ", ".join(entfernt))
    if not neu and not entfernt:
        log.info("Lokale Liste ist aktuell (%d Instanzen).", len(master_inst))

    # Lokale Datei aktualisieren (Backup anlegen), damit auch Offline-Laeufe
    # den letzten bekannten Stand haben. MASTER_URL/PASSWORT bleiben erhalten.
    kopf = []
    if url:
        kopf.append(f"MASTER_URL={url}")
    pw = values.get("MASTER_PASSWORT", "").strip()
    if pw:
        kopf.append(f"MASTER_PASSWORT={pw}")
    neuer_inhalt = "\n".join(kopf) + "\n\n" + content if kopf and "MASTER_URL" not in content else content

    try:
        alte = env_path.read_text(encoding="utf-8-sig", errors="replace")
        if alte != neuer_inhalt:
            backup = env_path.with_name(env_path.stem + "_backup" + env_path.suffix)
            backup.write_text(alte, encoding="utf-8")
            env_path.write_text(neuer_inhalt, encoding="utf-8")
            log.info("Lokale Liste aktualisiert (Backup: %s)", backup.name)
    except OSError as exc:
        log.warning("Lokale Liste konnte nicht aktualisiert werden: %s", exc)

    # Master-Werte verwenden, Zugangsdaten zur Cloud beibehalten
    merged = dict(master_values)
    for key in ("MASTER_URL", "MASTER_PASSWORT"):
        if key in values and key not in merged:
            merged[key] = values[key]
    return merged


def load_env_file(path: Path) -> Optional[Dict[str, str]]:
    """Liest die .env direkt in ein Dict (ohne os.environ).
    Gibt None zurueck, wenn die Datei fehlt oder unlesbar ist."""
    if not path.exists():
        return None

    raw = path.read_bytes()

    # TextEdit am Mac speichert standardmaessig RTF - klar melden statt still scheitern
    if raw.lstrip().startswith(b"{\\rtf"):
        log.error(
            "Die Datei %s ist eine RTF-Datei (Rich Text), keine reine Textdatei!\n"
            "TextEdit am Mac: Format > 'In reinen Text umwandeln' waehlen,\n"
            "dann erneut speichern.",
            path,
        )
        return None

    text = raw.decode("utf-8-sig", errors="replace")
    # Geschuetzte Leerzeichen (kommen durch Textprogramme rein) normalisieren
    text = text.replace("\u00a0", " ")

    values: Dict[str, str] = {}
    duplicates: List[str] = []
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key, value = key.strip(), value.strip()
        if key in values and values[key] != value:
            duplicates.append(key)
        values[key] = value  # letzter Eintrag gewinnt

    for key in duplicates:
        log.warning(
            "ACHTUNG: '%s' ist mehrfach vergeben - nur der letzte Eintrag "
            "wird verwendet. Bitte Nummerierung in der .env pruefen!",
            key,
        )
    return values


def load_instances(values: Dict[str, str]) -> List[JamfInstance]:
    """Findet ALLE INSTANCE_n-Bloecke, auch bei Luecken in der Nummerierung."""
    pattern = re.compile(r"^INSTANCE_(\d+)_NAME$")
    numbers = sorted(
        int(m.group(1))
        for key in values
        if (m := pattern.match(key)) and values[key]
    )

    if numbers:
        # Luecken nur als Hinweis melden - geladen wird trotzdem alles
        expected = set(range(min(numbers), max(numbers) + 1))
        gaps = sorted(expected - set(numbers))
        if gaps:
            log.info(
                "Hinweis: Nummerierung hat Luecken (fehlend: %s) - "
                "alle vorhandenen Instanzen werden trotzdem geladen.",
                ", ".join(map(str, gaps)),
            )

    instances: List[JamfInstance] = []
    for n in numbers:
        prefix = f"INSTANCE_{n}_"
        name = values.get(f"{prefix}NAME", "")
        url = values.get(f"{prefix}URL", "")
        network_id = values.get(f"{prefix}NETWORK_ID", "")
        api_key = values.get(f"{prefix}API_KEY", "")

        if not all([url, network_id, api_key]):
            fehlt = [
                feld for feld, wert in
                [("URL", url), ("NETWORK_ID", network_id), ("API_KEY", api_key)]
                if not wert
            ]
            log.warning(
                "Instanz %d (%s) unvollstaendig (fehlt: %s) - uebersprungen.",
                n, name, ", ".join(fehlt),
            )
        else:
            instances.append(
                JamfInstance(name=name, url=url, network_id=network_id, api_key=api_key)
            )
    return instances


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Jamf School Geraete-Counter",
        formatter_class=argparse.RawTextHelpFormatter,
    )
    parser.add_argument(
        "--no-export",
        action="store_true",
        help="Ergebnisse NICHT als Datei speichern (Standard: Excel + JSON werden gespeichert)",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=BASE_DIR / "Ergebnisse",
        metavar="ORDNER",
        help="Zielordner fuer die Ergebnis-Dateien (Standard: Ergebnisse neben dem Skript)",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=30.0,
        metavar="SEKUNDEN",
        help="Zeitlimit pro API-Anfrage in Sekunden (Standard: 30)",
    )
    parser.add_argument(
        "--env",
        type=Path,
        default=None,
        metavar="PFAD",
        help="Pfad zur Konfigurationsdatei (Standard: automatische Suche\n"
             "nach instanzen.txt, .env, env, env.txt oder .env.txt)",
    )
    parser.add_argument(
        "--demo",
        action="store_true",
        help="Demo-Modus: simulierte Beispieldaten statt echter API-Abfragen\n"
             "(zum Ausprobieren ohne Jamf-Zugangsdaten)",
    )
    parser.add_argument(
        "--no-pause",
        action="store_true",
        help="Am Ende nicht auf Enter warten (fuer Automatisierung)",
    )
    return parser.parse_args()


def pause_if_needed(args: argparse.Namespace) -> None:
    # Bei Doppelklick soll sich das Fenster nicht sofort schliessen
    if not args.no_pause:
        try:
            input("Fertig. Enter druecken zum Beenden...")
        except EOFError:
            pass


def demo_results() -> List[DeviceResult]:
    """Erzeugt realistische Beispieldaten fuer den Demo-Modus."""
    import random
    rnd = random.Random(42)  # fester Seed: reproduzierbare Demo

    schulen = [
        "Grundschule Seeblick", "Realschule am Park", "Gymnasium Nordstadt",
        "Gemeinschaftsschule Rheintal", "Grundschule Lindenhof",
        "Berufsschule Technik Sued", "Grundschule Am Hafen",
        "Werkrealschule Bergblick", "Grundschule Sonnenhalde",
        "Gymnasium Altstadt", "Foerderschule Regenbogen",
        "Grundschule Wiesental",
    ]
    ipad_modelle = [
        ("iPad (9th Generation)", ["iPadOS 26.5.2", "iPadOS 26.5.0", "iPadOS 18.7.8"]),
        ("iPad (10th Generation)", ["iPadOS 26.5.2", "iPadOS 26.1.0"]),
        ("iPad Air (5th Generation)", ["iPadOS 26.5.2", "iPadOS 26.4.2"]),
        ("iPad (7th Generation)", ["iPadOS 18.5.0", "iPadOS 17.5.1"]),
    ]
    results: List[DeviceResult] = []
    for name in schulen:
        by_type: Dict[str, int] = {}
        by_model: Dict[str, int] = {}
        for modell, os_liste in ipad_modelle:
            if rnd.random() < 0.75:
                anzahl = rnd.randint(10, 120)
                os_v = rnd.choice(os_liste)
                by_model[f"{modell}|{os_v}"] = anzahl
                by_type["iPad"] = by_type.get("iPad", 0) + anzahl
        if rnd.random() < 0.5:
            n = rnd.randint(1, 6)
            by_model[f"MacBook Air (M1)|macOS 26.1"] = n
            by_type["Mac"] = by_type.get("Mac", 0) + n
        if rnd.random() < 0.7:
            n = rnd.randint(1, 8)
            by_model[f"Apple TV 4K|tvOS 26.5"] = n
            by_type["Apple TV"] = by_type.get("Apple TV", 0) + n
        results.append(DeviceResult(
            instance_name=name, success=True,
            total=sum(by_type.values()), by_type=by_type, by_model=by_model,
        ))
    # Eine simulierte Fehler-Instanz, damit man das Fehler-Handling sieht
    results.append(DeviceResult(
        instance_name="Grundschule Musterdorf (Demo-Fehler)", success=False,
        error="HTTP 401: Zugangsdaten falsch (Network-ID oder API-Key pruefen)",
    ))
    return results


def main() -> None:
    args = parse_args()

    if args.demo:
        log.info("DEMO-MODUS: simulierte Daten, keine echten API-Abfragen.")
        summary = aggregate(demo_results())
        print_summary(summary)
        if not args.no_export:
            args.output_dir.mkdir(parents=True, exist_ok=True)
            stamp = datetime.now().strftime("%Y-%m-%d_%H-%M")
            xlsx_path = args.output_dir / f"jamf_geraete_demo_{stamp}.xlsx"
            export_xlsx(summary, xlsx_path)
            print(f"Demo-Report gespeichert: {xlsx_path}")
            print()
        pause_if_needed(args)
        return

    # Konfigurationsdatei finden: entweder explizit per --env angegeben
    # oder automatische Suche neben dem Skript (auch ohne fuehrenden Punkt,
    # da versteckte Dateien am Mac leicht uebersehen werden)
    if args.env is not None:
        env_path = args.env
    else:
        kandidaten = [
            BASE_DIR / name
            for name in ("instanzen.txt", ".env", "env", "env.txt", ".env.txt")
            if (BASE_DIR / name).exists()
        ]
        if len(kandidaten) > 1:
            log.warning(
                "ACHTUNG: Mehrere Konfigurationsdateien im Ordner gefunden:\n"
                "  %s\n"
                "Es wird die NEUESTE verwendet. Bitte alte Duplikate loeschen,\n"
                "sonst bearbeitet man leicht die falsche Datei!",
                "\n  ".join(str(k) for k in kandidaten),
            )
            # Die zuletzt geaenderte Datei ist am wahrscheinlichsten die richtige
            kandidaten.sort(key=lambda p: p.stat().st_mtime, reverse=True)
        env_path = kandidaten[0] if kandidaten else BASE_DIR / "instanzen.txt"

    log.info("Verwende Konfigurationsdatei: %s", env_path)
    values = load_env_file(env_path)
    if values is None:
        log.error("Konfigurationsdatei nicht gefunden oder unlesbar: %s", env_path)
        pause_if_needed(args)
        sys.exit(1)

    # Optional: mit zentraler Liste in der Cloud abgleichen
    values = sync_with_master(env_path, values)

    instances = load_instances(values)

    if not instances:
        log.error(
            "Keine Instanzen konfiguriert. Bitte die Datei instanzen.txt im Ordner\n"
            "%s\n"
            "oeffnen und Name, URL, Network-ID und API-Key eintragen.",
            BASE_DIR,
        )
        pause_if_needed(args)
        sys.exit(1)

    log.info("%d Instanz(en) geladen - starte Abfrage.", len(instances))
    results = query_all(instances, timeout=args.timeout)
    summary = aggregate(results)
    print_summary(summary)

    if not args.no_export:
        args.output_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y-%m-%d_%H-%M")
        xlsx_path = args.output_dir / f"jamf_geraete_{stamp}.xlsx"
        json_path = args.output_dir / f"jamf_geraete_{stamp}.json"
        export_xlsx(summary, xlsx_path)
        export_json(summary, json_path)
        print(f"Ergebnisse gespeichert in: {args.output_dir}")
        print(f"  {xlsx_path.name}  (Excel-Tabelle)")
        print(f"  {json_path.name}")
        print()

    pause_if_needed(args)


if __name__ == "__main__":
    try:
        main()
    except SystemExit:
        raise
    except Exception:
        import traceback
        traceback.print_exc()
        try:
            input("\nFehler aufgetreten. Enter druecken zum Beenden...")
        except EOFError:
            pass
        sys.exit(1)
