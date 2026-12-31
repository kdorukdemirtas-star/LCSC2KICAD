import http.client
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

if __name__ == '__main__':
    unittest.main()
