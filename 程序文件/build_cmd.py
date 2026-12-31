"""Build a complete offline CMD/source distribution using an existing Python."""
from __future__ import annotations

import argparse
import compileall
from datetime import datetime, timezone
import hashlib
import importlib.metadata as metadata
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import subprocess
import sys
import zipfile

from packaging.markers import default_environment
from packaging.requirements import Requirement
from packaging.utils import canonicalize_name

from build import verify_source_startup
from bootstrap import filesystem_path

PROJECT = Path(__file__).resolve().parent
ROOT_ENTRIES = {'启动青简工具箱.cmd', '使用说明.txt', '程序文件'}
FULL_PACKAGE_EXCLUDED_TOP = {
    'tests', 'macos_build', '开发说明.txt', '测试说明.txt', '更新说明.txt',
    'AGENTS.md', 'SPEC.md', 'CHANGELOG.md', 'bootstrap_wheels', 'bootstrap-wheels.json',
    'sync_macos_source.py', 'build.py', 'build_cmd.py', 'build_macos.py', 'package_source.py',
    'package_macos.py', 'requirements-build.txt', 'requirements-lock.txt',
}
QT_MODULES = {'core', 'gui', 'widgets', 'network', 'svg', 'svgwidgets', 'printsupport'}
QT_PLUGINS = {'platforms', 'styles', 'imageformats', 'iconengines', 'tls'}
CRITICAL_PATHS = (
    'Python/python.exe', 'Python/运行时来源.json', 'engines/LibreOffice/program/soffice.exe',
    'support/7zip/7z.exe', 'support/Ghostscript/bin/gswin64c.exe',
    'support/OFD/runtime/bin/java.exe', 'support/OFD/bridge.jar',
)


def should_include_in_full(relative):
    relative = Path(relative)
    return relative.parts[0] not in FULL_PACKAGE_EXCLUDED_TOP and relative.suffix.lower() != '.exe'


def should_copy_site_file(dist_name: str, relative: Path) -> bool:
    relative = Path(relative)
    if relative.suffix.lower() in {'.pyc', '.pyo'}:
        return False
    if canonicalize_name(dist_name) not in {'pyside6', 'pyside6-essentials'}:
        return True
    parts = relative.as_posix().casefold().split('/')
    if parts[0] == 'pyside6':
        parts = parts[1:]
    if not parts:
        return False
    if parts[0] in {'include', 'qml', 'metatypes', 'glue', 'scripts', 'typesystems'}:
        return False
    if parts[0] == 'plugins':
        return len(parts) >= 3 and parts[1] in QT_PLUGINS
    name = parts[-1]
    if parts[0] == 'translations':
        return name.startswith('qt') and name.endswith(('_zh_cn.qm', '_zh_tw.qm', '_en.qm'))
    if name.endswith(('.exe', '.lib', '.pyi')) or name == 'opengl32sw.dll' or name.startswith('pyside6qml'):
        return False
    if name.startswith('qt6') and name.endswith('.dll'):
        return name[3:-4] in QT_MODULES
    if name.startswith('qt') and name.endswith('.pyd'):
        return name[2:].split('.')[0] in QT_MODULES
    # Preserve the binding runtime itself, support modules, CRT and wheel notices.
    return True


def digest(path):
    h = hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda: stream.read(4 * 1024 * 1024), b''):
            h.update(block)
    return h.hexdigest()


def build_metadata(project: Path, version: str, mode: str) -> dict:
    """Identify this build and fingerprint its dependency manifests without host paths."""
    project = Path(project)
    commit = ''
    if (project / '.git').exists():
        try:
            result = subprocess.run(
                ['git', '--git-dir=.git', 'rev-parse', '--verify', 'HEAD'],
                cwd=project, capture_output=True, check=True, timeout=5,
            )
            candidate = result.stdout.strip()
            if re.fullmatch(rb'[0-9a-f]{40}(?:[0-9a-f]{24})?', candidate):
                commit = candidate.decode('ascii')
        except (OSError, subprocess.SubprocessError):
            pass  # Source snapshots and builders without Git still get a unique ID.
    now = datetime.now(timezone.utc)
    components = {}
    for name in ('requirements.txt', 'runtime-sources.json', 'native-sources.json', 'bootstrap-wheels.json'):
        path = project / name
        if path.is_file():
            components[name] = {'sha256': digest(path)}
    return {
        'schema_version': 1, 'version': version, 'mode': mode,
        'build_id': f'{now:%Y%m%dT%H%M%S%fZ}-{commit[:12] or secrets.token_hex(6)}',
        'git_commit': commit, 'built_at_utc': now.isoformat(), 'components': components,
    }


