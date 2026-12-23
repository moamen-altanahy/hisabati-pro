// Run a status page's inline script against a stub DOM and a stub status payload, then report what a
// visitor would see: the badge text and how many section blocks the script actually rendered.
//   node tests/status_page_harness.mjs page.html payload.json
import { readFileSync } from 'node:fs';

const html = readFileSync(process.argv[2], 'utf8');
const payload = JSON.parse(readFileSync(process.argv[3], 'utf8'));

const blocks = [...html.matchAll(/<script>([\s\S]*?)<\/script>/g)].map((m) => m[1]);
if (!blocks.length) {
  console.log(JSON.stringify({ ok: false, error: 'no script on the page' }));
  process.exit(0);
}

class El {
  constructor(tag = 'div') {
    this.tagName = tag.toUpperCase();
    this.children = [];
    this.attributes = {};
    this.style = {};
    this.dataset = {};
    this._text = '';
    this._html = '';
    this.className = '';
    this.classList = { add() {}, remove() {}, toggle() {} };
  }
  appendChild(child) { this.children.push(child); return child; }
  append(...kids) { kids.forEach((k) => this.children.push(k)); }
  setAttribute(k, v) { this.attributes[k] = v; }
  getAttribute(k) { return this.attributes[k]; }
  addEventListener() {}
  removeEventListener() {}
  focus() {}
  querySelector(sel) { return this.children.length ? this.children[0] : new El(); }
  querySelectorAll() { return []; }
  get textContent() { return this._text; }
  set textContent(v) { this._text = String(v); }
  get innerHTML() { return this._html; }
  set innerHTML(v) { this._html = String(v); this.children = []; }
}

const ids = {};
const document = {
  getElementById(id) { return (ids[id] = ids[id] || new El()); },
  querySelector(sel) {
    const key = 'sel:' + sel;
    return (ids[key] = ids[key] || new El());
  },
  querySelectorAll() { return []; },
  createElement(tag) { return new El(tag); },
  createTextNode(text) { const el = new El('#text'); el.textContent = text; return el; },
  addEventListener() {},
  fonts: { ready: Promise.resolve(), check: () => true },
  body: new El('body'),
  documentElement: new El('html'),
};

const response = {
  ok: true,
  status: 200,
  type: 'basic',
  headers: { get: () => null },
  json: async () => payload,
  text: async () => JSON.stringify(payload),
};

const window = { document, location: { href: 'http://localhost/status' }, addEventListener() {} };

globalThis.document = document;
globalThis.window = window;
globalThis.fetch = async () => response;
globalThis.location = window.location;

try {
  const run = new Function('document', 'window', 'fetch', 'location', blocks.join('\n'));
  run(document, window, globalThis.fetch, window.location);
  // let the promise chain settle
  await new Promise((r) => setTimeout(r, 250));

  const overall = ids.overall || {};
  const sections = ids.sections || ids['sel:#sections'] || null;
  const rendered = sections ? sections.children.length : 0;
  const badge = String(overall.textContent || '').trim();
  // the text a visitor would read in each section, so a test can assert on what the page says
  // rather than on what the script contains
  function walk(node) {
    if (!node) return '';
    const own = node._text ? String(node._text) : '';
    const kids = (node.children || []).map(walk).join(' ');
    return (own + ' ' + kids).trim();
  }
  const texts = sections ? sections.children.map((child) => walk(child).replace(/\s+/g, ' ').trim()) : [];
  console.log(JSON.stringify({ ok: true, badge, rendered, texts }));
} catch (error) {
  console.log(JSON.stringify({ ok: false, error: String(error && error.message ? error.message : error) }));
}
