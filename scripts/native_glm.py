"""Build the native-only index from the pack and the exact Gradle SDK, never from parse success."""
from collections import defaultdict
import hashlib
import io
import json
from pathlib import Path
import re
import tomllib
import zipfile

from canonical_sdk_roles import ordinary, sha

REPO = Path(__file__).resolve().parents[1]
POLICY = REPO/'gradle/native-canonical-glm-policy.json'
INDEX = 'data/forge/loot_modifiers/global_loot_modifiers.json'


def require(value, message):
    if not value:
        raise ValueError(message)


def resource(mid):
    require(isinstance(mid, str) and re.fullmatch(r'[a-z0-9_.-]+:[a-z0-9_./-]+', mid) and
            not set(mid.split(':')[1].split('/')) & {'', '.', '..'}, f'Unsafe GLM ID: {mid}')
    return 'data/' + mid.replace(':', '/loot_modifiers/') + '.json'


def entries(raw, replace):
    model = json.loads(raw)
    ids = model['entries']
    require(model.get('replace', False) is replace and isinstance(ids, list), 'Invalid GLM index')
    for mid in ids:
        resource(mid)
    require(len(ids) == len(set(ids)), 'Duplicate GLM declaration')
    return ids


def projection(parent, declarations, required):
    selected = [mid for mid in parent if mid in declarations]
    require(selected and set(required) <= set(selected), 'Missing required canonical GLM')
    return selected


def original_archives(root, binding):
    roles = json.loads(ordinary(REPO/'gradle/native-sdk-roles.json').read_bytes())['roles']
    expected = sorted(r['coordinate'] for r in roles if r['role'] == 'upstream_original')
    originals = binding['upstream_originals']
    require(sorted(r['coordinate'] for r in originals) == expected, 'Incomplete/duplicate original SDK graph')
    for row in sorted(originals, key=lambda r: r['coordinate']):
        group, artifact, version = row['coordinate'].split(':')
        slug, project = artifact.rsplit('-', 1)
        pin = tomllib.loads(ordinary(root/f'mods/{slug}.pw.toml').read_text())
        require(group == 'curse.maven' and pin['side'] == 'both' and pin['update']['curseforge'] ==
                {'project-id': int(project), 'file-id': int(version)}, 'Wrong production SDK coordinate: ' + slug)
        raw = ordinary(row['path']).read_bytes()
        download = pin['download']
        require(download['hash-format'] in ('sha1', 'sha256', 'sha512') and
                hashlib.new(download['hash-format'], raw).hexdigest() == download['hash'],
                'Wrong production SDK archive: ' + slug)
        yield 'archive://' + pin['filename'], raw


