import { onYandexApiResponse } from "~/mod/features/utils/utils";

let experimentsOverride: any[] = [];
let overrideTouched = false;

async function loadExperimentsOverride(): Promise<void> {
  const experimentsOverrideValue =
    (await window.yandexMusicMod.getStorageValue("settings/accountExperimentsOverride")) || [];

  console.log("[experimentsOverride] ", experimentsOverrideValue);
  if (!overrideTouched) {
    experimentsOverride = Array.isArray(experimentsOverrideValue) ? [...experimentsOverrideValue] : [];
  }
}

const overridesReady = loadExperimentsOverride();

window.yandexMusicMod.onStorageChanged((key: string, value: any) => {
  if (key === "settings/accountExperimentsOverride") {
    overrideTouched = true;
    experimentsOverride = Array.isArray(value) ? [...value] : [];
  }
});

onYandexApiResponse("/account/experiments/details", async function (response: any) {
  await overridesReady;
  console.log(`[experimentsOverride] Original experiments:`, response.data);

  if (!experimentsOverride || experimentsOverride.length === 0) {
    console.log(`[experimentsOverride] No overrides configured, returning original data`);
    return undefined;
  }

  // Clone the original response data
  const modifiedData = { ...response.data };

  // Apply overrides from settings
  experimentsOverride.forEach((override: any) => {
    if (override.id && modifiedData[override.id]) {
      console.log(`[experimentsOverride] Overriding experiment ${override.id}:`, override.value);
      modifiedData[override.id] = override.value;
    } else if (override.id) {
      console.log(`[experimentsOverride] Adding new experiment ${override.id}:`, override.value);
      modifiedData[override.id] = override.value;
    }
  });

  console.log(`[experimentsOverride] Modified experiments:`, modifiedData);
  return modifiedData;
});