def runtime_dependencies(project):
    """Keep installed direct/transitive requirements, excluding build tooling."""
    pending = [(Requirement(line), frozenset()) for line in (project / 'requirements.txt').read_text(encoding='utf-8').splitlines()
               if line.strip() and not line.lstrip().startswith('#')]
    selected, expanded = {}, set()
    while pending:
        req, parent_extras = pending.pop()
        contexts = parent_extras or {''}
        if req.marker and not any(req.marker.evaluate({**default_environment(), 'extra': extra}) for extra in contexts):
            continue
        name = canonicalize_name(req.name)
        dist = selected.setdefault(name, metadata.distribution(name))
        if req.specifier and not req.specifier.contains(dist.version, prereleases=True):
            raise RuntimeError(f'Build environment does not satisfy {req}: {dist.version}')
        key = name, frozenset(req.extras)
        if key in expanded:
            continue
        expanded.add(key)
        pending += [(Requirement(child), req.extras) for child in dist.requires or []]
    return selected


def copy_runtime(project, target):
    base = Path(sys.base_prefix).resolve()
    target.mkdir(exist_ok=True)
    def copy_file(src, dst):
        return shutil.copy2(filesystem_path(Path(src).absolute()), filesystem_path(Path(dst).absolute()))
    for item in base.iterdir():
        if item.is_file() and (item.suffix.lower() in {'.exe', '.dll'} or item.name == 'LICENSE.txt'):
            copy_file(item, target / item.name)
    for name in ('DLLs', 'Lib'):
        def ignore(directory, names):
            omitted = {'__pycache__'}
            normal = str(directory)
            if normal.startswith('\\\\?\\'):
                normal = normal[4:]
            if Path(normal).resolve() == (base / 'Lib').resolve():
                omitted |= {'site-packages', 'test', 'tests', 'idlelib', 'ensurepip', 'tkinter'}
            return omitted.intersection(names) | {n for n in names if n.endswith(('.pyc', '.pyo'))}
        shutil.copytree(filesystem_path(base / name), filesystem_path(target / name), ignore=ignore,
                        copy_function=copy_file, dirs_exist_ok=True)
    site = target / 'Lib/site-packages'
    site.mkdir()
    distributions = runtime_dependencies(project)
    records = []
    for name, dist in sorted(distributions.items()):
        source_site = Path(dist.locate_file('')).resolve()
        copied = 0
        for relative in dist.files or []:
            if not should_copy_site_file(name, relative):
                continue
            src = Path(dist.locate_file(relative)).resolve()
            if not src.is_file():
                continue
            if not src.is_relative_to(source_site):
                # Installed console entry points are unnecessary for importing
                # libraries; no external build-machine wrappers are copied.
                continue
            out = site / src.relative_to(source_site)
            os.makedirs(filesystem_path(out.parent), exist_ok=True)
            copy_file(src, out)
            copied += 1
        records.append({'name': name, 'version': dist.version, 'files': copied})
    if not (target / 'python.exe').is_file() or not (target / 'pythonw.exe').is_file():
        raise RuntimeError('The Python base does not contain both Windows interpreters')
    # Resolve imports entirely within this folder even when a user's machine
    # has PYTHONPATH, user-site packages or a different Python installation.
    (target / 'python312._pth').write_text('.\nLib\nDLLs\nLib/site-packages\n', encoding='utf-8')
    return {'version': sys.version, 'origin': 'local-compatible-python', 'packages': records,
            'python_sha256': digest(target / 'python.exe'), 'pythonw_sha256': digest(target / 'pythonw.exe'),
            'dll_sha256': digest(target / 'python312.dll')}


