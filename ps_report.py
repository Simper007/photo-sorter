#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""HTML-отчёт Photo Sorter: галерея кандидатов на удаление + список для карантина."""

from __future__ import annotations

import hashlib
import html
import json
import os
import shutil
import subprocess
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from ps_analyze import (
    CONFIDENCE_WEIGHT, KIND_LABELS, REASON_LABELS, REASON_ORDER,
    human_size,
)
from ps_i18n import I18N_JS

CSS = """
:root{--bg:#12151a;--panel:#1a1f27;--panel2:#212834;--line:#2d3644;--text:#e8edf5;
--muted:#94a3b8;--accent:#5eead4;--danger:#fb7185;--warn:#fbbf24;--ok:#34d399}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--text);font:14px/1.45 "Segoe UI",Roboto,Arial,sans-serif}
a{color:var(--accent);text-decoration:none}
a:hover{text-decoration:underline}
header{padding:28px 28px 10px;max-width:1500px;margin:0 auto}
h1{margin:0 0 6px;font-size:26px;font-weight:650}
h2{font-size:19px;margin:34px 0 10px}
h3{font-size:15px;margin:22px 0 8px;color:var(--accent)}
.meta{color:var(--muted);font-size:13px;word-break:break-all}
.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(160px,1fr));gap:12px;margin:18px 0}
.card{background:var(--panel);border:1px solid var(--line);border-radius:12px;padding:14px}
.card .v{font-size:22px;font-weight:700;margin-bottom:2px}
.card .l{color:var(--muted);font-size:12px}
main{max-width:1500px;margin:0 auto;padding:0 28px 60px}
section{background:var(--panel);border:1px solid var(--line);border-radius:14px;padding:18px 20px;margin-top:18px}
.note{background:rgba(94,234,212,.07);border-left:3px solid var(--accent);padding:10px 14px;border-radius:8px;margin:12px 0;color:#cbd5e1}
.warnbox{border-left-color:var(--warn);background:rgba(251,191,36,.07)}
code,pre{font-family:Consolas,"Cascadia Mono",monospace;background:#0d1117;border:1px solid var(--line);border-radius:6px}
code{padding:1px 5px;font-size:12.5px}
pre{padding:12px;overflow:auto;font-size:12.5px;color:#cbd5e1}
.toolbar{display:flex;flex-wrap:wrap;gap:8px;align-items:center;position:sticky;top:0;z-index:5;
background:rgba(18,21,26,.95);padding:10px 0;border-bottom:1px solid var(--line);margin-bottom:8px}
button{background:var(--panel2);color:var(--text);border:1px solid var(--line);border-radius:8px;
padding:8px 12px;cursor:pointer;font:inherit}
button:hover{border-color:var(--accent)}
button.primary{background:var(--accent);color:#08211d;border-color:var(--accent);font-weight:650}
.count{margin-left:auto;color:var(--muted)}
.row{display:grid;grid-template-columns:26px 84px minmax(180px,1fr) 108px 92px 88px 92px minmax(90px,130px) 118px;
grid-template-areas:"pick thumb name date size dims conf keep act";
gap:10px;align-items:center;padding:8px 6px;border-bottom:1px solid var(--line)}
.row:hover{background:rgba(255,255,255,.025)}
.c-pick{grid-area:pick}.c-thumb{grid-area:thumb}.c-name{grid-area:name}.c-date{grid-area:date}
.c-size{grid-area:size}.c-dims{grid-area:dims}.c-conf{grid-area:conf}.c-keep{grid-area:keep}
.c-act{grid-area:act}
.c-kind{grid-area:kind}
.row.head{color:var(--muted);font-size:11.5px;text-transform:uppercase;letter-spacing:.04em;
position:sticky;top:57px;background:var(--panel);z-index:4}
.thumb{width:84px;height:64px;object-fit:cover;border-radius:6px;background:#0b0e12;display:block}
.row.top{grid-template-columns:84px minmax(200px,1fr) 110px 100px 100px 140px;
grid-template-areas:"thumb name size dims kind date"}
.row.head.top{position:static;background:transparent}
.ph .noimg{height:130px;display:flex;align-items:center;justify-content:center;color:#475569;font-size:11px}
.fname{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.fname small{display:block;color:var(--muted);font-size:11.5px;overflow:hidden;text-overflow:ellipsis}
.badge{display:inline-block;padding:2px 7px;border-radius:999px;font-size:11px;border:1px solid var(--line);color:var(--muted)}
.badge.high{color:#fecdd3;border-color:#7f1d1d;background:#3f1118}
.badge.medium{color:#fde68a;border-color:#78350f;background:#3a2a0c}
.badge.low{color:#cbd5e1;border-color:#334155;background:#1e293b}
.badge.keep{color:#a7f3d0;border-color:#065f46;background:#052e24}
.cluster{border:1px solid var(--line);border-radius:12px;padding:12px;margin:10px 0;background:var(--panel2)}
.cluster h4{margin:0;font-size:14px;color:var(--text);font-weight:600}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(170px,1fr));gap:10px}
.ph{background:#0b0e12;border:1px solid var(--line);border-radius:9px;overflow:hidden;
transition:border-color .15s,box-shadow .15s}
.ph img{width:100%;height:130px;object-fit:cover;display:block}
.ph .cap{padding:7px 8px 9px;font-size:11.5px;color:var(--muted)}
.ph .cap b{display:block;color:var(--text);font-weight:500;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.ph.keep{border-color:var(--ok);box-shadow:0 0 0 1px rgba(52,211,153,.45)}
.ph.drop{border-color:rgba(251,113,133,.65);box-shadow:0 0 0 1px rgba(251,113,133,.18)}
.ph .cap .reco{display:inline-block;margin-top:4px;font-size:10.5px;color:#fde68a;
border:1px solid #78350f;background:#3a2a0c;border-radius:999px;padding:1px 7px}
.ph .cap .meta-line{display:block;color:var(--muted);font-size:11px;margin-top:2px}
.ph .cap .path-line{display:block;color:#64748b;font-size:10.5px;margin-top:2px;
overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.ph-choice{display:flex;flex-wrap:wrap;gap:6px;margin-top:8px}
.ph-choice button{flex:1 1 30%;padding:5px 4px;font-size:11.5px;border-radius:6px;
background:#12151a;color:var(--muted)}
.ph-choice button:hover{border-color:var(--accent)}
.ph-choice button.active.keep-btn{background:#052e24;border-color:var(--ok);color:#a7f3d0;font-weight:600}
.ph-choice button.active.drop-btn{background:#3f1118;border-color:var(--danger);color:#fecdd3;font-weight:600}
.ph[data-enhanced="1"]{box-shadow:0 0 0 1px #38bdf8,0 0 12px rgba(56,189,248,.18)}
.ph-choice button.enh-btn[data-enhanced="1"]{border-color:#38bdf8;color:#bae6fd}
.card-enh{min-height:0;color:var(--muted)}
.card-enh a{color:#7dd3fc}
.legend{display:flex;gap:8px;flex-wrap:wrap;margin:6px 0 14px}
.chip{font-size:12px;color:var(--muted);border:1px solid var(--line);border-radius:999px;
padding:4px 10px;background:var(--panel2)}
.chip.ok{color:#a7f3d0;border-color:#065f46;background:#052e24}
.chip.bad{color:#fecdd3;border-color:#7f1d1d;background:#3f1118}
.chip.reco{color:#fde68a;border-color:#78350f;background:#3a2a0c}
.group-head{display:flex;gap:10px;align-items:center;justify-content:space-between;
flex-wrap:wrap;margin-bottom:10px}
.group-actions{display:flex;gap:8px;align-items:center;flex-wrap:wrap}
.group-status{font-size:12px;color:var(--warn)}
.group-status.ok{color:var(--ok)}
button.mini{padding:5px 10px;font-size:12px}
button.tiny{padding:5px 9px;font-size:11.5px}
.enh-status{font-size:10.5px;color:var(--muted);margin-top:4px;line-height:1.3}
.enh-status a{color:var(--ok)}
.enh-status.ok{color:var(--ok)}
button.act-enhance{padding:5px 8px;font-size:11.5px;white-space:normal;line-height:1.2}
.save-state{font-size:12px;color:var(--muted);margin-left:4px}
.save-state.ok{color:var(--ok)}
.section-tools{display:flex;flex-wrap:wrap;gap:8px;align-items:center;margin:8px 0 14px;
padding:8px 10px;border:1px solid var(--line);border-radius:9px;background:var(--panel2)}
.section-tools .label{font-size:12px;color:var(--muted);margin-right:2px}
.section-tools .scope-count{margin-left:auto;font-size:12px;color:var(--muted)}
.section-tools .scope-count.has{color:var(--warn)}
.cand-block+.cand-block{margin-top:20px;border-top:1px solid var(--line);padding-top:14px}
.cand-block h3{margin-top:0}
button.danger{border-color:#7f1d1d;color:#fecdd3;background:#3f1118}
button.danger:hover{border-color:var(--danger)}
.bars{display:grid;gap:6px;margin-top:12px}
.bar{display:grid;grid-template-columns:64px 1fr 90px;gap:10px;align-items:center;font-size:12.5px}
.track{height:10px;background:#0b0e12;border-radius:999px;overflow:hidden}
.fill{height:100%;background:linear-gradient(90deg,#2dd4bf,#38bdf8);border-radius:999px}
table{width:100%;border-collapse:collapse;font-size:13px}
th,td{text-align:left;padding:7px 9px;border-bottom:1px solid var(--line);vertical-align:top}
th{color:var(--muted);font-weight:600;font-size:12px}
td.num{text-align:right;white-space:nowrap}
footer{color:var(--muted);font-size:12px;padding:26px 28px;max-width:1500px;margin:0 auto}
.small{font-size:12px;color:var(--muted)}
@media(max-width:980px){
  .toolbar{position:static;background:transparent}
  .row{grid-template-columns:24px 64px minmax(0,1fr) auto;row-gap:3px;align-items:start;
    grid-template-areas:"pick thumb name name" "pick thumb date size" "pick thumb conf keep"}
  .row.head{display:none}
  .c-dims{display:none}
  .c-act{display:none}
  .thumb{width:64px;height:56px}
  .c-keep{max-width:42vw;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
  .row.top{grid-template-columns:64px minmax(0,1fr) auto;
    grid-template-areas:"thumb name name" "thumb size dims" "thumb kind date"}
  .row.top .c-dims{display:block}
  main,header{padding-left:14px;padding-right:14px}
}
"""

