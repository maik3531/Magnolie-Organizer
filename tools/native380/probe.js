// Runs inside the original application closure. Leave both dates empty.
const results = [];
const sample = {};
DATEN.muelltermine = [sample];
for (const [locale, pair] of Object.entries(pairs)) {
  for (const mode of ["date", "text"]) {
    const row = {locale, mode, pass: false};
    results.push(row);
    const check = (ok, message) => {if (!ok) throw Error(message)};
    let details;
    try {
      check(MagnolieI18n.setLocale(locale) === locale.toLowerCase().replace("_", "-"), "locale");
      check(document.documentElement.dir === (locale === "ar" ? "rtl" : "ltr"), "direction");
      DATEN.einstellungen.allgemein.kalenderAuswahl = mode === "date";
      details = muellAusnahmenBedienung(sample, () => {throw Error("unexpected write")});
      document.body.append(details);
      details.open = true;
      const rows = [...details.querySelectorAll(".formzeile")];
      const fields = rows.map(r => r.querySelector("input"));
      const labels = rows.map(r => r.querySelector("label"));
      check(rows.length === 3 && new Set(fields.map(f => f.id)).size === 3, "rows");
      const [original, toggle, replacement] = fields;
      row.labels = labels.map(l => l.textContent);
      row.targets = labels.map(l => l.htmlFor);
      row.types = fields.map(f => f.type);
      check(original.type === mode && replacement.type === mode && toggle.type === "checkbox", "types");
      const expected = [pair[0], _("Create a replacement appointment"), pair[1]];
      labels.forEach((label, i) => {
        const field = fields[i];
        check(label.textContent === expected[i] && label.getClientRects().length, "label " + i);
        check(field.id && label.htmlFor === field.id && label.control === field &&
              document.getElementById(field.id) === field && field.labels.length === 1 &&
              field.labels[0] === label, "target " + i);
      });
      check(!original.disabled && replacement.disabled && !toggle.checked, "initial");
      labels[0].click();
      check(document.activeElement === original, "original focus");
      labels[2].click();
      check(document.activeElement !== replacement, "disabled focus");
      labels[1].click();
      check(toggle.checked && !replacement.disabled, "enable");
      original.focus();
      labels[2].click();
      check(document.activeElement === replacement, "replacement focus");
      labels[1].click();
      check(!toggle.checked && replacement.disabled && !original.disabled, "disable");
      row.pass = true;
    } catch (error) {
      row.reason = String(error);
    } finally {
      if (details) details.remove();
    }
  }
}
window.report380 = {ua: navigator.userAgent, results};
const bad = results.filter(r => !r.pass);
document.title = bad.length || errors380.length || results.length !== 40
  ? "FAIL " + JSON.stringify(bad[0] || errors380) : "PASS 40";
