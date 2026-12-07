"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");

const CSS_PATH = path.resolve(__dirname, "..", "pages", "兑换管理", "app.css");
const EXPECTED_TOKENS = {
  "--r-micro": "6px",
  "--r-control": "8px",
  "--r-subcard": "12px",
  "--r-panel": "16px",
  "--r-stage": "20px",
  "--r-pill": "999px",
  "--radius": "var(--r-panel)",
};
const ALLOWED_RADIUS_ATOMS = new Set([
  "var(--r-micro)",
  "var(--r-control)",
  "var(--r-subcard)",
  "var(--r-panel)",
  "var(--r-stage)",
  "var(--r-pill)",
  "50%",
  "0",
  "inherit",
]);

function stripComments(css) {
  return css.replace(/\/\*[\s\S]*?\*\//g, "");
}

function parseTopAndNestedRules(css) {
  const rules = [];
  let i = 0;
  const n = css.length;

  function readBlock(prefix) {
    while (i < n) {
      while (i < n && /\s/.test(css[i])) i += 1;
      if (i >= n || css[i] === "}") {
        i += 1;
        return;
      }
      const start = i;
      while (i < n && css[i] !== "{" && css[i] !== "}") i += 1;
      if (i >= n || css[i] === "}") {
        i += 1;
        return;
      }
      const header = css.slice(start, i).trim().replace(/\s+/g, " ");
      i += 1; // consume '{'
      if (header.startsWith("@media") || header.startsWith("@supports")) {
        readBlock(header);
      } else if (header.startsWith("@keyframes")) {
        let depth = 1;
        while (i < n && depth > 0) {
          if (css[i] === "{") depth += 1;
          else if (css[i] === "}") depth -= 1;
          i += 1;
        }
      } else {
        const bodyStart = i;
        while (i < n && css[i] !== "}") i += 1;
        const body = css.slice(bodyStart, i);
        i += 1; // consume '}'
        const declarations = [];
        for (const rawDecl of body.split(";")) {
          const trimmed = rawDecl.trim();
          if (!trimmed) continue;
          const colon = trimmed.indexOf(":");
          if (colon === -1) continue;
          declarations.push({
            prop: trimmed.slice(0, colon).trim().toLowerCase(),
            value: trimmed.slice(colon + 1).trim().replace(/\s+/g, " "),
          });
        }
        rules.push({ media: prefix, selector: header, declarations });
      }
    }
  }

  readBlock("");
  return rules;
}

function getRuleRadius(rules, exactSelector) {
  const matched = rules.filter(
    (r) => !r.media && r.selector.split(",").map((s) => s.trim()).includes(exactSelector)
  );
  for (const rule of matched) {
    const decl = rule.declarations.find((d) => d.prop === "border-radius");
    if (decl) return decl.value;
  }
  return null;
}

function run() {
  const raw = fs.readFileSync(CSS_PATH, "utf8");
  const clean = stripComments(raw);

  // 1. Balanced braces
  let balance = 0;
  for (const ch of clean) {
    if (ch === "{") balance += 1;
    else if (ch === "}") balance -= 1;
    assert.ok(balance >= 0, "Unexpected closing brace in app.css");
  }
  assert.equal(balance, 0, "Unbalanced braces in app.css");

  const rules = parseTopAndNestedRules(clean);
  assert.ok(rules.length > 100, "Expected parsed CSS rules from point system app.css");

  // 2. Canonical :root token scale
  const rootRules = rules.filter((r) => !r.media && r.selector === ":root");
  assert.ok(rootRules.length >= 1, "Missing :root block");
  const rootMap = new Map();
  for (const r of rootRules) {
    for (const d of r.declarations) rootMap.set(d.prop, d.value);
  }
  for (const [token, expected] of Object.entries(EXPECTED_TOKENS)) {
    assert.equal(rootMap.get(token), expected, `Token ${token} must equal ${expected}`);
  }

  // 3. Every border-radius declaration strictly uses semantic tokens / 50% / 0 / inherit
  let radiusCount = 0;
  for (const rule of rules) {
    for (const decl of rule.declarations) {
      if (decl.prop === "border-radius" || /^border-(top|bottom)-(left|right)-radius$/.test(decl.prop)) {
        radiusCount += 1;
        const atoms = decl.value.replace(/\s*\/\s*/g, " ").split(/\s+/).filter(Boolean);
        for (const atom of atoms) {
          assert.ok(
            ALLOWED_RADIUS_ATOMS.has(atom),
            `Disallowed border-radius atom "${atom}" in "${rule.selector}" (${decl.prop}: ${decl.value})`
          );
        }
      }
    }
  }
  assert.ok(radiusCount >= 55, `Expected >= 55 border-radius declarations, got ${radiusCount}`);

  // 4. Zero clipped accent borders or inset bar shadows on rounded boxes
  for (const rule of rules) {
    const hasRadius = rule.declarations.some(
      (d) => d.prop === "border-radius" && d.value !== "0"
    );
    if (!hasRadius) continue;

    for (const decl of rule.declarations) {
      if (/^border-(left|right|top|bottom)$/.test(decl.prop)) {
        const pxMatch = decl.value.match(/\b(\d+(?:\.\d+)?)px\b/);
        if (pxMatch) {
          assert.ok(
            Number(pxMatch[1]) < 2,
            `Rounded rule "${rule.selector}" must not use thick ${decl.prop}: ${decl.value}`
          );
        }
      }
    }
  }
  for (const rule of rules) {
    for (const decl of rule.declarations) {
      if (decl.prop === "box-shadow") {
        assert.ok(
          !/inset\s+[2-9]\d*px\s+0\b/.test(decl.value),
          `Rule "${rule.selector}" must not use clipped inset bar shadow: ${decl.value}`
        );
      }
      if (decl.prop === "border-left-color" || decl.prop === "border-top") {
        const pxMatch = decl.value.match(/\b(\d+(?:\.\d+)?)px\b/);
        if (decl.prop === "border-left-color" || (pxMatch && Number(pxMatch[1]) >= 2)) {
          assert.fail(`Clipped accent border found in "${rule.selector}" (${decl.prop}: ${decl.value})`);
        }
      }
    }
  }

  // 5. Floating ::before capsule accent bars present
  for (const sel of [
    ".template-preview::before",
    ".toast::before",
    ".item-row.active::before",
    ".overview-metric.debt-metric::before",
  ]) {
    assert.equal(
      getRuleRadius(rules, sel),
      "var(--r-pill)",
      `Expected ${sel} to declare border-radius: var(--r-pill)`
    );
  }

  // 6. Concentric nesting & semantic hierarchy spot checks
  assert.equal(getRuleRadius(rules, ".confirm-dialog"), "var(--r-stage)");
  assert.equal(getRuleRadius(rules, ".metric-band"), "var(--r-panel)");
  assert.equal(getRuleRadius(rules, ".scope-panel"), "var(--r-panel)");
  assert.equal(getRuleRadius(rules, ".inventory-layout"), "var(--r-panel)");
  assert.equal(getRuleRadius(rules, ".settings-layout"), "var(--r-panel)");
  assert.equal(getRuleRadius(rules, ".scope-mode"), "var(--r-subcard)");
  assert.equal(getRuleRadius(rules, ".scope-mode button"), "var(--r-control)");
  assert.equal(getRuleRadius(rules, ".view-tabs"), "var(--r-subcard)");
  assert.equal(getRuleRadius(rules, ".view-tab"), "var(--r-control)");
  assert.equal(getRuleRadius(rules, ".view-tab span"), "var(--r-micro)");
  assert.equal(getRuleRadius(rules, ".group-filter-popover"), "var(--r-subcard)");
  assert.equal(getRuleRadius(rules, ".group-option"), "var(--r-control)");
  assert.equal(getRuleRadius(rules, ".template-preview"), "var(--r-subcard)");
  assert.equal(getRuleRadius(rules, ".toast"), "var(--r-subcard)");
  assert.equal(getRuleRadius(rules, ".setting-switch input"), "var(--r-pill)");

  console.log(`PASS point_system radius audit (${radiusCount} border-radius declarations, 0 bare px)`);
}

run();
