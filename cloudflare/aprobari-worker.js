// Butoanele din canalul de ciorne răspund IMEDIAT (cerut de utilizatoare 05.12.2026).
//
// Ce face: când apăsați un buton (Aprobă / Respinge / A1–A5), Telegram trimite apăsarea aici.
// Programul (1) scoate imediat butoanele și pune în locul lor alegerea („⏳ … se aplică”),
// (2) pornește pe GitHub workflow-ul „aprobare”, care în ~1 minut aplică alegerea (config.json,
// niveluri_surse.json, data/persoane_auto.json) și rescrie mesajul cu decizia finală.
//
// Setări (Cloudflare → Worker → Settings → Variables and Secrets), ambele de tip „Secret”:
//   TELEGRAM_BOT_TOKEN  tokenul botului (același ca în GitHub)
//   GITHUB_TOKEN        cheia „cron monitor” (github_pat_…, permisiunea Actions: Read and write)
// Pornire: deschideți o dată în browser adresa programului + /porneste.
// 08.12.2026: același bot și același canal de ciorne servesc și Monitorul de securitate națională (folderul santinela/). Butoanele ei
// (ciorne d…: pub / r; surse noi n…: A1–A5 / r) pornesc workflow-ul „santinela-aprobare” în loc de „aprobare”.
// După ce înlocuiți codul în Cloudflare, nu e nevoie de /porneste din nou.
// Oprire (revenire la aplicarea la rularea următoare): adresa + /opreste?cheie=<primele 12 caractere din tokenul botului>.

const REPO = "dariarussu1-lab/monitor-sanctiuni";
const ADMIN_CHAT = "-1005878797474"; // canalul privat de ciorne (admin_chat_id din config.json)
const LABEL = { a: "✅ Aprobată", r: "❌ Respinsă", A1: "✅ A1", A2: "✅ A2", A3: "✅ A3", A4: "✅ A4", A5: "✅ A5",
                pub: "✅ Publicare" };

// propunere → workflow-ul care o aplică (null = apăsare necunoscută)
function workflowFor(choice, tok) {
  if (/^[ps]\d{1,6}$/.test(tok) && choice !== "pub") return "aprobare.yml";       // monitorul de sancțiuni
  if (/^d\d{12,14}$/.test(tok) && (choice === "pub" || choice === "r")) return "santinela-aprobare.yml";
  if (/^n\d{12,14}$/.test(tok) && choice !== "pub" && choice !== "a") return "santinela-aprobare.yml";
  return null;
}

async function secretOf(token) {
  const h = await crypto.subtle.digest("SHA-256", new TextEncoder().encode("aprobari:" + token));
  return [...new Uint8Array(h)].map((b) => b.toString(16).padStart(2, "0")).join("").slice(0, 48);
}

async function tg(env, method, body) {
  const r = await fetch(`https://api.telegram.org/bot${env.TELEGRAM_BOT_TOKEN}/${method}`, {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify(body),
  });
  return r.json();
}

function page(text) {
  return new Response(`<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width">` +
    `<body style="font:18px system-ui;padding:24px;max-width:640px">${text}</body>`,
    { headers: { "content-type": "text/html; charset=utf-8" } });
}

export default {
  async fetch(req, env) {
    const url = new URL(req.url);
    if (!env.TELEGRAM_BOT_TOKEN || !env.GITHUB_TOKEN) {
      return page("⚠ Lipsesc setările TELEGRAM_BOT_TOKEN și/sau GITHUB_TOKEN (Settings → Variables and Secrets).");
    }
    const secret = await secretOf(env.TELEGRAM_BOT_TOKEN);

    if (req.method === "GET") {
      if (url.pathname === "/porneste") {
        const r = await tg(env, "setWebhook", {
          url: url.origin + "/telegram", secret_token: secret, allowed_updates: ["callback_query"],
        });
        return page(r.ok ? "✅ Gata. De acum butoanele din canalul de ciorne răspund imediat. Puteți închide pagina."
                         : "⚠ Telegram a refuzat: " + (r.description || "eroare necunoscută"));
      }
      if (url.pathname === "/opreste" && url.searchParams.get("cheie") === env.TELEGRAM_BOT_TOKEN.slice(0, 12)) {
        const r = await tg(env, "deleteWebhook", {});
        return page(r.ok ? "Oprit. Apăsările se aplică din nou la rularea următoare." : "⚠ " + r.description);
      }
      return page("Programul pentru butoanele de aprobare funcționează. Pornire: adăugați <b>/porneste</b> la adresă.");
    }

    if (url.pathname !== "/telegram" || req.headers.get("X-Telegram-Bot-Api-Secret-Token") !== secret) {
      return new Response("", { status: 403 });
    }
    const u = await req.json();
    const cq = u.callback_query;
    if (!cq) return new Response("ok");
    const msg = cq.message || {};
    const answer = (text, alert = false) => tg(env, "answerCallbackQuery", { callback_query_id: cq.id, text, show_alert: alert });
    if (String((msg.chat || {}).id) !== ADMIN_CHAT) {
      await answer("");
      return new Response("ok");
    }
    const [choice, tok] = (cq.data || "").split(":");
    if (choice === "x") {
      await answer("Alegerea a fost deja trimisă și se aplică în aproximativ un minut.");
      return new Response("ok");
    }
    const wf = LABEL[choice] ? workflowFor(choice, tok || "") : null;
    if (!wf) {
      await answer("");
      return new Response("ok");
    }
    const who = ((cq.from || {}).first_name || "").slice(0, 60);
    const d = await fetch(`https://api.github.com/repos/${REPO}/actions/workflows/${wf}/dispatches`, {
      method: "POST",
      headers: {
        Authorization: `Bearer ${env.GITHUB_TOKEN}`, Accept: "application/vnd.github+json",
        "User-Agent": "aprobari-worker", "Content-Type": "application/json",
      },
      body: JSON.stringify({ ref: "main", inputs: { propunere: tok, alegere: choice, cine: who } }),
    });
    if (d.status !== 204) {
      await answer(`Nu s-a putut trimite la GitHub (cod ${d.status}). Încercați din nou peste un minut; ` +
                   `dacă se repetă, cheia GitHub poate fi expirată.`, true);
      return new Response("ok");
    }
    await tg(env, "editMessageReplyMarkup", {
      chat_id: msg.chat.id, message_id: msg.message_id,
      reply_markup: { inline_keyboard: [[{ text: `⏳ ${LABEL[choice]} · se aplică…`, callback_data: "x:" + tok }]] },
    });
    await answer(`${LABEL[choice]}. Se aplică în aproximativ un minut.`);
    return new Response("ok");
  },
};
