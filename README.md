# Monitorizare sancțiuni RM 2026 → Telegram

Script care verifică periodic listele oficiale de sancțiuni, presa și paginile de acte normative pentru cele 31 de persoane din registrul OSINT 2026 și publică noutățile într-un canal Telegram închis.

> **Monitorul de securitate națională** (din 08.12.2026): buletinul zilnic de securitate națională, doar în Telegram, stă în folderul [`santinela/`](santinela/README.md); pornire pas cu pas: [GHID_MONITOR_SECURITATE.md](GHID_MONITOR_SECURITATE.md). Folosește același bot, aceleași canale și aceleași instrumente.

## Fișiere

| Fișier | Rol |
|---|---|
| `monitor.py` | Scriptul principal (biblioteca standard Python 3.9+; doar sumarul lunar instalează biblioteca `anthropic`). |
| `config.json` | Sursele urmărite. Fiecare sursă se poate opri cu `"enabled": false`. |
| `persons.json` | Persoanele urmărite și variantele de nume (RO/EN/RU). Generat din registru, editabil manual. |
| `extract_registry.py` | Regenerează `persons.json` și `data/` din `Registru_OSINT_2026_SSOT_final.html`. |
| `data/persons/*.json` | Câte o fișă de date per persoană, structura propusă pentru site. |
| `state/state.json` | Ce s-a văzut deja (se creează la prima rulare). |
| `tests/run_tests.sh` | Test fără internet, pe fișiere-model. |
| `.github/workflows/monitor.yml` | Rulare automată pe GitHub Actions, de 4 ori pe zi (ora Chișinăului, iarna și vara). |
| `data/persoane_auto.json` | Persoane propuse / aprobate / excluse pentru monitorizare. |
| `data/mentiuni/` | Dosarul de mențiuni al fiecărei persoane (.json și .md). |
| `data/rapoarte/` | Sumarele lunare și ciornele lor. |

## Ce urmărește

1. **Liste de sancțiuni**: UE (lista consolidată FSF, regimul `MDA` + persoanele din registru), SUA (OFAC SDN), Regatul Unit, Canada (SEMA, Moldova). Semnalează **adăugări, modificări** (de ex. motivare actualizată, act nou) și **eliminări**. Persoanele noi apărute în regimul UE pentru Moldova sunt semnalate chiar dacă nu sunt încă în registru.
2. **Acte UE**: paginile EUR-Lex ale Regulamentului 2023/888 și Deciziei PESC 2023/891 (apariția unei noi modificări).
3. **Știri**: Google News în română și rusă, căutare pe fiecare persoană; fluxuri RSS directe (ZdG, RISE, NewsMaker, IPN, TV8, Anticorupție.md); verificări factuale (StopFals, Cu Sens); investigații (RISE, ZdG, Anticorupție.md); comunicatele Consiliului UE despre Moldova.
4. **Pagini naționale**: Monitorul Oficial (doar rândurile noi cu persoane urmărite) și lista națională a subiecților sancționați (date.gov.md).

Prima rulare doar memorează situația curentă și nu publică nimic. De la a doua rulare se trimit numai noutățile.

## Configurare Telegram (5 minute)

1. În Telegram, scrie lui **@BotFather** → `/newbot` → primești un **token**.
2. Adaugă botul ca **administrator** în canalul închis (drept: „Post messages”).
3. ID-ul canalului este deja trecut în `config.json` (`telegram_chat_id`: `-1004449657286`). Variabila `TELEGRAM_CHAT_ID`, dacă o setezi, are prioritate.
4. Setează variabilele:
   ```sh
   export TELEGRAM_BOT_TOKEN="123456:ABC..."
   python3 monitor.py --test-telegram   # trimite un mesaj de verificare
   ```

Tokenul nu se scrie niciodată în fișiere, doar în variabile de mediu sau în Secretele GitHub.

## Rulare

```sh
python3 monitor.py --dry-run          # afișează ce ar publica, nu trimite nimic
python3 monitor.py                    # rulare normală
python3 monitor.py --only eu,ofac     # doar anumite surse
sh tests/run_tests.sh                 # test offline (lucrează într-un folder temporar, nu atinge data/)
```

