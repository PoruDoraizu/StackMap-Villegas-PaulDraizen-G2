#!/usr/bin/env bash
# Render build step: install packages, collect static files, update the database schema.
set -o errexit

pip install -r requirements.txt
python manage.py collectstatic --noinput
python manage.py migrate --noinput
