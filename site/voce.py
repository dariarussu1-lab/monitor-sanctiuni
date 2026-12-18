"""Citire cu voce (Web Speech API din browser): fără servicii externe, fără cost.
Oprită implicit; comutatorul 🔊 din meniul lateral se ține minte în localStorage.
Citește numele secțiunii la deschiderea paginii, filele profilului și o confirmare scurtă pentru acțiuni
(căutare, filtru, Excel, ghid). Folosește vocea ro-RO a dispozitivului, dacă există."""

BUTON = ('<button type="button" class="voce-btn" id="voce-btn" aria-pressed="false" '
         'title="Citire cu voce: pornește / oprește"><span class="vi" aria-hidden="true">🔇</span>'
         '<span class="vt">Citire cu voce: oprită</span></button>')

TOP = ('<button type="button" class="voce-top" id="voce-top" aria-pressed="false" '
       'title="Citire cu voce: pornește / oprește" aria-label="Citire cu voce"><span class="vi" aria-hidden="true">🔇</span></button>')

CSS = """
.voce-top{position:fixed;top:10px;right:12px;z-index:60;width:42px;height:42px;border-radius:50%;border:1px solid #c9ced6;background:#fff;
color:#123;font-size:20px;line-height:1;cursor:pointer;box-shadow:0 2px 8px rgba(0,0,0,.2)}
.voce-top.on{border-color:#3fb67a;background:#e7f7ef}
.voce-btn{display:flex;align-items:center;gap:8px;width:calc(100% - 24px);margin:6px 12px;padding:8px 12px;border:1px solid rgba(255,255,255,.25);
border-radius:10px;background:transparent;color:inherit;font:inherit;font-size:.9em;cursor:pointer;text-align:left}
.voce-btn:hover,.voce-btn:focus-visible{background:rgba(255,255,255,.1)}
.voce-btn.on{border-color:#3fb67a;box-shadow:0 0 0 1px #3fb67a inset}
"""

JS = r"""(function(){
var K='voce',syn=window.speechSynthesis,btn=document.getElementById('voce-btn'),top=document.getElementById('voce-top');
if(!btn)return;
if(!syn||!window.SpeechSynthesisUtterance){btn.disabled=true;if(top)top.disabled=true;btn.querySelector('.vt').textContent='Citire cu voce: indisponibilă';return}
var on=false,voice=null,pend=null;
try{on=localStorage.getItem(K)==='1'}catch(e){}
function pick(){var v=syn.getVoices()||[];voice=null;
 for(var i=0;i<v.length;i++)if(/^ro[-_]RO$/i.test(v[i].lang)){voice=v[i];break}
 if(!voice)for(i=0;i<v.length;i++)if(/^ro/i.test(v[i].lang)){voice=v[i];break}}
pick();if(syn.addEventListener)syn.addEventListener('voiceschanged',pick);
function clean(t){return (t||'').replace(/[\u2190-\u21FF\u2600-\u27BF\u{1F300}-\u{1FAFF}]/gu,' ').replace(/\s+/g,' ').trim()}
function say(t,force){t=clean(t);if(!t||(!on&&!force))return;
 try{syn.cancel();var u=new SpeechSynthesisUtterance(t);u.lang='ro-RO';if(voice)u.voice=voice;u.rate=1;
  u.onerror=function(e){if(e&&e.error==='not-allowed')pend=t};
  pend=null;syn.speak(u)}catch(e){}}
function paint(){btn.classList.toggle('on',on);btn.setAttribute('aria-pressed',on?'true':'false');
 btn.querySelector('.vi').textContent=on?'🔊':'🔇';
 if(top){top.classList.toggle('on',on);top.setAttribute('aria-pressed',on?'true':'false');top.querySelector('.vi').textContent=on?'🔊':'🔇'}btn.querySelector('.vt').textContent='Citire cu voce: '+(on?'pornită':'oprită')}
paint();
function flip(){on=!on;try{localStorage.setItem(K,on?'1':'0')}catch(e){}paint();
 if(on)say('Citirea cu voce este pornită',true);else{syn.cancel()}}
btn.addEventListener('click',flip);if(top)top.addEventListener('click',flip);
// la prima atingere, citește ce a fost blocat de browser până la primul gest al utilizatorului
document.addEventListener('click',function(){if(pend&&on){var t=pend;pend=null;say(t)}},true);
// secțiunea curentă
if(on){var h=document.querySelector('main h1')||document.querySelector('h1');
 say('Secțiunea: '+(h?h.textContent:document.title.split('·')[0]))}
// acțiuni (delegare)
var qt;
document.addEventListener('click',function(e){var a=e.target.closest&&e.target.closest('a,button');if(!a||a===btn||a===top)return;
 if(a.matches('.xl'))return say('Se descarcă fișierul Excel');
 if(a.id==='guide-open')return say('Ghidul este deschis');
 if(a.id==='guide-close')return say('Ghidul este închis');
 if(a.matches('.tab'))return say('Fila: '+a.textContent);
 if(a.hasAttribute('data-nav'))return say(a.textContent);
 if(a.matches('.stat-b'))return say(a.textContent)});
document.addEventListener('change',function(e){var s=e.target;
 if(s.tagName==='SELECT'){var o=s.options[s.selectedIndex];say('Filtru aplicat: '+(o?o.text:''))}});
document.addEventListener('input',function(e){var s=e.target;
 if(s.tagName==='INPUT'&&(s.id==='q'||s.type==='search')){clearTimeout(qt);qt=setTimeout(function(){
  say(s.value?'Căutare: '+s.value:'Căutarea a fost ștearsă')},1000)}});
})();"""
