import hashlib
import json
import subprocess
from pathlib import Path
import sys
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from PySide6.QtWidgets import QApplication, QAbstractSpinBox, QWidget
from qingjian.app import MODES, Window

import bootstrap
import startup_native
import startup_shared
from launcher import offline_cmd
from qingjian.core import format_media


@pytest.fixture
def offline_tree(tmp_path, monkeypatch):
    monkeypatch.setattr(startup_shared, 'component_locations', lambda project: pytest.fail('扫描了外部组件'))
    (tmp_path / 'cmd-package.json').write_text('{"schema_version":1,"mode":"offline"}', encoding='utf-8')
    for relative in ('Python/python.exe', 'Python/运行时来源.json', 'support/7zip/7z.exe',
                     'support/Ghostscript/bin/gswin64c.exe', 'support/OFD/runtime/bin/java.exe',
                     'support/OFD/bridge.jar', 'engines/LibreOffice/program/soffice.exe',
                     'engines/LibreOffice/program/soffice.bin', 'engines/LibreOffice/program/fundamental.ini',
                     'requirements.txt', 'runtime-sources.json', 'bootstrap.py', 'startup_native.py',
                     'startup_shared.py', 'native-sources.json'):
        file = tmp_path / relative
        file.parent.mkdir(exist_ok=True, parents=True)
        file.touch()
    return tmp_path


def test_offline_fast_path_without_wheels_or_probes(offline_tree, monkeypatch):
    project = offline_tree
    probe, verify = Mock(), Mock()
    monkeypatch.setattr(bootstrap, 'probe_python', probe)
    monkeypatch.setattr(startup_native, '_complete', verify)
    args = (project, project / 'Python/python.exe', project / 'runtime')
    ready = offline_cmd.fast_offline_environment(*args)
    env = ready['environment']
    assert ready['deferred'] and env['QINGJIAN_OFFLINE_VERIFY_DEFERRED'] == '1'
    assert env['QINGJIAN_BOOTSTRAP_READY'] == bootstrap.environment_stamp(project, sys.executable)
    assert Path(env['QINGJIAN_LIBREOFFICE']).is_file()
    assert set(json.loads(env['QINGJIAN_NATIVE_COMPONENTS'])) == {'7zip', 'Ghostscript', 'OFD'}
    (project / 'offline-manifest.json').write_text('{"schema_version":1}', encoding='utf-8')
    with pytest.raises(RuntimeError, match='清单'):
        offline_cmd.fast_offline_environment(*args)
    probe.assert_not_called()
    verify.assert_not_called()


@pytest.mark.parametrize('flag', ['--verify-all', '--check-only', '--prepare-only', 'missing', 'normal'])
def test_offline_diagnostic_routes(offline_tree, monkeypatch, flag):
    project = offline_tree
    monkeypatch.setattr(offline_cmd, 'PROJECT', project)
    monkeypatch.setattr(offline_cmd, 'os', SimpleNamespace(environ={}))
    monkeypatch.setattr(offline_cmd, 'sys', SimpleNamespace(executable=str(project / 'Python/python.exe')))
    main = Mock(return_value=0)
    monkeypatch.setitem(sys.modules, 'main', SimpleNamespace(run=main))
    prepare = Mock(return_value={'environment': {}})
    check = Mock(return_value={'ready': True})
    fast = Mock(wraps=offline_cmd.fast_offline_environment)
    monkeypatch.setattr(bootstrap, 'prepare_environment', prepare)
    monkeypatch.setattr(bootstrap, 'check_environment', check)
    monkeypatch.setattr(offline_cmd, 'fast_offline_environment', fast)
    if flag == 'missing':
        (project / 'support/OFD/bridge.jar').unlink()
    assert offline_cmd.run(['--no-ui'] + ([flag] if flag.startswith('--') else [])) == 0
    assert fast.call_count == main.call_count == int(flag in ('normal', 'missing'))
    assert check.call_count == int(flag == '--check-only')
    assert prepare.call_count == int(flag in ('missing', '--verify-all', '--prepare-only'))
    if prepare.called:
        assert prepare.call_args.kwargs['offline'] is True


def test_external_install_cannot_mask_a_broken_offline_component(offline_tree):
    with pytest.raises(RuntimeError, match='OFD'):
        offline_cmd._require_bundled_locations(offline_tree, None, {'OFD': offline_tree / 'external/OFD'})