def export_runtime_licenses(project, program):
    """Record the libraries actually copied, rather than a prior release's set."""
    licenses = program / 'licenses'
    licenses.mkdir(exist_ok=True)
    for source, relative in (
        (project / '第三方组件说明.txt', Path('第三方组件说明.txt')),
        (project / '排版引擎来源.json', Path('排版引擎来源.json')),
        (Path(sys.base_prefix) / 'LICENSE.txt', Path('Python-LICENSE.txt')),
    ):
        if source.is_file():
            target = licenses / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, target)
    inventory = []
    for name, dist in sorted(runtime_dependencies(project).items()):
        inventory.append({'name': dist.metadata['Name'], 'version': dist.version,
                          'home': dist.metadata.get('Home-page', ''),
                          'project_urls': dist.metadata.get_all('Project-URL', [])})
        source_site = Path(dist.locate_file('')).resolve()
        for relative in dist.files or []:
            relative = Path(str(relative))
            if relative.is_absolute() or '..' in relative.parts:
                continue
            text = relative.as_posix().lower()
            if not (('/licenses/' in text) or
                    ('.dist-info/' in text and any(word in relative.name.lower()
                     for word in ('license', 'licence', 'copying', 'copyright', 'notice'))) or
                    (name == 'reportlab' and any(word in relative.name.lower()
                     for word in ('license', 'copying', 'copyright')))):
                continue
            source = Path(dist.locate_file(relative)).resolve()
            if not source.is_relative_to(source_site) or not source.is_file():
                continue
            target = licenses / name / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, target)
    (licenses / '组件版本.json').write_text(json.dumps(inventory, ensure_ascii=False, indent=2), encoding='utf-8')
    return inventory


def _verify_upstream_sources(native_bundle):
    """Reject incomplete inputs, including a previously pruned release."""
    support = native_bundle / 'support'
    rows = json.loads((support / 'component-checksums.json').read_text(encoding='utf-8-sig'))['files']
    for name in ('OFD', 'Ghostscript'):
        sources = [row for row in rows if row['file'].startswith(f'{name}/sources/')]
        if not sources:
            raise RuntimeError(f'{name} 缺少上游源码校验记录。')
        for row in sources:
            path = (support / row['file']).resolve()
            if (not path.is_relative_to(support / name / 'sources') or not path.is_file()
                    or path.stat().st_size != row['bytes'] or digest(path) != row['sha256']):
                raise RuntimeError(f"上游源码缺失或校验失败：{row['file']}")


def _archive_sources(program, folders, destination, version):
    destination = Path(destination).resolve()
    if destination.is_relative_to(program) or Path(version).name != version:
        raise ValueError('上游源码归档必须使用有效版本号，并保存在程序文件目录外。')
    destination.mkdir(parents=True, exist_ok=True)
    path = destination / f'QingjianToolbox-v{version}-Upstream-Sources.zip'
    with zipfile.ZipFile(path, 'x', compression=zipfile.ZIP_DEFLATED) as archive:
        for folder in folders:
            for item in sorted(folder.rglob('*')):
                if item.is_file():
                    archive.write(item, item.relative_to(program).as_posix())
    with zipfile.ZipFile(path) as archive:
        if archive.testzip() is not None:
            raise RuntimeError('上游源码归档未通过校验。')
    sha256 = digest(path)
    licenses = program / 'licenses'
    licenses.mkdir(exist_ok=True)
    (licenses / '上游源码说明.txt').write_text(
        f'请从青简工具箱 v{version} 的同一 GitHub Release 获取对应的上游源码归档。\n'
        f'文件名：{path.name}\nSHA-256：{sha256}\n'
        f'在下载目录运行 PowerShell 命令 Get-FileHash -Algorithm SHA256 "{path.name}"，'
        '逐位核对 Hash 后解压。归档保留各组件在 support 下的原始源码路径。\n'
        '原组件说明及 support/component-checksums.json 中的 OFD/sources 和 Ghostscript/sources '
        '现位于此独立归档内，单项校验值仍以该清单为准。\n'
        '运行和转换均无需下载此归档。再分发时请一并提供对应源码与许可材料。\n',
        encoding='utf-8')
    return {'name': path.name, 'sha256': sha256, 'bytes': path.stat().st_size}


def prune_native_bundle(program: Path, *, source_archive_dir: Path | None = None, version: str = '') -> dict:
    """Prune only a staged copy, archiving upstream sources before removing them."""
    program = Path(program).resolve()

    def size():
        # Count native payload only, excluding generated notices and manifest.
        return sum(item.stat().st_size for root in ('support', 'engines')
                   for item in (program / root).rglob('*') if item.is_file())

    before = size()
    sources = [program / 'support' / name / 'sources' for name in ('OFD', 'Ghostscript')]
    removed = [folder for folder in sources if folder.is_dir()]
    archive = None
    if removed:
        archive = _archive_sources(program, removed, source_archive_dir or program.parent, version)
    office = program / 'engines/LibreOffice'
    removed.extend(path for path in (office / 'share/extensions').glob('dict-*')
                   if path.is_dir() and not path.name.lower().startswith(('dict-en', 'dict-zh')))
    removed.extend(path for path in (office / 'share/config').glob('images_*.zip')
                   if path.is_file() and path.name.lower() != 'images_colibre.zip')
    removed.extend(office / name for name in ('help', 'readmes') if (office / name).is_dir())
    for path in removed:
        if path.is_dir():
            shutil.rmtree(path)
        else:
            path.unlink()
    summary = {'before_bytes': before, 'after_bytes': size(),
               'removed': [path.relative_to(program).as_posix() for path in removed],
               'source_archive': archive}
    manifest = {'schema_version': 1, 'version': version, 'built_at': datetime.now(timezone.utc).isoformat(),
                'pruned_summary': summary, 'critical_paths': CRITICAL_PATHS}
    (program / 'offline-manifest.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2),
                                                   encoding='utf-8')
    return summary


