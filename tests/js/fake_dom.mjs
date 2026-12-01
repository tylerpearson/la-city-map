// The least DOM that site/js/dom.js's h() needs, for testing what a renderer builds without a
// browser: elements with attributes, children and text.
class Node {
  constructor() { this.childNodes = []; }
  append(...nodes) { this.childNodes.push(...nodes); }
  get textContent() { return this.childNodes.map((c) => c.textContent).join(""); }
  set textContent(text) { this.childNodes = [new Text(text)]; }
}
class Text extends Node {
  constructor(text) { super(); this.text = text; }
  get textContent() { return this.text; }
}
class Element extends Node {
  constructor(tag) { super(); this.tagName = tag; this.attributes = {}; }
  setAttribute(k, v) { this.attributes[k] = String(v); }
  getAttribute(k) { return this.attributes[k] ?? null; }
  hasAttribute(k) { return k in this.attributes; }
  removeAttribute(k) { delete this.attributes[k]; }
  replaceChildren(...nodes) { this.childNodes = nodes; }
  contains(node) { return node === this || this.childNodes.some((c) => c.contains?.(node)); }
  addEventListener() {}
}

globalThis.Node = Node;
globalThis.document = {
  createElement: (tag) => new Element(tag),
  createElementNS: (_, tag) => new Element(tag),
  createTextNode: (text) => new Text(text),
};
