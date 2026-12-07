"""Background release checks and verified downloads of public application updates."""
from __future__ import annotations

import json
import threading
import subprocess
import re
import ssl
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime

from pathlib import Path
from PySide6.QtCore import QObject, Property, Signal, Slot, QUrl, QTimer, QStandardPaths
from PySide6.QtGui import QDesktopServices, QGuiApplication
from umeko_provider_sdk.network import system_tls_context

from .project_info import VERSION, PROJECT_URL, AUTHOR_URL, RELEASES_URL, RELEASE_API, project_info
from .update_download import platform_target, select_asset, download_asset
from .update import AppUpdater
from .update_proxy import system_proxy


def version_key(value):
    match = re.fullmatch(r"[vV]?(0|[1-9]\d*)\.(0|[1-9]\d*)(?:\.(0|[1-9]\d*))?(?:-([0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*))?(?:\+[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*)?", str(value), re.ASCII)
    if not match:
        return None
    major, minor, patch, pre = match.groups()
    prerelease = tuple((0, int(part)) if part.isdigit() else (1, part) for part in pre.split(".")) if pre else ()
    return int(major), int(minor), int(patch or 0), 0 if pre else 1, prerelease


class UpdateNetworkError(ValueError):
    pass


def _update_engine(url, proxy):
    from .pi_runtime import node_executable, node_environment, CREATE_NO_WINDOW
    from .windows_job import run_managed
    environment = node_environment(); environment['UMEKO_UPDATE_PROXY'] = proxy
    response = run_managed([node_executable(), str(Path(__file__).resolve().parents[1]/'runtime/update-engine.mjs'), 'metadata', url],
        env=environment, capture_output=True, text=True, timeout=70, creationflags=CREATE_NO_WINDOW)
    value = json.loads(response.stdout)
    if value.get('state') == 'error':
        error = UpdateNetworkError(value.get('message') or '更新网络连接失败')
        error.certificate = bool(value.get('certificate'))
        raise error
    return value


def _release_metadata(proxy):
    request = urllib.request.Request(RELEASE_API, headers={
        "Accept": "application/vnd.github+json", "User-Agent": "Umeko/" + VERSION,
        "X-GitHub-Api-Version": "2026-03-10",
    })
    if proxy.startswith(('socks5:', 'socks5h:', 'https:')):
        value = _update_engine(RELEASE_API, proxy)
        if value.get('code') != 200: raise urllib.error.HTTPError(RELEASE_API, value.get('code', 0), '', {}, None)
        return value['body'].encode('utf-8')
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({'https':proxy} if proxy else {}),
                                         urllib.request.HTTPSHandler(context=system_tls_context()))
    with opener.open(request, timeout=20) as response:
        return response.read(2 * 1024 * 1024 + 1)


def _latest_release():
    proxy = system_proxy(RELEASE_API)
    try:
        raw = _release_metadata(proxy)
    except (OSError, subprocess.TimeoutExpired) as error:
        if not proxy or isinstance(error, urllib.error.HTTPError):
            raise
        try:
            raw = _release_metadata('')
        except OSError:
            if isinstance(getattr(error, 'reason', error), ssl.SSLCertVerificationError):
                raise error
            raise
    if len(raw) > 2 * 1024 * 1024:
        raise ValueError("Oversized release metadata")
    data = json.loads(raw)
    if not isinstance(data, dict) or data.get("draft") or data.get("prerelease"):
        raise ValueError("Expected a published stable release")
    return data


# GitHub serves release files from github.com without the REST API quota
# (60 anonymous requests per hour per IP). Every release publishes SHA256SUMS.txt;
# the latest-release link first redirects to the tagged file, which names the tag.
CHECKSUMS_URL = PROJECT_URL + "/releases/latest/download/SHA256SUMS.txt"
_CHECKSUMS_HOP = re.compile(r"https://github\.com/umeiko/umeko-desktop/releases/download/(v(?:0|[1-9]\d*)\.(?:0|[1-9]\d*)\.(?:0|[1-9]\d*))/SHA256SUMS\.txt", re.ASCII)
_RELEASE_HOSTS = ("github.com", "release-assets.githubusercontent.com", "objects.githubusercontent.com")


