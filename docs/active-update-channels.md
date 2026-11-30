# Active TiVo firmware update channels

Research verified November 29, 2026. These are distinct update systems. Do not mix firmware for different device identifiers, retailers, or OEM TVs.

## TiVo Stream 4K (SEI400TV)

**Recovered official firmware:** Android TV 10, build `6068`, dated November 28, 2022. Original Google OTA URL:

`https://android.googleapis.com/packages/ota-api/package/6f3e692791c980d904c0e16bb600065c6a231b13.zip`

- Exact compressed ZIP size: **923,406,636 bytes**
- SHA-256: `31f670651357a112772b2a370a73125cbee64e7464e3317011a4f3c77d25fb`
- OTA metadata: `ota-type=BLOCK`, `pre-device=SEI400TV`, `post-build-incremental=6068`, Android 10 security patch 2022-11-05
- The OTA ZIP was downloaded and its recovery script and filesystem partitions were extracted and inspected on the local workstation. No binaries or extraction work directories were committed.
- Historical TiVo announcements also confirm builds `4734` (June 2020), `4800` (July 2020, halted rollout) and `4896` (September 2020), but their original OTA package URLs have not been recovered. These version-only records are tracked in `data/stream4k.json` rather than misrepresented as downloadable firmware. Sources: https://www.reddit.com/r/Tivo/comments/gww4pq ; https://www.reddit.com/r/Tivo/comments/i0xuz4 ; https://www.reddit.com/r/Tivo/comments/imk9wg .

Version `1272` (Android 12, fingerprint `eSTREAM4K/SEI400TV/SEI400TV:12/SC/1272:user/release-keys`) was observed on physical devices in October/November 2026, but **its download URL remains unknown**.

### Update installation, established from the actual binary package

The OTA's `META-INF/com/google/android/updater-script` checks the current build timestamp, then uses a **three-stage recovery process**, not a generic APK installation:

1. Stage one installs `recovery-P.img` and reboots into recovery.
2. Stage two writes `bootloader.img`, `dt.img`, and the normal recovery image, then reboots into recovery again.
3. The final stage updates dynamic partition metadata, applies `product.new.dat.br`, `vendor.new.dat.br`, `system.new.dat.br` and `odm.new.dat.br` using `block_image_update`, and writes boot, DTBO, logo, recovery, and AVB metadata.

The system block transfer list has 205,126 4 KiB blocks. Its Brotli-compressed partition was reconstructed into a valid **840,196,096-byte ext4 filesystem**, and the vendor/product partitions were separately reconstructed. `system/ota_config` contains:

```ini
customerid=FEF2C4
rlsdate=20221128222030
version=v10.4.6068
productname=SEI400TV
customername=SF001
machinetype=SN8BAB
```

Decompilation of `Nes_CoreService_Newest.apk` from the **same OTA** shows:

- `ClearDataForGotaFun` checks available storage for a `SEI400TV` Google OTA, then opens the Android `android.settings.SYSTEM_UPDATE_SETTINGS` activity.
- `NotificationUtil` monitors notifications tagged `com.google.android.gms.update.control.NotificationControl`. This identifies the **Google OTA (GOTA)** integration on the retail Stream 4K.
- `UpdateWatcher` binds to Android `UpdateEngine`, but is connected to the `Sei800DTAidlService` class. The `http://aats.amlogic.com/amlota` constant in `UpdateEngineProperties` has no demonstrated callsite for the SEI400TV updater and is **not** evidence that this device gets its OTA there.
- `RemoteOTA_TiVo.apk` updates the **Bluetooth remote**, sourcing `TV12A*.bin` from package assets or `/odm/etc/`, and does **not** discover system firmware. `Nes_Skyway` handles boot animation customization.

