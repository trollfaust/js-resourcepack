// Zeichnet die Seite eines Spielers aus den Daten, die build.py in daten.js schreibt
"use strict";

const BILDER = {};
const GROESSE = 416; // Auflösung der Kreise, angezeigt werden sie kleiner

function flaeche(breite, hoehe) {
  const c = document.createElement("canvas");
  c.width = breite;
  c.height = hoehe;
  return c;
}

function element(art, klasse, text) {
  const e = document.createElement(art);
  if (klasse) e.className = klasse;
  if (text) e.textContent = text;
  return e;
}

async function ladeBild(name, daten) {
  const bild = new Image();
  bild.src = daten.url;
  await bild.decode();
  // Bei animierten Texturen stehen die Bilder untereinander, gezeigt wird nur das erste
  const hoehe = daten.animiert ? Math.min(bild.width, bild.height) : bild.height;
  const c = flaeche(bild.width, hoehe);
  c.getContext("2d").drawImage(bild, 0, 0);
  BILDER[name] = c;
}

// ------------------------------------------------------------ 3D-Modelle

const ECKEN = {
  north: [[1, 1, 0], [1, 0, 0], [0, 0, 0], [0, 1, 0]],
  south: [[0, 1, 1], [0, 0, 1], [1, 0, 1], [1, 1, 1]],
  west: [[0, 1, 0], [0, 0, 0], [0, 0, 1], [0, 1, 1]],
  east: [[1, 1, 1], [1, 0, 1], [1, 0, 0], [1, 1, 0]],
  up: [[0, 1, 0], [0, 1, 1], [1, 1, 1], [1, 1, 0]],
  down: [[0, 0, 1], [0, 0, 0], [1, 0, 0], [1, 0, 1]],
};

// Ausschnitt der Textur, wenn im Modell keiner steht
const STANDARD_UV = {
  north: (a, b) => [16 - b[0], 16 - b[1], 16 - a[0], 16 - a[1]],
  south: (a, b) => [a[0], 16 - b[1], b[0], 16 - a[1]],
  west: (a, b) => [a[2], 16 - b[1], b[2], 16 - a[1]],
  east: (a, b) => [16 - b[2], 16 - b[1], 16 - a[2], 16 - a[1]],
  up: (a, b) => [a[0], a[2], b[0], b[2]],
  down: (a, b) => [a[0], 16 - b[2], b[0], 16 - a[2]],
};

function drehe([x, y, z], achse, grad) {
  const w = (grad * Math.PI) / 180, c = Math.cos(w), s = Math.sin(w);
  if (achse === "x") return [x, y * c - z * s, y * s + z * c];
  if (achse === "y") return [x * c + z * s, y, z * c - x * s];
  return [x * c - y * s, x * s + y * c, z];
}

function dreheElement(p, r) {
  if (!r) return p;
  const mitte = r.origin || [8, 8, 8];
  let q = p.map((v, i) => v - mitte[i]);
  // Entweder eine Achse mit Winkel oder (neuere Modelle) ein Winkel pro Achse
  if (r.axis) q = drehe(q, r.axis, r.angle || 0);
  else for (const achse of ["x", "y", "z"]) q = drehe(q, achse, r[achse] || 0);
  return q.map((v, i) => v + mitte[i]);
}

let grafik; // Eine Zeichenfläche für alle Modelle, Browser erlauben nur wenige

function starteGrafik() {
  const c = flaeche(1160, 1160);
  const gl = c.getContext("webgl", { premultipliedAlpha: false, preserveDrawingBuffer: true });
  if (!gl) return null;
  const programm = gl.createProgram();
  const teile = [
    [gl.VERTEX_SHADER, "attribute vec3 p;attribute vec2 u;attribute float h;varying vec2 U;varying float H;void main(){gl_Position=vec4(p,1.);U=u;H=h;}"],
    [gl.FRAGMENT_SHADER, "precision mediump float;uniform sampler2D t;varying vec2 U;varying float H;void main(){vec4 c=texture2D(t,U);if(c.a<.1)discard;gl_FragColor=vec4(c.rgb*H,1.);}"],
  ];
  for (const [art, code] of teile) {
    const s = gl.createShader(art);
    gl.shaderSource(s, code);
    gl.compileShader(s);
    gl.attachShader(programm, s);
  }
  gl.linkProgram(programm);
  gl.useProgram(programm);
  gl.bindBuffer(gl.ARRAY_BUFFER, gl.createBuffer());
  for (const [name, anzahl, start] of [["p", 3, 0], ["u", 2, 12], ["h", 1, 20]]) {
    const ort = gl.getAttribLocation(programm, name);
    gl.enableVertexAttribArray(ort);
    gl.vertexAttribPointer(ort, anzahl, gl.FLOAT, false, 24, start);
  }
  gl.enable(gl.DEPTH_TEST);
  gl.bindTexture(gl.TEXTURE_2D, gl.createTexture());
  for (const [was, wert] of [
    [gl.TEXTURE_MIN_FILTER, gl.NEAREST], [gl.TEXTURE_MAG_FILTER, gl.NEAREST],
    [gl.TEXTURE_WRAP_S, gl.CLAMP_TO_EDGE], [gl.TEXTURE_WRAP_T, gl.CLAMP_TO_EDGE],
  ]) gl.texParameteri(gl.TEXTURE_2D, was, wert);
  return { c, gl };
}

