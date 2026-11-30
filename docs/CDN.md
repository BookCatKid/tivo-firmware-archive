# Original TiVo DVR firmware CDN

Verified on November 29, 2026. All downloads in this investigation came directly from TiVo's official `hserver-tp2.tivoservice.com:8080` server. No community firmware image was used to establish the findings below.

## Distribution format

Public manifests are available at:

```
http://hserver-tp2.tivoservice.com:8080/TIVO_US/static/SwSystem/<software-target-version>/manifest.txt.gz
```

The gzip-compressed manifest declares a software version, MFS major/minor values, hardware target identifiers and original artifact filenames. Examples include `21.11.1.v29-848-6` and `21.11.1.v22-USD-11`. It supplies `type`, `size`, sometimes `xsize`, and `sha` for each file. The download directory is the same manifest directory.

For a real `GZroot-Gen10-848.ml.gz` example, `xsize=226615109` is the CDN response length, `size=546463744` is the decompressed SquashFS size, and the manifest's bare 64-character hexadecimal `sha` matches the **decompressed** root filesystem's SHA-256. It is not the compressed file's SHA-256. The exact confirmed decompressed digest is:

`a31f40b3525276fc9682a0dbd978ee9b3e9b67976b2859d0b10dfbf77481f262`

Some manifests instead carry `0x...` digests; these are retained verbatim as manifest evidence and are not misrepresented as a SHA-256 over the public compressed artifact.

All **624 original compressed manifests** in the current catalog have independently verified wire-byte SHA-256 values, including the newly recovered `20.6.1a.RC11` branch. The daily scanner automatically fills missing historical hashes only after checking the downloaded manifest's internal version, hardware targets and declared payload identities. This recovered **250 previously missing manifest checksums** without trusting filenames alone.

The static directory root returns HTTP 404: there is no browsable software-version index. Existing hardware suffixes and software version families are inferred from **retrieved manifests**, and official TiVo software-information pages provide version evidence. The archive checks neighboring revisions and validates the exact internal version header of every newly retrieved manifest. No guessed directory is added without a valid response.

## The D22 signed-package discovery

The verified catalog now has **59** original manifests for target family `USD-11` and platform `D22` declaring `*.unsigned.bdl.tgz`. These unsigned URLs return HTTP 404, but **all 59 corresponding `*.signed.bdl.tgz` URLs return HTTP 200** on the *same TiVo server*, together advertising **10,493,464,826 bytes** of downloadable software. The initial recovery comprised 50 bundles; discovery of the older `20.7.1.RC` and `21.9.6.v` families added nine more.

For example:

- Listed but unavailable: `/TIVO_US/static/SwSystem/21.11.1.v22-USD-11/21.11.1.v22-USD-11-D22.unsigned.bdl.tgz`
- Actual signed CDN file: `/TIVO_US/static/SwSystem/21.11.1.v22-USD-11/21.11.1.v22-USD-11-D22.signed.bdl.tgz`

Three signed packages were **fully downloaded and inspected**:

| Version | CDN bytes | Compressed-file SHA-256 |
| --- | ---: | --- |
| `20.7.1.RC2-USD-11` | 146,188,798 | `dd99fe7a12b5a66e7c3acfcb85326f381bf4ef33d5c19e489b1fa4875c2e7a74` |
| `20.7.2.RC22-USD-11` | 149,174,344 | `a370992ebfc6dcfd8cb24840461482ab71e353e0ad28b0f10e3645db008948a6` |
| `21.11.1.v22-USD-11` | 217,797,415 | `2054642c49b1dd8c04ce687d24a5091292025832cb788e22b134d43fb1923082` |

Each is a valid gzip/tar archive containing a single `*.signed.bdl` file. Its binary begins with a `PX` header (`PX2a` on the 21.11 sample); the internal software version matches the exact CDN directory. Reading the full inner member verifies gzip stream integrity. This proves the files are genuine TiVo-format bundles from the original distribution host; it does **not** independently verify TiVo's cryptographic signature.

**Automation:** The source catalog retains the manifest-declared name. For **every** TiVo bundle entry, regardless of target or whether the manifest says signed or unsigned, the daily scanner sends HTTP HEAD for **both** matching `.signed.bdl.tgz` and `.unsigned.bdl.tgz` filenames on the same official CDN. It records every HTTP 200 variant and its real Content-Length in `files[].cdn`, a list of verified downloadable names. If both versions exist, both become distinct release assets; none are silently replaced. Unsupported variant names for other file types are not fabricated. The archive checks the gzip/tar envelope, detects the actual embedded PX2a, PACK or SOBJ format, and verifies the original manifest digest over the correct byte representation, then skips assets already present in GitHub Releases. Discovery does not hardcode firmware versions or D22-specific URLs.