def _check_release_hop(source, target, hop):
    parts = urllib.parse.urlsplit(target)
    if (hop > 4 or parts.scheme != "https" or parts.username or parts.password or parts.port
            or parts.hostname not in _RELEASE_HOSTS
            or source == CHECKSUMS_URL and hop == 1 and not _CHECKSUMS_HOP.fullmatch(target)):
        raise ValueError("Unexpected release file redirect")


class _ReleaseFileRedirects(urllib.request.HTTPRedirectHandler):
    def __init__(self, source):
        super().__init__()
        self.source, self.hops, self.location = source, 0, ""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        self.hops += 1
        _check_release_hop(self.source, newurl, self.hops)
        if self.hops == 1: self.location = newurl
        follow = super().redirect_request(req, fp, code, msg, headers, newurl)
        if follow is not None: follow.method = req.get_method()
        return follow


def _release_file(url, proxy, size=False):
    """Return (status, first redirect, body or total size) for one release file."""
    if proxy.startswith(('socks5:', 'socks5h:', 'https:')):
        value = _update_engine(url, proxy)
        return value.get('code'), str(value.get('location') or ''), value.get('size') if size else str(value.get('body', '')).encode('utf-8')
    redirects = _ReleaseFileRedirects(url)
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({'https':proxy} if proxy else {}),
                                         urllib.request.HTTPSHandler(context=system_tls_context()), redirects)
    headers = {"User-Agent": "Umeko/" + VERSION}
    if not size:
        with opener.open(urllib.request.Request(url, headers=headers), timeout=20) as response:
            return response.status, redirects.location, response.read(64 * 1024 + 1)
    with opener.open(urllib.request.Request(url, headers=headers, method="HEAD"), timeout=20) as response:
        total = response.headers.get("Content-Length")
        if total is not None:
            return response.status, redirects.location, int(total) if total.isdigit() else 0
    redirects = _ReleaseFileRedirects(url)
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({'https':proxy} if proxy else {}),
                                         urllib.request.HTTPSHandler(context=system_tls_context()), redirects)
    with opener.open(urllib.request.Request(url, headers={**headers, "Range": "bytes=0-0"}), timeout=20) as response:
        total = re.fullmatch(r"bytes 0-0/(\d+)", response.headers.get("Content-Range") or "", re.ASCII)
        return response.status, redirects.location, int(total[1]) if total else 0


def _on_release_route(url, read):
    # The same route rule as the API check: direct only after the proxy connection failed.
    proxy = system_proxy(url)
    try:
        return read(proxy)
    except (OSError, subprocess.TimeoutExpired) as error:
        if not proxy or isinstance(error, urllib.error.HTTPError):
            raise
        return read('')


def _checksum_release():
    status, location, raw = _on_release_route(CHECKSUMS_URL, lambda proxy: _release_file(CHECKSUMS_URL, proxy))
    match = _CHECKSUMS_HOP.fullmatch(location)
    if status != 200 or not match or len(raw) > 64 * 1024:
        raise ValueError("Invalid release checksum file")
    tag = match[1]
    assets = []
    for line in raw.decode("ascii").splitlines():
        item = re.fullmatch(r"([a-f0-9]{64})\s+([A-Za-z0-9][A-Za-z0-9._-]{0,199})", line, re.ASCII)
        if not item:
            raise ValueError("Invalid release checksum line")
        assets.append({"name": item[2], "digest": "sha256:" + item[1],
                       "browser_download_url": PROJECT_URL + "/releases/download/" + tag + "/" + urllib.parse.quote(item[2])})
    return {"tag_name": tag, "draft": False, "prerelease": False, "html_url": PROJECT_URL + "/releases/tag/" + tag,
            "body": "", "assets": assets}


def _release_result(data, asset=None):
    tag = str(data.get("tag_name", ""))
    latest = version_key(tag)
    if not tag:
        raise ValueError("Missing release tag")
    url = str(data.get("html_url", ""))
    if not url.startswith(PROJECT_URL + "/releases/tag/"):
        url = RELEASES_URL
    if latest is None:
        state, message = "unknown", "发现发布版本 " + tag + "，请前往发布页确认。"
    elif latest > version_key(VERSION):
        state, message = "available", "发现新版本 " + tag
    elif latest == version_key(VERSION):
        state, message = "current", "当前已是最新正式版本。"
    else:
        state, message = "ahead", "当前构建版本高于最新正式版（" + tag + "）。"
    return {"state": state, "message": message, "version": tag, "url": url, "notes": str(data.get("body") or ""),
            "asset": select_asset(data, PROJECT_URL, platform_target()) if asset is None else asset}