function zeichneModell(modell) {
  grafik ??= starteGrafik();
  if (!grafik) return flaeche(16, 16);
  const { c, gl } = grafik;
  const [rx, ry, rz] = modell.drehung;
  const ansicht = (p) => drehe(drehe(drehe(p.map((v) => v - 8), "z", rz), "y", ry), "x", rx);

  const flaechen = [];
  for (const e of modell.elemente) {
    for (const [seite, f] of Object.entries(e.faces || {})) {
      if (!ECKEN[seite]) continue;
      const P = ECKEN[seite].map((k) => ansicht(dreheElement(k.map((b, i) => (b ? e.to[i] : e.from[i])), e.rotation)));
      const [u1, v1, u2, v2] = f.uv || STANDARD_UV[seite](e.from, e.to);
      const U = [[u1, v1], [u1, v2], [u2, v2], [u2, v1]];
      for (let i = 0; i < (f.rotation || 0) / 90; i++) U.unshift(U.pop());
      const a = P[1].map((v, i) => v - P[0][i]), b = P[3].map((v, i) => v - P[0][i]);
      const n = [a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]];
      const l = Math.hypot(...n) || 1;
      const licht = Math.min(1, 0.52 + 0.38 * Math.max(0, n[1] / l) + 0.4 * Math.max(0, n[2] / l) + 0.1 * Math.max(0, -n[0] / l));
      let textur = f.texture;
      for (let i = 0; textur && i < 10 && (textur[0] === "#" || modell.texturen[textur]); i++) textur = modell.texturen[textur.replace("#", "")];
      if (BILDER[textur]) flaechen.push({ P, U, licht, textur });
    }
  }
  if (!flaechen.length) return flaeche(16, 16);

  // So groß wie möglich, egal wie groß das Modell ist
  const punkte = flaechen.flatMap((f) => f.P);
  const [x1, x2, y1, y2] = [0, 1].flatMap((i) => [Math.min(...punkte.map((p) => p[i])), Math.max(...punkte.map((p) => p[i]))]);
  const tiefe = Math.max(...punkte.map((p) => Math.abs(p[2]))) * 1.01 || 1;
  const skala = (Math.max(x2 - x1, y2 - y1) / 2) * 1.02 || 1;
  const mx = (x1 + x2) / 2, my = (y1 + y2) / 2;

  gl.viewport(0, 0, c.width, c.height);
  gl.clearColor(0, 0, 0, 0);
  gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT);
  for (const textur of new Set(flaechen.map((f) => f.textur))) {
    const werte = [];
    for (const f of flaechen) {
      if (f.textur !== textur) continue;
      for (const i of [0, 1, 2, 0, 2, 3]) {
        const p = f.P[i];
        werte.push((p[0] - mx) / skala, (p[1] - my) / skala, -p[2] / tiefe, f.U[i][0] / 16, f.U[i][1] / 16, f.licht);
      }
    }
    gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, BILDER[textur]);
    gl.bufferData(gl.ARRAY_BUFFER, new Float32Array(werte), gl.STATIC_DRAW);
    gl.drawArrays(gl.TRIANGLES, 0, werte.length / 6);
  }
  const bild = flaeche(580, 580), x = bild.getContext("2d");
  x.imageSmoothingQuality = "high";
  x.drawImage(c, 0, 0, 580, 580);
  return bild;
}

// ------------------------------------------------------- Getragene Armor