**Programare automată**, oricare dintre variante:
- **GitHub Actions** (recomandat, gratuit pentru un repository privat în limitele planului): pune folderul într-un repository privat, adaugă secretele `TELEGRAM_BOT_TOKEN` și `ANTHROPIC_API_KEY` (ID-ul canalului e în `config.json`). Rulează la 07:15, 12:15, 17:15 și 22:15, ora Chișinăului.
- **cron** pe un server sau calculator: `15 7,12,17,22 * * * cd /cale/monitor_sanctiuni && python3 monitor.py >> monitor.log 2>&1`

## Verificare umană (din 01.12.2026)

**Chat de administrare.** Creați un canal sau grup privat doar pentru dvs., adăugați botul ca administrator și scrieți ID-ul lui în `config.json` → `admin_chat_id` (la fel ca la canalul principal). Acolo ajung:
- **ciorna sumarului lunar**. O citiți, iar dacă e corectă: GitHub → Actions → monitor-sanctiuni → Run workflow → `publica-sumar`. Abia atunci apare în canal. Dacă nu e corectă, nu faceți nimic.
- **propunerile de persoane noi**.

Cât timp `admin_chat_id` e gol, sumarul pleacă direct în canal (ca înainte), iar propunerile apar în canal fără nume.

**Persoane noi.** Scriptul nu mai adaugă singur pe nimeni. Persoanele găsite apar în `data/persoane_auto.json` → `propuse`. Ca să urmăriți una, copiați-i numele exact în `aprobate`; ca să nu mai fie propusă, în `excluse`. Cei menționați cu funcția (procurorul, judecătoarea, avocatul, jurnalistul, ministrul...) nu sunt propuși.

**Nume de familie.** Pentru numele rare, în `persons.json` → `surnames` (de ex. „Plahotniuc”, „Шор”), știrile sunt recunoscute și după numele de familie singur, și în forme declinate („Irinei Vlah”, „Плахотнюка”). Nu adăugați aici nume comune (Petrov, Lungu, Vlah, Furtună): ar aduce știri despre alți oameni.

## Canale Telegram publice (din 03.12.2026)

- Sursa „Telegram · canale publice” din `config.json` citește, fără abonare, previzualizarea publică `t.me/s/<canal>` (ultimele ~20 de postări).
- **Canalele proprii** ale persoanelor vin din `site/continut/conturi.json` (cele marcate „confirmat” sau „probabil”). Pentru a opri citirea unui canal, adăugați la contul respectiv `"monitorizat": false`.
  Postările lor intră în dosarul persoanei (fila Presă de pe profil). În canalul de alerte apar doar cele despre sancțiuni, dosare și procese (lista `keywords`) sau care numesc altă persoană urmărită.
- **Canalele de știri** (NewsMaker, ZdG, TV8, Nokta, Point.md, RISE) sunt în lista `channels`; din ele se rețin doar postările care numesc o persoană urmărită. Un canal nou se adaugă cu `{"ch": "numele_canalului", "title": "Nume afișat"}`.
- **Descoperire automată (din 03.12.2026, a doua etapă)**: canalele citate de postările citite (redirecționări, linkuri t.me, @menționări) intră într-o rezervă (`tg_pool` în fișierul de stare). La fiecare rulare se citesc până la `discover_per_run` (40) dintre ele: întâi cele care au mai adus știri despre persoane, apoi cele citate des. Canalele fără nicio știre după 5 citiri se recitesc doar o dată pe săptămână; cele private sau care nu răspund de 3 ori ies. Din ele se rețin numai postările care numesc o persoană urmărită. Se oprește cu `"discover": false`.
- Toate știrile venite din Telegram poartă marcajul **„(neverificat)”** în canal, în fila Presă și în dosare. Când același eveniment apare și în presă, titlul principal rămâne cel din presă.
- Deduplicarea este aceeași ca pentru presă: un eveniment apare o singură dată, fie că e găsit pe web sau pe Telegram, în română sau în rusă. Postările intră în actualizările de la orele obișnuite.

## Formatul mesajelor

