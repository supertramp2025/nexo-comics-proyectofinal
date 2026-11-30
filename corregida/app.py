import json
import logging
from datetime import datetime, timezone
import secrets
import sqlite3
from functools import wraps
from pathlib import Path
from flask import (Flask, abort, flash, g, redirect, render_template, request,
                   session, url_for)
from werkzeug.security import generate_password_hash, check_password_hash

BASE = Path(__file__).resolve().parent


def create_app(config=None):
    app = Flask(__name__, root_path=str(BASE))
    app.config.update(SECRET_KEY=secrets.token_hex(32),
                      DATABASE=str(BASE / 'instance' / 'nexo.sqlite3'),
                      SESSION_COOKIE_HTTPONLY=True, SESSION_COOKIE_SAMESITE='Lax',
                      MAX_CONTENT_LENGTH=64 * 1024)
    if config:
        app.config.update(config)
    Path(app.config['DATABASE']).parent.mkdir(parents=True, exist_ok=True)

    request_logger = logging.Logger('nexo_comics.requests')
    request_logger.setLevel(logging.INFO)
    request_log_path = Path(app.config['DATABASE']).parent / 'requests.log'
    request_handler = logging.FileHandler(request_log_path, encoding='utf-8', delay=True)
    request_handler.setFormatter(logging.Formatter('%(message)s'))
    request_logger.addHandler(request_handler)

    @app.after_request
    def log_request(response):
        try:
            request_logger.info(json.dumps({
                'timestamp': datetime.now(timezone.utc).isoformat(),
                'remote_addr': request.remote_addr,
                'method': request.method,
                'path': request.path,
                'query_string': request.query_string.decode('ascii', errors='backslashreplace'),
                'status': response.status_code,
            }, ensure_ascii=True))
        except OSError:
            app.logger.warning('No se pudo escribir el registro de solicitudes.')
        return response

    def db():
        if 'db' not in g:
            g.db = sqlite3.connect(app.config['DATABASE'])
            g.db.row_factory = sqlite3.Row
            g.db.execute('PRAGMA foreign_keys = ON')
        return g.db

    @app.teardown_appcontext
    def close_db(_error):
        connection = g.pop('db', None)
        if connection is not None:
            connection.close()

    with app.app_context():
        db().executescript((BASE / 'schema.sql').read_text(encoding='utf-8'))
        db().commit()

    @app.context_processor
    def inject_csrf():
        if 'csrf' not in session:
            session['csrf'] = secrets.token_hex(32)
        return {'csrf_token': session['csrf']}

    @app.before_request
    def check_csrf():
        if request.method == 'POST':
            expected = session.get('csrf', '')
            actual = request.form.get('csrf_token', '')
            if not expected or not secrets.compare_digest(expected.encode(), actual.encode()):
                abort(400)

    @app.after_request
    def headers(response):
        response.headers['X-Content-Type-Options'] = 'nosniff'
        response.headers['X-Frame-Options'] = 'DENY'
        response.headers['Referrer-Policy'] = 'no-referrer'
        response.headers['Cache-Control'] = 'no-store'
        response.headers['Content-Security-Policy'] = "default-src 'none'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'"
        return response

    def login_required(fn):
        @wraps(fn)
        def wrapped(*args, **kwargs):
            if 'cliente_id' not in session:
                return redirect(url_for('login'))
            return fn(*args, **kwargs)
        return wrapped

    @app.get('/')
    def index():
        comics = db().execute('SELECT * FROM comics ORDER BY id').fetchall()
        return render_template('catalogo.html', comics=comics, q='')

    @app.get('/buscar')
    def buscar():
        q = request.args.get('q', '')[:250]
        comics = db().execute('SELECT * FROM comics WHERE titulo LIKE ? ORDER BY id', ('%' + q + '%',)).fetchall()
        return render_template('catalogo.html', comics=comics, q=q)

    @app.get('/vista-previa')
    def preview():
        mensaje = request.args.get('mensaje', '')[:2000]
        return render_template('preview.html', mensaje=mensaje)

    @app.route('/registro', methods=['GET', 'POST'])
    def registro():
        if request.method == 'POST':
            nombre = request.form.get('nombre', '').strip()
            email = request.form.get('email', '').strip().lower()
            direccion = request.form.get('direccion', '').strip()
            password = request.form.get('password', '')
            if not (1 <= len(nombre) <= 120 and 3 <= len(email) <= 254 and '@' in email
                    and 1 <= len(direccion) <= 500 and 8 <= len(password) <= 128):
                flash('Revisa los datos. La contraseña debe tener entre 8 y 128 caracteres.')
                return render_template('registro.html'), 400
            try:
                db().execute('INSERT INTO clientes(nombre,email,direccion,password_hash) VALUES (?,?,?,?)',
                             (nombre, email, direccion, generate_password_hash(password)))
                db().commit()
            except sqlite3.IntegrityError:
                db().rollback()
                flash('No se pudo crear la cuenta. Usa otro correo electrónico.')
                return render_template('registro.html'), 400
            flash('Cuenta creada. Ya puedes iniciar sesión.')
            return redirect(url_for('login'))
        return render_template('registro.html')

    @app.route('/ingresar', methods=['GET', 'POST'])
    def login():
        if request.method == 'POST':
            email = request.form.get('email', '').strip().lower()
            password = request.form.get('password', '')
            cliente = db().execute('SELECT * FROM clientes WHERE email = ?', (email,)).fetchone()
            if cliente and len(password) <= 128 and check_password_hash(cliente['password_hash'], password):
                session.clear()
                session['cliente_id'] = cliente['id']
                return redirect(url_for('perfil', cliente_id=cliente['id']))
            flash('Correo electrónico o contraseña incorrectos.')
            return render_template('login.html'), 401
        return render_template('login.html')

    @app.post('/salir')
    def logout():
        session.clear()
        return redirect(url_for('index'))

    @app.get('/clientes/<int:cliente_id>')
    @login_required
    def perfil(cliente_id):
        if cliente_id != session['cliente_id']:
            abort(403)
        cliente = db().execute('SELECT id,nombre,email,direccion FROM clientes WHERE id = ?',
                               (cliente_id,)).fetchone()
        if cliente is None:
            abort(404)
        compras = db().execute('''SELECT co.titulo, p.cantidad, p.precio_centavos,
                       p.fecha FROM compras p JOIN comics co ON co.id=p.comic_id
                       WHERE p.cliente_id=? ORDER BY p.id DESC''', (cliente_id,)).fetchall()
        return render_template('perfil.html', cliente=cliente, compras=compras)

    @app.post('/comprar/<int:comic_id>')
    @login_required
    def comprar(comic_id):
        comic = db().execute('SELECT * FROM comics WHERE id=?', (comic_id,)).fetchone()
        if comic is None:
            abort(404)
        cantidad = request.form.get('cantidad', type=int)
        if cantidad is None or not 1 <= cantidad <= 10:
            abort(400)
        db().execute('INSERT INTO compras(cliente_id,comic_id,cantidad,precio_centavos) VALUES (?,?,?,?)',
                     (session['cliente_id'], comic_id, cantidad, comic['precio_centavos']))
        db().commit()
        flash('Compra registrada. No se realizó ningún cobro.')
        return redirect(url_for('perfil', cliente_id=session['cliente_id']))

    @app.template_filter('dinero')
    def dinero(centavos):
        return f'${centavos / 100:.2f} MXN'

    @app.errorhandler(400)
    @app.errorhandler(403)
    @app.errorhandler(404)
    @app.errorhandler(413)
    @app.errorhandler(500)
    def error_page(error):
        mensajes = {400:'Solicitud no válida.', 403:'No tienes permiso para ver este recurso.',
                    404:'No se encontró el recurso.', 413:'La solicitud es demasiado grande.',
                    500:'Ocurrió un error interno.'}
        return render_template('error.html', mensaje=mensajes[error.code]), error.code

    return app


if __name__ == '__main__':
    create_app().run(host='127.0.0.1', port=5000, debug=False)
