// Address autocomplete over the sharded index. An entry is
//   [label, lon, lat, blockKey, kind, tax, by, mktTax, units, nq, burned]
// where a label is "{address}, {City}", blockKey is null for a parcel on no block face, and the
// fields after it (the parcel's tile props) may be absent. `entriesFor(query)` resolves to the
// entries that could match.
const norm = (s) => s.toLowerCase().replace(/[^a-z0-9 ]/g, "").replace(/\s+/g, " ").trim();
const LIMIT = 8;

// Normalized labels, built once per shard.
const normalized = new WeakMap();
function keysOf(entries) {
  if (!normalized.has(entries)) normalized.set(entries, entries.map((e) => norm(e[0])));
  return normalized.get(entries);
}

// Labels that start with the query first, then (from three characters) ones that contain it.
function match(entries, q) {
  const keys = keysOf(entries);
  const found = [];
  for (let i = 0; i < keys.length && found.length < LIMIT; i++) if (keys[i].startsWith(q)) found.push(entries[i]);
  if (q.length >= 3) {
    for (let i = 0; i < keys.length && found.length < LIMIT; i++) {
      if (!keys[i].startsWith(q) && keys[i].includes(q)) found.push(entries[i]);
    }
  }
  return found;
}

function splitLabel(label) {
  const comma = label.lastIndexOf(", ");
  return comma === -1 ? { addr: label, city: null } : { addr: label.slice(0, comma), city: label.slice(comma + 2) };
}

// The pick callback's argument: { addr, city, lon, lat, block, kind, tax, by, mktTax, units, nq, burned }.
export function parseEntry([label, lon, lat, block = null, kind, tax, by, mktTax, units, nq, burned]) {
  return { ...splitLabel(label), lon, lat, block, kind, tax, by, mktTax, units, nq, burned };
}

export function createSearch(input, list, entriesFor, onPick) {
  let active = -1;
  let matches = [];
  let latest = 0; // only the newest query's results are shown

  // The input is a combobox over the list (index.html): screen readers follow the active
  // option through aria-activedescendant while focus stays in the input.
  const showList = (open) => {
    list.hidden = !open;
    input.setAttribute("aria-expanded", String(open));
    if (open && active >= 0) input.setAttribute("aria-activedescendant", `${list.id}-${active}`);
    else input.removeAttribute("aria-activedescendant");
  };

  // Closing also drops any query still loading, so its results can't reopen the list.
  const close = () => {
    latest++;
    active = -1;
    showList(false);
  };

  const render = () => {
    list.replaceChildren(
      ...matches.map((entry, i) => {
        const { addr, city } = splitLabel(entry[0]);
        const li = document.createElement("li");
        li.append(addr);
        if (city) {
          const span = document.createElement("span");
          span.textContent = `, ${city}`;
          li.append(span);
        }
        li.className = i === active ? "active" : "";
        li.id = `${list.id}-${i}`;
        li.setAttribute("role", "option");
        li.setAttribute("aria-selected", String(i === active));
        li.addEventListener("mousedown", (e) => {
          e.preventDefault();
          pick(i);
        });
        return li;
      })
    );
    showList(matches.length > 0);
  };

  const pick = (i) => {
    const entry = matches[i];
    if (!entry) return;
    input.value = entry[0];
    matches = [];
    close();
    input.blur();
    onPick(parseEntry(entry));
  };

  input.addEventListener("input", async () => {
    const query = input.value;
    const q = norm(query);
    const ticket = ++latest;
    const entries = q.length < 2 ? [] : await entriesFor(query).catch(() => []);
    if (ticket !== latest) return;
    matches = match(entries, q);
    active = matches.length ? 0 : -1;
    render();
  });
  input.addEventListener("keydown", (e) => {
    if (list.hidden) return;
    if (e.key === "ArrowDown") active = Math.min(active + 1, matches.length - 1);
    else if (e.key === "ArrowUp") active = Math.max(active - 1, 0);
    else if (e.key === "Enter") return pick(active);
    else if (e.key === "Escape") return close();
    else return;
    e.preventDefault();
    render();
  });
  input.addEventListener("blur", close);
}
