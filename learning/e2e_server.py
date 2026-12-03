"""The real server for browser end-to-end checks (US-78), with offline AI providers so it costs nothing.

    cd web && npm run build && cd ..
    python3 learning/e2e_server.py                   # http://localhost:8766, data in a fresh temporary folder
    APP=http://localhost:8766 MAIL_DIR=<printed emails folder> node web/e2e/react-app.mjs

Everything is the production code path (accounts, classes, units, outline, generation worker, review, player)
except the provider calls: outlines and clips come from test_refresh_integration.OfflineRefreshPipeline, and email
is written as JSON files instead of sent (CLIPCADEMY_EMAIL_MODE=local). Never point this at real data.
"""
import os
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

os.environ['CLIPCADEMY_EMAIL_MODE'] = 'local'
os.environ.setdefault('CLIPCADEMY_ADMIN_TOKEN', 'e2e-admin-token')
os.environ.setdefault('CLIPCADEMY_DB', ':memory:')

import server  # noqa: E402
from test_refresh_integration import OfflineRefreshPipeline  # noqa: E402
from wsgiref.simple_server import make_server  # noqa: E402


def main():
    port = int(os.environ.get('PORT', '8766'))
    data = Path(os.environ.get('CLIPCADEMY_E2E_DATA') or tempfile.mkdtemp(prefix='clipcademy-e2e-'))
    os.environ.setdefault('CLIPCADEMY_PUBLIC_URL', f'http://localhost:{port}')
    app = server.make_server_app(data, HERE.parent / 'web' / 'dist', None, pipeline=OfflineRefreshPipeline())
    print(f'ClipCademy e2e server on http://localhost:{port}', flush=True)
    print(f'MAIL_DIR={data / "emails"}', flush=True)
    make_server('127.0.0.1', port, app, server_class=server.ThreadingServer).serve_forever()


if __name__ == '__main__':
    main()
