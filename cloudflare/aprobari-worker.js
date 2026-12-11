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
// 11.12.2026: tot aici ajung și RĂSPUNSURILE din canalul de ciorne (Reply cu poză / link / text la un mesaj
// „📝 Ajută la fișă” sau la o propunere „Date lipsă”): programul pune 👀 pe mesaj și pornește workflow-ul
// „raspuns-date”, care pregătește completarea fișei și răspunde sub mesaj cu ✅ Aprob / ❌ Resping.
// Pornire: deschideți o dată în browser adresa programului + /porneste (și din nou după ce lipiți o versiune nouă).
// Oprire (revenire la aplicarea la rularea următoare): adresa + /opreste?cheie=<primele 12 caractere din tokenul botului>.

const REPO = "dariarussu1-lab/monitor-sanctiuni";
const ADMIN_CHAT = "-1005878797474"; // canalul privat de ciorne (admin_chat_id din config.json)
const UPDATES = ["callback_query", "channel_post", "message"];
const LABEL = { a: "✅ Aprobată", r: "❌ Respinsă", A1: "✅ A1", A2: "✅ A2", A3: "✅ A3", A4: "✅ A4", A5: "✅ A5" };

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

async function dispatch(env, workflow, inputs) {
  return fetch(`https://api.github.com/repos/${REPO}/actions/workflows/${workflow}/dispatches`, {
    method: "POST",
    headers: {
      Authorization: `Bearer ${env.GITHUB_TOKEN}`, Accept: "application/vnd.github+json",
      "User-Agent": "aprobari-worker", "Content-Type": "application/json",
    },
    body: JSON.stringify({ ref: "main", inputs }),
  });
}

// Un răspuns (Reply) în canalul de ciorne → workflow-ul „raspuns-date”.
async function reply(env, m) {
  if (String((m.chat || {}).id) !== ADMIN_CHAT || (m.from && m.from.is_bot) || m.via_bot) return new Response("ok");
  const photos = m.photo || [];
  const doc = m.document && /^image\//.test(m.document.mime_type || "") ? m.document : null;
  const foto = photos.length ? photos[photos.length - 1].file_id : (doc ? doc.file_id : "");
  let text = m.text || m.caption || "";
  for (const e of [...(m.entities || []), ...(m.caption_entities || [])]) {
    if (e.type === "text_link" && e.url && !text.includes(e.url)) text += "\n" + e.url; // linkurile ascunse sub cuvinte
  }
  const la = m.reply_to_message ? String(m.reply_to_message.message_id) : "";
  // doar răspunsurile la un mesaj (sau mesajele care încep cu numărul fișei, ex. „42 …”, „O19 …”)
  if (!la && !/^\s*#?\s*(\d{2}|[AaOo]\d{2})\b/.test(text)) return new Response("ok");
  if (!foto && !text.trim()) return new Response("ok");
  const d = await dispatch(env, "raspuns-date.yml", {
    mesaj: String(m.message_id), raspuns_la: la, text: text.slice(0, 3500), foto,
  });
  await tg(env, "setMessageReaction", {
    chat_id: m.chat.id, message_id: m.message_id, reaction: [{ type: "emoji", emoji: d.status === 204 ? "👀" : "😢" }],
  });
  return new Response("ok");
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
          url: url.origin + "/telegram", secret_token: secret, allowed_updates: UPDATES,
        });
        return page(r.ok ? "✅ Gata. De acum butoanele din canalul de ciorne răspund imediat, iar răspunsurile (Reply) cu poze, " +
                           "linkuri sau text ajung la fișe. Puteți închide pagina."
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
    const post = u.channel_post || u.message;
    if (post) return reply(env, post);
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
    if (!LABEL[choice] || !/^[ps]\d{1,9}$/.test(tok || "")) {
      await answer("");
      return new Response("ok");
    }
    const who = ((cq.from || {}).first_name || "").slice(0, 60);
    const d = await dispatch(env, "aprobare.yml", { propunere: tok, alegere: choice, cine: who });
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
