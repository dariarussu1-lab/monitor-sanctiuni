"""Ghidul „Cum folosești registrul”: buton în antet + fereastră modală cu linkuri active și explicații plutitoare.
Linkurile din ghid duc în aplicație (site static, mai multe pagini): modalul se închide, se deschide secțiunea
și elementul țintă primește un scurt efect de evidențiere (HL_JS, prezent pe toate paginile)."""

BUTON = ('<button type="button" class="guide-btn" id="guide-open" aria-haspopup="dialog" aria-controls="guide" title="Cum folosești registrul">'
         '<span class="gi" aria-hidden="true">?</span><span class="gt-txt">Cum folosești registrul</span></button>')

# (href, țintă de evidențiat, text, descriere)
SECTIUNI = [
    ("/", "aside.side nav a[href='/']", "Persoane", "Lista subiecților principali vizați de sancțiuni și restricții."),
    ("/conexe/", "aside.side nav a[href='/conexe/']", "Persoane conexe", "Asociați indirecți identificați prin legături familiale, politice sau de afaceri."),
    ("/organizatii/", "aside.side nav a[href='/organizatii/']", "Organizații", "Companii, fundații și entități juridice monitorizate."),
    ("/conexiuni/", "aside.side nav a[href='/conexiuni/']", "Conexiuni", "Harta interactivă a relațiilor dintre persoane, organizații și evenimente."),
]

MODAL = """
<div class="gd-back" id="guide" hidden>
<div class="gd" role="dialog" aria-modal="true" aria-labelledby="gd-t" tabindex="-1">
<button type="button" class="gd-x" id="guide-close" aria-label="Închide ghidul">&times;</button>
<h2 id="gd-t">Cum folosești Registrul OSINT-MD</h2>
<p class="muted gd-sub">Ghid rapid pentru navigare, filtrare și interpretarea datelor de monitorizare.</p>
<h3>1. Secțiunile Registrului</h3>
<ul class="gd-l">
%(sectiuni)s
<li><a href="/stiri.html" data-gl="aside.side nav a[href='/stiri.html']">Știri</a> și <a href="/trend/" data-gl="aside.side nav a[href='/trend/']">Trend știri →</a>
<span class="muted">Fluxul articolelor din presă și graficele de evoluție din ultimele 30 de zile.</span></li>
<li><a href="/rapoarte/" data-gl="aside.side nav a[href='/rapoarte/']">Sumare lunare</a>,
<a href="/registru/raport.html" data-gl="aside.side nav a[href='/registru/raport.html']">Raport</a>,
<a href="/registru/acte.html" data-gl="aside.side nav a[href='/registru/acte.html']">Acte normative</a> și
<a href="/registru/surse.html" data-gl="aside.side nav a[href='/registru/surse.html']">Surse →</a>
<span class="muted">Link-uri rapide către secțiunile din Documente.</span></li>
</ul>
<h3>2. Cum folosești pagina Persoane</h3>
<ul class="gd-l">
<li><b>Căutare:</b> scrie un nume, o firmă sau un act; caută și în textul fișelor și în titlurile din presă. <a href="/" data-gl="#q" data-focus="1">Încearcă →</a></li>
<li><b>Filtre:</b> după categorie din registru, <a href="/" data-gl="#jur">jurisdicție / tip sancțiune</a> (UE, OFAC, UK, Canada, Elveția, RM, Ucraina) și ordine (registru sau cele mai menționate).</li>
<li><b>Cardurile statistice</b> de sus se deschid la clic și arată lista din spatele fiecărei cifre.</li>
<li><b>Cartela unei persoane:</b> badge-urile arată jurisdicțiile care au sancționat-o, „🔗 conexiuni” deschide rețeaua ei de legături, iar „Vezi fișa →” deschide profilul.</li>
</ul>
<h3>3. Profilul unei persoane sau organizații</h3>
<ul class="gd-l">
<li>Profilul are file: <b>Prezentare</b>, <b>Cronologie</b> (filtrabilă pe an și sursă), <b>Rețea</b> (legăturile cu alte persoane și organizații), <b>Presă</b> (articolele despre persoană, cu tonul și nivelul sursei), <b>Fișa</b> (textul complet, cu căutare) și <b>Verificări</b> (căutări în registre de firme și surse).</li>
<li>Nivelurile surselor <b>A1–A5</b> arată tipul sursei, nu dacă o știre anume e adevărată: A1 sursă oficială, A2 presă independentă, A3 site de știri, A4 propagandă / canale proprii ale sancționaților, A5 Telegram neconfirmat. Legenda e în Trend știri și în Surse.</li>
<li>Persoanele din „Persoane conexe” și entitățile din „Organizații” <b>nu sunt sancționate</b> doar pentru că apar aici: sunt monitorizate pentru legăturile lor.</li>
</ul>
<h3>4. Conexiuni, Știri și Trend</h3>
<ul class="gd-l">
<li><a href="/conexiuni/" data-gl="aside.side nav a[href='/conexiuni/']">Conexiuni</a>: alegi persoanele și entitățile, apoi generezi schema; poți schimba modul de dispunere, filtra, extinde un nod cu dublu-clic și exporta imaginea PNG.</li>
<li><a href="/stiri.html" data-gl="aside.side nav a[href='/stiri.html']">Știri</a>: toate articolele găsite de monitorizare, cu sursa și nivelul ei.</li>
<li><a href="/trend/" data-gl="aside.side nav a[href='/trend/']">Trend știri</a>: tonul (negativ / neutru / pozitiv) al știrilor pe 7, 30 sau 90 de zile. Un clic pe o cifră arată știrile; poți trimite corectări de ton, de subiect sau „Nu e despre”.</li>
</ul>
<h3>5. Cum citești o fișă</h3>
<ul class="gd-l gd-t">
<li><button type="button" class="gt" data-tip="Nu există dovezi publice, declarații oficiale sau acțiuni verificabile prin care persoana să se fi delimitat de entitățile sau activitățile sancționate.">Disociere neidentificată<i>?</i></button><span class="gd-def">Nu există dovezi publice, declarații oficiale sau acțiuni verificabile prin care persoana să se fi delimitat de entitățile sau activitățile sancționate.</span></li>
<li><button type="button" class="gt" data-tip="Informații validate prin surse independente (ex: StopFals, RISE, registre oficiale) care confirmă sau infirmă afirmațiile din spațiul public.">Verificări factuale<i>?</i></button><span class="gd-def">Informații validate prin surse independente (ex: StopFals, RISE, registre oficiale) care confirmă sau infirmă afirmațiile din spațiul public.</span></li>
<li><button type="button" class="gt" data-tip="Modificări recente ale listelor de sancțiuni emise de Uniunea Europeană, Trezoreria SUA (OFAC), Regatul Unit, Canada sau Elveția.">Actualizare UE / OFAC / UK<i>?</i></button><span class="gd-def">Modificări recente ale listelor de sancțiuni emise de Uniunea Europeană, Trezoreria SUA (OFAC), Regatul Unit, Canada sau Elveția.</span></li>
</ul>
<h3>6. Acțiuni rapide</h3>
<ul class="gd-l gd-a">
<li><a href="/" data-gl="#q" data-focus="1">Încearcă căutarea →</a></li>
<li><a href="/" data-gl="a.xl">Descarcă Excel →</a></li>
</ul>
</div></div>
<div class="gt-pop" id="gt-pop" role="tooltip" hidden></div>
"""


