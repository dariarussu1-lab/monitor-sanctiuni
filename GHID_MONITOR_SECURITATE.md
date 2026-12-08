# Monitor de securitate națională: pornire pas cu pas

Buletinul zilnic de securitate națională, doar în Telegram. Folosește același bot, aceleași canale și aceleași chei ca monitorul de sancțiuni, deci **nu trebuie creat nimic nou**: doar 4 pași de pornire și 3 verificări.

Durează în total cam 20 de minute. Faceți pașii în ordine, unul câte unul.

---

## Pasul 1. Adăugați programul în proiect (GitHub, 3 minute)

1. Deschideți în browser:
   ```
   https://github.com/dariarussu1-lab/monitor-sanctiuni/compare/main...claude/santinela-telegram
   ```
2. Apăsați butonul verde **Create pull request**. Pe pagina următoare apăsați din nou **Create pull request**.
3. Așteptați 2–3 minute. Jos pe pagină apare verificarea **verificare / teste**. Trebuie să aibă o **bifă verde ✓**.
   - Dacă apare un **X roșu**, nu continuați. Scrieți-mi și repar.
4. Apăsați **Merge pull request**, apoi **Confirm merge**.
5. Trebuie să apară mesajul **„Pull request successfully merged and closed”** (sau „Merged”, mov).

## Pasul 2. Verificați cheile (GitHub, 1 minut)

Cheile există deja de la monitorul de sancțiuni. Doar verificați:

1. Deschideți:
   ```
   https://github.com/dariarussu1-lab/monitor-sanctiuni/settings/secrets/actions
   ```
2. La **Repository secrets** trebuie să vedeți ambele nume:
   - `TELEGRAM_BOT_TOKEN`
   - `ANTHROPIC_API_KEY`
3. Dacă sunt amândouă, treceți mai departe. **Nu le modificați.**

## Pasul 3. Actualizați programul butoanelor (Cloudflare, 3 minute)

Fără acest pas, butoanele ✅ Publică / ❌ Respinge ale buletinului nu fac nimic.

