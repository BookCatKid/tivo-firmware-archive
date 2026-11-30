# TiVo Firmware Archive

Automatically discovers and preserves TiVo firmware on [GitHub Releases](../../releases), downloading directly from official TiVo sources and independently labeled historical backups. No manual uploads.

## Sources

- [Official TiVo DVR firmware](data/catalog.json): verified public manifests and firmware payloads, continually discovered.
- [Historical restore images](data/restores.json): public community backups, separate from official OTA packages.
- [Extracted TiVo MFS modules](data/mfs-modules.json): historical software objects recovered from device dumps.
- [TiVo Stream 4K](data/stream4k.json): verified Google-hosted OTA packages for the exact SEI400TV device, with ZIP/device/build validation.
- [Bluetooth remote firmware](data/stream4k-remote-firmware.json): images extracted from original Stream 4K OTA partitions, including TV11A, TV12A, TV16A and UEI SDK variants.
- [DVR remote firmware](data/dvr-remote-firmware.json): original UEI remote images extracted from verified DVR rootfs packages.
- [DVR adapter firmware](data/dvr-adapter-firmware.json): independently verified Broadcom Intel HEX images extracted from original TiVo CDN root filesystems.
- [TiVo OS](data/tivo-os.json): officially documented Manhattan Aero release versions; firmware downloads are not yet publicly accessible.
- [Update-channel research](docs/update-channels.md): verified service behavior and distribution URLs; [CDN reverse engineering](docs/CDN.md) documents recovered signed D22 packages and automatic official downloads; [adapter firmware analysis](docs/adapter-firmware.md) covers recovered radio images and the updater; [active-device analysis](docs/active-update-channels.md) covers Android OTA partitions.
- [Gap inventory](docs/GAPS.md): every observed unpreserved asset, unavailable update channel, and firmware version without a verified download; [exact missing assets](data/archive-gaps.json) are refreshed during runs.

## Automation

**One daily GitHub Actions job** runs at 05:17 UTC. It repeatedly discovers more releases, commits the evidence, and archives missing files. It winds down after five hours to finish ahead of GitHub's six-hour job limit. There are no per-run download, discovery, or release-count caps.

Discovery reads recorded official software-information pages and learns firmware version and hardware-target patterns from previously verified CDN manifests. It probes missing and future revisions, explores neighboring version families and hardware targets derived from verified CDN evidence, and scans public historical TiVo sources. Known distributor addresses and device identifiers are read or derived from source evidence in `data/`, not repeated as fixed values in the scanner. Confirmed manifests, attempted-but-missing directories, and unavailable downloads are recorded in the repository.

Verified Stream 4K ZIPs and DVR gzip-compressed SquashFS roots are also inspected for embedded remote firmware. The extractor discovers filesystem partitions and embedded APKs at runtime, identifies the verified UEI firmware binary format rather than specific model names or versions, and records original file paths and SHA-256 hashes automatically. New images are preserved in separately labeled GitHub Releases. Existing sources are rescanned if the extractor changes. For each official TiVo bundle, both signed and unsigned filenames are checked independently on the CDN; every available variant is cataloged and archived under its actual name. Original downloaded bundles are verified against their embedded software version. The runner already includes `7z`, `brotli` and the standard Python tools. Unsupported package formats are recorded as gaps.

Firmware downloads run sequentially on GitHub's machines; existing Release assets are skipped. If GitHub exhausts its API quota, the runner waits for reset and resumes during the same five-hour window. Oversized source files are split into numbered Release assets with a whole-file SHA-256 receipt.

Historical Series 1–4 HServer/MFS updates are not all publicly enumerable, so community backups are never mislabeled as official OTAs. This is an independent project, not affiliated with TiVo. The MIT license applies to the original tools, not TiVo or third-party firmware.

No test suite or third-party Python dependencies.
