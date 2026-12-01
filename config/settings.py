import json
import os
from pathlib import Path
from django.core.exceptions import ImproperlyConfigured

BASE_DIR = Path(__file__).resolve().parent.parent
local_file = BASE_DIR / 'local_config.json'
local = json.loads(local_file.read_text(encoding='utf-8')) if local_file.exists() else {}
TEST_SQLITE = os.environ.get('APP_TEST_SQLITE') == '1'
SECRET_KEY = os.environ.get('DJANGO_SECRET_KEY') or local.get('secret_key')
if not SECRET_KEY and not TEST_SQLITE:
    raise ImproperlyConfigured('Önce python configure.py çalıştırın.')
SECRET_KEY = SECRET_KEY or 'sqlite-test-only-not-for-deployment'
DEBUG = True  # Yalnızca yerel geliştirme; canlı sunucu için ayrı ayarlar gerekir.
ALLOWED_HOSTS = ['localhost', '127.0.0.1', 'testserver']
ROOT_URLCONF = 'config.urls'
INSTALLED_APPS = ['django.contrib.auth', 'django.contrib.contenttypes', 'django.contrib.sessions', 'django.contrib.staticfiles', 'pages']
MIDDLEWARE = ['django.middleware.security.SecurityMiddleware', 'django.contrib.sessions.middleware.SessionMiddleware', 'django.middleware.common.CommonMiddleware', 'django.middleware.csrf.CsrfViewMiddleware', 'django.contrib.auth.middleware.AuthenticationMiddleware', 'django.middleware.clickjacking.XFrameOptionsMiddleware', 'pages.access.SiteAccessMiddleware']
TEMPLATES = [{'BACKEND': 'django.template.backends.django.DjangoTemplates', 'DIRS': [BASE_DIR / 'templates'], 'APP_DIRS': True, 'OPTIONS': {'context_processors': ['django.template.context_processors.request', 'django.contrib.auth.context_processors.auth', 'pages.navigation.menu']}}]
if TEST_SQLITE:
    DATABASES = {'default': {'ENGINE': 'django.db.backends.sqlite3', 'NAME': ':memory:'}}
else:
    DATABASES = {'default': {'ENGINE': 'django.db.backends.postgresql', 'NAME': os.environ.get('PGDATABASE', local.get('database', 'apartman_yonetim')), 'USER': os.environ.get('PGUSER', local.get('db_user', 'apartman_app')), 'PASSWORD': os.environ.get('PGPASSWORD', local.get('db_password', '')), 'HOST': os.environ.get('PGHOST', local.get('db_host', '127.0.0.1')), 'PORT': os.environ.get('PGPORT', local.get('db_port', '5432'))}}
AUTH_PASSWORD_VALIDATORS = [{'NAME': f'django.contrib.auth.password_validation.{name}'} for name in ['UserAttributeSimilarityValidator','MinimumLengthValidator','CommonPasswordValidator','NumericPasswordValidator']]
LOGIN_URL = 'login'
LOGIN_REDIRECT_URL = 'dashboard'
LOGOUT_REDIRECT_URL = 'login'
LANGUAGE_CODE = 'tr'
TIME_ZONE = 'Europe/Istanbul'
USE_TZ = True
STATIC_URL = '/static/'
STATICFILES_DIRS = [BASE_DIR / 'static']
DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

# Yerel dosyalar statik dosya sunucusuna veya doğrudan URL'ye bağlanmaz.
MEDIA_ROOT = BASE_DIR / 'private_documents'
HISTORY_EDIT_PIN = os.environ.get('HISTORY_EDIT_PIN') or str(local.get('history_edit_pin', '1234'))