def _checksum_result():
    data = _checksum_release()
    target = platform_target()
    # The checksum file has no sizes: the archive is chosen by the same rules first,
    # and only an available update asks github.com for the archive size.
    chosen = select_asset({**data, "assets": [{**item, "size": 1} for item in data["assets"]]}, PROJECT_URL, target)
    if not chosen:
        raise ValueError("No unique release archive for this platform")
    result = _release_result(data, {})
    if result["state"] == "available":
        status, _, size = _on_release_route(chosen["url"], lambda proxy: _release_file(chosen["url"], proxy, size=True))
        if status not in (200, 206):
            raise ValueError("Invalid release archive response")
        result["asset"] = select_asset({**data, "assets": [{**item, "size": size} for item in data["assets"] if item["name"] == chosen["name"]]},
                                       PROJECT_URL, target)
        if not result["asset"]:
            raise ValueError("Invalid release archive size")
    return result


def _uses_release_files(error):
    # A rate limit (403/429) or an unreachable API host; a certificate failure keeps its own guidance.
    if isinstance(error, urllib.error.HTTPError):
        return error.code in (403, 429)
    if isinstance(error, UpdateNetworkError):
        return not getattr(error, 'certificate', False)
    if isinstance(error, ssl.SSLCertVerificationError) or isinstance(getattr(error, 'reason', None), ssl.SSLCertVerificationError):
        return False
    return isinstance(error, (OSError, subprocess.TimeoutExpired))


def fetch_latest_release():
    try:
        try:
            data = _latest_release()
        except (OSError, ValueError, subprocess.TimeoutExpired) as error:
            if not _uses_release_files(error):
                raise
            try:
                return _checksum_result()
            except (OSError, ValueError, subprocess.TimeoutExpired):
                raise error from None
        return _release_result(data)
    except urllib.error.HTTPError as error:
        if error.code == 404:
            return {"state": "unpublished", "message": "项目暂未发布正式版本，可前往 GitHub 发布页查看。"}
        if error.code in (403, 429):
            return {"state": "error", "message": "GitHub 请求受限，请稍后重试。"}
        return {"state": "error", "message": "GitHub 暂时无法提供版本信息，请稍后重试。"}
    except UpdateNetworkError as error:
        return {'state':'error', 'message':str(error)}
    except (OSError, ValueError, subprocess.TimeoutExpired) as error:
        cause = getattr(error, 'reason', error)
        if isinstance(cause, ssl.SSLCertVerificationError):
            return {'state':'error', 'message':'无法验证更新服务器证书（已使用系统信任证书），请检查系统时间，并确认内网根证书已安装到系统受信任的根证书颁发机构。'}
        return {"state": "error", "message": "检查失败，请检查网络后重试，或直接查看 GitHub 发布页。"}


