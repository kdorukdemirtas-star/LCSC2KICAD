import http.client
import json
import tempfile
from unittest.mock import patch
import threading
import unittest
from http.server import ThreadingHTTPServer
import server

class ServerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.httpd = ThreadingHTTPServer(('127.0.0.1', 0), server.Handler)
        cls.thread = threading.Thread(target=cls.httpd.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()
        cls.httpd.server_close()
        cls.thread.join()

    def test_session_page_protections(self):
        conn = http.client.HTTPConnection(*self.httpd.server_address)
        conn.request("GET", "/")
        response = conn.getresponse()
        html = response.read().decode()
        policy = response.getheader("Content-Security-Policy")
        self.assertIn("frame-ancestors 'none'", policy)
        self.assertIn("nonce-" + html.split('<script nonce="')[1].split('"')[0], policy)
        self.assertEqual(response.getheader("Cache-Control"), "no-store")
        self.assertNotIn(server.TOKEN, html)
        conn.close()

    def test_invalid_imports(self):
        for body in [b'{"message":42}', b'{"message":"C1","extra":true}',
                     b'{"message":"' + b'C12 ' * 21 + b'"}', b'\xff']:
            conn = http.client.HTTPConnection(*self.httpd.server_address)
            conn.request("POST", "/api/chat", body, {
                "Origin": f"http://{server.HOST}:{server.PORT}", "X-Import-Key": server.TOKEN})
            self.assertEqual(conn.getresponse().status, 400)
            conn.close()

    def test_post_rejects_cross_origin(self):
        conn = http.client.HTTPConnection(*self.httpd.server_address)
        conn.request('POST', '/api/chat', '{}', {'Origin': 'https://example.com'})
        self.assertEqual(conn.getresponse().status, 403)
        conn.close()

    def test_session_and_folder_boundary(self):
        for key, expected in [('', 403), (server.TOKEN, 400)]:
            conn = http.client.HTTPConnection(*self.httpd.server_address)
            conn.request('POST', '/api/chat', '{"folder":"/"}', {
                'Origin': f'http://{server.HOST}:{server.PORT}', 'X-Import-Key': key})
            self.assertEqual(conn.getresponse().status, expected)
            conn.close()

    def request(self, path, data, selection="", token=None, origin=None):
        conn = http.client.HTTPConnection(*self.httpd.server_address, timeout=5)
        try:
            conn.request("POST", path, json.dumps(data), {
                "Origin": origin or f"http://{server.HOST}:{server.PORT}",
                "X-Import-Key": token or server.TOKEN, "X-Folder-Selection": selection})
            response = conn.getresponse()
            return response.status, json.loads(response.read())
        finally:
            conn.close()

    def test_two_tabs_and_session_refresh(self):
        with tempfile.TemporaryDirectory() as first, tempfile.TemporaryDirectory() as second, patch.object(
                server, "pick_folder", side_effect=[first, second]), patch.object(
                server, "run_import") as run:
            _, old = self.request("/api/pick", {})
            _, new = self.request("/api/pick", {})
            data = {"message": "C2040"}
            self.assertEqual(self.request("/api/chat", data, old["selection"])[0], 409)
            self.assertEqual(self.request("/api/chat", data, new["selection"], token="old")[0], 403)
            self.assertEqual(self.request("/api/chat", data, new["selection"],
                                          origin="https://example.com")[0], 403)
            run.assert_not_called()
            self.assertEqual(self.request("/api/chat", data, new["selection"])[0], 200)
            self.assertEqual(run.call_args.args, (new["folder"], ["C2040"], False))

if __name__ == '__main__':
    unittest.main()
