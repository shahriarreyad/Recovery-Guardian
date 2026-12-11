// Builds Recovery_Guardian_Presentation.pptx (6 slides).
// AI images: drop hero.png, problem.png, future.png into ai_images/ and rebuild.
// Missing AI images fall back to app screenshots.
const fs = require("fs");
const path = require("path");
const pptxgen = require("pptxgenjs");

const DIR = __dirname;
const A = (f) => path.join(DIR, "assets", f);
const AI = (f) => { const p = path.join(DIR, "ai_images", f); return fs.existsSync(p) ? p : null; };

const THEME = {
  name: "Recovery Guardian",
  headFontFace: "Arial",
  bodyFontFace: "Calibri",
  colors: {
    dk1: "0B1220", lt1: "FFFFFF", dk2: "111A2E", lt2: "C7D2E6",
    accent1: "3B82F6", accent2: "22C3A6", accent3: "F5A524", accent4: "EF4444",
    accent5: "8B5CF6", accent6: "64748B", hlink: "60A5FA", folHlink: "A78BFA",
  },
};
const K = {
  bg: "0B1220", card: "141E33", cardHi: "1B2742", line: "2A3A5C",
  white: "FFFFFF", muted: "9AA8C2", blue: "3B82F6", teal: "22C3A6",
  amber: "F5A524", red: "EF4444", soft: "C7D2E6", violet: "8B5CF6",
};
const W = 13.333, H = 7.5, M = 0.6;

const pres = new pptxgen();
pres.layout = "LAYOUT_WIDE";
pres.title = "Oracle AI Recovery Guardian";
pres.author = "Rahat Shahriar Reyad, Anirban Roy Chowdhury Protik";
pres.theme = { headFontFace: THEME.headFontFace, bodyFontFace: THEME.bodyFontFace };

pres.defineSlideMaster({
  title: "CONTENT",
  background: { color: K.bg },
  objects: [
    { placeholder: { options: { name: "title", type: "title", x: M, y: 0.4, w: W - 2 * M, h: 0.8,
      fontSize: 34, bold: true, color: K.white, valign: "middle", align: "left", margin: 0 }, text: "" } },
    { text: { text: "Oracle AI Recovery Guardian", options: { x: M, y: H - 0.45, w: 5, h: 0.3,
      fontSize: 10, color: K.muted, margin: 0 } } },
  ],
  slideNumber: { x: W - M - 0.5, y: H - 0.45, w: 0.5, h: 0.3, fontSize: 10, color: K.muted, align: "right" },
});
pres.defineSlideMaster({ title: "DARK_PLAIN", background: { color: K.bg } });

// ---------- helpers ----------
const card = (s, x, y, w, h, fill = K.card, name) =>
  s.addShape(pres.shapes.ROUNDED_RECTANGLE, { x, y, w, h, rectRadius: 0.12, objectName: name,
    fill: { color: fill }, line: { color: K.line, width: 0.75 } });

const txt = (s, text, o) => s.addText(text, { isTextBox: true, margin: 0, fontSize: 15, color: K.white, ...o });

const framedImage = (s, file, x, y, w, h, name) => {
  s.addShape(pres.shapes.ROUNDED_RECTANGLE, { x: x - 0.06, y: y - 0.06, w: w + 0.12, h: h + 0.12,
    rectRadius: 0.1, fill: { color: K.cardHi }, line: { color: K.line, width: 1 },
    shadow: { type: "outer", color: "000000", opacity: 0.45, blur: 12, offset: 4, angle: 90 } });
  s.addImage({ path: file, x, y, w, h, objectName: name, altText: name });
};

// fit image of aspect ratio r inside box, centered
const fit = (r, x, y, w, h) => (w / h > r ? { w: h * r, h, x: x + (w - h * r) / 2, y } : { w, h: w / r, x, y: y + (h - w / r) / 2 });

const dot = (s, x, y, d, color, label) => {
  s.addShape(pres.shapes.OVAL, { x, y, w: d, h: d, fill: { color }, line: { color } });
  txt(s, label, { x, y, w: d, h: d, align: "center", valign: "middle", bold: true, fontSize: d > 0.5 ? 16 : 12 });
};