JS = """
const PS_LANG = new URLSearchParams(location.search).get('lang') === 'en' ? 'en' : 'ru';
document.documentElement.lang = PS_LANG;
PS_I18N_ENABLED = (PS_LANG === 'en');
function reportTranslate(){
  PS_I18N_ENABLED = (PS_LANG === 'en');
  if(PS_LANG === 'en') psTranslateTree(document.body);
}
function selected(){
  const seen=new Set();
  return [...document.querySelectorAll('input.pick:checked')].map(cb=>({
    path: cb.dataset.path, reason: cb.dataset.reason, size: Number(cb.dataset.size||0)
  })).filter(r=>{
    if(seen.has(r.path)) return false;
    seen.add(r.path); return true;
  });
}
function updateCount(){
  const n=selected().length;
  document.querySelectorAll('.selcount').forEach(el=>{
    el.textContent=psTranslate('Выбрано к карантину: '+n);
  });
  updateScopeCounts();
  scheduleSave();
}
function cardVisual(card){
  const cb=card.querySelector('input.pick');
  if(!cb) return false;
  const drop=cb.checked;
  card.classList.toggle('keep', !drop);
  card.classList.toggle('drop', drop);
  card.querySelectorAll('.keep-btn').forEach(b=>b.classList.toggle('active', !drop));
  card.querySelectorAll('.drop-btn').forEach(b=>b.classList.toggle('active', drop));
  return drop;
}
function updateGroup(id){
  const cluster=document.querySelector('.cluster[data-group="'+id+'"]');
  if(!cluster) return;
  const cards=[...cluster.querySelectorAll('.ph')];
  let drop=0;
  cards.forEach(card=>{ if(cardVisual(card)) drop++; });
  const st=cluster.querySelector('.group-status');
  if(st){
    st.textContent = psTranslate(drop ? 'К удалению: '+drop+' из '+cards.length : 'Вся серия остаётся');
    st.classList.toggle('ok', drop===0);
  }
}
function updateAllGroups(){
  document.querySelectorAll('.cluster').forEach(c=>updateGroup(c.dataset.group));
}
function setCard(el, action){
  const card=el.closest('.ph');
  const cb=card.querySelector('input.pick');
  if(!cb) return;
  cb.checked = action==='drop';
  updateGroup(cb.dataset.group);
  updateCount();
}
function keepAll(id){
  document.querySelectorAll('.cluster[data-group="'+id+'"] input.pick')
    .forEach(cb=>{ cb.checked=false; });
  updateGroup(id);
  updateCount();
}
function deleteAll(id){
  const boxes=[...document.querySelectorAll('.cluster[data-group="'+id+'"] input.pick')];
  if(!boxes.length) return;
  boxes.forEach(cb=>{ cb.checked=true; });
  updateGroup(id);
  updateCount();
}
async function callEnhance(path, mode){
  const res=await fetch('/api/enhance',{method:'POST',
    headers:{'Content-Type':'application/json'},
    body:JSON.stringify({path:path,mode:mode})});
  const text=await res.text();
  let data={};
  try{ data=JSON.parse(text); }catch(e){}
  if(!res.ok) throw new Error((data&&data.error)||text||('HTTP '+res.status));
  return data;
}
function enhLink(url, name){
  const a=document.createElement('a');
  a.href=url; a.target='_blank'; a.rel='noopener'; a.textContent=name;
  return a;
}
function enhUrl(data){
  return data.url || ('/image?path='+encodeURIComponent(data.improved||data.path||''));
}
function setEnhStatus(el, data, noteText){
  if(!el) return;
  el.textContent='';
  el.classList.add('ok');
  el.appendChild(document.createTextNode(psTranslate('Улучшенный снимок сохранён: ')));
  el.appendChild(enhLink(enhUrl(data), data.name));
  if(noteText){
    const note=document.createElement('div');
    note.textContent=psTranslate(noteText);
    el.appendChild(note);
  }
}
function markRowEnhanced(row, data){
  const btn=row.querySelector('.act-enhance');
  const cb=row.querySelector('input.pick');
  row.dataset.enhanced='1';
  if(btn){
    if(!btn.dataset.originalLabel) btn.dataset.originalLabel=btn.dataset.label||btn.textContent;
    btn.textContent=psTranslate('Отменить');
    btn.dataset.enhanced='1';
    btn.disabled=false;
  }
  setEnhStatus(row.querySelector('.enh-status'), data,
    cb&&cb.checked ? 'Оригинал отмечен в карантин.' : 'Улучшенный снимок сохранён; оригинал оставлен.');
}
function resetRowEnhanced(row, note){
  const btn=row.querySelector('.act-enhance');
  delete row.dataset.enhanced;
  if(btn){
    btn.textContent=psTranslate(btn.dataset.originalLabel||btn.dataset.label||'Улучшить');
    delete btn.dataset.enhanced;
    btn.disabled=false;
  }
  const st=row.querySelector('.enh-status');
  if(st){ st.classList.remove('ok'); st.textContent=note?psTranslate(note):''; }
}
function markCardEnhanced(card, data, selectOriginal){
  const btn=card.querySelector('.enh-btn');
  const cb=card.querySelector('input.pick');
  card.dataset.enhanced='1';
  if(btn){ btn.dataset.enhanced='1'; btn.textContent=psTranslate('Отменить'); btn.disabled=false; }
  if(selectOriginal && cb) cb.checked=true;
  setEnhStatus(card.querySelector('.card-enh'), data,
    cb&&cb.checked ? 'Оригинал отмечен в карантин.' : 'Улучшенный снимок сохранён; оригинал оставлен.');
}
function resetCardEnhanced(card, note){
  const btn=card.querySelector('.enh-btn');
  const cb=card.querySelector('input.pick');
  delete card.dataset.enhanced;
  if(btn){ delete btn.dataset.enhanced; btn.textContent=psTranslate('Улучшить'); btn.disabled=false; }
  if(cb) cb.checked=false;
  const st=card.querySelector('.card-enh');
  if(st){ st.classList.remove('ok'); st.textContent=note?psTranslate(note):''; }
  if(cb&&cb.dataset.group) updateGroup(cb.dataset.group);
  updateCount();
}
async function cancelEnhance(cb, onDone){
  try{
    const res=await fetch('/api/enhance/cancel',{method:'POST',
      headers:{'Content-Type':'application/json'},body:JSON.stringify({path:cb.dataset.path})});
    const text=await res.text();
    let data={}; try{ data=JSON.parse(text); }catch(e){}
    if(!res.ok) throw new Error((data&&data.error)||text||('HTTP '+res.status));
    if(onDone) onDone();
  }catch(e){
    alert(psTranslate('Не удалось отменить улучшение:')+' '+e.message);
  }
}
async function enhanceRow(btn, mode){
  const row=btn.closest('.row');
  const cb=row&&row.querySelector('input.pick');
  const status=row&&row.querySelector('.enh-status');
  if(!cb||!status) return;
  if(row.dataset.enhanced==='1'){
    cancelEnhance(cb, ()=>{
      resetRowEnhanced(row,'Оригинал оставлен.');
      cb.checked=false;
      if(cb.dataset.group) updateGroup(cb.dataset.group);
      updateCount();
    });
    return;
  }
  const old=btn.textContent;
  btn.disabled=true; btn.textContent=psTranslate('Улучшаю…');
  status.classList.remove('ok'); status.textContent='';
  try{
    const data=await callEnhance(cb.dataset.path, mode);
    cb.checked=true;
    if(cb.dataset.group) updateGroup(cb.dataset.group);
    updateCount();
    markRowEnhanced(row, data);
  }catch(e){
    btn.disabled=false; btn.textContent=old;
    status.textContent=psTranslate('Не удалось: ')+e.message;
  }
}
async function enhanceCard(btn){
  const card=btn.closest('.ph');
  const cb=card&&card.querySelector('input.pick');
  if(!cb) return;
  if(card.dataset.enhanced==='1'){
    cancelEnhance(cb, ()=>resetCardEnhanced(card,'Оригинал оставлен.'));
    return;
  }
  const old=btn.textContent;
  btn.disabled=true; btn.textContent=psTranslate('Улучшаю…');
  try{
    const data=await callEnhance(cb.dataset.path, btn.dataset.mode||'auto');
    markCardEnhanced(card, data, true);
    if(cb.dataset.group) updateGroup(cb.dataset.group);
    updateCount();
  }catch(e){
    btn.disabled=false; btn.textContent=old;
    const st=card.querySelector('.card-enh');
    if(st) st.textContent=psTranslate('Не удалось: ')+e.message;
  }
}
async function autoCorrectGroup(gid){
  const cluster=document.querySelector('.cluster[data-group="'+gid+'"]');
  if(!cluster) return;
  const cards=[...cluster.querySelectorAll('.ph')];
  const btn=cluster.querySelector('.autocorrect-btn');
  if(!cards.length||!btn) return;
  const old=btn.textContent;
  btn.disabled=true;
  let done=0, failed=0;
  for(const card of cards){
    const cb=card.querySelector('input.pick');
    if(!cb) continue;
    if(card.dataset.enhanced==='1'){ done++; continue; }
    btn.textContent=psTranslate('Улучшаю…')+' '+done+'/'+cards.length;
    try{
      const data=await callEnhance(cb.dataset.path, 'auto');
      markCardEnhanced(card, data, false);
      done++;
    }catch(e){ failed++; }
  }
  btn.textContent=psTranslate('Улучшено')+(failed?(' ('+failed+')'):'');
  btn.disabled=false;
  updateCount();
  const info=cluster.querySelector('.group-enh');
  if(info){
    info.textContent=psTranslate('Улучшено кадров:')+' '+done+
      (failed?(' · '+psTranslate('ошибок:')+' '+failed):'');
  }
}
async function loadEnhancements(){
  try{
    const res=await fetch('/api/enhancements',{cache:'no-store'});
    if(!res.ok) return;
    const data=await res.json();
    const byPath=new Map();
    document.querySelectorAll('input.pick').forEach(cb=>byPath.set(normPath(cb.dataset.path),cb));
    (data.items||[]).forEach(item=>{
      const cb=byPath.get(normPath(item.source));
      if(!cb) return;
      const row=cb.closest('.row');
      if(row){ markRowEnhanced(row,item); return; }
      const card=cb.closest('.ph');
      if(card) markCardEnhanced(card,item,false);
    });
  }catch(e){ /* отчёт открыт без приложения */ }
}
function download(name, text, type){
  const blob=new Blob([text],{type:type||'text/plain;charset=utf-8'});
  const a=document.createElement('a');
  a.href=URL.createObjectURL(blob); a.download=name; a.click();
  setTimeout(()=>URL.revokeObjectURL(a.href), 4000);
}
function csvCell(v){ v=String(v==null?'':v); return '"'+v.replace(/"/g,'""')+'"'; }
function exportTxt(){
  const rows=selected();
  if(!rows.length){ alert(psTranslate('Ничего не выбрано')); return; }
  download('delete_list.txt', rows.map(r=>r.path).join('\\n'));
}
function exportCsv(){
  const rows=selected();
  if(!rows.length){ alert(psTranslate('Ничего не выбрано')); return; }
  const head=['path','reason','size_bytes'];
  const body=rows.map(r=>[r.path,r.reason,r.size].map(csvCell).join(','));
  download('delete_list.csv','\\ufeff'+head.map(csvCell).join(',')+'\\n'+body.join('\\n'),'text/csv;charset=utf-8');
}
function scopeBoxes(root){ return root ? [...root.querySelectorAll('input.pick')] : []; }
function applyMode(boxes, mode){
  boxes.forEach(cb=>{
    const best = cb.dataset.best==='1';
    if(mode==='none') cb.checked=false;
    else if(mode==='all'){ if(!best) cb.checked=true; }
    else if(mode==='high'){ if(!best) cb.checked=cb.dataset.conf==='high'; }
    else if(mode==='invert'){ if(!best) cb.checked=!cb.checked; }
  });
}
function setScope(el, mode){
  const root=el.closest('[data-scope-root]');
  applyMode(scopeBoxes(root), mode);
  updateAllGroups();
  updateCount();
}
function updateScopeCounts(){
  document.querySelectorAll('[data-scope-root]').forEach(root=>{
    const boxes=scopeBoxes(root);
    const n=boxes.filter(x=>x.checked).length;
    root.querySelectorAll('.scope-count').forEach(el=>{
      el.textContent = psTranslate(n ? ('К удалению: '+n+' из '+boxes.length) : 'Ничего не выбрано');
      el.classList.toggle('has', n>0);
    });
  });
}
function setAll(mode){
  applyMode([...document.querySelectorAll('input.pick')], mode);
  updateAllGroups();
  updateCount();
}
async function sendToQuarantine(){
  const rows=selected();
  if(!rows.length){ alert(psTranslate('Ничего не выбрано')); return; }
  try{
    const res=await fetch('/api/selection',{method:'POST',
      headers:{'Content-Type':'application/json'},
      body:JSON.stringify({rows,report_dir:PS_REPORT_DIR})});
    if(!res.ok) throw new Error(await res.text());
    const data=await res.json();
    if(window.parent!==window){
      window.parent.postMessage({type:'ps-selection',count:data.count,
        bytes:data.bytes,rev:data.rev},'*');
    }else{
      alert(psTranslate('Выбор передан в Photo Sorter: '+data.count+' файл(ов).'));
    }
  }catch(err){
    download('delete_list.txt', rows.map(r=>r.path).join('\\n'));
    alert(psTranslate('Локальный сервер недоступен — скачан delete_list.txt.')+'\\n\\n'+err);
  }
}
function rewriteLocalMedia(){
  if(location.protocol!=='http:'&&location.protocol!=='https:') return;
  const toHttp=(href)=>{
    try{
      const u=new URL(href);
      const p=decodeURIComponent(u.pathname).replace(/^\\//,'');
      return '/image?path='+encodeURIComponent(p);
    }catch(e){ return null; }
  };
  document.querySelectorAll('img[src^="file:"]').forEach(img=>{
    const http=toHttp(img.src); if(http) img.src=http;
  });
  const IMG_RE=/\\.(jpe?g|jpe|png|gif|bmp|webp|tiff?|heic|heif|avif|jxl)$/i;
  document.querySelectorAll('a[href^="file:"]').forEach(a=>{
    let pathname='';
    try{ pathname=decodeURIComponent(new URL(a.href).pathname); }catch(e){ return; }
    if(!IMG_RE.test(pathname)) return;
    const http=toHttp(a.href);
    if(http){ a.href=http; a.target='_blank'; a.rel='noopener'; }
  });
}
const PS_REPORT_DIR=(document.body&&document.body.dataset.reportDir)||'';
function normPath(p){
  return String(p||'').replace(/\\//g,'\\\\').replace(/\\\\+/g,'\\\\').trim().toLowerCase();
}
function setSaveState(text, ok){
  const el=document.getElementById('saveState');
  if(!el) return;
  el.textContent=psTranslate(text);
  el.classList.toggle('ok', !!ok);
}
let saveTimer=null, progressReady=false, savePending=false;
function scheduleSave(){
  if(location.protocol!=='http:'&&location.protocol!=='https:') return;
  if(!progressReady){ savePending=true; return; }
  clearTimeout(saveTimer);
  saveTimer=setTimeout(saveSelection, 650);
}
async function saveSelection(){
  const rows=selected();
  try{
    const res=await fetch('/api/selection',{method:'POST',
      headers:{'Content-Type':'application/json'},
      body:JSON.stringify({rows:rows,report_dir:PS_REPORT_DIR})});
    if(!res.ok) throw new Error(await res.text());
    const data=await res.json();
    setSaveState('Прогресс сохранён: '+data.count+' файл(ов)', true);
    if(window.parent!==window){
      window.parent.postMessage({type:'ps-progress',count:data.count,
        bytes:data.bytes,rev:data.rev},'*');
    }
  }catch(e){
    setSaveState('Не удалось сохранить прогресс', false);
  }
}
async function restoreSelection(){
  if(location.protocol!=='http:'&&location.protocol!=='https:'){
    progressReady=true; return;
  }
  try{
    const res=await fetch('/api/selection',{cache:'no-store'});
    if(!res.ok) throw new Error('нет сохранения');
    const data=await res.json();
    if(normPath(data.report_dir)!==normPath(PS_REPORT_DIR)){
      progressReady=true; return;
    }
    const wanted=new Set((data.rows||[]).map(r=>normPath(r.path)));
    let n=0;
    document.querySelectorAll('input.pick').forEach(cb=>{
      const on=wanted.has(normPath(cb.dataset.path));
      cb.checked=on;
      if(on) n++;
    });
    updateAllGroups(); updateCount();
    if(n) setSaveState('Восстановлено отметок: '+n, true);
  }catch(e){
    /* отчёт открыт без приложения — просто не сохраняем */
  }finally{
    progressReady=true;
    if(savePending){
      savePending=false;
      scheduleSave();
    }
  }
}
function parsePathLine(line){
  line=String(line||'').trim();
  if(!line) return '';
  if(line[0]==='"'){
    const end=line.indexOf('"',1);
    if(end>0) return line.slice(1,end).trim();
  }
  if(line.includes(',')&&!/^[A-Za-z]:[\\\\/]/.test(line)){
    return line.split(',')[0].trim();
  }
  return line;
}
async function loadTxtList(input){
  const file=input.files&&input.files[0];
  if(!file) return;
  try{
    const text=await file.text();
    const wanted=new Set();
    text.split(/\\r?\\n/).forEach(line=>{
      const p=parsePathLine(line);
      if(p&&p[0]!=='#') wanted.add(normPath(p));
    });
    let n=0;
    document.querySelectorAll('input.pick').forEach(cb=>{
      if(wanted.has(normPath(cb.dataset.path))){ cb.checked=true; n++; }
    });
    updateAllGroups(); updateCount(); scheduleSave();
    const missing=wanted.size-n;
    setSaveState('Загружено из файла: '+n+' отметок'+
      (missing>0?(' · не найдено в отчёте: '+missing):''), true);
  }catch(e){
    alert(psTranslate('Не удалось прочитать файл: ')+e);
  }finally{
    input.value='';
  }
}
document.addEventListener('change',e=>{
  if(!e.target.classList.contains('pick')) return;
  if(e.target.dataset.group) updateGroup(e.target.dataset.group);
  updateCount();
});
document.addEventListener('DOMContentLoaded',()=>{
  updateAllGroups(); updateCount(); rewriteLocalMedia();
  const fileInput=document.getElementById('loadList');
  if(fileInput) fileInput.addEventListener('change',()=>loadTxtList(fileInput));
  reportTranslate();
  restoreSelection().then(()=>loadEnhancements());
});
"""


