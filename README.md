# TiVo Firmware Archive

An independent, automated catalog of TiVo firmware. GitHub Actions downloads files **directly from their public source URLs**, verifies available checksums, and preserves them in [GitHub Releases](../../releases). No manual firmware uploads or local storage are needed.

## Coverage

The initial catalog contains **475 verified firmware manifests**, **1,274 listed files**, and **60 base software versions**, recovered in November 2026. It covers Roamio, Mini, BOLT, EDGE, and operator platforms across both known TiVo static-CDN naming schemes.

These are confirmed *manifests*, not a claim that every referenced firmware image remains downloadable. A failed download is reported as missing; no other version is substituted.

## Automation

[The archive workflow](.github/workflows/archive.yml) runs daily and can be started manually. It:

1. Checks observed firmware naming schemes for additional releases, saving newly verified manifests to `data/catalog.json`.
2. Downloads every missing listed package, kernel, root filesystem, utility archive, and original manifest from TiVo's CDN **on GitHub-hosted runners**.
3. Checks the download size and, where the manifest defines a usable SHA-256, the decompressed payload hash. Each preserved file is uploaded to the GitHub Release for its exact base version.
4. Skips assets already preserved on future runs.

The release asset name begins with the full firmware target, so different hardware packages cannot overwrite one another.

## Scope and limits

TiVo's public CDN does not provide a complete release index. The scanner checks known version families, their observed hardware targets, and the next revision of each family. It cannot automatically infer an entirely new naming scheme or an authenticated update channel. Historical Series 1–4 disk restores, TiVo OS televisions, and some operator platforms need separate acquisition paths.

The metadata and original tooling are licensed under MIT; **TiVo firmware and third-party images are not**. All trademarks and proprietary firmware remain with their respective owners. This is not affiliated with TiVo and does not provide device flashing or activation.