const arrow = (s, x1, y1, x2, y2, color = K.muted) =>
  // negative width/height corrupts the file: normalise and flip instead
  s.addShape(pres.shapes.LINE, { x: Math.min(x1, x2), y: Math.min(y1, y2),
    w: Math.abs(x2 - x1), h: Math.abs(y2 - y1), flipH: x2 < x1, flipV: y2 < y1,
    line: { color, width: 1.75, endArrowType: "triangle" } });

// ---------- Slide 1: Title ----------
{
  const s = pres.addSlide({ masterName: "DARK_PLAIN" });
  txt(s, "DBMS PROJECT · SECTION RE_A", { x: M, y: 1.3, w: 6.2, h: 0.35, fontSize: 13, bold: true, color: K.teal, charSpacing: 3 });
  txt(s, "Oracle AI\nRecovery Guardian", { x: M, y: 1.75, w: 6.4, h: 1.9, fontSize: 46, bold: true, fontFace: "Arial", valign: "top" });
  txt(s, "Backup it. Detect it. Preview it. Restore it safely.", { x: M, y: 3.7, w: 6.2, h: 0.5, fontSize: 18, italic: true, color: K.soft });

  const people = [["Rahat Shahriar Reyad", "232-15-691"], ["Anirban Roy Chowdhury Protik", "232-15-816"]];
  people.forEach(([n, id], i) => {
    const y = 4.6 + i * 0.55;
    dot(s, M, y, 0.4, i ? K.teal : K.blue, n[0]);
    txt(s, [{ text: n, options: { bold: true } }, { text: "   " + id, options: { color: K.muted } }],
      { x: M + 0.55, y, w: 5.8, h: 0.4, valign: "middle", fontSize: 15 });
  });
  txt(s, "Supervisor: Md. Hasanuzzaman Dipu, Assistant Professor\nDept. of CSE, Daffodil International University",
    { x: M, y: 5.9, w: 6.2, h: 0.7, fontSize: 13, color: K.muted });

  const hero = AI("hero.png");
  if (hero) { framedImage(s, hero, 7.2, 0.6, 5.5, 6.3, "Hero illustration"); }
  else { const b = fit(1490 / 935, 7.1, 0.9, 5.7, 5.7); framedImage(s, A("dashboard.png"), b.x, b.y, b.w, b.h, "Dashboard screenshot"); }
  s.addNotes("Introduce the team and the one-line idea: a safe, verified way to back up and recover an Oracle database.");
}

// ---------- Slide 2: Problem & Solution ----------
{
  const s = pres.addSlide({ masterName: "CONTENT" });
  s.addText("Problem & Solution", { placeholder: "title" });

  // Problem card (left)
  card(s, M, 1.5, 5.6, 5.35, K.card, "Problem card");
  txt(s, "THE PROBLEM", { x: M + 0.35, y: 1.75, w: 4.9, h: 0.35, fontSize: 13, bold: true, color: K.red, charSpacing: 2 });
  const prob = AI("problem.png");
  if (prob) { s.addImage({ path: prob, x: M + 0.35, y: 2.2, w: 4.9, h: 2.55, objectName: "Problem illustration",
    sizing: { type: "cover", w: 4.9, h: 2.55 } }); }
  else {
    txt(s, "seconds", { x: M + 0.35, y: 2.2, w: 4.9, h: 1.3, fontSize: 66, bold: true, color: K.red });
    txt(s, "is all it takes for one bad DELETE to wipe thousands of rows", { x: M + 0.35, y: 3.5, w: 4.9, h: 0.9, fontSize: 16, color: K.soft });
  }
  txt(s, [
    { text: "Damage is noticed too late", options: { bullet: true, breakLine: true } },
    { text: "Blind restores overwrite good data", options: { bullet: true } },
  ], { x: M + 0.35, y: 4.75, w: 4.9, h: 1.5, fontSize: 16, paraSpaceAfter: 8, valign: "top" });

  // Solution (right)
  const sx = 6.7, sw = W - M - sx;
  txt(s, "OUR SOLUTION", { x: sx, y: 1.75, w: sw, h: 0.35, fontSize: 13, bold: true, color: K.teal, charSpacing: 2 });
  const steps = [
    ["Backup", "Read-consistent snapshots, SHA-256 hashed", K.blue],
    ["Detect", "Triggers log changes, rules flag anomalies", K.amber],
    ["Preview", "Row-level diff before any restore", K.teal],
    ["Restore", "One transaction + safety backup first", K.violet],
  ];
  steps.forEach(([t, d, c], i) => {
    const y = 2.25 + i * 1.15;
    card(s, sx, y, sw, 0.95, K.card, "Step " + t);
    dot(s, sx + 0.25, y + 0.2, 0.55, c, String(i + 1));
    txt(s, t, { x: sx + 1.0, y: y + 0.12, w: sw - 1.2, h: 0.38, bold: true, fontSize: 18 });
    txt(s, d, { x: sx + 1.0, y: y + 0.5, w: sw - 1.2, h: 0.35, fontSize: 14, color: K.muted });
    if (i < steps.length - 1) arrow(s, sx + 0.525, y + 0.78, sx + 0.525, y + 1.33, K.line);
  });
  s.addNotes("Problem: mass deletes happen fast and are noticed late. Solution: four stages, Backup, Detect, Preview, Restore.");
}

