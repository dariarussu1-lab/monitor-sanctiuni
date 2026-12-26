# Ghid: pornirea automată a monitorizării cu cron-job.org

GitHub nu pornește singur rulările programate în acest repository, deși fișierul `.github/workflows/monitor.yml` e corect. Ca monitorizarea să ruleze automat, un serviciu gratuit, **cron-job.org**, îi cere lui GitHub să pornească rularea la ore fixe.

Durează în total cam 10 minute. Aveți nevoie de cheia GitHub (Partea A) și de un cont pe cron-job.org (Partea B).

---

## Partea A: cheia GitHub (5 minute)

Cheia îi permite lui cron-job.org **doar** să pornească rulările din acest repository. Nu poate citi sau modifica fișierele.

1. Deschideți [github.com/settings/personal-access-tokens/new](https://github.com/settings/personal-access-tokens/new). Pe pagină scrie „New fine-grained personal access token”.
2. La **Token name** scrieți: `cron monitor`
3. La **Expiration** alegeți **Custom** și o dată peste un an. *(Peste un an trebuie făcută o cheie nouă: repetați Partea A și înlocuiți cheia la pasul 11.)*
4. La **Repository access** alegeți **Only select repositories**, apoi din listă **monitor-sanctiuni**.
5. La **Permissions** apăsați **Add permissions** (sau deschideți **Repository permissions**), căutați **Actions** și alegeți **Read and write**. Nu bifați nimic altceva.
6. Jos, apăsați **Generate token**, apoi confirmați.
7. Copiați cheia care începe cu `github_pat_…` și păstrați-o undeva, de exemplu într-un fișier de notițe. **GitHub nu o mai arată a doua oară. Nu o trimiteți nimănui.**

---

## Partea B: rularea o dată pe zi, la 6:30 (din 26.12.2026; înainte: de 4 ori)

8. Intrați pe [console.cron-job.org/signup](https://console.cron-job.org/signup), faceți-vă cont gratuit și confirmați emailul.
9. Apăsați **Create cronjob**.
10. În fila **Common** completați:
    - **Title**: `Monitorizare`
    - **URL**:
      ```
      https://api.github.com/repos/dariarussu1-lab/monitor-sanctiuni/actions/workflows/monitor.yml/dispatches
      ```
    - **Execution schedule**: alegeți **Custom**
      - **Hours**: bifați doar **6**
      - **Minutes**: bifați **30**
      - zilele, lunile și zilele săptămânii rămân pe „Every”
11. În fila **Advanced** completați:
    - **Time zone**: `Europe/Chisinau`
    - **Headers**: apăsați **Add** de două ori:

      | Key | Value |
      |---|---|
      | `Authorization` | `Bearer github_pat_…` (cuvântul Bearer, un spațiu, apoi cheia de la pasul 7) |
      | `Accept` | `application/vnd.github+json` |

    - **Request method**: `POST`
    - **Request body**:
      ```
      {"ref":"main","inputs":{"actiune":"monitorizare"}}
      ```
12. Apăsați **Test run**, apoi **Start test run**. Rezultatul corect este **204 No Content**. În GitHub, la **Actions**, apare o rulare nouă.
    - **401**: cheia e greșită sau lipsește cuvântul `Bearer` urmat de un spațiu.
    - **403**: cheia nu are dreptul **Actions: Read and write** (pasul 5).
    - **404**: URL-ul e greșit sau cheia nu are acces la repository-ul monitor-sanctiuni (pasul 4).
    - **422**: Request body e greșit. Copiați-l din nou exact de aici.
13. Apăsați **Create** (sau **Save**).

---

## Partea C: sumarul lunar (2 minute)

14. Repetați pașii 9–13, cu aceste diferențe:
    - **Title**: `Sumar lunar`
    - **Execution schedule → Custom**: **Days of month** doar **1**, **Hours** doar **8**, **Minutes** doar **0**
    - **Request body**:
      ```
      {"ref":"main","inputs":{"actiune":"sumar-lunar"}}
      ```
    - **Nu** apăsați Test run aici, ca să nu porniți acum un sumar. Sumarul ajunge ca ciornă în canalul privat. Îl publicați din Actions → Run workflow → `publica-sumar`.

---

## Bine de știut

- Dacă GitHub își revine și pornește și el rularea, nu e nicio problemă: o știre deja trimisă nu se mai trimite a doua oară.
- În cron-job.org, la **History**, vedeți fiecare apel. Răspunsul 204 înseamnă că rularea a pornit.
- Pentru oprire temporară: în cron-job.org, la cronjob, comutatorul **Enabled**.

## Partea D: anunțuri când ceva nu merge (2 minute, recomandat)

1. În cron-job.org, deschideți cronjob-ul **Monitorizare sancțiuni** → tabul **Notifications** (sau **Settings → Notifications**).
2. Bifați **Notify me when execution fails** (și, dacă apare, **when the cronjob will be disabled because of too many failures**). Salvați. Veți primi email dacă GitHub refuză apelul, de exemplu când cheia a expirat.
3. Monitorizarea vă anunță singură în canalul privat de ciorne:
   - când au fost ratate rulări (au trecut peste 11 ore de la rularea precedentă);
   - cu 14, 7, 3 și 1 zile înainte să expire cheia GitHub.
4. Când faceți o cheie nouă (partea A), puneți-o în toate cronjob-urile (antetul `Authorization`) și scrieți noua dată de expirare în `config.json`, la `"cron_key_expires"` (format `AAAA-LL-ZZ`).

## Partea E: căutarea zilnică de sancționați noi, la 15:00 (2 minute)

Caută în fiecare zi, în listele oficiale de sancțiuni, cetățeni și firme din Republica Moldova care nu sunt încă în registru și trimite propunerile cu ✅ Aprob / ❌ Resping în canalul de ciorne.

1. În cron-job.org, deschideți cronjob-ul **Monitorizare** și apăsați **Clone** (sau **Copy**). Dacă nu găsiți butonul, faceți unul nou cu **Create cronjob**, completat ca la pașii 10–11.
2. Schimbați doar:
   - **Title**: `Noi sancționați`
   - **URL**:
     ```
     https://api.github.com/repos/dariarussu1-lab/monitor-sanctiuni/actions/workflows/noi-sanctionati.yml/dispatches
     ```
   - **Execution schedule → Custom**: **Hours** doar **15**, **Minutes** doar **0**
   - **Request body**:
     ```
     {"ref":"main"}
     ```
   - Antetele (`Authorization` cu cheia și `Accept`) și **Time zone** `Europe/Chisinau` rămân la fel.
3. Apăsați **Test run → Start test run**. Rezultatul corect este **204 No Content**; în câteva minute apare în canalul de ciorne nota „🔎 Căutare zilnică în listele oficiale de sancțiuni” și primele propuneri.
4. Apăsați **Create** (sau **Save**).

Dacă jobul nu pornește într-o zi, monitorizarea de la 17:15 pornește singură căutarea.
