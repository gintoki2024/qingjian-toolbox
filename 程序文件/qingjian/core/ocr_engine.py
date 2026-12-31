"""Optional lightweight offline OCR plugin layer.

Zero mandatory dependencies and zero network uploads:
1. Optional ONNX plugin: ``rapidocr_onnxruntime`` (if user installs it).
2. Windows 10/11 built-in offline OCR: ``Windows.Media.Ocr`` via PowerShell.
3. macOS 14.4+ built-in offline OCR: Apple Vision ``VNRecognizeTextRequest`` via Swift.
"""
from __future__ import annotations

import base64
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from functools import lru_cache
from pathlib import Path
from typing import Callable

from ..platform_support import user_cache_dir
from .common import PDFIUM_LOCK, ensure_cancel
from .conversion import _pdf_session, _render_page, _terminate_process_tree

IMAGE_OCR_EXTENSIONS = frozenset({".png", ".jpg", ".jpeg", ".bmp", ".tif", ".tiff", ".webp"})
_RAPIDOCR_ENGINE = None

_WINRT_OCR_SCRIPT = r"""
$ErrorActionPreference = 'Stop'
$ImagePath = $env:QINGJIAN_OCR_IMAGE
$Lang = $env:QINGJIAN_OCR_LANG
Add-Type -AssemblyName System.Runtime.WindowsRuntime
[void][Windows.Storage.StorageFile, Windows.Storage, ContentType=WindowsRuntime]
[void][Windows.Graphics.Imaging.BitmapDecoder, Windows.Graphics.Imaging, ContentType=WindowsRuntime]
[void][Windows.Media.Ocr.OcrEngine, Windows.Foundation, ContentType=WindowsRuntime]
[void][Windows.Globalization.Language, Windows.Globalization, ContentType=WindowsRuntime]

$asTaskGeneric = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
    $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1'
})[0]

function Await-WinRT($op, $resultType) {
    $task = $asTaskGeneric.MakeGenericMethod($resultType).Invoke($null, @($op))
    $task.Wait() | Out-Null
    return $task.Result
}

$engine = $null
if ($Lang) {
    $language = [Windows.Globalization.Language]::new($Lang)
    if ([Windows.Media.Ocr.OcrEngine]::IsLanguageSupported($language)) {
        $engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromLanguage($language)
    }
}
if ($null -eq $engine) {
    $engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages()
}
if ($null -eq $engine) {
    throw 'Windows 离线 OCR 语言包未安装。'
}
[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false)
function Read-OcrImage($path) {
    $file = Await-WinRT ([Windows.Storage.StorageFile]::GetFileFromPathAsync($path)) ([Windows.Storage.StorageFile])
    $stream = Await-WinRT ($file.OpenAsync([Windows.Storage.FileAccessMode]::Read)) ([Windows.Storage.Streams.IRandomAccessStream])
    try {
        $decoder = Await-WinRT ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder])
        $bitmap = Await-WinRT ($decoder.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])
        try {
            $result = Await-WinRT ($engine.RecognizeAsync($bitmap)) ([Windows.Media.Ocr.OcrResult])
            return (@($result.Lines | ForEach-Object { $_.Text }) -join "`n")
        } finally { $bitmap.Dispose() }
    } finally { $stream.Dispose() }
}
if ($ImagePath) {
    Write-Output (Read-OcrImage $ImagePath)
} else {
    $paths = ConvertFrom-Json -InputObject ([Console]::ReadLine())
    $texts = @(foreach ($path in $paths) { Read-OcrImage $path })
    Write-Output (ConvertTo-Json -Compress -InputObject $texts)
}
"""

