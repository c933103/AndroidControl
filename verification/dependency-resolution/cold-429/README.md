# AndroidControl manager: cold Maven version-list replay

2026-12-14 UTC. Build failure observed in App run 49167584975: Maven Central returned HTTP 429 to the `bcutil-jdk18on` version listing; a warm retry succeeded. The existing source declares `bcpkix-jdk18on:1.80`, whose published POM requests `bcutil-jdk18on:[1.80,1.81)`. The direct patch in f5b778d2f47c5616ea20b4e002143b8d55b663bb changes only the manager's direct declaration to 1.80.2. Its upstream POM already specifies fixed bcutil 1.80.2; bcutil 1.80.2 specifies fixed bcprov 1.80.2. This does not pin the Gradle plugin or project-wide dependencies.

## Evidence

Gradle 8.14 (wrapper distribution SHA-256 61ad310d3c7d3e5da131b76bbf22b5a4c0786e9d892dae8c1658d4b484de3caa); OpenJDK 21.0.13.1; independent temporary Gradle home per case.

| Case | Resolution | bcutil listing requested |
|---|---|---|
| Original, healthy mirror | Both classpaths pass | Yes, 200 |
| Original, listing returns 429 | Fails on published version range | Yes, 429 (3 attempts) |
| Strict app constraint, listing returns 429 | Both pass with original exact jar set | No |
| Tested metadata mutation, listing returns 429 | Fails on range | Yes, 429 (3 attempts) |
| Upstream 1.80.2 patch, listing returns 429 | Both pass, all three modules at 1.80.2 | No |

The patch is preferable to retaining a project-specific metadata override. The Java smoke makes, parses and verifies an ephemeral RSA self-signed certificate through the APIs used by AdbKey, on original and candidate jars. It generates no persistent keys and does not exercise Android, adb pairing, the recorder, or installed behavior. The synthetic repository models this one failure path only. Existing hosted App, exact-head review and applicable integration checks are separate.

## Reproduce

Use the exact file paths and SHA-256 listed in `results.json.inputs`. Download each POM/JAR from `https://repo.maven.apache.org/maven2/<path>` into a temporary Maven directory. Copy `synthetic-metadata.xml` to the path ending in `bcutil-jdk18on/maven-metadata.xml`; it is intentionally synthetic. Do not redistribute the input jars as part of this fixture. Run `python3 replay.py /path/to/maven-dir /path/to/gradle-8.14/bin/gradle`; output ends with a JSON object; logs contain only fixture endpoints. For the cert smoke, run `java --class-path <bcpkix:bcprov:bcutil jar paths> CertSmoke.java` for each version set in cert-smoke.log.