def test_deferred_verification_blocks_damage_and_caches_success(offline_tree, monkeypatch):
    root = offline_tree / 'support/7zip'
    monkeypatch.setenv('QINGJIAN_NATIVE_COMPONENTS', json.dumps({'7zip': str(root)}))
    monkeypatch.setenv('QINGJIAN_OFFLINE_VERIFY_DEFERRED', '1')
    monkeypatch.setattr(format_media, '_VERIFIED_NATIVE_COMPONENTS', set())
    component = {'files': [{'file': '7z.exe', 'bytes': 4, 'sha256': hashlib.sha256(b'good').hexdigest()}]}
    (root / '7z.exe').write_bytes(b'junk')
    monkeypatch.setattr(startup_native, 'load_manifest', lambda project: {'components': {'7zip': component}})
    verify = Mock(wraps=startup_native._complete)
    monkeypatch.setattr(startup_native, '_complete', verify)
    with pytest.raises(RuntimeError, match='完整性校验失败.*--verify-all'):
        format_media.engine('7zip/7z.exe')
    verify.assert_called_once_with(root, component)
    (root / '7z.exe').write_bytes(b'good')
    assert format_media.engine('7zip/7z.exe') == format_media.engine('7zip/7z.exe') == root / '7z.exe'
    assert verify.call_count == 2


def test_offline_cmd_bytecode_and_launch_guidance():
    cmd = Path(offline_cmd.__file__).with_name('start_offline.cmd').read_text(encoding='utf-8')
    assert '-B' not in cmd and '"--verify-all" goto wait' in cmd
    assert '双击“启动青简工具箱.exe”' not in Path(bootstrap.__file__).read_text(encoding='utf-8')


def test_lightweight_imports_in_fresh_interpreter():
    script = """
import sys
import qingjian.feature_registry
import qingjian.app
assert not set(sys.modules).intersection('PIL bs4 docx lxml openpyxl requests'.split())
"""
    subprocess.run([sys.executable, '-c', script], check=True)


def test_common_wrapper_does_not_force_engine_migration(tmp_path):
    wrapper = tmp_path / '青简工具箱'
    home = wrapper / 'shared'
    engine = wrapper / 'existing/LibreOffice'
    project = wrapper / 'work/source'
    assert not startup_shared.needs_preservation(engine, project, home)
    assert startup_shared.needs_preservation(wrapper / '青简工具箱_v0.11.4/engines', project, home)


def test_lazy_home_and_panel_reuse(tmp_path, monkeypatch):
    restore = Window.restore_redaction_memory
    restored = []

    def record(window):
        restored.append(window)
        restore(window)

    monkeypatch.setattr(Window, 'restore_redaction_memory', record)
    window = Window(start_home=True, data_path=tmp_path / 'profile.json')
    try:
        window.show()
        QApplication.processEvents()
        assert window.content_stack.currentWidget() is window.home_page
        assert len(window.findChildren(QWidget)) <= 400
        assert 'excel_merge' in window.extra_panels
        assert not window._mode_panels and not restored
        assert window.settings.count() == len(MODES)
        window.switch_mode(2)
        convert = window.settings.currentWidget()
        assert window.engine_label and not restored
        merge = window.extra_panels['excel_merge']
        assert window.extra_panels.get('excel_merge') is merge
        assert window.extra_panels.get('unknown') is None
        assert window.settings.widget(MODES.index('excel_merge')) is merge
        official = window.official_panel
        assert window.settings.currentWidget() is convert
        assert window.f_size.buttonSymbols() == QAbstractSpinBox.ButtonSymbols.PlusMinus
        assert window.w_images and window.i_mode
        with pytest.raises(AttributeError):
            _ = window.f_nonexistent
        for index, mode in enumerate(MODES):
            window.switch_mode(index)
            assert window.settings.currentWidget() is window.ensure_mode_panel(mode)
        window.switch_mode(2)
        assert window.settings.currentWidget() is convert
        assert window.official_panel is official and restored == [window]
    finally:
        window.close()
        window.deleteLater()


def test_pruned_manifest_matches_fast_check(offline_tree):
    from build_cmd import prune_native_bundle

    prune_native_bundle(offline_tree, version='1.0')
    assert offline_cmd.fast_offline_environment(
        offline_tree, offline_tree / 'Python/python.exe', offline_tree / 'runtime'
    )['deferred']