_WINRT_PROBE = r"""
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Runtime.WindowsRuntime
[void][Windows.Media.Ocr.OcrEngine, Windows.Foundation, ContentType=WindowsRuntime]
[void][Windows.Globalization.Language, Windows.Globalization, ContentType=WindowsRuntime]
$lang = [Windows.Globalization.Language]::new('zh-Hans-CN')
if (-not [Windows.Media.Ocr.OcrEngine]::IsLanguageSupported($lang)) { exit 1 }
if ($null -eq [Windows.Media.Ocr.OcrEngine]::TryCreateFromLanguage($lang)) { exit 1 }
exit 0
"""


_MACOS_VISION_SCRIPT = r"""
import Foundation
import Vision
import AppKit

let args = CommandLine.arguments
guard args.count >= 2 else { exit(2) }
let path = args[1]
guard let image = NSImage(contentsOfFile: path),
      let cgImage = image.cgImage(forProposedRect: nil, context: nil, hints: nil) else {
    fputs("无法读取图像\n", stderr)
    exit(3)
}
let request = VNRecognizeTextRequest()
request.recognitionLevel = .accurate
request.usesLanguageCorrection = true
request.recognitionLanguages = ["zh-Hans", "zh-Hant", "en-US"]
let handler = VNImageRequestHandler(cgImage: cgImage, options: [:])
try handler.perform([request])
let lines = (request.results ?? []).compactMap { $0.topCandidates(1).first?.string }
print(lines.joined(separator: "\n"))
"""


class OcrUnavailableError(RuntimeError):
    """Raised when no offline OCR backend is installed or ready."""


def _has_rapidocr() -> bool:
    return (
        importlib.util.find_spec("rapidocr_onnxruntime") is not None
        or importlib.util.find_spec("rapidocr") is not None
    )


def _has_winrt_ocr() -> bool:
    shell = shutil.which("powershell.exe") if sys.platform == "win32" else None
    return bool(shell and _probe_winrt_ocr(shell))