// ---------- Slide 3: Key Features & Security ----------
{
  const s = pres.addSlide({ masterName: "CONTENT" });
  s.addText("Key Features & Security", { placeholder: "title" });

  const b = fit(1490 / 1000, M, 1.55, 6.5, 4.85);
  framedImage(s, A("backups.png"), b.x, 1.6, b.w, b.h, "Backup management screenshot");
  txt(s, "Backup Management: verified snapshots, schedule and history", { x: b.x, y: 1.6 + b.h + 0.15, w: b.w, h: 0.3, fontSize: 11, italic: true, color: K.muted });

  const cx = 7.55, cw = W - M - cx;
  const block = (y, head, color, rows) => {
    txt(s, head, { x: cx, y, w: cw, h: 0.35, fontSize: 13, bold: true, color, charSpacing: 2 });
    rows.forEach((r, i) => {
      const ry = y + 0.45 + i * 0.47;
      s.addShape(pres.shapes.OVAL, { x: cx, y: ry + 0.1, w: 0.16, h: 0.16, fill: { color }, line: { color } });
      txt(s, r, { x: cx + 0.32, y: ry, w: cw - 0.32, h: 0.36, fontSize: 15, valign: "middle" });
    });
  };
  block(1.6, "FEATURES", K.blue, [
    "Verified, scheduled backups",
    "Mass-delete & failed-login detection",
    "Row-level preview before restore",
    "Recovery timeline",
    "AI assistant with offline fallback",
  ]);
  block(4.45, "SECURITY", K.teal, [
    "Bind variables + table whitelist",
    "scrypt hashes, CSRF, roles, lockout",
    "Append-only audit log",
    "AI has no database access",
  ]);
  s.addNotes("Walk through the dashboard screenshot, then the features and the security measures on the right.");
}

