#!/usr/bin/env python3
"""Compile the patched Notes day-colour sources and run their JUnit tests with pinned artifacts."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile
from xml.etree import ElementTree
import zipfile


KOTLIN = '2.4.21'
COMPOSE = '1.7.6'
COMPILER_LIBRARIES = [
    ('org.jetbrains.kotlin', 'kotlin-compiler-embeddable', KOTLIN),
    ('org.jetbrains.kotlin', 'kotlin-build-tools-api', KOTLIN),
    ('org.jetbrains.kotlin', 'kotlin-stdlib', KOTLIN),
    ('org.jetbrains.kotlin', 'kotlin-script-runtime', KOTLIN),
    ('org.jetbrains.kotlin', 'kotlin-reflect', '1.6.10'),
    ('org.jetbrains.kotlin', 'kotlin-daemon-embeddable', KOTLIN),
    ('org.jetbrains', 'annotations', '13.0'),
    ('org.jetbrains.kotlinx', 'kotlinx-coroutines-core-jvm', '1.8.0'),
]
ANDROID_LIBRARIES = [
    ('androidx.compose.foundation', 'foundation-android', COMPOSE),
    ('androidx.compose.ui', 'ui-android', COMPOSE),
    ('androidx.compose.ui', 'ui-graphics-android', COMPOSE),
    ('androidx.compose.ui', 'ui-unit-android', COMPOSE),
    ('androidx.compose.ui', 'ui-geometry-android', COMPOSE),
    ('androidx.compose.runtime', 'runtime-android', COMPOSE),
]
DEPENDENCIES = COMPILER_LIBRARIES + [
    ('org.jetbrains.kotlin', 'kotlin-compose-compiler-plugin-embeddable', KOTLIN),
    ('org.jetbrains.kotlinx', 'kotlinx-serialization-core-jvm', '1.7.3'),
    ('org.hamcrest', 'hamcrest-core', '1.3'),
    ('junit', 'junit', '4.13.2'),
] + ANDROID_LIBRARIES


def digest(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def verification_hashes(root):
    metadata = ElementTree.parse(root / 'gradle/verification-metadata.xml')
    result = {}
    for component in metadata.findall('.//{*}component'):
        coordinates = tuple(component.attrib[key] for key in ('group', 'name', 'version'))
        for artifact in component.findall('{*}artifact'):
            result[coordinates + (artifact.attrib['name'],)] = {
                h.attrib['value'] for h in artifact.findall('{*}sha256')
            }
    return result


def dependency(coordinates, hashes, cache):
    group, name, version = coordinates
    google = group.startswith('androidx.')
    extension = 'aar' if google else 'jar'
    filename = f'{name}-{version}.{extension}'
    # Android Gradle metadata keeps the variant's filename, e.g. ui-release.aar.
    variant = name.removesuffix('-android') + '-release.aar'
    expected = hashes.get((*coordinates, filename)) or hashes.get((*coordinates, variant))
    if not expected:
        raise ValueError(f'Missing repository SHA-256 for {filename}')
    repository = 'https://dl.google.com/dl/android/maven2' if google else 'https://repo.maven.apache.org/maven2'
    url = f'{repository}/{group.replace(".", "/")}/{name}/{version}/{filename}'
    path = cache / filename
    if not path.exists():
        with tempfile.NamedTemporaryFile(dir=cache) as output:
            subprocess.run(['curl', '-fsSL', '--retry', '2', '--max-time', '150', url],
                           stdout=output, check=True)
            output.flush()
            if digest(Path(output.name)) not in expected:
                raise ValueError(f'Unrecognized download digest for {filename}')
            # Keep the cache intact when a fetch is interrupted.
            try:
                os.link(output.name, path)
            except FileExistsError:
                pass
    sha256 = digest(path)
    if sha256 not in expected:
        raise ValueError(f'Unrecognized cache digest for {filename}')
    if google:
        with zipfile.ZipFile(path) as archive:
            classes = archive.read('classes.jar')
        path = cache / (filename + '.classes.jar')
        with tempfile.NamedTemporaryFile(dir=cache, delete=False) as output:
            output.write(classes)
        os.replace(output.name, path)
    return name, path, {'artifact': filename, 'sha256': sha256, 'verified_against': 'repository SHA-256'}


def run():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('checkout', type=Path, help='Root of the repository with the patch applied')
    parser.add_argument('--cache', type=Path, default=Path(tempfile.gettempdir()) / 'magnolie-zeit-jvm-cache')
    parser.add_argument('--report', type=Path, help='Optional JSON output with source and dependency fingerprints')
    options = parser.parse_args()
    root = options.checkout.resolve() / 'magnolie-notes'
    options.cache.mkdir(mode=0o700, parents=True, exist_ok=True)
    hashes = verification_hashes(root)
    with ThreadPoolExecutor(max_workers=8) as pool:
        deps = list(pool.map(lambda coord: dependency(coord, hashes, options.cache), DEPENDENCIES))
    jars = {name: str(path) for name, path, _ in deps}
    compiler_cp = os.pathsep.join(jars[name] for _, name, _ in COMPILER_LIBRARIES)
    product_names = ['kotlin-stdlib', 'kotlinx-serialization-core-jvm', 'kotlinx-coroutines-core-jvm',
                     'junit', 'hamcrest-core'] + [name for _, name, _ in ANDROID_LIBRARIES]
    product_cp = os.pathsep.join(jars[name] for name in product_names)
    package = Path('java/io/gitlab/maik3531/magnolienotes')
    main = root / 'app/src/main' / package
    tests = root / 'app/src/test' / package
    sources = [main / 'daten' / name for name in [
        'ZeitKalender.kt', 'Zeiterfassung.kt', 'ZeitPausen.kt', 'ZeitPausenlauf.kt',
        'ZeitPausenplan.kt', 'ZeitFeierabendwecker.kt',
    ]] + [main / 'ui/ZeitTagAnzeige.kt', tests / 'ui/ZeitTagAnzeigeTest.kt']
    with tempfile.TemporaryDirectory() as classes:
        subprocess.run(['java', '-cp', compiler_cp, 'org.jetbrains.kotlin.cli.jvm.K2JVMCompiler',
                        '-no-stdlib', '-no-reflect', '-jvm-target', '17',
                        '-Xplugin=' + jars['kotlin-compose-compiler-plugin-embeddable'],
                        '-classpath', product_cp, '-d', classes, *map(str, sources)], check=True)
        junit = subprocess.check_output(['java', '-cp', classes + os.pathsep + product_cp,
                'org.junit.runner.JUnitCore', 'io.gitlab.maik3531.magnolienotes.ui.ZeitTagAnzeigeTest'], text=True)
    print(junit)
    if options.report:
        report = {
            'scope': 'Unmodified production date, recording and colour mapping code; original JUnit assertions, real AndroidX Compose classes; ordinary host JVM; no device or rendered screen',
            'compiler': KOTLIN, 'compose': COMPOSE, 'junit': junit,
            'sources': {str(p.relative_to(root)): digest(p) for p in sources},
            'artifacts': [meta for _, _, meta in deps],
        }
        options.report.write_text(json.dumps(report, indent=2, ensure_ascii=False) + '\n')


if __name__ == '__main__':
    run()