def modal_html():
    sec = "\n".join('<li><a href="%s" data-gl="%s">%s →</a> <span class="muted">%s</span></li>' % (h, s, t, d)
                    for h, s, t, d in SECTIUNI)
    return MODAL % {"sectiuni": sec}


CSS = """
.pghead{display:flex;align-items:flex-start;justify-content:space-between;gap:16px;flex-wrap:wrap}
.guide-btn{display:flex;align-items:center;justify-content:center;gap:9px;width:calc(100% - 8px);margin:0 4px 8px;color:#fff;border:0;border-radius:12px;padding:7px 12px;line-height:1.55;
font:600 14.5px/1.55 var(--font);cursor:pointer;background:linear-gradient(135deg,#e11d48,#be123c);box-shadow:0 8px 18px -8px rgba(225,29,72,.75);text-decoration:none}
.guide-btn:hover{filter:brightness(1.07);text-decoration:none;color:#fff}
.guide-btn .gi{width:20px;height:20px;flex:none;border-radius:50%;background:rgba(255,255,255,.25);color:#fff;display:inline-flex;align-items:center;justify-content:center;font-size:13px;font-weight:700}
.gd-back{position:fixed;inset:0;z-index:300;background:rgba(11,16,32,.55);display:flex;align-items:center;justify-content:center;padding:16px;backdrop-filter:blur(2px)}
.gd-back[hidden]{display:none}
.gd{position:relative;background:#fff;border-radius:18px;max-width:760px;width:100%;max-height:calc(100vh - 32px);overflow:auto;padding:24px 28px 22px;
box-shadow:0 30px 70px -20px rgba(15,23,42,.6);outline:none}
.gd h2{margin:0 36px 2px 0;font-size:21px}.gd h3{margin:20px 0 6px;font-size:14.5px;color:var(--brand)}
.gd-sub{margin:0 0 4px}
.gd-x{position:absolute;top:12px;right:14px;width:34px;height:34px;border:0;border-radius:10px;background:#eef2f7;color:#334155;font-size:22px;line-height:1;cursor:pointer}
.gd-x:hover{background:#e2e8f0}
.gd-l{list-style:none;margin:0;padding:0}.gd-l li{padding:6px 0;border-bottom:1px solid var(--line2);font-size:14px}.gd-l li:last-child{border-bottom:0}
.gd-l a{font-weight:600}
.gt{font:inherit;font-weight:600;background:none;border:0;border-bottom:1.5px dotted var(--brand);color:var(--ink);padding:0;cursor:help}
.gt i{font-style:normal;display:inline-flex;align-items:center;justify-content:center;width:16px;height:16px;margin-left:5px;border-radius:50%;
background:#eef2ff;color:var(--brand);font-size:11px;font-weight:700;vertical-align:1px}
.gt:hover i,.gt:focus-visible i{background:var(--brand);color:#fff}
.gd-def{display:block;margin-top:3px;color:var(--ink2);font-size:13.5px;line-height:1.5}
.gt-pop{position:fixed;z-index:400;max-width:320px;background:#0f172a;color:#f1f5f9;font-size:13.5px;line-height:1.5;padding:10px 13px;border-radius:12px;
box-shadow:0 14px 34px -10px rgba(15,23,42,.6)}
.gt-pop[hidden]{display:none}
.hl-pulse{animation:hlp 2.4s ease-out 1;outline:3px solid #f59e0b;outline-offset:3px;border-radius:12px}
@keyframes hlp{0%{box-shadow:0 0 0 0 rgba(245,158,11,.7)}100%{box-shadow:0 0 0 22px rgba(245,158,11,0)}}
@media (prefers-reduced-motion:reduce){.hl-pulse{animation:none}}
@media (max-width:900px){.guide-btn{width:auto;margin:0 6px 6px 0;padding:6px 10px;font-size:13px}}
@media (max-width:560px){.gd{padding:20px 18px}}
"""

