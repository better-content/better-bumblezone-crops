# Nursery regression

The owning repository has a focused, nonshipping `nurseryGameTest` source set. To run its native regression in a fresh retained world with Java 17:

```sh
TMPDIR="$HOME/.tmp" ./gradlew runNurseryGameTestServer --max-workers=2 --console=plain
```

The task selects the nursery namespace, checks production runtime and source archives for fixture leakage, and requires one completed GameTest without ERROR or FATAL records. Attempts and logs remain under `run-nursery-gametest/attempts/<UUID>/`; retain them as evidence. The test calls `CultivarChunkFinalizer.onChunkLoad` on unpublished chunks and checks old-chunk and other-dimension rejection, bounded planting, matching rewards, and repeat-event behavior. It uses Forge, Bumblezone, and Farmer's Delight from this repository's declared development dependencies. It does not exercise the complete canonical pack data or other native tests.

`verifyFull` and `runGameTestServer` select the separate canonical native profile. The build rejects combining those tasks with `-PnurseryRegression=true`. `verifyFast` runs deterministic checks. These are available owner commands; this note records no execution result.

## Canonical CI inputs

CI checks out the full pack commit in `BC_CI_PACK_REF` and uses its `.github/scripts/prepare-provider-jars.py` to stage indexed providers. Locally, use an existing qualified stage or prepare one from a clean pack checkout:

```sh
export BC_CANONICAL_PACK_ROOT=/absolute/path/to/better-content-modpack
export BC_CUSTOM_MOD_JAR_DIR="$(mktemp -d)/providers"
python3 "$BC_CANONICAL_PACK_ROOT/.github/scripts/prepare-provider-jars.py" \
  --pack-root "$BC_CANONICAL_PACK_ROOT" --repository better-bumblezone-crops --output "$BC_CUSTOM_MOD_JAR_DIR"
./gradlew verifyFull --max-workers=2 --no-build-cache
```

No agent session, activity registry or separate archive cache is needed. Gradle resolves the declared original SDK archives; preparation checks their packwiz coordinates and hashes, scans their indexes and nested archives, and projects the pack's replacement index in canonical order. All selected definitions must have unambiguous owners and decode in Forge. The snapshot records omitted SDK IDs; failed decodes never remove entries. The historical projection under `scripts/testdata/` is only a mutation-test input. Keep `.native-fixture-inputs/<UUID>/` and `run-gametest/attempts/<UUID>/` together as evidence. The isolated nursery command above remains a separate invocation.
