"""Pagina „Despre proiect”: ce este registrul, cum funcționează, pentru ce și de către cine poate fi folosit.
Textul descrie doar ce face efectiv proiectul; cifrele vin din date la fiecare build."""

BUTON = ('<a class="guide-btn" href="/despre/" data-despre><span class="gi" aria-hidden="true">i</span>'
         '<span class="gt-txt">Despre proiect</span></a>')


def body(n_pers, n_conexe, n_org):
    return """
<h1>Despre proiect</h1>
<p class="muted">Registrul OSINT-MD: persoanele și organizațiile vizate de sancțiuni și restricții în legătură cu Republica Moldova, 2026.</p>

<div class="prose">
<h3>Ce reprezintă</h3>
<p>Este un registru în surse deschise (OSINT) despre persoanele și organizațiile vizate de sancțiuni sau restricții legate de Republica Moldova, plus
persoanele și organizațiile care apar în același context. Acum conține <b>%(p)d persoane sancționate</b>, <b>%(c)d persoane conexe</b> (nesancționate, vizate indirect)
și <b>%(o)d organizații monitorizate</b>. Fiecare are o fișă cu motivul desemnării, cronologie, legături și surse citate.</p>
<p>Registrul nu este o sursă oficială și nu emite sancțiuni sau constatări proprii. El adună și așază într-un loc ce spun listele oficiale, hotărârile
autorităților și presa, cu sursa lângă fiecare afirmație.</p>

<h3>Cum funcționează</h3>
<ul>
<li><b>Registrul de bază:</b> fișele sunt redactate pe baza surselor citate și verificate înainte de publicare. Persoanele noi intră doar după aprobarea administratorului registrului.</li>
<li><b>Monitorizarea automată:</b> un program rulează de 4 ori pe zi (7:15, 12:15, 17:15 și 22:15, ora Chișinăului). Verifică listele de sancțiuni ale UE, SUA (OFAC),
Regatului Unit și Canadei, paginile EUR-Lex ale actelor UE, Monitorul Oficial și lista națională a subiecților sancționați, presa (căutări Google News în română și rusă,
fluxuri RSS ale unor redacții, verificări factuale precum StopFals și Cu Sens) și o serie de canale Telegram.</li>
<li><b>Ce ajunge pe canalul Telegram:</b> doar noutăți despre regimul de sancțiuni sau despre persoanele și organizațiile urmărite. O știre apare o singură dată, chiar dacă a fost publicată
în mai multe surse sau în română și rusă. Canalele noi descoperite și persoanele noi sunt propuse doar într-un canal privat de ciorne, unde administratorul registrului le aprobă sau le respinge.</li>
<li><b>Sumare:</b> pe 1 ale lunii se pregătește un sumar lunar cu evoluția și evaluarea riscurilor, amenințărilor și vulnerabilităților (RAV), iar buletinul lunar PDF se trimite în canalul privat de ciorne.
Ele se publică doar după verificarea administratorului.</li>
<li><b>Site-ul:</b> se reconstruiește din aceleași date după fiecare actualizare a monitorizării. Include profilurile, conexiunile, știrile, trendul și exportul Excel.</li>
<li><b>Inteligența artificială</b> este folosită ca ajutor: traducerea și formularea textelor din canal și a sumarelor (Claude), propuneri de ton și de etichete pentru știri.
Tonul știrilor se stabilește întâi după cuvinte-cheie și este orientativ; corectările administratorului au prioritate.</li>
</ul>

<h3>Cum sunt tratate sursele</h3>
<p>Fiecare sursă are un nivel de la <b>A1 la A5</b>: A1 sursă oficială, A2 presă independentă, A3 site de știri, A4 propagandă (presă de stat rusă, publicații blocate,
canalele proprii ale sancționaților) și A5 Telegram neconfirmat. Nivelul spune de unde vine informația, nu dacă o știre anume este adevărată. Presa de stat rusă este marcată separat.
Acolo unde există, se păstrează sau se caută sursa primară.</p>

<h3>Reguli de prudență</h3>
<ul>
<li>Persoanele fără condamnare definitivă sunt prezumate nevinovate; acolo unde nu există o hotărâre definitivă, faptele sunt prezentate ca acuzații.</li>
<li>Apariția unui nume într-o publicație nu confirmă conținutul acesteia. Persoanele conexe nu sunt sancționate doar pentru că apar în registru.</li>
<li>Postările din Telegram sunt marcate „neverificat” până la confirmarea din alte surse.</li>
<li>În fișe nu se pun date din baze de date scurse (telefoane, adrese de email, documente, rude). Pentru datele din registre de firme, site-ul oferă doar linkuri de căutare.</li>
<li>Informațiile se actualizează la fiecare rulare, dar pot avea întârzieri sau erori; pentru decizii importante verifică sursa citată.</li>
</ul>

<h3>Pentru ce poate fi utilizat</h3>
<ul>
<li>Documentare și analiză despre sancțiuni, rețele de legături și mediul informațional din Republica Moldova.</li>
<li>Urmărirea modificărilor listelor de sancțiuni și a actelor normative aplicabile.</li>
<li>Pregătirea sumarelor, a buletinelor și a materialelor de informare pe baza surselor citate.</li>
<li>Verificarea rapidă a unui nume, a unei firme sau a unei legături, cu trimitere la sursă.</li>
</ul>
<p>Nu este un instrument de verificare juridică (compliance) și nu înlocuiește listele oficiale.</p>

<h3>Cine îl poate folosi</h3>
<p>Site-ul este <b>privat</b>: accesul se face prin autentificare cu email, doar pentru administratorul registrului și pentru cei pe care îi aprobă. Linkul nu se distribuie.
Canalul Telegram public primește automat noutățile care trec filtrele de mai sus; canalul de ciorne este privat.</p>
</div>
""" % {"p": n_pers, "c": n_conexe, "o": n_org}
