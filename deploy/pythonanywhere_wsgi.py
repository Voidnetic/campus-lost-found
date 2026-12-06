# WSGI file for PythonAnywhere.
#
# On the PythonAnywhere "Web" tab, click the link next to "WSGI configuration
# file", delete everything in it, paste this file in, change YOURNAME below to
# your PythonAnywhere username, and click Save. Full steps: docs/DEPLOY_PYTHONANYWHERE.md
import os
import sys

PROJECT_DIR = "/home/YOURNAME/campus-lost-found"

if PROJECT_DIR not in sys.path:
    sys.path.insert(0, PROJECT_DIR)
os.chdir(PROJECT_DIR)  # so the .env file in the project folder is found
os.environ["DJANGO_SETTINGS_MODULE"] = "lostfound.settings"

from django.core.wsgi import get_wsgi_application  # noqa: E402

application = get_wsgi_application()
