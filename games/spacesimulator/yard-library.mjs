import { blueprintId, edit, importBlueprint, validateBlueprint } from './yard-blueprint.mjs';

const KEY = 'schu-space-simulator/shipyard-blueprints';
const MAX_DESIGNS = 32;

/** Local named designs and a separate autosave. Keep working in memory if storage fails. */
export function createLibrary(storage = () => globalThis.localStorage) {
  const designs = new Map();
  let draft = null, persisted = null, saved = false;
  try {
    const raw = storage().getItem(KEY);
    if (raw && raw.length <= 2 * 1024 * 1024) {
      const data = JSON.parse(raw);
      if (data?.version === 1 && Array.isArray(data.designs)) {
        for (const entry of data.designs.slice(0, MAX_DESIGNS)) {
          try {
            const bp = validateBlueprint(entry);
            designs.set(bp.id, bp);
          } catch { /* Recover the other designs even if one is damaged. */ }
        }
        if (data.draft) draft = validateBlueprint(data.draft);
        // Only allow autosave to replace a library this version could read.
        if (data.designs.length <= MAX_DESIGNS) {
          persisted = raw;
          saved = true;
        }
      }
    }
  } catch { /* Unavailable storage or invalid JSON. */ }

  function persist() {
    saved = false;
    try {
      const target = storage();
      // Don't overwrite another tab's newer library.
      if (target.getItem(KEY) !== persisted) return;
      const text = JSON.stringify({ version: 1, designs: [...designs.values()], draft });
      if (text !== persisted) target.setItem(KEY, text);
      persisted = text;
      saved = true;
    } catch { /* A quota error leaves the in-memory designs available for export. */ }
  }

  function load(id) {
    if (!designs.has(id)) throw new Error('Choose a saved blueprint.');
    return designs.get(id);
  }

  function save(blueprint) {
    const bp = validateBlueprint(blueprint);
    if (!designs.has(bp.id) && designs.size >= MAX_DESIGNS) {
      throw new Error(`The library holds ${MAX_DESIGNS} designs. Export and delete a design to make room.`);
    }
    designs.set(bp.id, bp);
    persist();
    return bp;
  }

  return {
    get saved() { return saved; },
    get draft() { return draft; },
    get list() { return [...designs.values()]; },
    saveDraft(bp) {
      draft = bp === null ? null : validateBlueprint(bp);
      persist();
      return draft;
    },
    load,
    save,
    copy(id, name) {
      const bp = load(id);
      return save({ ...bp, id: blueprintId(), name: name ?? `${bp.name.slice(0, 59)} copy` });
    },
    rename(id, name) {
      const bp = edit(load(id), { op: 'rename', name });
      if (draft?.id === id) draft = edit(draft, { op: 'rename', name });
      return save(bp);
    },
    delete(id) {
      const bp = load(id);
      designs.delete(id);
      if (draft?.id === id) draft = null;
      persist();
      return bp;
    },
    import(text) {
      // Imported IDs may match local designs. Keep all block and root IDs intact.
      return save({ ...importBlueprint(text), id: blueprintId() });
    },
  };
}
