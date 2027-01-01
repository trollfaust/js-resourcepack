"""Baut aus den Dateien in resourcepack-werkstatt/ das Resourcepack, das Datapack für
Paintings und die Webseite. Gestartet wird es mit resourcepack-werkstatt/build.bat.

Ablauf:
  1. 1-items/, 2-paintings/, 3-armor/ und 4-overrides/ einlesen und alles prüfen
  2. Bei Fehlern: alle auflisten und abbrechen, der alte Stand bleibt unverändert
  3. Sonst: pack/, datapack/ und site/ aktualisieren und die ZIPs in 7-build/ packen

Item:      textures/item/...  das Bild
           models/item/...    die Form und welches Bild sie benutzt
           items/...          verbindet den Namen im Spiel mit dem Modell
Armor:     textures/entity/equipment/<Ebene>/...  die Texturen
           equipment/...      sagt, welche Textur auf welche Ebene kommt
Painting:  textures/painting/...  das Bild
           painting_variant/...   die Größe in Blöcken (liegt im Datapack)
Overrides: werden unverändert ins Resourcepack kopiert, z. B. Sounds und Texte
Webseite:  site/...  aus den Vorlagen in website/, welche Seiten es gibt, steht in config.toml

Optionen:
  --ja        fragt nicht nach, wenn Namen aus dem letzten Release fehlen
  --pruefen   ändert nichts, sondern prüft, ob pack/, datapack/ und site/ aktuell sind.
              Das benutzt GitHub
"""

import base64
import html
import json
import re
import struct
import sys
import urllib.error
import urllib.request
import zipfile
import zlib
from pathlib import Path

try:
    import tomllib
except ModuleNotFoundError:
    sys.exit("Python ist zu alt. Es wird mindestens Version 3.11 gebraucht.")

ROOT = Path(__file__).resolve().parent

# Hier liegt alles, womit man direkt arbeitet. Die Nummern sind nur für die Reihenfolge
WERKSTATT = ROOT / "resourcepack-werkstatt"
ITEMS = WERKSTATT / "1-items"
PAINTINGS = WERKSTATT / "2-paintings"
ARMOR = WERKSTATT / "3-armor"
OVERRIDES = WERKSTATT / "4-overrides"
RAW = WERKSTATT / "6-raw"
BUILD = WERKSTATT / "7-build"

# Das erzeugt das Skript
PACK = ROOT / "pack"
DATAPACK = ROOT / "datapack"
SITE = ROOT / "site"

WEBSITE = ROOT / "website"  # Vorlagen für site/

ERLAUBT = re.compile(r"[a-z0-9_.-]+")
MAX_NAME = 50  # So viele Zeichen passen im Anvil in das Namensfeld
VORLAGE = "_template"
GEMEINSAM = "_shared"
IGNORIERT = ("Thumbs.db", "desktop.ini", ".DS_Store", ".gitkeep")

# Ebenen der getragenen Armor, so heißen sie auch in Minecraft. Dahinter Breite : Höhe
EBENEN = {"humanoid": 2, "humanoid_leggings": 2, "humanoid_baby": 1, "wings": 2}
ICONS = ("helmet", "chestplate", "leggings", "boots", "elytra")

# Gehören nicht ins Pack, auch wenn sie in 4-overrides/ liegen
ROHDATEIEN = (".bbmodel", ".psd", ".xcf", ".kra", ".pdn", ".ase", ".aseprite", ".aup3")
FALSCHER_SOUND = (".mp3", ".wav", ".flac", ".m4a")

fehler: list[str] = []
warnungen: list[str] = []


def kurz(pfad: Path) -> str:
    """Pfad ab resourcepack-werkstatt/, so wie man ihn im Explorer sieht."""
    return pfad.relative_to(WERKSTATT).as_posix()


