import {StrokeHistory} from './strokes.js';
// Private stdio worker for one GTK painting window. Only the GTK process chooses file paths.
import { createInterface } from 'node:readline';
import { readFile, writeFile } from 'node:fs/promises';
import { deflateSync } from 'node:zlib';
import { PaintDocument, paintMerge } from './paint/document.js';
import { PRESETS, preset } from './paint/brush.js';
import { Surface, Layer, Tile, argb, TILE_PX, BLENDS, fillPaper, compositeTile, flatten, tilesOf,
  layerPixels, tileX, tileY, straight, thumbnail } from './paint/raster.js';
import { Painter } from './paint/painter.js';
import { applyFill, fillRegion, fillCoverage, lassoCover } from './paint/fill.js';
import { PaintSelection } from './paint/selection.js';
import { Liquify, Lifted, Homography, sample } from './paint/transform.js';
import { snapper, standardRuler, fitShape } from './paint/guides.js';
import * as filters from './paint/filters.js';
import { encodePng, decodePng } from './paint/png.js';
import { encodePsd } from './paint/psd.js';

import {setLang, setTables, tr} from './core/i18n.js';
setTables(JSON.parse(await readFile(new URL('./strings.json', import.meta.url), 'utf8')));
setLang(process.env.INKPAD_PAINT_LANGUAGE || 'en');

