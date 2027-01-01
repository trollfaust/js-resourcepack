# js-resourcepack
Resourcepack für den privaten Minecraft Server Just-Survival.

## So geht es
Alles, womit man direkt arbeitet, liegt in `resourcepack-werkstatt/`.

1. PNG oder Modell in `1-items/`, `2-paintings/` oder `3-armor/` ablegen, alles andere in `4-overrides/`
2. `build.bat` doppelklicken. Das Skript prüft alles und erzeugt das fertige Pack
3. `7-build/js-resourcepack.zip` in den Ordner `resourcepacks` einer Testinstanz kopieren und im Spiel ansehen. Bei Paintings zusätzlich `7-build/js-rp-datapack.zip` in den Ordner `datapacks` der Testwelt und die Welt neu laden

4. Alle Änderungen auf den Branch `dev` pushen, auch die in `pack/`, `datapack/` und `site/`. GitHub öffnet automatisch einen Pull Request und prüft, ob `build.bat` gelaufen ist
5. Pull Request mergen. Hat sich das Pack geändert, erstellt GitHub ein Release mit der nächsten Nummer. Hat sich die Webseite geändert, geht sie neu online

Gebraucht wird Python ab Version 3.11, sonst nichts.

- **Release macht Probleme:** im gemergten Pull Request auf „Revert“ klicken und mergen, dann entsteht ein neues Release mit dem alten Stand. Danach `main` wieder in `dev` holen
- **Name fehlt:** Das Skript vergleicht mit dem letzten Release und fragt nach, bevor ein Name verschwindet. Ohne Nachfrage geht es mit `python build.py --ja`

## Namen
In `1-items/`, `2-paintings/` und `3-armor/` ist der erste Ordner der Namespace, alles darunter gehört zum Namen:

| Datei | Name im Spiel |
| --- | --- |
| `1-items/gv/icons/coin.png` | `gv:icons/coin` |
| `1-items/gv/trophies/phase_trophy.json` | `gv:trophies/phase_trophy` |
| `3-armor/anna/knight/` | `anna:knight` |
| `2-paintings/anna/sunset_2x1.png` | `anna:sunset`, 2 Blöcke breit und 1 hoch |

- Erlaubt sind nur Kleinbuchstaben, Zahlen, `_`, `-` und `.`
- Nachträglich möglichst nichts umbenennen oder verschieben, sonst verlieren fertige Items ihr Modell

## Items
- **Flaches Item:** nur eine PNG
- **3D-Modell:** in Blockbench als `Java Block/Item` mit `Export Block/Item Model` exportieren und alle PNGs danebenlegen. Die Texturpfade trägt das Skript ein, die PNGs müssen nur so heißen wie im Modell
- **Viele Bilder, ein Modell:** Modell als `_template.json` mit der Textur `_template.png` ablegen. Jede andere PNG im Ordner und in Unterordnern bekommt dieses Modell mit ihrem eigenen Bild
- **Eine Textur für mehrere Modelle:** in einen Ordner `_shared` legen

- **Hut oder Helm:** ein normales Item. In ModelApplier danach mit SlotApplier den Head-Slot zuweisen. Wie es auf dem Kopf sitzt, steht in Blockbench unter Display → Head

## Armor und Elytra
Nur nötig für Chestplate, Leggings, Boots und Elytra oder für Helme in der normalen Helm-Form. Ein Ordner pro Set, jede Datei ist optional, eine zum Tragen muss dabei sein:

| Datei | Wofür | Größe |
| --- | --- | --- |
| `humanoid.png` | Helmet, Chestplate und Boots getragen | 64×32 |
| `humanoid_leggings.png` | Leggings getragen | 64×32 |
| `humanoid_baby.png` | Getragen von Baby-Mobs, z. B. Baby Zombies | 64×64 |
| `wings.png` | Elytra getragen | 64×32 |
| `helmet.png`, `chestplate.png`, `leggings.png`, `boots.png`, `elytra.png` | Eigenes Icon, wird z. B. `anna:knight_helmet` | 16×16 |

Größere Texturen gehen auch, solange das Seitenverhältnis stimmt.