class AppAbout(QObject):
    changed = Signal()
    downloadProgress = Signal(object)

    def __init__(self, controller):
        super().__init__(controller)
        self.controller = controller
        self._preview = None
        self._info = project_info(controller.root)
        self._busy, self._release, self._checked_at = False, {}, ""
        self._download = {}
        self._download_running = False
        self._installation = {}
        self._download_cancel = threading.Event()
        self.updater = AppUpdater(controller)
        self.updater.changed.connect(self._install_changed)
        self._automatic = QTimer(self)
        self._automatic.setInterval(6*60*60*1000)
        self._automatic.timeout.connect(self.checkUpdates)
        self.downloadProgress.connect(self._progress)
        controller.jobDone.connect(self._finished)

    @Property("QVariantMap", constant=True)
    def info(self): return self._info

    @Property(QObject, constant=True)
    def preview(self):
        if self._preview is None:
            from .preview_channel import PreviewChannel
            self._preview = PreviewChannel(self.controller)
        return self._preview

    @Property(bool, notify=changed)
    def busy(self): return self._busy

    @Property("QVariantMap", notify=changed)
    def release(self): return self._release

    @Property(str, notify=changed)
    def checkedAt(self): return self._checked_at

    @Property('QVariantMap', notify=changed)
    def download(self): return self._download

    @Property('QVariantMap', notify=changed)
    def installation(self): return self._installation

    def _install_changed(self, value):
        value = dict(value)
        if 'busy' in value: self._busy = value.pop('busy')
        self._installation.update(value); self.changed.emit()

    @Slot()
    def installUpdate(self):
        if not self._busy and self._download.get('state') == 'ready':
            self.updater.install(self._release, self._download)

    @Slot()
    def cancelUpdate(self):
        if self._download.get('state') in ('downloading', 'verifying'): self._download_cancel.set()

    @Slot()
    def startAutomaticChecks(self):
        if self._automatic.isActive(): return
        self.preview
        self._automatic.start()
        QTimer.singleShot(5000, self, self.checkUpdates)

    @Slot()
    def checkUpdates(self):
        if self._preview and self._preview.channel == 'preview':
            self._preview.checkUpdates()
            return
        if self._preview and self._preview.busy: return
        if self._busy or self._download_running: return
        self._busy = True
        if self._release.get('state') != 'available':
            self._release = {"state": "checking", "message": "正在检查 GitHub 最新正式版本…"}
        self.changed.emit()
        self.controller._job("app-update-check", fetch_latest_release)

    def _finished(self, name, result):
        if name == 'app-update-download':
            self._download_running = False
            if self.controller._closing: return
            self._download = ({'state':'ready', 'path':result['value'], 'progress':100,
                               'sha256':self._download_asset['sha256'], 'name':self._download_asset['name'], 'version':self._download_version,
                               'message':'SHA-256 校验通过，可以安装。'}
                              if result['ok'] else {**self._download, 'state':'error', 'message':result['value']})
            if self._download_cancel.is_set() and not result['ok']:
                self._download.update(state='paused', message='下载已暂停，进度已保存', speed=0, eta=-1)
            self.changed.emit()
            self.controller.toast.emit(self._download['message'])
            return
        if name != "app-update-check" or self.controller._closing: return
        self._busy = False
        incoming = result["value"] if result["ok"] else {"state": "error", "message": "检查失败，请稍后重试。"}
        if incoming.get('state') != 'error' and incoming.get('asset', {}).get('name') != self._release.get('asset', {}).get('name'):
            self._download = {}
        if incoming.get('state') != 'error' or self._release.get('state') != 'available': self._release = incoming
        self._checked_at = datetime.now().astimezone().strftime("%Y-%m-%d %H:%M")
        self.changed.emit()

    @Slot(object)
    def _progress(self, value):
        if self.controller._closing: return
        if isinstance(value, dict):
            value = {**value, 'progress':max(0, min(100, round(value.get('progress', 0)*100)))}
            self._download = {**self._download, **value}
            if 'archive' in value: self._download['path'] = value['archive']
        else:
            self._download = {**self._download, 'progress':value}
        self.changed.emit()

    @Slot()
    def downloadUpdate(self):
        if self._busy or self._download_running: return
        asset = self._release.get('asset')
        if not asset:
            self.controller.toast.emit('该版本没有适合当前平台的更新包，请查看发布页')
            return
        self._download_running = True
        self._download_asset = dict(asset)
        self._download_version = self._release['version']
        self._download_cancel = token = threading.Event()
        self._download = {'state':'downloading', 'progress':0, 'name':asset['name'], 'message':'正在下载更新包…'}
        self.changed.emit()
        directory = Path(QStandardPaths.writableLocation(QStandardPaths.DownloadLocation) or Path.home()/'Downloads')/'Umeko'
        self.controller._job('app-update-download', lambda: download_asset(asset, directory, self.downloadProgress.emit, lambda:self.controller._closing or token.is_set()))

    @Slot()
    def showDownloadedUpdate(self):
        if self._download.get('state') == 'ready':
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(Path(self._download['path']).parent)))

    @Slot()
    def openProject(self): QDesktopServices.openUrl(QUrl(PROJECT_URL))

    @Slot()
    def openAuthor(self): QDesktopServices.openUrl(QUrl(AUTHOR_URL))

    @Slot()
    def openReleases(self): QDesktopServices.openUrl(QUrl(self._release.get("url", RELEASES_URL)))

    @Slot()
    def copyInfo(self):
        info = self._info
        QGuiApplication.clipboard().setText("\n".join([
            info["name"] + " v" + info["version"], "作者：" + info["author"], info["projectUrl"],
            "构建平台：" + info["buildPlatform"], "构建类型：" + info["buildType"],
            "构建时间：" + info["builtAt"], "提交：" + info["commit"] + ("（含未提交修改）" if info["dirty"] else ""),
        ]))
        self.controller.toast.emit("已复制项目信息")
