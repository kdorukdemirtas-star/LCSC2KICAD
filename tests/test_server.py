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

    def test_post_rejects_cross_origin(self):
        conn = http.client.HTTPConnection(*self.httpd.server_address)
        conn.request('POST', '/api/chat', '{}', {'Origin': 'https://example.com'})
        self.assertEqual(conn.getresponse().status, 403)
        conn.close()

if __name__ == '__main__':
    unittest.main()