The initial 623-manifest audit covered 276 bundle entries and found **276 downloadable signed packages** with no downloadable unsigned variant. The subsequently recovered **`20.6.1a.RC11-USD-11` is a genuine exception**: its declared `D22.unsigned.bdl.tgz` returns HTTP 200 (**135,593,583 bytes**) and its signed sibling returns HTTP 404. The current catalog thus includes **277 downloadable bundles: 276 signed and one unsigned**. This validates checking both filenames for every version rather than applying an assumed direction to all TiVo generations. The scanner retests both forms on later runs, so a newly published counterpart can be discovered automatically. Previously verified variants remain in the catalog even if TiVo later removes their download, preserving evidence of the historical artifact and allowing the gap inventory to flag missing files.

The server supports `Accept-Ranges: bytes` and returns HTTP 206 for valid byte ranges. The archive resumes dropped downloads from verified offsets rather than accepting partial files. A later run also downloads existing GitHub Release chunks and verifies their content before reusing them; only missing chunks are uploaded. No artificial per-run firmware count is imposed; the five-hour runtime wind-down remains the planned limit.

The daily scanner checks every known signed and unsigned bundle filename once per run. CDN timeouts, errors and malformed manifests are recorded in `data/discovery-errors.json`, without aborting other discoveries, then retried on subsequent runs. If a previously verified bundle's Content-Length changes, its original size remains in the catalog and the new size is recorded in `cdn_changed`; the changed bytes are automatically retrieved and preserved separately with an integrity report, not substituted for the original firmware. A complete read-only check of all 554 bundle variants on November 29, 2026 found no unexpected size changes or HTTP errors.

## Service-assigned updates vs the static CDN

The historical `HServer` response captured in October 2026 contained `SW_LIST` links to TiVo's `/TIVO_US/dynamic/PG/` guide-data path, but its `SW_IMAGE_LIST` was empty. These are service-directed responses, not an anonymous public directory listing. They cannot prove every hardware generation has a public static firmware package.

The scanner presently recovers what is publicly addressable under the **official static CDN**, including signed package alternatives. The still-missing `20.7.1.silver.B3-USF-11/GZkernel-Arr03-D69.cpio.gz` URL returns HTTP 404; the software's larger signed bundle is separately listed on the CDN, but no byte-equivalent standalone kernel URL has been verified. Other historical software branches may require a real firmware-bearing service assignment or a previously unknown distribution path. Such gaps are listed in [GAPS.md](GAPS.md), not guessed away.

Firmware from community restore sites, extracted MFS dumps or a different TV manufacturer is always labeled as secondary evidence and must never be attributed to this official CDN.


## Cross-hardware discovery

The original discovery system only combined a firmware-version family with hardware suffixes previously seen in that *same family*. A cross-check of all hardware suffixes independently verified in the same major software generation produced **15 additional genuine `21.9.7` manifests**, for revisions `v8`, `v10`, `v12`, and `v16` and target suffixes `USC-11`, `USF-11`, `USH-11`, and `USJ-11` (not all revision/target combinations exist). Each of the 15 compressed manifests was downloaded from the original CDN, its SHA-256 retained, and its internal `version` header verified against the request path. These add **33 original firmware file listings** to the catalog.

The daily discovery process now builds the set of observed target suffixes by major generation and checks existing and neighboring version revisions against those suffixes. It still requires the original `manifest.txt.gz` response to be real and internally consistent before adding a release. An additional **791 possible signed-bundle paths derived from known naming conventions but lacking a manifest** were checked and all returned HTTP 404; they were not added as valid firmware.

## Neighboring firmware-family discovery

TiVo's public static CDN also contains previously uncataloged **`21.9.6.v`** and **`20.7.1.RC`** firmware families. An evidence-driven probe of adjacent numeric version families retrieved and verified **46 more official gzip manifests**, covering 32 `21.9.6` target directories and 14 `20.7.1.RC` target directories. These add **118 firmware payload listings**. Combined with the 15 cross-hardware discoveries above, the archive reached a verified snapshot of **623 original manifests**, **85 base release versions**, and **1,603 firmware-file listings** on November 29, 2026. The repository's `data/catalog.json` is the authoritative live count.

