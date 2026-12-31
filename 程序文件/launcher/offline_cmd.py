"""Offline source entry: validate bundled components, then run the app normally."""
from __future__ import annotations

import argparse
import ctypes
import json
import os
from pathlib import Path
import sys
import traceback

PROJECT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT))


def _offline_marker(project):
    marker = json.loads((project / 'cmd-package.json').read_text(encoding='utf-8'))
    if not isinstance(marker, dict) or marker.get('schema_version') != 1 or marker.get('mode') != 'offline':
        raise RuntimeError('完整CMD包标记无效，请完整解压后重试。')
    return marker


def fast_offline_environment(project, python, home):
    """Check bundled entry points without executing Python or hashing payloads."""
    from bootstrap import environment_stamp
    from startup_engine import find_engine

    project, home = Path(project).resolve(), Path(home).absolute()
    marker = _offline_marker(project)
    if Path(python).resolve() != project / 'Python/python.exe':
        raise RuntimeError('完整CMD包必须使用包内Python解释器。')
    required = {'Python/python.exe', 'Python/运行时来源.json',
                'support/7zip/7z.exe', 'support/Ghostscript/bin/gswin64c.exe',
                'support/OFD/runtime/bin/java.exe', 'support/OFD/bridge.jar'}
    manifest_path = project / 'offline-manifest.json'
    if manifest_path.exists():
        manifest = json.loads(manifest_path.read_text(encoding='utf-8'))
        if not isinstance(manifest, dict):
            raise RuntimeError('离线包关键文件清单无效。')
        paths = manifest.get('critical_paths')
        if (manifest.get('schema_version') != 1 or not isinstance(manifest.get('pruned_summary'), dict)
                or not all(isinstance(manifest.get(k), str) and manifest[k] for k in ('version', 'built_at'))
                or marker.get('version', manifest['version']) != manifest['version']
                or not isinstance(paths, list) or not all(isinstance(p, str) for p in paths)
                or not required.issubset(paths)
                or not any(f'engines/LibreOffice/program/{name}' in paths for name in ('soffice.exe', 'soffice.com'))):
            raise RuntimeError('离线包关键文件清单无效。')
        required.update(paths)
    for relative in sorted(required):
        path = Path(relative)
        if path.anchor or '..' in path.parts or not (project / path).is_file():
            raise RuntimeError('离线包关键文件缺失或路径无效：' + relative)
    engine = find_engine(project, home)
    if engine is None or not engine.is_relative_to(project / 'engines'):
        raise RuntimeError('未找到包内 LibreOffice。')
    launcher = next(engine / 'program' / name for name in ('soffice.com', 'soffice.exe')
                    if (engine / 'program' / name).is_file())
    roots = {name: str(project / 'support' / name) for name in ('7zip', 'Ghostscript', 'OFD')}
    temp = home / 'temp'
    temp.mkdir(parents=True, exist_ok=True)
    environment = {
        'QINGJIAN_OFFLINE_VERIFY_DEFERRED': '1',
        'QINGJIAN_LIBREOFFICE': str(launcher),
        'QINGJIAN_NATIVE_COMPONENTS': json.dumps(roots, ensure_ascii=False),
        'QINGJIAN_BOOTSTRAP_READY': environment_stamp(project, sys.executable),
        'QINGJIAN_RUNTIME_HOME': str(home),
        'TEMP': str(temp), 'TMP': str(temp), 'TMPDIR': str(temp),
    }
    return {'environment': environment, 'engine': str(engine), 'native_components': roots, 'deferred': True}


def _require_bundled_locations(project, engine, components):
    # Source setup can also discover neighboring installations. They cannot
    # vouch for the integrity of a damaged copy inside this offline package.
    if engine and not Path(engine).resolve().is_relative_to(project / 'engines'):
        raise RuntimeError('包内 LibreOffice 不完整，请重新解压完整运行包。')
    for name, root in components.items():
        if Path(root).resolve() != project / 'support' / name:
            raise RuntimeError(f'包内 {name} 组件完整性校验失败，请重新解压完整运行包。')