function zeichneFigur(ebenen) {
  const texturen = [ebenen.humanoid_leggings, ebenen.humanoid].filter(Boolean).map((n) => BILDER[n]);
  const f = Math.max(...texturen.map((t) => t.width / 64), 1);
  const c = flaeche(16 * f, 32 * f), x = c.getContext("2d");
  x.imageSmoothingEnabled = false;
  const teil = (t, u, v, b, h, zx, zy, gespiegelt) => {
    const k = t.width / 64;
    x.save();
    if (gespiegelt) { x.translate((zx + b) * f, 0); x.scale(-1, 1); } else x.translate(zx * f, 0);
    x.drawImage(t, u * k, v * k, b * k, h * k, 0, zy * f, b * f, h * f);
    x.restore();
  };
  // Neutrale Figur darunter, damit man auch einzelne Teile erkennt
  x.fillStyle = "#aab2ba";
  for (const [a, b, d, e] of [[4, 0, 8, 8], [4, 8, 8, 12], [4, 20, 8, 12]]) x.fillRect(a * f, b * f, d * f, e * f);
  x.fillStyle = "#98a1aa";
  x.fillRect(0, 8 * f, 4 * f, 12 * f);
  x.fillRect(12 * f, 8 * f, 4 * f, 12 * f);
  for (const t of texturen) {
    teil(t, 4, 20, 4, 12, 4, 20);
    teil(t, 4, 20, 4, 12, 8, 20, true);
    teil(t, 20, 20, 8, 12, 4, 8);
    teil(t, 44, 20, 4, 12, 0, 8);
    teil(t, 44, 20, 4, 12, 12, 8, true);
    teil(t, 8, 8, 8, 8, 4, 0);
  }
  return c;
}

function zeichneElytra(name) {
  const t = BILDER[name], k = t.width / 64;
  const c = flaeche(20 * k, 20 * k), x = c.getContext("2d");
  x.drawImage(t, 36 * k, 2 * k, 10 * k, 20 * k, 0, 0, 10 * k, 20 * k);
  x.translate(20 * k, 0);
  x.scale(-1, 1);
  x.drawImage(t, 36 * k, 2 * k, 10 * k, 20 * k, 0, 0, 10 * k, 20 * k);
  return c;
}

// ----------------------------------------------- Langer Schatten wie im Logo

function schatten(ziel, bild, px, py, b, h, laenge) {
  const form = flaeche(b, h), f = form.getContext("2d");
  f.imageSmoothingEnabled = false;
  f.drawImage(bild, 0, 0, b, h);
  f.globalCompositeOperation = "source-in";
  f.fillRect(0, 0, b, h);
  const alles = flaeche(ziel.canvas.width, ziel.canvas.height), a = alles.getContext("2d");
  for (let i = 1; i < laenge; i++) a.drawImage(form, px + i, py + i);
  ziel.globalAlpha = 0.2588;
  ziel.drawImage(alles, 0, 0);
  ziel.globalAlpha = 1;
}

function imKreis(bild) {
  const c = flaeche(GROESSE, GROESSE), x = c.getContext("2d");
  c.className = "rund";
  const gross = Math.max(bild.width, bild.height) > 64;
  const f = (gross ? 290 : 256) / Math.max(bild.width, bild.height);
  const b = Math.round(bild.width * f), h = Math.round(bild.height * f);
  const px = (GROESSE - b) >> 1, py = (GROESSE - h) >> 1;
  schatten(x, bild, px, py, b, h, 300);
  x.imageSmoothingEnabled = gross;
  x.imageSmoothingQuality = "high";
  x.drawImage(bild, px, py, b, h);
  return c;
}

/** Ohne Kreis. breite ist die angezeigte Breite in Pixeln, der Schatten kommt dazu */
function frei(bild, breite, hoehe, laenge) {
  const c = flaeche((breite + laenge) * 2, (hoehe + laenge) * 2), x = c.getContext("2d");
  schatten(x, bild, 0, 0, breite * 2, hoehe * 2, laenge * 2);
  x.imageSmoothingEnabled = bild.width > breite * 2;
  x.imageSmoothingQuality = "high";
  x.drawImage(bild, 0, 0, breite * 2, hoehe * 2);
  c.style.width = `${breite + laenge}px`;
  return c;
}

// -------------------------------------------------------------- Kopieren

