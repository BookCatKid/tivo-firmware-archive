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

The static directory root returns HTTP 404: there is no browsable software-version index. Existing hardware suffixes and software version families are inferred from **retrieved manifests**, and official TiVo software-information pages provide version evidence. The archive checks neighboring revisions and validates the exact internal version header of every newly retrieved manifest. No guessed directory is added without a valid response.

## The D22 signed-package discovery

Exactly **50** retrieved official manifests for target family `USD-11` and platform `D22` declare `*.unsigned.bdl.tgz` filenames. The listed unsigned URLs return HTTP 404. However, **all 50 corresponding `*.signed.bdl.tgz` URLs return HTTP 200** on the *same TiVo server*, together advertising **8,978,296,173 bytes** of downloadable software.

For example:

- Listed but unavailable: `/TIVO_US/static/SwSystem/21.11.1.v22-USD-11/21.11.1.v22-USD-11-D22.unsigned.bdl.tgz`
- Actual signed CDN file: `/TIVO_US/static/SwSystem/21.11.1.v22-USD-11/21.11.1.v22-USD-11-D22.signed.bdl.tgz`

Two signed packages were **fully downloaded and inspected**:

| Version | CDN bytes | Compressed-file SHA-256 |
| --- | ---: | --- |
| `20.7.2.RC22-USD-11` | 149,174,344 | `a370992ebfc6dcfd8cb24840461482ab71e353e0ad28b0f10e3645db008948a6` |
| `21.11.1.v22-USD-11` | 217,797,415 | `2054642c49b1dd8c04ce687d24a5091292025832cb788e22b134d43fb1923082` |

Each is a valid gzip/tar archive containing a single `*.signed.bdl` file. Its binary begins with a `PX` header (`PX2a` on the 21.11 sample); the internal software version matches the exact CDN directory. Reading the full inner member verifies gzip stream integrity. This proves the files are genuine TiVo-format bundles from the original distribution host; it does **not** independently verify TiVo's cryptographic signature.

**Automation:** The source catalog preserves the manifest-declared name and adds a `cdn` field only after HEAD confirms the actual on-server filename and Content-Length. On each new software version, the scanner checks the declared bundle name, then its signed variant when the former returns 404. It does not contain a list of D22 versions or package URLs. The archive downloads the exact signed asset under its actual filename, verifies length and the embedded TiVo version, and skips assets already present in GitHub Releases.

The server supports `Accept-Ranges: bytes` and returns HTTP 206 for valid byte ranges. The archive resumes dropped downloads from verified offsets rather than accepting partial files. No artificial per-run firmware count is imposed; the five-hour runtime wind-down remains the planned limit.

## Service-assigned updates vs the static CDN

The historical `HServer` response captured in October 2026 contained `SW_LIST` links to TiVo's `/TIVO_US/dynamic/PG/` guide-data path, but its `SW_IMAGE_LIST` was empty. These are service-directed responses, not an anonymous public directory listing. They cannot prove every hardware generation has a public static firmware package.

The scanner presently recovers what is publicly addressable under the **official static CDN**, including signed package alternatives. The still-missing `20.7.1.silver.B3-USF-11/GZkernel-Arr03-D69.cpio.gz` URL returns HTTP 404; the software's larger signed bundle is separately listed on the CDN, but no byte-equivalent standalone kernel URL has been verified. Other historical software branches may require a real firmware-bearing service assignment or a previously unknown distribution path. Such gaps are listed in [GAPS.md](GAPS.md), not guessed away.

Firmware from community restore sites, extracted MFS dumps or a different TV manufacturer is always labeled as secondary evidence and must never be attributed to this official CDN.