def _ffmpeg_exe() -> str | None:
    exe = shutil.which("ffmpeg")
    if exe:
        return exe
    try:
        import imageio_ffmpeg
        return imageio_ffmpeg.get_ffmpeg_exe()
    except Exception:
        return None


def _video_placeholder(dest: Path, max_px: int) -> bool:
    try:
        from PIL import Image, ImageDraw
        width = max(160, int(max_px))
        height = max(120, int(width * 0.75))
        img = Image.new("RGB", (width, height), (13, 17, 23))
        draw = ImageDraw.Draw(img)
        # рамка «плёнки»
        draw.rectangle((6, 6, width - 7, height - 7), outline=(45, 54, 68), width=2)
        cx, cy = width // 2, height // 2 - 6
        size = max(22, width // 7)
        draw.polygon([(cx - size // 2, cy - size),
                      (cx - size // 2, cy + size),
                      (cx + size, cy)], fill=(94, 234, 212))
        draw.text((12, height - 26), "VIDEO", fill=(148, 163, 184))
        img.save(dest, "JPEG", quality=85, optimize=True)
        return True
    except Exception:
        return False


def _video_thumb(rec: dict, thumbs: Path, max_px: int):
    src = Path(rec["path"])
    name = hashlib.sha1(
        f"{rec['path']}|{rec.get('size')}|{rec.get('mtime')}".encode("utf-8", "ignore")
    ).hexdigest()[:20] + ".jpg"
    dest = thumbs / name
    if dest.is_file():
        return rec["path"], f"thumbs/{name}"
    exe = _ffmpeg_exe()
    if exe:
        for ss in ("1", "0", "3"):
            try:
                subprocess.run(
                    [exe, "-hide_banner", "-loglevel", "error", "-ss", ss,
                     "-i", str(src), "-frames:v", "1",
                     "-vf", f"scale={max_px}:-2", "-y", str(dest)],
                    timeout=30,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
            except Exception:
                pass
            if dest.is_file() and dest.stat().st_size > 0:
                return rec["path"], f"thumbs/{name}"
        try:
            dest.unlink()
        except OSError:
            pass
    if _video_placeholder(dest, max_px):
        return rec["path"], f"thumbs/{name}"
    return None


def _thumb_map(records: list[dict], report_dir: Path, max_px: int,
               progress=None, jobs: int = 4) -> dict[str, str]:
    """Создаёт миниатюры параллельно и возвращает path -> относительный URI."""
    if max_px <= 0:
        return {}
    try:
        from PIL import Image, ImageOps
    except Exception:
        return {}
    thumbs = report_dir / "thumbs"
    thumbs.mkdir(parents=True, exist_ok=True)
    result: dict[str, str] = {}
    eligible = [r for r in records if r.get("status") == "ok" and r.get("width")]
    videos = [r for r in records if r.get("kind") == "video" and r.get("status") == "ok"]
    total = len(eligible) + len(videos)

    def make_one(rec: dict):
        try:
            name = hashlib.sha1(
                f"{rec['path']}|{rec.get('size')}|{rec.get('mtime')}".encode("utf-8", "ignore")
            ).hexdigest()[:20] + ".jpg"
            dest = thumbs / name
            if not dest.exists():
                with Image.open(rec["path"]) as im:
                    img = ImageOps.exif_transpose(im).convert("RGB")
                    img.thumbnail((max_px, max_px), Image.Resampling.LANCZOS)
                    img.save(dest, "JPEG", quality=82, optimize=True)
            return rec["path"], f"thumbs/{name}"
        except Exception:
            return None

    workers = max(1, min(int(jobs or min(4, os.cpu_count() or 4)), 6))
    done = 0
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = [pool.submit(make_one, rec) for rec in eligible]
        for future in futures:
            item = future.result()
            if item:
                result[item[0]] = item[1]
            done += 1
            if progress:
                progress(done, total)
    if videos:
        with ThreadPoolExecutor(max_workers=max(1, min(3, workers))) as pool:
            futures = [pool.submit(_video_thumb, rec, thumbs, max_px) for rec in videos]
            for future in futures:
                item = future.result()
                if item:
                    result[item[0]] = item[1]
                done += 1
                if progress:
                    progress(done, total)
    return result


def _src(rec: dict | None, thumbs: dict[str, str]) -> str | None:
    if not rec:
        return None
    if rec["path"] in thumbs:
        return thumbs[rec["path"]]
    if rec.get("status") != "ok" or not rec.get("width"):
        return None
    try:
        return Path(rec["path"]).as_uri()
    except Exception:
        return None


def _img_tag(rec, thumbs, cls="thumb") -> str:
    src = _src(rec, thumbs)
    if not src:
        return f'<div class="{cls} empty">нет превью</div>'
    return f'<img class="{cls}" loading="lazy" src="{html.escape(src)}" alt="">'


def _fmt_date(value) -> str:
    if not value:
        return "—"
    return str(value)[:16].replace("T", " ")


def _fmt_dims(rec) -> str:
    w, h = rec.get("width"), rec.get("height")
    return f"{w}×{h}" if w and h else "—"


def _files_word(n: int) -> str:
    n10, n100 = n % 10, n % 100
    if n10 == 1 and n100 != 11:
        return "файл"
    if n10 in (2, 3, 4) and not 12 <= n100 <= 14:
        return "файла"
    return "файлов"


def _top_files(records: list[dict], thumbs: dict[str, str], limit: int = 30) -> str:
    items = sorted(records, key=lambda r: r.get("size") or 0, reverse=True)[:limit]
    rows = []
    for rec in items:
        rows.append(
            '<div class="row top">'
            f'<div class="c-thumb">{_img_tag(rec, thumbs)}</div>'
            f'<div class="fname c-name"><a href="{html.escape(Path(rec["path"]).as_uri())}">'
            f'{html.escape(rec["name"])}</a><small>{html.escape(rec.get("rel") or "")}</small></div>'
            f'<div class="num c-size">{human_size(rec.get("size"))}</div>'
            f'<div class="num c-dims">{_fmt_dims(rec)}</div>'
            f'<div class="c-kind">{KIND_LABELS.get(rec.get("kind"), rec.get("kind"))}</div>'
            f'<div class="c-date">{_fmt_date(rec.get("date"))}</div></div>'
        )
    return "".join(rows)


def build_report(root: Path, records: list[dict], analysis: dict, summary: dict,
                 args, thumbs: dict[str, str]) -> str:
    rec_by_path = {r["path"]: r for r in records}
    suggestions = analysis["suggestions"]
    by_reason: dict[str, list[dict]] = defaultdict(list)
    for s in suggestions:
        by_reason[s["reason"]].append(s)

    saved_total = summary["savings"]
    cards = [
        (summary["total"], "файлов просканировано"),
        (human_size(summary["bytes"]), "общий объём"),
        (summary["dup_groups"], "групп дублей/серий"),
        (summary["dup_extra"], "лишних копий"),
        (len(suggestions), "кандидатов на удаление"),
        (human_size(saved_total), "можно освободить"),
    ]
    cards_html = "".join(
        f'<div class="card"><div class="v">{html.escape(str(v))}</div><div class="l">{html.escape(l)}</div></div>'
        for v, l in cards
    )

    years = summary["by_year"]
    max_year = max(years.values()) if years else 1
    bars = []
    for year, count in years.items():
        pct = int(count / max_year * 100)
        bars.append(
            f'<div class="bar"><span>{year}</span><div class="track">'
            f'<div class="fill" style="width:{pct}%"></div></div>'
            f'<span class="small">{count} шт. · {human_size(sum((r.get("size") or 0) for r in records if r.get("year") == year))}</span></div>'
        )
    years_html = "".join(bars) if bars else '<p class="small">Даты не найдены.</p>'

    # Кандидаты по причинам (дубли и серии вынесены в первый раздел)
    best_paths = set(analysis.get("keep_paths") or [g["best"] for g in analysis["groups"]])
    group_reasons = {"exact_duplicate", "near_duplicate"}
    cand_html = []
    for reason in REASON_ORDER:
        if reason in group_reasons:
            continue
        items = [i for i in by_reason.get(reason, []) if i["path"] not in best_paths]
        if not items:
            continue
        size_sum = sum(i["size"] for i in items)
        cand_html.append(
            f'<div class="cand-block" data-scope-root data-reason="{reason}">'
            f'<div class="section-tools">'
            f'<span class="label">{html.escape(REASON_LABELS[reason])}:</span>'
            f'<button type="button" class="tiny" onclick="setScope(this,\'all\')" '
            f'title="Отметить всех кандидатов этого раздела">Выбрать всё</button>'
            f'<button type="button" class="tiny" onclick="setScope(this,\'high\')" '
            f'title="Отметить только надёжных кандидатов этого раздела">Выбрать надёжные</button>'
            f'<button type="button" class="tiny" onclick="setScope(this,\'invert\')" '
            f'title="Инвертировать выбор в этом разделе">Инвертировать</button>'
            f'<button type="button" class="tiny" onclick="setScope(this,\'none\')" '
            f'title="Снять все отметки в этом разделе">Снять всё</button>'
            f'<span class="scope-count">Ничего не выбрано</span>'
            f'</div>'
            f'<h3 id="r-{reason}">{html.escape(REASON_LABELS[reason])} '
            f'<span class="small">— {len(items)} шт. · {human_size(size_sum)}</span></h3>'
        )
        cand_html.append(
            '<div class="row head"><div class="c-pick"></div><div class="c-thumb">Превью</div>'
            '<div class="c-name">Файл</div><div class="c-date">Дата</div>'
            '<div class="c-size">Размер</div><div class="c-dims">Размер кадра</div>'
            '<div class="c-conf">Надёжность</div><div class="c-keep">Оставить вместо него</div>'
            '<div class="c-act">Улучшение</div></div>'
        )
        for item in items:
            src = _src(rec_by_path.get(item["path"]), thumbs)
            link = html.escape(Path(item["path"]).as_uri()) if item.get("path") else "#"
            thumb_html = (
                f'<img class="thumb" loading="lazy" src="{html.escape(src)}" alt="">'
                if src else '<div class="thumb empty">нет</div>'
            )
            action_html = '<div class="c-act"></div>'
            if item["reason"] in ("blurry", "dark", "overexposed"):
                mode = "sharpen" if item["reason"] == "blurry" else item["reason"]
                label = {"sharpen": "Улучшить", "dark": "Осветлить",
                         "overexposed": "Исправить"}[mode]
                action_html = (
                    f'<div class="c-act"><button type="button" class="act-enhance" '
                    f'data-label="{label}" onclick="enhanceRow(this,\'{mode}\')" '
                    f'title="Создать улучшенную копию, оригинал отметить в карантин">'
                    f'{label}</button><div class="enh-status"></div></div>'
                )
            cand_html.append(
                '<div class="row">'
                f'<input type="checkbox" class="pick c-pick" data-path="{html.escape(item["path"], quote=True)}" '
                f'data-reason="{item["reason"]}" data-conf="{item["confidence"]}" data-size="{item["size"]}">'
                f'<div class="c-thumb">{thumb_html}</div>'
                f'<div class="fname c-name"><a href="{link}">{html.escape(item["name"])}</a>'
                f'<small>{html.escape(item.get("rel") or "")}</small></div>'
                f'<div class="c-date">{_fmt_date(item.get("date"))}</div>'
                f'<div class="num c-size">{human_size(item["size"])}</div>'
                f'<div class="c-dims">{_fmt_dims(item)}</div>'
                f'<div class="c-conf"><span class="badge {item["confidence"]}">{item["confidence"]}</span></div>'
                f'<div class="small c-keep">{html.escape(item.get("keep_name") or "—")}</div>'
                f'{action_html}'
                '</div>'
            )
        cand_html.append('</div>')
    candidates_html = "".join(cand_html) or '<p class="small">Других кандидатов не найдено — отличный архив.</p>'

    # Группы дублей и серий — первый и главный раздел отчёта
    sug_by_path = {s["path"]: s for s in suggestions}
    groups_sorted = sorted(
        analysis["groups"], key=lambda g: (-len(g["members"]), g["id"])
    )
    cluster_html = []
    for group in groups_sorted[:800]:
        members = [rec_by_path[p] for p in group["members"] if p in rec_by_path]
        if not members:
            continue
        gid = group["id"]
        reason = group["reason"]
        best_path = group["best"]
        total_size = sum(r.get("size") or 0 for r in members)
        drop_count = sum(1 for r in members if r["path"] != best_path)
        cards_in = []
        for rec in members:
            path = rec["path"]
            is_best = path == best_path
            suggestion = sug_by_path.get(path)
            confidence = suggestion["confidence"] if suggestion else (
                "high" if reason == "exact_duplicate" else "medium")
            src = _src(rec, thumbs)
            preview = (
                f'<img loading="lazy" src="{html.escape(src)}" alt="">'
                if src else '<div class="noimg">нет превью</div>'
            )
            checked = "" if is_best else " checked"
            reco = ('<span class="reco">рекомендуем оставить</span>'
                    if is_best else "")
            rel = rec.get("rel") or rec["name"]
            path_line = ""
            if rel != rec["name"]:
                path_line = (f'<span class="path-line" title="{html.escape(rel, quote=True)}">'
                             f'{html.escape(rel)}</span>')
            cards_in.append(
                f'<div class="ph {"keep" if is_best else "drop"}" '
                f'data-group="{gid}" data-path="{html.escape(path, quote=True)}" '
                f'data-best="{1 if is_best else 0}">'
                f'<a href="{html.escape(Path(path).as_uri())}">{preview}</a>'
                f'<div class="cap">'
                f'<b title="{html.escape(rec["name"], quote=True)}">{html.escape(rec["name"])}</b>'
                f'<span class="meta-line">{_fmt_date(rec.get("date"))} · '
                f'{human_size(rec.get("size"))} · {_fmt_dims(rec)}</span>'
                f'{path_line}'
                f'{reco}'
                f'<div class="ph-choice">'
                f'<button type="button" class="keep-btn {"active" if is_best else ""}" '
                f'onclick="setCard(this,\'keep\')">Оставить</button>'
                f'<button type="button" class="drop-btn {"" if is_best else "active"}" '
                f'onclick="setCard(this,\'drop\')">Удалить</button>'
                f'<button type="button" class="enh-btn" data-mode="auto" '
                f'data-label="Улучшить" onclick="enhanceCard(this)">Улучшить</button>'
                f'</div>'
                f'<div class="card-enh small"></div>'
                f'<input type="checkbox" class="pick group-pick" hidden '
                f'data-path="{html.escape(path, quote=True)}" data-reason="{reason}" '
                f'data-conf="{confidence}" data-size="{int(rec.get("size") or 0)}" '
                f'data-group="{gid}" data-best="{1 if is_best else 0}"{checked}>'
                f'</div></div>'
            )
        status = ("Вся серия остаётся" if drop_count == 0
                  else f"К удалению: {drop_count} из {len(members)}")
        cluster_html.append(
            f'<div class="cluster" data-group="{gid}">'
            f'<div class="group-head"><h4>{html.escape(gid)} · '
            f'<span class="g-reason">{html.escape(REASON_LABELS.get(reason, reason))}</span> '
            f'<span class="small">— {len(members)} {_files_word(len(members))} · {human_size(total_size)}</span></h4>'
            f'<div class="group-actions">'
            f'<span class="group-status{" ok" if drop_count == 0 else ""}">{status}</span>'
            f'<button type="button" class="mini autocorrect-btn" onclick="autoCorrectGroup(\'{gid}\')" '
            f'title="Создать улучшенные копии для всех кадров серии; выбор оригинала или улучшенного — под каждым кадром">Улучшить все</button>'
            f'<span class="group-enh small"></span>'
            f'<button type="button" class="mini" onclick="keepAll(\'{gid}\')" '
            f'title="Оставить все кадры этой серии">Оставить все</button>'
            f'<button type="button" class="mini danger" onclick="deleteAll(\'{gid}\')" '
            f'title="Пометить на удаление все кадры серии, включая рекомендованный">Удалить все</button>'
            f'</div></div>'
            f'<div class="grid">{"".join(cards_in)}</div></div>'
        )
    clusters_html = "".join(cluster_html) or '<p class="small">Дублей и серий не найдено.</p>'

    # Категории
    cat_rows = []
    for kind, label in KIND_LABELS.items():
        items = [r for r in records if r.get("kind") == kind]
        cat_rows.append(
            f"<tr><td>{label}</td><td class=num>{len(items)}</td>"
            f"<td class=num>{human_size(sum(r.get('size') or 0 for r in items))}</td></tr>"
        )
    src_rows = []
    src_labels = {"exif": "EXIF (дата съёмки)", "filename": "Имя файла", "file": "Дата изменения файла"}
    for src, count in summary["by_source"].items():
        src_rows.append(
            f"<tr><td>{html.escape(src_labels.get(src, str(src)))}</td><td class=num>{count}</td></tr>"
        )

    no_date = summary["by_source"].get("file", 0)
    no_date_note = ""
    if no_date:
        no_date_note = (
            '<div class="note warnbox">У части файлов нет EXIF и даты в имени — использована дата '
            f'изменения файла ({no_date} шт.). Она может совпадать с датой копирования, поэтому такие '
            'снимки стоит проверить вручную.</div>'
        )

    video_records = sorted(
        [r for r in records if r.get("kind") == "video"],
        key=lambda r: r.get("size") or 0,
        reverse=True,
    )
    large_records = [r for r in records if r.get("kind") != "video"]
    video_section = ""
    if video_records:
        video_section = (
            '<section><h2 style="margin-top:0">Видео файлы '
            f'<span class="small">— {len(video_records)} шт. · '
            f'{human_size(sum(r.get("size") or 0 for r in video_records))}</span></h2>'
            '<div class="row head top"><div class="c-thumb">Превью</div>'
            '<div class="c-name">Файл</div><div class="c-size">Размер</div>'
            '<div class="c-dims">Кадр</div><div class="c-kind">Тип</div>'
            '<div class="c-date">Дата</div></div>'
            f'{_top_files(video_records, thumbs, limit=1000)}</section>'
        )

    out_dir_note = str(args.out)
    title = f"Разбор фотоархива — {root}"
    doc = f"""<!doctype html>
<html lang="ru"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{html.escape(title)}</title><style>{CSS}</style></head>
<body data-report-dir="{html.escape(str(args.out), quote=True)}">
<header>
  <h1>Разбор фотоархива</h1>
  <div class="meta">Источник: {html.escape(str(root))}<br>
  Отчёт создан: {html.escape(__import__("datetime").datetime.now().strftime("%d.%m.%Y %H:%M"))} ·
  Photo Sorter {html.escape(getattr(args, "version", ""))}<br>
  Диапазон дат: {_fmt_date(summary.get("date_min"))} — {_fmt_date(summary.get("date_max"))}</div>
  <div class="cards">{cards_html}</div>
</header>
<main>
<div class="toolbar">
  <button class="primary" onclick="sendToQuarantine()" title="Передать отмеченные файлы в раздел «Карантин» приложения">Передать выбор в карантин</button>
  <button onclick="exportTxt()" title="Скачать список путей для командной строки">Скачать список (TXT)</button>
  <button onclick="document.getElementById('loadList').click()" title="Отметить фотографии из сохранённого ранее TXT/CSV">Загрузить список (TXT)</button>
  <input type="file" id="loadList" accept=".txt,.csv,text/plain" hidden>
  <button onclick="exportCsv()">Скачать CSV</button>
  <span class="save-state" id="saveState">Прогресс сохраняется автоматически</span>
  <span class="count selcount">Выбрано к карантину: 0</span>
</div>
<section id="groups" data-scope-root>
  <h2 style="margin-top:0">Группы дублей и серий</h2>
  <div class="legend">
    <span class="chip ok">зелёная рамка — файл остаётся</span>
    <span class="chip bad">красная рамка — попадёт в карантин</span>
    <span class="chip reco">жёлтый бейдж «рекомендуем» — выбор скрипта</span>
  </div>
  <div class="note">Здесь собраны похожие кадры. Скрипт предлагает оставить лучший,
  но вы можете нажать «Оставить» на любом другом кадре или на всей серии сразу.
  Кнопка «Удалить» только помечает файл: он попадёт в карантин, и его можно будет вернуть.</div>
  <div class="section-tools">
    <span class="label">Все группы:</span>
    <button type="button" class="tiny" onclick="setScope(this,'all')" title="Отметить все кадры, кроме рекомендованных к сохранению">Выбрать всё</button>
    <button type="button" class="tiny" onclick="setScope(this,'high')" title="Отметить надёжных кандидатов, кроме рекомендованных кадров">Выбрать надёжные</button>
    <button type="button" class="tiny" onclick="setScope(this,'invert')" title="Инвертировать выбор, не затрагивая рекомендованные кадры">Инвертировать</button>
    <button type="button" class="tiny" onclick="setScope(this,'none')">Снять всё</button>
    <span class="scope-count">Ничего не выбрано</span>
  </div>
  {clusters_html}
</section>
<section id="candidates">
  <h2 style="margin-top:0">Другие кандидаты на удаление</h2>
  <div class="small">Дубли и серии показаны выше, в первом разделе. Здесь — размытые,
  тёмные и повреждённые файлы, старые скриншоты и превью. «Надёжность» — уверенность
  эвристики, а не оценка ценности снимка. У каждого раздела свои кнопки выбора.</div>
  {candidates_html}
</section>
<section>
  <h2 style="margin-top:0">Распределение по годам</h2>
  <div class="bars">{years_html}</div>
  {no_date_note}
</section>
<section>
  <h2 style="margin-top:0">Как перенести выбранное в карантин</h2>
  <ol>
    <li>Отметьте лишнее кнопками «Удалить» в группах и галочками в списке кандидатов.
    Кнопки «Выбрать всё / Выбрать надёжные / Инвертировать / Снять всё» работают
    отдельно в каждом разделе и не затрагивают рекомендованные кадры.</li>
    <li>Нажмите «Передать выбор в карантин» в верхней панели. Если отчёт открыт
    отдельным файлом без приложения, скачайте список (TXT) и укажите его в шаге 3.</li>
    <li>В разделе «Карантин» проверьте, что попадёт, и нажмите «Перенести в карантин».</li>
    <li>Вернуть файлы можно в разделе «Отмена» по манифесту операции.</li>
  </ol>
  <div class="note">Скрипт <b>ничего не удаляет сам</b>: выбранное только переносится
  в отдельную папку карантина. Окончательно удаляйте её вручную и только после проверки.</div>
  <div class="small">Для запуска без интерфейса:
  <code>python photo_sorter.py quarantine --report-dir "{html.escape(out_dir_note)}" --dest "D:\\Фото_карантин" --list delete_list.txt --apply</code></div>
</section>
<section>
  <h2 style="margin-top:0">Самые большие фото и документы (стоит глянуть вручную)</h2>
  <div class="row head top"><div class="c-thumb">Превью</div><div class="c-name">Файл</div>
  <div class="c-size">Размер</div><div class="c-dims">Кадр</div>
  <div class="c-kind">Тип</div><div class="c-date">Дата</div></div>
  {_top_files(large_records, thumbs)}
</section>
{video_section}
<section>
  <h2 style="margin-top:0">Категории и источники дат</h2>
  <div class="bars" style="grid-template-columns:1fr 1fr;gap:24px">
    <table><tr><th>Категория</th><th>Файлов</th><th>Объём</th></tr>{"".join(cat_rows)}</table>
    <table><tr><th>Откуда взята дата</th><th>Файлов</th></tr>{"".join(src_rows)}</table>
  </div>
  <div class="small" style="margin-top:10px">Файлов без даты (попали в NoDate): {summary["by_source"].get("file", 0)}.
  Повреждённых: {summary["by_status"].get("corrupted", 0)}.
  Без поддержки формата: {summary["by_status"].get("unsupported", 0)}.</div>
</section>
</main>
<footer>Photo Sorter · отчёт можно открыть в любом браузере. При запуске через приложение
изображения и превью отдаёт локальный сервер; при открытии файла напрямую — браузер.</footer>
<script>{I18N_JS}</script>
<script>{JS}</script>
</body></html>"""
    return doc


def write_report(out_dir: Path, root: Path, records: list[dict], analysis: dict,
                 summary: dict, args, thumbs_px: int = 0, log=print,
                 progress=None, jobs: int = 4) -> Path:
    report_dir = out_dir / "_report"
    report_dir.mkdir(parents=True, exist_ok=True)

    data = {
        "version": 2,
        "generated": __import__("datetime").datetime.now().isoformat(timespec="seconds"),
        "root": str(root),
        "summary": summary,
        "records": records,
        "suggestions": analysis["suggestions"],
        "groups": analysis["groups"],
        "params": {k: v for k, v in vars(args).items() if isinstance(v, (str, int, float, bool, type(None)))},
    }
    (report_dir / "data.json").write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")

    thumbs: dict[str, str] = {}
    if thumbs_px > 0:
        log(f"  создаю миниатюры ({thumbs_px}px)…")
        thumbs = _thumb_map(records, report_dir, thumbs_px, progress=progress, jobs=jobs)

    doc = build_report(root, records, analysis, summary, args, thumbs)
    path = report_dir / "report.html"
    path.write_text(doc, encoding="utf-8")
    return path