Un singur mesaj-sinteză per rulare (`"mode": "digest"`), sau câte un mesaj per noutate (`"mode": "individual"`). Ordinea: liste de sancțiuni, acte, apoi știri. Fiecare mesaj are subsolul: „Mențiunea într-o sursă nu înseamnă confirmare. Persoanele fără condamnare definitivă sunt prezumate nevinovate.”

## Protecții

- Dacă o listă oficială își schimbă formatul și întoarce prea puține potriviri (`expect_min`), sursa e marcată cu eroare în canal, iar instantaneul vechi se păstrează (nu se trimit „eliminări” false).
- Dacă trimiterea în Telegram eșuează, starea nu se salvează, deci noutățile se retrimit la rularea următoare.
- Pentru nume frecvente (Victor Petrov, Iurii Cuznețov) știrile trebuie să conțină și un cuvânt de context (Găgăuzia, Comrat, „Renaștere” etc.), configurabil în `persons.json` → `context_required`.

## Buletinul lunar OSINT „Buletin Informativ: Monitorul Sancțiunilor RM” (din 08.12.2026)
- Pe 1 ale lunii, după sumarul lunar, `buletin.py` face un PDF de uz intern pentru luna precedentă, în stilul buletinului model „The Feed”, și îl trimite **doar în canalul de ciorne**, cu o fișă de verificare automată. Nu ajunge în canalul public.
- Structura: Pe scurt (Nou/Actualizare), Evaluare RAV cu probabilități și încredere, subiecte numerotate pe secțiuni (liste, justiție, politic, bunuri și rețele, spațiul informațional, internațional), calendar, puncte deschise, anexe (atenția presei, legenda A1–A5, toate materialele lunii).
- Textul îl scrie Claude (rav_model) doar din știrile lunii; tabelele (liste oficiale, desemnări datate, Telegram, presa de stat rusă) sunt calculate fără AI. Verificarea semnalează trimiteri greșite, cifre care nu apar în sursă, „condamnat” fără sursă, căi de atac la dizolvări, calificări ale persoanelor.
- Modificările din liste nu se iau din dosare (acolo apar și prima citire a entităților nou monitorizate și reordonări tehnice), ci din datele de desemnare din listele oficiale.
- Manual: Actions → monitor-sanctiuni → Run workflow → „buletin-lunar”. Setări în config.json → „buletin”. Fișierele: data/rapoarte/buletin/.

## Analiza critică automată (din 03.12.2026)
O dată pe zi, la 06:45 ora Chișinăului (cu 30 de minute înainte de prima postare), o sarcină programată Claude
verifică proiectul, repară singură bugurile clare printr-un PR îmbinat automat de workflow-ul **auto-imbinare** (doar cod și teste, doar dacă workflow-ul **verificare** trece)
și trimite în canalul privat de ciorne ce are nevoie de aprobarea ta. Detalii: `docs/ANALIZA_AUTOMATA.md`.
Plasă de siguranță: dacă testele pică la ora postării, monitorul rulează cu ultima versiune stabilă (eticheta `stabil`).

## De verificat la prima rulare cu internet

Scriptul a fost testat pe fișiere-model, nu pe sursele reale (mediul în care l-am scris nu are acces la internet). La prima rulare reală, verifică în raportul afișat că fiecare sursă are `✓`. Cel mai probabil de ajustat: coloanele listei UK (`name_columns`) și adresele surselor naționale.

## Site-ul privat al registrului (din 01.12.2026)

Site static generat din registru și din datele monitorizării: o pagină pe persoană (date, rezumat, portret, știrile găsite de monitor), fișa completă, știrile din ultimele 90 de zile, sumarele lunare, raportul, actele normative, evenimentele comune și indexul surselor. Se actualizează singur: la fiecare salvare făcută de monitorizare în `data/`, Cloudflare Pages reconstruiește site-ul.

| Fișier | Rol |
|---|---|
| `site/build.py` | Construiește site-ul în `public/` (doar biblioteca standard Python). |
| `site/setari.json` | `portrete`: `true` le afișează, `false` pune inițialele în loc. |
| `site/continut/` | Fișele, portretele și paginile extrase din registru. |
| `site/extrage_registru.py` | Reface `site/continut/` când apare o ediție nouă a registrului: `python3 site/extrage_registru.py Registru_OSINT_2026.html` |