@lru_cache(maxsize=1)
def _probe_winrt_ocr(shell: str) -> bool:
    try:
        result = subprocess.run(
            [shell, "-NoProfile", "-NonInteractive", "-Command", _WINRT_PROBE],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=5,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        return result.returncode == 0
    except (OSError, subprocess.SubprocessError):
        return False


def _has_macos_vision() -> bool:
    return sys.platform == "darwin" and shutil.which("swift") is not None


def detect_ocr_backends() -> list[str]:
    """Return available offline OCR backends ordered by priority."""
    found: list[str] = []
    if _has_rapidocr():
        found.append("rapidocr")
    if _has_winrt_ocr():
        found.append("winrt_ocr")
    if _has_macos_vision():
        found.append("macos_vision")
    return found


def ocr_status() -> dict:
    backends = detect_ocr_backends()
    return {
        "available": bool(backends),
        "preferred": backends[0] if backends else "",
        "backends": backends,
        "install_hint": "如需更高精度的离线中英文 OCR，可在当前 Python 环境安装可选插件：pip install rapidocr-onnxruntime",
    }


def _run_rapidocr(image_path: Path) -> str:
    global _RAPIDOCR_ENGINE
    if _RAPIDOCR_ENGINE is None:
        try:
            from rapidocr_onnxruntime import RapidOCR
        except ImportError:
            from rapidocr import RapidOCR
        _RAPIDOCR_ENGINE = RapidOCR()
    result, _ = _RAPIDOCR_ENGINE(str(image_path))
    if not result:
        return ""
    lines = []
    for item in result:
        if isinstance(item, (list, tuple)) and len(item) >= 2 and isinstance(item[1], str):
            text = item[1].strip()
            if text:
                lines.append(text)
    return "\n".join(lines)


def _private_ocr_temp_dir() -> Path:
    """Private 0700 OCR scratch dir with automatic stale-artifact sweep."""
    root = user_cache_dir() / "ocr-temp"
    root.mkdir(parents=True, exist_ok=True)
    if os.name != "nt":
        try:
            os.chmod(root, 0o700)
        except OSError:
            pass
    cutoff = time.time() - 3600
    try:
        for entry in root.iterdir():
            try:
                if entry.stat().st_mtime < cutoff:
                    if entry.is_dir() and not entry.is_symlink():
                        shutil.rmtree(entry, ignore_errors=True)
                    else:
                        entry.unlink(missing_ok=True)
            except OSError:
                pass
    except OSError:
        pass
    return root


def _winrt_command(lang: str):
    if sys.platform != "win32":
        raise OcrUnavailableError("当前系统不是 Windows，无法使用 Windows 原生离线 OCR。")
    encoded = base64.b64encode(_WINRT_OCR_SCRIPT.encode("utf-16-le")).decode("ascii")
    env = os.environ.copy()
    env.pop("QINGJIAN_OCR_IMAGE", None)
    env["QINGJIAN_OCR_LANG"] = str(lang or "")
    flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
    return ["powershell.exe", "-NoProfile", "-NonInteractive", "-EncodedCommand", encoded], env, flags


def _run_winrt_ocr_batch(image_paths: list[Path], lang: str = "zh-Hans-CN", timeout: int = 45,
                         cancel: Callable[[], bool] | None = None) -> list[str]:
    """Send an ASCII JSON manifest over stdin, never interpolate paths into code."""
    ensure_cancel(cancel)
    if not image_paths:
        return []
    command, env, flags = _winrt_command(lang)
    manifest = json.dumps([str(path.resolve()) for path in image_paths]) + "\n"
    deadline = time.monotonic() + timeout * len(image_paths)
    proc = subprocess.Popen(
        command, env=env, creationflags=flags, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
        stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace",
    )
    try:
        while True:
            ensure_cancel(cancel)
            if time.monotonic() >= deadline:
                raise OcrUnavailableError("Windows 离线 OCR 超时，请减少页数后重试。")
            try:
                stdout, stderr = proc.communicate(input=manifest, timeout=0.1)
                break
            except subprocess.TimeoutExpired:
                manifest = None  # communicate retries must not resend input
    except BaseException:
        _terminate_process_tree(proc)
        raise
    ensure_cancel(cancel)
    if proc.returncode:
        raise OcrUnavailableError("Windows 离线 OCR 调用失败：" + (stderr.strip() or f"退出码 {proc.returncode}"))
    try:
        texts = json.loads(stdout.lstrip("\ufeff"))
    except ValueError as exc:
        raise OcrUnavailableError("Windows 离线 OCR 返回内容无法解析。") from exc
    if not isinstance(texts, list) or len(texts) != len(image_paths) or not all(isinstance(t, str) for t in texts):
        raise OcrUnavailableError("Windows 离线 OCR 返回页数或格式异常。")
    return [text.strip() for text in texts]


def _run_winrt_ocr(image_path: Path, lang: str = "zh-Hans-CN", timeout: int = 45) -> str:
    command, env, flags = _winrt_command(lang)
    env["QINGJIAN_OCR_IMAGE"] = str(image_path.resolve())
    proc = subprocess.run(
        command,
        capture_output=True, text=True, encoding="utf-8", errors="replace",
        timeout=timeout, creationflags=flags, env=env,
    )
    if proc.returncode != 0:
        detail = (proc.stderr or proc.stdout or "").strip()
        raise OcrUnavailableError("Windows 离线 OCR 调用失败：" + (detail or f"退出码 {proc.returncode}"))
    return proc.stdout.strip()


def _run_macos_vision(image_path: Path, timeout: int = 45) -> str:
    if sys.platform != "darwin":
        raise OcrUnavailableError("当前系统不是 macOS，无法使用 Apple Vision 离线 OCR。")
    with tempfile.NamedTemporaryFile(mode="w", suffix=".swift", encoding="utf-8", delete=False) as script_file:
        script_file.write(_MACOS_VISION_SCRIPT)
        script_path = Path(script_file.name)
    try:
        proc = subprocess.run(
            ["swift", str(script_path), str(image_path.resolve())],
            capture_output=True, text=True, encoding="utf-8", errors="replace",
            timeout=timeout,
        )
        if proc.returncode != 0:
            detail = (proc.stderr or proc.stdout or "").strip()
            raise OcrUnavailableError("macOS Vision 离线 OCR 调用失败：" + (detail or f"退出码 {proc.returncode}"))
        return proc.stdout.strip()
    finally:
        script_path.unlink(missing_ok=True)


def ocr_image(path: str | Path, *, backend: str = "auto", lang: str = "zh-Hans-CN",
              cancel: Callable[[], bool] | None = None) -> str:
    """Recognize text from a local image file completely offline."""
    ensure_cancel(cancel)
    image_path = Path(path)
    if not image_path.is_file():
        raise FileNotFoundError(f"找不到待识别图片：{image_path.name}")
    available = detect_ocr_backends() if backend == "auto" else []
    selected = backend if backend != "auto" else (available[0] if available else "")
    if not selected:
        raise OcrUnavailableError(
            "未检测到可用的离线 OCR 引擎。可安装可选轻量插件：pip install rapidocr-onnxruntime"
        )
    if selected == "rapidocr":
        return _run_rapidocr(image_path)
    if selected == "winrt_ocr":
        if cancel is not None:
            return _run_winrt_ocr_batch([image_path], lang=lang, cancel=cancel)[0]
        return _run_winrt_ocr(image_path, lang=lang)
    if selected == "macos_vision":
        return _run_macos_vision(image_path)
    raise ValueError(f"不支持的离线 OCR 引擎：{selected}")


def _render_ocr_page(doc, index: int, dpi: int, folder: Path, cancel) -> Path:
    ensure_cancel(cancel)
    path = folder / f"page-{index + 1}.png"
    with PDFIUM_LOCK:
        page = doc[index]
    try:
        _render_page(page, path, dpi)
    finally:
        with PDFIUM_LOCK:
            page.close()
    ensure_cancel(cancel)
    return path


def ocr_pdf_page(
    pdf_path: str | Path,
    page_index_zero_based: int,
    *,
    password: str = "",
    dpi: int = 180,
    backend: str = "auto",
    cancel: Callable[[], bool] | None = None,
) -> str:
    """Render one PDF page locally via PDFium and run offline OCR on it."""
    ensure_cancel(cancel)
    with tempfile.TemporaryDirectory(prefix="page-", dir=_private_ocr_temp_dir()) as folder:
        with _pdf_session(Path(pdf_path), password) as doc:
            with PDFIUM_LOCK:
                if not 0 <= page_index_zero_based < len(doc):
                    return ""
            path = _render_ocr_page(doc, page_index_zero_based, dpi, Path(folder), cancel)
        return ocr_image(path, backend=backend, cancel=cancel)


def ocr_pdf(
    pdf_path: str | Path,
    *,
    password: str = "",
    dpi: int = 180,
    backend: str = "auto",
    cancel: Callable[[], bool] | None = None,
) -> list[tuple[int, str]]:
    """Run offline OCR on every page of a local PDF, returning (1-based page, text)."""
    ensure_cancel(cancel)
    if backend == "auto":
        available = detect_ocr_backends()
        if not available:
            raise OcrUnavailableError("未检测到可用的离线 OCR 引擎。")
        backend = available[0]
    texts = []
    with tempfile.TemporaryDirectory(prefix="pdf-", dir=_private_ocr_temp_dir()) as folder:
        with _pdf_session(Path(pdf_path), password) as doc:
            with PDFIUM_LOCK:
                page_count = len(doc)
            paths = []
            for index in range(page_count):
                path = _render_ocr_page(doc, index, dpi, Path(folder), cancel)
                if backend == "winrt_ocr":
                    paths.append(path)
                else:
                    texts.append(ocr_image(path, backend=backend, cancel=cancel))
                    path.unlink(missing_ok=True)
        if paths:
            texts = _run_winrt_ocr_batch(paths, cancel=cancel)
    ensure_cancel(cancel)
    return list(enumerate(texts, 1))