// ---------- Slide 4: Architecture & Workflow ----------
{
  const s = pres.addSlide({ masterName: "CONTENT" });
  s.addText("Architecture & Workflow", { placeholder: "title" });

  // Architecture (left top)
  txt(s, "ARCHITECTURE", { x: M, y: 1.45, w: 6.8, h: 0.35, fontSize: 13, bold: true, color: K.blue, charSpacing: 2 });
  const boxes = [["Browser", "11 pages"], ["Flask API", "Python REST"], ["Oracle 26ai", "7 tables"]];
  const bw = 1.85, gap = 0.6;
  boxes.forEach(([t, d], i) => {
    const x = M + i * (bw + gap);
    card(s, x, 1.95, bw, 0.95, K.cardHi, t);
    txt(s, t, { x, y: 2.03, w: bw, h: 0.4, align: "center", bold: true, fontSize: 16 });
    txt(s, d, { x, y: 2.43, w: bw, h: 0.35, align: "center", fontSize: 12, color: K.muted });
    if (i < 2) arrow(s, x + bw + 0.06, 2.42, x + bw + gap - 0.06, 2.42, K.blue);
  });
  const fx = M + bw + gap; // Flask box x
  [["Backup store", "JSONL.gz + SHA-256", fx - 1.25], ["Gemini AI", "metadata only", fx + 1.25]].forEach(([t, d, x]) => {
    card(s, x, 3.35, bw, 0.85, K.card, t);
    txt(s, t, { x, y: 3.4, w: bw, h: 0.38, align: "center", bold: true, fontSize: 14 });
    txt(s, d, { x, y: 3.77, w: bw, h: 0.33, align: "center", fontSize: 11, color: K.muted });
  });
  arrow(s, fx + bw / 2 - 0.25, 2.95, fx - 1.25 + bw / 2, 3.3, K.line);
  arrow(s, fx + bw / 2 + 0.25, 2.95, fx + 1.25 + bw / 2, 3.3, K.line);

  // Workflow (left bottom): 2 rows x 3
  txt(s, "RECOVERY WORKFLOW", { x: M, y: 4.5, w: 6.8, h: 0.35, fontSize: 13, bold: true, color: K.teal, charSpacing: 2 });
  const wf = [["Snapshot", "compressed + hashed"], ["Monitor", "triggers log changes"], ["Alert", "mass delete → email"],
              ["Preview", "row-level diff"], ["Restore", "one transaction"], ["Verify", "checksum + FK check"]];
  const ww = 2.15, wg = 0.18;
  wf.forEach(([t, d], i) => {
    const x = M + (i % 3) * (ww + wg), y = 4.95 + Math.floor(i / 3) * 0.95;
    card(s, x, y, ww, 0.8, K.card, "Step " + t);
    dot(s, x + 0.15, y + 0.2, 0.4, i === 5 ? K.teal : K.blue, String(i + 1));
    txt(s, t, { x: x + 0.65, y: y + 0.1, w: ww - 0.75, h: 0.32, bold: true, fontSize: 15 });
    txt(s, d, { x: x + 0.65, y: y + 0.42, w: ww - 0.75, h: 0.3, fontSize: 11, color: K.muted });
  });

  // Screenshots (right)
  const rw = 4.3, rx = W - M - rw;
  const ph = rw / (1455 / 835);
  framedImage(s, A("preview.png"), rx, 1.55, rw, ph, "Recovery preview screenshot");
  txt(s, "Recovery Preview: what will change", { x: rx, y: 1.55 + ph + 0.12, w: rw, h: 0.3, fontSize: 11, italic: true, color: K.muted });
  const ay = 1.55 + ph + 0.6, ah = rw / (1455 / 645);
  framedImage(s, A("anomalies.png"), rx, ay, rw, ah, "Anomaly detection screenshot");
  txt(s, "Anomaly rules: mass delete, failed logins, stale backups", { x: rx, y: ay + ah + 0.12, w: rw, h: 0.3, fontSize: 11, italic: true, color: K.muted });
  s.addNotes("Left: three-tier architecture with the backup store and Gemini on the side. Below: the six recovery steps. Right: the real Preview and Anomaly screens.");
}

