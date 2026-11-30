# TiVo DVR radio/adapter firmware

Analysis verified November 29, 2026. This work uses firmware retrieved from **TiVo's official CDN**. The original files are not from a third-party firmware collection.

## Recovered files

The source is the gzip-compressed SquashFS root image referenced by an official `manifest.txt.gz`. Two complete original downloads were verified against their manifest-declared **decompressed SHA-256** values:

| Official software directory | Original rootfs SHA-256 (decompressed) |
| --- | --- |
| `20.7.4d.RC15-848-6` | `06a55b8e52b6db499fd10934cdd93b72766de38079a8976be6e2d1feaa7ef382` |
| `21.11.1.v29-848-6` | `a31f40b3525276fc9682a0dbd978ee9b3e9b67976b2859d0b10dfbf77481f262` |

The filesystems contain six **distinct, valid Intel HEX** firmware images. Their actual contents were extracted and hashed independently:

| Embedded original filename | Hardware subdirectory | Bytes | SHA-256 prefix |
| --- | --- | ---: | --- |
| `170811.hex` | `brcm20735/mso` | 215,294 | `0eac2c915ca7fac1` |
| `170811.hex` | `brcm20735/ret` | 215,294 | `91d4d5c8f075847f` |
| `170930.hex` | `brcm20735/mso` | 215,635 | `571d2ea202055e1b` |
| `170930.hex` | `brcm20735/ret` | 215,635 | `e29bf0e913102400` |
| `190607.hex` | `brcm20735/s6bl` | 218,364 | `168d028ae82c1b6e` |
| `BCM20704A2_001.002.011.0167.0177.hex` | `brcm20704` | 44,980 | `f4dba7480b0ff2a9` |

The complete 64-digit SHA-256 for every image, original subdirectory, content length and parent official package are recorded in [`data/dvr-adapter-firmware.json`](../data/dvr-adapter-firmware.json). The `mso` and `ret` files of the same named version have **different binary hashes**. Identical filenames cannot safely be treated as identical firmware.

## Firmware format validation

These files are **Intel HEX ASCII records**, not generic tar or gzip files. Each starts with a colon record, and every record contains a byte count, address, type, data and an 8-bit checksum. The extractor parses the entire file and checks the record length, checksum and final EOF record rather than trusting the `.hex` extension.

In the three newer `brcm20735` images inspected in detail, the record types are data (`00`), extended linear address (`04`) and EOF (`01`). The `mso/ret` variants each encode **105,038 data bytes** over addresses `0x4000–0x1da4e`; `s6bl/190607` encodes **106,370 data bytes** over `0x4000–0x1df82`. Every Intel HEX checksum in these files passed.

The filesystem also contains a distinct `UE7508_NMEG.bin.enc` remote-control image. It has a **different binary format**, and the archive correctly keeps it in [the remote-firmware catalog](../data/dvr-remote-firmware.json).

## Update mechanism

The same genuine root filesystems contain `platform/tvbin/rf4ceupdate`, a **9,812-byte little-endian MIPS32 Linux ELF executable**. Disassembly and imported-call inspection show a serial-device update path using `open`, `read`, `writev`, `select`, `tcflush` and `tcsetattr`, with the documented default UART device `/dev/ttyACM0`. Its usage text refers to `image.bin`.

This confirms an on-device UART update utility exists, but **does not prove this specific utility directly consumes the Broadcom Intel HEX files**. The exact driver-to-chipset mapping and flashing commands have not been established. No hardware was flashed or modified.

## Independent inventory and automatic preservation

An additional *read-only* SHA-256 sweep of **31 previously extracted TiVo DVR root filesystems** found exactly the same **six distinct Intel HEX images**, across multiple software versions/hardware families. The five `brcm20735` blobs and one `brcm20704` blob may appear repeatedly, but duplicates are not counted as new versions. The sweep does not establish that no other versions exist outside those 31 archives.

The daily archive now follows the original CDN manifest URL, retrieves each verified compressed rootfs, expands its SquashFS filesystem, discovers firmware directories dynamically, and identifies Intel HEX files by their contents. It records hashes, actual paths and parent versions and publishes the original bytes under a separate `tivo-dvr-adapter-firmware` GitHub Release. New official rootfs versions are scanned automatically. The extractor is versioned by its own source hash, so improved detection rescans previously verified parent images.

The one remaining limitation for this specific gap is not a filename or extraction shortcut: adapter firmware not included in any reachable official TiVo software package cannot be inferred or manufactured. Other chipset formats will require direct binary evidence before being considered verified firmware.
