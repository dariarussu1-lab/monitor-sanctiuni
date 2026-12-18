"""Sunete discrete în interfață (Web Audio API), generate local în browser: fără fișiere, fără servicii externe, fără cost.
Oprite implicit; comutatorul (doar iconița 🔊/🔇) e jos, lângă insigna „privat”, și se ține minte în localStorage.
Sunete: „clic” la apăsarea unui buton sau link, „deschidere pagină” la încărcare, „gata” la descărcarea Excel,
„deschis/închis” la ghid, „bip” scurt la schimbarea unui filtru."""

BUTON = ('<button type="button" class="snd-btn" id="snd-btn" aria-pressed="false" aria-label="Sunete" '
         'title="Sunete: pornește / oprește"><span class="vi" aria-hidden="true">🔇</span></button>')

CSS = """
.snd-btn{display:inline-flex;align-items:center;justify-content:center;width:28px;height:28px;margin-left:8px;margin-bottom:6px;padding:0;
border:1px solid rgba(255,255,255,.25);border-radius:50%;background:transparent;color:inherit;font-size:14px;line-height:1;cursor:pointer;vertical-align:middle}
.snd-btn:hover,.snd-btn:focus-visible{background:rgba(255,255,255,.12)}
.snd-btn.on{border-color:#3fb67a;box-shadow:0 0 0 1px #3fb67a inset}
"""

JS = r"""(function(){
var K='sunet',btn=document.getElementById('snd-btn'),AC=window.AudioContext||window.webkitAudioContext;
if(!btn)return;
if(!AC){btn.disabled=true;btn.title='Sunete indisponibile în acest browser';return}
var on=false,ctx=null,pend=null;
try{on=localStorage.getItem(K)==='1'}catch(e){}
function ac(){if(!ctx)try{ctx=new AC()}catch(e){}return ctx}
// notă scurtă: frecvență, început (s), durată (s), volum, tip
function tone(f,t0,d,v,type){var c=ac();if(!c)return;var o=c.createOscillator(),g=c.createGain(),t=c.currentTime+t0;
 o.type=type||'sine';o.frequency.setValueAtTime(f,t);g.gain.setValueAtTime(0.0001,t);
 g.gain.exponentialRampToValueAtTime(v,t+0.005);g.gain.exponentialRampToValueAtTime(0.0001,t+d);
 o.connect(g);g.connect(c.destination);o.start(t);o.stop(t+d+0.02)}
var S={
 clic:function(){tone(1400,0,0.04,0.10,'square');tone(900,0.012,0.05,0.06,'sine')},
 pagina:function(){tone(523,0,0.16,0.10);tone(659,0.09,0.16,0.09);tone(784,0.18,0.30,0.08)},
 gata:function(){tone(660,0,0.12,0.10);tone(880,0.10,0.26,0.10)},
 deschis:function(){tone(500,0,0.10,0.09);tone(750,0.07,0.16,0.08)},
 inchis:function(){tone(750,0,0.10,0.09);tone(500,0.07,0.16,0.08)},
 bip:function(){tone(1000,0,0.06,0.09)},
 pornit:function(){tone(660,0,0.10,0.10);tone(990,0.08,0.18,0.10)}
};
function play(n,force){if(!on&&!force)return;var c=ac();if(!c)return;
 var go=function(){try{S[n]()}catch(e){}};
 if(c.state==='running')go();else{pend=n;var r=c.resume&&c.resume();if(r&&r.then)r.then(function(){if(c.state==='running'&&pend===n){pend=null;go()}},function(){})}}
function paint(){btn.classList.toggle('on',on);btn.setAttribute('aria-pressed',on?'true':'false');
 btn.querySelector('.vi').textContent=on?'🔊':'🔇';btn.title='Sunete: '+(on?'pornite (apasă pentru a opri)':'oprite (apasă pentru a porni)')}
paint();
btn.addEventListener('click',function(e){e.stopPropagation();on=!on;try{localStorage.setItem(K,on?'1':'0')}catch(x){}paint();if(on)play('pornit',true)});
// dacă browserul a blocat sunetul până la primul gest, redă la primul gest ce a rămas în așteptare
document.addEventListener('pointerdown',function(){var c=ctx;if(c&&c.state!=='running'&&c.resume)c.resume()},true);
document.addEventListener('pointerdown',function(e){if(!on||e.target.closest('#snd-btn'))return;
 var a=e.target.closest&&e.target.closest('a,button,summary,.stat-b,[role=button],[role=tab]');if(!a)return;
 if(a.matches('.xl'))return play('gata');
 if(a.id==='guide-open')return play('deschis');
 if(a.id==='guide-close')return play('inchis');
 play('clic')},true);
document.addEventListener('change',function(e){if(e.target.tagName==='SELECT')play('bip')});
if(on)play('pagina');
})();"""