// ---------- Slide 5: Results ----------
{
  const s = pres.addSlide({ masterName: "CONTENT" });
  s.addText("Results", { placeholder: "title" });

  const hdr = (t) => ({ text: t, options: { bold: true, color: K.white, fill: { color: K.cardHi }, fontSize: 14 } });
  const cell = (t, o = {}) => ({ text: t, options: { color: K.white, fill: { color: K.card }, fontSize: 15, ...o } });
  const rows = [
    [hdr("Dataset"), hdr("Records"), hdr("Backup"), hdr("Restore"), hdr("Correct")],
    [cell("Small"), cell("640", { align: "right" }), cell("29 ms", { align: "right" }), cell("0.2 s", { align: "right" }), cell("3/3", { align: "center", color: K.teal, bold: true })],
    [cell("Medium"), cell("6,160", { align: "right" }), cell("141 ms", { align: "right" }), cell("1.1 s", { align: "right" }), cell("3/3", { align: "center", color: K.teal, bold: true })],
    [cell("Large"), cell("60,460", { align: "right" }), cell("1.9 s", { align: "right" }), cell("10.1 s", { align: "right" }), cell("3/3", { align: "center", color: K.teal, bold: true })],
  ];
  txt(s, "BACKUP & RESTORE PERFORMANCE", { x: M, y: 1.55, w: 7, h: 0.35, fontSize: 13, bold: true, color: K.blue, charSpacing: 2 });
  s.addTable(rows, { x: M, y: 2.0, w: 7.2, colW: [1.6, 1.5, 1.4, 1.4, 1.3], rowH: 0.55,
    border: { type: "solid", color: K.line, pt: 0.75 }, valign: "middle", margin: [0, 0.1, 0, 0.1] });
  txt(s, "Ryzen 5 7535HS · 8 GB RAM · Oracle 26ai Free · mean of repeated runs",
    { x: M, y: 4.35, w: 7.2, h: 0.3, fontSize: 11, italic: true, color: K.muted });

  // native chart: restore time
  s.addChart(pres.charts.BAR, [{ name: "Restore (s)", labels: ["Small", "Medium", "Large"], values: [0.22, 1.09, 10.11] }], {
    x: M, y: 4.75, w: 7.2, h: 2.1, barDir: "bar", chartColors: [K.blue], showValue: true, dataLabelPosition: "outEnd",
    dataLabelColor: K.white, dataLabelFontSize: 11, dataLabelFormatCode: "0.0\" s\"", dataLabelFontFace: "+mn-lt",
    catAxisLabelColor: K.muted, catAxisLabelFontFace: "+mn-lt", catAxisLabelFontSize: 11, valAxisHidden: true,
    valGridLine: { style: "none" }, catGridLine: { style: "none" }, showLegend: false,
    showTitle: true, title: "Restore time (seconds)", titleColor: K.muted, titleFontSize: 12, titleFontFace: "+mn-lt",
  });

  // stat callouts
  const stat = (y, big, color, label, sub) => {
    card(s, 8.4, y, W - M - 8.4, 2.45, K.card, label);
    txt(s, big, { x: 8.7, y: y + 0.25, w: 3.7, h: 1.1, fontSize: 60, bold: true, color });
    txt(s, label, { x: 8.7, y: y + 1.35, w: 3.8, h: 0.4, fontSize: 17, bold: true });
    txt(s, sub, { x: 8.7, y: y + 1.75, w: 3.8, h: 0.5, fontSize: 13, color: K.muted });
  };
  stat(1.55, "20/20", K.teal, "Tampered backups caught", "SHA-256 integrity verification");
  stat(4.3, "0.853", K.amber, "Mass-delete F1 score", "up from 0.655 after tuning thresholds");
  s.addNotes("Every restore was correct on all three dataset sizes. Integrity checks caught all 20 tampered files; tuning raised mass-delete F1 from 0.655 to 0.853.");
}

// ---------- Slide 6: Conclusion ----------
{
  const s = pres.addSlide({ masterName: "DARK_PLAIN" });
  txt(s, "Conclusion & Future Work", { x: M, y: 0.4, w: 7, h: 0.8, fontSize: 34, bold: true, valign: "middle", fontFace: "Arial" });
  const items = [
    [K.teal, "✓", "Delivered", "Safe, verified, previewable recovery"],
    [K.amber, "!", "Scope", "Application-level snapshots, not RMAN physical backup"],
    [K.blue, "→", "Next", "RMAN point-in-time recovery, ML anomaly detection, cloud backup"],
  ];
  items.forEach(([c, sym, h, d], i) => {
    const y = 1.6 + i * 1.3;
    dot(s, M, y + 0.05, 0.7, c, sym);
    txt(s, h, { x: M + 0.95, y, w: 5.9, h: 0.4, fontSize: 19, bold: true });
    txt(s, d, { x: M + 0.95, y: y + 0.42, w: 5.9, h: 0.65, fontSize: 15, color: K.muted, valign: "top" });
  });
  txt(s, "Thank you · Questions?", { x: M, y: 5.75, w: 6.8, h: 0.8, fontSize: 32, bold: true, color: K.teal });

  const fut = AI("future.png");
  if (fut) { framedImage(s, fut, 7.6, 0.6, 5.13, 6.3, "Future illustration"); }
  else {
    const b = fit(1455 / 895, 7.6, 0.9, 5.13, 5.6);
    framedImage(s, A("assistant.png"), b.x, b.y, b.w, b.h, "AI assistant screenshot");
    txt(s, "AI Recovery Assistant recommends a verified snapshot", { x: b.x, y: b.y + b.h + 0.15, w: b.w, h: 0.3, fontSize: 11, italic: true, color: K.muted });
  }
  s.addNotes("Summarise what works, be honest about scope, list the next steps, then invite questions.");
}

(async () => {
  const out = path.join(DIR, "Recovery_Guardian_Presentation.pptx");
  await pres.writeFile({ fileName: out });
  if (process.env.PPTX_SKILL) { // optional: writes the colour theme into the file
    const { applyTheme } = require(process.env.PPTX_SKILL + "/scripts/apply_theme.js");
    await applyTheme(out, THEME);
  }
  console.log("wrote", out);
})();