def build(output, native_bundle, project=PROJECT, *, source_archive_dir=None):
    from package_source import source_files

    project, output, native_bundle = Path(project).resolve(), Path(output).resolve(), Path(native_bundle).resolve()
    if sys.platform != 'win32' or sys.version_info[:2] != (3, 12):
        raise RuntimeError('Build this CMD runtime with the verified Windows Python 3.12 build environment')
    verify_source_startup(project, require_exe=False)
    from qingjian import __version__
    bundle = output / ('青简工具箱_v' + __version__)
    if source_archive_dir and Path(source_archive_dir).resolve().is_relative_to(bundle):
        raise ValueError('上游源码归档目录应在完整运行包之外。')
    if bundle.exists():
        raise FileExistsError('Keep prior releases; choose a fresh output directory: ' + str(bundle))
    for relative in ('engines/LibreOffice/program/soffice.exe', 'support/component-checksums.json', 'licenses/组件版本.json'):
        if not (native_bundle / relative).is_file():
            raise RuntimeError('Verified native bundle is incomplete: ' + relative)
    _verify_upstream_sources(native_bundle)
    program = bundle / '程序文件'
    program.mkdir(parents=True)
    for src in source_files(project):
        relative = src.relative_to(project)
        if not should_include_in_full(relative) or relative.parts[0] == 'support':
            continue
        target = program / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, target)
    for name in ('engines', 'support', 'licenses'):
        shutil.copytree(native_bundle / name, program / name, dirs_exist_ok=True)
    runtime = copy_runtime(project, program / 'Python')
    export_runtime_licenses(project, program)
    (program / 'cmd-package.json').write_text(json.dumps({'schema_version': 1, 'mode': 'offline', 'version': __version__}, ensure_ascii=False), encoding='utf-8')
    (program / 'Python/运行时来源.json').write_text(json.dumps(runtime, ensure_ascii=False, indent=2), encoding='utf-8')
    for name in ('qingjian', 'launcher'):
        if not compileall.compile_dir(program / name, quiet=1, force=False, stripdir=str(program)):
            raise RuntimeError('预编译失败：' + name)
    for relative in CRITICAL_PATHS:
        if not (program / relative).is_file():
            raise RuntimeError('完整运行包缺少关键文件：' + relative)
    summary = prune_native_bundle(program, source_archive_dir=source_archive_dir or output, version=__version__)
    info = build_metadata(project, __version__, 'offline')
    info['components']['python'] = {'version': sys.version.split()[0], 'sha256': digest(program / 'Python/python.exe')}
    for name in ('licenses/组件版本.json', 'support/component-checksums.json', 'offline-manifest.json'):
        info['components'][name] = {'sha256': digest(program / name)}
    (program / 'build-metadata.json').write_text(json.dumps(info, ensure_ascii=False, indent=2), encoding='utf-8')
    shutil.copy2(project / 'launcher/start_offline.cmd', bundle / '启动青简工具箱.cmd')
    shutil.copy2(project / '使用说明.txt', bundle / '使用说明.txt')
    if {p.name for p in bundle.iterdir()} != ROOT_ENTRIES:
        raise RuntimeError('The CMD release root must contain exactly three entries')
    return {'folder': str(bundle), 'mode': 'offline-cmd', 'version': __version__, 'runtime': runtime,
            'root_entries': sorted(ROOT_ENTRIES), 'pruned_summary': summary}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', required=True, type=Path)
    parser.add_argument('--native-bundle', required=True, type=Path)
    parser.add_argument('--source-archive-dir', type=Path)
    args = parser.parse_args()
    print(json.dumps(build(args.output, args.native_bundle, source_archive_dir=args.source_archive_dir),
                     ensure_ascii=False, indent=2))
