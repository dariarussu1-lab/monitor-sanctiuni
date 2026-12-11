# Verificarea fără AI (gratuită, din 11.12.2026) — DOAR LA CERERE

Workflow **verificare-la-cerere** (fișierul verificare-zilnica.yml) (pornire: GitHub → Actions → verificare-la-cerere → Run workflow), script
`analiza/verificare_reguli.py --la-cerere`. Nu folosește Claude. Răspunde mereu în ciorne, cu toate problemele deschise.
Verifică prin reguli fixe: rulările GitHub Actions eșuate (26 h), monitorul oprit (>13 h), testele și construirea site-ului,
știrile din dosare (titluri rămase în rusă după o zi, traduceri tăiate, linkuri `&amp;`, linkuri Google News nedecodate,
dubluri), **textul postărilor din canal** (arhivat de monitor în `data/postari/AAAA-LL.jsonl`: aceleași probleme, plus aceeași
știre publicată de două ori în 3 zile, mesaje prea lungi, cod HTML vizibil), sursele goale/sub minim, bugetul Claude, cheia
cron-job.org, PR-urile deschise de peste 2 zile, linkurile moarte care încă apar în conținut.
Memoria: `state/verificare_reguli.json` — o problemă se trimite o dată, se reamintește după 7 zile dacă persistă, apoi „rezolvat”.
Raportul complet: `data/rapoarte/verificare/AAAA-LL-ZZ.md`.
Ce NU face (rămâne pentru analiza Claude, la cerere sau săptămânal): nu repară cod, nu judecă dacă o postare e despre
sancțiuni sau dacă două știri diferite descriu același eveniment, nu verifică formulările juridice, numele greșite sau
iconița/țara, nu citește jurnalele rulărilor ca să găsească cauza.

---

# Analiza critică automată (o dată pe zi, la 06:45, înainte de prima postare)

Monitorul postează la **07:15, 12:15, 17:15 și 22:15** (ora Chișinăului). O singură dată pe zi, la **06:45**
(cu 30 de minute înainte de prima postare), pornește o sarcină programată Claude care urmează instrucțiunile de mai jos.
Din 04.12.2026 rulează o dată pe zi în loc de 4 (decizia utilizatoarei, pentru cost); verifică tot ce s-a publicat în ultimele 24 de ore.
Pe scurt: verifică proiectul, repară singură ce e clar stricat (printr-un PR îmbinat automat, doar dacă
verificarea trece) și îți scrie în canalul privat de ciorne doar ce are nevoie de decizia ta.
Dacă nu găsește nimic nou, nu trimite nimic.

Plase de siguranță:
1. Fiecare PR trece prin workflow-ul **verificare** (testele offline + construirea site-ului). Fără bifă verde nu se îmbină.
2. Îmbinarea o face workflow-ul **auto-imbinare** din repo, nu Claude: doar PR-uri cu eticheta `reparatie-automata`, doar
   cod și teste (nu configurație, persoane, fișe sau workflow-uri) și niciodată între :05 și :20 la orele de postare.
3. Dacă totuși testele pică la ora postării, monitorul rulează cu **ultima versiune stabilă** (eticheta git `stabil`,
   mutată automat după fiecare monitorizare reușită) și te anunță în canalul de ciorne.
4. Analiza nu folosește cheia ANTHROPIC_API_KEY (bugetul de 5 $ rămâne pentru sumarul lunar și traducere).

---

## Instrucțiuni pentru sesiunea programată (Claude)

Repo: `dariarussu1-lab/monitor-sanctiuni` (doar `gh api`, REST). Scrie totul în română. Utilizatoarea nu e tehnică.

### 0. Ora și termenul
- Află ora Chișinăului: `TZ=Europe/Chisinau date`. Postarea următoare = ora fixă următoare la :15.
- **Termen: HH:05** din ora postării (ex. pentru postarea de 07:15, ultima îmbinare la 07:05; workflow-ul o refuză după).
  Dacă nu apuci, PR-ul rămâne deschis cu eticheta; analiza următoare repornește îmbinarea (pasul 3.4).

### 1. Ce verifici (ultimele 24 de ore, adică toate cele 4 postări de la analiza precedentă)
1. **Rulările GitHub Actions**: `gh api "repos/dariarussu1-lab/monitor-sanctiuni/actions/runs?per_page=15"`.
   Pentru orice rulare eșuată: joburile și jurnalul (`.../actions/runs/{id}/jobs`, `.../actions/jobs/{job_id}/logs`).
   Caută și avertismente din jurnalul ultimei monitorizări reușite (surse căzute, Traceback prinse, „expect_min”, traduceri eșuate).
2. **Testele și site-ul**: `sh tests/run_tests.sh` și `python3 site/build.py` pe `main`.
3. **Ce a publicat monitorul**: ultimele commit-uri „monitorizare …” (diff pe `state/` și `data/`): știri repetate
   (același eveniment de două ori, RO/RU), texte rămase netraduse, linkuri stricate (`&amp;`, URL Google News nedecodat),
   postări Telegram care au trecut filtrul deși nu sunt despre sancțiuni/interes național, nume în grafie greșită,
   iconiță/țară greșită, ore greșite.
