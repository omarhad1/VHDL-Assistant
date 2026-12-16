"""VHDL Assistant desktop launcher. The web UI runs locally inside pywebview."""
from pathlib import Path
import webbrowser
from generators import (HARDWARE, HARDWARE_DESCRIPTIONS, parse_entity,
    split_default, clock_candidates, generate_port_map, generate_component_port_map,
    generate_signals, generate_testbench, generate_hardware)
from catalogue import CATALOGUE
import json

ROOT = Path(__file__).resolve().parent
MANIFEST = json.loads((ROOT / 'assets' / 'manifest.json').read_text(encoding='utf-8'))


def response(fn):
    try:
        return {'ok': True, 'data': fn()}
    except (ValueError, TypeError, ArithmeticError, OSError, KeyError) as exc:
        return {'ok': False, 'error': str(exc)}


def interface(code):
    name, blocks = parse_entity(code)
    return {'name': name, 'ports': blocks.get('port', []),
            'clocks': clock_candidates(blocks),
            'generics': [{'name': n, 'type': split_default(d)[0],
                          'default': split_default(d)[1] or ''}
                         for n, d in blocks.get('generic', [])]}


class Api:
    def __init__(self):
        self._window = None

    def get_catalogue(self):
        return response(lambda: [dict(name=name, category=category, short=short,
            explanation=explanation, uses=uses, description=HARDWARE_DESCRIPTIONS[name],
            entity=HARDWARE[name][0], icon=MANIFEST[name]['svg'],
            fields=[dict(key=k, label=label, default=d[0] if isinstance(d, tuple) else d,
                         options=list(d) if isinstance(d, tuple) else None,
                         checkbox=isinstance(d, bool)) for k, label, d in HARDWARE[name][1]])
            for name, category, short, explanation, uses in CATALOGUE])

    def inspect_entity(self, code):
        return response(lambda: interface(code))

    def port_map(self, code, instance, library, automatic, component):
        return response(lambda: generate_component_port_map(code, instance, automatic)
            if component else generate_port_map(code, instance, library, automatic))

    def signals(self, code):
        return response(lambda: generate_signals(code))

    def testbench(self, code, clock, frequency, library, values):
        return response(lambda: generate_testbench(code, clock, frequency, library, values))

    def hardware(self, kind, name, parameters):
        def run():
            code = generate_hardware(kind, name, parameters)
            result = interface(code)
            result.update(code=code, notes=[line[3:] for line in code.splitlines() if line.startswith('-- ')])
            return result
        return response(run)

    def save_vhdl(self, code, name='output.vhd'):
        def save():
            import webview
            if not self._window:
                raise ValueError('Desktop window unavailable.')
            dialog = webview.FileDialog.SAVE if hasattr(webview, 'FileDialog') else webview.SAVE_DIALOG
            result = self._window.create_file_dialog(dialog, save_filename=Path(name).name,
                file_types=('VHDL files (*.vhd;*.vhdl)', 'All files (*.*)'))
            if not result:
                return False
            path = Path(result if isinstance(result, str) else result[0])
            if not path.suffix:
                path = path.with_suffix('.vhd')
            path.write_text(code, encoding='utf-8')
            return True
        return response(save)

    def github(self):
        return response(lambda: webbrowser.open('https://github.com/omarhad1/VHDL-Assistant'))


def main():
    try:
        import webview
    except ImportError:
        raise SystemExit('Install PyWebView first: python -m pip install -r requirements.txt')
    api = Api()
    api._window = webview.create_window('VHDL Assistant', str(ROOT / 'index.html'),
        js_api=api, width=1440, height=1000, min_size=(760, 560), text_select=True)
    webview.start(http_server=True)


if __name__ == '__main__':
    main()
