declare global {
  interface Window {
    __yamodAudioElements?: Set<HTMLAudioElement>;
    __yamodGetActiveAudio?: () => HTMLAudioElement | null;
  }
}

const MAX_TRACKED_AUDIO_ELEMENTS = 50;

export function initAudioElementTracker(): void {
  if (typeof document === "undefined" || window.__yamodGetActiveAudio) return;

  const audioElements = new Set<HTMLAudioElement>();
  const lastActivity = new WeakMap<HTMLAudioElement, number>();
  const controllers = new WeakMap<HTMLAudioElement, AbortController>();
  let activitySequence = 0;
  window.__yamodAudioElements = audioElements;

  const markActive = (audio: HTMLAudioElement) => {
    lastActivity.set(audio, ++activitySequence);
  };

  const evictAudio = (target: HTMLAudioElement) => {
    controllers.get(target)?.abort();
    controllers.delete(target);
    audioElements.delete(target);
  };

  const trackAudio = (audio: HTMLAudioElement) => {
    if (audioElements.has(audio)) return;
    audioElements.add(audio);
    const controller = new AbortController();
    controllers.set(audio, controller);
    const { signal } = controller;

    const updateWhilePlaying = () => {
      if (!audio.paused) markActive(audio);
    };
    audio.addEventListener("play", () => markActive(audio), { signal });
    audio.addEventListener("playing", () => markActive(audio), { signal });
    audio.addEventListener("seeked", () => markActive(audio), { signal });
    audio.addEventListener("loadedmetadata", () => markActive(audio), { signal });
    audio.addEventListener("timeupdate", updateWhilePlaying, { signal });

    if (audioElements.size > MAX_TRACKED_AUDIO_ELEMENTS) {
      const others = [...audioElements].filter((candidate) => candidate !== audio);
      const detached = others
        .filter((candidate) => !candidate.isConnected && candidate.paused)
        .sort((left, right) => (lastActivity.get(left) ?? 0) - (lastActivity.get(right) ?? 0))[0];
      const paused = others
        .filter((candidate) => candidate.paused)
        .sort((left, right) => (lastActivity.get(left) ?? 0) - (lastActivity.get(right) ?? 0))[0];
      const removable = detached ?? paused;
      if (removable) evictAudio(removable);
    }
  };

  const originalCreateElement = document.createElement.bind(document);
  document.createElement = function (tagName: string, options?: ElementCreationOptions) {
    const element = originalCreateElement(tagName, options as any);
    if (tagName.toLowerCase() === "audio") trackAudio(element as HTMLAudioElement);
    return element;
  } as typeof document.createElement;

  if (typeof window.Audio === "function") {
    const OriginalAudio = window.Audio;
    window.Audio = new Proxy(OriginalAudio, {
      construct(target, args, newTarget) {
        const audio = Reflect.construct(target, args, newTarget) as HTMLAudioElement;
        trackAudio(audio);
        return audio;
      },
    });
  }

  window.__yamodGetActiveAudio = (): HTMLAudioElement | null => {
    const loaded = [...audioElements].filter(
      (audio) => !!(audio.currentSrc || audio.src) && Number.isFinite(audio.duration) && audio.duration > 0,
    );
    const playing = loaded.filter((audio) => !audio.paused);
    const candidates = playing.length > 0 ? playing : loaded;
    if (candidates.length === 0) return null;

    return candidates.reduce((latest, candidate) =>
      (lastActivity.get(candidate) ?? 0) > (lastActivity.get(latest) ?? 0) ? candidate : latest,
    );
  };
}