The original Google OTA is delivered through Google's content-addressed `/packages/ota-api/package/<hash>.zip` endpoint. That endpoint does **not** expose an anonymous complete release index. The archive now traverses **all pages** in its verified eSTREAM4K-family OTA index and accepts related operator devices only when each original URL is on Google's already confirmed OTA host and its remotely inspected ZIP metadata independently matches the indexed device and actual build. The model names and update versions are never hardcoded. Before an image is preserved, its ZIP CRCs, `pre-device`, build number, file size, and original source hash (when known) must match. The third-party index only provides URL evidence; it is not treated as an official firmware distribution service or complete history.

Sources: https://otachecker.com/ota/7 ; https://github.com/udhaykumarbala/cleanyourtv-app/issues/832

## Breezeline eSTREAM4K operator OTA (SEI500ABB)

The automated brand-wide index scan recovered an additional genuine Android TV firmware update, **Breezeline eSTREAM SEI500ABB build 6760**, with a separate device identity from TiVo's retail SEI400TV. Its original update ZIP is directly downloadable from Google's OTA distribution network:

`https://android.googleapis.com/packages/ota-api/package/606b2e9f697ef53b4cf3d62764198ac03b4a0045.zip`

- **830,227,894 bytes**, independently confirmed by Google's HTTP HEAD, with byte-range requests returning HTTP 206.
- A remote ZIP-central-directory inspection retrieved the original `META-INF/com/android/metadata` entry without downloading the entire ZIP.
- That entry establishes `pre-device=SEI500ABB`, `post-build-incremental=6760`, `post-sdk-level=29` (Android 10), and `post-security-patch-level=2023-07-05`. The `post-build` fingerprint is `eSTREAM4K/SEI500ABB/SEI500ABB:10/QTT8.201201.004/6760:user/release-keys`.
- The OTA contains 25 ZIP entries, including `bootloader.img`, `boot.img`, `recovery.img`, `dt.img`, `dtbo.img`, `vbmeta.img`, and `system`, `product`, `vendor`, and `odm` block-update payloads.
- Source index: https://otachecker.com/ota/1524 . The index's device fingerprint happens to mention incremental build `5330`; the actual original Google ZIP confirms **6760**. The archive uses the **ZIP metadata**, not the index fingerprint, for the saved software build.
- The source is cataloged as `estream4k-1524` in `data/stream4k.json`. Its complete-file SHA-256 must be computed during the scheduled full preservation download; the local research validated metadata by verified byte-range reads, not by claiming to hold the entire ZIP.

The daily `scripts/discover_active.py` process enumerates every page of the eSTREAM4K OTA index, derives the brand and model from real source records, checks Google's host and content length, then remotely opens each candidate ZIP with HTTP ranges to verify `pre-device` and `post-build-incremental`. New models and updates are automatically queued for the same full-download, ZIP validation, embedded firmware extraction, and GitHub Releases preservation path as the retail Stream 4K. Extraction incompatibilities are recorded as failures without mislabeling a different operator's OS as retail TiVo firmware.

## TiVo OS devices

**Manhattan Aero** is still receiving over-the-air TiVo OS updates; the manufacturer's latest documented release is `v21.1368.78-evolution.26` (November 19, 2026). Earlier recorded builds include `v19.1021.153`, `v19.1021.201`, `v20.1182.97-evolution.23` and `v20.1182.97-evolution.30`.

Older Manhattan Aero firmware versions `v18.905.107-ng` (March 2026), `v18.905.125-ng` (May 2026) and the early v19 rollout `v19.1021.142` (May 2026) are supported by contemporary device-owner reports, but are **not** in the manufacturer-published release-history list. They are tracked separately in `data/tivo-os.json` as reported evidence, not as verified OTA files. Sources: https://www.avforums.com/threads/manhattan-aero-4k-freely-streamer.2547008/page-16 ; https://www.avforums.com/threads/manhattan-aero-4k-freely-streamer.2547008/page-25 ; https://forums.digitalspy.com/discussion/comment/108017200 .

The official Manhattan support page specifies **internet-only updates** and does not supply a public firmware image. A daily evidence scraper records these versions. **No TiVo OS executable image has been obtained from this OEM**; therefore the TV's update client has not been binary-reverse-engineered. There is no verified direct OTA URL to archive.

