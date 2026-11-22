#!/bin/bash

# Hostinger Django Deployment Script
# Usage: ./deploy.sh [environment]
# Environments: staging, production

set -e

ENVIRONMENT=${1:-production}
PROJECT_ROOT=$(pwd)
VENV_DIR="$PROJECT_ROOT/venv"
STATIC_ROOT="$PROJECT_ROOT/staticfiles"

echo "🚀 Deploying Kinoush Store to $ENVIRONMENT..."

# Step 1: Create/activate virtual environment
if [ ! -d "$VENV_DIR" ]; then
    echo "📦 Creating virtual environment..."
    python3 -m venv "$VENV_DIR"
fi

source "$VENV_DIR/bin/activate"

# Step 2: Install dependencies
echo "📥 Installing dependencies..."
pip install --upgrade pip setuptools wheel
pip install -r requirements.txt

# Stop a production deployment if the Django security checklist is not satisfied.
if [ "$ENVIRONMENT" = "production" ]; then
    python manage.py check --deploy --fail-level WARNING
fi

# Step 3: Collect static files
echo "📦 Collecting static files..."
python manage.py collectstatic --noinput --clear

# Step 4: Run migrations
echo "🔄 Running migrations..."
python manage.py migrate --noinput

# Apply the configured analytics retention period on every deployment.
python manage.py purge_site_visits --days "${SITE_VISIT_RETENTION_DAYS:-90}"

# Step 5: Restart application
if command -v systemctl >/dev/null 2>&1 && systemctl is-enabled kinoushstore.service >/dev/null 2>&1; then
    echo "Restarting kinoushstore.service..."
    systemctl restart kinoushstore.service
elif [ -f "$PROJECT_ROOT/tmp/restart.txt" ]; then
    touch "$PROJECT_ROOT/tmp/restart.txt"
    echo "✅ Touched tmp/restart.txt to restart Passenger"
else
    echo "No supported application service was found; restart skipped."
fi

echo "✅ Deployment completed successfully!"
echo ""
echo "📝 Next steps:"
echo "  1. Verify DJANGO_SECRET_KEY is set in environment variables"
echo "  2. Verify DATABASE_URL is configured"
echo "  3. Test your application at https://yourdomain.com"
