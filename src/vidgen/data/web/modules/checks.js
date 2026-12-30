// vidgen/checks: how vidgen's page modules check what a page calls them with, so that a mistake stops
// with a message that names it. Part of schu-video-generator (MIT licence). Plain JavaScript: no
// three.js, no DOM.

/** `value` as text for a message: JSON, but NaN, Infinity, undefined and functions by their name (JSON makes null of them). */
export function shown(value) {
  const named = (v) => (typeof v === "function" ? `function ${v.name}`.trim() : v === undefined || typeof v === "bigint" || (typeof v === "number" && !Number.isFinite(v)) ? String(v) : null);
  return JSON.stringify(value, (_, v) => (named(v) === null ? v : `\u0001${named(v)}\u0001`)).replace(/"\\u0001(.*?)\\u0001"/g, "$1");
}

/** How many letters to add, drop or change to make b of a. */
function distance(a, b) {
  const row = Array.from({length: b.length + 1}, (_, j) => j);
  for (let i = 1; i <= a.length; i++) {
    let before = row[0]; row[0] = i;
    for (let j = 1; j <= b.length; j++) { const kept = row[j]; row[j] = Math.min(row[j] + 1, row[j - 1] + 1, before + (a[i - 1] === b[j - 1] ? 0 : 1)); before = kept; }
  }
  return row[b.length];
}

/** The options of a call: `given` over `defaults`, which holds every option there is (one without a default as
 * undefined). An unknown one stops with the nearest known one. `where` starts the message: "vidgen/sculpt: place". */
export function optionsOf(where, given, defaults) {
  if (given === null || typeof given !== "object" || Array.isArray(given)) throw new Error(`${where}: the options must be an object, such as {${Object.keys(defaults)[0]}: ...}, got ${shown(given)}`);
  const names = Object.keys(defaults), options = {...defaults};
  for (const [name, value] of Object.entries(given)) {
    if (!names.includes(name)) {
      const far = (other) => distance(name.toLowerCase(), other.toLowerCase()), nearest = names.reduce((a, b) => (far(b) < far(a) ? b : a));
      const hint = far(nearest) <= Math.max(2, name.length / 3) ? ` (did you mean "${nearest}"?)` : "";
      throw new Error(`${where}: unknown option "${name}"${hint}; known: ${names.join(", ")}`);
    }
    if (value !== undefined) options[name] = value;
  }
  return options;
}
