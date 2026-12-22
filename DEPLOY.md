# Deploying Surplus Food Connect (ZeroHunger)

Netlify only hosts static websites, so this **Django + MySQL** project is configured for **PythonAnywhere** (best free option with built-in MySQL + persistent uploaded food photos) and **Render** (best one-click GitHub auto-deploy).

---

## Option 1: PythonAnywhere (Recommended — Free MySQL + Persistent Media)

1. Create a free account at <https://www.pythonanywhere.com> and open a **Bash console**.
2. Clone your repository and create a virtual environment:
   ```bash
   git clone https://github.com/sachinkalasannavar19/ZeroHunger.git
   cd ZeroHunger
   python3 -m venv venv
   source venv/bin/activate
   pip install -r requirements.txt
   ```
3. Choose your database (both work on the free plan; **SQLite** needs zero setup):
   - **Easiest (Free, no database upgrade):** Use SQLite by setting `USE_SQLITE=True` in `.env` below.
   - **Or Free MySQL:** In the **Databases** tab, use the **MySQL** section (PostgreSQL requires a paid upgrade), set a MySQL password, and create `yourusername$surplus_food_connect`.
4. Create `~/ZeroHunger/.env` inside `~/ZeroHunger/.env` (if using SQLite, keep `USE_SQLITE=True` and omit the `DB_*` lines):
   ```env
   SECRET_KEY=replace-with-a-long-random-secret
   DEBUG=False
   ALLOWED_HOSTS=yourusername.pythonanywhere.com
   CSRF_TRUSTED_ORIGINS=https://yourusername.pythonanywhere.com
   USE_SQLITE=True
   ```
5. Run migrations, collect static files, and create an admin account:
   ```bash
   python manage.py migrate
   python manage.py collectstatic --noinput
   python manage.py createsuperuser
   ```
6. In the **Web** tab:
   - Add a **Manual configuration** Python web app.
   - Set **Virtualenv** to `/home/yourusername/ZeroHunger/venv`.
   - Set **WSGI configuration file** to load `config.wsgi`:
     ```python
     import os, sys
     path = '/home/yourusername/ZeroHunger'
     if path not in sys.path:
         sys.path.insert(0, path)
     os.environ['DJANGO_SETTINGS_MODULE'] = 'config.settings'
     from django.core.wsgi import get_wsgi_application
     application = get_wsgi_application()
     ```
   - Add **Static files** mappings:
     - `/static/` -> `/home/yourusername/ZeroHunger/staticfiles`
     - `/media/` -> `/home/yourusername/ZeroHunger/media`
   - Click **Reload**.

---

## Option 2: Render (One-Click Blueprint from GitHub)

1. Go to <https://dashboard.render.com> → **New +** → **Blueprint**.
2. Connect your GitHub repository (`sachinkalasannavar19/ZeroHunger`).
3. Render automatically reads `render.yaml`, installs dependencies, runs `collectstatic` and `migrate`, and starts `gunicorn`.
4. Open the **Shell** tab on Render after deploy to create your admin user:
   ```bash
   python manage.py createsuperuser
   ```

---

## Option 3: Railway (Django + Managed MySQL)

1. Go to <https://railway.com> → **New Project** → **Deploy from GitHub repo** → select `sachinkalasannavar19/ZeroHunger`.
2. Click **+ New** → **Database** → **Add MySQL** in the same Railway project.
3. Open your Django service's **Variables** tab and add:
   - `SECRET_KEY` = any long random string
   - `DEBUG` = `False`
   - `USE_SQLITE` = `False`
   - `DEMO_QUICK_LOGIN` = `False`
   - Reference the MySQL variables from your MySQL service (or copy `MYSQLHOST`, `MYSQLPORT`, `MYSQLDATABASE`, `MYSQLUSER`, `MYSQLPASSWORD` — `config/settings.py` reads them automatically).
4. In **Settings** → **Networking**, click **Generate Domain** (`RAILWAY_PUBLIC_DOMAIN` is picked up automatically in `ALLOWED_HOSTS` and `CSRF_TRUSTED_ORIGINS`).
5. Railway uses `railway.json` to run `migrate`, `collectstatic`, and `gunicorn` automatically.
6. Create your admin user using the Railway CLI or service shell:
   ```bash
   python manage.py createsuperuser
   ```
