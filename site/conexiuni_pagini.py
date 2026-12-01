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

GRAF_HTML = """<!doctype html><html lang="ro"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><meta name="robots" content="noindex,nofollow">
<title>Schema conexiunilor · %(titlu)s</title>
<style>
:root{--bg:#f4f7fb;--card:#fff;--ink:#1d2f45;--muted:#5b6f86;--line:#d6e1ee;--brand:#142f50;--accent:#1458a4;--chip:#e3ecf7}
@media (prefers-color-scheme:dark){:root{--bg:#0f1824;--card:#16233a;--ink:#e3ebf5;--muted:#9db0c8;--line:#26395a;--brand:#0b1a2d;--accent:#7fb3f5;--chip:#1f3150}}
*{box-sizing:border-box}html,body{margin:0;height:100%%;background:var(--bg);color:var(--ink);font:14px/1.5 system-ui,-apple-system,Segoe UI,sans-serif}
header{background:var(--brand);color:#fff;padding:10px 16px;display:flex;flex-wrap:wrap;gap:8px 14px;align-items:center}
header a{color:#cfe0f3;text-decoration:none}header b{font-size:15px}
.tb{display:flex;flex-wrap:wrap;gap:8px;align-items:center;margin-left:auto}
.tb label{font-size:13px;color:#cfe0f3}
.tb select,.tb button{font:inherit;font-size:13px;border-radius:8px;border:1px solid #ffffff44;background:#ffffff14;color:#fff;padding:6px 10px;max-width:240px}
.tb select option{color:#000}.tb button{cursor:pointer}.tb button.main{background:#fff;color:var(--brand);font-weight:700}
#wrap{position:relative;height:calc(100%% - 56px)}
#cy{position:absolute;inset:0}
#legend{position:absolute;right:12px;bottom:12px;background:var(--card);border:1px solid var(--line);border-radius:12px;padding:8px 12px;font-size:12.5px;max-width:280px}
#legend div{display:flex;align-items:center;gap:8px;margin:3px 0}#legend i{width:14px;height:14px;border-radius:50%%;display:inline-block;flex:none}#legend b{display:block;margin-bottom:2px}#legend svg{flex:none}
#panel{position:absolute;right:12px;top:12px;width:min(380px,calc(100%% - 24px));max-height:calc(100%% - 290px);min-height:120px;overflow:auto;background:var(--card);border:1px solid var(--line);border-radius:14px;padding:14px 16px;box-shadow:0 8px 30px #0000002a;display:none}
#panel h3{margin:0 0 6px;font-size:16px}#panel .x{float:right;border:0;background:none;font-size:20px;cursor:pointer;color:var(--muted)}
#panel blockquote{margin:8px 0;padding:6px 10px;border-left:3px solid var(--accent);background:var(--chip);border-radius:6px}
#panel a{color:var(--accent)}
#hint{position:absolute;left:50%%;top:10px;transform:translateX(-50%%);background:var(--card);border:1px solid var(--line);border-radius:20px;padding:4px 12px;font-size:12.5px;color:var(--muted)}
@media (max-width:640px){#legend{display:none}header{padding:8px 12px}}
</style></head><body>
<header><a href="/conexiuni/">← Selecția</a><b>Schema conexiunilor</b>
<div class="tb"><label for="center">Nod central</label><select id="center"></select>
<select id="layout"><option value="cose">Rețea (recomandat)</option><option value="concentric">Cercuri în jurul nodului central</option><option value="breadthfirst">Arbore de la nodul central</option></select>
<button id="fit">Încadrează</button><button id="png" class="main">Descarcă imagine 4K</button></div></header>
<div id="wrap"><div id="cy"></div><div id="hint">Trage nodurile, rotița = zoom. Clic pe un nod sau pe o linie pentru detalii.</div>
<div id="legend"></div><div id="panel"></div></div>
<script src="/js/cytoscape.min.js"></script>
<script>
(function(){
var DARK=matchMedia('(prefers-color-scheme: dark)').matches;
function esc(s){return String(s).replace(/[&<>"]/g,function(c){return{'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]})}
var q={};location.hash.slice(1).split('&').forEach(function(kv){var p=kv.split('=');q[p[0]]=(p[1]||'').split('.').filter(Boolean).map(Number)});
fetch('/conexiuni/date.json').then(function(r){return r.json()}).then(run);
function run(D){
 var pick=new Set([].concat(q.p||[],q.e||[]).map(function(i){return D.noduri[i]&&D.noduri[i].id}).filter(Boolean));
 var persons=new Set((q.p||[]).map(function(i){return D.noduri[i]&&D.noduri[i].id}).filter(Boolean));
 if(!persons.size){document.getElementById('hint').textContent='Nicio persoană selectată. Întoarce-te la selecție.';return}
 var els=[],deg={},byId={};
 D.noduri.forEach(function(n){byId[n.id]=n});
 D.legaturi.forEach(function(l,i){if(!pick.has(l.s)||!pick.has(l.t))return;
  if(!persons.has(l.s)&&!persons.has(l.t))return;
  deg[l.s]=(deg[l.s]||0)+1;deg[l.t]=(deg[l.t]||0)+1;
  els.push({group:'edges',data:{id:'e'+i,source:l.s,target:l.t,n:l.n,w:Math.min(9,1.4+Math.log2(l.n+1)*1.3),pp:byId[l.s].tip==='sanctionat'&&byId[l.t].tip==='sanctionat'?1:0,li:i,d:l.d?1:0}})});
 pick.forEach(function(id){var n=byId[id];var c=D.tipuri[n.tip].culoare;
  els.push({group:'nodes',data:{id:id,label:n.nume,tip:n.tip,col:c,img:n.img||'',deg:deg[id]||0,
   size:n.tip==='sanctionat'?Math.min(110,64+(deg[id]||0)*3):Math.min(92,54+(deg[id]||0)*6)}})});
 var ink=DARK?'#e3ebf5':'#1d2f45',halo=DARK?'#0f1824':'#ffffff';
 var cy=cytoscape({container:document.getElementById('cy'),elements:els,wheelSensitivity:.25,minZoom:.1,maxZoom:4,
  style:[
   {selector:'node',style:{'background-color':'data(col)',width:'data(size)',height:'data(size)',label:'data(label)','font-size':15,'font-weight':600,color:ink,
     'text-valign':'bottom','text-margin-y':6,'text-wrap':'wrap','text-max-width':150,'text-outline-color':halo,'text-outline-width':3,'border-width':2,'border-color':halo}},
   {selector:'node[tip!="sanctionat"]',style:{shape:'round-rectangle','font-size':14,'font-weight':600}},
   {selector:'node[tip="tara"]',style:{shape:'ellipse'}},
   {selector:'node[tip="sanctiuni"]',style:{shape:'round-hexagon'}},
   {selector:'node[tip="persoana"]',style:{shape:'ellipse'}},
   {selector:'node[tip="sanctionat"]',style:{'border-width':4,'border-color':'data(col)','font-size':16,'font-weight':700}},
   {selector:'node[img!=""]',style:{'background-image':'data(img)','background-fit':'contain','background-width':'80%%','background-height':'80%%','background-color':'#ffffff','border-width':3,'border-color':'data(col)'}},
   {selector:'node[tip="sanctionat"][img!=""]',style:{'background-fit':'cover','background-width':'100%%','background-height':'100%%','background-position-y':'25%%','background-color':'#dfe8f3','border-width':4}},
   {selector:'node.center',style:{'border-width':7,'border-color':'#f59e0b','font-size':16}},
   {selector:'edge',style:{width:'data(w)','line-color':DARK?'#5b7194':'#9fb3cc','curve-style':'bezier',opacity:.85}},
   {selector:'edge[pp=1]',style:{'line-color':'#1d4ed8',opacity:.9}},
   {selector:'edge[d=0]',style:{'line-style':'dashed','line-dash-pattern':[9,7],width:2,opacity:.75}},
   {selector:'.faded',style:{opacity:.12}},
   {selector:'node:selected',style:{'border-color':'#f59e0b','border-width':6}},
   {selector:'edge:selected',style:{'line-color':'#f59e0b',opacity:1}}]});
 var sel=document.getElementById('center');
 var ordered=cy.nodes().sort(function(a,b){return (b.data('tip')==='sanctionat')-(a.data('tip')==='sanctionat')||b.data('deg')-a.data('deg')});
 ordered.forEach(function(n){var o=document.createElement('option');o.value=n.id();o.textContent=n.data('label');sel.appendChild(o)});
 var center=ordered[0];sel.value=center.id();
 function lay(){var c=cy.getElementById(sel.value);cy.nodes().removeClass('center');c.addClass('center');
  var dist={};cy.elements().bfs({roots:c,visit:function(v,e,u,i,depth){dist[v.id()]=depth}});
  var kind=document.getElementById('layout').value,opt;
  if(kind==='concentric')opt={name:'concentric',concentric:function(n){if(n.same(c))return 100;var d=dist[n.id()];if(d==null)return 10;return n.data('tip')==='sanctionat'?(d<=1?80:50):(d<=1?60:30)},levelWidth:function(){return 1},minNodeSpacing:28,spacingFactor:1.05,startAngle:-Math.PI/2};
  else if(kind==='breadthfirst')opt={name:'breadthfirst',roots:c,spacingFactor:1.15,directed:false};
  else opt={name:'cose',idealEdgeLength:function(e){return e.data('pp')?150:120},nodeRepulsion:function(){return 220000},nodeOverlap:40,gravity:.25,numIter:2500,randomize:false,nodeDimensionsIncludeLabels:true};
  opt.animate=cy.nodes().length<150;opt.animationDuration=500;opt.padding=40;cy.layout(opt).run()}
 setTimeout(function(){var h=document.getElementById('hint');if(h)h.style.display='none'},8000);sel.onchange=lay;document.getElementById('layout').onchange=lay;lay();
 document.getElementById('fit').onclick=function(){cy.animate({fit:{padding:40}},{duration:300})};
 var types={};cy.nodes().forEach(function(n){types[n.data('tip')]=1});
 var LINES=[['solid','#9fb3cc','legătură directă: fișa descrie o relație'],['dashed','#9fb3cc','legătură indirectă: entitatea e doar menționată în fișă'],['solid','#1d4ed8','legătură între două persoane din registru']];
 function lineSvg(st,col){return '<svg width="34" height="10"><line x1="1" y1="5" x2="33" y2="5" stroke="'+col+'" stroke-width="3"'+(st==='dashed'?' stroke-dasharray="7 5"':'')+'/></svg>'}
 var shownTypes=Object.keys(D.tipuri).filter(function(t){return types[t]});
 document.getElementById('legend').innerHTML='<b>Legendă</b>'+shownTypes.map(function(t){return '<div><i style="background:'+D.tipuri[t].culoare+'"></i>'+esc(D.tipuri[t].nume)+'</div>'}).join('')+
  LINES.map(function(l){return '<div>'+lineSvg(l[0],l[1])+esc(l[2])+'</div>'}).join('')+'<div><i style="background:#fff;border:3px solid #f59e0b"></i>nod central</div>';
 var panel=document.getElementById('panel');
 function show(h){panel.innerHTML='<button class="x" aria-label="Închide">×</button>'+h;panel.style.display='block';panel.querySelector('.x').onclick=function(){panel.style.display='none';cy.elements().removeClass('faded')}}
 cy.on('tap','node',function(ev){var n=ev.target,d=byId[n.id()];cy.elements().addClass('faded');n.closedNeighborhood().removeClass('faded');
  var h='<h3>'+esc(d.nume)+'</h3><p class="muted">'+esc(D.tipuri[d.tip].nume)+' · '+n.degree()+' legături în schemă</p>';
  if(d.tip==='sanctionat')h+='<p>'+esc(d.info||'')+'</p><p><a href="/persoane/'+d.id+'/" target="_blank">Pagina persoanei</a> · <a href="/fise/'+d.id+'.html" target="_blank">Fișa completă</a></p>';
  h+='<p><b>Legat de:</b> '+n.neighborhood('node').map(function(m){return esc(m.data('label'))}).join(', ')+'</p>';show(h)});
 cy.on('tap','edge',function(ev){var e=ev.target,l=D.legaturi[e.data('li')];cy.elements().addClass('faded');e.removeClass('faded');e.connectedNodes().removeClass('faded');
  var a=byId[l.s],b=byId[l.t],src=a.tip==='sanctionat'?a:b;
  var h='<h3>'+esc(a.nume)+' — '+esc(b.nume)+'</h3><p class="muted">'+(l.d?'Legătură directă: fișa descrie o relație':'Legătură indirectă: doar menționat în fișă')+' · apare de '+l.n+' ori</p>'+(l.ev||[]).map(function(s){return '<blockquote>'+esc(s)+'</blockquote>'}).join('')+
   '<p><a href="/fise/'+src.id+'.html" target="_blank">Deschide fișa: '+esc(src.nume)+'</a></p>';show(h)});
 cy.on('tap',function(ev){if(ev.target===cy){panel.style.display='none';cy.elements().removeClass('faded')}});
 document.getElementById('png').onclick=function(){var btn=this;btn.disabled=true;btn.textContent='Se pregătește…';
  cy.elements().removeClass('faded');cy.elements().unselect();
  var W=3840,H=2160,pad=90,top=150;
  var GW=W-2*pad-1040;var bb=cy.elements().boundingBox();var scale=Math.min(GW/bb.w,(H-top-pad)/bb.h,12);
  var blob=cy.png({output:'blob',full:true,scale:scale,bg:DARK?'#0f1824':'#ffffff',maxWidth:GW,maxHeight:H-top-pad});
  var img=new Image();img.onload=function(){var c=document.createElement('canvas');c.width=W;c.height=H;var g=c.getContext('2d');
   g.fillStyle=DARK?'#0f1824':'#ffffff';g.fillRect(0,0,W,H);
   g.drawImage(img,pad+(GW-img.width)/2,top+(H-top-pad-img.height)/2);
   g.fillStyle=DARK?'#e3ebf5':'#142f50';g.font='700 54px system-ui,sans-serif';g.fillText('Schema conexiunilor — %(titlu)s',pad,90);
   g.font='32px system-ui,sans-serif';g.fillStyle=DARK?'#9db0c8':'#5b6f86';
   g.fillText('Nod central: '+cy.getElementById(sel.value).data('label')+' · generat '+new Date().toLocaleDateString('ro-RO')+' · sursa: fișele OSINT 2026',pad,134);
   var rows=shownTypes.length+LINES.length+1,lh=44,bw=1000,bh=rows*lh+80,bx=W-pad-bw,by=H-pad-bh+40;
   g.fillStyle=DARK?'#16233a':'#f4f7fb';g.strokeStyle=DARK?'#26395a':'#d6e1ee';g.lineWidth=3;g.beginPath();g.roundRect(bx,by,bw,bh,24);g.fill();g.stroke();
   g.textAlign='left';g.fillStyle=DARK?'#e3ebf5':'#142f50';g.font='700 34px system-ui,sans-serif';g.fillText('Legendă',bx+32,by+52);
   g.font='30px system-ui,sans-serif';var yy=by+52+lh;
   shownTypes.forEach(function(t){g.fillStyle=D.tipuri[t].culoare;g.beginPath();g.arc(bx+50,yy-10,13,0,7);g.fill();g.fillStyle=DARK?'#e3ebf5':'#1d2f45';g.fillText(D.tipuri[t].nume,bx+90,yy);yy+=lh});
   LINES.forEach(function(l){g.strokeStyle=l[1];g.lineWidth=6;g.setLineDash(l[0]==='dashed'?[16,12]:[]);g.beginPath();g.moveTo(bx+28,yy-10);g.lineTo(bx+74,yy-10);g.stroke();g.setLineDash([]);g.fillStyle=DARK?'#e3ebf5':'#1d2f45';g.fillText(l[2],bx+90,yy);yy+=lh});
   g.strokeStyle='#f59e0b';g.lineWidth=6;g.beginPath();g.arc(bx+50,yy-10,12,0,7);g.stroke();g.fillStyle=DARK?'#e3ebf5':'#1d2f45';g.fillText('nod central',bx+90,yy);
   g.fillStyle=DARK?'#9db0c8':'#5b6f86';g.font='26px system-ui,sans-serif';g.textAlign='left';
   g.fillText('O conexiune înseamnă că fișa menționează entitatea; nu este, prin ea însăși, dovadă de vinovăție.',pad,H-40);
   c.toBlob(function(b){var a=document.createElement('a');a.href=URL.createObjectURL(b);a.download='conexiuni_'+sel.value+'_4K.png';document.body.appendChild(a);a.click();
    setTimeout(function(){URL.revokeObjectURL(a.href);a.remove()},2000);btn.disabled=false;btn.textContent='Descarcă imagine 4K'},'image/png')};
  img.src=URL.createObjectURL(blob)};
}})();
</script></body></html>"""
