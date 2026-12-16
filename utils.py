import os
import re
import uuid
from urllib.parse import quote

# ---------------------------------------------------------------------------
# Company identity
# ---------------------------------------------------------------------------
# Shown across the app: sidebar, login, facture/report/stock PDFs, Excel
# exports and the PDF footers. Stored in ``app_settings`` from Paramètres;
# these values are the defaults used when a field has not been set yet.
COMPANY_NAME_KEY = 'company_name'
COMPANY_TAGLINE_KEY = 'company_tagline'
COMPANY_ADDRESS_KEY = 'company_address'
COMPANY_ADDRESS2_KEY = 'company_address2'
COMPANY_PHONE_KEY = 'company_phone'
COMPANY_EMAIL_KEY = 'company_email'
COMPANY_INSTAGRAM_KEY = 'company_instagram'

COMPANY_DEFAULTS = {
    COMPANY_NAME_KEY: 'COCINA ESPAÑOLA',
    COMPANY_TAGLINE_KEY: 'Art MDF',
    COMPANY_ADDRESS_KEY: 'Rue Tange Center Al hirafiyin N 25',
    COMPANY_ADDRESS2_KEY: 'Imzouren AL Hoceima',
    COMPANY_PHONE_KEY: '+212 6 71 68 75 98',
    COMPANY_EMAIL_KEY: '',
    COMPANY_INSTAGRAM_KEY: 'cocinaespanola',
}


def company_info():
    """Return the configured company identity with defaults filled in."""
    info = dict(COMPANY_DEFAULTS)
    try:
        from models import AppSetting
        for key in COMPANY_DEFAULTS:
            value = AppSetting.get(key)
            if value is not None:
                info[key] = value
    except Exception:
        pass
    name = info.get(COMPANY_NAME_KEY) or COMPANY_DEFAULTS[COMPANY_NAME_KEY]
    info['name'] = name
    info['name_upper'] = name.upper()
    info['tagline'] = info.get(COMPANY_TAGLINE_KEY) or ''
    info['address'] = info.get(COMPANY_ADDRESS_KEY) or ''
    info['address2'] = info.get(COMPANY_ADDRESS2_KEY) or ''
    info['phone'] = info.get(COMPANY_PHONE_KEY) or ''
    info['email'] = info.get(COMPANY_EMAIL_KEY) or ''
    info['instagram'] = info.get(COMPANY_INSTAGRAM_KEY) or ''
    # Combined address block used when a PDF has room for one paragraph.
    info['address_full'] = ' '.join(x for x in (info['address'], info['address2']) if x)
    return info


def save_company_info(values):
    """Persist company identity fields (keys of COMPANY_DEFAULTS)."""
    from models import db, AppSetting
    for key in COMPANY_DEFAULTS:
        if key in values:
            AppSetting.set(key, (values.get(key) or '').strip())
    db.session.commit()


def reset_company_info():
    from models import db, AppSetting
    for key in COMPANY_DEFAULTS:
        AppSetting.set(key, COMPANY_DEFAULTS[key])
    db.session.commit()


# ---------------------------------------------------------------------------
# App logo
# ---------------------------------------------------------------------------
# The logo used by the app (sidebar, login, facture PDF header and report
# PDFs). An upload from Paramètres is stored under uploads/branding/ and its
# relative path saved in the ``app_settings`` table. Without an upload the
# built-in COCINA ESPAÑOLA image (static/img/logo.webp) is used.
LOGO_SETTING_KEY = 'app_logo'
LOGO_UPLOAD_SUBDIR = os.path.join('uploads', 'branding')
DEFAULT_LOGO_RELPATH = os.path.join('static', 'img', 'logo.webp')


def uploads_root():
    try:
        from flask import current_app
        return current_app.root_path
    except RuntimeError:
        return os.path.dirname(os.path.abspath(__file__))


def default_logo_path():
    return os.path.join(uploads_root(), DEFAULT_LOGO_RELPATH)


def _app_logo_relpath_from_db():
    try:
        from models import AppSetting
        return AppSetting.get(LOGO_SETTING_KEY, '') or ''
    except Exception:
        return ''


