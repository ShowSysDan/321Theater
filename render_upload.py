#!/usr/bin/env python3
"""Work on UPLOADED content in a process of its own (3.101.0).

  render():  HTML → PDF, for pages built around an uploaded text, image or SVG
  repair():  a damaged or edit-protected PDF → a plain PDF

Both can cost any amount of time or memory, so the limits below end this
process, never a web worker. Loads data: URLs only. Never imports app.py; the
parent gives an environment without the app's secrets.
"""
import base64
import io
import re
import resource
import subprocess
import sys

_CPU_S = 30
_WALL_S = 75
_MEMORY = 2 * 1024 ** 3
_OUT_MAX = 100 * 1024 * 1024
_LONG_SIDE = 3600       # pixels: about 450 dpi on a letter page


class Busy(Exception):
    """Stopped by the clock on the wall, not by its own cost: the same work
    can succeed at a different time."""


def _run(mode, data, env, out_max=_OUT_MAX):
    try:
        r = subprocess.run([sys.executable, __file__, mode], input=data,
                           stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                           timeout=_WALL_S, env=env)
    except subprocess.TimeoutExpired:
        raise Busy() from None
    except OSError:
        return None
    if r.returncode != 0 or not r.stdout.startswith(b'%PDF') or len(r.stdout) > out_max:
        return None
    return r.stdout


def render(html, env):
    """PDF bytes, or None when the page could not be made within the limits."""
    return _run('render', html.encode('utf-8', 'replace'), env)


def repair(data, env):
    """A PDF that has no encryption and a sound structure, or None (needs a
    password, not a PDF, or past the limits)."""
    if b'%PDF-' not in data[:1024]:
        return None
    # The caller reads the result in its own process: a file that grows much
    # there would only move the problem.
    return _run('repair', data, env, len(data) + 16 * 1024 * 1024)


def _smaller(m):
    """A picture larger than the page can show, except JPEG (used as it is),
    is made smaller: its conversion is the slow part."""
    from PIL import Image, ImageOps
    try:
        im = Image.open(io.BytesIO(base64.b64decode(m[1])),
                        formats=('PNG', 'GIF', 'BMP', 'WEBP', 'TIFF'))
        if max(im.size) <= _LONG_SIDE:
            return m[0]
        im = ImageOps.exif_transpose(im)
        alpha = 'A' in im.getbands() or 'transparency' in im.info
        im = im.convert('RGBA' if alpha else 'RGB')
        im.thumbnail((_LONG_SIDE, _LONG_SIDE))
        out = io.BytesIO()
        im.save(out, *(('PNG',) if alpha else ('JPEG',)), **({} if alpha else {'quality': 90}))
    except Exception:
        return m[0]
    return (f'src="data:image/{"png" if alpha else "jpeg"};base64,'
            f'{base64.b64encode(out.getvalue()).decode()}"')


def data_only_fetcher():
    """THE WeasyPrint URL fetcher for uploaded or typed content: inline data:
    URLs and nothing else, so it can never make the server request an address
    or read a local file."""
    from weasyprint.urls import URLFetcher
    return URLFetcher(allowed_protocols=('data',), allow_redirects=False)


def _child(mode):
    resource.setrlimit(resource.RLIMIT_CPU, (_CPU_S, _CPU_S + 2))
    resource.setrlimit(resource.RLIMIT_AS, (_MEMORY, _MEMORY))
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    data = sys.stdin.buffer.read()
    if mode == 'repair':
        import fitz
        fitz.TOOLS.mupdf_display_errors(False)
        with fitz.open(stream=data, filetype='pdf') as doc:
            if not doc.is_pdf or (doc.needs_pass and not doc.authenticate('')) or not doc.page_count:
                sys.exit(3)
            pdf = doc.tobytes(encryption=fitz.PDF_ENCRYPT_NONE, garbage=3)
    else:
        html = re.sub(r'src="data:image/[^";,]*;base64,([A-Za-z0-9+/=]+)"', _smaller, data.decode('utf-8'))
        from weasyprint import HTML
        pdf = HTML(string=html, url_fetcher=data_only_fetcher()).write_pdf()
    sys.stdout.buffer.write(pdf)


if __name__ == '__main__':
    _child(sys.argv[1])
