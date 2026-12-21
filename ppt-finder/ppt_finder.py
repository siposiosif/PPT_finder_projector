"""One launcher for the operator, audience display, PowerPoint and local voice."""

import argparse
import importlib
import logging
import multiprocessing
from logging.handlers import RotatingFileHandler
import os
import sys
import threading
import time
import webbrowser

from werkzeug.serving import make_server

from app import create_app
from app.core.config import APP_DIR, CACHE_DIR, get_local_ip
from app.core.windows_app import manage_app, set_desktop_identity
from app.routes import REMOTE_ACCESS_CODE, indexer
from app.services.voice_service import prepare_runtime, voice_config, voice_service

logger = logging.getLogger(__name__)


class DesktopBridge:
    """Open one independent audience window without taking over the operator window."""

    def __init__(self, url):
        self.url = url
        self.projector = None
        self.lock = threading.Lock()

    def open_projector(self):
        import webview
        with self.lock:
            if self.projector is None:
                window = webview.create_window(
                    'PPT Finder — Proiecție', self.url,
                    width=1280, height=720, min_size=(640, 360),
                    background_color='#000000', js_api=ProjectorBridge(),
                )
                window.events.closed += self._projector_closed
                self.projector = window
            else:
                self.projector.show()
        return {'success': True}

    def _projector_closed(self):
        with self.lock:
            self.projector = None


class ProjectorBridge:
    def toggle_fullscreen(self):
        import webview
        for window in webview.windows:
            if window.title == 'PPT Finder — Proiecție':
                window.toggle_fullscreen()
                return {'success': True}
        return {'success': False}


def configure_logging():
    handler = RotatingFileHandler(os.path.join(CACHE_DIR, 'ppt-finder.log'),
                                  maxBytes=2_000_000, backupCount=3, encoding='utf-8')
    logging.basicConfig(level=logging.INFO, handlers=[handler], force=True)


def open_default_browser(url):
    """Open a URL through the Windows default browser association."""
    try:
        if os.name == 'nt':
            os.startfile(url)
            return True
        return bool(webbrowser.open_new(url))
    except Exception:
        logger.exception('Could not open the default browser at %s', url)
        return False


def open_browser_windows(operator_url, projector_url):
    """Open independent operator and audience views without popup blocking."""
    operator_opened = open_default_browser(operator_url)
    time.sleep(0.75)
    projector_opened = open_default_browser(projector_url)
    if operator_opened and projector_opened:
        logger.info('Opened operator and projector pages in the default browser.')
    elif operator_opened:
        logger.warning('Operator page opened, but the projector page did not.')
    else:
        logger.warning('The default browser did not accept the PPT Finder pages.')


def parse_options(argv):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--server', action='store_true', help='Enable LAN remote access and PowerPoint COM')
    parser.add_argument('--com', action='store_true', help='Enable COM without enabling LAN access')
    parser.add_argument('--headless', action='store_true')
    parser.add_argument('--native-window', action='store_true')
    parser.add_argument('--voice', action='store_true', help='Preload speech recognition at startup')
    parser.add_argument('--self-test', action='store_true', help='Check bundled services without opening windows')
    integration = parser.add_mutually_exclusive_group()
    integration.add_argument('--register', action='store_true', help='Add this copy to Windows Start and Installed apps')
    integration.add_argument('--unregister', action='store_true', help='Remove this copy from Start and Installed apps')
    parser.add_argument('--quiet', action='store_true', help='Suppress registration dialogs')
    parser.add_argument('--installer-managed', action='store_true', help=argparse.SUPPRESS)
    parser.add_argument('--ppt-port', type=int, default=os.environ.get('PPT_FINDER_PORT', '8080'))
    parser.add_argument('--voice-port', type=int, default=os.environ.get('PPT_VOICE_PORT', '8765'))
    args = parser.parse_args(argv)
    if (args.quiet or args.installer_managed) and not (args.register or args.unregister):
        parser.error('Registration switches require --register or --unregister.')
    if not all(1024 <= p <= 65535 for p in (args.ppt_port, args.voice_port)) or args.ppt_port == args.voice_port:
        parser.error('Choose two different ports between 1024 and 65535.')
    return args


