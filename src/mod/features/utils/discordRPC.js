const { BrowserWindow } = require("electron");
const { Client } = require("@xhayper/discord-rpc");

const CLIENT_ID = "1581405643078770880";
const REPOSITORY_URL = "https://github.com/Golopmoui3/YandexMusicBetaMod";
const POLL_INTERVAL_MS = 1_000;
const MAX_RECONNECT_DELAY_MS = 30_000;

let client = null;
let reconnectTimer = null;
let reconnectDelay = 3_000;
let pollTimer = null;
let lastActivityKey = null;
let lastStartTimestamp = null;
let connectionAttemptId = 0;

function clampRpcText(value) {
  if (typeof value !== "string") return undefined;
  const trimmed = value.trim();
  if (trimmed.length === 0) return undefined;
  if (trimmed.length === 1) return `${trimmed} `;
  return trimmed.length > 128 ? `${trimmed.slice(0, 125)}...` : trimmed;
}

function destroyClient(target) {
  if (!target) return;
  try {
    target.removeAllListeners?.();
    Promise.resolve(target.destroy?.()).catch((error) => {
      console.warn("[DISCORD RPC] Failed to destroy old client:", error);
    });
  } catch (error) {
    console.warn("[DISCORD RPC] Failed to destroy old client:", error);
  }
}

function scheduleReconnect(reason) {
  if (reconnectTimer) return;
  console.warn(`[DISCORD RPC] Reconnecting after ${reason} in ${reconnectDelay}ms`);

  connectionAttemptId++;
  const staleClient = client;
  client = null;
  lastActivityKey = null;
  destroyClient(staleClient);

  reconnectTimer = setTimeout(() => {
    reconnectTimer = null;
    void initRpc();
  }, reconnectDelay);
  reconnectDelay = Math.min(reconnectDelay * 2, MAX_RECONNECT_DELAY_MS);
}

async function initRpc() {
  if (client) return;
  const attemptId = ++connectionAttemptId;

  const nextClient = new Client({ clientId: CLIENT_ID });
  client = nextClient;

  const handleDisconnect = (eventName) => {
    if (client === nextClient && attemptId === connectionAttemptId) {
      scheduleReconnect(eventName);
    }
  };

  nextClient.on("ready", () => {
    if (client !== nextClient || attemptId !== connectionAttemptId) return;
    reconnectDelay = 3_000;
    lastActivityKey = null;
    console.log("[DISCORD RPC] Connected");
  });
  nextClient.on("disconnected", () => handleDisconnect("disconnect"));
  nextClient.on("error", () => handleDisconnect("error"));
  nextClient.on("close", () => handleDisconnect("close"));

  try {
    await nextClient.login();
  } catch (error) {
    console.error("[DISCORD RPC] Login failed:", error);
    if (client === nextClient && attemptId === connectionAttemptId) {
      scheduleReconnect("login failure");
    }
  }
}

function buildActivity(playerState) {
  const data = playerState.data;
  const trackMeta = data?.trackMeta;
  if (!trackMeta) return null;
  const artists = Array.isArray(trackMeta.artists) ? trackMeta.artists : [];
  const firstArtist = artists[0];
  const showArtist = playerState.showArtist !== false;
  const toHttpsImageUrl = (rawUri, size) => {
    if (typeof rawUri !== "string" || !rawUri.trim()) return undefined;
    const normalized = rawUri.trim().replace(/^https?:\/\//i, "").replaceAll("%%", size);
    return normalized ? `https://${normalized}` : undefined;
  };
  const artistAvatar = showArtist ? toHttpsImageUrl(firstArtist?.avatarUri, "100x100") : undefined;
  const position = Number(data.playback?.position) || 0;
  const duration = Number(data.playback?.duration) || 0;
  const now = Date.now();
  const startTimestamp = Math.round(now - position * 1_000);

  const activity = {
    type: 2,
    details: clampRpcText(trackMeta.version ? `${trackMeta.title} ${trackMeta.version}` : trackMeta.title),
    largeImageKey: toHttpsImageUrl(trackMeta.coverUri, "300x300"),
    largeImageText: clampRpcText(trackMeta.albums?.[0]?.title),
    smallImageKey: artistAvatar,
    smallImageText: showArtist ? clampRpcText(firstArtist?.name) : undefined,
    state: showArtist ? clampRpcText(artists.map((artist) => artist.name).join(", ")) : undefined,
    startTimestamp,
    endTimestamp: Math.round(now + Math.max(0, duration - position) * 1_000),
    buttons: [
      {
        label: "🎵 Открыть",
        url: "https://music.yandex.ru/track/" + encodeURIComponent(String(trackMeta.id)),
      },
    ],
    instance: false,
  };

  if (playerState.showModButton) {
    activity.buttons.push({ label: "💻 Yandex Music Mod", url: REPOSITORY_URL });
  }

  return activity;
}

async function updateActivity() {
  try {
    const activeClient = client;
    if (!activeClient?.user) return;

    const playerState = await getAppPlayerState();
    if (!playerState) return;

    if (!playerState.enabled || !playerState.data?.isPlaying || !playerState.data?.trackMeta) {
      if (lastActivityKey !== null) {
        await activeClient.user.clearActivity();
        lastActivityKey = null;
        lastStartTimestamp = null;
      }
      return;
    }

    const position = Number(playerState.data.playback?.position) || 0;
    const expectedStart = Math.round(Date.now() - position * 1_000);
    const seeked = lastStartTimestamp === null || Math.abs(expectedStart - lastStartTimestamp) > 3_000;

    const activityKey = JSON.stringify({
      id: playerState.data.trackMeta?.id,
      title: playerState.data.trackMeta?.title,
      playing: playerState.data.isPlaying,
      showArtist: playerState.showArtist,
      showModButton: playerState.showModButton,
    });
    if (activityKey === lastActivityKey && !seeked) return;

    const activity = buildActivity(playerState);
    if (!activity) return;
    await activeClient.user.setActivity(activity);
    lastActivityKey = activityKey;
    lastStartTimestamp = activity.startTimestamp;
  } catch (error) {
    console.warn("[DISCORD RPC] Activity update failed:", error);
  } finally {
    pollTimer = setTimeout(updateActivity, POLL_INTERVAL_MS);
  }
}

async function getAppPlayerState() {
  const windows = BrowserWindow.getAllWindows().filter((candidate) => !candidate.isDestroyed());
  for (const candidate of windows) {
    try {
      const state = await candidate.webContents.executeJavaScript(`
        (() => typeof window.__getPlayerState === "function" ? window.__getPlayerState() : undefined)()
      `);
      if (state !== undefined) return state;
    } catch {
      // Ignore secondary/unready windows
    }
  }
  return undefined;
}

void initRpc();
if (!pollTimer) void updateActivity();
