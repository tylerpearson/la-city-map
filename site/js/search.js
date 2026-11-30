// Address autocomplete over the prebuilt index: [address, lon, lat, blockKey].
const norm = (s) => s.toLowerCase().replace(/[^a-z0-9 ]/g, "").replace(/\s+/g, " ").trim();

export function createSearch(input, list, entries, onPick) {
  const index = entries.map((e) => ({ key: norm(e[0]), entry: e }));
  let active = -1;
  let matches = [];

  const close = () => {
    list.hidden = true;
    active = -1;
  };

  const render = () => {
    list.replaceChildren(
      ...matches.map(({ entry }, i) => {
        const li = document.createElement("li");
        li.textContent = entry[0];
        li.className = i === active ? "active" : "";
        li.addEventListener("mousedown", (e) => {
          e.preventDefault();
          pick(i);
        });
        return li;
      })
    );
    list.hidden = matches.length === 0;
  };

  const pick = (i) => {
    const m = matches[i];
    if (!m) return;
    input.value = m.entry[0];
    close();
    input.blur();
    const [addr, lon, lat, block] = m.entry;
    onPick({ addr, lon, lat, block });
  };

  input.addEventListener("input", () => {
    const q = norm(input.value);
    matches = q.length < 2 ? [] : index.filter((x) => x.key.startsWith(q)).slice(0, 8);
    if (matches.length < 8 && q.length >= 3) {
      const more = index.filter((x) => !x.key.startsWith(q) && x.key.includes(q));
      matches = matches.concat(more.slice(0, 8 - matches.length));
    }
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