def als_json(daten) -> bytes:
    return (json.dumps(daten, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8")


def adresse(text: str) -> str:
    """Für alle -> fuer-alle, damit es in eine Webadresse passt"""
    text = text.lower().translate({ord("ä"): "ae", ord("ö"): "oe", ord("ü"): "ue", ord("ß"): "ss"})
    return re.sub(r"[^a-z0-9]+", "-", text).strip("-")


# ---------------------------------------------------------------- Einlesen


def lies_config() -> dict:
    try:
        config = tomllib.loads((WERKSTATT / "config.toml").read_text("utf-8-sig"))
        pack = config["pack"]
        if any(type(pack[k]) is not int for k in ("format", "format_datapack")):
            raise ValueError("format und format_datapack müssen ganze Zahlen sein")
        if not isinstance(pack["beschreibung"], str):
            raise ValueError("beschreibung muss ein Text sein")
        if type(config["paintings"]["stonecutter"]) is not bool:
            raise ValueError("stonecutter muss true oder false sein")
        if not re.fullmatch(r"[\w.-]+/[\w.-]+", config["github"]["repo"]):
            raise ValueError("repo muss so aussehen: name/repo")
        website = config["website"]
        listen = [website["verstecken"], *(seite["namespaces"] for seite in website.get("seite", []))]
        if any(not isinstance(li, list) or any(not isinstance(e, str) for e in li) for li in listen):
            raise ValueError("verstecken und namespaces müssen Listen mit Texten sein, z. B. [\"gv\"]")
        if any(not isinstance(seite[k], str) or not adresse(seite[k]) for seite in website.get("seite", []) for k in ("name", "gruppe")):
            raise ValueError("name und gruppe einer Seite brauchen mindestens einen Buchstaben oder eine Zahl")
        return config
    except FileNotFoundError:
        fehler.append("config.toml fehlt")
    except KeyError as e:
        fehler.append(f"config.toml: Eintrag {e} fehlt")
    except ValueError as e:
        fehler.append(f"config.toml: {e}")
    return {}


def lies_json(pfad: Path) -> dict | None:
    try:
        daten = json.loads(pfad.read_text("utf-8-sig"))
    except json.JSONDecodeError as e:
        fehler.append(f"{kurz(pfad)}: JSON ist kaputt (Zeile {e.lineno}: {e.msg})")
        return None
    except UnicodeDecodeError:
        fehler.append(f"{kurz(pfad)}: JSON ist kaputt (kein UTF-8)")
        return None
    if not isinstance(daten, dict) or not isinstance(daten.get("textures", {}), dict):
        fehler.append(f"{kurz(pfad)}: Ist kein Modell für Items")
        return None
    return daten


def pruefe_png(pfad: Path) -> tuple[int, int] | None:
    kopf = pfad.read_bytes()[:24]
    if len(kopf) < 24 or kopf[:8] != b"\x89PNG\r\n\x1a\n" or kopf[12:16] != b"IHDR":
        fehler.append(f"{kurz(pfad)}: Ist keine gültige PNG-Datei")
        return None
    breite, hoehe = struct.unpack(">II", kopf[16:24])
    if breite % 16 or hoehe % 16:
        warnungen.append(f"{kurz(pfad)}: Maße {breite}×{hoehe} sind nicht durch 16 teilbar")
    return breite, hoehe


def ist_durchsichtig(pfad: Path) -> bool:
    """Sucht nach durchsichtigen Stellen. Seltene Arten von PNG (16 Bit, Interlaced) überspringt es."""
    daten, stelle, bild, trns = pfad.read_bytes(), 8, b"", b""
    breite, hoehe, bit, farbtyp, _, _, interlace = struct.unpack(">IIBBBBB", daten[16:29])
    while stelle + 8 <= len(daten):
        laenge, art = struct.unpack(">I4s", daten[stelle : stelle + 8])
        inhalt = daten[stelle + 8 : stelle + 8 + laenge]
        if art == b"IDAT":
            bild += inhalt
        elif art == b"tRNS":
            trns = inhalt
        stelle += laenge + 12
    # Farbtyp 6 = RGBA, 4 = Graustufen mit Alpha, 3 = Palette
    pro_pixel = {6: 4, 4: 2, 3: 1}.get(farbtyp)
    if interlace or not pro_pixel or (farbtyp == 3 and not trns) or (farbtyp != 3 and bit != 8):
        return False
    try:
        roh = zlib.decompress(bild)
    except zlib.error:
        fehler.append(f"{kurz(pfad)}: PNG ist beschädigt")
        return False
    # Kleine Paletten packen mehrere Pixel in ein Byte
    spalten = (breite * bit + 7) // 8
    zeile = spalten * pro_pixel + 1
    oben = [0] * spalten
    for y in range(hoehe):
        # Nur der letzte Wert pro Pixel zählt: Alpha oder die Nummer in der Palette
        filterart = roh[y * zeile]
        werte = roh[y * zeile + pro_pixel : (y + 1) * zeile : pro_pixel]
        links = ecke = 0
        jetzt = []
        for wert, o in zip(werte, oben):
            if filterart == 1:
                wert += links
            elif filterart == 2:
                wert += o
            elif filterart == 3:
                wert += (links + o) // 2
            elif filterart == 4:
                p = links + o - ecke
                a, b, c = abs(p - links), abs(p - o), abs(p - ecke)
                wert += links if a <= b and a <= c else o if b <= c else ecke
            links, ecke = wert & 255, o
            jetzt.append(links)
        if farbtyp == 3:
            nummern = [b >> s & (1 << bit) - 1 for b in jetzt for s in range(8 - bit, -1, -bit)][:breite]
            if any(n < len(trns) and trns[n] < 255 for n in nummern):
                return True
        elif min(jetzt) < 255:
            return True
        oben = jetzt
    return False


def sammle(basis: Path, *endungen: str) -> list[Path]:
    """Alle brauchbaren Dateien unter 1-items/, 2-paintings/ oder 3-armor/."""
    gefunden = []
    for pfad in sorted(basis.rglob("*")) if basis.is_dir() else []:
        if pfad.is_dir() or pfad.name in IGNORIERT:
            continue
        if pfad.name.lower().endswith(".png.mcmeta") and basis == ITEMS:
            if not pfad.with_suffix("").is_file():
                warnungen.append(f"{kurz(pfad)}: Passende PNG fehlt")
            continue
        if pfad.suffix.lower() not in endungen:
            erlaubt = " und ".join(e[1:].upper() for e in endungen)
            warnungen.append(f"{kurz(pfad)}: Wird nicht benutzt, hier gehören nur {erlaubt} hin")
            continue
        teile = pfad.relative_to(basis).parts
        if len(teile) < 2:
            fehler.append(f"{kurz(pfad)}: Muss in einem Ordner liegen, der erste Ordner ist der Namespace")
            continue
        falsch = [t for t in teile if not ERLAUBT.fullmatch(t)]
        if falsch:
            fehler.append(
                f"{kurz(pfad)}: „{falsch[0]}“ ist als Name nicht erlaubt. "
                "Nur Kleinbuchstaben, Zahlen, _ - und ."
            )
            continue
        if teile[0] in ("minecraft", "realms") or teile[0].startswith("."):
            fehler.append(f"{kurz(pfad)}: „{teile[0]}“ darf kein Namespace sein")
            continue
        gefunden.append(pfad)
    return gefunden


# ------------------------------------------------------------------ Bauen


class Bau:
    """Sammelt die fertigen Packs im Speicher. Geschrieben wird erst ganz am Ende."""

    def __init__(self):
        self.dateien: dict[str, bytes] = {}  # Resourcepack
        self.daten: dict[str, bytes] = {}  # Datapack
        self.namen: dict[str, list[str]] = {"Items": [], "Armor": [], "Paintings": []}
        self.benutzt: set[Path] = set()
        self.web: dict[str, dict[str, list]] = {}  # Was die Webseite pro Namespace zeigt
        self.vorschau: dict[str, Path] = {}  # Eigene Vorschaubilder für die Webseite

    # -- Namen ----------------------------------------------------------

    @staticmethod
    def teile(pfad: Path) -> tuple[str, str]:
        """1-items/gv/icons/coin.png -> ("gv", "icons/coin")"""
        ns, *rest = pfad.relative_to(ITEMS).with_suffix("").parts
        return ns, "/".join(rest)

    def merke(self, art: str, voll: str) -> None:
        if len(voll) > MAX_NAME:
            warnungen.append(f"{voll}: Name hat {len(voll)} Zeichen, im Anvil passen nur {MAX_NAME}")
        if voll in self.namen[art]:
            fehler.append(f"{voll}: Diesen Namen gibt es bei {art} doppelt")
        self.namen[art].append(voll)

    def schreibe_item(self, ns: str, name: str, modell: dict) -> None:
        self.dateien[f"assets/{ns}/models/item/{name}.json"] = als_json(modell)
        self.dateien[f"assets/{ns}/items/{name}.json"] = als_json(
            {"model": {"type": "minecraft:model", "model": f"{ns}:item/{name}"}}
        )

    def item(self, pfad: Path, modell: dict) -> None:
        ns, name = self.teile(pfad)
        self.merke("Items", f"{ns}:{name}")
        self.schreibe_item(ns, name, modell)
        self.zeige(ns, "items", {"name": f"{ns}:{name}", "modell": f"{ns}:item/{name}"})

    def zeige(self, ns: str, art: str, eintrag: dict) -> None:
        self.web.setdefault(ns, {"items": [], "armor": [], "paintings": []})[art].append(eintrag)

    # -- Texturen -------------------------------------------------------

    def textur(self, png: Path) -> str:
        """Nimmt die PNG ins Pack auf und gibt ihren Namen für Modelle zurück."""
        ns, name = self.teile(png)
        if png not in self.benutzt:
            self.benutzt.add(png)
            ziel = f"assets/{ns}/textures/item/{name}.png"
            self.dateien[ziel] = png.read_bytes()
            animation = png.with_name(png.name + ".mcmeta")
            if animation.is_file():
                self.dateien[ziel + ".mcmeta"] = animation.read_bytes()
        return f"{ns}:item/{name}"

    @staticmethod
    def suche(modell: Path, name: str) -> Path | None:
        """Erst neben dem Modell, dann in _shared, dann Ordner für Ordner nach oben."""
        ordner = modell.parent
        kandidaten = [ordner / f"{name}.png"]
        while ordner != ITEMS:
            kandidaten.append(ordner / GEMEINSAM / f"{name}.png")
            ordner = ordner.parent
        return next((k for k in kandidaten if k.is_file()), None)

    def setze_texturen(self, pfad: Path, modell: dict, vorlage: bool = False) -> list[str]:
        """Trägt die richtigen Texturpfade ein. Bei Vorlagen bleibt der Platz für das
        Bild frei, zurück kommen die Schlüssel, die jede Karte selbst füllt."""
        texturen, frei = modell.get("textures", {}), []
        for schluessel, wert in list(texturen.items()):
            pfad_alt = wert.get("sprite") if isinstance(wert, dict) else wert
            if not isinstance(pfad_alt, str):
                fehler.append(f"{kurz(pfad)}: Textur „{schluessel}“ ist ungültig")
                continue
            if pfad_alt.startswith("#"):
                continue  # Verweist auf einen anderen Eintrag im selben Modell
            name = re.split(r"[/:\\]", pfad_alt)[-1].removesuffix(".png")
            if vorlage and name == VORLAGE:
                frei.append(schluessel)
                del texturen[schluessel]
                continue
            png = self.suche(pfad, name)
            if png:
                neu = self.textur(png)
                texturen[schluessel] = {**wert, "sprite": neu} if isinstance(wert, dict) else neu
            elif not pfad_alt.startswith("minecraft:"):  # minecraft: = Textur aus dem Spiel
                fehler.append(f"{kurz(pfad)}: Textur „{name}.png“ fehlt")
        return frei

    # -- Modelle --------------------------------------------------------

    @staticmethod
    def pruefe_modell(pfad: Path, modell: dict) -> None:
        bekannt = {f"#{k}" for k in modell.get("textures", {})}
        elemente = modell.get("elements", [])
        if not elemente and "parent" not in modell:
            fehler.append(f"{kurz(pfad)}: Modell ist leer")
        ohne_textur, zu_gross = set(), False
        for element in elemente:
            for flaeche in element.get("faces", {}).values():
                verweis = flaeche.get("texture", "")
                if "#" + verweis.lstrip("#") not in bekannt:
                    ohne_textur.add(verweis or "leer")
            ecken = [*element.get("from", []), *element.get("to", [])]
            zu_gross |= any(not -16 <= wert <= 32 for wert in ecken)
        if ohne_textur and "parent" not in modell:
            fehler.append(f"{kurz(pfad)}: Flächen ohne Textur ({', '.join(sorted(ohne_textur))})")
        if zu_gross:
            fehler.append(f"{kurz(pfad)}: Modell ist zu groß, erlaubt sind Positionen von -16 bis 32")

    def lade_modell(self, pfad: Path) -> dict | None:
        modell = lies_json(pfad)
        if modell is None:
            return None
        self.pruefe_modell(pfad, modell)
        modell.pop("groups", None)  # Ordner aus Blockbench, im Spiel ohne Bedeutung
        return modell

    # -- Alles zusammen -------------------------------------------------

    def baue_items(self) -> None:
        dateien = sammle(ITEMS, ".png", ".json")
        pngs = [p for p in dateien if p.suffix == ".png"]
        modelle = [p for p in dateien if p.suffix == ".json"]
        for png in pngs:
            pruefe_png(png)
            if re.search(r"_\d+x\d+$", png.stem):
                warnungen.append(f"{kurz(png)}: Ist das ein Painting? Dann gehört es nach 2-paintings/")

        # 1. Eigene Modelle. Danach steht fest, welche PNGs nur Texturen sind
        vorlagen: dict[Path, tuple[str, list[str]]] = {}
        for pfad in modelle:
            modell = self.lade_modell(pfad)
            if pfad.stem == VORLAGE:
                if modell is None:
                    vorlagen[pfad.parent] = ("", [])
                    continue
                frei = self.setze_texturen(pfad, modell, vorlage=True)
                if not frei:
                    fehler.append(f"{kurz(pfad)}: Benutzt die Textur „{VORLAGE}.png“ nicht, sie ist der Platzhalter")
                ns, name = self.teile(pfad)
                self.dateien[f"assets/{ns}/models/item/{name}.json"] = als_json(modell)
                vorlagen[pfad.parent] = (f"{ns}:item/{name}", frei)
            elif pfad.name.startswith("_"):
                warnungen.append(f"{kurz(pfad)}: Wird nicht benutzt")
            elif modell is not None:
                self.setze_texturen(pfad, modell)
                self.item(pfad, modell)

        # 2. Übrige PNGs: flache Items oder Karten mit Vorlage
        eigene = {pfad.with_suffix("") for pfad in modelle}
        for png in pngs:
            if png in self.benutzt:
                continue
            versteckt = any(t.startswith("_") for t in png.relative_to(ITEMS).parts[1:])
            if versteckt or png.with_suffix("") in eigene:
                vorschau = png.with_name(png.name.removeprefix("_")).with_suffix("")
                ist_vorschau = png.name.startswith("_") and vorschau in eigene
                ist_vorlage = png.stem == VORLAGE and png.parent in vorlagen
                if ist_vorschau:
                    ns, name = self.teile(png.with_name(png.name.removeprefix("_")))
                    self.vorschau[f"{ns}:{name}"] = png
                if not (ist_vorschau or ist_vorlage):
                    warnungen.append(f"{kurz(png)}: Textur wird nicht verwendet")
                continue
            ordner = png.parent
            while ordner != ITEMS and ordner not in vorlagen:
                ordner = ordner.parent
            bild = self.textur(png)
            if ordner in vorlagen:
                parent, frei = vorlagen[ordner]
                self.item(png, {"parent": parent, "textures": {k: bild for k in frei}})
            else:
                self.item(png, {"parent": "minecraft:item/generated", "textures": {"layer0": bild}})


    def baue_armor(self) -> None:
        sets: dict[Path, list[Path]] = {}
        for png in sammle(ARMOR, ".png"):
            if len(png.relative_to(ARMOR).parts) < 3:
                fehler.append(f"{kurz(png)}: Jedes Set braucht einen eigenen Ordner im Namespace")
            elif png.stem not in EBENEN and png.stem not in ICONS:
                erlaubt = ", ".join([*EBENEN, *ICONS])
                fehler.append(f"{kurz(png)}: Dateiname ist unbekannt. Möglich sind: {erlaubt}")
            else:
                sets.setdefault(png.parent, []).append(png)

        for ordner, pngs in sets.items():
            ns, *rest = ordner.relative_to(ARMOR).parts
            name = "/".join(rest)
            ebenen, icons = {}, []
            for png in pngs:
                groesse = pruefe_png(png)
                if png.stem in EBENEN:
                    if groesse and groesse[0] != groesse[1] * EBENEN[png.stem]:
                        soll = "64×32" if EBENEN[png.stem] == 2 else "64×64"
                        fehler.append(
                            f"{kurz(png)}: Seitenverhältnis stimmt nicht "
                            f"({groesse[0]}×{groesse[1]}), richtig ist {soll} oder ein Vielfaches"
                        )
                    self.dateien[f"assets/{ns}/textures/entity/equipment/{png.stem}/{name}.png"] = png.read_bytes()
                    ebenen[png.stem] = [{"texture": f"{ns}:{name}"}]
                else:
                    icon = f"{name}_{png.stem}"
                    self.merke("Items", f"{ns}:{icon}")
                    self.dateien[f"assets/{ns}/textures/item/{icon}.png"] = png.read_bytes()
                    self.schreibe_item(
                        ns, icon, {"parent": "minecraft:item/generated", "textures": {"layer0": f"{ns}:item/{icon}"}}
                    )
                    icons.append({"name": f"{ns}:{icon}", "modell": f"{ns}:item/{icon}"})
            if not ebenen:
                fehler.append(f"{kurz(ordner)}: Es fehlt eine Textur zum Tragen, z. B. humanoid.png")
            self.merke("Armor", f"{ns}:{name}")
            self.dateien[f"assets/{ns}/equipment/{name}.json"] = als_json({"layers": ebenen})
            icons.sort(key=lambda i: ICONS.index(i["name"].rsplit("_", 1)[1]))
            self.zeige(ns, "armor", {"name": f"{ns}:{name}", "ebenen": [e for e in ebenen if e != "humanoid_baby"], "icons": icons})

    def baue_paintings(self, stonecutter: bool) -> None:
        for png in sammle(PAINTINGS, ".png"):
            treffer = re.fullmatch(r"(.+)_(\d+)x(\d+)", png.stem)
            if not treffer:
                fehler.append(f"{kurz(png)}: Größe fehlt im Namen, z. B. {png.stem}_2x1.png")
                continue
            breite, hoehe = int(treffer[2]), int(treffer[3])
            if not (1 <= breite <= 16 and 1 <= hoehe <= 16):
                fehler.append(f"{kurz(png)}: Größe {breite}x{hoehe} geht nicht, möglich sind 1 bis 16 Blöcke")
                continue
            groesse = pruefe_png(png)
            if groesse and groesse[0] * hoehe != groesse[1] * breite:
                warnungen.append(
                    f"{kurz(png)}: Bild ({groesse[0]}×{groesse[1]}) passt nicht zu {breite}x{hoehe} Blöcken "
                    "und wird verzerrt"
                )
            if groesse and ist_durchsichtig(png):
                warnungen.append(
                    f"{kurz(png)}: Hat durchsichtige Stellen, die werden im Spiel mit Streifen gefüllt"
                )
            ns, *ordner = png.relative_to(PAINTINGS).parent.parts
            name = "/".join([*ordner, treffer[1]])
            self.merke("Paintings", f"{ns}:{name}")
            self.dateien[f"assets/{ns}/textures/painting/{name}.png"] = png.read_bytes()
            self.daten[f"data/{ns}/painting_variant/{name}.json"] = als_json(
                {
                    "asset_id": f"{ns}:{name}",
                    "width": breite,
                    "height": hoehe,
                    # Steht im Spiel beim Item, so erkennt man das Painting
                    "title": {"text": treffer[1].replace("_", " ").title(), "color": "yellow"},
                    "author": {"text": ns, "color": "gray"},
                }
            )
            self.zeige(ns, "paintings", {"name": f"{ns}:{name}", "breite": breite, "hoehe": hoehe})
            if stonecutter:
                self.baue_rezept(png, ns, name, breite, hoehe)

    def baue_rezept(self, png: Path, ns: str, name: str, breite: int, hoehe: int) -> None:
        """Rezept für den Stonecutter, dazu ein kleines Modell als Vorschaubild."""
        icon = f"painting/{name}"
        # Texturen für Items müssen in textures/item/ liegen, deshalb hier noch einmal
        self.dateien[f"assets/{ns}/textures/item/{icon}.png"] = png.read_bytes()
        b, h = (14 * wert / max(breite, hoehe) / 2 for wert in (breite, hoehe))
        seite = {"texture": "#bild"}
        self.schreibe_item(
            ns,
            icon,
            {
                "parent": "minecraft:item/generated",
                "textures": {"bild": f"{ns}:item/{icon}", "particle": f"{ns}:item/{icon}"},
                "elements": [
                    {
                        "from": [8 - b, 8 - h, 7.5],
                        "to": [8 + b, 8 + h, 8.5],
                        "faces": {
                            "south": {"uv": [0, 0, 16, 16], **seite},
                            "north": {"uv": [16, 0, 0, 16], **seite},
                            "up": {"uv": [0, 0, 16, 0.5], **seite},
                            "down": {"uv": [0, 15.5, 16, 16], **seite},
                            "west": {"uv": [0, 0, 0.5, 16], **seite},
                            "east": {"uv": [15.5, 0, 16, 16], **seite},
                        },
                    }
                ],
            },
        )
        self.daten[f"data/{ns}/recipe/{icon}.json"] = als_json(
            {
                "type": "minecraft:stonecutting",
                "ingredient": "minecraft:painting",
                "result": {
                    "id": "minecraft:painting",
                    "count": 1,
                    "components": {"minecraft:painting/variant": f"{ns}:{name}", "minecraft:item_model": f"{ns}:{icon}"},
                },
            }
        )

    def baue_overrides(self) -> int:
        """Übernimmt alles unverändert. Geprüft wird nur, was Minecraft sonst ohne
        verständliche Meldung ignoriert. Muss nach allem anderen laufen."""
        anzahl = 0
        for pfad in sorted(OVERRIDES.rglob("*")) if OVERRIDES.is_dir() else []:
            if pfad.is_dir() or pfad.name in IGNORIERT:
                continue
            ziel, endung = pfad.relative_to(OVERRIDES).as_posix(), pfad.suffix.lower()
            teile = ziel.split("/")
            if endung in ROHDATEIEN:
                warnungen.append(f"{kurz(pfad)}: Kommt nicht ins Pack, Rohdateien gehören nach 6-raw/")
                continue
            if ziel == "pack.mcmeta":
                fehler.append(f"{kurz(pfad)}: Die Datei erzeugt das Skript selbst, Einstellungen dazu stehen in config.toml")
                continue
            if ziel != "pack.png" and (teile[0] != "assets" or len(teile) < 3):
                fehler.append(f"{kurz(pfad)}: Muss in assets/<Namespace>/ liegen, z. B. 4-overrides/assets/minecraft/lang/de_de.json")
                continue
            if falsch := [t for t in teile if not ERLAUBT.fullmatch(t)]:
                fehler.append(
                    f"{kurz(pfad)}: „{falsch[0]}“ ist als Name nicht erlaubt. "
                    "Nur Kleinbuchstaben, Zahlen, _ - und ."
                )
                continue
            if ziel in self.dateien:
                fehler.append(f"{kurz(pfad)}: Diese Datei erzeugt das Skript schon aus 1-items/, 2-paintings/ oder 3-armor/")
                continue
            inhalt = pfad.read_bytes()
            if endung in FALSCHER_SOUND:
                fehler.append(f"{kurz(pfad)}: Minecraft spielt nur Sounds im Format .ogg ab")
            elif endung == ".ogg" and not (inhalt[:4] == b"OggS" and b"\x01vorbis" in inhalt[:64]):
                fehler.append(f"{kurz(pfad)}: Ist kein Ogg Vorbis, bitte neu exportieren. Umbenennen reicht nicht")
            elif endung == ".png" and inhalt[:8] != b"\x89PNG\r\n\x1a\n":
                fehler.append(f"{kurz(pfad)}: Ist keine gültige PNG-Datei")
            elif endung in (".json", ".mcmeta"):
                try:
                    json.loads(inhalt.decode("utf-8"))
                except json.JSONDecodeError as e:
                    fehler.append(f"{kurz(pfad)}: JSON ist kaputt (Zeile {e.lineno}: {e.msg})")
                except UnicodeDecodeError:
                    fehler.append(f"{kurz(pfad)}: JSON ist kaputt (kein UTF-8)")
            self.dateien[ziel] = inhalt
            anzahl += 1
        self.pruefe_sounds()
        return anzahl

    def pruefe_sounds(self) -> None:
        """Steht in einer sounds.json ein eigener Sound, den es nicht gibt?"""
        for pfad in sorted(OVERRIDES.glob("assets/*/sounds.json")):
            try:
                ereignisse = json.loads(pfad.read_text("utf-8"))
                sounds = [s for e in ereignisse.values() for s in e.get("sounds", [])]
                namen = {s if isinstance(s, str) else s["name"] for s in sounds if isinstance(s, str) or s.get("type") != "event"}
            except ValueError:
                continue  # Schon als kaputt gemeldet
            except (AttributeError, KeyError, TypeError):
                fehler.append(f"{kurz(pfad)}: Der Aufbau stimmt nicht")
                continue
            eigener = pfad.parent.name
            for name in sorted(namen):
                # Ohne Namespace meint Minecraft immer seinen eigenen, auch in gv/sounds.json
                ns, _, rest = name.rpartition(":")
                if ns not in ("", "minecraft") and f"assets/{ns}/sounds/{rest}.ogg" not in self.dateien:
                    fehler.append(f"{kurz(pfad)}: Sound „{name}“ fehlt, erwartet wird assets/{ns}/sounds/{rest}.ogg")
                elif not ns and eigener != "minecraft" and f"assets/{eigener}/sounds/{rest}.ogg" in self.dateien:
                    fehler.append(f"{kurz(pfad)}: Bei „{name}“ fehlt der Namespace, richtig ist „{eigener}:{name}“")


# --------------------------------------------------------------- Webseite


class Website:
    def __init__(self, bau: Bau, config: dict):
        self.bau = bau
        self.config = config
        self.dateien: dict[str, bytes] = {}
        self.bilder: dict[str, dict] = {}  # Bilder der Seite, die gerade entsteht

    def bild(self, pfad: str) -> str:
        """Nimmt eine Datei aus dem Pack in die Seite auf und gibt ihren Namen zurück.
        Die Bilder stecken direkt in daten.js, so klappt die Seite auch per Doppelklick."""
        daten = self.bau.dateien[pfad]
        eintrag = {"url": "data:image/png;base64," + base64.b64encode(daten).decode("ascii")}
        if pfad + ".mcmeta" in self.bau.dateien:
            eintrag["animiert"] = True
        self.bilder[pfad] = eintrag
        return pfad

    def modell(self, name: str) -> dict:
        """Liest ein fertiges Modell und löst auf, was es von seiner Vorlage übernimmt."""
        ns, pfad = name.split(":")
        modell = json.loads(self.bau.dateien[f"assets/{ns}/models/{pfad}.json"])
        parent = modell.get("parent", "")
        if f"assets/{parent.replace(':', '/models/', 1)}.json" in self.bau.dateien:
            oben = self.modell(parent)
            return {
                **oben,
                **modell,
                "parent": oben.get("parent", ""),
                "textures": {**oben.get("textures", {}), **modell.get("textures", {})},
                "display": {**oben.get("display", {}), **modell.get("display", {})},
            }
        return modell

    def item(self, eintrag: dict) -> dict:
        """So sieht das Item im Inventar aus: eigenes Vorschaubild, 3D-Modell oder flaches Bild."""
        name = eintrag["name"]
        if name in self.bau.vorschau:
            daten = self.bau.vorschau[name].read_bytes()
            self.bilder[f"vorschau/{name}"] = {"url": "data:image/png;base64," + base64.b64encode(daten).decode("ascii")}
            return {"name": name, "bild": f"vorschau/{name}"}

        modell = self.modell(eintrag["modell"])
        texturen, fremd = {}, False
        for schluessel, wert in modell.get("textures", {}).items():
            wert = wert["sprite"] if isinstance(wert, dict) else wert
            if not wert.startswith("#"):
                ns, _, pfad = wert.rpartition(":")
                datei = f"assets/{ns}/textures/{pfad}.png"
                if datei in self.bau.dateien:
                    wert = datei
                else:
                    fremd = True  # Textur aus Minecraft selbst, die haben wir nicht
                    continue
            texturen[schluessel] = wert
        if modell.get("elements") and not fremd:
            for datei in texturen.values():
                if not datei.startswith("#"):
                    self.bild(datei)
            # Ohne eigene Einstellung gilt die Ansicht aus Minecraft: Blöcke schräg, Items von vorn
            standard = [30, 225, 0] if "block" in modell.get("parent", "") else [0, 0, 0]
            drehung = modell.get("display", {}).get("gui", {}).get("rotation", standard)
            return {"name": name, "modell": {"elemente": modell["elements"], "texturen": texturen, "drehung": drehung}}
        if "layer0" in texturen and not modell.get("elements"):
            return {"name": name, "bild": self.bild(texturen["layer0"])}
        warnungen.append(
            f"{name}: Die Webseite kann das Modell nicht zeichnen, es benutzt Teile aus Minecraft. "
            f"Leg ein eigenes Bild daneben: _{name.rsplit('/', 1)[-1].rsplit(':', 1)[-1]}.png"
        )
        return {}

    def raum(self, ns: str) -> dict:
        """Alles aus einem Namespace, was nicht versteckt ist."""
        versteckt = set(self.config["verstecken"])
        inhalt = self.bau.web[ns]
        nach_name = lambda e: e["name"]
        sichtbar = {art: sorted((e for e in li if e["name"] not in versteckt), key=nach_name) for art, li in inhalt.items()}
        items = [i for i in map(self.item, sichtbar["items"]) if i]
        armor = []
        for s in sichtbar["armor"]:
            pfad = s["name"].split(":")[1]
            ebenen = {e: self.bild(f"assets/{ns}/textures/entity/equipment/{e}/{pfad}.png") for e in s["ebenen"]}
            icons = [i for i in map(self.item, s["icons"]) if i and i["name"] not in versteckt]
            armor.append({"name": s["name"], "ebenen": ebenen, "icons": icons})
        paintings = [
            {**p, "bild": self.bild(f"assets/{ns}/textures/painting/{p['name'].split(':')[1]}.png")}
            for p in sichtbar["paintings"]
        ]
        return {"name": ns, "items": items, "armor": armor, "paintings": paintings}

    def seite(self, ziel: str, titel: str, koerper: str, klasse: str = "", skripte: tuple[str, ...] = ()) -> None:
        wurzel = "../" * ziel.count("/")
        kopf = "".join(f'<script defer src="{pfad}"></script>\n' for pfad in skripte)
        vorlage = (WEBSITE / "vorlage.html").read_text("utf-8")
        for schluessel, wert in {
            "TITEL": html.escape(titel), "KLASSE": klasse, "SKRIPTE": kopf, "INHALT": koerper, "WURZEL": wurzel,
        }.items():
            vorlage = vorlage.replace("{{" + schluessel + "}}", wert)
        self.dateien[ziel] = vorlage.encode("utf-8")

    def baue(self) -> None:
        for datei in ("logo.svg", "schrift-text.css", "schrift-titel.css", "seite.js", "stil.css", "thema.js"):
            self.dateien[datei] = (WEBSITE / datei).read_bytes().replace(b"\r\n", b"\n")
        teil = lambda name: (WEBSITE / name).read_text("utf-8")

        gruppen: dict[str, list[tuple[str, str]]] = {}
        gezeigt: set[str] = set()
        for seite in self.config.get("seite", []):
            name, gruppe = seite["name"], seite["gruppe"]
            ordner = f"{adresse(gruppe)}/{adresse(name)}"
            if f"{ordner}/index.html" in self.dateien:
                fehler.append(f"config.toml: Die Seite „{name}“ in „{gruppe}“ gibt es doppelt")
                continue
            for ns in seite["namespaces"]:
                if ns not in self.bau.web:
                    warnungen.append(f"config.toml: Auf der Seite „{name}“ steht „{ns}“, dazu gibt es keine Dateien")
            self.bilder = {}
            raeume = [self.raum(ns) for ns in seite["namespaces"] if ns in self.bau.web]
            gezeigt.update(r["name"] for r in raeume)
            daten = als_json({"namespaces": raeume, "bilder": self.bilder})
            self.dateien[f"{ordner}/daten.js"] = b"const SEITE = " + daten.rstrip() + b";\n"
            koerper = teil("teil-seite.html").replace("{{NAME}}", html.escape(name))
            self.seite(f"{ordner}/index.html", f"{name}: Just Survival", koerper, skripte=("daten.js", "../../seite.js"))
            gruppen.setdefault(gruppe, []).append((name, ordner))

        for ns in sorted(set(self.bau.web) - gezeigt):
            warnungen.append(f"{ns}: Steht auf keiner Seite der Webseite, siehe [[website.seite]] in config.toml")
        namen = {e["name"] for inhalt in self.bau.web.values() for li in inhalt.values() for e in li}
        namen |= {i["name"] for inhalt in self.bau.web.values() for s in inhalt["armor"] for i in s["icons"]}
        for name in sorted(set(self.config["verstecken"]) - namen):
            warnungen.append(f"config.toml: „{name}“ soll versteckt werden, den Namen gibt es aber nicht")

        liste = ""
        for gruppe, seiten in gruppen.items():
            links = "".join(f'<a class="name" href="{ordner}/index.html">{html.escape(n)}</a>' for n, ordner in seiten)
            liste += f'<h2>{html.escape(gruppe)}</h2>\n<div class="namen">{links}</div>\n'
        self.seite("index.html", "Just Survival: Resourcepack", teil("teil-start.html").replace("{{SEITEN}}", liste), "start")
        self.seite("anleitung/index.html", "Anleitung: Just Survival", teil("teil-anleitung.html"))


# -------------------------------------------------------------- Schreiben


def schreibe_pack(ordner: Path, dateien: dict[str, bytes]) -> int:
    """Schreibt nur, was sich geändert hat, und löscht, was nicht mehr dazugehört."""
    geaendert = 0
    for name, inhalt in dateien.items():
        ziel = ordner / name
        if not ziel.is_file() or ziel.read_bytes() != inhalt:
            ziel.parent.mkdir(parents=True, exist_ok=True)
            ziel.write_bytes(inhalt)
            geaendert += 1
    for alt in sorted(ordner.rglob("*"), reverse=True):
        if alt.is_dir():
            if not any(alt.iterdir()):
                alt.rmdir()
        elif alt.relative_to(ordner).as_posix() not in dateien:
            alt.unlink()
            geaendert += 1
    return geaendert


def schreibe_zip(ziel: Path, dateien: dict[str, bytes]) -> None:
    """Festes Datum und feste Reihenfolge: Gleicher Inhalt ergibt immer die gleiche ZIP."""
    ziel.parent.mkdir(exist_ok=True)
    with zipfile.ZipFile(ziel, "w", zipfile.ZIP_DEFLATED) as z:
        for name in sorted(dateien):
            info = zipfile.ZipInfo(name, (2026, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(info, dateien[name])


def mcmeta(beschreibung: str, nummer: int) -> bytes:
    return als_json({"pack": {"description": beschreibung, "min_format": nummer, "max_format": nummer}})


def passt(ordner: Path, dateien: dict[str, bytes]) -> bool:
    """Ist der Ordner genau das, was das Skript bauen würde?"""
    da = {p.relative_to(ordner).as_posix(): p.read_bytes() for p in ordner.rglob("*") if p.is_file()}
    return da == dateien


def namen_im_release(repo: str) -> set[str]:
    """Liest die Namensliste, die am letzten Release hängt."""
    try:
        url = f"https://github.com/{repo}/releases/latest/download/namen.txt"
        with urllib.request.urlopen(url, timeout=10) as antwort:
            return set(antwort.read().decode("utf-8").splitlines())
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return set()  # Es gibt noch kein Release
        print(f"Hinweis: Vergleich mit dem letzten Release nicht möglich (Fehler {e.code})\n")
    except OSError:
        print("Hinweis: Vergleich mit dem letzten Release nicht möglich, keine Verbindung zu GitHub\n")
    return set()


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    optionen = set(sys.argv[1:])
    if unbekannt := optionen - {"--ja", "--pruefen"}:
        print(f"Unbekannte Option: {', '.join(sorted(unbekannt))}")
        return 1
    pruefen = "--pruefen" in optionen
    if not pruefen:
        for ordner in (ITEMS, PAINTINGS, ARMOR, OVERRIDES, RAW, BUILD):
            ordner.mkdir(exist_ok=True)  # Leere Ordner speichert Git nicht
    config = lies_config()
    bau = Bau()
    bau.baue_items()
    bau.baue_armor()
    bau.baue_paintings(config.get("paintings", {}).get("stonecutter", False))
    overrides = bau.baue_overrides()
    website = Website(bau, config.get("website", {}))
    if not fehler:
        website.baue()

    if warnungen:
        print(f"Warnungen ({len(warnungen)}):")
        print(*(f"  - {w}" for w in warnungen), sep="\n", end="\n\n")
    if fehler:
        print(f"Fehler ({len(fehler)}):")
        print(*(f"  - {f}" for f in fehler), sep="\n", end="\n\n")
        print("Es wurde nichts gebaut, der bisherige Stand ist unverändert.")
        return 1
    if not any(bau.namen.values()) and not overrides:
        print("In 1-items/, 2-paintings/, 3-armor/ und 4-overrides/ liegt noch nichts. Es wurde nichts gebaut.")
        return 1

    pack = config["pack"]
    bau.dateien["pack.mcmeta"] = mcmeta(pack["beschreibung"], pack["format"])
    bau.daten["pack.mcmeta"] = mcmeta(f"{pack['beschreibung']}: Paintings", pack["format_datapack"])
    liste = sorted(f"{art} {name}" for art, namen in bau.namen.items() for name in namen)

    if fehlend := sorted(namen_im_release(config["github"]["repo"]) - set(liste)):
        print(f"Diese Namen aus dem letzten Release fehlen jetzt ({len(fehlend)}):")
        print(*(f"  - {n}" for n in fehlend), sep="\n")
        print("Fertige Items, Armor und Paintings mit diesen Namen verlieren im Spiel ihr Aussehen.\n")
        if not pruefen and "--ja" not in optionen:
            try:
                antwort = input("Trotzdem bauen? (j/n) ")
            except EOFError:
                antwort = ""
            if antwort.strip().lower() not in ("j", "ja"):
                print("Abgebrochen, der bisherige Stand ist unverändert.")
                return 1
            print()

    ordner = {PACK: bau.dateien, DATAPACK: bau.daten, SITE: website.dateien}
    if pruefen and (alt := [o.name + "/" for o, dateien in ordner.items() if not passt(o, dateien)]):
        print(f"{' und '.join(alt)} ist nicht auf dem neuesten Stand.")
        print("Bitte build.bat starten und die geänderten Dateien mit pushen.")
        return 1
    try:
        geaendert = 0 if pruefen else sum(schreibe_pack(o, dateien) for o, dateien in ordner.items())
        schreibe_zip(BUILD / "js-resourcepack.zip", bau.dateien)
        schreibe_zip(BUILD / "js-rp-datapack.zip", bau.daten)
        (BUILD / "namen.txt").write_bytes(("\n".join(liste) + "\n").encode("utf-8"))
    except PermissionError as e:
        print(f"Kein Zugriff auf {e.filename}. Ist die Datei noch in einem anderen Programm offen?")
        return 1

    for art, namen in bau.namen.items():
        if namen:
            print(f"{art} ({len(namen)}):")
            print(*(f"  {n}" for n in sorted(namen)), sep="\n", end="\n\n")
    if overrides:
        print(f"Overrides: {overrides} {'Datei' if overrides == 1 else 'Dateien'} übernommen\n")
    if pruefen:
        print("Alles in Ordnung, pack/, datapack/ und site/ sind aktuell.")
        return 0
    print(f"Fertig. {geaendert} Dateien geändert.")
    print("Zum Testen: 7-build/js-resourcepack.zip und 7-build/js-rp-datapack.zip")
    return 0


if __name__ == "__main__":
    sys.exit(main())