4. **Starea surselor** în `state/state.json`: fluxuri care nu răspund de mai multe rulări, EUR-Lex/Cellar, liste oficiale goale.
5. **PR-uri deschise** (`.../pulls?state=open`): nu dubla o reparație deja propusă; un PR cu eticheta `reparatie-automata` rămas neîmbinat (termen depășit) se repornește cu pasul 3.4, dacă e încă înainte de termen.
6. Raportul `data/rapoarte/linkuri.md`, dacă e mai nou decât analiza precedentă.

Notă: containerul nu are acces la site-urile surselor (proxy 403). Nu concluziona că o sursă e căzută doar pentru că nu
o poți deschide tu; folosește jurnalele Actions și `state/`.

### 2. Cum împarți problemele
**A. Reparat automat** (toate condițiile):
- e un bug clar (excepție, test care pică, site care nu se construiește, parsare greșită, codare stricată, dublură care
  încalcă o regulă deja existentă, link stricat mecanic), cu cauza găsită în cod;
- reparația readuce comportamentul deja decis, **nu schimbă** ce se publică intenționat, stilul mesajelor sau orele;
- fișiere permise (workflow-ul **auto-imbinare** refuză orice altceva): `monitor.py`, `verifica_linkuri.py`,
  `extract_registry.py`, `site/*.py`, `analiza/*.py`, `tests/`. Reparațiile în `site/continut/*.json`, `config.json` etc.
  merg ca PR deschis, la „de aprobat”;
- maximum un PR pe rulare, ~150 de rânduri modificate fără teste, cu **test de regresie** nou în `tests/`.
- Excepție utilă: dacă ultima monitorizare a eșuat după o reparație automată îmbinată de tine, **revert** la acel PR e reparație automată.

**B. Cere decizia ei** (notificare, fără să schimbi nimic): surse noi sau scoase, persoane/canale noi
(`config.json`, `persons.json`, `site/continut/conexe.json`), cuvinte-cheie din filtre (SANCTION_STEMS, NATIONAL_THREATS etc.),
formulări juridice („acuzat”, „condamnat”, biografii, fișe), stilul postărilor, workflow-urile din `.github/`,
orice înlocuire de link mort cu altă sursă, orice cost (API plătite), orice dubiu.

Nu schimba niciodată: secretele, `admin_chat_id`/`telegram_chat_id`, plasa de siguranță, testele existente (nu le slăbi și nu le dezactiva).

### 3. Reparația automată (categoria A)
1. Ramura de lucru indicată de sesiune (trebuie să înceapă cu `claude/`); commit cu mesaj în română; PR către `main`
   cu descriere scurtă în română (ce era stricat, dovada din jurnal, ce s-a schimbat, testul adăugat).
2. Local: `sh tests/run_tests.sh` și `python3 site/build.py` trebuie să treacă înainte de PR.
3. Imediat după crearea PR-ului pune eticheta:
   `gh api -X POST repos/dariarussu1-lab/monitor-sanctiuni/issues/{n}/labels -f "labels[]=reparatie-automata"`.
   **Nu îmbina tu PR-ul.** Îl îmbină workflow-ul **auto-imbinare** din repo, doar dacă verificarea **verificare** e verde,
   fișierele sunt permise și nu suntem la :05–:20 dinaintea unei postări.
4. Așteaptă terminarea verificării pe commit-ul PR-ului (`gh api ".../commits/{sha}/check-runs"`; cu instrumentul Monitor
   sau o buclă until, cel mult 10 minute), apoi pornește o dată îmbinarea, ca să nu depinzi de ordinea etichetă/verificare:
   `gh api -X POST repos/dariarussu1-lab/monitor-sanctiuni/actions/workflows/auto-imbinare.yml/dispatches -f ref=main -f "inputs[pr]={n}"`.
5. Verifică după ~1 minut dacă PR-ul e îmbinat (`.../pulls/{n}` → `merged`). Dacă nu, treci-l în notificare la „de aprobat”,
   cu motivul din jurnalul rulării auto-imbinare.

### 4. Notificarea în canalul de ciorne
- Citește `state/analiza_trimise.json` (cheie → data trimiterii). **Nu retrimite** o problemă cu aceeași cheie trimisă
  în ultimele 7 zile, decât dacă s-a agravat (atunci cheie nouă, ex. `...-v2`). Cheile: scurte, stabile, ex. `rss-ziarul-national-cazut`.
- **Dacă nu ai nici reparații îmbinate, nici probleme noi de decis: nu trimite nimic.**
- Altfel, un singur mesaj, text simplu (fără HTML), concis, lizibil pe telefon:

```
🔎 Analiză automată — 06:45, 04.12.2026

✅ Reparat automat
• Ce era stricat, într-o frază (PR #NN, link)

🟡 Am nevoie de decizia ta
1. Problema, într-o frază. Recomand: ... (de ce)
2. ...

Pentru aprobare, scrie în proiect, de ex.: „Aprob 1”.
```

- Trimiterea (pornește workflow-ul **analiza-critica**, care folosește botul și secretul din GitHub):

```
gh api -X POST repos/dariarussu1-lab/monitor-sanctiuni/actions/workflows/analiza.yml/dispatches \
  -f ref=main -f "inputs[mesaj]=$MESAJ" -f "inputs[chei]=cheie-1,cheie-2"
```
  Apoi confirmă că rularea a reușit (`.../actions/workflows/analiza.yml/runs?per_page=1`).

### 5. La final
Răspunde în sesiune cu un rezumat de 3–6 rânduri: ce ai verificat, ce ai reparat (PR), ce ai trimis la decizie,
sau „nimic nou”.
