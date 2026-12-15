"""Progressive Web App plumbing: manifest, icons and service worker.

The manifest, the app icons and the service worker are generated from the
settings stored in Paramètres (company name + logo), so installing the app on a
phone or desktop picks up the same branding as the web interface.
"""
import json
import os
from io import BytesIO

from flask import (Blueprint, Response, make_response, render_template, request,
                   send_file, url_for)

from utils import company_info, app_logo_path, app_logo_version

pwa_bp = Blueprint('pwa', __name__)

# Bump when the service worker strategy changes; the browser then installs
# the new worker and the in-app update banner appears.
SW_VERSION = '1.2.0'

THEME_COLOR = '#0d6efd'
BACKGROUND_COLOR = '#ffffff'

# Pages cached when the worker installs, so the shell works on a fresh install.
# Authenticated pages are fetched without credentials at install time, so for
# signed-in users they are cached the moment they are visited (see the fetch
# handler) and refreshed in the background (stale-while-revalidate).
PRECACHE_PATHS = (
    '/offline',
    '/login',
    '/static/css/style.css',
    '/static/js/pwa.js',
    '/manifest.webmanifest',
)

ICON_SIZES = (48, 72, 96, 128, 144, 152, 167, 180, 192, 256, 384, 512)

# ---------------------------------------------------------------------------
# Icons
# ---------------------------------------------------------------------------
# When no logo has been uploaded the icon falls back to a simple wallet-like
# glyph, matching the placeholder shown in the sidebar.


def _fallback_icon(size, background=BACKGROUND_COLOR, foreground='#0d6efd', padding=0.22):
    """Render the wallet glyph as a PNG with the requested padding."""
    from PIL import Image, ImageDraw

    scale = 4  # supersample for smooth edges
    big = size * scale
    img = Image.new('RGB', (big, big), background)
    draw = ImageDraw.Draw(img)

    inset = int(big * padding)
    glyph = big - 2 * inset
    # The 16x16 glyph is drawn as a rectangle block plus a rounded body; a
    # simple filled rounded rectangle with a card slot reads well at all sizes.
    radius = int(glyph * 0.16)
    draw.rounded_rectangle(
        [inset, inset, inset + glyph, inset + glyph],
        radius=radius,
        fill=foreground,
    )
    draw.rounded_rectangle(
        [inset, inset, inset + glyph, inset + int(glyph * 0.28)],
        radius=radius,
        fill=background,
    )
    img = img.resize((size, size), Image.LANCZOS)
    buf = BytesIO()
    img.save(buf, 'PNG', optimize=True)
    buf.seek(0)
    return buf


