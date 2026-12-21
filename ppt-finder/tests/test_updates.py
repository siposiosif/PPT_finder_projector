"""Operator-only checks for current, offline and newer stable releases."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from flask import Flask
from app import routes
from app.services import update_service as updates


class UpdateTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(dir=Path(__file__).parent)
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.service = updates.UpdateService(self.root, '2.9.9')
        app = Flask(__name__)
        app.register_blueprint(routes.main_bp)
        self.client = app.test_client()
        self.enterContext(patch.object(routes, 'update_service', self.service))
        self.fetch = self.enterContext(patch.object(updates, 'fetch_release', side_effect=self.mirror))

    @staticmethod
    def mirror(host):
        version = '2.10.0' if host.endswith('.eu') else '2.9.10'
        return updates.version_key(version), version, f'{updates.RELEASES}/{version}/{updates.INSTALLER}'

    def test_numeric_comparison_and_highest_available_mirror(self):
        self.assertEqual(updates.version_key('v2.1.9'), updates.version_key('2.1.9.0'))
        self.assertLess(updates.version_key('2.9.9'), updates.version_key('2.10.0'))
        for bad in ('2', '1.2', '2.1.0rc1', 'beta', '2.0.65536', '', 1, None):
            with self.assertRaises(ValueError):
                updates.version_key(bad)
        result = self.client.get('/api/updates').get_json()
        self.assertTrue(result['available'])
        self.assertEqual(result['latest'], '2.10.0')
        self.assertEqual(result['url'], 'https://github.com/siposiosif/PPT_finder_projector/releases/download/2.10.0/PPT-Finder-Setup.exe')
        self.assertCountEqual([c.args[0] for c in self.fetch.call_args_list], updates.MIRRORS)
        self.assertEqual(self.service.check(), result)
        self.assertEqual(self.fetch.call_count, 2)

    def test_no_downgrades_offline_or_bad_manifest_prompts(self):
        for current in ('2.10.0', '2.10.1', '2026.12.21.2'):
            service = updates.UpdateService(self.root, current)
            self.assertEqual(service.check()['status'], 'current')
            self.assertFalse(service.check()['available'])
        self.fetch.side_effect = lambda host: None
        self.assertEqual(self.service.check()['status'], 'unavailable')
        self.fetch.side_effect = lambda host: None if host.endswith('.ro') else self.mirror(host)
        self.assertTrue(self.service.check(manual=True)['available'])

    def test_retired_build_does_not_replace_a_public_release(self):
        def mirror(host):
            version = '2026.12.21.2' if host.endswith('.ro') else '2.1.1'
            return updates.version_key(version), version, f'{updates.RELEASES}/{version}/{updates.INSTALLER}'

        self.fetch.side_effect = mirror
        current = updates.UpdateService(self.root, '2.1.0')
        self.assertEqual(current.check()['latest'], '2.1.1')
        self.fetch.side_effect = lambda host: mirror('www.pptfinder.ro')
        self.assertFalse(current.check(manual=True)['available'])

    def test_ignore_this_launch_and_never_ask_preference(self):
        self.service.check()
        url = '/api/updates'
        self.assertEqual(self.client.post(url, json={'ignore': '2.10.0'}).get_json()['status'], 'ignored')
        self.assertFalse(self.client.get(url).get_json()['available'])
        self.assertTrue(self.client.get(url + '?check=1').get_json()['available'])
        self.assertTrue(updates.UpdateService(self.root, '2.9.9').check()['available'])
        self.assertFalse(self.client.post(url, json={'enabled': False}).get_json()['enabled'])
        self.fetch.reset_mock()
        self.assertFalse(self.service.check()['available'])
        self.assertEqual(updates.UpdateService(self.root).check(manual=True)['status'], 'disabled')
        self.fetch.assert_not_called()
        self.client.post(url, json={'enabled': True})
        self.assertTrue(self.service.check()['available'])
        self.assertTrue(updates.UpdateService(self.root).enabled)

    def test_local_only_and_reject_invalid_actions(self):
        for method in ('GET', 'POST'):
            response = self.client.open('/api/updates', method=method,
                                        environ_overrides={'REMOTE_ADDR': '192.0.2.2'},
                                        headers={'X-PPT-Access-Code': routes.REMOTE_ACCESS_CODE})
            self.assertEqual(response.status_code, 403)
        for invalid in ({'enabled': 'false'}, {'ignore': '999.0.0'}, {}, {'url': 'https://test.invalid'}):
            self.assertEqual(self.client.post('/api/updates', json=invalid).status_code, 400)
        self.fetch.assert_not_called()


class ManifestTests(unittest.TestCase):
    @patch.object(updates, 'HTTPSConnection')
    def test_bounded_request_fixed_host_no_redirects(self, connection):
        host = updates.MIRRORS[0]
        response = connection.return_value.getresponse.return_value.__enter__.return_value
        response.status = 200
        response.read.return_value = json.dumps({'version': '2.10.1', 'tag': 'v2.10.1',
                                                  'url': 'https://other.invalid/setup.exe'}).encode()
        self.assertEqual(updates.fetch_release(host)[2], f'{updates.RELEASES}/2.10.1/PPT-Finder-Setup.exe')
        connection.assert_called_with(host, timeout=3)
        response.read.assert_called_with(updates.MAX_MANIFEST + 1)
        response.read.return_value = b'{"version":"v2.1.0","tag":"2.1.0","download":"https://other.invalid/app.exe"}'
        self.assertEqual(updates.fetch_release(host)[2], f'{updates.RELEASES}/2.1.0/PPT-Finder-Setup.exe')
        for body in (b'<html>missing', b'[]', b'{}', b'{"version":"2.2.1","tag":"2.2.0"}',
                     b'{"version":"2.2.1"}' + b' ' * 4096):
            response.read.return_value = body
            self.assertIsNone(updates.fetch_release(host))
        response.status = 302
        self.assertIsNone(updates.fetch_release(host))
        connection.return_value.request.side_effect = TimeoutError()
        self.assertIsNone(updates.fetch_release(host))
        connection.return_value.close.assert_called()
