# Historical restore firmware discovery

The daily archive scanner discovers historical community backup images from directory listings at the existing [TiVo restore mirror](https://repo.mariocube.com/TiVo%20Restore%20Images/), and records their original source URLs, file sizes and format evidence. These files are **community archives**, not verified TiVo-issued OTA downloads.

## Backup formats with unusual filenames

The legacy scanner examines the first 16 bytes of files with extensions not already recognized as restore-image formats. A file beginning with `KABT` or `MFSLIVEV` is cataloged as an MFS backup regardless of its name. Only matching files are added; unrelated documents are ignored.

This recovered an omitted **276,928,753-byte** UK Series 1 backup, `pvr10uk.255.oztivo_emulator.release1.3beta`, from the mirror's modified AltEPG/OzTiVo collection. Its source returns HTTP 200 and supports byte ranges. It is recorded in `data/restores.json` as `restore-f8024017fe38` with format `mfs`. The image is community-modified; its original TiVo software version and byte-level equivalence to any official release are **not established**. The discovery rule is content-based and applies equally to future unknown suffixes.

## Recovery packages inside ZIP archives

Every ZIP already listed in `data/restores.json` is inspected through verified HTTP byte ranges by `scripts/inspect_restore.py`. The scanner records original ZIP directory metadata for embedded firmware-related members, including uncompressed and compressed sizes and CRC32, without downloading the complete ZIP locally. It also parses flash commands from shell or batch scripts and distinguishes Android flash-recovery packages from ordinary backup ZIPs. The scanner excludes unrelated graphics and document contents from firmware-component evidence.

The original inspection covered **42 historical restore ZIPs with zero directory-inspection failures** and located **46 embedded firmware-image members**. One `archive.zip` contains **17,512 PNG resources** and no identified firmware payloads.

The mirror's **839,992,485-byte `TiVo Stream 4K.zip`** is an independently downloadable *community flash-recovery package*, not a Google OTA ZIP. It contains the following five Android partitions:

| Partition | Uncompressed bytes |
| --- | ---: |
| `boot.img` | 16,777,216 |
| `recovery.img` | 25,165,824 |
| `system.img` | 1,551,892,480 |
| `vendor.img` | 268,435,456 |
| `product.img` | 134,217,728 |

The included `RESTORE.bat` uses the corresponding `update partition` commands with Amlogic tools. Its banner says `STREAM SOFTWARE RESTORE V9.0-3.4.2`; that is **not an independently verified Android build version**. Read-only inspection verified the ZIP directory and Android boot-image magic without executing any flashing software.

## Automatic preservation and verification

Every detected archive remains in the existing community-restore GitHub Releases workflow. When a parent restore ZIP contains Android flash partitions, the shared archiver automatically streams each image from the downloaded ZIP, checks the recorded size and ZIP member CRC, calculates its SHA-256, and writes the resulting hashes into `data/restore-contents.json`. Hashes are saved after each partition so an interrupted inspection does not restart completed work. The existing corruption and incomplete-download preservation policy still applies.

These are **observed community-mirror and ZIP-member hashes**, not manufacturer signatures. Finding a ZIP directory or scheduling a download does not prove that GitHub-hosted preservation or the full partition SHA-256 pass has completed. The scanner makes no assumptions about the recovery package's applicability to a particular hardware or firmware version.

## Historical software identifiers inside extracted filesystems

When a public MFS dump also contains filesystem directories, the daily scanner discovers their `etc/build-version` files from the mirror listings. Each record in `data/historical-update-evidence.json` identifies the filesystem component, its reported software version and build metadata, its original URL, and its SHA-256. The exact version strings are checked as candidates against the official TiVo CDN.

These records describe **third-party extracted root filesystems**. They do not establish which bank was active on a device, whether a backup is genuine, or whether a TiVo OTA exists. Separately, `data/mfs-update-evidence.json` records whether each published `SwSystem/ACTIVE` object matches the corresponding versioned `SwSystem` object by SHA-256. That is an alias comparison within the dump, not proof of live-device state.