1. Deschideți [dash.cloudflare.com](https://dash.cloudflare.com) și intrați în cont (același ca pentru site).
2. În meniul din stânga: **Compute (Workers)** → **Workers & Pages**.
3. Apăsați pe programul **aprobari-butoane**.
4. Sus-dreapta, apăsați **Edit code**.
5. Click în textul din stânga, apoi **Ctrl+A** și **Delete** (pe Mac: **Cmd+A**, **Delete**). Textul trebuie să dispară complet.
6. Într-o filă nouă deschideți:
   ```
   https://github.com/dariarussu1-lab/monitor-sanctiuni/blob/main/cloudflare/aprobari-worker.js
   ```
   Sus-dreapta, deasupra codului, apăsați pictograma cu **două foi** („Copy raw file”).
7. Înapoi în Cloudflare, click în zona goală și **Ctrl+V** (pe Mac: **Cmd+V**).
8. Apăsați **Deploy** (sus-dreapta) și confirmați dacă vi se cere.
9. **Nu** este nevoie să deschideți din nou adresa cu `/porneste`. Cheile programului rămân aceleași.

## Pasul 4. Ora zilnică, 06:30 (cron-job.org, 5 minute)

1. Deschideți [console.cron-job.org](https://console.cron-job.org) și intrați în cont.
2. Apăsați **Create cronjob**.
3. Fila **Common**:
   - **Title**: `Monitor de securitate`
   - **URL**:
     ```
     https://api.github.com/repos/dariarussu1-lab/monitor-sanctiuni/actions/workflows/santinela.yml/dispatches
     ```
   - **Execution schedule**: alegeți **Custom**
     - **Hours**: bifați doar **6**
     - **Minutes**: bifați doar **30**
     - zilele, lunile și zilele săptămânii rămân pe „Every”
4. Fila **Advanced**:
   - **Time zone**: `Europe/Chisinau`
   - **Headers**: apăsați **Add** de două ori și completați:

     | Key | Value |
     |---|---|
     | `Authorization` | `Bearer github_pat_…` (aceeași cheie ca în cronjob-ul „Monitorizare”) |
     | `Accept` | `application/vnd.github+json` |

     Cheia o puteți copia din cronjob-ul **Monitorizare** existent: deschideți-l → fila **Advanced** → **Headers**.
   - **Request method**: `POST`
   - **Request body**:
     ```
     {"ref":"main","inputs":{"actiune":"buletin-programat"}}
     ```
5. Apăsați **Test run**, apoi **Start test run**. Rezultatul corect este **204 No Content**.
   - **401**: cheia e greșită sau lipsește cuvântul `Bearer` urmat de un spațiu.
   - **404**: URL-ul e greșit (sau Pasul 1 nu e făcut).
   - **422**: Request body e greșit. Copiați-l din nou exact de aici.
6. Apăsați **Create** (sau **Save**).
7. Testul de la punctul 5 a creat deja o ciornă reală în canalul de ciorne. E în regulă: o puteți publica sau respinge (Verificarea C).

---

## Verificarea A. Botul poate scrie (1 minut)

1. Deschideți:
   ```
   https://github.com/dariarussu1-lab/monitor-sanctiuni/actions/workflows/santinela.yml
   ```
   (sau: GitHub → fila **Actions** → în stânga **monitor-securitate**).
2. În dreapta, apăsați **Run workflow**. La „Ce rulează” alegeți **test-telegram** → butonul verde **Run workflow**.
3. În aproximativ un minut, în **canalul de ciorne** apare:
   **„✅ Monitor de securitate: botul poate scrie în canalul de ciorne.”**

## Verificarea B. Ciornă de probă, fără să trimită nimic (3 minute)

1. Aceeași pagină → **Run workflow** → alegeți **ciorna-de-proba** → **Run workflow**.
2. Așteptați să apară bifa verde lângă rulare (2–3 minute), apoi apăsați pe rulare → **run** → pasul **Ciornă de probă (doar în jurnal)**.
3. Acolo vedeți buletinul de azi, exact cum ar arăta. Nu a ajuns nicăieri în Telegram.
4. Dacă apar știri care nu țin de securitate, spuneți-mi: ajustez cuvintele-cheie.

## Verificarea C. Primul buletin adevărat

1. Dacă la Pasul 4 ați făcut **Test run**, ciorna e deja în **canalul de ciorne**. Altfel: aceeași pagină → **Run workflow** → **buletin** → **Run workflow**.
2. În canalul de ciorne apare mesajul **„📝 Ciornă Monitor de securitate: necesită autorizare editorială”**, cu imaginea articolului principal și butoanele **✅ Publică** / **❌ Respinge**.
3. Citiți-l. Apăsați:
   - **✅ Publică**: butoanele se schimbă imediat în „⏳ … se aplică…”. În aproximativ un minut, buletinul apare în **canalul principal**, iar ciorna arată **„✅ Publicată în canal”**.
   - **❌ Respinge**: nu se publică nimic.

---

## De acum, în fiecare zi

- La **06:30** vine ciorna în canalul de ciorne. Nimic nu ajunge în canalul principal fără apăsarea dvs. pe **✅ Publică**.
- O ciornă neaprobată în **30 de ore** expiră; știrile ei intră în buletinul următor.
- Uneori vin și mesaje **„🔎 Monitor de securitate: sursă nouă”**, cu butoanele **A1–A5** / **❌ Respinge**:
  A1 oficial · A2 presă independentă · A3 site de știri · A4 propagandă · A5 Telegram neconfirmat.
  La aprobare, site-ul intră automat în colectare.
- Mesajele **„⚠️ … fluxuri RSS nu mai răspund”** vin doar când se schimbă ceva. Nu trebuie făcut nimic imediat; analiza automată de dimineață le urmărește.

## Dacă ceva nu merge

- **Butonul nu face nimic** sau răspunde „Nu s-a putut trimite la GitHub (cod 401)”: cheia GitHub a expirat. Faceți una nouă (GHID_CRON.md, partea A) și puneți-o în **trei** locuri în cron-job.org (Monitorizare, Sumar lunar, Monitor de securitate) și în Cloudflare (`GITHUB_TOKEN`).
- **Butoanele nu răspund deloc** după Pasul 3: verificați în Cloudflare că ați apăsat **Deploy**.
- **Publicare manuală**, fără butoane: GitHub → Actions → **monitor-securitate-aprobare** → **Run workflow**: la „propunere” scrieți numărul ciornei (de forma `d202612090630`, e în folderul `santinela/state/ciorne/`), la „alegere” scrieți `pub` → **Run workflow**.
- **Nu a venit ciorna la 06:30**: GitHub → Actions → **monitor-securitate**: ultima rulare are X roșu? Deschideți-o și trimiteți-mi o captură.