def test_source_and_full_release_filters(tmp_path):
    from package_source import source_files
    from build_cmd import should_include_in_full

    for folder in ('pytest-cache-files-abc', 'pytest-of-user', '.phase-tmp', '.pytest_search_tmp',
                   'nested/tmp__abc', 'tests', 'macos_build', 'qingjian'):
        (tmp_path / folder).mkdir(parents=True)
        (tmp_path / folder / 'file.py').touch()
    files = {file.relative_to(tmp_path).as_posix() for file in source_files(tmp_path)}
    assert files == {'tests/file.py', 'macos_build/file.py', 'qingjian/file.py'}
    assert {file for file in files if should_include_in_full(file)} == {'qingjian/file.py'}
    for file in ('AGENTS.md', 'SPEC.md', '开发说明.txt', 'bootstrap-wheels.json',
                 'bootstrap_wheels/example.whl', 'requirements-lock.txt', 'build_cmd.py'):
        assert not should_include_in_full(file)
    for file in ('使用说明.txt', '转换格式说明.txt', '第三方组件说明.txt', 'LICENSE.txt',
                 'licenses/notice.txt', 'bootstrap.py', 'runtime-sources.json'):
        assert should_include_in_full(file)


def test_pyside_runtime_selection():
    from build_cmd import should_copy_site_file

    for distribution in ('PySide6', 'PySide6_Essentials'):
        for file in ('Qt6Widgets.dll', 'QtSvg.pyd', 'QtWidgets.pyd', 'pyside6.abi3.dll',
                     'plugins/platforms/qwindows.dll', 'plugins/imageformats/qsvg.dll',
                     'translations/qtbase_zh_CN.qm', 'translations/qt_zh_TW.qm', 'translations/qt_en.qm'):
            assert should_copy_site_file(distribution, Path('PySide6') / file)
        for file in ('Qt6Qml.dll', 'QtDesigner.pyd', 'Qt6Quick.dll', 'opengl32sw.dll', 'qmlls.exe',
                     'qml/qmldir', 'plugins/designer/example.dll', 'translations/qtbase_de.qm'):
            assert not should_copy_site_file(distribution, Path('PySide6') / file)
    assert should_copy_site_file('other', Path('other/qml/example.dll'))
    assert not should_copy_site_file('other', Path('other/example.pyc'))


def test_prune_native_bundle_and_archive(tmp_path):
    import zipfile
    from build_cmd import prune_native_bundle

    program = tmp_path / 'program'
    office = 'engines/LibreOffice/'
    sources = ['support/OFD/sources/java.zip', 'support/Ghostscript/sources/gs.tar.gz']
    keep = ['support/OFD/bridge.jar', 'support/Ghostscript/licenses/notice',
            office + 'share/extensions/dict-en-US/data', office + 'share/extensions/dict-zh/data',
            office + 'share/extensions/other/data', office + 'share/config/images_colibre.zip']
    remove = sources + [office + path for path in ('share/extensions/dict-fr/data', 'help/help.txt',
                                                   'readmes/text', 'share/config/images_breeze.zip')]
    for name in keep + remove:
        path = program / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(name.encode())
    summary = prune_native_bundle(program, source_archive_dir=tmp_path / 'release', version='1.0')
    assert summary['before_bytes'] > summary['after_bytes']
    assert all((program / name).is_file() for name in keep)
    assert all(not (program / name).exists() for name in remove)
    archive = tmp_path / 'release/QingjianToolbox-v1.0-Upstream-Sources.zip'
    with zipfile.ZipFile(archive) as zf:
        assert {name: zf.read(name) for name in zf.namelist()} == {name: name.encode() for name in sources}
    digest = hashlib.sha256(archive.read_bytes()).hexdigest()
    assert summary['source_archive']['sha256'] == digest
    assert digest in (program / 'licenses/上游源码说明.txt').read_text(encoding='utf-8')
    manifest = json.loads((program / 'offline-manifest.json').read_text(encoding='utf-8'))
    assert manifest['schema_version'] == 1 and manifest['version'] == '1.0'
    assert manifest['pruned_summary'] == summary
    assert 'support/OFD/bridge.jar' in manifest['critical_paths']
    assert manifest['built_at']
