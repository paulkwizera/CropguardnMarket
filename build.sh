#!/usr/bin/env bash
# Render runs this every time you push new code.
set -o errexit # stop at the first error, so a broken version never goes live

pip install -r requirements.txt
cd villagemarket
python manage.py collectstatic --no-input
python manage.py migrate