# pe toate paginile: după deschiderea unei secțiuni din ghid, evidențiază elementul țintă
HL_JS = """(function(){try{var s=sessionStorage.getItem('guideHl');if(!s)return;sessionStorage.removeItem('guideHl');var o=JSON.parse(s);
function go(){var e=document.querySelector(o.s);if(!e)return;e.scrollIntoView({block:'center',behavior:'smooth'});
e.classList.add('hl-pulse');setTimeout(function(){e.classList.remove('hl-pulse')},2600);if(o.f)e.focus()}
if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',go);else go()}catch(x){}})();"""

JS = """(function(){var back=document.getElementById('guide');if(!back)return;
var open=document.getElementById('guide-open'),close=document.getElementById('guide-close'),dlg=back.querySelector('.gd'),pop=document.getElementById('gt-pop'),last=null,cur=null;
function hidePop(){pop.hidden=true;cur=null}
function showPop(b){if(cur===b){hidePop();return}cur=b;pop.textContent=b.dataset.tip;pop.hidden=false;
 var r=b.getBoundingClientRect(),w=pop.offsetWidth,x=Math.min(Math.max(8,r.left),innerWidth-w-8),y=r.bottom+8;
 if(y+pop.offsetHeight>innerHeight-8)y=Math.max(8,r.top-pop.offsetHeight-8);pop.style.left=x+'px';pop.style.top=y+'px'}
function show(){last=document.activeElement;back.hidden=false;document.body.style.overflow='hidden';dlg.focus()}
function hide(){hidePop();back.hidden=true;document.body.style.overflow='';if(last&&last.focus)last.focus()}
open.onclick=show;close.onclick=hide;
back.addEventListener('mousedown',function(e){if(e.target===back)hide()});
document.addEventListener('keydown',function(e){if(e.key==='Escape'&&!back.hidden){if(!pop.hidden)hidePop();else hide()}
 if(e.key==='Tab'&&!back.hidden){var f=[].slice.call(dlg.querySelectorAll('button,a[href]')),a=f[0],z=f[f.length-1];
  if(e.shiftKey&&(document.activeElement===a||document.activeElement===dlg)){e.preventDefault();z.focus()}else if(!e.shiftKey&&document.activeElement===z){e.preventDefault();a.focus()}}});
[].forEach.call(dlg.querySelectorAll('.gt'),function(b){
 b.addEventListener('mouseenter',function(){showPop(b)});b.addEventListener('mouseleave',hidePop);
 b.addEventListener('blur',hidePop);
 b.addEventListener('click',function(e){e.stopPropagation();cur=null;showPop(b)})});
dlg.addEventListener('click',function(e){if(!e.target.closest('.gt'))hidePop()});
dlg.addEventListener('scroll',hidePop);
[].forEach.call(dlg.querySelectorAll('a[data-gl]'),function(a){a.addEventListener('click',function(e){
 e.preventDefault();var o={s:a.dataset.gl,f:!!a.dataset.focus},href=a.getAttribute('href');hide();
 if(location.pathname===href||(href==='/'&&location.pathname==='/index.html')){var t=document.querySelector(o.s);
  if(t){t.scrollIntoView({block:'center',behavior:'smooth'});t.classList.add('hl-pulse');setTimeout(function(){t.classList.remove('hl-pulse')},2600);if(o.f)t.focus()}}
 else{sessionStorage.setItem('guideHl',JSON.stringify(o));location.href=href}})});
})();"""
