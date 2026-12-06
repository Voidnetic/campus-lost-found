# Putting the site online with PythonAnywhere

This takes about 20 minutes. The free "Beginner" plan is enough. The site will be at `https://YOURNAME.pythonanywhere.com`, where `YOURNAME` is the username you sign up with.

In every step below, replace `YOURNAME` with your PythonAnywhere username.

## 1. Create the account

1. Go to <https://www.pythonanywhere.com> and click **Pricing & signup** → **Create a Beginner account**.
2. Pick the username carefully: it becomes the web address.
3. Confirm your email.

## 2. Download the code and install the libraries

1. Open the **Consoles** tab and click **Bash**. A black terminal opens in the browser.
2. Download the project:

   ```bash
   git clone https://github.com/saraliaqatjanjuaa/Campus-lost-and-found.git campus-lost-found
   ```

3. Create a Python environment and install the libraries (takes a minute or two):

   ```bash
   mkvirtualenv --python=/usr/bin/python3.13 venv
   ```

   ```bash
   cd ~/campus-lost-found && pip install -r requirements.txt
   ```

   If `python3.13` is not found, use `/usr/bin/python3.12` instead (Django 6 needs Python 3.12 or newer). If neither exists, go to the **Account** tab → **System image** and pick the newest image, then try again in a new Bash console.

## 3. Create the settings file (`.env`)

1. In the same Bash console, make a secret key and copy the line it prints:

   ```bash
   python -c "import secrets; print(secrets.token_urlsafe(50))"
   ```

2. Open the **Files** tab → `campus-lost-found` folder. In the "New file" box type `.env` and click **New file**.
3. Paste this in, put your secret key and username in, then click **Save**:

   ```
   DJANGO_SECRET_KEY=paste-the-key-from-step-1-here
   DJANGO_DEBUG=False
   DJANGO_ALLOWED_HOSTS=YOURNAME.pythonanywhere.com
   DJANGO_CSRF_TRUSTED_ORIGINS=https://YOURNAME.pythonanywhere.com
   SITE_URL=https://YOURNAME.pythonanywhere.com
   DATABASE_URL=
   ```

   `DJANGO_DEBUG=False` matters: with debug on, error pages show the site's internals to anyone.

## 4. Set up the database and the CSS/images

Back in the Bash console (the tab is still open under **Consoles**):

```bash
cd ~/campus-lost-found && workon venv
```

```bash
python manage.py migrate
```

```bash
python manage.py seed_demo
```

```bash
python manage.py collectstatic --noinput
```

## 5. Create the web app

1. Open the **Web** tab → **Add a new web app** → **Next**.
2. Choose **Manual configuration** (not the "Django" option: that one creates a new empty project). Pick the same Python version as in step 2 (3.13). Click **Next**.
3. On the page that opens, fill in these sections:

**Virtualenv**: click the red text and enter:

```
/home/YOURNAME/.virtualenvs/venv
```

**Code**: set *Source code* and *Working directory* to:

```
/home/YOURNAME/campus-lost-found
```

**WSGI configuration file**: click the link (`/var/www/yourname_pythonanywhere_com_wsgi.py`). Delete everything in it and paste in the contents of [`deploy/pythonanywhere_wsgi.py`](../deploy/pythonanywhere_wsgi.py). Change `YOURNAME` on the `PROJECT_DIR` line, then click **Save**.

**Static files**: add two rows:

| URL | Directory |
|---|---|
| `/static/` | `/home/YOURNAME/campus-lost-found/staticfiles` |
| `/media/` | `/home/YOURNAME/campus-lost-found/media` |

The first serves the CSS, JavaScript, fonts, logo and campus photos; the second serves photos people upload with their reports.

**Security**: turn **Force HTTPS** on.

4. Scroll to the top and click the green **Reload** button.
5. Open `https://YOURNAME.pythonanywhere.com`.

## 6. Change the admin password

The demo passwords are in the public README, so change at least the admin one:

```bash
cd ~/campus-lost-found && workon venv && python manage.py changepassword admin
```

Keep `student`, `helpdesk` and `faculty` if you want them for the demo, or change them the same way.

## Updating the site after new commits

After pushing changes to GitHub, open a Bash console on PythonAnywhere:

```bash
cd ~/campus-lost-found && workon venv && git pull
```

```bash
pip install -r requirements.txt && python manage.py migrate && python manage.py collectstatic --noinput
```

Then click **Reload** on the **Web** tab. Changes don't appear until you reload.

## If something goes wrong

| What you see | Fix |
|---|---|
| "Something went wrong :-(" or a page saying the site is not set up | **Web** tab → **Error log** (link near the bottom). The last lines say what failed. Most often it's a typo in `YOURNAME` in the WSGI file or the virtualenv path. |
| **Bad Request (400)** | `DJANGO_ALLOWED_HOSTS` in `.env` does not match the address exactly. Fix it and click **Reload**. |
| **403 CSRF verification failed** when logging in | `DJANGO_CSRF_TRUSTED_ORIGINS` must be `https://YOURNAME.pythonanywhere.com` (with `https://`). Reload. |
| The site has no colours or layout | The `/static/` row in step 5 is missing or wrong, or `collectstatic` wasn't run. |
| Uploaded photos don't show | The `/media/` row in step 5 is missing. |
| `ModuleNotFoundError: No module named 'django'` in the error log | The **Virtualenv** path in step 5 is wrong. |

## Keeping the free site running

On the free plan, PythonAnywhere switches the site off after one month unless you log in and click **Run until 1 month from today** on the **Web** tab (the date is shown under "Best before date"). They email you a week before it happens. Paid plans stay on without this.

## Sending real emails (optional)

To make "Forgot password?" work and email people their alerts, follow [`EMAIL_SETUP.md`](EMAIL_SETUP.md): it adds two lines (`EMAIL_ADDRESS`, `EMAIL_APP_PASSWORD`) to `.env`.

## Using your own domain later

A custom domain such as `h11lostfound.com` needs a paid PythonAnywhere plan. Buy the domain (Hostinger, Namecheap...), add it on the **Web** tab, and create the CNAME record PythonAnywhere shows you in the domain seller's DNS settings. Then add the domain to `DJANGO_ALLOWED_HOSTS` and `DJANGO_CSRF_TRUSTED_ORIGINS` in `.env`, change `SITE_URL` to it, (separated by commas) and reload.
