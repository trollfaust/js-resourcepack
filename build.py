"""Baut aus den Dateien in src/ das fertige Resourcepack und das Datapack für Paintings.

Ablauf:
  1. src/items/, src/armor/ und src/paintings/ einlesen und alles prüfen
  2. Bei Fehlern: alle auflisten und abbrechen, der alte Stand bleibt unverändert
  3. Sonst: pack/ und datapack/ aktualisieren, build/RP.zip und build/DP.zip packen

Item:      textures/item/...  das Bild
           models/item/...    die Form und welches Bild sie benutzt
           items/...          verbindet den Namen im Spiel mit dem Modell
Armor:     textures/entity/equipment/<Ebene>/...  die Texturen
           equipment/...      sagt, welche Textur auf welche Ebene kommt
Painting:  textures/painting/...  das Bild
           painting_variant/...   die Größe in Blöcken (liegt im Datapack)
"""

import json
import re
import struct
import sys
import zipfile
from pathlib import Path

try:
    import tomllib
except ModuleNotFoundError:
    sys.exit("Python ist zu alt. Es wird mindestens Version 3.11 gebraucht.")

ROOT = Path(__file__).resolve().parent
ITEMS = ROOT / "src" / "items"
ARMOR = ROOT / "src" / "armor"
PAINTINGS = ROOT / "src" / "paintings"
PACK = ROOT / "pack"
DATAPACK = ROOT / "datapack"
BUILD = ROOT / "build"

ERLAUBT = re.compile(r"[a-z0-9_.-]+")
MAX_NAME = 50  # So viele Zeichen passen im Anvil in das Namensfeld
VORLAGE = "_template"
GEMEINSAM = "_shared"
IGNORIERT = ("Thumbs.db", "desktop.ini", ".DS_Store", ".gitkeep")

# Ebenen der getragenen Armor, so heißen sie auch in Minecraft. Dahinter Breite : Höhe
EBENEN = {"humanoid": 2, "humanoid_leggings": 2, "humanoid_baby": 1, "wings": 2}
ICONS = ("helmet", "chestplate", "leggings", "boots", "elytra")

fehler: list[str] = []
warnungen: list[str] = []


def kurz(pfad: Path) -> str:
    """Pfad ab src/, so wie man ihn im Explorer sieht."""
    return pfad.relative_to(ROOT).as_posix()


def als_json(daten) -> bytes:
    return (json.dumps(daten, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8")


# ---------------------------------------------------------------- Einlesen


def lies_config() -> dict:
    try:
        config = tomllib.loads((ROOT / "config.toml").read_text("utf-8-sig"))
        pack = config["pack"]
        if any(type(pack[k]) is not int for k in ("format", "format_datapack")):
            raise ValueError("format und format_datapack müssen ganze Zahlen sein")
        if not isinstance(pack["beschreibung"], str):
            raise ValueError("beschreibung muss ein Text sein")
        if type(config["paintings"]["stonecutter"]) is not bool:
            raise ValueError("stonecutter muss true oder false sein")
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


def sammle(basis: Path, *endungen: str) -> list[Path]:
    """Alle brauchbaren Dateien unter src/items/, src/armor/ oder src/paintings/."""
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

    # -- Namen ----------------------------------------------------------

    @staticmethod
    def teile(pfad: Path) -> tuple[str, str]:
        """src/items/gv/icons/coin.png -> ("gv", "icons/coin")"""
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
            ebenen = {}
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
            if not ebenen:
                fehler.append(f"{kurz(ordner)}: Es fehlt eine Textur zum Tragen, z. B. humanoid.png")
            self.merke("Armor", f"{ns}:{name}")
            self.dateien[f"assets/{ns}/equipment/{name}.json"] = als_json({"layers": ebenen})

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


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    config = lies_config()
    bau = Bau()
    bau.baue_items()
    bau.baue_armor()
    bau.baue_paintings(config.get("paintings", {}).get("stonecutter", False))

    if warnungen:
        print(f"Warnungen ({len(warnungen)}):")
        print(*(f"  - {w}" for w in warnungen), sep="\n", end="\n\n")
    if fehler:
        print(f"Fehler ({len(fehler)}):")
        print(*(f"  - {f}" for f in fehler), sep="\n", end="\n\n")
        print("Es wurde nichts gebaut, der bisherige Stand ist unverändert.")
        return 1
    if not any(bau.namen.values()):
        print("In src/ liegt noch nichts. Es wurde nichts gebaut.")
        return 1

    pack = config["pack"]
    bau.dateien["pack.mcmeta"] = mcmeta(pack["beschreibung"], pack["format"])
    bau.daten["pack.mcmeta"] = mcmeta(f"{pack['beschreibung']}: Paintings", pack["format_datapack"])
    try:
        geaendert = schreibe_pack(PACK, bau.dateien) + schreibe_pack(DATAPACK, bau.daten)
        schreibe_zip(BUILD / "RP.zip", bau.dateien)
        schreibe_zip(BUILD / "DP.zip", bau.daten)
    except PermissionError as e:
        print(f"Kein Zugriff auf {e.filename}. Ist die Datei noch in einem anderen Programm offen?")
        return 1

    for art, namen in bau.namen.items():
        if namen:
            print(f"{art} ({len(namen)}):")
            print(*(f"  {n}" for n in sorted(namen)), sep="\n", end="\n\n")
    print(f"Fertig. {geaendert} Dateien geändert, zum Testen: build/RP.zip und build/DP.zip")
    return 0


if __name__ == "__main__":
    sys.exit(main())
