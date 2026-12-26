const electron = require("electron");
const fs = require("fs");
const path = require("path");
const { randomUUID } = require("crypto");
const { execFile } = require("child_process");
const sanitize = require("sanitize-filename");
const axios = require("axios");

let pathToFfmpeg = null;
try {
  const ffmpegBinary = require("ffmpeg-static");
  if (typeof ffmpegBinary !== "string" || ffmpegBinary.length === 0) {
    throw new Error("ffmpeg-static did not provide a binary for this platform");
  }
  pathToFfmpeg = ffmpegBinary.includes("app.asar.unpacked") ? ffmpegBinary : ffmpegBinary.replaceAll("app.asar", "app.asar.unpacked");
} catch (error) {
  console.error("[yandexMusicMod] ffmpeg-static init failed, track downloads will be disabled:", error);
}
const appFolder = electron.app.getPath("userData");
const settingsFilePath = path.join(appFolder, "mod_settings.json");
const defaultDownloadPath = path.join(appFolder, "Downloads");
const MAX_SETTING_VALUE_BYTES = 25 * 1024 * 1024;
const FORBIDDEN_SETTING_KEYS = new Set(["__proto__", "constructor", "prototype"]);

try {
  fs.mkdirSync(defaultDownloadPath, { recursive: true });
} catch (error) {
  console.error("[yandexMusicMod] Failed to create download directory:", error);
}

function errorMessage(error) {
  return error instanceof Error ? error.message : String(error);
}

function readSettings() {
  try {
    const raw = fs.readFileSync(settingsFilePath, "utf8");
    const parsed = JSON.parse(raw);
    if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) {
      throw new SyntaxError("Settings file root is not a JSON object");
    }
    return parsed;
  } catch (error) {
    if (error && error.code === "ENOENT") return {};
    throw error;
  }
}

function writeSettings(settings) {
  const tmpPath = `${settingsFilePath}.${randomUUID()}.tmp`;
  try {
    fs.writeFileSync(tmpPath, JSON.stringify(settings, null, 2), "utf8");
    fs.renameSync(tmpPath, settingsFilePath);
  } catch (error) {
    try {
      if (fs.existsSync(tmpPath)) fs.unlinkSync(tmpPath);
    } catch {
      // best-effort temp cleanup
    }
    throw error;
  }
}

function validateSettingKey(key) {
  if (typeof key !== "string" || key.length === 0 || key.length > 200 || FORBIDDEN_SETTING_KEYS.has(key)) {
    throw new TypeError("Invalid settings key");
  }
}

function validateSettingValue(value) {
  const serialized = JSON.stringify(value);
  if (serialized === undefined) throw new TypeError("Setting value is not JSON-serializable");
  if (Buffer.byteLength(serialized, "utf8") > MAX_SETTING_VALUE_BYTES) throw new RangeError("Setting value is too large");
}

try {
  const settingsExisted = fs.existsSync(settingsFilePath);
  let initialSettings;
  try {
    initialSettings = readSettings();
  } catch (error) {
    if (error instanceof SyntaxError) {
      const backupPath = `${settingsFilePath}.corrupt.${Date.now()}`;
      try {
        fs.copyFileSync(settingsFilePath, backupPath);
        console.warn(`[yandexMusicMod] Backed up corrupt settings to ${backupPath}`);
      } catch (backupError) {
        console.warn("[yandexMusicMod] Failed to back up corrupt settings:", errorMessage(backupError));
      }
      initialSettings = {};
    } else {
      throw error;
    }
  }
  if (!settingsExisted || !initialSettings.downloadFolderPath) {
    initialSettings.downloadFolderPath = initialSettings.downloadFolderPath || defaultDownloadPath;
    writeSettings(initialSettings);
  }
} catch (error) {
  console.error("[yandexMusicMod] Failed to initialize settings file:", errorMessage(error));
}

