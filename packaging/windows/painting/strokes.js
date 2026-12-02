import {TILE,TILE_PX,tileKey,Surface} from './paint/raster.js';
import {Painter} from './paint/painter.js';
function cost(before, after) { let n = 0; for (const [k, t] of after) if (before.get(k) !== t) n += TILE_PX * 4; return n; }
export function sameTiles(a, b) {
  if (a === b) return true;
  if (a.size !== b.size) return false;
  for (const [k, t] of a) if (b.get(k) !== t) return false;
  return true;
}
export class StrokeHistory {
  constructor(doc, ui){this.doc=doc;this.ui=ui;this.logs=new Map();this.zoom=1;}
  _strokesTo(lid, tiles) {
    for (const v of this.logs.get(lid) ?? []) for (let j = v.length - 1; j >= 0; j--) if (sameTiles(v[j].after, tiles)) return v.slice(0, j + 1);
    return null;
  }

  /** @param {string} lid @param {StrokeRec[]} list */
  _pushLog(lid, list) {
    const q = [list.slice(-300), ...(this.logs.get(lid) ?? [])].slice(0, 30);   // older versions are kept for undo and redo
    // Kept within a share of the memory undo may use: old versions go first, then old strokes.
    const held = () => { const seen = new Set(q.flat()); let n = 0; for (const r of seen) n += r.cost; return n; };
    while ((q.length > 1 || q[0].length > 1) && held() > this.doc.undoBudget / 2) { if (q.length > 1) q.pop(); else q[0] = q[0].slice(Math.floor(q[0].length / 2)); }
    this.logs.set(lid, q);
  }
  /** @param {string} lid @param {StrokeRec} r */
  _record(lid, r) { this._pushLog(lid, [...(this._strokesTo(lid, r.before) ?? []), r]); }
  /** Take away the newest stroke under the eraser (and those it crosses on the way from the last point). @param {number} x @param {number} y */
  _strokeEraseAt(x, y) {
    const r = Math.max(this.ui.brush('erase').size / 2, 10 / this.zoom), from = this.lastErase ?? [x, y];
    this.lastErase = [x, y];
    const n = Math.max(1, Math.floor(Math.hypot(x - from[0], y - from[1]) / r));
    for (let k = 1; k <= n; k++) {
      const l = this.ui.layer, log = this._strokesTo(l.lid, l.tiles), px = from[0] + (x - from[0]) * k / n, py = from[1] + (y - from[1]) * k / n;
      if (!log) return;
      for (let j = log.length - 1; j >= 0; j--) if (this._touches(log[j], px, py, r)) { this._removeStroke(l, log, j); break; }
    }
  }

  /** Whether a stroke changed any pixel within `r` of a point. @param {StrokeRec} s @param {number} x @param {number} y @param {number} r */
  _touches(s, x, y, r) {
    const step = Math.max(1, r / 3), { w, h: hh } = this.doc;
    for (let dy = -r; dy <= r; dy += step) for (let dx = -r; dx <= r; dx += step) {
      const px = Math.floor(x + dx), py = Math.floor(y + dy);
      if (dx * dx + dy * dy > r * r || px < 0 || py < 0 || px >= w || py >= hh) continue;
      const k = tileKey(px >> 8, py >> 8), a = s.after.get(k), b = s.before.get(k);
      if (a === b) continue;
      const i = (py & 255) * TILE + (px & 255);
      if ((a?.px[i] ?? 0) !== (b?.px[i] ?? 0)) return true;
    }
    return false;
  }

  /** @param {Layer} l @param {StrokeRec[]} log @param {number} i */
  _removeStroke(l, log, i) {
    const out = log.slice(0, i);
    let base = log[i].before;
    // The strokes painted after it, painted again on what is left.
    for (const o of log.slice(i + 1)) {
      const s = new Surface(this.doc.w, this.doc.h, base), pt = new Painter(s, base, o.brush, o.color, o.symmetry, o.selection, o.alphaLock);
      for (const q of o.samples) pt.add(q);
      pt.finish();
      const after = s.commit();
      out.push({ ...o, before: base, after, cost: cost(base, after) });
      base = after;
    }
    const next = this.doc.layers.map(q => (q.lid === l.lid ? q.with({ tiles: base }) : q));
    // One stroke of the eraser is one step of undo, however many strokes it takes away.
    if (this.strokeErased) this.doc.replaceLayers(next); else this.doc.setLayers(next);
    this.strokeErased = true;
    this._pushLog(l.lid, out);
}
}
