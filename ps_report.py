#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""HTML-отчёт Photo Sorter: галерея кандидатов на удаление + список для карантина."""

from __future__ import annotations

import hashlib
import html
import json
import os
import re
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
.row.page-hidden{display:none}
.pager{display:flex;flex-wrap:wrap;gap:8px;align-items:center;margin:10px 0 16px;
padding:8px 10px;border:1px solid var(--line);border-radius:9px;background:var(--panel2)}
.pager[hidden]{display:none}
.page-links{display:flex;flex-wrap:wrap;gap:4px;align-items:center}
.page-link{min-width:32px;padding:4px 8px}
.page-link.active{background:var(--accent);border-color:var(--accent);color:#08201d;font-weight:700}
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
.row.video{grid-template-columns:26px 84px minmax(180px,1fr) 110px 100px 140px;
grid-template-areas:"pick thumb name size kind date"}
.row.head.video{position:static;background:transparent}
.row.large{grid-template-columns:26px 84px minmax(180px,1fr) 110px 100px 100px 140px 118px;
grid-template-areas:"pick thumb name size dims kind date act"}
.row.head.large{position:static;background:transparent}
.video-preview{position:relative;display:block}
.video-preview .play{position:absolute;left:50%;top:50%;transform:translate(-50%,-50%);
width:30px;height:30px;border-radius:50%;background:rgba(0,0,0,.58);color:#fff;
display:flex;align-items:center;justify-content:center;font-size:13px;
border:1px solid rgba(255,255,255,.4);pointer-events:none}
.video-modal{position:fixed;inset:0;z-index:60;background:rgba(4,7,11,.84);
display:flex;align-items:center;justify-content:center;padding:18px}
.video-modal.hidden{display:none}
.video-box{background:var(--panel);border:1px solid var(--line);border-radius:14px;
width:min(1100px,96vw);max-height:94vh;display:flex;flex-direction:column;overflow:hidden}
.video-head{display:flex;gap:10px;align-items:center;padding:10px 14px;border-bottom:1px solid var(--line)}
.video-head b{overflow:hidden;text-overflow:ellipsis;white-space:nowrap;flex:1}
.video-box video{width:100%;max-height:70vh;background:#000;display:block}
.video-foot{display:flex;gap:8px;flex-wrap:wrap;align-items:center;padding:10px 14px;border-top:1px solid var(--line)}
.video-foot .small{flex:1;min-width:200px}
.video-open{margin-top:4px}
.video-foot .small{line-height:1.4}
#videoHint.alert{color:#fbbf24;font-weight:700;font-size:14px;background:rgba(251,191,36,.12);
border:1px solid rgba(251,191,36,.55);border-radius:8px;padding:8px 10px}
#videoExternal.attention{border-color:var(--warn);color:#fde68a;background:rgba(251,191,36,.16);
box-shadow:0 0 0 2px rgba(251,191,36,.28);animation:ps-pulse 1.4s ease-in-out infinite}
@keyframes ps-pulse{0%,100%{box-shadow:0 0 0 2px rgba(251,191,36,.22)}50%{box-shadow:0 0 0 5px rgba(251,191,36,.42)}}
.c-act.act-pair{display:flex;flex-direction:column;gap:4px}
.c-act.act-pair .act-enhance{width:100%}
.photo-modal{position:fixed;inset:0;z-index:70;background:rgba(4,7,11,.9);
display:flex;align-items:center;justify-content:center;padding:16px}
.photo-modal.hidden{display:none}
.photo-box{background:var(--panel);border:1px solid var(--line);border-radius:14px;
width:min(1500px,97vw);max-height:96vh;display:flex;flex-direction:column;overflow:hidden}
.photo-head{display:flex;gap:10px;align-items:center;padding:10px 14px;border-bottom:1px solid var(--line)}
.photo-head b{overflow:hidden;text-overflow:ellipsis;white-space:nowrap;flex:1}
.photo-head .small.err{color:var(--danger);font-weight:600}
.photo-body{display:grid;grid-template-columns:1fr;gap:10px;padding:12px;overflow:auto;background:#080b0f}
.photo-body.comparing{grid-template-columns:1fr 1fr}
.photo-pane{margin:0;min-width:0;display:flex;flex-direction:column;align-items:center;gap:6px}
.photo-pane[hidden]{display:none}
.photo-pane img{max-width:100%;max-height:74vh;object-fit:contain;border-radius:8px;background:#000}
.photo-pane figcaption{font-size:12px;color:var(--muted)}
.photo-pane.original figcaption{color:#93c5fd}
.photo-pane.improved figcaption{color:#7dd3fc}
.photo-nav{min-width:38px;font-size:18px;line-height:1;padding:6px 10px}
.photo-actions{display:flex;gap:6px;flex-wrap:wrap;align-items:center}
.photo-actions:empty{display:none}
.photo-actions .label{font-size:12px;color:var(--muted)}
.photo-foot{display:flex;gap:8px;flex-wrap:wrap;align-items:center;padding:10px 14px;border-top:1px solid var(--line)}
.photo-foot .small{flex:1;min-width:180px}
.photo-foot .small.hint,.video-foot .small.hint{flex:0 0 auto;min-width:0;color:#64748b}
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
.enh-note{margin-top:3px;color:#cbd5e1;font-size:10.5px;line-height:1.35}
.card-enh .enh-note{color:#cbd5e1}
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
  .row.large{grid-template-columns:24px 64px minmax(0,1fr) auto;
    grid-template-areas:"pick thumb name name" "pick thumb size dims" "pick thumb kind date" "pick act act act"}
  .row.large .c-dims{display:block}
  .row.large .c-act{display:block}
  main,header{padding-left:14px;padding-right:14px}
}
"""

JS = """
const PS_LANG = new URLSearchParams(location.search).get('lang') === 'en' ? 'en' : 'ru';
const PS_ENHANCED = new Map();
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
  refreshEnhNotes();
  scheduleSave();
}
let remainingPageSize=30;
let remainingPage=1;
function remainingRows(){
  const holder=document.getElementById('remainingRows');
  return holder?[...holder.children]:[];
}
function remainingWindow(total,size,page){
  if(size<=0) return {start:0,end:total,pages:1,page:1};
  const pages=Math.max(1,Math.ceil(total/size));
  page=Math.min(Math.max(1,page),pages);
  const start=(page-1)*size;
  return {start:start,end:Math.min(total,start+size),pages:pages,page:page};
}
function remainingPageList(pages,page){
  if(pages<=9){
    return Array.from({length:pages},(_,i)=>i+1);
  }
  const items=[1];
  const from=Math.max(2,page-2);
  const to=Math.min(pages-1,page+2);
  if(from>2) items.push('…');
  for(let i=from;i<=to;i++) items.push(i);
  if(to<pages-1) items.push('…');
  items.push(pages);
  return items;
}
function renderRemainingPager(total,size,start,end,pages,page){
  const links=document.getElementById('remainingPageLinks');
  if(links){
    links.innerHTML='';
    remainingPageList(pages,page).forEach(item=>{
      if(item==='…'){
        const dots=document.createElement('span');
        dots.className='small';
        dots.textContent='…';
        links.appendChild(dots);
        return;
      }
      const btn=document.createElement('button');
      btn.type='button';
      btn.className='tiny page-link'+(item===page?' active':'');
      btn.textContent=String(item);
      btn.disabled=item===page;
      btn.onclick=()=>setRemainingPage(item);
      links.appendChild(btn);
    });
  }
  const count=document.getElementById('remainingCount');
  if(count){
    count.textContent=(size<=0||total===0)
      ? psTranslate('Показано '+total+' из '+total)
      : psTranslate('Показано '+(start+1)+'–'+end+' из '+total);
  }
  const pager=document.getElementById('remainingPager');
  if(pager) pager.hidden=total===0||(size>0&&total<=size);
  const more=document.getElementById('remainingMoreBtn');
  if(more) more.hidden=size<=0||page>=pages;
  const prev=document.getElementById('remainingPrev');
  if(prev) prev.disabled=page<=1;
  const next=document.getElementById('remainingNext');
  if(next) next.disabled=page>=pages;
}
function applyRemainingPagination(){
  const rows=remainingRows();
  const total=rows.length;
  const win=remainingWindow(total,remainingPageSize,remainingPage);
  remainingPage=win.page;
  rows.forEach((row,idx)=>{
    row.classList.toggle('page-hidden', idx<win.start||idx>=win.end);
  });
  renderRemainingPager(total,remainingPageSize,win.start,win.end,win.pages,win.page);
}
function updateRemainingUi(){
  applyRemainingPagination();
}
function setRemainingPage(page){
  remainingPage=Math.max(1,Number(page)||1);
  applyRemainingPagination();
  const holder=document.getElementById('remainingRows');
  if(holder&&holder.scrollIntoView) holder.scrollIntoView({block:'start'});
  updateScopeCounts();
}
function remainingPageStep(delta){
  const total=remainingRows().length;
  const win=remainingWindow(total,remainingPageSize,remainingPage+delta);
  setRemainingPage(win.page);
}
function showMoreRemaining(){
  remainingPageStep(1);
}
function setRemainingPageSize(value){
  remainingPageSize=Math.max(0,Number(value)||0);
  remainingPage=1;
  applyRemainingPagination();
  updateScopeCounts();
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
  setPickChecked(cb, action==='drop');
  updateGroup(cb.dataset.group);
  updateCount();
}
function keepAll(id){
  document.querySelectorAll('.cluster[data-group="'+id+'"] input.pick')
    .forEach(cb=>{ setPickChecked(cb, false); });
  updateGroup(id);
  updateCount();
}
function deleteAll(id){
  const boxes=[...document.querySelectorAll('.cluster[data-group="'+id+'"] input.pick')];
  if(!boxes.length) return;
  boxes.forEach(cb=>{ setPickChecked(cb, true); });
  updateGroup(id);
  updateCount();
}
async function callEnhance(path, mode, replace){
  const res=await fetch('/api/enhance',{method:'POST',
    headers:{'Content-Type':'application/json'},
    body:JSON.stringify({path:path,mode:mode,replace:!!replace})});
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
  const raw=String(data.improved||data.path||'').replace(/\\\\/g,'/');
  return data.url || ('/image?path='+encodeURIComponent(raw));
}
function setEnhStatus(el, data, noteText){
  if(!el) return;
  el.textContent='';
  el.classList.add('ok');
  el.appendChild(document.createTextNode(psTranslate('Улучшенный снимок сохранён: ')));
  el.appendChild(enhLink(enhUrl(data), data.name));
  const note=document.createElement('div');
  note.className='enh-note';
  if(noteText) note.textContent=psTranslate(noteText);
  el.appendChild(note);
}
function enhNoteText(cb, isCard){
  if(!cb) return '';
  if(cb.checked){
    return 'Оригинал будет отправлен в карантин — останется только улучшенная копия.';
  }
  return isCard
    ? 'Оригинал останется вместе с улучшенной копией — будут оба файла. Нажмите «Удалить» под кадром, чтобы убрать оригинал в карантин.'
    : 'Оригинал останется вместе с улучшенной копией — будут оба файла. Поставьте галочку слева, чтобы убрать оригинал в карантин.';
}
function refreshEnhNotes(){
  document.querySelectorAll('.row[data-enhanced="1"], .ph[data-enhanced="1"]').forEach(el=>{
    const cb=el.querySelector('input.pick');
    const note=el.querySelector('.enh-note');
    if(cb&&note) note.textContent=psTranslate(enhNoteText(cb, el.classList.contains('ph')));
  });
}
function markRowEnhanced(row, data){
  const btns=[...row.querySelectorAll('.act-enhance')];
  const cb=row.querySelector('input.pick');
  row.dataset.enhanced='1';
  row.dataset.enhancedUrl=enhUrl(data);
  if(cb) PS_ENHANCED.set(normPath(cb.dataset.path), row.dataset.enhancedUrl);
  btns.forEach((btn, idx)=>{
    if(!btn.dataset.originalLabel) btn.dataset.originalLabel=btn.dataset.label||btn.textContent;
    if(idx===0){
      btn.textContent=psTranslate('Отменить');
      btn.dataset.enhanced='1';
      btn.disabled=false;
      btn.style.display='';
    }else{
      btn.style.display='none';
    }
  });
  setEnhStatus(row.querySelector('.enh-status'), data,
    cb&&cb.checked
      ? 'Оригинал отмечен в карантин — останется улучшенная копия.'
      : 'Оригинал остаётся, улучшенная копия тоже сохранится — будут оба файла. Чтобы оставить только оригинал, нажмите «Отменить».');
  refreshEnhNotes();
}
function resetRowEnhanced(row, note){
  const btns=[...row.querySelectorAll('.act-enhance')];
  const cb=row.querySelector('input.pick');
  delete row.dataset.enhanced;
  delete row.dataset.enhancedUrl;
  if(cb) PS_ENHANCED.delete(normPath(cb.dataset.path));
  btns.forEach(btn=>{
    btn.textContent=psTranslate(btn.dataset.originalLabel||btn.dataset.label||'Улучшить');
    delete btn.dataset.enhanced;
    btn.disabled=false;
    btn.style.display='';
  });
  const st=row.querySelector('.enh-status');
  if(st){ st.classList.remove('ok'); st.textContent=note?psTranslate(note):''; }
}
function markCardEnhanced(card, data, selectOriginal){
  const btn=card.querySelector('.enh-btn');
  const cb=card.querySelector('input.pick');
  card.dataset.enhanced='1';
  card.dataset.enhancedUrl=enhUrl(data);
  if(cb) PS_ENHANCED.set(normPath(cb.dataset.path), card.dataset.enhancedUrl);
  if(btn){ btn.dataset.enhanced='1'; btn.textContent=psTranslate('Отменить'); btn.disabled=false; }
  if(selectOriginal && cb) setPickChecked(cb, true);
  setEnhStatus(card.querySelector('.card-enh'), data,
    cb&&cb.checked
      ? 'Оригинал отмечен в карантин — останется улучшенная копия.'
      : 'Оригинал остаётся, улучшенная копия тоже сохранится — будут оба файла. Чтобы оставить только оригинал, нажмите «Отменить».');
  refreshEnhNotes();
}
function resetCardEnhanced(card, note){
  const btn=card.querySelector('.enh-btn');
  const cb=card.querySelector('input.pick');
  delete card.dataset.enhanced;
  delete card.dataset.enhancedUrl;
  if(cb) PS_ENHANCED.delete(normPath(cb.dataset.path));
  if(btn){ delete btn.dataset.enhanced; btn.textContent=psTranslate('Улучшить'); btn.disabled=false; }
  if(cb) setPickChecked(cb, false);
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
      setPickChecked(cb, false);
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
    setPickChecked(cb, true);
    if(cb.dataset.group) updateGroup(cb.dataset.group);
    updateCount();
    markRowEnhanced(row, data);
  }catch(e){
    btn.disabled=false; btn.textContent=old;
    status.textContent=psTranslate('Не удалось: ')+e.message;
  }
}
async function enhanceSection(btn, mode){
  const root=btn.closest('[data-scope-root]');
  if(!root) return;
  const rows=[...root.querySelectorAll('.row')].filter(r=>r.querySelector('.act-enhance'));
  const old=btn.textContent;
  btn.disabled=true;
  let done=0, failed=0;
  for(const row of rows){
    const act=row.querySelector('.act-enhance');
    const cb=row.querySelector('input.pick');
    if(!cb||!act) continue;
    if(row.dataset.enhanced==='1'){ done++; continue; }
    btn.textContent=psTranslate('Улучшаю…')+' '+(done+1)+'/'+rows.length;
    try{
      const data=await callEnhance(cb.dataset.path, mode);
      setPickChecked(cb, true);
      markRowEnhanced(row, data);
      done++;
      updateCount();
    }catch(e){
      failed++;
    }
  }
  btn.textContent=psTranslate('Улучшено')+(failed?(' ('+failed+')'):'');
  btn.disabled=false;
  updateCount();
}
async function enhanceCard(btn){  const card=btn.closest('.ph');
  const cb=card&&card.querySelector('input.pick');
  if(!cb) return;
  if(card.dataset.enhanced==='1'){
    cancelEnhance(cb, ()=>resetCardEnhanced(card,'Оригинал оставлен.'));
    return;
  }
  const old=btn.textContent;
  btn.disabled=true; btn.textContent=psTranslate('Улучшаю…');
  try{
    const data=await callEnhance(cb.dataset.path, btn.dataset.mode||'mild');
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
      const data=await callEnhance(cb.dataset.path, 'mild');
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
    document.querySelectorAll('input.pick').forEach(cb=>{
      const key=normPath(cb.dataset.path);
      if(!byPath.has(key)) byPath.set(key,[]);
      byPath.get(key).push(cb);
    });
    (data.items||[]).forEach(item=>{
      PS_ENHANCED.set(normPath(item.source), item.url||'');
      if(item.inferred){
        (byPath.get(normPath(item.source))||[]).forEach(cb=>{
          const host=cb.closest('.row,.ph');
          if(host) host.dataset.enhancedUrl=item.url||'';
        });
        return;
      }
      (byPath.get(normPath(item.source))||[]).forEach(cb=>{
        const row=cb.closest('.row');
        if(row){ markRowEnhanced(row,item); return; }
        const card=cb.closest('.ph');
        if(card) markCardEnhanced(card,item,false);
      });
    });
    const modal=document.getElementById('photoModal');
    if(modal&&!modal.classList.contains('hidden')&&photoIndex>=0){
      photoSeq.forEach(e=>{
        e.enhancedUrl=e.host.dataset.enhancedUrl||PS_ENHANCED.get(normPath(e.path))||'';
      });
      showPhotoAt(photoIndex);
    }
  }catch(e){ /* отчёт открыт без приложения */ }
}
const VIDEO_MIME={mp4:'video/mp4',m4v:'video/mp4',mov:'video/quicktime',
  webm:'video/webm',ogv:'video/ogg',mpg:'video/mpeg',mpeg:'video/mpeg',
  '3gp':'video/3gpp','3g2':'video/3gpp2',avi:'video/x-msvideo',
  mkv:'video/x-matroska',wmv:'video/x-ms-wmv'};
function videoHttpUrl(path, transcode){
  if(location.protocol!=='http:'&&location.protocol!=='https:') return '';
  const normalized=String(path).replace(/\\\\/g,'/');
  return '/video?path='+encodeURIComponent(normalized)+(transcode?'&transcode=1':'');
}
function setVideoHint(text, alert){
  const hint=document.getElementById('videoHint');
  if(!hint) return;
  hint.textContent=text?psTranslate(text):'';
  hint.classList.toggle('alert', !!alert);
  const btn=document.getElementById('videoExternal');
  if(btn) btn.classList.toggle('attention', !!alert);
}
let currentVideo={path:'',name:'',href:'',host:null};
let videoSeq=[];
let videoIndex=-1;
function videoHosts(){
  return [...document.querySelectorAll('.row.video')].filter(r=>{
    const cb=r.querySelector('input.pick');
    return !!cb&&!!cb.dataset.path&&r.offsetParent!==null;
  });
}
function videoItemFromRow(row){
  const cb=row.querySelector('input.pick');
  const link=row.querySelector('a.video-preview');
  const path=cb?cb.dataset.path:'';
  return {
    host:row,
    path:path,
    name:(link&&link.dataset.name)||path.split(/[\\\\/]/).pop(),
    href:link?link.href:''
  };
}
function buildVideoSequence(host){
  videoSeq=videoHosts().map(videoItemFromRow);
  videoIndex=videoSeq.findIndex(item=>item.host===host);
  if(videoIndex<0) videoIndex=videoSeq.findIndex(item=>item.path===currentVideo.path);
}
function updateVideoPickButton(){
  const btn=document.getElementById('videoPickBtn');
  if(!btn) return;
  const cb=currentVideo.host?currentVideo.host.querySelector('input.pick'):null;
  if(!cb){ btn.hidden=true; return; }
  btn.hidden=false;
  const drop=cb.checked;
  btn.textContent=psTranslate(drop?'Оставить':'К удалению');
  btn.classList.toggle('danger', !drop);
}
function toggleVideoPick(){
  const cb=currentVideo.host?currentVideo.host.querySelector('input.pick'):null;
  if(!cb) return;
  setPickChecked(cb, !cb.checked);
  if(cb.dataset.group) updateGroup(cb.dataset.group);
  updateCount();
  updateVideoPickButton();
  setVideoHint(cb.checked?'Файл будет отправлен в карантин.':'Пометка снята — файл останется.', false);
}
function showVideoAt(index){
  if(!videoSeq.length) return;
  if(index<0) index=0;
  if(index>=videoSeq.length) index=videoSeq.length-1;
  videoIndex=index;
  const item=videoSeq[index];
  currentVideo={path:item.path,name:item.name,href:item.href,host:item.host};
  const modal=document.getElementById('videoModal');
  const video=document.getElementById('videoPlayer');
  const title=document.getElementById('videoTitle');
  const link=document.getElementById('videoDownload');
  if(!modal||!video) return;
  title.textContent=currentVideo.name+' ('+(index+1)+'/'+videoSeq.length+')';
  video.dataset.path=currentVideo.path;
  video.dataset.transcoded='0';
  setVideoHint('', false);
  const src=videoHttpUrl(currentVideo.path)||currentVideo.href;
  video.src=src;
  if(link) link.href=src;
  updateVideoPickButton();
  const p=video.play(); if(p&&p.catch) p.catch(()=>{});
}
function videoStep(dir){
  if(!videoSeq.length){
    buildVideoSequence(currentVideo.host);
    if(!videoSeq.length) return;
    showVideoAt(videoIndex<0?0:videoIndex);
    return;
  }
  showVideoAt((videoIndex+dir+videoSeq.length)%videoSeq.length);
}
function playVideo(ev, el){
  if(ev) ev.preventDefault();
  const path=el.dataset.video||'';
  if(!path) return false;
  const row=el.closest('.row.video');
  currentVideo={
    path:path,
    name:el.dataset.name||path.split(/[\\\\/]/).pop(),
    href:el.getAttribute('href')||'',
    host:row
  };
  const modal=document.getElementById('videoModal');
  const video=document.getElementById('videoPlayer');
  if(!modal||!video) return true;
  buildVideoSequence(row);
  if(videoIndex<0){
    videoSeq.unshift({host:row, path:path, name:currentVideo.name, href:currentVideo.href});
    videoIndex=0;
  }
  modal.classList.remove('hidden');
  document.body.style.overflow='hidden';
  showVideoAt(videoIndex);
  return false;
}
function tryTranscode(){
  const video=document.getElementById('videoPlayer');
  if(!video||!currentVideo.path) return false;
  if(video.dataset.transcoded==='1') return false;
  const src=videoHttpUrl(currentVideo.path, true);
  if(!src) return false;
  video.dataset.transcoded='1';
  setVideoHint('Формат не поддерживается браузером — готовлю совместимую копию для просмотра…', false);
  video.src=src;
  video.load();
  const p=video.play(); if(p&&p.catch) p.catch(()=>{});
  return true;
}
function videoFailed(){
  const video=document.getElementById('videoPlayer');
  if(video&&video.dataset.transcoded!=='1'&&tryTranscode()) return;
  setVideoHint('Браузер не может воспроизвести этот файл. Нажмите «Открыть в проигрывателе» →', true);
}
function closeVideo(){
  const modal=document.getElementById('videoModal');
  const video=document.getElementById('videoPlayer');
  if(video){ video.pause(); video.removeAttribute('src'); video.load(); }
  if(modal) modal.classList.add('hidden');
  videoSeq=[];
  videoIndex=-1;
  currentVideo={path:'',name:'',href:'',host:null};
  const photo=document.getElementById('photoModal');
  if(!photo||photo.classList.contains('hidden')) document.body.style.overflow='';
}
function openVideoExternal(){
  if(!currentVideo.path) return;
  const fallback=()=>{ if(currentVideo.href) window.open(currentVideo.href,'_blank'); };
  if(location.protocol==='http:'||location.protocol==='https:'){
    fetch('/api/open',{method:'POST',headers:{'Content-Type':'application/json'},
      body:JSON.stringify({path:currentVideo.path})})
      .then(r=>{ if(!r.ok) throw new Error('HTTP '+r.status); })
      .catch(fallback);
  }else{
    fallback();
  }
}
let currentPhoto={path:'',href:'',enhancedUrl:'',host:null};
let photoSeq=[];
let photoIndex=-1;
function photoHttpUrl(path){
  if(location.protocol!=='http:'&&location.protocol!=='https:') return '';
  return '/image?path='+encodeURIComponent(String(path).replace(/\\\\/g,'/'));
}
function photoHosts(){
  return [...document.querySelectorAll('.ph,.row')].filter(el=>{
    if(el.classList.contains('video')||el.classList.contains('head')) return false;
    if(el.querySelector('.video-preview')) return false;
    const cb=el.querySelector('input.pick');
    if(!cb||!cb.dataset.path) return false;
    if(el.offsetParent===null) return false;
    return true;
  });
}
function buildPhotoSequence(host){
  photoSeq=photoHosts().map(el=>{
    const cb=el.querySelector('input.pick');
    const link=el.querySelector('.c-name a');
    return {
      host:el,
      path:(el.dataset.path||cb.dataset.path||''),
      href:link?link.href:'',
      enhancedUrl:el.dataset.enhancedUrl||PS_ENHANCED.get(normPath(cb.dataset.path))||''
    };
  }).filter(item=>item.path);
  photoIndex=photoSeq.findIndex(item=>item.host===host);
  if(photoIndex<0){
    const first=photoSeq.findIndex(item=>item.path===currentPhoto.path);
    photoIndex=first;
  }
}
function isImprovedPath(path){
  return /_improved(?:_\\d+)?\\.[a-z0-9]+$/i.test(String(path));
}
function setPhotoHint(text, isError){
  const hint=document.getElementById('photoCompare');
  if(!hint) return;
  hint.textContent=text?psTranslate(text):'';
  hint.classList.toggle('err', !!isError);
}
function photoPickCheckbox(){
  return currentPhoto.host?currentPhoto.host.querySelector('input.pick'):null;
}
function updatePhotoPickButton(){
  const btn=document.getElementById('photoPickBtn');
  if(!btn) return;
  const cb=photoPickCheckbox();
  if(!cb){ btn.hidden=true; return; }
  btn.hidden=false;
  const drop=cb.checked;
  btn.textContent=psTranslate(drop?'Оставить':'К удалению');
  btn.classList.toggle('danger', !drop);
}
function togglePhotoPick(){
  const cb=photoPickCheckbox();
  if(!cb) return;
  setPickChecked(cb, !cb.checked);
  if(cb.dataset.group) updateGroup(cb.dataset.group);
  updateCount();
  updatePhotoPickButton();
  setPhotoHint(cb.checked?'Файл будет отправлен в карантин.':'Пометка снята — файл останется.', false);
}
function renderPhotoActions(){
  const actions=document.getElementById('photoEnhanceActions');
  if(!actions) return;
  actions.innerHTML='';
  const host=currentPhoto.host;
  if(currentPhoto.enhancedUrl){
    const label=document.createElement('span');
    label.className='label';
    label.textContent=psTranslate('Переделать копию:');
    actions.appendChild(label);
    [['mild','Обычное'],['sharpen','Усилить']].forEach(pair=>{
      const btn=document.createElement('button');
      btn.type='button';
      btn.className='tiny';
      btn.textContent=psTranslate(pair[1]);
      btn.title=psTranslate('Переделать улучшенную копию с этим фильтром.');
      btn.onclick=()=>enhanceFromViewer(pair[0], btn, true);
      actions.appendChild(btn);
    });
    const cancel=document.createElement('button');
    cancel.type='button';
    cancel.className='tiny danger';
    cancel.textContent=psTranslate('Отменить улучшение');
    cancel.title=psTranslate('Удалить улучшенную копию и оставить оригинал.');
    cancel.onclick=()=>cancelImprovementFromViewer(cancel);
    actions.appendChild(cancel);
    return;
  }
  if(isImprovedPath(currentPhoto.path)) return;
  const buttons=host?[...host.querySelectorAll('.act-enhance,.enh-btn')]
    .filter(b=>b.style.display!=='none'):[];
  if(buttons.length){
    const label=document.createElement('span');
    label.className='label';
    label.textContent=psTranslate('Улучшить:');
    actions.appendChild(label);
    buttons.forEach(srcBtn=>{
      const btn=document.createElement('button');
      btn.type='button';
      btn.className='tiny';
      btn.textContent=psTranslate(srcBtn.dataset.label||srcBtn.textContent.trim());
      btn.title=psTranslate('Улучшить фото (E).');
      btn.onclick=()=>enhanceFromViewer(srcBtn.dataset.mode||'mild', btn);
      actions.appendChild(btn);
    });
  }
}
function photoHotkeyEnhance(){
  if(currentPhoto.enhancedUrl){ cancelImprovementFromViewer(null); return; }
  if(isImprovedPath(currentPhoto.path)) return;
  const host=currentPhoto.host;
  const srcBtn=host?[...host.querySelectorAll('.act-enhance,.enh-btn')]
    .find(b=>b.style.display!=='none'):null;
  enhanceFromViewer((srcBtn&&srcBtn.dataset.mode)||'mild', srcBtn||null, false);
}
async function rotateFromViewer(clockwise){
  if(!currentPhoto.path) return;
  const btn=document.getElementById(clockwise?'photoRotateCw':'photoRotateCcw');
  if(btn) btn.disabled=true;
  try{
    const res=await fetch('/api/rotate',{method:'POST',
      headers:{'Content-Type':'application/json'},
      body:JSON.stringify({path:currentPhoto.path,direction:clockwise?'cw':'ccw'})});
    const text=await res.text();
    let data={}; try{ data=JSON.parse(text); }catch(e){}
    if(!res.ok) throw new Error((data&&data.error)||text||('HTTP '+res.status));
    const src=photoHttpUrl(currentPhoto.path);
    const v='v='+Date.now();
    if(src){
      const bust=src+(src.indexOf('?')>=0?'&':'?')+v;
      const orig=document.getElementById('photoOriginal');
      const origLink=document.getElementById('photoOriginalLink');
      if(orig) orig.src=bust;
      if(origLink) origLink.href=bust;
    }
    if(data.improved_url){
      currentPhoto.enhancedUrl=data.improved_url+(data.improved_url.indexOf('?')>=0?'&':'?')+v;
      const entry=photoSeq[photoIndex];
      if(entry) entry.enhancedUrl=currentPhoto.enhancedUrl;
      const improved=document.getElementById('photoImproved');
      if(improved) improved.src=currentPhoto.enhancedUrl;
    }
    setPhotoHint(clockwise?'Фото повёрнуто по часовой стрелке.':'Фото повёрнуто против часовой стрелки.', false);
  }catch(e){
    setPhotoHint('Не удалось повернуть: '+e.message, true);
  }finally{
    if(btn) btn.disabled=false;
  }
}
async function cancelImprovementFromViewer(btn){
  if(!currentPhoto.host) return;
  const host=currentPhoto.host;
  const cb=host.querySelector('input.pick');
  if(!cb) return;
  if(btn) btn.disabled=true;
  await cancelEnhance(cb, ()=>{
    if(host.classList.contains('ph')){
      resetCardEnhanced(host, 'Оригинал оставлен.');
    }else{
      resetRowEnhanced(host, 'Оригинал оставлен.');
      setPickChecked(cb, false);
      if(cb.dataset.group) updateGroup(cb.dataset.group);
      updateCount();
    }
    PS_ENHANCED.delete(normPath(currentPhoto.path));
    const entry=photoSeq[photoIndex];
    if(entry) entry.enhancedUrl='';
    currentPhoto.enhancedUrl='';
    updateRemainingUi();
    showPhotoAt(photoIndex);
  });
}
function showPhotoAt(index){
  if(!photoSeq.length){ return; }
  if(index<0) index=0;
  if(index>=photoSeq.length) index=photoSeq.length-1;
  photoIndex=index;
  const item=photoSeq[index];
  currentPhoto={path:item.path, href:item.href||'', enhancedUrl:item.enhancedUrl||'', host:item.host};
  const title=document.getElementById('photoTitle');
  const body=document.getElementById('photoBody');
  const orig=document.getElementById('photoOriginal');
  const improved=document.getElementById('photoImproved');
  const improvedPane=document.getElementById('photoImprovedPane');
  const origLink=document.getElementById('photoOriginalLink');
  const impLink=document.getElementById('photoImprovedLink');
  const src=photoHttpUrl(currentPhoto.path)||currentPhoto.href||'';
  if(title) title.textContent=String(currentPhoto.path).split(/[\\\\/]/).pop()+' ('+(index+1)+'/'+photoSeq.length+')';
  if(orig) orig.src=src;
  if(origLink) origLink.href=src;
  const showImproved=!!currentPhoto.enhancedUrl;
  if(improvedPane) improvedPane.hidden=!showImproved;
  if(body) body.classList.toggle('comparing', showImproved);
  if(improved){
    if(showImproved) improved.src=currentPhoto.enhancedUrl;
    else improved.removeAttribute('src');
  }
  if(impLink){
    impLink.href=currentPhoto.enhancedUrl||'#';
    impLink.style.display=showImproved?'':'none';
  }
  setPhotoHint(showImproved?'Оригинал и улучшенная копия рядом':'', false);
  renderPhotoActions();
  updatePhotoPickButton();
}
function openPhoto(path, enhancedUrl, href, host){
  const modal=document.getElementById('photoModal');
  if(!modal) return;
  currentPhoto={path:path, href:href||'', enhancedUrl:enhancedUrl||PS_ENHANCED.get(normPath(path))||'', host:host||null};
  buildPhotoSequence(host||null);
  if(photoIndex<0){
    const entry=photoSeq.find(e=>e.path===path);
    if(entry){
      entry.enhancedUrl=currentPhoto.enhancedUrl;
      photoIndex=photoSeq.indexOf(entry);
    }
  }
  if(photoIndex<0){
    photoSeq.unshift({host:host||null, path:path, href:href||'', enhancedUrl:currentPhoto.enhancedUrl});
    photoIndex=0;
  }
  showPhotoAt(photoIndex);
  modal.classList.remove('hidden');
  document.body.style.overflow='hidden';
}
function photoStep(dir){
  if(photoIndex<0||!photoSeq.length) return;
  const next=(photoIndex+dir+photoSeq.length)%photoSeq.length;
  showPhotoAt(next);
}
async function enhanceFromViewer(mode, btn, replace){
  if(!currentPhoto.host) return;
  const host=currentPhoto.host;
  const cb=host.querySelector('input.pick');
  if(!cb) return;
  const old=btn?btn.textContent:'';
  if(btn){ btn.disabled=true; btn.textContent=psTranslate('Улучшаю…'); }
  try{
    const data=await callEnhance(currentPhoto.path, mode, replace);
    setPickChecked(cb, true);
    if(host.classList.contains('ph')) markCardEnhanced(host, data, true);
    else markRowEnhanced(host, data);
    if(cb.dataset.group) updateGroup(cb.dataset.group);
    updateCount();
    let url=enhUrl(data);
    if(replace) url+=((url.indexOf('?')>=0)?'&':'?')+'v='+Date.now();
    currentPhoto.enhancedUrl=url;
    const entry=photoSeq[photoIndex];
    if(entry) entry.enhancedUrl=url;
    updateRemainingUi();
    showPhotoAt(photoIndex);
    setPhotoHint(replace?'Улучшенная копия переделана.':'Улучшенная копия создана — оригинал отмечен к удалению.', false);
  }catch(e){
    if(btn){ btn.disabled=false; btn.textContent=old; }
    setPhotoHint('Не удалось: '+e.message, true);
  }
}
function closePhoto(){
  const modal=document.getElementById('photoModal');
  const orig=document.getElementById('photoOriginal');
  const improved=document.getElementById('photoImproved');
  if(orig) orig.removeAttribute('src');
  if(improved) improved.removeAttribute('src');
  if(modal) modal.classList.add('hidden');
  photoSeq=[];
  photoIndex=-1;
  currentPhoto={path:'',href:'',enhancedUrl:'',host:null};
  const video=document.getElementById('videoModal');
  if(!video||video.classList.contains('hidden')) document.body.style.overflow='';
}
document.addEventListener('click',e=>{
  const img=e.target.closest('img');
  if(!img) return;
  if(img.closest('.photo-modal')||img.closest('.video-preview')||img.closest('.row.video')) return;
  const host=img.closest('.ph,.row');
  if(!host) return;
  const cb=host.querySelector('input.pick');
  const path=host.dataset.path||(cb&&cb.dataset.path)||'';
  if(!path) return;
  e.preventDefault();
  const link=img.closest('a')||host.querySelector('.c-name a');
  openPhoto(path, host.dataset.enhancedUrl||'', link?link.href:'', host);
});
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
  const toHttp=(href,kind)=>{
    try{
      const u=new URL(href);
      const p=decodeURIComponent(u.pathname).replace(/^\\//,'');
      const base=kind==='video'?'/video?path=':'/image?path=';
      return base+encodeURIComponent(p);
    }catch(e){ return null; }
  };
  document.querySelectorAll('img[src^="file:"]').forEach(img=>{
    const http=toHttp(img.src,'image'); if(http) img.src=http;
  });
  const IMG_RE=/\\.(jpe?g|jpe|png|gif|bmp|webp|tiff?|heic|heif|avif|jxl)$/i;
  const VID_RE=/\\.(mp4|mov|m4v|3gp|3g2|avi|mkv|wmv|webm|mpg|mpeg)$/i;
  document.querySelectorAll('a[href^="file:"]').forEach(a=>{
    let pathname='';
    try{ pathname=decodeURIComponent(new URL(a.href).pathname); }catch(e){ return; }
    if(VID_RE.test(pathname)){
      const http=toHttp(a.href,'video');
      if(http){ a.href=http; a.target='_blank'; a.rel='noopener'; }
      return;
    }
    if(!IMG_RE.test(pathname)) return;
    const http=toHttp(a.href,'image');
    if(http){ a.href=http; a.target='_blank'; a.rel='noopener'; }
  });
}
const PS_REPORT_DIR=(document.body&&document.body.dataset.reportDir)||'';
function normPath(p){
  return String(p||'').replace(/\\//g,'\\\\').replace(/\\\\+/g,'\\\\').trim().toLowerCase();
}
function setPickChecked(cb, value){
  if(!cb) return;
  cb.checked=value;
  const key=normPath(cb.dataset.path);
  document.querySelectorAll('input.pick').forEach(other=>{
    if(other!==cb && normPath(other.dataset.path)===key) other.checked=value;
  });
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
  // Один файл может встречаться в нескольких разделах: держим галочки синхронно.
  const key=normPath(e.target.dataset.path);
  document.querySelectorAll('input.pick').forEach(cb=>{
    if(cb!==e.target && normPath(cb.dataset.path)===key) cb.checked=e.target.checked;
  });
  if(e.target.dataset.group) updateGroup(e.target.dataset.group);
  updateCount();
});
document.addEventListener('DOMContentLoaded',()=>{
  updateAllGroups(); updateCount(); rewriteLocalMedia();
  const fileInput=document.getElementById('loadList');
  if(fileInput) fileInput.addEventListener('change',()=>loadTxtList(fileInput));
  const video=document.getElementById('videoPlayer');
  if(video){
    video.addEventListener('error',()=>{
      const modal=document.getElementById('videoModal');
      if(modal&&!modal.classList.contains('hidden')) videoFailed();
    });
    const clearHint=()=>setVideoHint('', false);
    video.addEventListener('loadeddata',clearHint);
    video.addEventListener('playing',clearHint);
  }
  const modal=document.getElementById('videoModal');
  if(modal){
    modal.addEventListener('click',e=>{ if(e.target===modal) closeVideo(); });
  }
  const photoModal=document.getElementById('photoModal');
  if(photoModal){
    photoModal.addEventListener('click',e=>{ if(e.target===photoModal) closePhoto(); });
  }
  document.addEventListener('keydown',e=>{
    if(e.key==='Escape'){
      closeVideo();
      closePhoto();
      return;
    }
    const tag=(e.target&&e.target.tagName)||'';
    if(tag==='INPUT'||tag==='SELECT'||tag==='TEXTAREA') return;
    const photoModal=document.getElementById('photoModal');
    const videoModal=document.getElementById('videoModal');
    const photoOpen=photoModal&&!photoModal.classList.contains('hidden');
    const videoOpen=videoModal&&!videoModal.classList.contains('hidden');
    if(videoOpen&&!photoOpen){
      const key=e.key.toLowerCase();
      if(e.key==='ArrowLeft'){ e.preventDefault(); videoStep(-1); return; }
      if(e.key==='ArrowRight'){ e.preventDefault(); videoStep(1); return; }
      if(key==='delete'||key==='backspace'||key==='d'){ e.preventDefault(); toggleVideoPick(); return; }
      return;
    }
    if(!photoOpen) return;
    const key=e.key.toLowerCase();
    if(e.key==='ArrowLeft'){ e.preventDefault(); photoStep(-1); return; }
    if(e.key==='ArrowRight'){ e.preventDefault(); photoStep(1); return; }
    if(key==='e'){ e.preventDefault(); photoHotkeyEnhance(); return; }
    if(key==='r'&&!e.ctrlKey&&!e.altKey){ e.preventDefault(); rotateFromViewer(!e.shiftKey); return; }
    if(key==='delete'||key==='backspace'||key==='d'){ e.preventDefault(); togglePhotoPick(); return; }
  });
  reportTranslate();
  applyRemainingPagination();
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


# Форматы, которые умеет открывать улучшитель (RAW и видео сюда не входят).
ENHANCE_EXT = {
    ".jpg", ".jpeg", ".jpe", ".png", ".gif", ".bmp", ".webp", ".tif",
    ".tiff", ".heic", ".heif", ".avif", ".jxl",
}


def _can_enhance(rec) -> bool:
    if str(rec.get("ext") or "").lower() not in ENHANCE_EXT:
        return False
    return not re.search(r"_improved(?:_\d+)?$", Path(str(rec.get("name") or "")).stem, re.I)


def _top_file_rows(records: list[dict], thumbs: dict[str, str]) -> list[str]:
    items = sorted(records, key=lambda r: r.get("size") or 0, reverse=True)
    rows = []
    for rec in items:
        path = rec["path"]
        uri = html.escape(Path(path).as_uri(), quote=True)
        safe_path = html.escape(path, quote=True)
        action = '<div class="c-act"></div>'
        if _can_enhance(rec):
            action = (
                '<div class="c-act"><button type="button" class="act-enhance" '
                'data-label="Улучшить" data-mode="mild" onclick="enhanceRow(this,\'mild\')" '
                'title="Создать улучшенную копию, оригинал отметить в карантин">'
                'Улучшить</button><div class="enh-status"></div></div>'
            )
        rows.append(
            '<div class="row large">'
            f'<input type="checkbox" class="pick c-pick" data-path="{safe_path}" '
            f'data-reason="manual" data-conf="high" data-size="{int(rec.get("size") or 0)}">'
            f'<div class="c-thumb">{_img_tag(rec, thumbs)}</div>'
            f'<div class="fname c-name"><a href="{uri}">'
            f'{html.escape(rec["name"])}</a><small>{html.escape(rec.get("rel") or "")}</small></div>'
            f'<div class="num c-size">{human_size(rec.get("size"))}</div>'
            f'<div class="num c-dims">{_fmt_dims(rec)}</div>'
            f'<div class="c-kind">{KIND_LABELS.get(rec.get("kind"), rec.get("kind"))}</div>'
            f'<div class="c-date">{_fmt_date(rec.get("date"))}</div>'
            f'{action}</div>'
        )
    return rows


def _top_files(records: list[dict], thumbs: dict[str, str], limit: int = 0) -> str:
    rows = _top_file_rows(records, thumbs)
    if limit > 0:
        rows = rows[:limit]
    return "".join(rows)


def _video_files(records: list[dict], thumbs: dict[str, str], limit: int = 1000,
                 copies: dict[str, dict] | None = None) -> str:
    items = sorted(records, key=lambda r: r.get("size") or 0, reverse=True)[:limit]
    copies = copies or {}
    rows = []
    for rec in items:
        path = rec["path"]
        uri = html.escape(Path(path).as_uri(), quote=True)
        safe_path = html.escape(path, quote=True)
        safe_name = html.escape(rec["name"], quote=True)
        preview = _img_tag(rec, thumbs)
        info = copies.get(path)
        checked = " checked" if info and not info.get("best") else ""
        copy_badge = ""
        if info:
            copy_badge = (
                '<span class="badge high">точная копия</span>' if not info.get("best")
                else '<span class="badge keep">оригинал</span>'
            )
        rows.append(
            '<div class="row video">'
            f'<input type="checkbox" class="pick c-pick" data-path="{safe_path}" '
            f'data-reason="manual" data-conf="high" data-size="{int(rec.get("size") or 0)}"{checked}>'
            f'<div class="c-thumb"><a class="video-preview" href="{uri}" '
            f'data-video="{safe_path}" data-name="{safe_name}" '
            f'onclick="return playVideo(event,this)">{preview}'
            '<span class="play">▶</span></a></div>'
            f'<div class="fname c-name"><a href="{uri}" data-video="{safe_path}" '
            f'data-name="{safe_name}" onclick="return playVideo(event,this)">'
            f'{html.escape(rec["name"])}</a> {copy_badge}'
            f'<small>{html.escape(rec.get("rel") or "")}</small>'
            f'<button type="button" class="tiny video-open" data-video="{safe_path}" '
            f'data-name="{safe_name}" onclick="return playVideo(event,this)">Смотреть</button>'
            '</div>'
            f'<div class="num c-size">{human_size(rec.get("size"))}</div>'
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
        section_modes = {"dark": "dark", "overexposed": "overexposed",
                         "artwork": "mild", "text_photo": "mild", "tiny": "auto"}
        section_mode = section_modes.get(reason)
        if reason == "blurry":
            enhance_button = (
                '<button type="button" class="tiny" onclick="enhanceSection(this,\'mild\')" '
                'title="Обычное улучшение для снимков с небольшими дефектами. Оригиналы будут отмечены в карантин.">'
                'Улучшить всё (обычно)</button>'
                '<button type="button" class="tiny" onclick="enhanceSection(this,\'sharpen\')" '
                'title="Более агрессивная резкость для сильно размытых снимков. Оригиналы будут отмечены в карантин.">'
                'Усилить всё</button>'
            )
        elif section_mode:
            enhance_button = (
                f'<button type="button" class="tiny" onclick="enhanceSection(this,\'{section_mode}\')" '
                f'title="Улучшить все кадры этого раздела. Оригиналы будут отмечены в карантин.">'
                f'Улучшить всё</button>'
            )
        else:
            enhance_button = ""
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
            f'{enhance_button}'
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
            can_enh = _can_enhance(rec_by_path.get(item["path"]) or {})
            if item["reason"] == "blurry" and can_enh:
                action_html = (
                    '<div class="c-act act-pair">'
                    '<button type="button" class="act-enhance" data-label="Обычное" data-mode="mild" '
                    'onclick="enhanceRow(this,\'mild\')" '
                    'title="Обычное улучшение для снимков с небольшими дефектами">Обычное</button>'
                    '<button type="button" class="act-enhance" data-label="Усилить" data-mode="sharpen" '
                    'onclick="enhanceRow(this,\'sharpen\')" '
                    'title="Более агрессивная резкость для сильно размытых снимков">Усилить</button>'
                    '<div class="enh-status"></div></div>'
                )
            elif can_enh and item["reason"] in ("dark", "overexposed", "artwork",
                                                "text_photo", "tiny"):
                mode = ("dark" if item["reason"] == "dark"
                        else "overexposed" if item["reason"] == "overexposed"
                        else "auto" if item["reason"] == "tiny"
                        else "mild")
                label = {"dark": "Осветлить",
                         "overexposed": "Исправить", "auto": "Улучшить",
                         "mild": "Улучшить"}[mode]
                action_html = (
                    f'<div class="c-act"><button type="button" class="act-enhance" '
                    f'data-label="{label}" data-mode="{mode}" onclick="enhanceRow(this,\'{mode}\')" '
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
            is_video = rec.get("kind") == "video"
            safe_path = html.escape(path, quote=True)
            safe_name = html.escape(rec["name"], quote=True)
            if is_video:
                preview_link = (
                    f'<a class="video-preview" href="{html.escape(Path(path).as_uri())}" '
                    f'data-video="{safe_path}" data-name="{safe_name}" '
                    f'onclick="return playVideo(event,this)">{preview}'
                    '<span class="play">▶</span></a>'
                )
                extra_btn = (
                    f'<button type="button" class="tiny" data-video="{safe_path}" '
                    f'data-name="{safe_name}" onclick="return playVideo(event,this)">Смотреть</button>'
                )
            else:
                preview_link = f'<a href="{html.escape(Path(path).as_uri())}">{preview}</a>'
                extra_btn = (
                    '<button type="button" class="enh-btn" data-mode="mild" '
                    'data-label="Улучшить" onclick="enhanceCard(this)">Улучшить</button>'
                ) if _can_enhance(rec) else ""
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
                f'data-group="{gid}" data-path="{safe_path}" '
                f'data-best="{1 if is_best else 0}">'
                f'{preview_link}'
                f'<div class="cap">'
                f'<b title="{safe_name}">{html.escape(rec["name"])}</b>'
                f'<span class="meta-line">{_fmt_date(rec.get("date"))} · '
                f'{human_size(rec.get("size"))} · {_fmt_dims(rec)}</span>'
                f'{path_line}'
                f'{reco}'
                f'<div class="ph-choice">'
                f'<button type="button" class="keep-btn {"active" if is_best else ""}" '
                f'onclick="setCard(this,\'keep\')">Оставить</button>'
                f'<button type="button" class="drop-btn {"" if is_best else "active"}" '
                f'onclick="setCard(this,\'drop\')">Удалить</button>'
                f'{extra_btn}'
                f'</div>'
                f'<div class="card-enh small"></div>'
                f'<input type="checkbox" class="pick group-pick" hidden '
                f'data-path="{safe_path}" data-reason="{reason}" '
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
    # «Остальные фото»: всё, что не попало в группы дублей/серий,
    # в разделы кандидатов и в видео. Сортируем по размеру от большего.
    grouped_paths = {
        path for group in analysis["groups"] for path in group.get("members", [])
    }
    candidate_paths = {s["path"] for s in suggestions}
    large_records = sorted(
        [
            r for r in records
            if r.get("kind") != "video"
            and r["path"] not in grouped_paths
            and r["path"] not in candidate_paths
        ],
        key=lambda r: r.get("size") or 0,
        reverse=True,
    )
    # «Остальные фото» показываем страницами: сначала 30, остальное — по ссылкам.
    remaining_rows = "".join(_top_file_rows(large_records, thumbs))
    # Точные копии видео: отмечаем лишние копии, чтобы их было проще убрать.
    video_copies: dict[str, dict] = {}
    for group in analysis["groups"]:
        if group.get("reason") != "exact_duplicate":
            continue
        members = [rec_by_path[p] for p in group.get("members", []) if p in rec_by_path]
        if len(members) < 2 or not all(r.get("kind") == "video" for r in members):
            continue
        for rec in members:
            video_copies[rec["path"]] = {
                "group": group["id"],
                "best": rec["path"] == group["best"],
            }
    video_section = ""
    if video_records:
        dup_note = (
            ' Точные копии видео отмечены галочкой и помечены бейджем «точная копия».'
            if any(not info.get("best") for info in video_copies.values()) else ''
        )
        video_section = (
            '<section id="videos" data-scope-root><h2 style="margin-top:0">Видео файлы '
            f'<span class="small">— {len(video_records)} шт. · '
            f'{human_size(sum(r.get("size") or 0 for r in video_records))}</span></h2>'
            '<div class="small">Нажмите на превью или имя файла, чтобы открыть видео в браузере. '
            'Если браузер не умеет воспроизводить формат, приложение автоматически готовит '
            f'совместимую копию для просмотра. Галочка отправляет видео в карантин.{dup_note}</div>'
            '<div class="section-tools">'
            '<span class="label">Все видео:</span>'
            '<button type="button" class="tiny" onclick="setScope(this,\'all\')" '
            'title="Отметить все видео">Выбрать всё</button>'
            '<button type="button" class="tiny" onclick="setScope(this,\'high\')" '
            'title="Отметить все видео">Выбрать надёжные</button>'
            '<button type="button" class="tiny" onclick="setScope(this,\'invert\')" '
            'title="Инвертировать выбор видео">Инвертировать</button>'
            '<button type="button" class="tiny" onclick="setScope(this,\'none\')" '
            'title="Снять все отметки видео">Снять всё</button>'
            '<span class="scope-count">Ничего не выбрано</span>'
            '</div>'
            '<div class="row head video"><div class="c-pick"></div>'
            '<div class="c-thumb">Превью</div><div class="c-name">Файл</div>'
            '<div class="c-size">Размер</div><div class="c-kind">Тип</div>'
            '<div class="c-date">Дата</div></div>'
            f'{_video_files(video_records, thumbs, limit=1000, copies=video_copies)}</section>'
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
  <div class="note">«Улучшить» создаёт отдельную копию рядом с оригиналом. Если оригинал
  не отмечен в карантин, останутся оба файла; «Отменить» удалит улучшенную копию
  и оставит оригинал.</div>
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
<section data-scope-root>
  <h2 style="margin-top:0">Остальные фото
  <span class="small">— {len(large_records)} шт. · {human_size(sum(r.get("size") or 0 for r in large_records))}</span></h2>
  <div class="small">Здесь собраны все фото, которые не попали в другие разделы,
  отсортированные по размеру от большего к меньшему. Галочка отправляет файл
  в карантин, «Улучшить» создаёт рядом улучшенную копию с мягкой общей коррекцией.
  Для RAW улучшение недоступно.</div>
  <div class="section-tools">
    <span class="label">Все фото:</span>
    <button type="button" class="tiny" onclick="setScope(this,'all')"
      title="Отметить все файлы этого раздела">Выбрать всё</button>
    <button type="button" class="tiny" onclick="setScope(this,'high')"
      title="Отметить все файлы этого раздела">Выбрать надёжные</button>
    <button type="button" class="tiny" onclick="setScope(this,'invert')"
      title="Инвертировать выбор в этом разделе">Инвертировать</button>
    <button type="button" class="tiny" onclick="setScope(this,'none')"
      title="Снять все отметки в этом разделе">Снять всё</button>
    <button type="button" class="tiny" onclick="enhanceSection(this,'mild')"
      title="Улучшить все поддерживаемые файлы этого раздела. Оригиналы будут отмечены в карантин.">Улучшить всё</button>
    <span class="label" style="margin-left:8px">Показывать:</span>
    <select id="remainingPageSize" class="tiny" onchange="setRemainingPageSize(this.value)"
      title="Сколько фото показывать в этом разделе за раз">
      <option value="30" selected>30</option>
      <option value="60">60</option>
      <option value="120">120</option>
      <option value="0">Все</option>
    </select>
    <span class="scope-count">Ничего не выбрано</span>
  </div>
  <div class="row head large"><div class="c-pick"></div><div class="c-thumb">Превью</div>
  <div class="c-name">Файл</div><div class="c-size">Размер</div>
  <div class="c-dims">Кадр</div><div class="c-kind">Тип</div>
  <div class="c-date">Дата</div><div class="c-act">Улучшение</div></div>
  <div id="remainingRows" data-total="{len(large_records)}">{remaining_rows}</div>
  <div class="pager" id="remainingPager"{' hidden' if len(large_records) <= 30 else ''}>
    <button type="button" class="tiny" id="remainingPrev" onclick="remainingPageStep(-1)"
      title="Предыдущая страница">‹ Назад</button>
    <span class="page-links" id="remainingPageLinks"></span>
    <button type="button" class="tiny" id="remainingNext" onclick="remainingPageStep(1)"
      title="Следующая страница">Вперёд ›</button>
    <button type="button" class="tiny" id="remainingMoreBtn" onclick="showMoreRemaining()">Показать ещё</button>
    <span class="small" id="remainingCount">Показано 0 из {len(large_records)}</span>
  </div>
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
<div class="video-modal hidden" id="videoModal" role="dialog" aria-modal="true">
  <div class="video-box">
    <div class="video-head">
      <button type="button" class="photo-nav" onclick="videoStep(-1)" title="Предыдущее видео (←)">‹</button>
      <button type="button" class="photo-nav" onclick="videoStep(1)" title="Следующее видео (→)">›</button>
      <b id="videoTitle">Видео</b>
      <button type="button" onclick="closeVideo()">Закрыть</button>
    </div>
    <video id="videoPlayer" controls playsinline preload="metadata"></video>
    <div class="video-foot">
      <span class="small" id="videoHint"></span>
      <span class="small hint">← → — переключение · D — к удалению</span>
      <button type="button" id="videoPickBtn" class="tiny" onclick="toggleVideoPick()">К удалению</button>
      <a id="videoDownload" href="#" target="_blank" rel="noopener">Открыть в новой вкладке</a>
      <button type="button" id="videoExternal" onclick="openVideoExternal()">Открыть в проигрывателе</button>
      <button type="button" onclick="closeVideo()">Закрыть</button>
    </div>
  </div>
</div>
<div class="photo-modal hidden" id="photoModal" role="dialog" aria-modal="true">
  <div class="photo-box">
    <div class="photo-head">
      <button type="button" class="photo-nav" onclick="photoStep(-1)" title="Предыдущее фото (←)">‹</button>
      <button type="button" class="photo-nav" onclick="photoStep(1)" title="Следующее фото (→)">›</button>
      <button type="button" class="photo-nav" id="photoRotateCcw" onclick="rotateFromViewer(false)" title="Повернуть против часовой (Shift+R)">⟲</button>
      <button type="button" class="photo-nav" id="photoRotateCw" onclick="rotateFromViewer(true)" title="Повернуть по часовой (R)">⟳</button>
      <b id="photoTitle">Фото</b>
      <span class="small" id="photoCompare"></span>
      <button type="button" onclick="closePhoto()">Закрыть</button>
    </div>
    <div class="photo-body" id="photoBody">
      <figure class="photo-pane original">
        <img id="photoOriginal" alt="Оригинал">
        <figcaption>Оригинал</figcaption>
      </figure>
      <figure class="photo-pane improved" id="photoImprovedPane" hidden>
        <img id="photoImproved" alt="Улучшенная копия">
        <figcaption>Улучшенная копия</figcaption>
      </figure>
    </div>
    <div class="photo-foot">
      <span class="small">Клик по миниатюре открывает оригинал; если улучшенная копия уже создана, она показана рядом.</span>
      <span class="small hint">← → — фото · E — улучшить/отменить · R / Shift+R — поворот · D — к удалению</span>
      <button type="button" id="photoPickBtn" class="tiny" onclick="togglePhotoPick()">К удалению</button>
      <div class="photo-actions" id="photoEnhanceActions"></div>
      <a id="photoOriginalLink" href="#" target="_blank" rel="noopener">Открыть оригинал</a>
      <a id="photoImprovedLink" href="#" target="_blank" rel="noopener">Открыть улучшенную</a>
      <button type="button" onclick="closePhoto()">Закрыть</button>
    </div>
  </div>
</div>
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
