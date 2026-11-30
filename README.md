# TiVo Firmware Archive

Preserves TiVo DVR firmware through GitHub Actions. GitHub-hosted runners download files directly from their sources and upload them to [GitHub Releases](../../releases); no local firmware uploads.

## Sources

| Source | Contents |
| --- | --- |
| [TiVo's official static CDN](data/catalog.json) | 553 verified manifests across 67 base releases, listing 1,430 firmware payloads for Roamio, Mini, BOLT, EDGE and operator DVRs |
| [Historical restore images](data/restores.json) | 159 community disk backups, kept separate from official update packages |
| [Historical MFS modules](data/mfs-modules.json) | 102 extracted `SwSystem`/`SwModule` objects from 14 older TiVo device dumps |

The official packages use `http://hserver-tp2.tivoservice.com:8080/TIVO_US/static/SwSystem/<version-target>/`. The two verified directory grammars are described in [update-channel research](docs/update-channels.md). Older Series 1–4 software uses an HServer/MFS delivery mechanism; its original update images are **not** known to be exposed on the modern CDN. Community restorations are not substitutes for original OTA updates.

## Automation

The [daily workflow](.github/workflows/archive.yml) checks the known TiVo CDN naming patterns and public historical TiVo archives, then resumes missing files in GitHub Releases. Original manifest hashes, recorded sizes and decompressed SHA-256 checksums are verified where available.

Manual runs support `target=all` or a specific target from `python3 scripts/archive.py versions`. Large images are streamed into numbered parts with a complete-file SHA-256 receipt; reconstruct by concatenating the parts in order.

The archive uses only Python's standard library and the GitHub CLI on runners. No test suite.

## Files

- `scripts/archive.py`: official manifest discovery and source-to-Release preservation
- `scripts/discover_legacy.py`: historical TiVo backup and MFS software discovery
- `data/`: source catalogs and verified manifest metadata

This is an independent preservation project, unaffiliated with TiVo. The MIT license covers original tooling and metadata, **not** proprietary TiVo firmware or third-party images.
