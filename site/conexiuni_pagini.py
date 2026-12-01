"""Paginile meniului „Conexiuni”: selecția (persoane + entități) și graful interactiv."""

SELECTIE_CSS = """
.cx{display:grid;grid-template-columns:minmax(260px,1fr) minmax(300px,1.4fr);gap:16px;align-items:start}
@media (max-width:820px){.cx{grid-template-columns:1fr}}
.box{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:14px}
.box h2{margin:0 0 8px;font-size:17px}
.row{display:flex;align-items:center;gap:10px;padding:6px 4px;border-radius:8px;cursor:pointer}
.row:hover{background:var(--chip)}.row input{width:18px;height:18px;flex:none;accent-color:var(--accent)}
.row img,.row .ini{width:30px;height:30px;border-radius:8px;object-fit:cover;object-position:50% 25%;flex:none;background:var(--chip);display:flex;align-items:center;justify-content:center;font-size:12px;font-weight:700;color:var(--muted)}
.row .nm{flex:1}.row .ct{font-size:12px;color:var(--muted);white-space:nowrap}
.dot{width:12px;height:12px;border-radius:50%;flex:none}
.btns{display:flex;flex-wrap:wrap;gap:6px;margin:6px 0 10px}
.b{font:inherit;font-size:13px;border:1px solid var(--line);background:var(--chip);color:var(--ink);border-radius:8px;padding:6px 10px;cursor:pointer}
.b:hover{border-color:var(--accent)}
.grp{margin:10px 0 2px;font-weight:700;font-size:14px;display:flex;align-items:center;gap:8px}
.grp .b{margin-left:auto;padding:2px 8px;font-size:12px}
.list{max-height:62vh;overflow:auto}
.go{position:sticky;bottom:0;margin-top:16px;background:var(--card);border:1px solid var(--line);border-radius:14px;padding:12px 14px;display:flex;flex-wrap:wrap;gap:10px;align-items:center;justify-content:space-between;box-shadow:0 -4px 18px #0000001a}
.go button{font:inherit;font-weight:700;background:var(--accent);color:#fff;border:0;border-radius:10px;padding:11px 18px;cursor:pointer}
.go button:disabled{opacity:.45;cursor:not-allowed}
.empty{color:var(--muted);font-size:14px;padding:20px 4px}
"""

SELECTIE_BODY = """
<h1>Conexiuni</h1>
<p class="muted">Bifează persoanele. Sub ele apar persoanele, firmele, organizațiile și țările cu care fișele lor le leagă.
Bifează ce vrei să apară în schemă (toate sau una câte una), apoi apasă <b>Generează conexiunea grafică</b>.</p>
<div class="cx">
 <section class="box"><h2>1. Persoane din registru</h2>
  <input type="search" id="fp" placeholder="Filtrează după nume" style="width:100%;margin-bottom:6px">
  <div class="btns"><button class="b" id="pall">Bifează toate</button><button class="b" id="pnone">Debifează toate</button></div>
  <div class="list" id="plist"></div></section>
 <section class="box"><h2>2. Conexiuni găsite în fișe</h2>
  <div class="btns"><button class="b" id="eall">Bifează toate</button><button class="b" id="enone">Debifează toate</button>
  <button class="b" id="ecommon" title="Doar entitățile legate de cel puțin două persoane bifate">Doar cele comune</button></div>
  <input type="search" id="fe" placeholder="Filtrează conexiunile" style="width:100%;margin-bottom:6px">
  <div class="list" id="elist"><p class="empty">Bifează cel puțin o persoană din stânga.</p></div></section>
</div>
<div class="go"><span id="sum" class="muted">Nicio persoană bifată.</span>
 <button id="gen" disabled>Generează conexiunea grafică ↗</button></div>
<p class="muted small">O conexiune înseamnă că fișa persoanei menționează entitatea; nu este, prin ea însăși, o dovadă de colaborare sau de vinovăție.
În schemă, clic pe o linie arată frazele din fișă care o susțin.</p>
"""

SELECTIE_JS = r"""
(function(){
var D,byId={},P=[],adj={};
var sp=new Set(),se=new Set();
function el(t,a,h){var e=document.createElement(t);for(var k in a||{})e.setAttribute(k,a[k]);if(h!=null)e.innerHTML=h;return e}
function esc(s){return String(s).replace(/[&<>"]/g,function(c){return{'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]})}
function norm(s){return (s||'').normalize('NFKD').replace(/[̀-ͯ]/g,'').toLowerCase()}
fetch('/conexiuni/date.json').then(function(r){return r.json()}).then(function(d){D=d;
 d.noduri.forEach(function(n){byId[n.id]=n;adj[n.id]={}});
 d.legaturi.forEach(function(l){adj[l.s][l.t]=l;adj[l.t][l.s]=l});
 P=d.noduri.filter(function(n){return n.tip==='sanctionat'});
 try{var saved=JSON.parse(sessionStorage.getItem('cx')||'{}');(saved.p||[]).forEach(function(x){if(byId[x])sp.add(x)});(saved.e||[]).forEach(function(x){if(byId[x])se.add(x)})}catch(e){}
 drawP();drawE();});
function save(){try{sessionStorage.setItem('cx',JSON.stringify({p:[...sp],e:[...se]}))}catch(e){}}
function drawP(){var box=document.getElementById('plist'),f=norm(document.getElementById('fp').value);box.innerHTML='';
 P.forEach(function(n){if(f&&norm(n.nume).indexOf(f)<0)return;
  var r=el('label',{'class':'row'});var c=el('input',{type:'checkbox'});c.checked=sp.has(n.id);
  c.onchange=function(){c.checked?sp.add(n.id):sp.delete(n.id);drawE()};
  r.appendChild(c);r.appendChild(n.img?el('img',{src:n.img,alt:''}):el('span',{'class':'ini'},esc(n.nume.split(' ').map(function(w){return w[0]}).join('').slice(0,2))));
  r.appendChild(el('span',{'class':'nm'},String(n.nr).padStart(2,'0')+'. '+esc(n.nume)));
  r.appendChild(el('span',{'class':'ct'},Object.keys(adj[n.id]).length+' conexiuni'));box.appendChild(r)});}
function candidates(){var m={};sp.forEach(function(p){for(var o in adj[p]){if(sp.has(o))continue;(m[o]=m[o]||[]).push(p)}});return m}
function drawE(){var box=document.getElementById('elist'),f=norm(document.getElementById('fe').value);
 var m=candidates();for(var x of [...se])if(!m[x])se.delete(x);
 if(!sp.size){box.innerHTML='<p class="empty">Bifează cel puțin o persoană din stânga.</p>';sum();return}
 box.innerHTML='';var keys=Object.keys(m);
 if(!keys.length)box.innerHTML='<p class="empty">Fișele bifate nu au conexiuni în listă.</p>';
 Object.keys(D.tipuri).forEach(function(t){var ids=keys.filter(function(k){return byId[k].tip===t&&(!f||norm(byId[k].nume).indexOf(f)>=0)});
  if(!ids.length)return;ids.sort(function(a,b){return m[b].length-m[a].length||byId[a].nume.localeCompare(byId[b].nume)});
  var g=el('div',{'class':'grp'});g.appendChild(el('span',{'class':'dot',style:'background:'+D.tipuri[t].culoare}));
  g.appendChild(el('span',{},esc(D.tipuri[t].nume)+' ('+ids.length+')'));
  var all=el('button',{'class':'b',type:'button'},'bifează grupul');all.onclick=function(){var on=ids.some(function(i){return !se.has(i)});ids.forEach(function(i){on?se.add(i):se.delete(i)});drawE()};
  g.appendChild(all);box.appendChild(g);
  ids.forEach(function(i){var r=el('label',{'class':'row'});var c=el('input',{type:'checkbox'});c.checked=se.has(i);
   c.onchange=function(){c.checked?se.add(i):se.delete(i);sum()};
   r.appendChild(c);r.appendChild(el('span',{'class':'dot',style:'background:'+D.tipuri[t].culoare}));
   r.appendChild(el('span',{'class':'nm'},esc(byId[i].nume)));
   r.appendChild(el('span',{'class':'ct',title:m[i].map(function(p){return byId[p].nume}).join(', ')},m[i].length>1?'comună pentru '+m[i].length:'legat de '+esc(byId[m[i][0]].nume)));
   box.appendChild(r)})});
 sum();}
function sum(){var s=document.getElementById('sum'),b=document.getElementById('gen');
 s.textContent=sp.size?(sp.size+(sp.size===1?' persoană':' persoane')+' și '+se.size+(se.size===1?' conexiune bifată':' conexiuni bifate')):'Nicio persoană bifată.';
 b.disabled=!sp.size;save();}
function setAllE(on,common){var m=candidates();Object.keys(m).forEach(function(k){if(on&&(!common||m[k].length>1))se.add(k);else se.delete(k)});drawE()}
document.getElementById('pall').onclick=function(){P.forEach(function(n){sp.add(n.id)});drawP();drawE()};
document.getElementById('pnone').onclick=function(){sp.clear();se.clear();drawP();drawE()};
document.getElementById('eall').onclick=function(){setAllE(true)};
document.getElementById('enone').onclick=function(){setAllE(false)};
document.getElementById('ecommon').onclick=function(){setAllE(false);setAllE(true,true)};
document.getElementById('fp').oninput=drawP;document.getElementById('fe').oninput=drawE;
document.getElementById('gen').onclick=function(){var ix={};D.noduri.forEach(function(n,i){ix[n.id]=i});
 var h='p='+[...sp].map(function(x){return ix[x]}).join('.')+'&e='+[...se].map(function(x){return ix[x]}).join('.');
 window.open('/conexiuni/graf.html#'+h,'_blank')};
})();
"""


