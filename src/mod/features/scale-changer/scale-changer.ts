const stylesheetName = "yandex-music-mod-scale-changer-style";
const MIN_SCALE = 0.5;
const MAX_SCALE = 2.5;
let updateGeneration = 0;

function normalizeScale(value: unknown): number {
  const parsed = typeof value === "number" ? value : Number(value);
  if (!Number.isFinite(parsed) || parsed < MIN_SCALE || parsed > MAX_SCALE) return 1;
  return parsed;
}

async function updateScale() {
  const generation = ++updateGeneration;
  const rawScale = await window.yandexMusicMod.getStorageValue("scale-changer/savedScale");
  if (generation !== updateGeneration) return;

  const savedScale = normalizeScale(rawScale);

  console.log("[scale-changer]", {
    savedScale,
  });

  document.getElementById(stylesheetName)?.remove();

  const styleSheet = document.createElement("style");
  styleSheet.id = stylesheetName;
  styleSheet.textContent = `div[class*="DefaultLayout_root_"] {
  zoom: ${savedScale} !important;
}
`;
  document.head.appendChild(styleSheet);
}

window.yandexMusicMod.onStorageChanged((key: string, value: any) => {
  if (key.includes("scale-changer")) updateScale();
});

updateScale();