function isAllowedYandexHost(hostname) {
  const host = hostname.toLowerCase();
  return ["yandex.net", "yandex.ru", "yandex.com"].some(
    (domain) => host === domain || host.endsWith(`.${domain}`),
  );
}

function parseYandexHttpsUrl(rawUrl) {
  if (typeof rawUrl !== "string" || rawUrl.length === 0) throw new TypeError("URL is missing");
  const url = new URL(rawUrl);
  if (url.protocol !== "https:" || !isAllowedYandexHost(url.hostname)) {
    throw new TypeError("Only HTTPS URLs on Yandex domains are allowed");
  }
  return url.toString();
}

function assertAllowedSender(event) {
  const frameUrl = event?.senderFrame?.url;
  if (typeof frameUrl !== "string" || frameUrl.length === 0) {
    throw new Error("Blocked IPC call from unknown frame");
  }
  let parsed;
  try {
    parsed = new URL(frameUrl);
  } catch {
    throw new Error("Blocked IPC call from invalid frame URL");
  }
  const protocol = parsed.protocol.toLowerCase();
  if (protocol === "file:" || protocol === "app:" || protocol === "music:" || protocol === "music-application:") {
    return;
  }
  if (protocol === "https:" && isAllowedYandexHost(parsed.hostname)) {
    return;
  }
  if (protocol === "http:" && (parsed.hostname === "localhost" || parsed.hostname === "127.0.0.1")) {
    return;
  }
  throw new Error(`Blocked IPC call from unauthorized origin: ${parsed.origin}`);
}

function validateDirectoryPath(folderPath, mustExist = false) {
  if (typeof folderPath !== "string" || !path.isAbsolute(folderPath)) throw new TypeError("Directory path must be absolute");
  if (mustExist && (!fs.existsSync(folderPath) || !fs.statSync(folderPath).isDirectory())) {
    throw new TypeError("Directory does not exist");
  }
  return path.resolve(folderPath);
}

function runFfmpeg(args) {
  return new Promise((resolve, reject) => {
    execFile(pathToFfmpeg, args, { windowsHide: true, maxBuffer: 10 * 1024 * 1024 }, (error, _stdout, stderr) => {
      if (error) {
        reject(new Error(`FFmpeg failed: ${String(stderr || error.message).trim()}`));
        return;
      }
      resolve();
    });
  });
}

electron.ipcMain.handle("yandexMusicMod.getStorageValue", (event, key) => {
  assertAllowedSender(event);
  validateSettingKey(key);
  const settings = readSettings();
  return Object.prototype.hasOwnProperty.call(settings, key) ? settings[key] : null;
});

electron.ipcMain.handle("yandexMusicMod.setStorageValue", (event, key, value) => {
  assertAllowedSender(event);
  validateSettingKey(key);
  validateSettingValue(value);
  const settings = readSettings();
  settings[key] = value;
  writeSettings(settings);

  for (const window of electron.BrowserWindow.getAllWindows()) {
    if (!window.isDestroyed()) window.webContents.send("yandexMusicMod.storageValueUpdated", key, value);
  }
});

electron.ipcMain.handle("yandexMusicMod.selectDownloadFolder", async (event) => {
  assertAllowedSender(event);
  const result = await electron.dialog.showOpenDialog({ properties: ["openDirectory"], title: "Выберите папку для загрузки треков" });
  if (result.canceled || result.filePaths.length === 0) return { success: false, path: null };
  return { success: true, path: validateDirectoryPath(result.filePaths[0], true) };
});

electron.ipcMain.handle("yandexMusicMod.openFolder", async (event, folderPath) => {
  try {
    assertAllowedSender(event);
    const safePath = validateDirectoryPath(folderPath, true);
    const openError = await electron.shell.openPath(safePath);
    return openError ? { success: false, error: openError } : { success: true };
  } catch (error) {
    return { success: false, error: errorMessage(error) };
  }
});

