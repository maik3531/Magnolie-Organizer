"""Observe one focus stage on the caller's already verified, disposable release AVD."""

import json
import re
import subprocess
import time
import uuid
import xml.etree.ElementTree as ET


IDLE_ERRORS = {'ERROR: could not get idle state.', 'ERROR: null root node returned by UiTestAutomationBridge.'}


def capture(adb, package, evidence, stage):
    """Save private, timed observations and return the current app's accessibility tree."""
    if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,79}', stage):
        raise ValueError('Invalid note-focus stage')
    prefix = 'note-focus-' + stage
    metadata = dict(stage=stage, applicationId=package, startedUnixNs=time.time_ns(), commands=[])
    start = time.monotonic_ns()

    def observe(label, args, timeout):
        # Raw output includes historical IME records. Preserve it privately;
        # never use IME history as proof of current DOM or accessibility focus.
        record = dict(observation=label, startMs=(time.monotonic_ns() - start) // 1000000)
        metadata['commands'].append(record)
        with (evidence / f'{prefix}-{label}.txt').open('x', encoding='utf-8') as stream:
            try:
                output = adb(args, timeout)
                stream.write(output)
                return output
            except subprocess.CalledProcessError as exc:
                record['exitCode'] = exc.returncode
                stream.write(str(exc.output if exc.output is not None else exc))
                raise
            except Exception as exc:
                stream.write(str(getattr(exc, 'output', None) or exc))
                raise
            finally:
                record['endMs'] = (time.monotonic_ns() - start) // 1000000

    with (evidence / f'{prefix}.json').open('x', encoding='utf-8') as manifest:
        try:
            for attempt in (1, 2):
                metadata['dumpAttempts'] = attempt
                size = observe('display-size', ['shell', 'wm', 'size'], 10)
                windows = observe('window', ['shell', 'dumpsys', 'window', 'displays'], 10)
                ime = observe('input-method', ['shell', 'dumpsys', 'input_method'], 15)
                remote = f'/sdcard/tablet-focus-{uuid.uuid4().hex}.xml'
                try:
                    reply = observe('dump', ['shell', 'uiautomator', 'dump', remote], 20)
                except subprocess.CalledProcessError as exc:
                    if not isinstance(exc.output, str) or exc.output.strip() not in IDLE_ERRORS:
                        raise
                    reply = exc.output
                receipts = [line for line in reply.splitlines() if line.startswith(('UI hierarchy dumped to:',
                                                                                     'UI hierchary dumped to:'))]
                if len(receipts) == 1 and receipts[0] in (f'UI hierarchy dumped to: {remote}',
                                                          f'UI hierchary dumped to: {remote}'):
                    break
                if attempt == 2 or reply.strip() not in {'', *IDLE_ERRORS}:
                    raise RuntimeError('Missing fresh accessibility dump')
                # Keep both attempts. The established filenames and summary below
                # must describe the same sample as the hierarchy actually pulled.
                for record in metadata['commands']:
                    label = record['observation']
                    (evidence / f'{prefix}-{label}.txt').rename(evidence / f'{prefix}-first-{label}.txt')
                    record['observation'] = 'first-' + label
            xml = evidence / f'{prefix}-ui.xml'
            observe('pull', ['pull', remote, str(xml)], 10)
            if not xml.is_file() or xml.stat().st_size > 4 * 1024 * 1024:
                raise RuntimeError('Missing or oversized accessibility hierarchy')
            source = xml.read_text(encoding='utf-8')
            if '<!DOCTYPE' in source or '<!ENTITY' in source:
                raise RuntimeError('Unsupported accessibility hierarchy')
            root = ET.fromstring(source)
            if (root.tag != 'hierarchy' or not any(
                    node.get('class') == 'android.webkit.WebView' and node.get('package') == package
                    and node.get('enabled') == 'true' for node in root.iter('node'))):
                raise RuntimeError('No expected app WebView in accessibility hierarchy')
            # The keyboard normally owns a separate window, while the editor
            # activity retains window focus. Other window entries are irrelevant.
            focuses = re.findall(r'^\s*mCurrentFocus=(.+)$', windows, re.MULTILINE)
            component = re.compile(r'\bu\d+\s+' + re.escape(package) + r'/[^\s}]+(?=[\s}])')
            if len(focuses) != 1 or not component.search(focuses[0]):
                raise RuntimeError('Expected app does not own window focus')
            if not re.search(r'(?m)^(?:Physical|Override) size: [1-9][0-9]*x[1-9][0-9]*\s*$', size):
                raise RuntimeError('Missing display geometry')
            if not re.search(r'\b(?:mCurFocusedWindow|mInputShown|mImeWindowVis|mServedView)=', ime):
                raise RuntimeError('Missing input-method state')
            metadata.update(captured=True, windowFocus=focuses[0].strip(), displaySize=size.strip(),
                            imeInsets=sorted({line.strip() for line in windows.splitlines()
                                              if 'InsetsSource' in line and ' type=ime ' in line}))
            return root
        except Exception as exc:
            metadata.update(captured=False, error=str(exc))
            raise
        finally:
            metadata['endMs'] = (time.monotonic_ns() - start) // 1000000
            json.dump(metadata, manifest, indent=2)
            manifest.write('\n')
