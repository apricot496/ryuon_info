"""モック確認用のローカルサーバー（ブラウザにキャッシュさせない）

python app_mock/serve.py  → http://127.0.0.1:8765/app_mock/a_vanilla/ など
python -m http.server だと、更新した team.js などの古い版をブラウザが使い続けて画面が止まることがあるため。
"""
import functools
import http.server
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # リポジトリ直下（アイコンを ../../chara_info から読むため）


class NoCacheHandler(http.server.SimpleHTTPRequestHandler):
    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    port = 8765
    handler = functools.partial(NoCacheHandler, directory=ROOT)
    with http.server.ThreadingHTTPServer(("127.0.0.1", port), handler) as httpd:
        print(f"http://127.0.0.1:{port}/app_mock/a_vanilla/  b_preact/  c_duckdb/")
        httpd.serve_forever()
