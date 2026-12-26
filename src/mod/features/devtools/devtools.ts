import systemToolbarCss from "./systemToolbar.css?inline";

const DEVTOOLS_STYLE_ID = "yandex-music-mod-devtools-style";
let toolbarTouched = false;

function applySystemToolbar(enabled: boolean) {
  const existing = document.getElementById(DEVTOOLS_STYLE_ID);
  if (enabled) {
    if (!existing) {
      const styleSheet = document.createElement("style");
      styleSheet.id = DEVTOOLS_STYLE_ID;
      styleSheet.textContent = systemToolbarCss;
      document.head.appendChild(styleSheet);
    }
  } else {
    existing?.remove();
  }
}

window.yandexMusicMod.onStorageChanged((key: string, value: unknown) => {
  if (key !== "devtools/systemToolbar") return;
  toolbarTouched = true;
  applySystemToolbar(value === true);
});

(async () => {
  const systemToolbarEnabled = await window.yandexMusicMod.getStorageValue("devtools/systemToolbar");
  console.log("[devtools] systemToolbarEnabled", systemToolbarEnabled);
  if (!toolbarTouched) {
    applySystemToolbar(systemToolbarEnabled === true);
  }
})();