def verify(root, bindings):
    policy_bytes = ordinary(POLICY).read_bytes()
    policy = json.loads(policy_bytes)
    binding = json.loads(ordinary(bindings).read_bytes())
    parent = ordinary(root/'kubejs'/INDEX).read_bytes()
    canonical = entries(parent, True)
    paths = {resource(mid): mid for mid in canonical}
    declarations, archives = {}, {}
    definitions = defaultdict(list)

    def declare(origin, raw):
        for mid in entries(raw, False):
            require(mid not in declarations, 'Ambiguous GLM declaration: ' + mid)
            declarations[mid] = origin

    def scan(origin, raw):
        require(origin not in archives, 'Duplicate SDK archive: ' + origin)
        archives[origin] = sha(raw)
        with zipfile.ZipFile(io.BytesIO(raw)) as z:
            names = z.namelist()
            require(len(names) == len(set(names)), 'Duplicate archive entry: ' + origin)
            if INDEX in names:
                declare(origin, z.read(INDEX))
            for name in paths.keys() & set(names):
                metadata = tomllib.loads(z.read('META-INF/mods.toml').decode())
                ids = [m['modId'] for m in metadata['mods']]
                require(0 < len(ids) <= 72 and len(ids) == len(set(ids)) and
                        all(isinstance(mid, str) and 0 < len(mid) <= 64 for mid in ids), 'Ambiguous pack keys')
                owner = dict(kind='archive_mod', group=origin, owner_mod_ids=ids)
                definitions[paths[name]].append((origin, owner, z.read(name)))
            for name in names:
                if name.endswith('.jar'):
                    scan(origin + '::' + name, z.read(name))

    for origin, raw in original_archives(root, binding):
        scan(origin, raw)
    for peer in binding['canonical_providers']:
        # Providers have separately reviewed empty indexes; they must not shadow a selected definition.
        with zipfile.ZipFile(ordinary(peer['path'])) as z:
            require(not paths.keys() & set(z.namelist()), 'Unexpected provider GLM definition: ' + peer['artifact'])
    source = REPO/'src/main/resources'
    source_index = ordinary(source/INDEX).read_bytes()
    source_origin = 'source://src/main/resources/'
    declare(source_origin, source_index)
    for name, mid in paths.items():
        if (source/name).exists():
            owner = dict(kind='source_mod', group='source://better_bumblezone_crops', owner_mod_ids=['better_bumblezone_crops'])
            definitions[mid].append((source_origin + name, owner, ordinary(source/name).read_bytes()))

    selected = projection(canonical, declarations, policy['required_ids'])
    require(set(definitions) == set(selected), 'Missing or undeclared canonical SDK definitions: ' +
            str(sorted(set(definitions) ^ set(selected))))
    overrides = {p.relative_to(root/'kubejs').as_posix() for p in (root/'kubejs/data').glob('*/loot_modifiers/**/*.json')}
    scope = json.loads(ordinary(REPO/'gradle/native-canonical-data-files.json').read_bytes())
    # The pack now overrides Relics, which is not in the nursery/crops SDK.
    relic = resource('relics:relic_loot')
    if 'kubejs/' + relic in scope.get('context_inputs', []):
        require(relic in overrides and relic in paths and 'relics:relic_loot' not in declarations
                and sha(ordinary(root/'kubejs'/relic).read_bytes()) == '11a4866c50acf2c52ab8e90f0cccc09a7340d310e2cb6fbb6dc5ababb6ae0ea0',
                'Out-of-profile Relics override changed or entered the SDK')
        overrides.remove(relic)
    require(overrides - {INDEX} == {n for n in scope['resources'] if '/loot_modifiers/' in n} <= set(paths),
            'Unreviewed or missing canonical overrides')
    rows = []
    for mid in selected:
        name = resource(mid)
        require(len(definitions[mid]) == 1, 'Ambiguous SDK resource owner: ' + mid)
        origin, owner, raw = definitions[mid][0]
        require(origin == declarations[mid] or origin == declarations[mid] + name, 'Wrong definition owner: ' + mid)
        codec = json.loads(raw)['type']
        require(isinstance(codec, str) and codec, 'Missing codec: ' + mid)
        if name in overrides:
            origin = 'root://kubejs/' + name
            raw = ordinary(root/'kubejs'/name).read_bytes()
            require(json.loads(raw)['type'] == codec, 'Canonical override changed codec: ' + mid)
            owner = dict(kind='canonical_factory', group='bc_crops_canonical_source', pack_id='bc_crops_canonical_source')
        rows.append(dict(id=mid, resource=name, sha256=sha(raw), codec=codec, origin=origin, expected_owner=owner))
    index = (json.dumps(dict(replace=True, entries=selected), indent=2)+'\n').encode()
    return dict(recipe=policy['recipe'], owner_projection_version='bc.crops.logical_data_owner.v1',
                frozen_manifest_sha256=sha(policy_bytes), canonical_parent_sha256=sha(parent),
                archives=archives, source_index_sha256=sha(source_index), declarations=declarations,
                excluded_sdk_ids=sorted(set(declarations) - set(canonical)), canonical_ids=canonical,
                transformed=True, ordered_ids=selected, index_sha256=sha(index), resources=rows), index, parent
