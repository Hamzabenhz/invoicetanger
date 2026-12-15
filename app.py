import os
import re
import tempfile
from flask import Flask
from flask_login import LoginManager
from flask_wtf.csrf import CSRFProtect
from werkzeug.middleware.proxy_fix import ProxyFix
from models import db, User
from config import config
from routes import register_blueprints
from utils import format_price, waze_url, company_info, app_logo_version


def _mask_url(url_str):
    if not url_str:
        return ""
    return re.sub(r'://([^:]+):([^@]+)@', r'://\1:****@', url_str)


def create_app(config_name=None):
    if config_name is None:
        if os.environ.get("FLASK_CONFIG"):
            config_name = os.environ.get("FLASK_CONFIG")
        elif os.environ.get("DATABASE_URL"):
            config_name = "production"
        else:
            config_name = "development"

    app = Flask(__name__)
    selected_config_cls = config.get(config_name, config['default'])
    app.config.from_object(selected_config_cls)
    if selected_config_cls.__name__ == 'ProductionConfig':
        app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1)

    uri = app.config.get('SQLALCHEMY_DATABASE_URI', '')
    masked_uri = _mask_url(uri)
    engine_name = 'postgresql' if uri.startswith('postgresql') else ('sqlite' if uri.startswith('sqlite') else 'unknown')
    
    os.makedirs(app.config["UPLOAD_FOLDER"], exist_ok=True)
    os.makedirs(app.config["REPORT_FOLDER"], exist_ok=True)
    os.makedirs(os.path.join(app.root_path, 'database'), exist_ok=True)

    db.init_app(app)
    csrf = CSRFProtect(app)

    login_manager = LoginManager()
    login_manager.login_view = 'auth.login'
    login_manager.login_message = 'Veuillez vous connecter.'
    login_manager.login_message_category = 'warning'
    login_manager.init_app(app)

    @login_manager.user_loader
    def load_user(user_id):
        return User.query.get(int(user_id))

    app.jinja_env.filters['format_price'] = format_price
    app.jinja_env.globals['format_price'] = format_price
    app.jinja_env.filters['waze_url'] = waze_url
    app.jinja_env.globals['waze_url'] = waze_url

    @app.context_processor
    def inject_globals():
        from models import Person, PaymentMethod, TransactionDescription
        from idempotency import generate_request_token
        from flask_login import current_user
        show_dec = False
        try:
            if current_user and current_user.is_authenticated:
                show_dec = getattr(current_user, 'show_decimals', False)
        except Exception:
            pass
        return {
            'all_persons': Person.query.order_by(Person.name).all(),
            'all_payment_methods': PaymentMethod.query.order_by(PaymentMethod.name).all(),
            'all_descriptions': TransactionDescription.query.order_by(TransactionDescription.sort_order.asc(), TransactionDescription.id.asc()).all(),
            'request_token': generate_request_token,
            'format_price': format_price,
            'show_decimals': show_dec,
            'company': company_info(),
            'logo_version': app_logo_version(),
        }

    register_blueprints(app)

    with app.app_context():
        try:
            db.create_all()
        except Exception as e:
            print("DB CREATE_ALL WARNING:", e)

        try:
            from sqlalchemy import inspect, text
            inspector = inspect(db.engine)
            table_names = inspector.get_table_names()
            if 'users' in table_names:
                columns = [c['name'] for c in inspector.get_columns('users')]
                if 'show_decimals' not in columns:
                    try:
                        with db.engine.begin() as conn:
                            conn.execute(text("ALTER TABLE users ADD COLUMN show_decimals BOOLEAN DEFAULT FALSE"))
                    except Exception as ex_col:
                        print("MIGRATION WARNING (show_decimals):", ex_col)

                if 'show_daily_totals' not in columns:
                    try:
                        with db.engine.begin() as conn:
                            conn.execute(text("ALTER TABLE users ADD COLUMN show_daily_totals BOOLEAN DEFAULT FALSE"))
                    except Exception as ex_col:
                        print("MIGRATION WARNING (show_daily_totals):", ex_col)

            if 'transaction_descriptions' in table_names:
                columns = [c['name'] for c in inspector.get_columns('transaction_descriptions')]
                if 'sort_order' not in columns:
                    try:
                        with db.engine.begin() as conn:
                            conn.execute(text("ALTER TABLE transaction_descriptions ADD COLUMN sort_order INTEGER DEFAULT 0"))
                            if 'position' in columns:
                                conn.execute(text("UPDATE transaction_descriptions SET sort_order = position WHERE sort_order = 0 OR sort_order IS NULL"))
                    except Exception as ex_col:
                        print("MIGRATION WARNING (transaction_descriptions.sort_order):", ex_col)

                if 'position' not in columns:
                    try:
                        with db.engine.begin() as conn:
                            conn.execute(text("ALTER TABLE transaction_descriptions ADD COLUMN position INTEGER DEFAULT 0"))
                    except Exception as ex_col:
                        print("MIGRATION WARNING (transaction_descriptions.position):", ex_col)

            if 'invoices' in table_names:
                columns = [c['name'] for c in inspector.get_columns('invoices')]
                if 'client_address' not in columns:
                    try:
                        with db.engine.begin() as conn:
                            conn.execute(text("ALTER TABLE invoices ADD COLUMN client_address VARCHAR DEFAULT ''"))
                    except Exception as ex_col:
                        print("MIGRATION WARNING (invoices.client_address):", ex_col)

                if 'client_phone' not in columns:
                    try:
                        with db.engine.begin() as conn:
                            conn.execute(text("ALTER TABLE invoices ADD COLUMN client_phone VARCHAR DEFAULT ''"))
                    except Exception as ex_col:
                        print("MIGRATION WARNING (invoices.client_phone):", ex_col)

                if 'client_address_details' not in columns:
                    try:
                        with db.engine.begin() as conn:
                            conn.execute(text("ALTER TABLE invoices ADD COLUMN client_address_details VARCHAR DEFAULT ''"))
                    except Exception as ex_col:
                        print("MIGRATION WARNING (invoices.client_address_details):", ex_col)

            _seed_defaults()
        except Exception as e:
            print("=" * 60)
            print("DATABASE INITIALIZATION / SEEDING WARNING:", e)
            print("=" * 60)

        db_host = "None"
        db_name = "None"
        if uri.startswith('postgresql'):
            try:
                from sqlalchemy.engine import make_url
                parsed = make_url(uri)
                db_host = parsed.host or "None"
                db_name = parsed.database or "None"
            except Exception:
                db_host = str(db.engine.url.host)
                db_name = str(db.engine.url.database)
        elif uri.startswith('sqlite'):
            db_name = uri

        print("==================================================")
        print(f"ACTIVE CONFIG:\n{selected_config_cls.__name__}\n")
        print(f"DATABASE URL:\n{masked_uri}\n")
        print(f"DATABASE ENGINE:\n{engine_name}\n")
        print(f"HOST:\n{db_host}\n")
        print(f"DATABASE:\n{db_name}")
        print("==================================================")

        if os.environ.get('DATABASE_URL') and engine_name == 'sqlite':
            print("\n" + "=" * 50)
            print("ERROR:\nApplication is still running on SQLite.\n\nDATABASE_URL exists but ProductionConfig was not selected.")
            print("=" * 50 + "\n")

        if engine_name == 'postgresql':
            from sqlalchemy import text
            try:
                current_db = db.session.execute(text("SELECT current_database()")).scalar()
                current_u = db.session.execute(text("SELECT current_user")).scalar()
                db_ver = db.session.execute(text("SELECT version()")).scalar()
                print("Current DB:", current_db)
                print("Current User:", current_u)
                print("Version:", db_ver)
            except Exception as e:
                print("Diagnostic Query Error:", e)

    return app


