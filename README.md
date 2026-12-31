# js-resourcepack
Resourcepack für den privaten Minecraft Server Just-Survival.

## So geht es
1. PNG oder Modell in `src/items/` ablegen
2. `build.bat` doppelklicken. Das Skript prüft alles und erzeugt das fertige Pack
3. `build/RP.zip` in den Ordner `resourcepacks` einer Testinstanz kopieren und im Spiel ansehen

Gebraucht wird Python ab Version 3.11, sonst nichts.

## Namen
Der erste Ordner ist der Namespace, alles darunter gehört zum Namen:

| Datei | Name im Spiel |
| --- | --- |
| `src/items/gv/icons/coin.png` | `gv:icons/coin` |
| `src/items/gv/trophies/phase_trophy.json` | `gv:trophies/phase_trophy` |

- Erlaubt sind nur Kleinbuchstaben, Zahlen, `_`, `-` und `.`
- Nachträglich nichts umbenennen oder verschieben, sonst verlieren fertige Items ihr Modell

## Items
- **Flaches Item:** nur eine PNG
- **3D-Modell:** in Blockbench als `Java Block/Item` mit `Export Block/Item Model` exportieren und alle PNGs danebenlegen. Die Texturpfade trägt das Skript ein, die PNGs müssen nur so heißen wie im Modell
- **Viele Bilder, ein Modell:** Modell als `_template.json` mit der Textur `_template.png` ablegen. Jede andere PNG im Ordner und in Unterordnern bekommt dieses Modell mit ihrem eigenen Bild
- **Eine Textur für mehrere Modelle:** in einen Ordner `_shared` legen

## Ordner
| Ordner oder Datei | Inhalt |
| --- | --- |
| `src/` | Eigene Dateien, nur hier wird gearbeitet |
| `pack/` | Fertiges Resourcepack, nicht von Hand ändern |
| `build/` | ZIP zum Testen, nur lokal |
| `raw/` | Platz für `.bbmodel` und Rohdateien, nur lokal |
| `config.toml` | Beschreibung und Format-Nummer für die Minecraft-Version |

## Im Spiel testen
```
/give @s minecraft:paper[minecraft:item_model="gv:icons/coin"]
```
