# TiVo Firmware Archive

Automated preservation of TiVo firmware. GitHub Actions downloads files **directly from their source URLs** and uploads them to [GitHub Releases](../../releases). No local firmware uploads.

## Catalog

- **475** confirmed official firmware manifests spanning **60** base releases and **1,274** listed artifacts.
- **158** separately identified historical community disk images/backups. **150** are below GitHub's 2 GiB per-asset limit; eight larger listings are retained as metadata only.

The official manifests cover Roamio, Mini, BOLT, EDGE and several operator platforms. The community list adds historical Series 1–4 and other restore images. A listed artifact is not necessarily still downloadable; community disk backups are **not** official TiVo OTA packages.

## Automation

[One GitHub Actions workflow](.github/workflows/archive.yml) runs every day and can also be dispatched manually. It checks the known TiVo CDN naming patterns for new manifests, updates the catalog, then downloads and preserves missing firmware assets in separate jobs per release. It verifies recorded wire sizes, exact manifest hashes, and decompressed SHA-256 when present. Files already in Releases are skipped.

The workflow is based on original TiVo research rather than a generic firmware crawler. It cannot infer an entirely new release-naming system, discover authenticated device-only updates, or overcome removed download URLs.

## Layout

- `data/catalog.json`: verified official manifests and their files
- `data/restores.json`: independently labeled historical restore-image listings
- `scripts/archive.py`: discovery and preservation
- `.github/workflows/archive.yml`: scheduled GitHub-hosted archive

No third-party Python dependencies or test suite.

**Independent project, unaffiliated with TiVo.** The MIT license covers the original tooling and metadata, not TiVo firmware or third-party images. All proprietary rights remain with their owners.