const brushSamples=new Map();
let transform;
let history, erasing=false, eraserSize=10, recipe;
function strokeHistory(){return history??= new StrokeHistory(doc,{get layer(){return doc.layers[index]},brush:()=>({size:eraserSize})});}
let doc, index = 0, selection, surface, painter, warp, samples, snap;
function sizes(w,h) {
  if (![w,h].every(n => Number.isInteger(n) && n >= 16 && n <= 8192) || w*h > 16777216)
    throw Error('画布尺寸超出范围');
}
const pixels = () => flatten(doc.layers, doc.w, doc.h, doc.paperPixel, doc.texture);
function editable() {
  const l = doc.layers[index];
  if (l.locked || !l.visible) throw Error('请先解锁并显示当前图层');
  return l;
}
function change(props) {
  doc.setLayers(doc.layers.map((l,i) => i === index ? l.with(props) : l));
}
// The live tile and its immutable paper are reused across consecutive pen samples.
// Bound both caches so an 8192-pixel canvas doesn't acquire two extra full-size layers.
const displayTiles = new Map();
let recording;
const recordedKeys = new Set();
function rememberTile(cache, key, pixels) {
  cache.delete(key);
  cache.set(key, pixels);
  if (cache.size > 48) cache.delete(cache.keys().next().value);
}
function render(keys, incremental=false) {
  const px = new Uint32Array(TILE_PX);
  const tiles=[];
  for (const k of keys) {
    fillPaper(px,tileX(k),tileY(k),doc.paperPixel,doc.texture);
    const live = surface?.own.has(k) ? new Map([[index, surface.own.get(k)]]) : null;
    compositeTile(doc.layers,k,px,{live});
    const old=incremental && displayTiles.get(k);
    let x=0,y=0,w=256,h=256,bytes=Buffer.from(px.buffer);
    if (old) {
      let left=256,top=256,right=-1,bottom=-1;
      for(let i=0;i<TILE_PX;i++) if(px[i]!==old[i]) {
        const u=i&255,v=i>>>8;
        left=Math.min(left,u);top=Math.min(top,v);
        right=Math.max(right,u);bottom=v;
      }
      if(right<0)continue;
      x=left;y=top;w=right-left+1;h=bottom-top+1;
      const cropped=Buffer.allocUnsafe(w*h*4);
      for(let j=0;j<h;j++)bytes.copy(cropped,j*w*4,((y+j)*256+x)*4,((y+j)*256+x+w)*4);
      bytes=cropped;
    }
    rememberTile(displayTiles,k,px.slice());
    const data=deflateSync(bytes,{level:1}).toString('base64');
    tiles.push(old ? [tileX(k),tileY(k),data,x,y,w,h] : [tileX(k),tileY(k),data]);
  }
  return tiles;
}
let outlineBasis, outline=[];
function selectionOutline(){
  const bounds=selection?.bounds();if(!bounds)return [];
  const [x0,y0,x1,y1]=bounds,edges=[];
  // Store runs rather than individual pixel edges (a rectangular selection has four).
  for(let y=y0;y<=y1+1;y++){
    let start=-1;
    for(let x=x0;x<=x1+1;x++){
      const on=x<=x1 && (selection.value(x,y)>127)!==(selection.value(x,y-1)>127);
      if(on && start<0)start=x;
      if(!on && start>=0){edges.push([start,y,x,y]);start=-1;}
    }
  }
  for(let x=x0;x<=x1+1;x++){
    let start=-1;
    for(let y=y0;y<=y1+1;y++){
      const on=y<=y1 && (selection.value(x,y)>127)!==(selection.value(x-1,y)>127);
      if(on && start<0)start=y;
      if(!on && start>=0){edges.push([x,start,x,y]);start=-1;}
    }
  }
  return edges;
}
function result(full=false, keys=[], deferPaper=false) {
  const newSelection=selection!==outlineBasis;
  if(newSelection){outlineBasis=selection;outline=selectionOutline();}
  if (full) {
    displayTiles.clear();
    recording=null;
    recordedKeys.clear();
    keys = new Set(doc.layers.flatMap(l=>[...l.tiles.keys()]));
    if (doc.texture && !deferPaper) for(let y=0;y<Math.ceil(doc.h/256);y++)
      for(let x=0;x<Math.ceil(doc.w/256);x++) keys.add(y*65536+x);
  } else if (recording) {
    for (const key of keys) recordedKeys.add(key);
  }
  return {...(newSelection?{outline}:{}),full, tiles:render(keys,!full), rev:doc.rev, w:doc.w,h:doc.h,bg:doc.bg,
    transparent:doc.transparent,paper:doc.paper, index, selection:selection?.bounds(), frames:doc.frames.length,
    undo:doc.canUndo,redo:doc.canRedo, layers:doc.layers.map(l=>({id:l.id,name:l.name,visible:l.visible,
      locked:l.locked, opacity:l.opacity,blend:l.blend,clip:l.clip,alpha_lock:l.alphaLock}))};
}
function add(q) {
  if (snap) [q.x,q.y]=snap(q.x,q.y);
  samples.push(q);
  if (warp) warp.add(q.x,q.y,q.p); else painter.add(q);
}
function setSelection(s, mode='replace') {
  selection = selection && s ? selection.combine(s,mode) : s;
  if(selection?.empty) selection=null;
}
async function dispatch(a) {
  switch(a.op) {
    case 'info': return result();
    case 'brushSample': {
      const b=preset(a.brush),w=128,h=32;
      if(!brushSamples.has(b.id)){
        const base=new Map(),s=new Surface(w,h,base);
        const p=new Painter(s,base,{...b,kind:'paint',mixing:0,size:Math.max(5,Math.min(24,b.size)),stabilizer:0,taper:0},[.25,.28,.34],null,null,false);
        for(let i=0;i<=90;i++){const t=i/90;p.add({x:w*(.05+.9*t),y:h/2+Math.sin(t*Math.PI*2)*h*.22,p:.25+.75*Math.sin(t*Math.PI),tilt:0});}
        p.finish();brushSamples.set(b.id,Buffer.from(await encodePng(layerPixels(s.commit(),w,h),w,h)).toString('base64'));
      }
      return {png:brushSamples.get(b.id)};
    }
    case 'catalog': return {brushes:PRESETS.map(b=>[b.id,b.name,b.size,b.kind,b]), blends:BLENDS};
    case 'create':
      sizes(a.w,a.h); doc=PaintDocument.create(a.w,a.h,a); index=0; selection=null; history=null; return result(true,[],a.deferPaper);
    case 'load': {
      const d=await PaintDocument.load(new Blob([await readFile(a.path)]));
      sizes(d.w,d.h); doc=d; history=null; index=doc.layers.length-1; selection=null; return result(true);
    }
    case 'paperTiles': return {tiles:render(a.keys)};
    case 'snapshot': {
      const bytes=await PaintDocument.encode(await doc.snapshot());
      await writeFile(a.path,Buffer.from(await bytes.arrayBuffer()),{flag:'wx'}); return {rev:doc.rev};
    }
    case 'merge': {
      const other=await PaintDocument.load(new Blob([await readFile(a.path)]));
      if(other.id!==doc.id) throw Error('文件已经被另一份文稿替换');
      const rev=doc.rev;
      paintMerge(doc,other); index=Math.min(index,doc.layers.length-1);
      return {...result(true), changed:doc.rev!==rev};
    }
    case 'begin': {
      const l=editable(); erasing=a.brush==='strokeeraser';
      if(erasing){
        const hist=strokeHistory(); hist.lastErase=null; hist.strokeErased=false;
        hist.zoom=a.zoom??1; eraserSize=a.size;
        if(!hist._strokesTo(l.lid,l.tiles)?.length){erasing=false;throw Error('这一层没有本次打开后可整笔擦除的笔画');}
        hist._strokeEraseAt(a.q.x,a.q.y);return result(true);
      }
      surface=new Surface(doc.w,doc.h,l.tiles); samples=[];
      warp=null; painter=null;
      snap=a.ruler ? snapper(typeof a.ruler==="string"?standardRuler(a.ruler,doc.w,doc.h):a.ruler,a.q.x,a.q.y) : null;
      if(a.tool==='liquify') warp=new Liquify(surface,a.mode,a.size,a.opacity,selection);
      else painter=new Painter(surface,l.tiles,{...preset(a.brush),...a.overrides,size:a.size,opacity:a.opacity},
        a.color,a.sym ? {kind:a.sym,cx:a.axis?.[0]??doc.w/2,cy:a.axis?.[1]??doc.h/2,count:a.count??6,angle:a.axisAngle??0} : null,selection,l.alphaLock);
      recipe={brush:painter?.brush,color:a.color,symmetry:a.sym?{kind:a.sym,cx:a.axis?.[0]??doc.w/2,cy:a.axis?.[1]??doc.h/2,count:a.count??6,angle:a.axisAngle??0}:null,selection,alphaLock:l.alphaLock,before:l.tiles};
      add(a.q); return {tiles:render(surface.takeDirty(),true)};
    }
    case 'cancelStroke':surface=painter=warp=null;erasing=false;return result(true);
    case 'move':
      if(erasing){for(const q of a.points)strokeHistory()._strokeEraseAt(q.x,q.y);return result(true);}
      if(!surface) return {};
      for(const q of a.points) add(q);
      return {tiles:render(surface.takeDirty(),true)};
    case 'end': {
      if(erasing){erasing=false;return result(true);}
      if(!surface) return {};
      if(a.shape && painter && samples.length>2) {
        const shape=fitShape(samples);
        if(shape){painter.restart(); samples=shape.pts; for(const q of samples)painter.add(q);}
      }
      painter?.finish(); const dirty=surface.touched();
      for(const k of surface.takeDirty())dirty.add(k);
      if(surface.changed) {
        const after=surface.commit(), l=doc.layers[index]; change({tiles:after});
        if(recipe.brush)strokeHistory()._record(l.lid,{...recipe,samples,after,cost:dirty.size*TILE_PX*4});
      }
      surface=painter=warp=null; return result(false,dirty);
    }
    case 'clearLayer':editable();change({tiles:new Map()});return result(true);
    case 'layerContents':{
      const l=doc.layers[index],s=new PaintSelection(doc.w,doc.h);
      for(const [k,t] of l.tiles){
        const bx=tileX(k)*256,by=tileY(k)*256;
        for(let i=0;i<TILE_PX;i++)if(t.px[i]>>>24)s.set(bx+(i&255),by+(i>>8),t.px[i]>>>24);
      }
      setSelection(s);return result();
    }
    case 'setAt':
      doc.setLayers(doc.layers.map((l,i)=>i===a.index?l.with({[a.key]:a.value}):l));return result(true);
    case 'layerThumb':{
      const l=doc.layers[a.index];
      if(!l)throw Error('图层已移除');
      const z=Math.min(1,64/Math.max(doc.w,doc.h)),w=Math.max(1,Math.round(doc.w*z)),h=Math.max(1,Math.round(doc.h*z));
      const px=new Uint32Array(w*h);
      for(let y=0;y<h;y++)for(let x=0;x<w;x++)px[y*w+x]=l.pixel(Math.floor(x*doc.w/w),Math.floor(y*doc.h/h));
      return {png:Buffer.from(await encodePng(px,w,h)).toString('base64')};
    }
    case 'active': index=Math.max(0,Math.min(a.index,doc.layers.length-1)); return result();
    case 'history':
      if(a.redo)doc.redo();else doc.undo();
      index=Math.min(index,doc.layers.length-1); selection=null; return result(true);
    case 'layer': {
      const list=[...doc.layers], l=list[index];
      if(a.action==='add' || a.action==='copy') {
        const z=doc.zBetween(l,list[index+1]);
        list.splice(++index,0,a.action==='copy'? l.copy(l.name+' '+tr('副本'),z):new Layer({name:tr('图层')+' '+(list.length+1),z}));
      } else if(a.action==='delete'){
        if(list.length===1 || l.locked)throw Error('需要保留一个图层，且只能删除已解锁的图层');
        list.splice(index,1); index=Math.max(0,index-1);
      } else if(a.action==='up' || a.action==='down'){
        const to=index+(a.action==='up'?1:-1);
        if(to<0 || to>=list.length)return result();
        list.splice(index,1); list.splice(to,0,l.with({z:doc.zBetween(list[to-1],list[to])})); index=to;
      } else { change({[a.key]:a.value}); return result(true); }
      doc.setLayers(list); return result(true);
    }
    case 'transformStart':{
      const l=editable(), lifted=Lifted.of(l.tiles,doc.w,doc.h,selection);
      transform=lifted?{lifted,layer:l,start:lifted.corners(),corners:lifted.corners()}:null;
      return {corners:transform?.corners??null};
    }
    case 'transformEnd':{
      if(!transform)return {corners:null};
      const {lifted,start,corners,layer}=transform;transform=null;
      if(a.apply && doc.layers[index]===layer && start.some((v,i)=>v!==corners[i])){
        const map=Homography.between(start,corners);
        if(map){change({tiles:tilesOf(lifted.place(map,doc.w,doc.h),doc.w,doc.h,layer.tiles)});if(selection)selection=selection.mapped(map);}
      }
      return {...result(true),corners:null};
    }
    case 'transformPreview':{
      if(!transform)return {};
      const {lifted,start,layer}=transform;
      const map=Homography.between(start,a.corners);
      if(!map)return {};
      transform.corners=a.corners;
      const basis=doc.layers;
      try{
        const tiles=tilesOf(lifted.place(map,doc.w,doc.h),doc.w,doc.h,layer.tiles);
        doc.layers=basis.map((q,i)=>i===index?layer.with({tiles}):q);
        return {...result(true),corners:a.corners};
      }finally{doc.layers=basis;}
    }
    case 'region': {
      const {w,h}=doc,[x,y]=a.points[0].map(Math.floor), l=doc.layers[index];
      if(a.tool==='select'){
        let polygon=a.points;
        if(a.mode==='rect'||a.mode==='ellipse'){
          const [u,v]=a.points.at(-1);
          polygon=a.mode==='rect'?[[x,y],[u,y],[u,v],[x,v]]:Array.from({length:96},(_,i)=>{
            const t=i*Math.PI/48;return [(x+u+(u-x)*Math.cos(t))/2,(y+v+(v-y)*Math.sin(t))/2];
          });
        }
        const s=a.mode==='wand'? PaintSelection.wand(pixels(),w,h,x,y,a.tolerance):
          a.mode==='thing'?PaintSelection.thing(pixels(),w,h,x,y):PaintSelection.polygon(w,h,polygon);
        setSelection(s,a.combine); return result();
      }
      editable();
      if(a.tool==='transform'){
        const lifted=Lifted.of(l.tiles,w,h,selection); if(!lifted)return result();
        const [ex,ey]=a.points.at(-1);
        let m=Homography.affine(lifted.x0+lifted.bw/2,lifted.y0+lifted.bh/2,ex-x,ey-y,a.scale??1,a.scale??1,a.angle??0);
        if(a.transform==='distort'){
          const src=lifted.corners(),dst=src.slice();
          let nearest=0;
          for(let i=2;i<8;i+=2)if(Math.hypot(x-src[i],y-src[i+1])<Math.hypot(x-src[nearest],y-src[nearest+1]))nearest=i;
          dst[nearest]+=ex-x;dst[nearest+1]+=ey-y;
          m=Homography.between(src,dst);
          if(!m)throw Error('四个角不能重合');
        }
        change({tiles:tilesOf(lifted.place(m,w,h),w,h,l.tiles)}); if(selection)selection=selection.mapped(m);
      } else {
        const cover=a.tool==='fill'?fillCoverage(fillRegion(a.all?pixels():layerPixels(l.tiles,w,h),w,h,x,y,a.tolerance,a.gap,a.contiguous),w,h,a.expand):lassoCover(w,h,a.points);
        change({tiles:applyFill(w,h,l.tiles,cover,a.color,a.opacity,selection,l.alphaLock).tiles});
      }
      return result(true);
    }
    case 'paper':
      doc.setCanvas(a.transparent!==undefined?{transparent:a.transparent}:a.bg?{bg:a.bg}:{paper:a.paper}); return result(true);
    case 'clearFrames':doc.frames=[];doc.touch();return result();
    case 'canvas': {
      const {w,h}=doc, nw=a.w??w, nh=a.h??h;
      sizes(nw,nh);
      const layers=doc.layers.map(l=>{
        if(!l.tiles.size)return l;
        const src=layerPixels(l.tiles,w,h),out=new Uint32Array(nw*nh);
        const anchor=a.anchor??4,dx=[0,Math.trunc((nw-w)/2),nw-w][anchor%3],dy=[0,Math.trunc((nh-h)/2),nh-h][Math.floor(anchor/3)];
        for(let y=0;y<nh;y++)for(let x=0;x<nw;x++){
          let sx=x,sy=y;
          if(a.mode==='scale'){out[y*nw+x]=sample(src,w,h,(x+.5)*w/nw,(y+.5)*h/nh);continue;}
          else if(a.mode==='horizontal')sx=w-1-x;
          else if(a.mode==='vertical')sy=h-1-y;
          else {sx-=dx;sy-=dy;}
          if(sx>=0 && sy>=0 && sx<w && sy<h)out[y*nw+x]=src[sy*w+sx];
        }
        return l.with({tiles:tilesOf(out,nw,nh)});
      });
      selection=null;doc.setCanvas({w:nw,h:nh,layers});return result(true);
    }
    case 'mergeDown': {
      const top=editable(), below=doc.layers[index-1];
      if(!below || below.locked)throw Error('下方需要一个已解锁的图层');
      const pair=[below.with({opacity:1,blend:'normal',visible:true,clip:false}),top.with({visible:true})];
      const out=new Map();
      for(const k of new Set([...below.tiles.keys(),...top.tiles.keys()])){
        const px=new Uint32Array(TILE_PX);compositeTile(pair,k,px);
        if(px.some(v=>v))out.set(k,new Tile(px));
      }
      const list=[...doc.layers];list.splice(index-1,2,below.with({tiles:out}));index--;doc.setLayers(list);return result(true);
    }
    case 'selectionAction': {
      if(!selection)return result();
      const l=doc.layers[index], {w,h}=doc;
      if(a.action!=='copy')editable();
      if(a.action==='fill'){
        change({tiles:filters.applyFilter(l.tiles,w,h,selection,px=>px.fill(argb(...a.color.map(v=>Math.round(v*255)))))});
      } else {
        const lifted=Lifted.of(l.tiles,w,h,selection);
        if(!lifted)return result();
        const list=[...doc.layers];
        if(a.action!=='copy')list[index]=l.with({tiles:tilesOf(lifted.rest,w,h,l.tiles)});
        if(a.action!=='delete'){
          const px=new Uint32Array(w*h);
          for(let y=0;y<lifted.bh;y++)px.set(lifted.px.subarray(y*lifted.bw,(y+1)*lifted.bw),(y+lifted.y0)*w+lifted.x0);
          const z=doc.zBetween(l,list[index+1]);list.splice(++index,0,new Layer({name:l.name+' '+tr('副本'),z,tiles:tilesOf(px,w,h)}));
        }else selection=null;
        doc.setLayers(list);
      }
      return result(true);
    }
    case 'select': setSelection(a.mode==='all'?PaintSelection.all(doc.w,doc.h):a.mode==='invert'?(selection?.invert()??PaintSelection.all(doc.w,doc.h)):null);return result();
    case 'filterPreview':
    case 'filter': {
      if(a.original)return result(true);
      const l=editable(), {w,h}=doc,v=a.values??{};
      const weights=k=>['r','g','b'].map(ch=>v[k+ch]??0);
      const fn={gray:filters.gray,invert:filters.invert,blur:px=>filters.blur(px,w,h,v.r??4),
        sharpen:px=>filters.sharpen(px,w,h,v.r??2,v.a??.8),noise:px=>filters.addNoise(px,w,v.a??.1),
        hsb:px=>filters.hsb(px,(v.h??0)*360,v.s??0,v.b??0),
        curves:px=>filters.curves(px,filters.curveTable([[0,0],[.25,v.c1??.25],[.5,v.c2??.5],[.75,v.c3??.75],[1,1]])),
        balance:px=>filters.balance(px,weights('s'),weights('m'),weights('h'))}[a.name];
      const tiles=filters.applyFilter(l.tiles,w,h,selection,fn);
      if(a.op==='filter'){change({tiles});return result(true);}
      const basis=doc.layers;
      try{doc.layers=basis.map((q,i)=>i===index?l.with({tiles}):q);return result(true);}
      finally{doc.layers=basis;}
    }
    case 'pick': {
      const k=(a.y>>8)*65536+(a.x>>8), px=new Uint32Array(TILE_PX);
      fillPaper(px,tileX(k),tileY(k),doc.paperPixel,doc.texture);compositeTile(doc.layers,k,px);
      return {color:straight(px[(a.y&255)*256+(a.x&255)]).slice(0,3)};
    }
    case 'refadd': doc.addRef(new Blob([await readFile(a.path)]));return result();
    case 'refs': return {refs:await Promise.all(doc.refs.map(async r=>[r.id,Buffer.from(await r.data.arrayBuffer()).toString('base64')]))};
    case 'refremove': {const r=doc.refs.find(r=>r.id===a.id);if(r)doc.removeRef(r);return result();}
    case 'recordPreview': {
      // Sample at recording resolution. A 4k painting never allocates a full-frame scratch image per stroke.
      const z=Math.min(1,720/Math.max(doc.w,doc.h)),w=Math.max(1,Math.round(doc.w*z)),h=Math.max(1,Math.round(doc.h*z));
      const first=!recording;
      const out=recording??=new Uint32Array(w*h), tile=new Uint32Array(TILE_PX);
      const paper=doc.paperPixel||0xffffffff;
      if(first){
        out.fill(paper);
        for(const layer of doc.layers)for(const key of layer.tiles.keys())recordedKeys.add(key);
        if(doc.texture)for(let ty=0;ty*256<doc.h;ty++)for(let tx=0;tx*256<doc.w;tx++)recordedKeys.add(ty*65536+tx);
      }
      const patches=[];
      for(const key of recordedKeys){
        const tx=tileX(key),ty=tileY(key);
        fillPaper(tile,tx,ty,paper,doc.texture);compositeTile(doc.layers,key,tile);
        const x0=Math.ceil(tx*256*w/doc.w),y0=Math.ceil(ty*256*h/doc.h);
        const x1=Math.min(w,Math.ceil((tx+1)*256*w/doc.w)),y1=Math.min(h,Math.ceil((ty+1)*256*h/doc.h));
        for(let y=y0;y<y1;y++){
          const row=(Math.floor(y*doc.h/h)&255)*256;
          for(let x=x0;x<x1;x++)out[y*w+x]=tile[row+(Math.floor(x*doc.w/w)&255)];
        }
        if(!first && a.incremental && x1>x0 && y1>y0){
          const block=new Uint32Array((x1-x0)*(y1-y0));
          for(let y=y0;y<y1;y++)block.set(out.subarray(y*w+x0,y*w+x1),(y-y0)*(x1-x0));
          patches.push([x0,y0,x1-x0,y1-y0,deflateSync(Buffer.from(block.buffer),{level:1}).toString('base64')]);
        }
      }
      recordedKeys.clear();
      if(!first && a.incremental)return {w,h,patches};
      return {w,h,pixels:deflateSync(Buffer.from(out.buffer),{level:1}).toString('base64')};
    }
    case 'preview': {
      const t=thumbnail(doc.layers,doc.w,doc.h,doc.paperPixel||0xffffffff,a.side,doc.texture);
      return {w:t.w,h:t.h,pixels:deflateSync(Buffer.from(t.px.buffer)).toString('base64')};
    }
    case 'frame': doc.addFrame(new Blob([Buffer.from(a.jpeg,'base64')]));return {rev:doc.rev,frames:doc.frames.length};
    case 'replay': return {jpeg:Buffer.from(await doc.frames[a.index].arrayBuffer()).toString('base64')};
    case 'import': {
      const image=decodePng(await readFile(a.path)); const {w,h}=doc;
      const px=new Uint32Array(w*h);
      for(let y=0;y<Math.min(h,image.h);y++) px.set(image.px.subarray(y*image.w,y*image.w+Math.min(w,image.w)),y*w);
      const list=[...doc.layers], z=doc.zBetween(list[index],list[index+1]);
      list.splice(++index,0,new Layer({name:a.name,z,tiles:tilesOf(px,w,h)})); doc.setLayers(list);return result(true);
    }
    case 'export': {
      const data=a.type==='psd'?await encodePsd(doc.layers,doc.w,doc.h,doc.paperPixel,doc.texture).arrayBuffer():
        await encodePng(a.type==='jpg'?flatten(doc.layers,doc.w,doc.h,doc.paperPixel||0xffffffff,doc.texture):pixels(),doc.w,doc.h);
      await writeFile(a.path,Buffer.from(data),{flag:'wx'});return {};
    }
    default: throw Error('未知画板操作');
  }
}
for await (const line of createInterface({input:process.stdin,crlfDelay:Infinity})) {
  try {process.stdout.write(JSON.stringify(await dispatch(JSON.parse(line)))+'\n');}
  catch(e){process.stdout.write(JSON.stringify({error:e.message})+'\n');}
}