def run(argv=None):
    arguments = list(sys.argv[1:] if argv is None else argv)
    parser = argparse.ArgumentParser(description='青简完整CMD包离线启动')
    parser.add_argument('--check-only', action='store_true')
    parser.add_argument('--prepare-only', action='store_true')
    parser.add_argument('--verify-all', action='store_true')
    parser.add_argument('--no-ui', action='store_true')
    options, app_arguments = parser.parse_known_args(arguments)
    if app_arguments[:1] == ['--']:
        app_arguments = app_arguments[1:]
    log = None
    try:
        _offline_marker(PROJECT)
        bundled = PROJECT / 'Python/python.exe'
        allowed = (bundled, PROJECT / 'Python/pythonw.exe')
        if not bundled.is_file() or not any(p.is_file() and Path(sys.executable).samefile(p) for p in allowed):
            raise RuntimeError('完整CMD包必须使用包内Python解释器。请使用根目录CMD启动。')
        home = PROJECT / 'runtime'
        (home / 'logs').mkdir(parents=True, exist_ok=True)
        for key in ('PYTHONHOME', 'PYTHONPATH', 'QINGJIAN_BOOTSTRAP_READY',
                    'QINGJIAN_LIBREOFFICE', 'QINGJIAN_NATIVE_COMPONENTS', 'QINGJIAN_NATIVE_ROOTS',
                    'QINGJIAN_OFFLINE_VERIFY_DEFERRED', 'QT_PLUGIN_PATH', 'QT_QPA_PLATFORM_PLUGIN_PATH'):
            os.environ.pop(key, None)
        os.environ['QINGJIAN_RUNTIME_HOME'] = str(home)
        from bootstrap import check_environment, prepare_environment
        if options.check_only:
            checked = check_environment(PROJECT, python=bundled, home=home)
            if checked['ready']:
                _require_bundled_locations(PROJECT, checked.get('engine'), checked.get('native_components', {}))
            print(json.dumps({'event': 'check', 'mode': 'offline-cmd', **checked}, ensure_ascii=False), flush=True)
            return 0 if checked['ready'] else 1
        import datetime
        name = 'cmd-startup-' + datetime.datetime.now().strftime('%Y%m%d-%H%M%S-%f') + '.jsonl'
        log = home / 'logs' / name
        def emit(value):
            with log.open('a', encoding='utf-8') as stream:
                stream.write(json.dumps(value, ensure_ascii=False) + '\n')
        ready = None
        if not (options.prepare_only or options.verify_all):
            try:
                ready = fast_offline_environment(PROJECT, bundled, home)
            except Exception as error:
                emit({'event': 'fast-check-fallback', 'message': str(error)})
        if ready is None:
            ready = prepare_environment(PROJECT, python=bundled, home=home, emit=emit, offline=True)
            env = ready['environment']
            _require_bundled_locations(PROJECT, env.get('QINGJIAN_LIBREOFFICE'),
                                       json.loads(env.get('QINGJIAN_NATIVE_COMPONENTS', '{}')))
            # The probes use console Python, but the GUI stays in pythonw.
            from bootstrap import environment_stamp
            ready['environment']['QINGJIAN_BOOTSTRAP_READY'] = environment_stamp(PROJECT, sys.executable)
        os.environ.update(ready['environment'])
        if options.verify_all:
            print('完整运行包组件校验通过。', flush=True)
            return 0
        if options.prepare_only:
            return 0
        sys.argv = [str(PROJECT / 'main.py'), *app_arguments]
        import main
        code = main.run()
        emit({'event': 'exit', 'code': code})
        return code
    except Exception as error:
        detail = traceback.format_exc()
        if log:
            try:
                with log.open('a', encoding='utf-8') as stream:
                    stream.write(json.dumps({'event': 'error', 'detail': detail}, ensure_ascii=False) + '\n')
            except OSError:
                pass
        message = 'CMD完整包启动失败：' + str(error)
        if log:
            message += '\n日志：' + str(log)
        if options.no_ui or options.check_only or options.verify_all:
            print(json.dumps({'event': 'error', 'message': message}, ensure_ascii=False), flush=True)
        elif sys.platform == 'win32':
            ctypes.windll.user32.MessageBoxW(None, message, '青简工具箱CMD启动诊断', 0x10)
        return 2


if __name__ == '__main__':
    raise SystemExit(run())
