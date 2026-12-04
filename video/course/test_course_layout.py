"""US-27: every general-purpose template draws its content inside the board, in a real rendered frame.

Renders one frame per template with Remotion (the course entry point) and checks pixels, like
video/test_layout.py does for captions. Skipped when Node or the Remotion packages are missing.
Written before the implementation (TDD red).
"""
import json
import importlib.util
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
REMOTION = HERE.parent / 'remotion'
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))

BOARD = (24, 262, 590, 556)  # x0, y0, x1, y1 of the board, from video/remotion/src/theme.ts


def everything_revealed(name, props):
    import templates
    events = [{'t': 0.0, 'action': a, 'arg': arg} for a, arg in templates.reveal_all(name, props)]
    return {'fps': 24, 'durationInFrames': 48, 'audio': 'silence.wav', 'title': f'Layout check: {name}',
            'sources': 'Sources: test', 'template': name, 'props': props,
            'words': [{'text': 'Check', 'start': 0.0, 'end': 1.0}], 'events': events, 'energy': []}


def still(props, tmp, frame=40):
    import render_course
    (tmp / 'props.json').write_text(json.dumps(props), encoding='utf-8')
    out = tmp / 'frame.png'
    browser = os.environ.get('CLIPCADEMY_LAYOUT_TEST_BROWSER')
    result = subprocess.run(
        [shutil.which('npx'), 'remotion', 'still', 'course/index.ts', 'CourseClip', str(out), f'--frame={frame}',
         f'--props={tmp / "props.json"}', f'--port={render_course.free_port()}', '--log=error',
         *([f'--browser-executable={browser}'] if browser else [])],
        cwd=REMOTION, env={**os.environ, 'TMPDIR': str(tmp), 'TEMP': str(tmp), 'TMP': str(tmp)},
        capture_output=True, text=True, encoding='utf-8', errors='replace', timeout=90)
    if result.returncode:
        raise RuntimeError(f'Remotion still exited {result.returncode}:\n{result.stdout}\n{result.stderr}')
    from PIL import Image
    return Image.open(out).convert('RGB')


def ink(p):
    return all(c < 90 for c in p)


@unittest.skipUnless(shutil.which('npx') and (REMOTION / 'node_modules').exists() and
                     importlib.util.find_spec('PIL'), 'needs Node, Remotion packages, and Pillow')
class TemplatesDrawInsideTheBoard(unittest.TestCase):
    def test_refresh_styles_draw_at_spoken_cues_and_keep_caption_band(self):
        import templates
        base = everything_revealed('steps', templates.SAMPLE_PROPS['steps'])
        base['events'].append({'t': 1, 'action': 'prop', 'arg': 'beaker'})
        base['words'] = [{'text': 'Caption', 'start': 0, 'end': 2}]
        with tempfile.TemporaryDirectory() as tmp:
            folder = Path(tmp)
            before = still({**base, 'visualStyle': 'props'}, folder, frame=12)
            after = still({**base, 'visualStyle': 'props'}, folder, frame=40)
            self.assertNotEqual(before.getpixel((206, 736)), after.getpixel((206, 736)))
            whiteboard = still({**base, 'visualStyle': 'whiteboard', 'character': 'detective'}, folder)
            self.assertGreater(sum(min(whiteboard.getpixel((x, y))) > 244
                                   for x in range(30, 580, 5) for y in range(277, 540, 5)), 200)
            for image in (after, whiteboard):
                self.assertGreater(sum(ink(image.getpixel((x, y)))
                                       for x in range(35, 565, 4) for y in range(785, 980, 4)), 100)

    def test_each_template(self):
        import templates
        for name, props in templates.SAMPLE_PROPS.items():
            with self.subTest(template=name), tempfile.TemporaryDirectory() as tmp:
                image = still(everything_revealed(name, props), Path(tmp))
                px = image.load()
                x0, y0, x1, y1 = BOARD
                inside = sum(ink(px[x, y]) for x in range(x0 + 16, x1 - 16, 3) for y in range(y0 + 16, y1 - 16, 3))
                self.assertGreater(inside, 150, f'{name}: almost nothing drawn on the board')
                # Just right of the board (before the side buttons' zone) must be plain sky: no overflowing text.
                outside = [(x, y) for x in range(x1 + 8, 640, 2) for y in range(y0 + 10, y1 - 10, 2)
                           if ink(px[x, y]) or all(c > 245 for c in px[x, y])]
                self.assertEqual(outside, [], f'{name}: board content spills past the right edge')


if __name__ == '__main__':
    unittest.main()