Verificare pe calculator: `python3 site/build.py`, apoi `cd public && python3 -m http.server` și deschideți http://localhost:8000.

### Găzduire privată: Cloudflare Pages + Cloudflare Access (gratuit)

1. **Cont**: creați un cont gratuit pe https://dash.cloudflare.com/sign-up.
2. **Site-ul**: Workers & Pages → Create → Pages → *Connect to Git* → autorizați GitHub doar pentru repository-ul `monitor-sanctiuni` → alegeți-l. Setări:
   - Production branch: `main`
   - Build command: `python3 site/build.py`
   - Build output directory: `public`
   - Save and Deploy. Adresa va fi de forma `https://NUME.pages.dev`.
3. **Fără copii de previzualizare** (altfel fiecare ramură ar avea o adresă proprie, neprotejată): proiect → Settings → Builds & deployments → Branch control → Preview branches: **None**.
4. **Login prin email**: Zero Trust (meniul din stânga) → alegeți planul **Free** (până la 50 de utilizatori) → Access → Applications → Add an application → **Self-hosted**:
   - Application domain: `NUME.pages.dev` (adresa de la pasul 2)
   - Policy: Action **Allow**, Include → **Emails** → adresa dvs. (și ale celor pe care îi aprobați)
   - Login method: **One-time PIN** (codul vine pe email).
5. Deschideți adresa: Cloudflare cere emailul, trimite un cod, apoi arată site-ul. Cine nu e pe listă nu vede nimic. Pentru a adăuga pe cineva: Access → Applications → aplicația → Policies → adăugați emailul.

### Descărcare Excel (din 02.12.2026)

Butonul verde **⬇ Excel** din meniul de sus descarcă `registru/OSINT-MD_Registru.xlsx`, refăcut la fiecare construire a site-ului de `site/excel.py` (fără biblioteci externe). Foi: **Integrator** (câte un rând pe persoană, cu link spre foaia ei), câte o foaie pe persoană (profil, fișa pe secțiuni, conexiuni, evenimente datate, mențiuni în presă, surse oficiale), apoi **Știri_toate** și **Conexiuni_toate**.

### Meniul „Conexiuni” (din 01.12.2026)

Pagina `/conexiuni/`: bifezi persoanele din registru, apoi conexiunile găsite în fișele lor (alte persoane, firme și media, partide și organizații, țări, cine a impus sancțiuni), iar butonul **Generează conexiunea grafică** deschide schema interactivă (nod central; dispuneri: „păpădie”, graf CTI pe categorii, rețea ego concentrică, fascicule de muchii, analiză de legături cu căutare, filtre și dublu-clic pentru extindere, arbore ierarhic, rețea liberă; din 02.12.2026 și: hiper-graf temporal pe ani, comunități cu rezumate (GraphRAG, fără AI generativ: textul vine din fișe), cadrul DISARM (încadrare orientativă), flux financiar (fișele nu conțin tranzacții cripto, doar legăturile financiare descrise) și încredere pe legături (Zero-Trust, cu variantele numelui); clic pe o linie = frazele din fișă care o susțin, **Descarcă imagine 4K** = PNG 3840×2160).

Pe fiecare linie apare rolul găsit în fișă (administrare, redactor-șef, fondatoare, sancțiuni, cetățenie…). Ierarhiile dintre entități stau în `site/entitati.json`, la `relatii` (ex. Telesistem TV administrează Accent TV și Primul în Moldova): un rol de administrare/conducere la entitatea de sus face legătura cu cea de jos **indirectă**, iar un rol editorial (redactor-șef, prezentator) la entitatea de jos face legătura cu cea de sus indirectă. În schema „păpădie”, entitatea indirectă iese ca o sămânță din entitatea-părinte, pe o ramură punctată.

| Fișier | Rol |
|---|---|
| `site/entitati.json` | Lista entităților căutate în fișe (nume, tip, model de căutare). Adăugați aici o entitate nouă. |
| `site/conexiuni.py` | Găsește legăturile în textul fișelor. |
| `site/conexiuni_pagini.py` | Paginile de selecție și schema. |
| `site/vendor/cytoscape.min.js` | Biblioteca de grafuri Cytoscape.js 3.30.4 (licență MIT). |