## Paintings
Die Größe in Blöcken steht am Ende des Namens, möglich sind 1 bis 16. Pro Block sind 16×16 Pixel oder ein Vielfaches davon sinnvoll. Das Bild muss bis zum Rand gehen und darf nicht durchsichtig sein. Titel und Namespace stehen im Spiel beim Item.

`stonecutter = true` in `config.toml` erzeugt für jedes Painting ein Rezept mit Vorschaubild.

## Overrides
Für alles, was kein Item, Painting oder Armor ist, z. B. Sounds, Texte oder geänderte Texturen aus Minecraft. Der Inhalt von `4-overrides/` kommt unverändert ins Resourcepack, der Aufbau ist also wie in jedem Resourcepack:

| Datei | Wofür |
| --- | --- |
| `assets/gv/sounds/boom.ogg` | Eigener Sound, nur Ogg Vorbis |
| `assets/gv/sounds.json` | Meldet die Sounds an: `{"boom": {"sounds": ["gv:boom"]}}`. Im Spiel: `/playsound gv:boom master @s` |
| `assets/minecraft/lang/de_de.json`, `en_us.json` | Texte ändern, nur die geänderten Zeilen. Jede Sprache braucht ihre eigene Datei |
| `assets/minecraft/textures/...` | Ersetzt die Textur aus Minecraft für alle |
| `pack.png` | Bild in der Liste der Resourcepacks |

- Auf der Webseite und in der Namensliste taucht davon nichts auf
- Erzeugt das Skript dieselbe Datei schon selbst, gibt es einen Fehler

## Webseite
Zeigt den Spielern alle Bilder und kopiert beim Anklicken den Namen. Lokal ansehen: `site/index.html` doppelklicken.

- **Seiten:** Jeder Block `[[website.seite]]` in `config.toml` ist eine Seite mit Name, Gruppe und ihren Namespaces. Namespaces ohne Seite werden nicht gezeigt, das Skript weist darauf hin
- **Verstecken:** einzelne Namen in `verstecken` eintragen. Ganz geheim sind sie nicht, weil das Repo öffentlich ist
- **3D-Modelle** zeichnet die Webseite so, wie sie im Inventar aussehen. Ein eigenes Bild geht vor: `_wizard.png` neben `wizard.json`
- **Aussehen und Texte** ändert man in `website/`, danach `build.bat` starten

## Ordner
| Ordner oder Datei | Inhalt |
| --- | --- |
| `resourcepack-werkstatt/` | Eigene Dateien, nur hier wird gearbeitet |
| `resourcepack-werkstatt/1-items/`, `2-paintings/`, `3-armor/` | Bilder und Modelle |
| `resourcepack-werkstatt/4-overrides/` | Sounds, Texte und anderes, kommt unverändert ins Resourcepack |
| `resourcepack-werkstatt/6-raw/` | Platz für `.bbmodel` und Rohdateien, nur lokal |
| `resourcepack-werkstatt/7-build/` | ZIPs zum Testen, nur lokal |
| `resourcepack-werkstatt/config.toml` | Beschreibung, Format-Nummern für die Minecraft-Version, Stonecutter, Seiten der Webseite |
| `build.py` | Das Skript, gestartet wird es mit `build.bat` |
| `pack/`, `datapack/`, `site/` | Fertiges Resourcepack, Datapack und Webseite, nicht von Hand ändern |
| `website/` | Vorlagen für die Webseite |
| `.github/workflows/` | Abläufe auf GitHub: Prüfung, Pull Request, Release und Webseite |

## Im Spiel testen
```
/give @s minecraft:paper[minecraft:item_model="gv:icons/coin"]
/give @s minecraft:diamond_helmet[minecraft:item_model="gv:trophies/phase_trophy",minecraft:equippable={slot:"head"}]
/give @s minecraft:diamond_chestplate[minecraft:equippable={slot:"chest",asset_id:"anna:knight"}]
/give @s minecraft:elytra[minecraft:equippable={slot:"chest",asset_id:"anna:dragon",damage_on_hurt:false}]
/give @s minecraft:painting[minecraft:painting/variant="anna:sunset"]
```
