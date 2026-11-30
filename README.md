# TiVo Firmware Archive

Automatically discovers and preserves TiVo firmware using GitHub-hosted runners. Sources are downloaded directly by [GitHub Actions](.github/workflows/archive.yml) and stored in [GitHub Releases](../../releases), never uploaded from a personal machine.

## Sources

| Source | Catalog | Preservation |
| --- | ---: | --- |
| Official TiVo DVR CDN | 475 verified manifests; 1,274 listed files | Original manifest, kernel, root, installer and bundle assets |
| Historical public restore-image mirror | 159 listed archives | Community backups, separately labeled; large files split into reconstructable parts |
| Historical MFS software objects | 102 files across 14 device dumps | Original extracted SwModule and SwSystem objects, not complete OTA packages |
| Google-hosted TiVo Android OTA | SEI400TV build 6068 and Breezeline TiVo SEI500ABB build 6760 | Original 923 MB and 830 MB OTA ZIPs |
| TiVo OS (Manhattan Aero) | Five published firmware versions | Release history only; no public image download established |

The Stream 4K Android 12 / build 1272 is documented in [data/stream4k.json](data/stream4k.json), but its OTA URL is still missing. TiVo OS firmware is generally delivered through OEM/device update channels.

## Operation

A [daily workflow](.github/workflows/archive.yml) checks known TiVo CDN release patterns, scans the public historical image directory for additions, checks for new TiVo Android OTA records, and checks Manhattan's TiVo OS release announcements. GitHub Actions then resumes missing Release assets without replacing completed downloads.

Manual runs accept `target=all` or a target shown by `python3 scripts/archive.py versions`, such as `stream4k-6068`. Existing releases retain their original asset names. Files larger than GitHub's 2 GiB per-asset limit are streamed into 1 GiB parts with a complete-file SHA-256 receipt; concatenate the parts in numeric order to reconstruct the image.

The workflow uses two simultaneous download jobs because the original large backfill hit GitHub's installation API rate limit. There is no test suite or third-party Python dependency.

## Scope

- `data/catalog.json`: confirmed public TiVo OTA manifests, not a complete list of deployments
- `data/restores.json`: third-party restore and disk backups, **not** original TiVo OTA updates
- `data/mfs-modules.json`: third-party-extracted original TiVo software components from historical MFS dumps
- `data/stream4k.json`: recovered direct Android OTA and known missing builds
- `data/tivo-os.json`: manufacturer-published TiVo OS versions without download claims
- `scripts/archive.py`: official discovery, verification and GitHub Release preservation
- `scripts/discover_other.py`: historical mirror, Android OTA index and TiVo OS discovery

The older Series 1–4 official update channel uses TiVo's device-specific HServer/SwModule system; there is no demonstrated public comprehensive index. Missing original OTAs are not substituted with community backups. No credentials, serial numbers or device activation requests are used.

This independent project is not affiliated with TiVo. The MIT license covers original code and catalog work, **not** the proprietary firmware and third-party images.