def app_logo_relpath():
    """Relative path (from the app root) of the active logo, or '' for none."""
    rel = _app_logo_relpath_from_db()
    if rel and os.path.isfile(os.path.join(uploads_root(), rel)):
        return rel
    return DEFAULT_LOGO_RELPATH if os.path.isfile(default_logo_path()) else ''


def app_logo_path():
    """Absolute filesystem path of the active logo, or '' for none."""
    rel = app_logo_relpath()
    return os.path.join(uploads_root(), rel) if rel else ''


def app_logo_version():
    """Cache-busting token that changes whenever the active logo changes."""
    path = app_logo_path()
    if not path or not os.path.isfile(path):
        return 'default'
    try:
        return f'{os.path.basename(path)}-{int(os.stat(path).st_mtime)}'
    except OSError:
        return os.path.basename(path)


def has_custom_logo():
    rel = _app_logo_relpath_from_db()
    return bool(rel) and os.path.isfile(os.path.join(uploads_root(), rel))


def save_uploaded_logo(file_storage):
    """Persist an uploaded logo file and make it the active one.

    Returns the stored relative path. The banner is content-addressed by a
    random name so browser caches never serve a stale image.
    """
    from models import db, AppSetting

    ext = os.path.splitext(file_storage.filename or '')[1].lower() or '.png'
    if ext not in ('.png', '.jpg', '.jpeg', '.gif', '.webp'):
        ext = '.png'

    folder = os.path.join(uploads_root(), LOGO_UPLOAD_SUBDIR)
    os.makedirs(folder, exist_ok=True)
    filename = 'logo_' + uuid.uuid4().hex[:12] + ext
    file_storage.save(os.path.join(folder, filename))
    rel = os.path.join(LOGO_UPLOAD_SUBDIR, filename)

    previous = _app_logo_relpath_from_db()
    AppSetting.set(LOGO_SETTING_KEY, rel)
    db.session.commit()

    # Remove the superseded upload (never the bundled default).
    if previous and previous != rel and previous.startswith(LOGO_UPLOAD_SUBDIR):
        try:
            os.remove(os.path.join(uploads_root(), previous))
        except OSError:
            pass
    return rel


def reset_logo():
    """Drop the custom logo and fall back to the bundled default."""
    from models import db, AppSetting

    previous = _app_logo_relpath_from_db()
    if previous:
        AppSetting.set(LOGO_SETTING_KEY, '')
        db.session.commit()
        if previous.startswith(LOGO_UPLOAD_SUBDIR):
            try:
                os.remove(os.path.join(uploads_root(), previous))
            except OSError:
                pass


def format_price(val, force_decimals=None):
    if val is None:
        val = 0.0
    try:
        val = float(val)
    except (ValueError, TypeError):
        val = 0.0

    if force_decimals is not None:
        show_decimals = force_decimals
    else:
        from flask_login import current_user
        from flask import session
        try:
            if current_user and current_user.is_authenticated:
                show_decimals = getattr(current_user, 'show_decimals', False)
            else:
                show_decimals = session.get('show_decimals', False)
        except Exception:
            show_decimals = False

    if show_decimals:
        return f"{val:,.2f}".replace(',', ' ')
    else:
        if val.is_integer():
            return f"{int(val):,}".replace(',', ' ')
        else:
            return f"{val:,.2f}".replace(',', ' ')


def waze_url(address):
    if not address:
        return "#"
    addr_str = str(address).strip()
    if not addr_str:
        return "#"
    # Check if address contains GPS coordinates (e.g. "35.244560, -3.931240" or "Address (35.244560, -3.931240)")
    coord_match = re.search(r'(-?\d{1,2}\.\d+)\s*,\s*(-?\d{1,3}\.\d+)', addr_str)
    if coord_match:
        lat, lon = coord_match.group(1), coord_match.group(2)
        return f"https://waze.com/ul?ll={lat},{lon}&navigate=yes"
    return f"https://waze.com/ul?q={quote(addr_str)}&navigate=yes"

