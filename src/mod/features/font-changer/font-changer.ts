import availableFonts from "@ui/assets/fonts/fonts.json";

const stylesheetName = "yandex-music-mod-font-changer-style";
const customFontFacesId = "yandex-music-mod-font-changer-custom-faces";
let updateGeneration = 0;

function escapeCssString(value: string): string {
  return String(value)
    .replace(/\\/g, "\\\\")
    .replace(/"/g, '\\"')
    .replace(/<\//g, "<\\/")
    .replace(/[\r\n]/g, "");
}

export type CustomFont = {
  // Уникальный id (используется как family и значение в Select)
  id: string;
  // Отображаемое имя в UI
  name: string;
  // CSS font-family — совпадает с id, чтобы избежать коллизий с системными шрифтами
  family: string;
  // data: URL содержимого шрифта (base64). woff2/woff/ttf/otf
  dataUri: string;
  // MIME-формат для @font-face src: format("woff2"|"woff"|"truetype"|"opentype")
  format: string;
};

async function getCustomFonts(): Promise<CustomFont[]> {
  const raw = await window.yandexMusicMod.getStorageValue("font-changer/customFonts");
  if (!Array.isArray(raw)) return [];
  // Базовая валидация — отсекаем мусор
  return raw.filter(
    (f: any) =>
      f && typeof f === "object" && typeof f.id === "string" && typeof f.family === "string" && typeof f.dataUri === "string",
  );
}

// Регистрируем все пользовательские @font-face в одном <style>. Перевешиваем
// блок целиком при каждом изменении — это проще и достаточно быстро.
function injectCustomFontFaces(customFonts: CustomFont[]): void {
  document.getElementById(customFontFacesId)?.remove();
  if (customFonts.length === 0) return;

  const css = customFonts
    .map(
      (f) => `@font-face {
  font-family: "${escapeCssString(f.family)}";
  src: url("${escapeCssString(f.dataUri)}") format("${escapeCssString(f.format)}");
  font-weight: normal;
  font-style: normal;
  font-display: swap;
}`,
    )
    .join("\n");

  const style = document.createElement("style");
  style.id = customFontFacesId;
  style.textContent = css;
  document.head.appendChild(style);
}

async function updateFont() {
  const gen = ++updateGeneration;
  const [savedFontValue, fontChangerEnabled, customFonts] = await Promise.all([
    window.yandexMusicMod.getStorageValue("font-changer/savedFont"),
    window.yandexMusicMod.getStorageValue("font-changer/enabled"),
    getCustomFonts(),
  ]);
  if (gen !== updateGeneration) return;

  document.getElementById(stylesheetName)?.remove();
  if (!fontChangerEnabled) {
    document.getElementById(customFontFacesId)?.remove();
    return;
  }

  injectCustomFontFaces(customFonts);

  // Сначала ищем среди встроенных, потом среди пользовательских
  const builtIn = availableFonts.find((font) => font.name === savedFontValue);
  const custom = customFonts.find((font) => font.id === savedFontValue || font.name === savedFontValue);
  const savedFont = builtIn || custom || availableFonts[0];

  console.log("[font-changer]", {
    savedFont,
    fontChangerEnabled,
    customFontsCount: customFonts.length,
  });

  if (!savedFont) {
    console.error("[font-changer]", "No font found");
    return;
  }

  const extraStylesheet = (savedFont as any).extraStylesheet || "";

  const styleSheet = document.createElement("style");
  styleSheet.id = stylesheetName;
  styleSheet.textContent = `* {
  font-family: "${escapeCssString(savedFont.family)}" !important;
}
${extraStylesheet}
`;
  document.head.appendChild(styleSheet);
}

window.yandexMusicMod.onStorageChanged((key: string, value: any) => {
  if (key.includes("font-changer")) updateFont();
});

updateFont();
