// Hell oder dunkel: erst einmal wie das Gerät, der Schalter merkt sich eine andere Wahl
(() => {
  const wurzel = document.documentElement;
  const geraet = matchMedia("(prefers-color-scheme: dark)");
  const lies = () => { try { return localStorage.getItem("thema"); } catch { return null; } };
  const gewaehlt = lies();
  if (gewaehlt === "hell" || gewaehlt === "dunkel") wurzel.dataset.thema = gewaehlt;
  const dunkel = () => (wurzel.dataset.thema ? wurzel.dataset.thema === "dunkel" : geraet.matches);
  addEventListener("DOMContentLoaded", () => {
    const schalter = document.querySelector(".schalter");
    if (!schalter) return;
    const zeige = () => {
      schalter.textContent = dunkel() ? "Hell" : "Dunkel";
      schalter.setAttribute("aria-label", dunkel() ? "Helles Design einschalten" : "Dunkles Design einschalten");
    };
    schalter.hidden = false;
    schalter.onclick = () => {
      wurzel.dataset.thema = dunkel() ? "hell" : "dunkel";
      try { localStorage.setItem("thema", wurzel.dataset.thema); } catch { /* dann gilt es nur für diese Seite */ }
      zeige();
    };
    geraet.addEventListener("change", zeige);
    zeige();
  });
})();
