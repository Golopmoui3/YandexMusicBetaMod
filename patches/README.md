# Overlay patches

Starting with base **2026.12.3** (#178rur), Yandex Music obfuscates and rebases
the account/block/telemetry/quality classes on a per-release basis. Fixed-path
smali overlays for 2026.09.4 (`AccountAboutDto`, `DonationsListDto`,
`FeaturedEntitiesDto`, `huj`, `x7o`, `z7o`) no longer match the decoded tree and
were removed.

All mod patches are now applied in place by `scripts/prepare-apk.py` using
signature discovery across every `smali*` directory:

- Plus unlock: Gson `hasPlus` / `hasMusicSubscription` DTO getters return `true`.
- Donations / promotions: `skeleton-blocks` DTO `List` getters return an empty `ArrayList`.
- Telemetry: `NetworkEndpoints` URLs are rewritten to `https://127.0.0.1:9/...`.
- Forced LOSSLESS: enum-to-quality mapper methods return the `LOSSLESS` tier.

`--patches-dir` is still accepted (and validated by `--verify-patches-only`);
this directory stays available for ad-hoc overlay smali copies if ever needed.