The daily scanner now derives neighboring numeric software families from positive version evidence, combines them with actual observed revision numbers and hardware targets, and validates each response against its embedded `version`. It also checks neighboring lettered variants when that release naming pattern has actually appeared. This is **not a hardcoded set of discovered release URLs**. Speculative 404 responses do not become confirmed version families; only validated manifests enter the catalog.

A separate check of **1,012 candidate adjacent-lettered and earlier `21.9.5` manifest paths** returned 404 throughout; full revision expansion of the newly recovered `21.9.6` and `20.7.1.RC` families did not uncover further packages. These negative results do not prove other distribution paths or software channels never existed.

## Installer and bundle reverse engineering, automatically applied

The original `utils.tar.gz` payload is a **gzip-compressed CPIO archive**, despite the extension. Both `070702` newc and binary CPIO were verified in software from different hardware generations. The daily scanner now inspects this CPIO for **every verified firmware manifest**, indexes every installer script and binary with hashes and paths in `data/updater-evidence.json`, and feeds discovered software version hints back into original-CDN manifest verification. No release-specific `updateroot` or `SwInstall.tcl` path is hardcoded. The initial local sweep inspected **623 utility packages**, but the later Ubuntu Actions run recorded **601 binary CPIO extraction failures** through 7z. The current inspector parses both CPIO formats in Python and exactly matches the prior successful local extraction results on five genuine official TiVo packages and all 13 historical installer modules. The GitHub-hosted rescan of all 709 sources has not yet completed. Installer scripts contained 12 already-known version hints and no new firmware URLs; discovery still independently checks all candidates against authentic TiVo manifests.

A complete HTTP Range inspection of the original CDN's 276 signed bundles found **193 PACK**, **59 PX2a** and **24 SOBJ** containers. The archive verifies all three actual formats and TiVo's original checksum representations. See [update-system-reverse-engineering.md](update-system-reverse-engineering.md) for the on-device MFS installer control flow, actual disassembly across hardware generations, checksum scope and unclosed historical gaps.

## Original 20.6.1a pre-transition firmware

Evidence-driven revision discovery retrieved the previously uncataloged original TiVo manifest `20.6.1a.RC11-USD-11/manifest.txt.gz` (compressed SHA-256 `e3fe6c929cff7c0507990eb31c3e70c75b777124cbb0863bc299f6429a099b52`). Its embedded version matches exactly and lists the older `D22` unsigned bundle, `utils.tar.gz` and `GZroot-Gen14-D22.ml.gz`. The first-party server returns HTTP 200 for all three named files, including the **132,847,643-byte** root image, while the signed-bundle filename returns 404. The `utils.tar.gz` file decompresses to a **23-file newc CPIO** containing the original updater scripts.

The full **135,593,583-byte original unsigned bundle** was streamed directly from TiVo and SHA-1 checked: its manifest `0xAEBE9330E2CA89E4C4192BCF1E23F8664B47B092` equals the wire SHA-1 with each 32-bit word byte-reversed. No third-party download or guessed checksum was involved. A separate range download establishes that its inner container begins `PX2a`, but the string at offset +8 is the original **kernel build identifier**, not the `20.6.1a.RC11` release number. Therefore PX2a verification accepts a non-release build identifier **only when the exact original TiVo manifest SHA-1 passes**. For newer PX2a images carrying a release identity, the embedded version must still agree.

The neighboring-revision scanner tested **767 additional `20.6.1a.RC1` through `RC64` directory/target combinations** across the twelve hardware targets independently documented by original TiVo 20.x manifests; all returned HTTP 404. That does not imply the entire 20.6.1a family never existed for other distribution channels. The main discovery loop now uses the largest independently observed revision for the same major software generation and revision kind (RC, v, V, etc.), so earlier families are automatically checked against their evidenced revision horizon, not merely the next revision after their local maximum.


## Recovering the 2019 TiVo Experience 4.6 / 4.7 firmware families

A major gap in the previous general discoverer was **minor-version transitions**: it explored nearby patches and lettered revisions but never tried the preceding or succeeding minor software version. The scanner now derives **minor ±1 and patch ±1 (including patch zero)** candidates for every verified software family, combining them only with release revisions and hardware targets already established by real TiVo manifests. Successful candidates must decompress to a valid original manifest whose internal version exactly matches the original CDN URL. The scanner keeps expanding from newly validated families until no additional release families are found, rather than stopping after the first hop or waiting for a manually supplied version.

This directly recovered **61 authentic first-party manifests** from six previously absent release builds:

| Release | Verified hardware-target manifests |
| --- | ---: |
| `21.9.1.v8` | 1 |
| `21.9.1.v11` | 12 |
| `21.9.1.v14` | 12 |
| `21.9.1.v21` | 12 |
| `21.9.2.v4` | 12 |
| `21.9.2.v8` | 12 |