def self_test(app, voice):
    """Test packaged resources without opening Office or activating the microphone."""
    client = app.test_client()
    for path in ('/', '/remote', '/projector', '/voice', '/api/health', '/api/search?q=isus',
                 '/api/bible/search?q=Ioan%203:16&version=ron-rccv'):
        response = client.get(path)
        if response.status_code != 200 or ('/bible/' in path and not response.get_json()):
            raise RuntimeError(f'Self-test failed for {path}')
    for query, reference in (('Ioan', 'Ioan 1:1'), ('Pslam 23', 'Psalmii 23:1'),
                             ('Ioan 3 16', 'Ioan 3:16'), ('1 Ioan 4 8', '1 Ioan 4:8')):
        hits = client.get('/api/bible/search', query_string={'q': query, 'version': 'ron-rccv'}).get_json()
        if not hits or hits[0]['ref'] != reference:
            raise RuntimeError(f'Bible search failed for {query}')
    logger.info('Operator, search, projector, remote, voice page and Bible checks passed')
    if voice:
        # Verify the packaged server, its routes and default speech model code
        # offline without binding a port, acquiring a GPU or downloading weights.
        os.environ['HF_HUB_OFFLINE'] = '1'
        config = voice_config()
        config.load()
        paths = {route.path for route in config.app.routes}
        if not {'/api/status', '/ws/transcribe', '/ws/playback-transcribe', '/api/models'} <= paths:
            raise RuntimeError('Missing speech routes')
        speech = importlib.import_module('app.voice.web_server')
        spoken = speech.local_reference_matches('Ioan trei șaisprezece')
        if not spoken or spoken[0]['reference'] != 'Ioan 3:16':
            raise RuntimeError('Spoken Bible reference lookup failed')
        importlib.import_module('transformers.models.parakeet.modeling_parakeet')
        importlib.import_module('transformers.models.whisper.modeling_whisper')
        logger.info('Voice dependencies, WebSocket routes and model code checks passed')
    return 0


def main():
    configure_logging()
    if sys.argv[1:2] == ['--voice-cli']:
        del sys.argv[1]
        prepare_runtime()
        return importlib.import_module('app.voice.realtime_asr').main()
    options = parse_options(sys.argv[1:])
    if options.register or options.unregister:
        return manage_app(remove=options.unregister, quiet=options.quiet,
                          installer_managed=options.installer_managed)
    if options.native_window and not options.headless:
        set_desktop_identity()
    bind_host = '0.0.0.0' if options.server else '127.0.0.1'
    os.environ['PPT_FINDER_BIND_HOST'] = bind_host
    os.environ['PPT_FINDER_COM_ENABLED'] = '1' if options.server or options.com else '0'
    port = options.ppt_port
    url = f'http://127.0.0.1:{port}'
    os.environ['PPT_FINDER_URL'] = url
    os.environ['PPT_VOICE_PORT'] = str(options.voice_port)
    try:
        flask_app = create_app()
        if options.self_test:
            return self_test(flask_app, options.voice)
        # Bind the real listener before creating a window; no port-selection race.
        server = make_server(bind_host, port, flask_app, threaded=True)
    except (Exception, SystemExit):
        logger.exception('PPT Finder could not start. Check the port and dependencies.')
        raise

    # Serve existing results while checking for new or changed files.
    indexer.start_reindex()

    projector_url = f'{url}/projector?code={REMOTE_ACCESS_CODE}'
    logger.info('PPT Finder: %s (workspace %s)', url, APP_DIR)
    if bind_host not in ('127.0.0.1', 'localhost'):
        logger.info('Network: http://%s:%s', get_local_ip(), port)
    serving = threading.Thread(target=server.serve_forever, name='ppt-http', daemon=True)
    serving.start()

    try:
        if options.voice:
            voice_service.start()
        if options.headless:
            serving.join()
            return
        if not options.native_window:
            threading.Thread(
                target=open_browser_windows,
                args=(url, projector_url),
                name='ppt-browser-opener',
                daemon=True,
            ).start()
            serving.join()
            return
        try:
            import webview
            bridge = DesktopBridge(projector_url)
            webview.create_window('PPT Finder', url, width=1440, height=960,
                                  resizable=True, min_size=(1000, 720), js_api=bridge)
            webview.start()
        except Exception:
            logger.exception('Native window unavailable; opening the operator console in a browser.')
            webbrowser.open(url)
            serving.join()
    except KeyboardInterrupt:
        logger.info('Server shutdown requested.')
    finally:
        voice_service.stop()
        server.shutdown()
        server.server_close()


if __name__ == '__main__':
    multiprocessing.freeze_support()
    try:
        raise SystemExit(main())
    except Exception:
        if '--self-test' not in sys.argv:
            raise
        logger.exception('Self-test failed')
        raise SystemExit(1)
