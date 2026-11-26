const accountsEl = document.getElementById("accounts");
const template = document.getElementById("account-template");
const cards = new Map(); // id -> { el, channelsLoaded }

async function api(path, options) {
  const res = await fetch(path, {
    headers: { "Content-Type": "application/json" },
    ...options,
  });
  return res.json();
}

function statusLabel(s) {
  return {
    offline: "Offline",
    connecting: "Connecting…",
    online: "Connected",
    in_voice: "In voice",
    error: "Error",
  }[s] || s;
}

function ensureCard(acc) {
  if (cards.has(acc.id)) return cards.get(acc.id).el;

  const node = template.content.cloneNode(true);
  const el = node.querySelector(".account-card");
  el.dataset.id = acc.id;
  el.querySelector(".label").textContent = acc.label;

  el.querySelector(".delete-btn").addEventListener("click", async () => {
    if (!confirm(`Remove "${acc.label}"? This also stops it.`)) return;
    await api(`/api/accounts/${acc.id}/delete`, { method: "POST" });
    el.remove();
    cards.delete(acc.id);
  });

  el.querySelector(".start-btn").addEventListener("click", () =>
    api(`/api/accounts/${acc.id}/start`, { method: "POST" })
  );
  el.querySelector(".stop-btn").addEventListener("click", () =>
    api(`/api/accounts/${acc.id}/stop`, { method: "POST" })
  );
  el.querySelector(".leave-btn").addEventListener("click", () =>
    api(`/api/accounts/${acc.id}/leave`, { method: "POST" })
  );
  el.querySelector(".join-btn").addEventListener("click", async () => {
    const channelId = el.querySelector(".channel-select").value;
    const selfMute = el.querySelector(".mute-check").checked;
    const selfDeaf = el.querySelector(".deaf-check").checked;
    if (!channelId) return;
    const r = await api(`/api/accounts/${acc.id}/join`, {
      method: "POST",
      body: JSON.stringify({ channel_id: channelId, self_mute: selfMute, self_deaf: selfDeaf }),
    });
    if (!r.ok) alert(r.error || "Could not join.");
  });

  accountsEl.appendChild(node);
  cards.set(acc.id, { el, channelsLoaded: false });
  return el;
}

async function loadChannels(accId, el, savedChannelId) {
  const r = await api(`/api/accounts/${accId}/channels`);
  const select = el.querySelector(".channel-select");
  if (!r.ok) {
    select.innerHTML = `<option value="">${r.error}</option>`;
    return;
  }
  select.innerHTML =
    `<option value="">Choose a voice channel…</option>` +
    r.channels.map((c) => `<option value="${c.id}">${c.name}</option>`).join("");
  if (savedChannelId) select.value = savedChannelId;
  cards.get(accId).channelsLoaded = true;
}

async function refresh() {
  const list = await api("/api/status");

  if (list.length === 0) {
    accountsEl.innerHTML = `<p class="empty">No accounts yet. Add one above to get started.</p>`;
    cards.clear();
    return;
  }
  const emptyMsg = accountsEl.querySelector(".empty");
  if (emptyMsg) emptyMsg.remove();

  for (const acc of list) {
    const el = ensureCard(acc);
    const dot = el.querySelector(".dot");
    dot.className = "dot " + acc.status;
    el.querySelector(".status-detail").textContent =
      acc.status_detail || statusLabel(acc.status);

    const card = cards.get(acc.id);
    if (acc.status === "online" || acc.status === "in_voice") {
      if (!card.channelsLoaded) {
        loadChannels(acc.id, el, acc.in_voice_channel_id || acc.saved_channel_id);
      }
    } else if (acc.status === "offline" || acc.status === "error") {
      card.channelsLoaded = false;
    }
  }
}

document.getElementById("add-form").addEventListener("submit", async (e) => {
  e.preventDefault();
  const label = document.getElementById("f-label").value.trim();
  const token = document.getElementById("f-token").value.trim();
  const guild_id = document.getElementById("f-guild").value.trim();
  const r = await api("/api/accounts/add", {
    method: "POST",
    body: JSON.stringify({ label, token, guild_id }),
  });
  if (r.ok) {
    e.target.reset();
    refresh();
  } else {
    alert(r.error || "Could not add account.");
  }
});

refresh();
setInterval(refresh, 4000);
