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
- [Update-system reverse engineering](docs/update-system-reverse-engineering.md): actual firmware-install code across Series 1–4, modern DVRs and Stream 4K, plus verified PACK/PX2a/SOBJ formats and checksum rules; [automatic utility evidence](data/updater-evidence.json) is collected from every original TiVo software release.
- [Update-channel research](docs/update-channels.md): verified service behavior and distribution URLs; [CDN reverse engineering](docs/CDN.md) documents original signed-package recovery; [adapter firmware analysis](docs/adapter-firmware.md) covers radio firmware; [active-device analysis](docs/active-update-channels.md) covers Android OTA partitions.
- [Historical update recovery](docs/update-system-reverse-engineering.md): parses original MFS software objects, cross-links referenced modules, and indexes original legacy updater scripts in [MFS object evidence](data/mfs-update-evidence.json) and [installer evidence](data/mfs-installer-evidence.json).
- [Integrity preservation](data/integrity-issues.json): records suspect or interrupted original downloads alongside their separately preserved bytes and SHA-256, without overwriting good firmware.
- [Gap inventory](docs/GAPS.md): every observed unpreserved asset, unavailable update channel, and firmware version without a verified download; [exact missing assets](data/archive-gaps.json) are refreshed during runs.

## Automation

**One daily GitHub Actions job** runs at 05:17 UTC. It repeatedly discovers more releases, commits the evidence, and archives missing files. It winds down after five hours to finish ahead of GitHub's six-hour job limit. There are no per-run download, discovery, or release-count caps.

Discovery reads recorded official software-information pages and learns firmware version and hardware-target patterns from previously verified CDN manifests. It probes missing and future revisions, explores neighboring version families and hardware targets derived from verified CDN evidence, and scans public historical TiVo sources. Known distributor addresses and device identifiers are read or derived from source evidence in `data/`, not repeated as fixed values in the scanner. Confirmed manifests, attempted-but-missing directories, and unavailable downloads are recorded in the repository. Historical Series 1–3, DirecTV, international operator and early Premiere version/target candidates are derived from archived restore image names and actual MFS `SwSystem` software identities, checked against the official TiVo CDN, and never classified as original downloadable firmware without a matching manifest.

Verified Stream 4K ZIPs and DVR gzip-compressed SquashFS roots are also inspected for embedded remote firmware. The extractor discovers filesystem partitions and embedded APKs at runtime, identifies the verified UEI firmware binary format rather than specific model names or versions, and records original file paths and SHA-256 hashes automatically. New images are preserved in separately labeled GitHub Releases. Existing sources are rescanned if the extractor changes. For each official TiVo bundle, both signed and unsigned filenames are checked independently on the CDN; every available variant is cataloged and archived under its actual name. Original downloaded bundles are verified using their actual PACK, PX2a or SOBJ format and original manifest checksum, with scope-specific SHA-1 or SHA-256 verification. The daily job also unpacks authentic gzip-compressed CPIO utility installers for every DVR version, catalogs updater scripts and uses verified version hints as candidates for further original-CDN discovery. Android OTA APKs are scanned for OS versus Bluetooth-remote updater capabilities without fixed app names. The runner already includes `7z`, `brotli` and the standard Python tools. Unsupported package formats are recorded as gaps.

Firmware downloads run sequentially on GitHub's machines; existing Release assets are skipped. Files that download but fail checksum, format or device validation are **still preserved**, with `.corrupt.<sha256>` asset names, original download URLs and error descriptions in sidecar JSON and `data/integrity-issues.json`. Interrupted transfers are saved as `.incomplete.<sha256>`. Existing unverified large-file parts are kept; a fresh differing or unverified capture gets a distinct hash-qualified name rather than silently overwriting the original. A later valid download is stored under the normal asset name without deleting prior suspect copies. If GitHub exhausts its API quota, the runner waits for reset and resumes during the same five-hour window. Oversized source files are split into numbered Release assets with a whole-file SHA-256 receipt.

Each historical MFS source is fingerprinted on its first successful, complete mirror download; future byte changes are reported as suspect while retaining the original capture. These SHA-256 hashes represent the mirror's first observed bytes, not a TiVo-signed checksum.

Historical Series 1–4 HServer/MFS updates are not all publicly enumerable, so community backups are never mislabeled as official OTAs. This is an independent project, not affiliated with TiVo. The MIT license applies to the original tools, not TiVo or third-party firmware.

No test suite or third-party Python dependencies.