Other TiVo OS smart TVs (including certain Sharp and Panasonic models) have vendor-specific updates. We found no verified downloadable TiVo OS image from the public manufacturer support pages. Firmware from an unrelated Vestel, Panasonic Fire TV, or Android TV model must not be mistaken for TiVo OS.

Official source: https://manhattan-tv.com/support/aero/software-updates

## DVRs, Mini, and operators

DVR firmware uses a different TiVo HServer/static-CDN architecture. See [update-channels.md](update-channels.md). The archive's existing discovery probes verified TiVo manifest naming patterns and retains the original payload hashes. For old DVR generations, HServer service-directed updates are not anonymously enumerable from a device binary alone.

## Stream 4K Bluetooth remote firmware, extracted from official build 6068

Inspected the actual `RemoteOTA_TiVo_Newest.apk` and `UAS_SDK_Newest.apk` inside the verified Google-hosted Android 10 OTA (original ZIP SHA-256 `31f670651357a112772b2a370a73125cbee64e7464e4e3317011a4f3c77d25fb`). Reconstructed the original Android `system` partition from the Brotli transfer list and extracted the APKs, then verified SHA-256 for every firmware blob. These are **remote control** images, not the streaming box's system image.

- **TV11A / 7025:** five versions, `7025.07.00`, `.08.00`, `.09.00`, `.10.00`, `.11.00`.
- **TV12A / 7065:** `7065.02.00` and `7065.03.00`.
- **TV16A / 7079:** `7079.01.00`, `.02.00`, `.03.00`.
- **UEI SDK:** `UE7018_NMEG_02.02.bin.enc`, `UE7025_NMEG_11.00.bin.enc`, `UE7065_NMEG_03.00.bin.enc`, and `UE7079_NMEH_04.00.bin.enc`.

That is **14 distinct packaged files containing 12 unique byte sequences**. The generic binary-signature scan found `UE7079_NMEH_04.00.bin.enc`, which the earlier filename-matching extractor missed. The `UE7025` and `UE7065` blobs are byte-identical to their corresponding `TV11A` and `TV12A` files, respectively; the `.bin.enc` extension alone is **not** proof of encryption. The separate `UE7018` image is distinct.

Decompiled `RemoteUpdateUtils.getMaxSoftwareVersion(String[],String)` selects firmware families based on the *actual remote's reported version prefix*: `7025` selects `TV11A`, `7065` selects `TV12A`, and `7079` selects `TV16A`. It examines assets in its own package, then `/odm/etc/`. The source implementation `FirmwareUpdateService.updateRemoteFirmware()` opens the selected blob and calls `MainApplication.getSetup().updateFirmware(MainApplication.getSession(), Utils.getAuthKey(), remoteId, length, bytes, callback)` over the UEI QuickSet API. This confirms the firmware delivery flow without needing or using a real remote to flash it. The original 6068 `odm` partition was inspected for additional matching firmware paths, and none were recovered.

The separate firmware catalog `data/stream4k-remote-firmware.json` records **every recovered filename, SHA-256, size, source OTA and original APK-internal path**. `scripts/extract_remote.py` discovers all recoverable `.new.dat.br` partitions from each OTA, reconstructs their filesystems, examines every embedded APK, and identifies UEI images by the observed `ff 00 ff ff` binary header rather than app names, remote models, or version strings. It also examines directly embedded firmware files. A source is rescanned whenever the extractor code changes; `scripts/archive.py` publishes extracted binaries under the distinct `tivo-stream4k-remote-firmware` Release. No local firmware upload is used. Source-only discovery cannot recover unseen remote versions that are not embedded in an available OTA.

Only the **distribution-channel entry points** need bootstrap evidence: a content-addressed Google OTA URL does not reveal neighboring versions. Existing verified device IDs and download hosts are learned from the catalog. The OTA index supplies candidate URLs, never trusted bytes or final build numbers; the original package's metadata and hash are recorded during archiving. Unsupported package formats are recorded as extraction gaps instead of falsely reported as inspected.