electron.ipcMain.handle("yandexMusicMod.downloadTrack", async (event, downloadInfo, trackMeta, customDownloadPath = null) => {
  assertAllowedSender(event);
  let trackDecryptedPath = null;
  let trackTempFilePath = null;
  let trackCoverPath = null;

  try {
    if (!pathToFfmpeg) return { ok: false, error: "ffmpeg is unavailable in this build" };
    if (!downloadInfo || typeof downloadInfo !== "object") throw new TypeError("Invalid download info");
    if (!trackMeta || typeof trackMeta !== "object") throw new TypeError("Invalid track metadata");
    if (typeof downloadInfo.key !== "string" || typeof downloadInfo.codec !== "string") {
      throw new TypeError("Download key or codec is missing");
    }

    const downloadUrl = parseYandexHttpsUrl(downloadInfo.url);
    const configuredPath = customDownloadPath || readSettings().downloadFolderPath || defaultDownloadPath;
    const saveFolder = validateDirectoryPath(configuredPath);
    fs.mkdirSync(saveFolder, { recursive: true });

    const artists = Array.isArray(trackMeta.artists)
      ? trackMeta.artists.map((artist) => String(artist?.name || "")).filter(Boolean)
      : [];
    const title = typeof trackMeta.title === "string" && trackMeta.title.trim() ? trackMeta.title.trim() : "Unknown track";
    const version = typeof trackMeta.version === "string" ? trackMeta.version.trim() : "";
    const fallbackName = `track-${String(trackMeta.id || Date.now())}`;
    const baseName = artists.length > 0
      ? `${artists.join(", ")} - ${title}${version ? ` ${version}` : ""}`
      : `${title}${version ? ` ${version}` : ""}`;
    const trackFileName =
      sanitize(baseName).trim().slice(0, 180).replace(/[.\s]+$/, "") || fallbackName;
    const codec = downloadInfo.codec.toLowerCase();
    const fileExtension = codec.includes("flac") ? "flac" : codec.includes("mp3") ? "mp3" : "m4a";
    const trackFilePath = path.join(saveFolder, `${trackFileName}.${fileExtension}`);
    trackDecryptedPath = path.join(saveFolder, `.${randomUUID()}.dec.${fileExtension}`);
    trackTempFilePath = path.join(saveFolder, `.${randomUUID()}.${fileExtension}`);

    const response = await axios.get(downloadUrl, {
      responseType: "arraybuffer",
      timeout: 60_000,
      maxContentLength: 1024 * 1024 * 1024,
      maxRedirects: 0,
      validateStatus: () => true,
    });
    if (response.status !== 200) throw new Error(`Download failed with HTTP ${response.status}`);

    const decryptedData = await decryptYandexAudio(response.data, downloadInfo.key);
    await fs.promises.writeFile(trackDecryptedPath, Buffer.from(decryptedData));
    await runFfmpeg(["-hide_banner", "-loglevel", "error", "-i", trackDecryptedPath, "-c", "copy", "-y", trackTempFilePath]);

    let hasCover = false;

    if (typeof trackMeta.coverUri === "string" && trackMeta.coverUri.length > 0) {
      try {
        const normalizedCoverUri = trackMeta.coverUri.replace(/^https?:\/\//i, "").replaceAll("%%", "orig");
        const coverAddress = "https:" + "//" + normalizedCoverUri;
        const coverUrl = parseYandexHttpsUrl(coverAddress);
        const coverResponse = await axios.get(coverUrl, {
          responseType: "arraybuffer",
          timeout: 30_000,
          maxContentLength: 20 * 1024 * 1024,
          maxRedirects: 0,
          validateStatus: () => true,
        });
        const contentType = String(coverResponse.headers?.["content-type"] || "").split(";")[0].trim().toLowerCase();
        const coverExt = contentType === "image/png" ? "png" : contentType === "image/jpeg" || contentType === "image/jpg" ? "jpg" : null;
        const coverBuffer = Buffer.from(coverResponse.data || []);
        if (coverResponse.status === 200 && coverExt && coverBuffer.byteLength > 0) {
          trackCoverPath = path.join(saveFolder, `.${randomUUID()}.${coverExt}`);
          await fs.promises.writeFile(trackCoverPath, coverBuffer);
          hasCover = true;
        }
      } catch (error) {
        console.warn("Failed to download cover art:", errorMessage(error));
      }
    }

    const metadataArgs = [];
    const addMetadata = (key, value) => {
      if (value !== undefined && value !== null && String(value).length > 0) {
        metadataArgs.push("-metadata", `${key}=${String(value)}`);
      }
    };

    addMetadata("title", title);
    addMetadata("subtitle", version);
    addMetadata("artist", artists.join("/"));
    addMetadata("album", trackMeta.albums?.[0]?.title);
    addMetadata("genre", trackMeta.albums?.[0]?.genre);
    addMetadata("track", trackMeta.albums?.[0]?.trackPosition?.index);
    addMetadata("date", trackMeta.albums?.[0]?.year);
    addMetadata("releaseDate", trackMeta.albums?.[0]?.releaseDate);
    addMetadata("encoded_by", "yandexMusicMod");

    const buildFinalFfmpegArgs = (includeCover) => {
      const args = ["-hide_banner", "-loglevel", "error", "-i", trackTempFilePath];
      if (includeCover && trackCoverPath) {
        args.push("-i", trackCoverPath, "-map", "0:a:0", "-map", "1:v:0", "-disposition:v:0", "attached_pic");
      } else {
        args.push("-map", "0:a:0");
      }
      args.push("-c", "copy");
      if (fileExtension === "mp3") args.push("-id3v2_version", "3");
      args.push(...metadataArgs, "-y", trackFilePath);
      return args;
    };

    try {
      await runFfmpeg(buildFinalFfmpegArgs(hasCover));
    } catch (error) {
      if (!hasCover) throw error;
      console.warn("FFmpeg muxing with cover art failed, retrying without cover:", errorMessage(error));
      await runFfmpeg(buildFinalFfmpegArgs(false));
    }

    return { ok: true };
  } catch (error) {
    console.error("Download or decryption failed:", errorMessage(error));
    return { ok: false, error: errorMessage(error) };
  } finally {
    for (const temporaryPath of [trackDecryptedPath, trackTempFilePath, trackCoverPath]) {
      if (!temporaryPath || !fs.existsSync(temporaryPath)) continue;
      try {
        fs.unlinkSync(temporaryPath);
      } catch (error) {
        console.warn("Failed to remove temporary file:", errorMessage(error));
      }
    }
  }
});

electron.ipcMain.handle("yandexMusicMod.openDownloadDirectory", async (event) => {
  try {
    assertAllowedSender(event);
    const saveFolder = validateDirectoryPath(readSettings().downloadFolderPath || defaultDownloadPath);
    fs.mkdirSync(saveFolder, { recursive: true });
    const openError = await electron.shell.openPath(saveFolder);
    return openError ? { success: false, error: openError } : { success: true };
  } catch (error) {
    return { success: false, error: errorMessage(error) };
  }
});

async function decryptYandexAudio(encryptedData, secretKey) {
  if (!/^(?:[0-9a-fA-F]{2})+$/.test(secretKey)) throw new TypeError("Invalid audio decryption key");
  const bytes = secretKey.match(/.{1,2}/g);
  if (!bytes) throw new TypeError("Invalid audio decryption key");
  const keyData = new Uint8Array(bytes.map((byte) => Number.parseInt(byte, 16)));
  const cryptoKey = await crypto.subtle.importKey("raw", keyData, { name: "AES-CTR" }, false, ["decrypt"]);
  return crypto.subtle.decrypt({ name: "AES-CTR", counter: new Uint8Array(16), length: 128 }, cryptoKey, encryptedData);
}

mod_require("discordRPC");