These contribute **162 original firmware-file listings** across the two previously unrepresented software families. All 61 manifests were independently retrieved and SHA-256 fingerprinted. The **61 original `utils.tar.gz` packages were downloaded, checked against their own TiVo-manifest digests, decompressed as CPIO, and indexed** in `data/updater-evidence.json`. There are now **685 verified original manifest directories, 1,768 payload listings, and 685 indexed updater-utility packages** in the source catalogs.

The newly recovered manifests reveal **21 additional downloadable signed bundles**. In particular, the six previously uncataloged `USD-11` D22 signed packages returned HTTP 200 with sizes around 212–213 MB each. Read-only byte-range inspection of **all 21 new signed bundles** confirmed **six `PX2a` and fifteen `PACK`** original containers; all six `PX2a` headers carry their precise internal release versions `21.9.1.v8/v11/v14/v21` and `21.9.2.v4/v8`, respectively. Their original manifests still list unavailable unsigned siblings; the generic signed/unsigned resolver finds the actual signed bytes automatically for every release. In that 685-manifest snapshot, **65 D22 signed bundles plus one genuine earlier unsigned D22 bundle** were identified on the original CDN; the subsequent revision-gap recovery increased the signed count to **67**.

The same read-only official-CDN investigation checked **15,360 evidence-derived neighboring software/target paths** beyond previously indexed manifests. Of these, 61 returned real, valid new manifests and **15,299 returned 404**; none reported network or parsing errors. Negative candidates are preserved in `data/checked.json` as evidence and the automatic job prioritizes unexplored paths first, while still revisiting earlier negatives on subsequent runs. This covers neighboring minor, patch, and lettered versions where supported by known TiVo release grammars; it is **not** evidence that authenticated HServer or previously unknown country/operator CDNs have been exhausted.

All new original payloads enter the ordinary daily GitHub Releases archival workflow. A verified manifest or HTTP 200 is not equivalent to a completed GitHub Release upload.

The daily archiver schedules every original manifest and payload independently and interleaves source work across verified software minor families, alongside Stream 4K/other eSTREAM4K operator OTAs, MFS software modules and restore images. The new 709-manifest snapshot produces **2,716 distinct scheduled work items**, with **2,541 first-party original DVR manifest/payload files**, **two original Google Android OTAs**, 14 MFS model work groups and 159 restore images. The scheduling mechanism has no per-family limit and does not depend on which versions were recovered in this research. This is a verified scheduling test, **not proof that all those files have finished uploading**.


## Verified numeric revision-gap recovery

The first-party known-family scanner searches all intervening numeric revisions from the real lower releases to the independently observed major-generation revision frontier. It combines these revisions with original hardware targets observed in verified manifests, validates each downloaded `manifest.txt.gz` against its own internal release identity, and inspects the original updater. The rule applies to all known firmware families, not just the releases found in this investigation.

An exhaustive probe of **2,618 previously untested version/hardware candidates** from verified families recovered two additional original releases:

| Release | Verified manifests | Original file listings | Downloadable signed bundles |
| --- | ---: | ---: | ---: |
| `21.9.1.v9` | 12 | 32 | 4 |
| `21.9.2.v5` | 12 | 32 | 4 |

Every one of the **24 original compressed manifests** was fetched, parsed, checked against its exact directory name and fingerprinted. The **24 original updater utility packages** were downloaded, TiVo-manifest checksum verified, decompressed as CPIO, and indexed with no errors.

Direct HTTP byte-range reads confirmed **eight new original signed firmware bundles**, totaling **1,780,529,572 bytes**: two D22 `PX2a` packages with the exact corresponding release identity, and six D69/A95/D16 `PACK` packages. Exact filenames, bytes, target suffixes, verified manifests and digests remain in `data/catalog.json`; there are no hardcoded discovered firmware URLs in the source.

The other **2,594 candidates returned HTTP 404**, and those negative observations were retained in `data/checked.json`. Importantly, a negative probe no longer seeds an entire new software family: family expansion starts only from verified original manifests and independently observed updater or manufacturer evidence. Negative candidates are still retained and can be rechecked. The regression tests cover both missing intermediate revisions and the exclusion of negative-only families.

The source catalogs now contain **709 verified original manifests**, **1,832 firmware file listings**, and **709 inspected original updater packages**. This confirms downloadable upstream evidence, not that every source file has already been uploaded to GitHub Releases.
