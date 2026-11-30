# TiVo firmware update channels

Research from the firmware archive, November 29, 2026. This describes evidence in available binaries, not a claim to possess every firmware ever released.

## Binary coverage

Scanned all 112 `tivo-re/bins/*.bin` copies on Oracle, deduplicating by content into **57 distinct files**. Of these, **49 are ELF executables**: 5 PowerPC, 41 MIPS, 2 ARM32, and 1 ARM64. The other eight are fragments or non-ELF objects. Searched for update clients, service endpoints, URL construction, `SwModule`, `SwSystem`, and signed-file handling. Also inspected 104 scripts and utilities extracted from the OTA installer archives.

## Update flow by generation

| Era | Verified client-side evidence | What it tells us |
| --- | --- | --- |
| Series 1 / early DirecTV | `POST /tivo-service/HServer.cgi HTTP/1.0`, `HServerRqst`, `/SwSystem/ACTIVE` | Server-directed MFS software, not a publicly enumerated OTA directory |
| Series 2 and Series 3 | `HServerRqst`, `HttpGetRqst`, `SwModule`, `SwSystem` | HServer response can supply download URLs, checksums, and activation instructions |
| Premiere / Roamio / Mini / BOLT / EDGE | `SW_IMAGE_LIST`, `/var/tmp/sw_image_list`, `--url %s://%s/Get?bodyId=tsn:%s&service=hserver` alongside legacy machinery | A service-selected update list depends on device context; distinct from a public static firmware directory |

`sls.tivoservice.com` appears in later binaries, but **neither** `hserver-tp2.tivoservice.com` **nor** `/TIVO_US/static/SwSystem/` was embedded in the 57 distinct files. The public CDN hostname and path came from successful original OTA manifest retrieval, not a hardcoded client constant. The 104 installer-related scripts, including `SwInstall.tcl` and `updateroot*`, stage and install software locally; they do not enumerate a remote firmware catalog.

These are **different surfaces**: the legacy `HServer.cgi` request, the device-specific `/Get?bodyId=tsn:...&service=hserver` route, and the public static package server. No evidence shows that a single anonymous CDN lists all historical TiVo firmware.

## Archived service-response evidence

The October 2026 Premiere interception workspace contains a saved HServer HTTP response (`~/Downloads/tivo-oct20-restoration-20261021/before-rollback/hserver_resp.bin`). This file was preserved in a proxy/replay experiment, so it is not proof of an independently repeatable public API.

It contains a populated `SW_LIST` with `/TIVO_US/dynamic/PG/` download URLs for guide-data packages, while **`SW_IMAGE_LIST=` is empty**. Thus the service can supply concrete download URLs dynamically, but this response does not identify a firmware update to preserve. Do not publish the response or its device-specific headers/identifiers.

## Public CDN verification

Host: `http://hserver-tp2.tivoservice.com:8080/TIVO_US/static/`.

| Exact path | HTTP HEAD |
| --- | --- |
| `SwSystem/21.11.1.v29-848-6/manifest.txt.gz` | 200 |
| `SwSystem/20.7.4d.RC15-840-6/manifest.txt.gz` | 200 |
| `SwSystem/20.6.1a.RC10-01-2-746/manifest.txt.gz` | 404 |
| `SwSystem/20.6.1a.RC10-746-2/manifest.txt.gz` | 404 |
| `SwSystem/11.0n.K1-01-2-652/manifest.txt.gz` | 404 |
| `SwSystem/9.3.2c.2016.09.10-1318-01-2-110/manifest.txt.gz` | 404 |
| `SwSystem/3.0-01-1-000/manifest.txt.gz` | 404 |

The 404s establish that the sampled older package names are not available under this modern directory grammar, **not** that all other historical servers and paths have been exhausted. GET requests for the bare `TIVO_US/`, `TIVO_US/static/`, and `TIVO_US/static/SwSystem/` directory URLs also return 404; the known CDN does not expose a browseable directory index. Verified original static-CDN manifest URLs in the current catalog use this same host; other TiVo service endpoints are distinct channels and have not been proven to offer an anonymous firmware directory.''

## New release family recovered November 29, 2026

Public device-version evidence led to the previously missing **21.10.1** software family (not Android TV). A Breezeline TiVo SmartBox installation guide displays `21.10.1.v12-USJ-11-D16`; other TiVo owners documented `21.10.1.v8-USC-11-849` and `21.10.1.v11-USC-11-849`:

- https://www.breezeline.com/assets/documents/TiVo_Self_Install_Swap_SmartBox.pdf
- https://www.reddit.com/r/Tivo/comments/iqt44p
- https://www.reddit.com/r/Tivo/comments/j7onr8

Using those observed versions and the **existing** TiVo static-CDN directory grammars, direct HEAD/GET validation recovered **78 additional gzip manifests** from builds `21.10.1.v8`, `v10`, `v11`, `v12`, `v13`, `v17`, and `v19`. Every manifest was decompressed, its internal `version` checked against its exact requested directory, and its artifact list parsed. They describe **198 firmware payloads** (kernels, root filesystems, installer utils, and operator bundles).