def _seed_defaults():
    from models import PaymentMethod, User, TransactionDescription

    if PaymentMethod.query.count() == 0:
        methods = ['Espèces', 'Banque', 'Carte de crédit', 'Virement', 'Paiement mobile']
        for m in methods:
            db.session.add(PaymentMethod(name=m))

    if User.query.count() == 0:
        admin_password = os.environ.get('ADMIN_PASSWORD')
        if not admin_password:
            raise RuntimeError('ADMIN_PASSWORD must be set before creating the initial admin user.')
        u = User(username='admin')
        u.set_password(admin_password)
        db.session.add(u)

    default_descriptions = [
        "White sperit",
        "Transport",
        "Gasoil",
        "Manta",
        "Wifi",
        "Temu",
        "Main D'eouver",
        "verre",
        "Haut",
        "Vis",
    ]
    for idx, desc_name in enumerate(default_descriptions, start=1):
        existing = TransactionDescription.query.filter_by(name=desc_name).first()
        if not existing:
            db.session.add(TransactionDescription(name=desc_name, sort_order=idx, position=idx))
        else:
            if not existing.sort_order:
                existing.sort_order = idx
            if not existing.position:
                existing.position = idx

    db.session.commit()


app = create_app()

if __name__ == '__main__':
    use_ssl = os.environ.get('FLASK_SSL', '').lower() in ('1', 'true', 'yes', 'adhoc')
    ssl_ctx = 'adhoc' if use_ssl else None
    # PORT lets tooling (and platforms that inject it) pick the port; local
    # runs keep the familiar 5000.
    run_port = int(os.environ.get('PORT', 5000))
    app.run(
        debug=app.config.get('DEBUG', False),
        host='0.0.0.0',
        port=run_port,
        ssl_context=ssl_ctx,
        use_reloader=app.config.get('DEBUG', False),
    )
