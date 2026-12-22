# Deploying Surplus Food Connect (ZeroHunger) on PythonAnywhere

This guide deploys **Surplus Food Connect** on PythonAnywhere's free Beginner plan using **SQLite** (no paid database upgrade required) and persistent storage for uploaded food photos.

---

## Step 1: Clone the Repository & Create Virtualenv
1. Log in to <https://www.pythonanywhere.com> and open a **Bash** console.
2. Check your Python version (`Django 6.0` requires Python `3.12` or newer):
   ```bash
   python3.12 --version
   ```
   *(If `python3.12` is not found, try `python3.13 --version` or `python3 --version`.)*
3. Clone the repo and install dependencies:
   ```bash
   git clone https://github.com/sachinkalasannavar19/ZeroHunger.git
   cd ZeroHunger
   python3.12 -m venv venv
   source venv/bin/activate
   pip install -r requirements.txt
   ```

## Step 2: Create `.env` on PythonAnywhere
Create `~/ZeroHunger/.env` (replace `yourusername` with your PythonAnywhere username and set a strong `SECRET_KEY`):
```bash
cat > ~/ZeroHunger/.env << 'EOF'
SECRET_KEY=change-this-to-a-long-random-secret-key
DEBUG=False
ALLOWED_HOSTS=yourusername.pythonanywhere.com
CSRF_TRUSTED_ORIGINS=https://yourusername.pythonanywhere.com
USE_SQLITE=True
DEMO_QUICK_LOGIN=False
EOF
```

## Step 3: Initialize Database, Static Files & Admin User
Run inside `~/ZeroHunger` with `venv` activated:
```bash
python manage.py migrate
python manage.py collectstatic --noinput
python manage.py createsuperuser
```

## Step 4: Configure the Web App
1. Open the **Web** tab on PythonAnywhere → **Add a new web app** → **Next** → **Manual configuration** → select **Python 3.12** (matching your `venv`).
2. In **Code**:
   - **Source code:** `/home/yourusername/ZeroHunger`
   - **Working directory:** `/home/yourusername/ZeroHunger`
3. In **Virtualenv**, enter:
   ```text
   /home/yourusername/ZeroHunger/venv
   ```
4. Click the **WSGI configuration file** link, delete its contents, and paste:
   ```python
   import os
   import sys

   path = '/home/yourusername/ZeroHunger'
   if path not in sys.path:
       sys.path.insert(0, path)

   os.environ['DJANGO_SETTINGS_MODULE'] = 'config.settings'

   from django.core.wsgi import get_wsgi_application
   application = get_wsgi_application()
   ```
5. In **Static files**, add both mappings:
   - URL: `/static/` → Directory: `/home/yourusername/ZeroHunger/staticfiles`
   - URL: `/media/` → Directory: `/home/yourusername/ZeroHunger/media`
6. Click the green **Reload yourusername.pythonanywhere.com** button at the top.

## Step 5: Open Your Live Site
Visit `https://yourusername.pythonanywhere.com`. To log in as **ZeroHunger Admin**, go to `/choose-role/` → **Admin Login** (or `/login/?next=/manage/food/`).