At the time of that recovery the catalog had **553 verified manifests** across **67 base releases**, with **1,430 listed firmware payloads**. Subsequent independent cross-hardware and neighboring-family discovery expanded this to 623 verified manifests, 85 base releases, and 1,603 payload listings (November 29, 2026 snapshot). A manifest being accessible does not guarantee that every referenced package remains downloadable; actual preservation is tracked by GitHub Release assets. Public device reports for `20.7.5.RC42` and Virgin Media `20.12.1.RC12` were also checked against appropriate known directory suffixes but returned HTTP 404, so they have **not** been added as confirmed CDN content.

## Archive policy

Automatically discover and preserve all verified publicly accessible packages from the modern TiVo static CDN. Keep actual Series 1–4 MFS software objects and separately identified historical device backups in the catalog rather than misrepresenting them as official OTA downloads. Never fabricate a TiVo service number or assume access to an authenticated HServer catalog.

The remaining path to older **official** downloads is a genuine update-service response with `SW_IMAGE_LIST` / signed-file directives or another documented public index. Reading firmware binaries reveals request structure, but does not itself reveal what a remote server historically served.

Android-based TiVo Stream 4K and TiVo OS TVs are separate update platforms; there is no evidence that their OS images are served from the DVR CDN. The archive no longer scans generic Android TV update databases.

## DVR remote and radio firmware inside actual root filesystem images

The original CDN `21.11.1.v29-848-6/GZroot-Gen10-848.ml.gz` was downloaded and verified, then decompressed into a valid SquashFS v4 filesystem. At `platform/tvlib/firmware/rcu/s6z/UE7508_NMEG.bin.enc` is an actual **240,561-byte** UEI remote firmware image (SHA-256 `41649961ded50d2ff3e710e1850c760c362ee343316af2770bdfb9fc1719aa42`). It is separate from Stream 4K's `TV11A/TV12A/TV16A` payloads. The archive's `scripts/extract_remote.py` scans firmware directories for the verified UEI binary header rather than relying on that exact path, and catalogs matched files under `tivo-dvr-remote-firmware`.

A byte-for-byte SHA-256 sweep of **31 previously extracted official DVR rootfs archives on Oracle** identified exactly **one unique UEI remote firmware image**: the same `UE7508_NMEG.bin.enc` appeared in **18** rootfs archives, including several `21.11.1.v22/v29` targets. It did not appear in the sampled older `20.7.4d.RC15` roots. This is a verified finding about **those 31 source archives**, not a claim that TiVo released only one such firmware historically.

The verified Broadcom radio firmware includes five distinct `brcm20735` Intel HEX images and a sixth `brcm20704` image. All six were recovered from TiVo CDN rootfs packages and validated record-by-record, including Intel HEX checksums. They are separate from UEI remote firmware. The associated `platform/tvbin/rf4ceupdate` was inspected as an actual **9,812-byte 32-bit little-endian MIPS ELF executable**. Its imported system calls include `open`, `read`, `writev`, `select`, `tcflush`, and `tcsetattr`; its default UART device is `/dev/ttyACM0`. This provides a real serial flash/update path beyond superficial string scanning, but does **not** establish a public internet endpoint for obtaining additional images. Their exact bytes are already retained inside the full DVR rootfs archives.

See [GAPS.md](GAPS.md), [adapter-firmware.md](adapter-firmware.md), and [CDN.md](CDN.md) for the distinction between UEI remote images, the six original Broadcom adapter images, newly recovered TiVo signed bundles, and remaining genuine gaps. Catalog files record exact hashes and original paths so identical bytes from different models are not mistaken for additional versions.

## Expanded evidence-driven version search

Cross-checking hardware targets across all verified releases within a major software generation uncovered 15 genuine `21.9.7` manifests missed by family-local target lists. Probing adjacent numeric software families against confirmed revision and hardware patterns recovered a further 46 genuine manifests from `21.9.6` and `20.7.1.RC`. Every recovered manifest was gzip-decompressed, its embedded `version` checked against the requested URL and its compressed SHA-256 recorded. The daily discovery pipeline now performs both searches without embedding individual version or device IDs. A subsequent generalization to neighboring **minor versions** recovered another **61 first-party manifests** from the previously missing `21.9.1` (TiVo Experience 4.6) and `21.9.2` (TiVo Experience 4.7) software families, including 21 signed bundle URLs. The automated scanner expands repeatedly as each newly verified family reveals additional adjacent versions and targets, with every success validated against the original TiVo CDN. See [CDN.md](CDN.md).


## Original TiVo numeric-revision recovery

A generic full-revision scan of known first-party release families recovered 24 further manifests from 21.9.1.v9 and 21.9.2.v5. Their eight new original signed firmware bundles use two PX2a/D22 and six PACK/D69, A95 and D16 containers, confirmed by HTTP byte-range inspections on TiVo's CDN. All 24 actual updater utility packages passed original TiVo-manifest checksum verification and CPIO inspection. The 2,594 additional nonexistent candidates returned 404 and are retained only as negative evidence. The daily scanner now seeds release-family expansion from **positive original firmware evidence**, not a collection of previously checked 404 guesses. See the original file catalog and CDN research for every exact source URL.
