// When a word of the narration is said: `ctx.word(beat, words, {nth, edge})`. A fragment joined
// before runtime.js. The rules are those of a word anchor (`at: "@gradient"`): text is cut and
// compared as vidgen/text_units.py (timing_units) and vidgen/word_anchors.py (find_words) do it;
// tests/test_web_words.py compares the two.
const WORD_EDGE = new Set(`.,;:!?"'()[]{}…“”‘’«»*、。，．！？：；（）「」『』【】〈〉《》〔〕［］｛｝｡､｢｣・〜～।॥—–―-`);
const WORD_CJK = /[\u3000-\u30ff\u31f0-\u31ff\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff\uff01-\uff9f\uffe0-\uffe6\u{20000}-\u{3ffff}]/u;
const WORD_CJK_LETTERS = '\\u3005-\\u3007\\u3400-\\u4dbf\\u4e00-\\u9fff\\uf900-\\ufaff\\u{20000}-\\u{3ffff}'
  + '\\u3041-\\u3096\\u309d-\\u309f\\u30a1-\\u30fa\\u30fc-\\u30ff\\u31f0-\\u31ff\\uff66-\\uff9d';
const WORD_CJK_LETTER = new RegExp(`[${WORD_CJK_LETTERS}]`, 'u');
const WORD_HANGUL = /[\u1100-\u11ff\u3130-\u318f\uac00-\ud7af]/;
const WORD_OPENING = '（「『【〈《〔［｛“‘(\\[{';
const WORD_CLOSING = '、。，．！？：；）」』】〉》〕］｝”’…,.!?:;)\\]}・々ー\\u3000ぁぃぅぇぉっゃゅょゎゕゖァィゥェォッャュョヮヵヶ'
  + '\\u31f0-\\u31ff\\uff9e\\uff9f\\u3099\\u309a\\ufe00-\\ufe0f\\u{e0100}-\\u{e01ef}';
const WORD_CLUSTER = new RegExp(`[${WORD_OPENING}]*([^${WORD_OPENING}${WORD_CLOSING}])?[${WORD_CLOSING}]*`, 'gu');
const WORD_JOINING_DASH = /(?:[—―]|--)[—―-]*(?=.*[\p{L}\p{N}])/gu;
const WORD_INNER_QUOTE = new RegExp(`(?<=[${WORD_CJK_LETTERS}])["']+|["']+(?=[${WORD_CJK_LETTERS}])`, 'u');

// `word` (no spaces) cut after each dash that joins two words.
function splitDashes(word) {
  const pieces = [];
  let start = 0;
  for (const match of word.matchAll(WORD_JOINING_DASH)) {
    const end = match.index + match[0].length;
    if (/[\p{L}\p{N}]/u.test(word.slice(start, end))) {
      pieces.push(word.slice(start, end));
      start = end;
    }
  }
  return [...pieces, word.slice(start)];
}