def _make_icon(size, maskable=False):
    """Logo centred on a background, or the fallback glyph."""
    from PIL import Image, ImageDraw

    path = app_logo_path()
    background = BACKGROUND_COLOR
    if path and os.path.isfile(path):
        try:
            with Image.open(path) as src:
                logo = src.convert('RGBA')
            has_alpha = logo.getextrema()[3][0] < 250  # transparent pixels present
            # Maskable icons need the artwork inside the 80% safe zone.
            content_ratio = 0.62 if maskable else 0.92
            canvas = Image.new('RGBA', (size, size), (0, 0, 0, 0))
            target = int(size * content_ratio)
            ratio = min(target / logo.width, target / logo.height)
            new_size = (max(1, int(logo.width * ratio)), max(1, int(logo.height * ratio)))
            logo = logo.resize(new_size, Image.LANCZOS)
            offset = ((size - new_size[0]) // 2, (size - new_size[1]) // 2)
            canvas.paste(logo, offset, logo)
            if has_alpha:
                # Keep transparency ("any" icons) so the artwork is not lost on
                # the home screen; maskable icons still need an opaque square,
                # because the platform crops them to an arbitrary shape.
                target = Image.new('RGBA', (size, size), (0, 0, 0, 0)) if not maskable                     else Image.new('RGB', (size, size), background)
                if maskable:
                    target.paste(canvas, (0, 0), canvas)
                else:
                    target.alpha_composite(canvas)
                buf = BytesIO()
                target.save(buf, 'PNG', optimize=True)
            else:
                flat = Image.new('RGB', (size, size), background)
                flat.paste(canvas, (0, 0), canvas)
                buf = BytesIO()
                flat.save(buf, 'PNG', optimize=True)
            buf.seek(0)
            return buf
        except Exception:
            pass
    return _fallback_icon(size, background=background)


# ---------------------------------------------------------------------------
# Manifest
# ---------------------------------------------------------------------------
@pwa_bp.route('/manifest.webmanifest')
def manifest():
    info = company_info()
    name = info['name']
    short_name = (name[:12] + '…') if len(name) > 13 else name

    logo_ver = app_logo_version()

    def icon(size, purpose='any', path=None):
        return {
            'src': url_for('pwa.icon', size=size, purpose=purpose, v=logo_ver, _external=False),
            'sizes': f'{size}x{size}',
            'type': 'image/png',
            'purpose': purpose,
            **({'path': path} if path else {}),
        }

    icons = [icon(size) for size in ICON_SIZES]
    icons += [icon(size, purpose='maskable') for size in (192, 512)]

    manifest = {
        'id': '/',
        'name': name,
        'short_name': short_name,
        'description': info['tagline'] or 'Gestion des finances et stock',
        'lang': 'fr',
        'dir': 'ltr',
        'start_url': '/',
        'scope': '/',
        'display': 'standalone',
        'display_override': ['standalone', 'minimal-ui'],
        'orientation': 'any',
        'background_color': BACKGROUND_COLOR,
        'theme_color': THEME_COLOR,
        'categories': ['business', 'finance', 'productivity'],
        'icons': icons,
        'shortcuts': [
            {'name': 'Nouvelle facture', 'short_name': 'Facture',
             'url': '/invoices/new', 'icons': [icon(96)]},
            {'name': 'Transactions', 'short_name': 'Transactions',
             'url': '/transactions', 'icons': [icon(96)]},
            {'name': 'Tableau de bord', 'short_name': 'Accueil',
             'url': '/', 'icons': [icon(96)]},
        ],
    }
    resp = make_response(json.dumps(manifest, ensure_ascii=False, indent=2))
    resp.headers['Content-Type'] = 'application/manifest+json'
    resp.headers['Cache-Control'] = 'no-cache, must-revalidate'
    return resp


@pwa_bp.route('/icons/<int:size>.png')
def icon(size):
    purpose = request.args.get('purpose', 'any')
    if size not in ICON_SIZES:
        return Response(status=404)
    buf = _make_icon(size, maskable=(purpose == 'maskable'))
    has_version = bool(request.args.get('v'))
    resp = send_file(buf, mimetype='image/png', max_age=86400 if has_version else 0, conditional=True)
    resp.headers['Cache-Control'] = 'public, max-age=86400' if has_version else 'no-cache, must-revalidate'
    return resp


# ---------------------------------------------------------------------------
# Service worker
# ---------------------------------------------------------------------------
@pwa_bp.route('/service-worker.js')
def service_worker():
    info = company_info()
    theme = THEME_COLOR
    version = f'{SW_VERSION}-{info["name"]}-{app_logo_version()}'
    body = render_template(
        'pwa/service-worker.js',
        version=version,
        precache=list(PRECACHE_PATHS),
        offline_url=url_for('pwa.offline'),
        theme_color=theme,
    )
    resp = make_response(body)
    resp.headers['Content-Type'] = 'application/javascript; charset=utf-8'
    # The worker must always be revalidated so updates are picked up promptly.
    resp.headers['Cache-Control'] = 'no-cache, no-store, must-revalidate'
    resp.headers['Service-Worker-Allowed'] = '/'
    return resp


@pwa_bp.route('/offline')
def offline():
    return render_template('offline.html')
