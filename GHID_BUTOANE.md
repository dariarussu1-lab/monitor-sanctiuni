# Ghid: butoanele de aprobare cu răspuns imediat (Cloudflare)

Fără acest pas, o apăsare pe „Aprobă / Respinge / A1–A5” se aplică abia la rularea următoare (7:15, 12:15, 17:15, 22:15).
După acest pas, butoanele dispar **imediat** după apăsare, iar decizia finală apare în mesaj în **aproximativ un minut**.

Se face **o singură dată** și durează cam 10 minute. E gratuit (planul gratuit Cloudflare Workers).

Aveți nevoie de:
- **tokenul botului Telegram**: în Telegram, deschideți **@BotFather** → `/mybots` → alegeți botul → **API Token** → copiați-l;
- **cheia GitHub „cron monitor”** (cea care începe cu `github_pat_…`, din ghidul GHID_CRON.md, partea A). Dacă n-o mai aveți, faceți una nouă exact ca acolo și puneți-o și în cron-job.org.

---

## 1. Creați programul (3 minute)

1. Intrați pe [dash.cloudflare.com](https://dash.cloudflare.com) (același cont ca pentru site).
2. În meniul din stânga: **Compute (Workers)** → **Workers & Pages** → butonul **Create** → **Worker** (sau „Create Worker”, „Start with Hello World”).
3. La nume scrieți: `aprobari-butoane` → **Deploy**.
4. Apăsați **Edit code**. Ștergeți tot textul din stânga (Ctrl+A, Delete).
5. Deschideți fișierul [cloudflare/aprobari-worker.js](https://github.com/dariarussu1-lab/monitor-sanctiuni/blob/main/cloudflare/aprobari-worker.js) și apăsați butonul de copiere (pictograma cu două foi, sus-dreapta, „Copy raw file”).
6. Lipiți în Cloudflare (Ctrl+V) → **Deploy** (sus-dreapta).

## 2. Puneți cele două chei (3 minute)

7. Mergeți înapoi la programul `aprobari-butoane` → fila **Settings** → **Variables and Secrets** → **Add**.
8. Prima cheie:
   - **Type**: `Secret`
   - **Variable name**: `TELEGRAM_BOT_TOKEN`
   - **Value**: tokenul botului
9. **Add** din nou, a doua cheie:
   - **Type**: `Secret`
   - **Variable name**: `GITHUB_TOKEN`
   - **Value**: cheia `github_pat_…`
10. Apăsați **Deploy** (sau **Save and deploy**).

## 3. Porniți (1 minut)

11. Sus, pe pagina programului, e adresa lui, de forma `https://aprobari-butoane.NUMELE-DVS.workers.dev`. Deschideți-o în browser **adăugând la final** `/porneste`, de exemplu:
    ```
    https://aprobari-butoane.NUMELE-DVS.workers.dev/porneste
    ```
12. Trebuie să apară: **„✅ Gata. De acum butoanele din canalul de ciorne răspund imediat.”**

Gata. Apăsați un buton în canalul de ciorne: butoanele se schimbă pe loc în „⏳ … se aplică…”, iar în aproximativ un minut mesajul arată decizia finală.

---

## Actualizare 11.12.2026: răspunsuri cu poze, linkuri și text (2 minute)

Programul primește acum și **răspunsurile** dumneavoastră din canalul de ciorne: răspundeți (Reply) la un mesaj „📝 Ajută la fișă” sau la o propunere „Date lipsă” cu o fotografie, un link sau un text, iar în ~1 minut apare sub mesaj completarea pregătită, cu ✅ Aprob / ❌ Resping.

O singură dată:
1. [dash.cloudflare.com](https://dash.cloudflare.com) → **Workers & Pages** → `aprobari-butoane` → **Edit code**.
2. Ștergeți tot (Ctrl+A, Delete), copiați din nou [cloudflare/aprobari-worker.js](https://github.com/dariarussu1-lab/monitor-sanctiuni/blob/main/cloudflare/aprobari-worker.js) („Copy raw file”), lipiți → **Deploy**.
3. Deschideți `https://aprobari-butoane.daria-russu1.workers.dev/porneste`. Trebuie să apară „✅ Gata…”.

Cheile rămân aceleași. Botul trebuie să fie **administrator** în canalul de ciorne (este deja, pentru că trimite propunerile acolo). Pe mesajul dumneavoastră apare 👀 când răspunsul a fost primit.

---

## Dacă ceva nu merge

- **Butoanele nu reacționează deloc** (09.12.2026): un bot Telegram poate trimite apăsările unui singur program. Dacă același bot e folosit și în alt program (de exemplu n8n „Santinela”), acel program preia apăsările și butoanele de aici amuțesc. Monitorul trimite atunci un avertisment în canalul de ciorne. Reparare: deschideți `https://aprobari-butoane.daria-russu1.workers.dev/porneste`, iar celuilalt program dați-i un bot propriu (@BotFather → `/newbot`), altfel mută din nou apăsările la el.
- **„Nu s-a putut trimite la GitHub (cod 401)”**: cheia GitHub e greșită sau a expirat. Faceți una nouă (GHID_CRON.md, partea A) și înlocuiți-o la pasul 9 și în cron-job.org.
- **„Telegram a refuzat”** la pasul 12: tokenul botului e greșit. Refaceți pasul 8.
- **Oprire** (revenire la aplicarea la rularea următoare): deschideți adresa programului cu `/opreste?cheie=` urmat de primele 12 caractere din tokenul botului.
- Fiecare apăsare apare în GitHub → **Actions** → **aprobare**; fiecare răspuns cu poză/link/text, în **raspuns-date**.
- **Pe răspuns apare 😢 în loc de 👀**: cheia GitHub a expirat (vezi mai sus, cod 401).
- Când cheia GitHub expiră (11.01.2027), trebuie înlocuită în **trei** locuri: cele două cronjob-uri din cron-job.org și aici, la `GITHUB_TOKEN`.