async function kopiere(text) {
  try {
    await navigator.clipboard.writeText(text);
    return true;
  } catch {
    // Ältere Browser und lokal geöffnete Dateien
    const feld = element("textarea");
    feld.value = text;
    feld.style.cssText = "position:fixed;opacity:0";
    document.body.append(feld);
    feld.select();
    let ok = false;
    try { ok = document.execCommand("copy"); } catch { /* bleibt false */ }
    feld.remove();
    return ok;
  }
}

function ding(name, bild, zusatz) {
  const knopf = element("button", "ding"), schild = element("span", "schild");
  knopf.type = "button";
  knopf.setAttribute("aria-label", `${name} kopieren${zusatz ? `, ${zusatz}` : ""}`);
  bild.setAttribute("aria-hidden", "true");
  const beschrifte = () => {
    schild.replaceChildren();
    // Lange Namen sollen an : _ und / umbrechen, nicht mitten im Wort
    for (const teil of name.split(/(?<=[:_/])/)) schild.append(teil, element("wbr"));
  };
  beschrifte();
  knopf.append(bild, schild);
  if (zusatz) knopf.append(element("span", "neben", zusatz));
  let uhr;
  knopf.onclick = async () => {
    const ok = await kopiere(name);
    knopf.focus({ preventScroll: true });
    if (!ok) { prompt("Name kopieren:", name); return; }
    clearTimeout(uhr);
    schild.style.minWidth = `${schild.offsetWidth}px`;
    schild.textContent = "Kopiert";
    knopf.classList.add("kopiert");
    document.querySelector("#meldung").textContent = `${name} kopiert`;
    uhr = setTimeout(() => {
      beschrifte();
      schild.style.minWidth = "";
      knopf.classList.remove("kopiert");
    }, 1400);
  };
  return knopf;
}

// ---------------------------------------------------------------- Seite

function bereich(titel, text, inhalt) {
  const b = element("section", "bereich");
  b.append(element("h2", "", titel), element("p", "", text), inhalt);
  return b;
}

const zeigeItem = (i) => ding(i.name, imKreis(i.modell ? zeichneModell(i.modell) : BILDER[i.bild]));

function zeigeSet(s) {
  const zeile = element("div", "set"), figuren = element("div", "figuren");
  if (s.ebenen.humanoid || s.ebenen.humanoid_leggings) figuren.append(ding(s.name, frei(zeichneFigur(s.ebenen), 144, 288, 55), "getragen"));
  if (s.ebenen.wings) figuren.append(ding(s.name, frei(zeichneElytra(s.ebenen.wings), 180, 180, 45), "Elytra getragen"));
  zeile.append(figuren);
  if (s.icons.length) {
    const icons = element("div", "items");
    icons.append(...s.icons.map(zeigeItem));
    zeile.append(icons);
  }
  return zeile;
}

function zeigePainting(p) {
  // 56 Pixel pro Block, sehr große Bilder kleiner
  const block = Math.min(56, 320 / Math.max(p.breite, p.hoehe));
  const b = Math.round(p.breite * block), h = Math.round(p.hoehe * block);
  return ding(p.name, frei(BILDER[p.bild], b, h, Math.round(Math.min(48, Math.min(b, h) * 0.6))), `${p.breite} × ${p.hoehe} Blöcke`);
}

(async () => {
  const inhalt = document.querySelector("#inhalt");
  await Promise.all(Object.entries(SEITE.bilder).map(([name, daten]) => ladeBild(name, daten)));
  for (const raum of SEITE.namespaces) {
    // Die Überschrift hilft nur, wenn mehrere Namespaces auf der Seite sind
    if (SEITE.namespaces.length > 1) inhalt.append(element("h2", "raum", raum.name));
    for (const [titel, text, liste, zeige, klasse] of [
      ["Items", "In ModelApplier: Apply Item Model", raum.items, zeigeItem, "items"],
      ["Armor", "Getragenes Aussehen: Apply Equipment Model. Icons fürs Inventar: Apply Item Model.", raum.armor, zeigeSet, ""],
      ["Paintings", "Im Stonecutter auswählen oder in ModelApplier: Apply Painting", raum.paintings, zeigePainting, "bilder"],
    ]) {
      if (!liste.length) continue;
      const kiste = element("div", klasse);
      inhalt.append(bereich(titel, text, kiste));
      for (const eintrag of liste) kiste.append(zeige(eintrag));
    }
  }
})();