// `word` (no spaces) cut beside every Chinese or Japanese character.
function splitCjk(word) {
  const pieces = [];
  let afterCjk = false;
  for (const [cluster, base = ''] of word.matchAll(WORD_CLUSTER)) {
    if (!cluster) continue;
    const letters = [...cluster];
    const besideCjk = afterCjk || WORD_CJK.test(letters[0] + base);
    const besideQuote = /["']/.test(letters[0]) || (pieces.length > 0 && /["']$/.test(pieces.at(-1)));
    if (!pieces.length || (base && besideCjk && !besideQuote)) pieces.push(cluster);
    else pieces[pieces.length - 1] += cluster;
    afterCjk = WORD_CJK.test(base + letters.at(-1));
  }
  return pieces;
}

function timingUnits(text) {
  return text.split(/\s+/).filter(Boolean).flatMap((word) => {
    if (!WORD_CJK.test(word)) return splitDashes(word);
    return WORD_HANGUL.test(word) ? [word] : splitCjk(word);
  });
}

// `word` without the punctuation around it, but with a number's minus sign.
function wordCore(word) {
  const letters = [...word];
  let start = 0;
  let end = letters.length;
  while (start < end && WORD_EDGE.has(letters[start])) start++;
  while (end > start && WORD_EDGE.has(letters[end - 1])) end--;
  const core = letters.slice(start, end).join('');
  return /^\p{Nd}/u.test(core) && /(?:^|[^-])-$/.test(letters.slice(0, start).join('')) ? `-${core}` : core;
}

// Whether `mark` is an accent (Unicode combining class not 0): normalizing moves it before U+0345,
// the mark of the highest class. A vowel sign (class 0) is part of its word.
const isAccent = (mark) => /\p{M}/u.test(mark) && (mark === '\u0345' || !`\u0345${mark}`.normalize('NFD').startsWith('\u0345'));
const foldCase = (text) => text.toLowerCase().replaceAll('ς', 'σ').replaceAll('ß', 'ss');

// What two words that match have in common: no case, accents, punctuation around them or kind of apostrophe.
function wordKey(word) {
  const core = wordCore(word.replace(/[’‘ʼ`]/g, "'"));
  if (WORD_CJK_LETTER.test(core)) return foldCase(core.normalize('NFKC'));
  return [...foldCase(core).normalize('NFKD')].filter((letter) => !isAccent(letter)).join('');
}

// [index, key] of every unit, without units of punctuation alone.
const wordKeys = (units) => units.flatMap((unit, i) => unit.split(WORD_INNER_QUOTE).map((piece) => [i, wordKey(piece)]).filter(([, key]) => key));

function notSaid(beat, text, want, units) {
  const like = units.filter((unit) => wordKeys([unit]).some(([, key]) => key.slice(0, 3) === want[0].slice(0, 3)));
  const words = [...new Set(like.map(wordCore))].slice(0, 5);
  const said = beat.text.length > 100 ? `${beat.text.slice(0, 100)}...` : beat.text;
  return `beat "${beat.id}" does not say "${text}" (${words.length ? `words like it: ${words.join(', ')}` : `it says: ${said}`})`;
}

// Seconds from the scene's start when beat `id` says `text` for the `nth` time: the start of its first
// word, or with `edge: "end"` the end of its last. An Error says what is wrong.
function wordTime(beats, id, text, options = {}) {
  const fail = (message) => { throw new Error(`ctx.word: ${message}`); };
  const { nth = 1, edge = 'start', ...others } = options;
  if (Object.keys(others).length) fail(`unknown option ${Object.keys(others)[0]} (options: nth, edge)`);
  if (!Number.isInteger(nth) || nth < 1) fail(`nth is ${nth}; it counts from 1`);
  if (edge !== 'start' && edge !== 'end') fail(`edge is "${edge}"; use "start" or "end"`);
  const beat = beats.find((b) => b.id === id);
  if (beat === undefined) fail(`no beat "${id}" in this scene (beats: ${beats.map((b) => b.id).join(', ') || 'none'})`);
  const want = wordKeys(timingUnits(String(text))).map(([, key]) => key);
  if (!want.length) fail(`which word of beat "${id}"? "${text}" has no letters or digits`);
  const units = beat.units ?? beat.words;   // units: only where they differ from the words
  const keys = wordKeys(units.map((unit) => unit.text));
  const found = keys.flatMap((_, i) => (want.every((key, k) => keys[i + k]?.[1] === key) ? [i] : []));
  if (!found.length) fail(notSaid(beat, text, want, units.map((unit) => unit.text)));
  if (nth > found.length) fail(`beat "${id}" says "${text}" ${found.length === 1 ? 'once' : `${found.length} times`}, so there is no nth: ${nth}`);
  const first = found[nth - 1];
  return edge === 'start' ? units[keys[first][0]].start : units[keys[first + want.length - 1][0]].end;
}
