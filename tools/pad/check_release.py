#!/usr/bin/env python3
"""Check Windows PAD freshness against published GitHub releases (read-only)."""

import argparse
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

import maintain


API = 'https://api.github.com/repos/maik3531/Magnolie-Organizer/releases'
PER_PAGE = 100
MAX_PAGES = 20
MAX_RESPONSE_BYTES = 8 * 1024 * 1024
REQUEST_TIMEOUT = 20
TOTAL_TIMEOUT = 120
STABLE_TAG = re.compile(r'v([0-9]+)\.([0-9]+)\.([0-9]+)')


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        # A renamed/moved repository needs review; never forward a CI token.
        return None


def fetch_releases(token=None):
    """Fetch every page, or fail without falling back to the saved snapshot."""
    headers = {
        'Accept': 'application/vnd.github+json',
        'X-GitHub-Api-Version': '2026-03-10',
        'User-Agent': 'Magnolie-Organizer-PAD-check',
        'Cache-Control': 'no-cache',
    }
    if token:
        headers['Authorization'] = 'Bearer ' + token
    opener = urllib.request.build_opener(NoRedirect())
    deadline = time.monotonic() + TOTAL_TIMEOUT
    releases = []
    for page in range(1, MAX_PAGES + 1):
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise ValueError('GitHub release pagination exceeded the total time limit')
        request = urllib.request.Request(
            f'{API}?per_page={PER_PAGE}&page={page}', headers=headers)
        try:
            with opener.open(request, timeout=min(REQUEST_TIMEOUT, remaining)) as response:
                if response.status != 200:
                    raise ValueError(f'GitHub releases page {page}: HTTP {response.status}')
                payload = response.read(MAX_RESPONSE_BYTES + 1)
        except urllib.error.HTTPError as error:
            raise ValueError(f'GitHub releases page {page}: HTTP {error.code}; freshness unknown') from error
        except (urllib.error.URLError, OSError) as error:
            raise ValueError(f'GitHub releases page {page}: network request failed; freshness unknown') from error
        if time.monotonic() >= deadline:
            raise ValueError('GitHub release pagination exceeded the total time limit')
        if len(payload) > MAX_RESPONSE_BYTES:
            raise ValueError(f'GitHub releases page {page} exceeds the response size limit')
        try:
            batch = json.loads(payload)
        except (ValueError, UnicodeError) as error:
            raise ValueError(f'GitHub releases page {page} is not valid JSON') from error
        if not isinstance(batch, list) or len(batch) > PER_PAGE:
            raise ValueError(f'GitHub releases page {page} is not a valid release list')
        releases.extend(batch)
        # The API's default page size is 30. Explicitly request 100 and keep
        # going even if an earlier page already contains a matching release.
        if len(batch) < PER_PAGE:
            return releases
    raise ValueError('GitHub release pagination is incomplete: page limit reached')


def select_release(releases):
    """Select the numeric newest stable Organizer tag before checking assets."""
    if not isinstance(releases, list):
        raise ValueError('Expected the complete GitHub release list as a JSON array')
    candidates = {}
    for release in releases:
        if not isinstance(release, dict) or not isinstance(release.get('tag_name'), str):
            raise ValueError('Invalid release entry or missing tag_name')
        match = STABLE_TAG.fullmatch(release['tag_name'])
        if not match:
            continue  # Notes, platform suffixes and beta tags are not vN.N.N.
        if type(release.get('draft')) is not bool or type(release.get('prerelease')) is not bool:
            raise ValueError('Invalid draft/prerelease flags for ' + release['tag_name'])
        if release['draft'] or release['prerelease']:
            continue
        if release.get('html_url') != maintain.REPO + '/releases/tag/' + release['tag_name']:
            raise ValueError('Wrong repository for ' + release['tag_name'])
        version = tuple(int(part) for part in match.groups())
        if version in candidates:
            raise ValueError('Duplicate stable version in release list: ' + release['tag_name'])
        candidates[version] = release
    if not candidates:
        raise ValueError('No published stable Organizer release vN.N.N found')
    latest = candidates[max(candidates)]
    # Do not silently use an older Windows release if the newest stable
    # release has a missing, unfinished, duplicate or invalid installer.
    try:
        maintain.facts(latest)
    except ValueError as error:
        raise ValueError(f'Latest stable release {latest["tag_name"]}: {error}') from error
    return latest


def check_release(feed, snapshot, releases):
    """Validate the feed, its saved reference and the current release together."""
    latest = select_release(releases)
    root = maintain.read_feed(feed)
    saved = json.loads(snapshot.read_text(encoding='utf-8'))
    try:
        maintain.validate(root, saved, quiet=True)
    except ValueError as error:
        raise ValueError(f'PAD/saved release mismatch ({snapshot}):\n{error}') from error
    try:
        maintain.validate(root, latest, quiet=True)
    except ValueError as error:
        raise ValueError(
            f'PAD is not current for {latest["tag_name"]}:\n{error}\n'
            'Refresh pad/release.json and the PAD using the documented '
            'tools/pad/maintain.py --update-release workflow (docs/PAD.md).') from error
    return latest


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--feed', type=Path, default=maintain.FEED)
    parser.add_argument('--snapshot', type=Path, default=maintain.RELEASE)
    parser.add_argument('--releases-json', type=Path,
                        help='complete saved release list for offline reproduction; no live check')
    args = parser.parse_args(argv)
    try:
        if args.releases_json:
            releases = json.loads(args.releases_json.read_text(encoding='utf-8'))
            source = 'saved release list (offline; live freshness not verified)'
        else:
            releases = fetch_releases(os.environ.get('GITHUB_TOKEN'))
            source = 'live GitHub releases API (all pages)'
        latest = check_release(args.feed, args.snapshot, releases)
        version, asset, date = maintain.facts(latest)
    except (OSError, ValueError, ET.ParseError) as error:
        print('FAIL: ' + str(error), file=sys.stderr)
        return 1
    print(f'PASS: PAD and saved metadata match {version}; published {date} UTC; '
          f'Windows installer {asset["size"]} bytes.')
    print('REFERENCE: ' + source)
    print('LIMIT: Metadata check only; installer bytes, public feed delivery and portal updates are not tested.')
    return 0


if __name__ == '__main__':
    sys.exit(main())
