// vidgen's record of the fonts a `web` scene's page asks for (web/asked_fonts.py compares them with
// the fonts the page has). A function body run before the page's scripts, in the top frame only. It
// watches the `font` of 2D canvas contexts; the fonts of elements are read when Python asks, after a
// screenshot. It draws nothing and puts nothing in the page.
const SEEN_MAX = 2000;
const seen = new Set();    // values set, as written: one seen before costs one look-up
const drawn = new Set();   // the contexts' fonts since the last read(), without their size
let paused = false;

function note(context, value, get) {
  if (paused || (typeof value === 'string' && seen.has(value))) return;
  if (typeof value === 'string') {
    if (seen.size >= SEEN_MAX) seen.clear();   // a font size that changes in every frame
    seen.add(value);
  }
  const font = Reflect.apply(get, context, []);   // a value the canvas refuses leaves the font as it was
  drawn.add(font.replace(/[\d.]+(e[+-]?\d+)?px/, '*'));
}

for (const kind of [window.CanvasRenderingContext2D, window.OffscreenCanvasRenderingContext2D]) {
  const property = kind && Object.getOwnPropertyDescriptor(kind.prototype, 'font');
  if (!property || !property.set || !property.get || !property.configurable) continue;
  const { get, set } = property;
  Object.defineProperty(kind.prototype, 'font', {
    ...property,
    set(value) {
      Reflect.apply(set, this, [value]);
      note(this, value, get);
    },
  });
}

const CONTROLS = 'button, input, select, textarea';

// [font-family, font-weight, font-style] of every element that shows text of its own, each once.
// `defaults`: the families Chromium gives text and form controls that name none.
function elementFonts(defaults) {
  const found = new Map();
  const looked = new Set();
  const roots = [document];
  for (const root of roots) {
    const walker = document.createTreeWalker(root, NodeFilter.SHOW_ELEMENT | NodeFilter.SHOW_TEXT);
    for (let node = walker.nextNode(); node !== null; node = walker.nextNode()) {
      if (node.nodeType === Node.ELEMENT_NODE) {
        if (node.shadowRoot) roots.push(node.shadowRoot);
        continue;
      }
      const element = node.parentElement || (node.parentNode && node.parentNode.host);
      if (!element || looked.has(element) || !/\S/.test(node.data)) continue;
      looked.add(element);
      if (!element.checkVisibility({ opacityProperty: true, visibilityProperty: true })) continue;
      const style = getComputedStyle(element);
      const font = [style.fontFamily, style.fontWeight, style.fontStyle];
      if (font[0] === (element.closest(CONTROLS) ? defaults.control : defaults.text)) continue;
      found.set(font.join('|'), font);
    }
  }
  return [...found.values()];
}

Object.defineProperty(window, '__vidgenFontsAsked', { value: {
  // While paused, a canvas font does not count: vidgen's layout reader measures with a canvas of its own.
  pause(on) { paused = on; },
  // What was asked: canvas fonts since the last call, the fonts of the elements shown now, and the page's font faces.
  read(defaults) {
    const canvas = [...drawn];
    drawn.clear();
    const faces = [...document.fonts].map((face) => [face.family, face.weight, face.style]);
    return { canvas, elements: elementFonts(defaults), faces };
  },
} });
