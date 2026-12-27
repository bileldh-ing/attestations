"""Données de démonstration — développement uniquement (jamais exécuté au build Docker)."""
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import config as app_config  # noqa: E402
from scripts.create_demo_assets import create_demo_excel, ensure_demo_templates  # noqa: E402


if __name__ == "__main__":
    if app_config.IS_PRODUCTION and "--force" not in sys.argv:
        sys.exit("Refusé : APP_ENV=production. Les données de démonstration ne sont jamais créées en production.")
    excel_path = create_demo_excel()
    ensure_demo_templates()
    print(excel_path)
