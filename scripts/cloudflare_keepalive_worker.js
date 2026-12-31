/**
 * Cloudflare Cron Worker — Free 24/7 Keep-Alive for Render Free Tier ($0/mo).
 *
 * Pings https://twilio-voice-triad.onrender.com/health every 10 minutes
 * so incoming Twilio calls never hit a sleeping Render container (15s limit).
 *
 * Deploy:
 *   1. Cloudflare Dashboard -> Workers & Pages -> Create -> Create Worker
 *   2. Paste this file -> Deploy
 *   3. Settings -> Triggers -> Cron Triggers -> Add: every 10 min (cron: "star/10 * * * *")
 */

const TARGET_URL = "https://twilio-voice-triad.onrender.com/health";

export default {
  async scheduled(_event, _env, ctx) {
    ctx.waitUntil(
      fetch(TARGET_URL, {
        method: "GET",
        headers: { "User-Agent": "twilio-voice-triad-keepalive/1.0" },
      }).then((res) => {
        console.log(`Keep-alive ${TARGET_URL} -> HTTP ${res.status}`);
      })
    );
  },

  async fetch() {
    const res = await fetch(TARGET_URL, { method: "GET" });
    const body = await res.text();
    return new Response(body, {
      status: res.status,
      headers: { "Content-Type": "application/json" },
    });
  },
};
