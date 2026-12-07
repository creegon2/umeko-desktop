import email.message
import io
import json
import os
import ssl
import tempfile
import unittest
import urllib.error
import urllib.response
from pathlib import Path
from unittest.mock import patch

from PySide6.QtCore import QObject, Signal
from app.app_about import AppAbout, CHECKSUMS_URL, fetch_latest_release, version_key
from app.project_info import VERSION, PROJECT_URL, RELEASE_API, RELEASES_URL, build_metadata, project_info
from umeko_provider_sdk import network


class AboutTests(unittest.TestCase):
    def setUp(self):
        proxy = patch('app.app_about.system_proxy', return_value='')
        proxy.start(); self.addCleanup(proxy.stop)

    def release(self, tag, **extra):
        return {"tag_name": tag, "draft": False, "prerelease": False,
                "html_url": PROJECT_URL + "/releases/tag/" + tag, "body": "Fixture release notes", **extra}

    def fetch(self, value):
        with patch("urllib.request.OpenerDirector.open", return_value=io.BytesIO(json.dumps(value).encode())) as request:
            result = fetch_latest_release()
        req = request.call_args.args[0]
        self.assertEqual(req.full_url, RELEASE_API)
        self.assertIsNone(req.get_header("Authorization"))
        self.assertEqual(request.call_args.kwargs["timeout"], 20)
        return result

    def test_semantic_comparison_and_legacy_minor_versions(self):
        self.assertEqual(version_key("v0.2"), version_key("0.2.0+build.7"))
        versions = ["1.2.3-alpha", "1.2.3-alpha.1", "1.2.3-beta", "1.2.3-rc.2", "1.2.3-rc.10", "1.2.3", "1.10.0", "2.0.0"]
        self.assertEqual(sorted(versions, key=version_key), versions)
        for tag in ("nightly", "", "v1.2.3.4", "v01.2.0", "1.2.3-", "1.2.3-a_1", "1.2.3-."):
            self.assertIsNone(version_key(tag), tag)

    def test_release_states_and_unknown_tag_are_distinct(self):
        self.assertEqual(self.fetch(self.release("v99.0.0"))["state"], "available")
        self.assertEqual(self.fetch(self.release("v" + VERSION))["state"], "current")
        self.assertEqual(self.fetch(self.release("v0.1.0"))["state"], "ahead")
        self.assertEqual(self.fetch(self.release("nightly"))["state"], "unknown")

    def test_no_release_rate_limit_and_network_failure_never_report_current(self):
        for code, expected in ((404, "unpublished"), (403, "error"), (429, "error"), (500, "error")):
            error = urllib.error.HTTPError(RELEASE_API, code, "Fixture", {}, None)
            with patch("urllib.request.OpenerDirector.open", side_effect=error):
                self.assertEqual(fetch_latest_release()["state"], expected)
        for error in (urllib.error.URLError("fixture offline"), TimeoutError("fixture timeout")):
            with patch("urllib.request.OpenerDirector.open", side_effect=error):
                self.assertEqual(fetch_latest_release()["state"], "error")

    def test_untrusted_or_invalid_metadata(self):
        self.assertEqual(self.fetch(self.release("v0.3.0", html_url="https://example.invalid/untrusted"))["url"], RELEASES_URL)
        for value in ([], {}, self.release("v0.3.0", draft=True), self.release("v0.3.0", prerelease=True)):
            self.assertEqual(self.fetch(value)["state"], "error")
        for raw in (b"invalid-json", b" " * (2 * 1024 * 1024 + 1)):
            with patch("urllib.request.OpenerDirector.open", return_value=io.BytesIO(raw)):
                self.assertEqual(fetch_latest_release()["state"], "error")

    def test_proxy_network_failure_tries_direct_but_http_rejection_does_not(self):
        raw = json.dumps(self.release('v99.0.0')).encode()
        with patch('app.app_about.system_proxy', return_value='http://fixture.invalid:8080'), \
             patch('app.app_about._release_metadata', side_effect=[urllib.error.URLError('offline'),raw]) as read:
            self.assertEqual(fetch_latest_release()['state'], 'available')
            self.assertEqual([call.args[0] for call in read.call_args_list], ['http://fixture.invalid:8080',''])
        with patch('app.app_about.system_proxy', return_value='http://fixture.invalid:8080'), \
             patch('app.app_about._release_metadata', side_effect=urllib.error.HTTPError(RELEASE_API,407,'',{},None)) as read:
            self.assertEqual(fetch_latest_release()['state'], 'error')
            self.assertEqual(read.call_count, 1)

    def test_certificate_failure_has_system_trust_guidance_and_verified_context(self):
        error = urllib.error.URLError(ssl.SSLCertVerificationError(1,'synthetic untrusted chain'))
        with patch('app.app_about._release_metadata', side_effect=error):
            result = fetch_latest_release()
        self.assertEqual(result['state'], 'error')
        self.assertIn('系统信任证书', result['message'])
        with patch('urllib.request.build_opener') as build:
            build.return_value.open.return_value.__enter__.return_value.read.return_value = json.dumps(self.release('v99.0.0')).encode()
            self.assertEqual(fetch_latest_release()['state'], 'available')
            context = build.call_args.args[1]._context
            self.assertTrue(context.check_hostname)
            self.assertEqual(context.verify_mode, ssl.CERT_REQUIRED)

    def test_macos_release_check_uses_system_ca_when_openssl_defaults_are_missing(self):
        ca_file = Path(__file__).parent / 'fixtures' / 'update-tls' / 'ca.pem'
        defaults = ssl.get_default_verify_paths()._replace(cafile=None, capath=None)
        raw = json.dumps(self.release('v99.0.0')).encode()
        for proxy in ('', 'http://fixture.invalid:8080'):
            with self.subTest(proxy=proxy):
                context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
                with patch.object(network.sys, 'platform', 'darwin'), \
                     patch.object(network, '_MACOS_CA_FILE', ca_file), \
                     patch.object(ssl, 'get_default_verify_paths', return_value=defaults), \
                     patch.object(ssl, 'create_default_context', return_value=context), \
                     patch.dict(os.environ, {'UMEKO_MODEL_CA_FILE': str(ca_file.with_name('missing.pem'))}), \
                     patch('app.app_about.system_proxy', return_value=proxy), \
                     patch('urllib.request.build_opener') as build:
                    build.return_value.open.return_value.__enter__.return_value.read.return_value = raw
                    self.assertEqual(fetch_latest_release()['state'], 'available')
                proxy_handler, https_handler = build.call_args.args
                self.assertEqual(proxy_handler.proxies, {'https': proxy} if proxy else {})
                self.assertIs(https_handler._context, context)
                self.assertEqual(context.cert_store_stats()['x509_ca'], 1)
                self.assertEqual(context.verify_mode, ssl.CERT_REQUIRED)
                self.assertTrue(context.check_hostname)

    def test_packaged_info_uses_build_platform_and_never_guesses_build_date(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            info = project_info(root, frozen=True)
            self.assertEqual(info["builtAt"], "未记录")
            self.assertEqual(info["commit"], "未记录")
            metadata = {"version": VERSION, "system": "Darwin", "architecture": "arm64", "builtAt": "2026-10-20T00:00:00+00:00", "commit": "a" * 40, "dirty": False}
            (root / "build-info.json").write_text(json.dumps(metadata))
            info = project_info(root, frozen=True)
            self.assertEqual(info["buildPlatform"], "macOS · ARM64")
            self.assertEqual(info["commit"], "a" * 8)
            self.assertNotEqual(info["builtAt"], "未记录")
            metadata["version"] = "wrong-version"
            (root / "build-info.json").write_text(json.dumps(metadata))
            self.assertEqual(project_info(root, frozen=True)["commit"], "未记录")

    def test_source_and_build_metadata_are_public_and_separate(self):
        with tempfile.TemporaryDirectory() as temp, patch("app.project_info.git_output", return_value=""):
            metadata = build_metadata(Path(temp))
            self.assertEqual(set(metadata), {"version", "system", "architecture", "builtAt", "commit", "dirty"})
            source = project_info(Path(temp), frozen=False)
            self.assertEqual(source["buildType"], "源码运行")
            self.assertEqual(source["builtAt"], "源码运行")

    def test_checks_are_explicit_deduplicated_and_do_not_use_chat_state(self):
        class Host(QObject):
            jobDone = Signal(str, object)
            def __init__(self, root):
                super().__init__()
                self.root, self._closing, self.jobs = root, False, []
            def _job(self, name, work): self.jobs.append((name, work))
        with tempfile.TemporaryDirectory() as temp:
            host = Host(Path(temp))
            about = AppAbout(host)
            self.assertEqual(host.jobs, [])
            about.checkUpdates(); about.checkUpdates()
            self.assertTrue(about.busy)
            self.assertEqual(len(host.jobs), 1)
            host.jobDone.emit("other-task", {"ok": True, "value": {}})
            self.assertTrue(about.busy)
            host.jobDone.emit("app-update-check", {"ok": True, "value": {"state": "unpublished", "message": "Fixture"}})
            self.assertFalse(about.busy)
            self.assertTrue(about.checkedAt)
            self.assertEqual(about.release["state"], "unpublished")


class ReleaseChecksumFallbackTests(unittest.TestCase):
    """GitHub release files on github.com stand in when the REST API is rate limited or unreachable."""
    PROXY = 'http://proxy.fixture.invalid:8080'
    ASSETS = 'https://release-assets.githubusercontent.com/github-production-release-asset/1/'
    LIMITED = (403, {'X-RateLimit-Limit': '60', 'X-RateLimit-Remaining': '0', 'X-RateLimit-Used': '60'},
               b'{"message":"API rate limit exceeded","documentation_url":"https://docs.github.com/rest/overview/rate-limits-for-the-rest-api"}')

    def setUp(self):
        for target, value in (('app.app_about.system_proxy', self.PROXY), ('app.app_about.platform_target', 'windows-x64')):
            patcher = patch(target, return_value=value)
            patcher.start(); self.addCleanup(patcher.stop)
        opened = patch('urllib.request.HTTPSHandler.https_open', autospec=True, side_effect=self.serve)
        opened.start(); self.addCleanup(opened.stop)
        self.requests = []

    def archive(self, tag):
        return 'Umeko-' + tag[1:] + '-windows-x64-8102ced.zip'

    def published(self, tag='v99.0.0', names=None, first=None, size=288710384):
        names = names or [self.archive(tag), self.archive(tag) + '.sha256', 'Umeko-' + tag[1:] + '-linux-x64-8102ced.tar.gz',
                          'Umeko-v' + tag[1:] + '-windows-x64.json', 'umeko-provider-sdk-0.2.1.zip']
        listing = ''.join(format(index, '064x') + '  ' + name + '\n' for index, name in enumerate(names, 1)).encode()
        tagged = first or PROJECT_URL + '/releases/download/' + tag + '/SHA256SUMS.txt'
        self.routes = {
            RELEASE_API: self.LIMITED,
            CHECKSUMS_URL: (302, {'Location': tagged}, b''),
            tagged: (302, {'Location': self.ASSETS + 'sums?sig=fixture'}, b''),
            self.ASSETS + 'sums?sig=fixture': (200, {}, listing),
            PROJECT_URL + '/releases/download/' + tag + '/' + self.archive(tag): (302, {'Location': self.ASSETS + 'archive?sig=fixture'}, b''),
            ('HEAD', self.ASSETS + 'archive?sig=fixture'): (200, {'Content-Length': str(size)}, b''),
        }

    def serve(self, handler, request):
        route = request.host if request._tunnel_host else 'direct'
        self.requests.append((request.get_method(), request.full_url, route))
        code, headers, body = self.routes.get((request.get_method(), request.full_url)) or self.routes.get(request.full_url, (404, {}, b''))
        if isinstance(code, BaseException):
            raise code
        message = email.message.Message()
        for key, value in headers.items(): message[key] = value
        response = urllib.response.addinfourl(io.BytesIO(body), message, request.full_url, code)
        response.msg = 'Fixture'
        return response

    def urls(self):
        return [url for _, url, _ in self.requests]

    def test_rate_limited_api_uses_the_latest_release_checksums(self):
        for code in (403, 429):
            with self.subTest(code=code):
                self.published(); self.requests.clear()
                self.routes[RELEASE_API] = (code, *self.LIMITED[1:])
                result = fetch_latest_release()
                self.assertEqual(result, {
                    'state': 'available', 'message': '发现新版本 v99.0.0', 'version': 'v99.0.0', 'notes': '',
                    'url': PROJECT_URL + '/releases/tag/v99.0.0',
                    'asset': {'name': 'Umeko-99.0.0-windows-x64-8102ced.zip', 'sha256': format(1, '064x'), 'size': 288710384,
                              'url': PROJECT_URL + '/releases/download/v99.0.0/Umeko-99.0.0-windows-x64-8102ced.zip'}})
                self.assertEqual(self.requests, [
                    ('GET', RELEASE_API, 'proxy.fixture.invalid:8080'),
                    ('GET', CHECKSUMS_URL, 'proxy.fixture.invalid:8080'),
                    ('GET', PROJECT_URL + '/releases/download/v99.0.0/SHA256SUMS.txt', 'proxy.fixture.invalid:8080'),
                    ('GET', self.ASSETS + 'sums?sig=fixture', 'proxy.fixture.invalid:8080'),
                    ('HEAD', PROJECT_URL + '/releases/download/v99.0.0/Umeko-99.0.0-windows-x64-8102ced.zip', 'proxy.fixture.invalid:8080'),
                    ('HEAD', self.ASSETS + 'archive?sig=fixture', 'proxy.fixture.invalid:8080')])

    def test_current_release_from_checksums_needs_no_archive_request(self):
        self.published('v' + VERSION)
        result = fetch_latest_release()
        self.assertEqual((result['state'], result['message'], result['version'], result['asset']), ('current', '当前已是最新正式版本。', 'v' + VERSION, {}))
        self.assertNotIn('HEAD', [method for method, _, _ in self.requests])

    def test_archive_size_falls_back_to_a_one_byte_range(self):
        self.published()
        self.routes[('HEAD', self.ASSETS + 'archive?sig=fixture')] = (200, {}, b'')
        self.routes[('GET', self.ASSETS + 'archive?sig=fixture')] = (206, {'Content-Range': 'bytes 0-0/288710384'}, b'P')
        self.assertEqual(fetch_latest_release()['asset']['size'], 288710384)

    def test_working_api_never_reads_the_checksum_file(self):
        self.published()
        self.routes[RELEASE_API] = (200, {}, json.dumps({'tag_name': 'v99.0.0', 'draft': False, 'prerelease': False, 'body': 'Fixture notes',
                                                          'html_url': PROJECT_URL + '/releases/tag/v99.0.0'}).encode())
        result = fetch_latest_release()
        self.assertEqual((result['state'], result['notes']), ('available', 'Fixture notes'))
        self.assertEqual(self.urls(), [RELEASE_API])

    def test_unreachable_api_uses_the_checksum_file_through_the_proxy(self):
        self.published()
        self.routes[RELEASE_API] = (urllib.error.URLError(TimeoutError('fixture timeout')), {}, b'')
        result = fetch_latest_release()
        self.assertEqual((result['state'], result['asset']['size']), ('available', 288710384))
        self.assertEqual(self.requests[:3], [('GET', RELEASE_API, 'proxy.fixture.invalid:8080'), ('GET', RELEASE_API, 'direct'),
                                             ('GET', CHECKSUMS_URL, 'proxy.fixture.invalid:8080')])

    def test_certificate_failure_keeps_its_guidance_without_release_files(self):
        self.published()
        self.routes[RELEASE_API] = (urllib.error.URLError(ssl.SSLCertVerificationError(1, 'synthetic untrusted chain')), {}, b'')
        result = fetch_latest_release()
        self.assertIn('系统信任证书', result['message'])
        self.assertNotIn(CHECKSUMS_URL, self.urls())

    def test_failed_fallback_keeps_the_api_failure(self):
        self.published()
        self.routes[CHECKSUMS_URL] = (404, {}, b'Not Found')
        self.assertEqual(fetch_latest_release(), {'state': 'error', 'message': 'GitHub 请求受限，请稍后重试。'})
        self.routes[RELEASE_API] = self.routes[CHECKSUMS_URL] = (urllib.error.URLError('fixture offline'), {}, b'')
        self.assertEqual(fetch_latest_release(), {'state': 'error', 'message': '检查失败，请检查网络后重试，或直接查看 GitHub 发布页。'})

    def test_untrusted_checksum_files_and_redirects_are_rejected(self):
        limited = {'state': 'error', 'message': 'GitHub 请求受限，请稍后重试。'}
        archive = self.archive('v99.0.0')
        cases = {
            'no archive for this platform': dict(names=['Umeko-99.0.0-linux-x64-8102ced.tar.gz']),
            'two archives for this platform': dict(names=[archive, 'Umeko-99.0.0-windows-x64-1234567.zip']),
            'another repository': dict(first='https://github.com/other/umeko-desktop/releases/download/v99.0.0/SHA256SUMS.txt'),
            'prerelease tag': dict(first=PROJECT_URL + '/releases/download/v99.0.0-rc.1/SHA256SUMS.txt'),
            'tag without v': dict(first=PROJECT_URL + '/releases/download/99.0.0/SHA256SUMS.txt'),
            'empty archive': dict(size=0),
            'archive over 2 GiB': dict(size=2 * 1024 ** 3 + 1),
        }
        for name, change in cases.items():
            with self.subTest(name):
                self.published(**change)
                self.assertEqual(fetch_latest_release(), limited)
        tagged = PROJECT_URL + '/releases/download/v99.0.0/SHA256SUMS.txt'
        for name, location in (('other host', 'https://example.invalid/sums'), ('plain HTTP', 'http://release-assets.githubusercontent.com/sums'),
                               ('user info', 'https://user@release-assets.githubusercontent.com/sums')):
            with self.subTest(name):
                self.published(); self.requests.clear()
                self.routes[tagged] = (302, {'Location': location}, b'')
                self.assertEqual(fetch_latest_release(), limited)
                self.assertNotIn(location, self.urls())
        with self.subTest('too many redirects'):
            self.published()
            loop = [self.ASSETS + 'hop' + str(index) for index in range(4)]
            self.routes[tagged] = (302, {'Location': loop[0]}, b'')
            for here, there in zip(loop, loop[1:] + [self.ASSETS + 'sums?sig=fixture']):
                self.routes[here] = (302, {'Location': there}, b'')
            self.assertEqual(fetch_latest_release(), limited)
        with self.subTest('malformed line'):
            self.published()
            self.routes[self.ASSETS + 'sums?sig=fixture'] = (200, {}, b'not-a-digest  ' + archive.encode() + b'\n')
            self.assertEqual(fetch_latest_release(), limited)
        with self.subTest('oversized file'):
            self.published()
            self.routes[self.ASSETS + 'sums?sig=fixture'] = (200, {}, (format(1, '064x') + '  ' + archive + '\n').encode() * 1000)
            self.assertEqual(fetch_latest_release(), limited)

    def test_release_tag_follows_the_version_number_format(self):
        for tag in ('v01.2.3', 'v1.02.3', 'v1.2.03'):
            with self.subTest(tag):
                self.published(tag)
                self.assertEqual(fetch_latest_release(), {'state': 'error', 'message': 'GitHub 请求受限，请稍后重试。'})
        self.published('v0.8.1')
        result = fetch_latest_release()
        self.assertEqual(result['version'], 'v0.8.1')
        self.assertNotEqual(result['state'], 'error')

    def test_socks_and_https_proxies_use_the_update_engine_with_the_same_fallback(self):
        calls, tagged = [], PROJECT_URL + '/releases/download/v99.0.0/SHA256SUMS.txt'
        archive = PROJECT_URL + '/releases/download/v99.0.0/' + self.archive('v99.0.0')
        replies = {RELEASE_API: {'code': 403, 'body': self.LIMITED[2].decode(), 'location': ''},
                   CHECKSUMS_URL: {'code': 200, 'body': format(7, '064x') + '  ' + self.archive('v99.0.0') + '\n', 'location': tagged},
                   archive: {'code': 206, 'location': self.ASSETS + 'archive?sig=fixture', 'size': 288710384}}
        def engine(command, env, **options):
            calls.append((command[-1], env['UMEKO_UPDATE_PROXY'])); self.assertEqual(command[-2:-1], ['metadata'])
            return type('Completed', (), {'stdout': json.dumps(replies[command[-1]])})()
        for proxy in ('socks5://proxy.fixture.invalid:1080', 'https://proxy.fixture.invalid:8443'):
            with self.subTest(proxy=proxy), patch('app.app_about.system_proxy', return_value=proxy), \
                 patch('app.windows_job.run_managed', side_effect=engine), patch('app.pi_runtime.node_executable', return_value='node'):
                calls.clear()
                result = fetch_latest_release()
                self.assertEqual((result['state'], result['version'], result['asset']['sha256'], result['asset']['size']),
                                 ('available', 'v99.0.0', format(7, '064x'), 288710384))
                self.assertEqual(calls, [(RELEASE_API, proxy), (CHECKSUMS_URL, proxy), (archive, proxy)])
                self.assertEqual(self.requests, [])
        with patch('app.app_about.system_proxy', return_value='socks5://proxy.fixture.invalid:1080'), \
             patch('app.windows_job.run_managed', side_effect=engine), patch('app.pi_runtime.node_executable', return_value='node'):
            replies[CHECKSUMS_URL]['location'] = 'https://github.com/other/umeko-desktop/releases/download/v99.0.0/SHA256SUMS.txt'
            self.assertEqual(fetch_latest_release(), {'state': 'error', 'message': 'GitHub 请求受限，请稍后重试。'})
            replies[RELEASE_API] = {'state': 'error', 'message': '无法验证更新服务器证书（已使用系统信任证书）', 'certificate': True}
            calls.clear()
            self.assertEqual(fetch_latest_release()['message'], '无法验证更新服务器证书（已使用系统信任证书）')
            self.assertEqual([url for url, _ in calls], [RELEASE_API])
            replies[RELEASE_API] = {'state': 'error', 'message': '更新网络连接失败', 'certificate': False}
            replies[CHECKSUMS_URL]['location'] = tagged
            calls.clear()
            self.assertEqual(fetch_latest_release()['state'], 'available')
            self.assertEqual([url for url, _ in calls], [RELEASE_API, CHECKSUMS_URL, archive])


if __name__ == "__main__": unittest.main()