# Pagina schemei (graf). „%(titlu)s” se înlocuiește în build.py.
# Design: fundal bleumarin #0F172A cu strălucire radială, noduri circulare cu inel colorat după tip,
# nod central cu inel portocaliu și insignă „NOD CENTRAL”, săgeți dinspre nodul central spre exterior,
# rolul pe fiecare linie, legendă „glass” jos-dreapta, export 4K 16:9 în același stil.
GRAF_HTML = r"""<!doctype html><html lang="ro"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><meta name="robots" content="noindex,nofollow">
<meta name="color-scheme" content="dark">
<title>Schema conexiunilor · %(titlu)s</title>
<style>
:root{--bg:#0F172A;--glass:rgba(15,23,42,.74);--bd:rgba(148,163,184,.24);--ink:#F1F5F9;--muted:#94A3B8;--orange:#F97316;--blue:#2563EB}
*{box-sizing:border-box}
html,body{margin:0;height:100%;overflow:hidden;color:var(--ink);font:14px/1.45 Inter,ui-sans-serif,system-ui,-apple-system,"Segoe UI",Roboto,sans-serif}
body{background:radial-gradient(ellipse 58% 62% at 50% 54%,#1E293B 0%,#152039 42%,#0F172A 78%),#0F172A}
#cy{position:absolute;inset:0}
.glass{background:var(--glass);-webkit-backdrop-filter:blur(14px) saturate(140%);backdrop-filter:blur(14px) saturate(140%);border:1px solid var(--bd);border-radius:16px;box-shadow:0 12px 40px rgba(2,6,23,.55)}
#head{position:absolute;left:20px;top:14px;max-width:min(620px,calc(100% - 40px));pointer-events:none;padding-left:14px;border-left:4px solid var(--orange)}
#head h1{margin:0;font-size:21px;font-weight:800;letter-spacing:-.01em;color:#fff}
#head p{margin:3px 0 0;color:var(--muted);font-size:13px}
#head a{pointer-events:auto;color:#93C5FD;text-decoration:none;font-size:12.5px;font-weight:600}
#tb{position:absolute;left:16px;bottom:16px;display:flex;flex-wrap:wrap;gap:8px;align-items:center;padding:8px 10px;max-width:calc(100% - 390px)}
#tb .grp{display:flex;gap:8px;align-items:center}
#tb label{font-size:12px;color:var(--muted);display:flex;align-items:center;gap:6px;white-space:nowrap}
#tb select,#tb button{font:inherit;font-size:13px;border-radius:10px;border:1px solid var(--bd);background:#1E293B;color:var(--ink);padding:7px 11px;max-width:220px;cursor:pointer}
#tb button:hover,#tb select:hover{border-color:#64748B}
#tb button.main{background:var(--orange);border-color:var(--orange);color:#fff;font-weight:700}
#tb input{accent-color:var(--orange);width:16px;height:16px}
#legend{position:absolute;right:16px;bottom:16px;padding:14px 18px 12px;font-size:12.5px;width:340px;max-height:calc(100% - 120px);overflow:auto}
#legend summary{font-weight:800;font-size:14px;cursor:pointer;color:#fff}
#legend .r{display:flex;align-items:center;gap:10px;margin:6px 0;color:#CBD5E1}
#legend .dot{width:14px;height:14px;border-radius:50%;flex:none;border:3px solid;background:#1E293B}
#legend svg{flex:none}
#legend .pill{font-size:10.5px;font-weight:600;padding:1px 7px;border-radius:6px;background:#0B1220;border:1px solid #475569;color:#E2E8F0;flex:none}
#legend h4{margin:10px 0 2px;font-size:10.5px;text-transform:uppercase;letter-spacing:.09em;color:var(--muted)}
#panel{position:absolute;right:16px;top:80px;width:min(390px,calc(100% - 32px));max-height:calc(100% - 470px);min-height:150px;overflow:auto;padding:16px 18px;display:none}
#panel h3{margin:0 0 6px;font-size:16px;color:#fff}#panel .x{float:right;border:0;background:none;font-size:22px;line-height:1;cursor:pointer;color:var(--muted)}
#panel .muted{color:var(--muted);margin:0 0 8px}
#panel .role{display:inline-block;font-size:12px;font-weight:700;padding:2px 9px;border-radius:7px;background:#0B1220;border:1px solid #475569;margin:0 6px 6px 0}
#panel blockquote{margin:8px 0;padding:7px 11px;border-left:3px solid var(--orange);background:rgba(30,41,59,.85);border-radius:8px;color:#E2E8F0}
#panel a{color:#93C5FD}
#head .hint{color:#64748B;font-size:12px}
#la{position:absolute;left:20px;top:128px;padding:10px 12px;width:330px;font-size:12px}
#la input{width:100%;font:inherit;font-size:13px;border-radius:10px;border:1px solid var(--bd);background:#0B1220;color:var(--ink);padding:7px 10px}
#chips{display:flex;flex-wrap:wrap;gap:6px;margin:8px 0 4px}#chips button{font:inherit;font-size:11.5px;border-radius:99px;border:1.5px solid;background:#1E293B;color:#E2E8F0;padding:3px 10px;cursor:pointer}
#chips button.off{opacity:.35;text-decoration:line-through}#la p{margin:4px 0 0;color:var(--muted)}
#panel{top:16px;max-height:calc(100% - 440px)}
@media (max-width:1100px){#tb{bottom:12px;right:12px;left:12px;max-width:none;justify-content:center}#legend{bottom:auto;top:16px}#head .hint{display:none}#panel{top:auto;bottom:76px;max-height:55%}}
@media (max-width:640px){#head h1{font-size:16px}#head p{font-size:11.5px}#legend{width:auto;left:12px;right:12px;bottom:auto;top:84px;padding:9px 14px}#tb select{max-width:150px}#tb .opt{display:none}#la{top:auto;bottom:130px;left:12px;right:12px;width:auto}}
</style></head><body>
<div id="cy" role="img" aria-label="Schema conexiunilor"></div>
<div id="head"><a href="/conexiuni/">← Înapoi la selecție</a><h1>Schema conexiunilor — %(titlu)s</h1><p id="sub"></p><p class="hint" id="hint">Trage nodurile · rotița = zoom · clic pe un nod sau pe o linie pentru detalii</p></div>
<div id="tb" class="glass"><label>Nod central <select id="center"></select></label>
<label>Dispunere <select id="layout"><option value="radial">Păpădie (recomandat)</option><option value="cti">Graf CTI (grupuri pe categorii)</option><option value="ego">Rețea ego concentrică</option><option value="bundle">Fascicule de muchii</option><option value="la">Analiză de legături (interactiv)</option><option value="tree">Arbore ierarhic</option><option value="cose">Rețea liberă</option></select></label>
<label><input type="checkbox" id="roles" checked> Roluri pe linii</label>
<button id="fit" class="opt">Încadrează</button><button id="png" class="main">Descarcă imagine 4K</button></div>
<div id="la" class="glass" hidden><input id="q" type="search" placeholder="Caută în schemă…" aria-label="Caută în schemă"><div id="chips"></div><p>Dublu-clic pe un nod = adaugă vecinii lui din registru</p></div>
<details id="legend" class="glass" open><summary>Legendă</summary><div id="legbody"></div></details>
<div id="panel" class="glass"></div>
<script src="/js/cytoscape.min.js"></script>
<script>
(function(){
var COL={sanctionat:'#3B82F6',persoana:'#A78BFA',juridica:'#F59E0B',organizatie:'#F43F5E',tara:'#10B981',sanctiuni:'#94A3B8'};
var ORD=['sanctionat','persoana','juridica','organizatie','tara','sanctiuni'];
var FONT='Inter,ui-sans-serif,system-ui,-apple-system,"Segoe UI",Roboto,sans-serif';
var ORANGE='#F97316',BLUE='#2563EB',DIRECT='#CBD5E1',INDIRECT='#64748B',HIER='#F59E0B';
function esc(s){return String(s).replace(/[&<>"]/g,function(c){return{'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]})}
var q={};location.hash.slice(1).split('&').forEach(function(kv){var p=kv.split('=');q[p[0]]=(p[1]||'').split('.').filter(Boolean).map(Number)});
if(matchMedia('(max-width:640px)').matches)document.getElementById('legend').open=false;
fetch('/conexiuni/date.json').then(function(r){return r.json()}).then(run);
function run(D){
 var byId={};D.noduri.forEach(function(n){byId[n.id]=n});
 function ids(a){return (a||[]).map(function(i){return D.noduri[i]&&D.noduri[i].id}).filter(Boolean)}
 var pick=new Set(ids(q.p).concat(ids(q.e))),persons=new Set(ids(q.p));
 if(!persons.size){document.getElementById('hint').textContent='Nicio persoană selectată. Întoarce-te la selecție.';return}
 var els=[],deg={};
 function bump(a,b){deg[a]=(deg[a]||0)+1;deg[b]=(deg[b]||0)+1}
 D.legaturi.forEach(function(l,i){if(!pick.has(l.s)||!pick.has(l.t))return;if(!persons.has(l.s)&&!persons.has(l.t))return;bump(l.s,l.t);
  els.push({group:'edges',data:{id:'e'+i,source:l.s,target:l.t,li:i,d:l.d?1:0,pp:byId[l.s].tip==='sanctionat'&&byId[l.t].tip==='sanctionat'?1:0,ee:0,r:l.r||'',off:40,cpd:0}})});
 (D.ierarhie||[]).forEach(function(h,i){if(!pick.has(h.s)||!pick.has(h.t))return;bump(h.s,h.t);
  els.push({group:'edges',data:{id:'h'+i,source:h.s,target:h.t,hi:i,d:1,pp:0,ee:1,r:h.r,off:40}})});
 pick.forEach(function(id){var n=byId[id],dg=deg[id]||0;
  els.push({group:'nodes',data:{id:id,label:n.nume,tip:n.tip,col:COL[n.tip]||'#94A3B8',img:n.img||'',deg:dg,
   size:n.tip==='sanctionat'?Math.min(100,64+dg*2.5):Math.min(76,52+dg*4)}})});
 var cy=cytoscape({container:document.getElementById('cy'),elements:els,wheelSensitivity:.25,minZoom:.08,maxZoom:4,
  style:[
   {selector:'node',style:{shape:'ellipse',width:'data(size)',height:'data(size)','background-color':'#1E293B','border-width':3,'border-color':'data(col)',
     label:'data(label)',color:'#F1F5F9','font-family':FONT,'font-size':14,'font-weight':600,'text-wrap':'wrap','text-max-width':170,
     'text-valign':'bottom','text-halign':'center','text-margin-y':9,'text-outline-color':'#0F172A','text-outline-width':3,'text-outline-opacity':.95,
     'underlay-color':'data(col)','underlay-opacity':.12,'underlay-padding':7,'underlay-shape':'ellipse','min-zoomed-font-size':5}},
   {selector:'node[img!=""]',style:{'background-image':'data(img)','background-fit':'contain','background-width':'60%','background-height':'60%','background-clip':'node','background-image-smoothing':'yes'}},
   {selector:'node[tip="tara"][img!=""],node[tip="sanctiuni"][img!=""]',style:{'background-width':'68%','background-height':'68%'}},
   {selector:'node[tip="sanctionat"]',style:{'border-width':4,'font-size':15,'font-weight':700,'underlay-opacity':.2,'underlay-padding':9}},
   {selector:'node[tip="sanctionat"][img!=""]',style:{'background-fit':'cover','background-width':'100%','background-height':'100%','background-position-y':'22%','background-color':'#334155'}},
   {selector:'node.lr',style:{'text-valign':'center','text-halign':'right','text-margin-x':11,'text-margin-y':0,'text-justification':'left'}},
   {selector:'node.ll',style:{'text-valign':'center','text-halign':'left','text-margin-x':-11,'text-margin-y':0,'text-justification':'right'}},
   {selector:'node.lt',style:{'text-valign':'top','text-margin-y':-9}},
   {selector:'node.center',style:{'border-width':7,'border-color':ORANGE,'underlay-color':ORANGE,'underlay-opacity':.3,'underlay-padding':18,'font-size':19,'font-weight':800,'text-margin-y':14,'text-valign':'bottom','text-halign':'center','text-margin-x':0}},
   {selector:'node.badge',style:{shape:'round-rectangle',width:116,height:26,'background-color':ORANGE,'border-width':0,label:'NOD CENTRAL','font-size':11.5,'font-weight':800,color:'#fff','text-valign':'center','text-halign':'center','text-margin-y':0,'text-outline-width':0,'underlay-color':ORANGE,'underlay-opacity':.25,'underlay-padding':5,'underlay-shape':'round-rectangle',events:'no'}},
   {selector:'edge',style:{'curve-style':'straight',width:2.2,'line-color':DIRECT,'line-opacity':.72,'target-arrow-shape':'triangle','target-arrow-color':DIRECT,'arrow-scale':1.1,
     'source-distance-from-node':4,'target-distance-from-node':4,'font-family':FONT,'font-size':11,'font-weight':600,color:'#E2E8F0',
     'text-background-color':'#0B1220','text-background-opacity':.94,'text-background-shape':'roundrectangle','text-background-padding':3,
     'text-border-width':1,'text-border-color':'#475569','text-border-opacity':1,'min-zoomed-font-size':6}},
   {selector:'edge.fwd',style:{'target-label':'data(r)','target-text-offset':'data(off)'}},
   {selector:'edge.rev',style:{'target-arrow-shape':'none','source-arrow-shape':'triangle','source-arrow-color':DIRECT,'source-label':'data(r)','source-text-offset':'data(off)'}},
   {selector:'edge[d=0]',style:{'line-style':'dashed','line-dash-pattern':[7,6],width:1.6,'line-color':INDIRECT,'target-arrow-color':INDIRECT,'source-arrow-color':INDIRECT,'line-opacity':.95,color:'#A3B1C6','text-border-color':'#334155'}},
   {selector:'edge[pp=1]',style:{width:4.5,'line-color':BLUE,'target-arrow-color':'#3B82F6','source-arrow-color':'#3B82F6','line-opacity':1,'underlay-color':BLUE,'underlay-opacity':.28,'underlay-padding':6,'text-border-color':BLUE}},
   {selector:'edge[pp=1][d=0]',style:{width:2.4,'line-style':'dashed','underlay-opacity':.12}},
   {selector:'edge[ee=1]',style:{width:2.2,'line-color':HIER,'target-arrow-color':HIER,'line-opacity':.9,label:'data(r)',color:'#FDE68A','text-border-color':'#B45309'}},
   // păpădie: legătura indirectă nod central → sămânță se citește pe ramura părinte → sămânță (punctată, cu rolul părintelui)
   {selector:'edge.seed',style:{display:'none'}},
   {selector:'edge.branch',style:{'line-style':'dashed','line-dash-pattern':[6,5],width:1.8,'curve-style':'unbundled-bezier','control-point-distances':[18],'control-point-weights':[.5]}},
   // elemente de fundal: inele de ghidaj, grupuri CTI, etichete de categorie
   {selector:'node.aux',style:{events:'no','underlay-opacity':0,'text-outline-width':0}},
   {selector:'node.guide',style:{width:'data(size)',height:'data(size)','background-opacity':0,'border-width':1.5,'border-style':'dashed','border-color':'#334155',label:''}},
   {selector:'node.hull',style:{width:'data(size)',height:'data(size)','background-color':'data(col)','background-opacity':.06,'border-width':1.5,'border-style':'dashed','border-color':'data(col)','border-opacity':.55,label:''}},
   {selector:'node.clab',style:{shape:'round-rectangle',width:'data(size)',height:28,'background-color':'#0B1220','background-opacity':.92,'border-width':1.5,'border-color':'data(col)',label:'data(label)',color:'data(col)','font-size':12.5,'font-weight':800,'text-wrap':'none','text-valign':'center','text-halign':'center','text-margin-y':0,'text-transform':'uppercase'}},
   {selector:'node.lb',style:{'text-valign':'bottom'}},
   {selector:'edge.taxi',style:{'curve-style':'taxi','taxi-direction':'horizontal','taxi-turn':-70,'taxi-turn-min-distance':5}},
   {selector:'edge.bund',style:{'curve-style':'unbundled-bezier','control-point-distances':'data(cpd)','control-point-weights':[.5],'line-opacity':.55}},
   {selector:'edge.bund[pp=1]',style:{'line-opacity':.9}},
   {selector:'node.hid',style:{display:'none'}},
   {selector:'node.hit',style:{'underlay-color':'#FBBF24','underlay-opacity':.55,'underlay-padding':14}},
   {selector:'node.exp',style:{'border-style':'double','border-width':6}},
   {selector:'edge.nolab',style:{label:'','source-label':'','target-label':''}},
   {selector:'.faded',style:{opacity:.1}},
   {selector:'node:selected',style:{'border-color':'#FBBF24','border-width':6}},
   {selector:'edge:selected',style:{'line-color':'#FBBF24','target-arrow-color':'#FBBF24','source-arrow-color':'#FBBF24','line-opacity':1}}]});
 var badge=cy.add({group:'nodes',data:{id:'__badge',label:'NOD CENTRAL',img:'',col:ORANGE,size:26},classes:'badge',grabbable:false,selectable:false});
 var real=function(){return cy.nodes().not('.badge,.aux')};
 var sel=document.getElementById('center');
 var ordered=real().sort(function(a,b){return (b.data('tip')==='sanctionat')-(a.data('tip')==='sanctionat')||b.data('deg')-a.data('deg')});
 ordered.forEach(function(n){var o=document.createElement('option');o.value=n.id();o.textContent=n.data('label');sel.appendChild(o)});
 sel.value=ordered[0].id();
 var today=new Date().toLocaleDateString('ro-RO');
 function sub(){return 'Nod central: '+cy.getElementById(sel.value).data('label')+' · generat '+today+' · sursa: fișele OSINT 2026'}
 function placeBadge(){var c=cy.getElementById(sel.value),p=c.position();badge.position({x:p.x,y:p.y-c.data('size')/2-30})}
 cy.on('position','node.center',placeBadge);
 function lw(n){return Math.min(170,n.data('label').length*7.4)}
 function slot(n){return n.data('size')+50+lw(n)*.42}

 // dispunere radială: nodul central în mijloc, vecinii direcți pe primul inel (grupați pe tipuri),
 // vecinii vecinilor pe inelul următor, lângă nodul prin care sunt legați
 function radial(c,dist){
  var parent={};(D.ierarhie||[]).forEach(function(h){parent[h.t]=h.s});
  var rings={};real().forEach(function(n){if(n.same(c))return;var d=dist[n.id()];if(d==null)d=99;(rings[d]=rings[d]||[]).push(n)});
  var pos={},ang={};pos[c.id()]={x:0,y:0};
  var levels=Object.keys(rings).map(Number).sort(function(a,b){return a-b}),R=0,prevR=0;
  levels.forEach(function(lv,k){
   var ns=rings[lv],tot=0;ns.forEach(function(n){tot+=slot(n)});
   var stag=ns.length>14,minR=k===0?Math.max(290,c.data('size')/2+200):prevR+250;
   R=Math.max(minR,tot/(2*Math.PI)/(stag?1.12:1));
   if(k===0){
    ns.sort(function(a,b){var fa=parent[a.id()]||a.id(),fb=parent[b.id()]||b.id();
     return ORD.indexOf(a.data('tip'))-ORD.indexOf(b.data('tip'))||(fa<fb?-1:fa>fb?1:0)||((parent[a.id()]?1:0)-(parent[b.id()]?1:0))||(a.data('label')<b.data('label')?-1:1)});
    // părintele între copiii săi (Primul în Moldova · Telesistem TV · Accent TV), ca liniile de ierarhie să nu treacă peste noduri
    ns.slice().forEach(function(p){var kids=ns.filter(function(n){return parent[n.id()]===p.id()});if(kids.length<2)return;
     var k=kids[0];ns.splice(ns.indexOf(k),1);ns.splice(ns.indexOf(p),0,k)});
    var cum=0;ns.forEach(function(n,i){var s=slot(n);ang[n.id()]=-Math.PI/2+(cum+s/2)/tot*2*Math.PI;cum+=s;
     var r=R+(stag&&i%2?150:0);pos[n.id()]={x:r*Math.cos(ang[n.id()]),y:r*Math.sin(ang[n.id()])}});
   }else{
    ns.forEach(function(n){var sx=0,sy=0;n.neighborhood('node').forEach(function(m){if(ang[m.id()]!=null&&dist[m.id()]<lv){sx+=Math.cos(ang[m.id()]);sy+=Math.sin(ang[m.id()])}});
     ang[n.id()]=(sx||sy)?Math.atan2(sy,sx):0});
    ns.sort(function(a,b){return ang[a.id()]-ang[b.id()]});
    var need=ns.map(function(n){return slot(n)/R}),sum=need.reduce(function(a,b){return a+b},0);
    if(sum>2*Math.PI){R*=sum/(2*Math.PI)*1.02;need=ns.map(function(n){return slot(n)/R})}
    for(var it=0;it<80;it++){var moved=false;
     for(var i=0;i<ns.length&&ns.length>1;i++){var j=(i+1)%ns.length,a=ang[ns[i].id()],b=ang[ns[j].id()];if(j===0)b+=2*Math.PI;
      var gap=b-a,want=(need[i]+need[j])/2;if(gap<want-1e-6){var d=(want-gap)/2;ang[ns[i].id()]-=d;ang[ns[j].id()]+=d;moved=true}}
     if(!moved)break}
    ns.forEach(function(n,i){var r=R+(stag&&i%2?150:0);pos[n.id()]={x:r*Math.cos(ang[n.id()]),y:r*Math.sin(ang[n.id()])}});
   }
   prevR=R+(stag?150:0)});
  return pos}

 function lay(){
  var c=cy.getElementById(sel.value);real().removeClass('center lr ll lt');c.addClass('center');
  document.getElementById('sub').textContent=sub();
  var dist={};real().union(cy.edges()).bfs({roots:c,visit:function(v,e,u,i,depth){dist[v.id()]=depth}});
  // „păpădie”: entitatea legată indirect prin alta (Accent TV prin Telesistem TV) iese ca „sămânță” din părintele ei, pe cercul următor
  var seedOf={};cy.edges('.seed,.branch').removeClass('seed branch');
  cy.edges('[ee=1]').forEach(function(h){var a=h.source(),b=h.target();
   var ea=c.edgesWith(a).filter('[ee=0]'),eb=c.edgesWith(b).filter('[ee=0]');if(!ea.length||!eb.length)return;
   var da=ea[0].data('d'),db=eb[0].data('d');
   if(da&&!db&&dist[b.id()]===1){dist[b.id()]=2;seedOf[b.id()]=a.id();eb.addClass('seed');h.addClass('branch')}
   else if(db&&!da&&dist[a.id()]===1){dist[a.id()]=2;seedOf[a.id()]=b.id();ea.addClass('seed');h.addClass('branch')}});
  cy.edges('[ee=0]').forEach(function(e){var ds=dist[e.source().id()],dt=dist[e.target().id()];ds=ds==null?99:ds;dt=dt==null?99:dt;
   var out=ds<=dt?e.target():e.source();e.removeClass('fwd rev').addClass(ds<=dt?'fwd':'rev');e.data('off',out.data('size')/2+30)});
  var kind=document.getElementById('layout').value;
  cy.remove('.aux');real().removeClass('lb');cy.edges().removeClass('bund taxi');
  document.getElementById('la').hidden=kind!=='la';
  if(kind!=='la'){real().removeClass('hid hit');cy.elements().removeClass('faded')}
  if(kind!=='radial')cy.edges('.seed,.branch').removeClass('seed branch');
  var pos=null;
  if(kind==='radial')pos=radial(c,dist);
  else if(kind==='cti')pos=cti(c);
  else if(kind==='ego')pos=ego(c);
  else if(kind==='bundle')pos=bundle(c);
  else if(kind==='tree')pos=tree(c);
  if(pos){
   if(kind!=='cti'&&kind!=='tree')real().forEach(function(n){if(n.same(c))return;var p=pos[n.id()],a=Math.atan2(p.y,p.x),cs=Math.cos(a);n.addClass(cs>.42?'lr':cs<-.42?'ll':Math.sin(a)<0?'lt':'lb')});
   var L=real().layout({name:'preset',positions:function(n){return pos[n.id()]},animate:true,animationDuration:450,fit:false});
   L.one('layoutstop',function(){placeBadge();if(kind==='bundle')bend();fit()});L.run();
  }else{
   var rn=real(),N=rn.length;rn.forEach(function(n,i){n.position(n.same(c)?{x:0,y:0}:{x:420*Math.cos(i*2*Math.PI/N),y:420*Math.sin(i*2*Math.PI/N)})});
   rn.union(cy.edges()).layout({name:'cose',randomize:false,initialTemp:1000,coolingFactor:.97,idealEdgeLength:function(e){return e.data('pp')?170:140},nodeRepulsion:function(){return 260000},nodeOverlap:40,gravity:.25,numIter:2500,nodeDimensionsIncludeLabels:true,animate:false,fit:false}).run();
   placeBadge();fit()}
 }
 // Arbore ierarhic: nodul central sus, câte o coloană pe categorie, ramuri în unghi drept (organigramă)
 function tree(c){var pos={},G=groups(c),cols=[];pos[c.id()]={x:0,y:0};
  G.forEach(function(g){for(var i=0;i<g.ns.length;i+=7)cols.push({t:g.t,ns:g.ns.slice(i,i+7),first:i===0})});
  var W=400,n=cols.length;
  cols.forEach(function(col,k){var x=(k-(n-1)/2)*W,left=x<0;
   if(col.first)aux('th'+k,'clab',x+(left?-40:40),c.data('size')/2+120,{label:D.tipuri[col.t].nume,col:COL[col.t],size:tagw(col.t)});
   col.ns.forEach(function(nd,i){pos[nd.id()]={x:x,y:c.data('size')/2+230+i*125};nd.addClass(left?'ll':'lr')})});
  c.connectedEdges('[ee=0]').addClass('taxi');
  return pos}
 function aux(id,cls,x,y,data){var d={id:'__'+id,label:'',img:'',col:'#334155',size:10};for(var k in data)d[k]=data[k];
  cy.add({group:'nodes',data:d,classes:'aux '+cls,position:{x:x,y:y},grabbable:false,selectable:false})}
 function groups(c){var g={};real().forEach(function(n){if(n.same(c))return;(g[n.data('tip')]=g[n.data('tip')]||[]).push(n)});
  return ORD.filter(function(t){return g[t]}).map(function(t){return {t:t,ns:g[t].sort(function(a,b){return b.data('deg')-a.data('deg')||(a.data('label')<b.data('label')?-1:1)})}})}
 function tagw(t){return Math.min(320,D.tipuri[t].nume.length*8.6+34)}

 // Graf CTI: fiecare categorie e un grup (ca într-un graf de amenințări), grupurile în jurul nodului central
 function cti(c){var pos={},G=groups(c);pos[c.id()]={x:0,y:0};
  // în grup: primul nod în mijloc, restul pe inele de 6, 12, 18...
  G.forEach(function(g){var n=g.ns.length,k=0,left=n-1;while(left>0){k++;left-=6*k}g.r=n===1?90:k*150+95});
  var tot=G.reduce(function(a,g){return a+2*g.r+90},0),R=Math.max(c.data('size')/2+260,tot/(2*Math.PI)),acc=0;
  if(G.length===1)R=0;
  G.forEach(function(g,k){var a=-Math.PI/2+(acc+g.r+45)/tot*2*Math.PI;acc+=2*g.r+90;
   var R2=R+g.r*.35,gx=R2*Math.cos(a),gy=R2*Math.sin(a);
   if(G.length===1){gx=0;gy=c.data('size')/2+g.r+120}
   var ring=1;pos[g.ns[0].id()]={x:gx,y:gy};
   for(var i=1;i<g.ns.length;){var m=Math.min(6*ring,g.ns.length-i);
    for(var j=0;j<m;j++){var th=a+Math.PI+j*2*Math.PI/m+(ring%2?0:Math.PI/m);pos[g.ns[i+j].id()]={x:gx+ring*150*Math.cos(th),y:gy+ring*150*Math.sin(th)}}
    i+=m;ring++}
   aux('hull'+k,'hull',gx,gy,{size:2*g.r,col:COL[g.t]});
   aux('cl'+k,'clab',gx,gy-g.r-4,{label:D.tipuri[g.t].nume,col:COL[g.t],size:tagw(g.t)})});
  return pos}

 // Rețea ego concentrică: un cerc pentru fiecare categorie, de la persoane spre sancțiuni
 function ego(c){var pos={},G=groups(c),r=c.data('size')/2+40;pos[c.id()]={x:0,y:0};
  G.sort(function(a,b){return a.ns.length-b.ns.length||ORD.indexOf(a.t)-ORD.indexOf(b.t)}); // inelele mici în interior, cele mari în afară
  G.forEach(function(g,k){var tot=g.ns.reduce(function(a,n){return a+slot(n)},0);
   r=Math.max(r+(k?150:170),tot/(2*Math.PI));var st=2*Math.PI/g.ns.length,off=-Math.PI/2+st/2+k*.55;
   g.ns.forEach(function(n,i){var a=off+i*st;pos[n.id()]={x:r*Math.cos(a),y:r*Math.sin(a)}});
   aux('ring'+k,'guide',0,0,{size:2*r});
   var al=off-st/2;aux('rl'+k,'clab',r*Math.cos(al),r*Math.sin(al),{label:D.tipuri[g.t].nume,col:COL[g.t],size:tagw(g.t)})});
  return pos}

 // Fascicule de muchii: toate nodurile pe un cerc, grupate pe categorii; liniile se curbează spre centru și se adună în fascicule
 function bundle(c){var pos={},G=groups(c);G.forEach(function(g){if(g.t==='sanctionat')g.ns.unshift(c)});
  if(!G.some(function(g){return g.t==='sanctionat'}))G.unshift({t:'sanctionat',ns:[c]});
  var GAP=120,tot=0;G.forEach(function(g){g.w=g.ns.reduce(function(a,n){return a+n.data('size')+46},0);tot+=g.w+GAP});
  var R=Math.max(340,tot/(2*Math.PI)),acc=0;
  G.forEach(function(g,k){var a0=acc;g.ns.forEach(function(n){var w=n.data('size')+46,a=-Math.PI/2+(acc+w/2)/tot*2*Math.PI;acc+=w;pos[n.id()]={x:R*Math.cos(a),y:R*Math.sin(a)}});
   var am=-Math.PI/2+((a0+acc)/2)/tot*2*Math.PI;acc+=GAP;
   aux('bl'+k,'clab',(R-110)*Math.cos(am),(R-110)*Math.sin(am),{label:D.tipuri[g.t].nume,col:COL[g.t],size:tagw(g.t)})});
  return pos}
 function bend(){cy.edges().forEach(function(e){var p=e.source().position(),q=e.target().position();
   var mx=(p.x+q.x)/2,my=(p.y+q.y)/2,dx=q.x-p.x,dy=q.y-p.y,L=Math.hypot(dx,dy)||1,nx=-dy/L,ny=dx/L;
   e.data('cpd',-(mx*nx+my*ny)*.82)});cy.edges().addClass('bund')}

 // Analiză de legături: căutare, filtre pe categorii, dublu-clic = extinde vecinii
 var hidden={};
 document.getElementById('chips').innerHTML=ORD.filter(function(t){return D.tipuri[t]}).map(function(t){return '<button data-t="'+t+'" style="border-color:'+COL[t]+'">'+esc(D.tipuri[t].nume)+'</button>'}).join('');
 document.getElementById('chips').onclick=function(ev){var b=ev.target.closest('button');if(!b)return;var t=b.dataset.t;hidden[t]=!hidden[t];b.classList.toggle('off',hidden[t]);
  real().filter(function(n){return n.data('tip')===t&&!n.hasClass('center')}).toggleClass('hid',!!hidden[t])};
 document.getElementById('q').oninput=function(){var v=this.value.trim().toLowerCase();real().removeClass('hit');cy.elements().removeClass('faded');if(!v)return;
  var m=real().filter(function(n){return n.data('label').toLowerCase().indexOf(v)>=0});if(!m.length)return;
  cy.elements().addClass('faded');m.addClass('hit').closedNeighborhood().removeClass('faded');badge.removeClass('faded')};
 document.getElementById('q').onkeydown=function(ev){if(ev.key==='Enter'){var m=cy.nodes('.hit');if(m.length)cy.animate({center:{eles:m[0]},zoom:Math.max(cy.zoom(),1)},{duration:300})}};
 cy.on('dbltap','node',function(ev){if(document.getElementById('layout').value!=='la')return;var n=ev.target;if(n.hasClass('aux')||n.hasClass('badge'))return;
  var id=n.id(),p=n.position(),add=[],k=0;
  D.legaturi.forEach(function(l,i){if(l.s!==id&&l.t!==id)return;var o=l.s===id?l.t:l.s;if(cy.getElementById('e'+i).length)return;
   if(!cy.getElementById(o).length){var b=byId[o];k++;add.push({group:'nodes',data:{id:o,label:b.nume,tip:b.tip,col:COL[b.tip]||'#94A3B8',img:b.img||'',deg:1,size:b.tip==='sanctionat'?66:54},position:{x:p.x+Math.cos(k)*160,y:p.y+Math.sin(k)*160}})}
   add.push({group:'edges',data:{id:'e'+i,source:l.s,target:l.t,li:i,d:l.d?1:0,pp:byId[l.s].tip==='sanctionat'&&byId[l.t].tip==='sanctionat'?1:0,ee:0,r:l.r||'',off:40,cpd:0},classes:'fwd'})});
  n.addClass('exp');if(!add.length)return;cy.add(add);
  real().union(cy.edges()).layout({name:'cose',idealEdgeLength:function(e){return e.data('pp')?170:140},nodeRepulsion:function(){return 260000},nodeOverlap:40,gravity:.25,numIter:1500,randomize:false,nodeDimensionsIncludeLabels:true,animate:true,animationDuration:500,fit:false}).one('layoutstop',function(){placeBadge();fit(true)}).run()});
 // încadrare în zona liberă: sub titlu, la stânga legendei (pe ecran lat)
 function view(){var w=cy.width(),h=cy.height(),wide=w>=1100,mob=w<640;
  var la=!document.getElementById('la').hidden&&wide;
  var x0=mob?12:(la?370:24),x1=wide?w-380:w-24,y0=mob?150:(wide?118:100),y1=h-(mob?130:84);return {x0:x0,x1:x1,y0:y0,y1:y1}}
 function fit(anim){var v=view(),bb=cy.elements().boundingBox();
  var z=Math.max(cy.minZoom(),Math.min(2,(v.x1-v.x0)/bb.w,(v.y1-v.y0)/bb.h));
  var pan={x:(v.x0+v.x1)/2-z*(bb.x1+bb.w/2),y:(v.y0+v.y1)/2-z*(bb.y1+bb.h/2)};
  if(anim)cy.animate({zoom:z,pan:pan},{duration:300});else cy.viewport({zoom:z,pan:pan})}
 sel.onchange=lay;document.getElementById('layout').onchange=lay;
 document.getElementById('fit').onclick=function(){fit(true)};window.addEventListener('resize',function(){fit()});
 document.getElementById('roles').onchange=function(){cy.edges().toggleClass('nolab',!this.checked)};
 lay();

 // legenda (aceeași în pagină și în imaginea 4K)
 var types={},has={d:0,i:0,pp:0,ee:0};
 real().forEach(function(n){types[n.data('tip')]=1});
 cy.edges().forEach(function(e){if(e.data('ee'))has.ee=1;else if(e.data('pp'))has.pp=1;else if(e.data('d'))has.d=1;else has.i=1});
 var LEG=[['h','Noduri']].concat(ORD.filter(function(t){return types[t]}).map(function(t){return ['dot',COL[t],D.tipuri[t].nume]}));
 LEG.push(['ring',ORANGE,'nod central']);LEG.push(['h','Legături']);
 if(has.d)LEG.push(['line',DIRECT,'legătură directă: fișa descrie o relație',0,2.4]);
 if(has.i)LEG.push(['line',INDIRECT,'legătură indirectă: prin altă entitate sau doar menționată',1,2]);
 if(has.pp)LEG.push(['line',BLUE,'legătură între două persoane din registru',0,4.5]);
 if(has.ee)LEG.push(['line',HIER,'ramură păpădie: legătură indirectă prin altă entitate',0,2.4]);
 LEG.push(['pill','rol','rolul din fișă (ex. administrare, redactor-șef, sancțiuni)']);
 LEG.push(['arrow',DIRECT,'săgeata pleacă de la nodul central spre exterior']);
 function lsvg(col,dash,w,arrow){return '<svg width="38" height="12"><line x1="1" y1="6" x2="'+(arrow?29:37)+'" y2="6" stroke="'+col+'" stroke-width="'+w+'"'+(dash?' stroke-dasharray="6 5"':'')+'/>'+(arrow?'<path d="M28 1 37 6 28 11z" fill="'+col+'"/>':'')+'</svg>'}
 document.getElementById('legbody').innerHTML=LEG.map(function(l){
  if(l[0]==='h')return '<h4>'+l[1]+'</h4>';
  if(l[0]==='dot')return '<div class="r"><i class="dot" style="border-color:'+l[1]+'"></i>'+esc(l[2])+'</div>';
  if(l[0]==='ring')return '<div class="r"><i class="dot" style="border-color:'+l[1]+';box-shadow:0 0 8px '+l[1]+'"></i>'+esc(l[2])+'</div>';
  if(l[0]==='line')return '<div class="r">'+lsvg(l[1],l[3],Math.min(l[4],4))+esc(l[2])+'</div>';
  if(l[0]==='pill')return '<div class="r"><span class="pill">'+l[1]+'</span>'+esc(l[2])+'</div>';
  return '<div class="r">'+lsvg(l[1],0,2.4,1)+esc(l[2])+'</div>'}).join('');

 var panel=document.getElementById('panel');
 function show(h){panel.innerHTML='<button class="x" aria-label="Închide">×</button>'+h;panel.style.display='block';panel.querySelector('.x').onclick=function(){panel.style.display='none';cy.elements().removeClass('faded')}}
 cy.on('tap','node',function(ev){var n=ev.target;if(n.hasClass('badge'))return;var d=byId[n.id()];cy.elements().addClass('faded');n.closedNeighborhood().removeClass('faded');badge.removeClass('faded');
  var h='<h3>'+esc(d.nume)+'</h3><p class="muted">'+esc(D.tipuri[d.tip].nume)+' · '+n.degree()+' legături în schemă</p>';
  if(d.tip==='sanctionat')h+='<p>'+esc(d.info||'')+'</p><p><a href="/persoane/'+d.id+'/" target="_blank">Pagina persoanei</a> · <a href="/fise/'+d.id+'.html" target="_blank">Fișa completă</a></p>';
  h+='<p><b>Legat de:</b> '+n.connectedEdges().map(function(e){var m=e.source().same(n)?e.target():e.source();return esc(m.data('label'))+(e.data('r')?' <span class="muted">('+esc(e.data('r'))+')</span>':'')}).join(', ')+'</p>';show(h)});
 cy.on('tap','edge',function(ev){var e=ev.target;cy.elements().addClass('faded');e.removeClass('faded');e.connectedNodes().removeClass('faded');badge.removeClass('faded');
  if(e.data('ee')){var hh=D.ierarhie[e.data('hi')];
   show('<h3>'+esc(byId[hh.s].nume)+' → '+esc(byId[hh.t].nume)+'</h3><span class="role">'+esc(hh.r)+'</span><p class="muted">Relație între entități, folosită pentru direct/indirect: un rol de administrare la '+esc(byId[hh.s].nume)+' face legătura cu '+esc(byId[hh.t].nume)+' indirectă; un rol editorial la '+esc(byId[hh.t].nume)+' face legătura cu '+esc(byId[hh.s].nume)+' indirectă.</p>'+(hh.sursa?'<blockquote>'+esc(hh.sursa)+'</blockquote>':''));return}
  var l=D.legaturi[e.data('li')],a=byId[l.s],b=byId[l.t],src=a.tip==='sanctionat'?a:b;
  var h='<h3>'+esc(a.nume)+' — '+esc(b.nume)+'</h3>'+(l.r?'<span class="role">'+esc(l.r)+'</span>':'')+'<p class="muted">'+(l.d?'Legătură directă: fișa descrie o relație':l.via?'Legătură indirectă, prin '+esc(byId[l.via]?byId[l.via].nume:l.via):'Legătură indirectă: doar menționat în fișă')+(l.n?' · apare de '+l.n+' ori':'')+'</p>'+
   (l.ev||[]).map(function(s){return '<blockquote>'+esc(s)+'</blockquote>'}).join('')+'<p><a href="/fise/'+src.id+'.html" target="_blank">Deschide fișa: '+esc(src.nume)+'</a></p>';show(h)});
 cy.on('tap',function(ev){if(ev.target===cy){panel.style.display='none';cy.elements().removeClass('faded')}});

 // export 4K (3840×2160, 16:9)
 document.getElementById('png').onclick=function(){var btn=this;btn.disabled=true;btn.textContent='Se pregătește…';
  cy.elements().removeClass('faded');cy.elements().unselect();panel.style.display='none';
  var W=3840,H=2160,pad=120,top=250,LW=1180,lh=58;
  var rows=LEG.length,LH=rows*lh+150-LEG.filter(function(l){return l[0]==='h'}).length*8;
  var GW=W-2*pad-LW-80,GH=H-top-pad-40;
  var bb=cy.elements().boundingBox(),scale=Math.min(GW/bb.w,GH/bb.h,6);
  var blob=cy.png({output:'blob',full:true,scale:scale,maxWidth:GW,maxHeight:GH});
  var img=new Image();img.onload=function(){var cv=document.createElement('canvas');cv.width=W;cv.height=H;var g=cv.getContext('2d');
   g.fillStyle='#0F172A';g.fillRect(0,0,W,H);
   var gx=pad+GW/2,gy=top+GH/2,rg=g.createRadialGradient(gx,gy,0,gx,gy,1500);rg.addColorStop(0,'rgba(51,65,85,.55)');rg.addColorStop(.45,'rgba(30,41,59,.35)');rg.addColorStop(1,'rgba(15,23,42,0)');
   g.fillStyle=rg;g.fillRect(0,0,W,H);
   var og=g.createRadialGradient(gx,gy,0,gx,gy,700);og.addColorStop(0,'rgba(249,115,22,.07)');og.addColorStop(1,'rgba(249,115,22,0)');g.fillStyle=og;g.fillRect(0,0,W,H);
   g.drawImage(img,pad+(GW-img.width)/2,top+(GH-img.height)/2);
   g.fillStyle=ORANGE;g.beginPath();g.roundRect(pad,92,12,118,6);g.fill();
   g.textBaseline='alphabetic';g.textAlign='left';g.fillStyle='#FFFFFF';g.font='800 76px '+FONT;g.fillText('Schema conexiunilor — %(titlu)s',pad+44,160);
   g.fillStyle='#94A3B8';g.font='500 38px '+FONT;g.fillText(sub(),pad+44,212);
   var bx=W-pad-LW,by=H-pad-LH;
   g.save();g.shadowColor='rgba(2,6,23,.7)';g.shadowBlur=80;g.shadowOffsetY=20;g.fillStyle='rgba(30,41,59,.78)';g.beginPath();g.roundRect(bx,by,LW,LH,36);g.fill();g.restore();
   g.strokeStyle='rgba(148,163,184,.28)';g.lineWidth=2.5;g.beginPath();g.roundRect(bx,by,LW,LH,36);g.stroke();
   g.fillStyle='#FFFFFF';g.font='800 46px '+FONT;g.fillText('Legendă',bx+48,by+78);
   var y=by+78+lh,x0=bx+48,tx=bx+150;
   LEG.forEach(function(l){var cy_=y-12;
    if(l[0]==='h'){g.fillStyle='#94A3B8';g.font='700 26px '+FONT;g.fillText(l[1].toUpperCase(),x0,y);y+=lh-8;return}
    g.font='500 32px '+FONT;
    if(l[0]==='dot'||l[0]==='ring'){g.fillStyle='#1E293B';g.strokeStyle=l[1];g.lineWidth=l[0]==='ring'?8:6;if(l[0]==='ring'){g.save();g.shadowColor=l[1];g.shadowBlur=24}
     g.beginPath();g.arc(x0+40,cy_,17,0,7);g.fill();g.stroke();if(l[0]==='ring')g.restore()}
    else if(l[0]==='line'||l[0]==='arrow'){g.strokeStyle=l[1];g.lineWidth=Math.max(4,(l[4]||2.4)*2);g.setLineDash(l[3]?[16,12]:[]);g.beginPath();g.moveTo(x0,cy_);g.lineTo(x0+(l[0]==='arrow'?64:84),cy_);g.stroke();g.setLineDash([]);
     if(l[0]==='arrow'){g.fillStyle=l[1];g.beginPath();g.moveTo(x0+60,cy_-14);g.lineTo(x0+86,cy_);g.lineTo(x0+60,cy_+14);g.fill()}}
    else if(l[0]==='pill'){g.fillStyle='#0B1220';g.strokeStyle='#475569';g.lineWidth=2.5;g.beginPath();g.roundRect(x0,cy_-22,84,42,10);g.fill();g.stroke();g.fillStyle='#E2E8F0';g.font='700 26px '+FONT;g.textAlign='center';g.fillText(l[1],x0+42,cy_+9);g.textAlign='left';g.font='500 32px '+FONT}
    g.fillStyle='#CBD5E1';g.fillText(l[2],tx,y);y+=lh});
   g.fillStyle='#64748B';g.font='500 27px '+FONT;
   g.fillText('O conexiune înseamnă că fișa menționează entitatea; nu este, prin ea însăși, dovadă de vinovăție. Se aplică prezumția de nevinovăție.',pad,H-56);
   cv.toBlob(function(b){var a=document.createElement('a');a.href=URL.createObjectURL(b);a.download='conexiuni_'+sel.value+'_4K.png';document.body.appendChild(a);a.click();
    setTimeout(function(){URL.revokeObjectURL(a.href);a.remove()},2000);btn.disabled=false;btn.textContent='Descarcă imagine 4K'},'image/png')};
  img.src=URL.createObjectURL(blob)};
}})();
</script></body></html>"""
