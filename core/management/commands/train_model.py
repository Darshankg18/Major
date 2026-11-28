from pathlib import Path
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from ml_engine.trainer import train_classifier


class Command(BaseCommand):
    help = "Train the local TF-IDF + Logistic Regression resume classifier."

    def add_arguments(self, parser):
        parser.add_argument("--dataset", default=str(settings.BASE_DIR / "ml_engine" / "data" / "synthetic_resumes.csv"))
        parser.add_argument("--output-dir", default=str(settings.BASE_DIR / "ml_engine" / "artifacts"))

    def handle(self, *args, **options):
        try:
            metrics = train_classifier(Path(options["dataset"]), Path(options["output_dir"]))
        except (ValueError, OSError) as exc:
            raise CommandError(str(exc)) from exc
        self.stdout.write(self.style.SUCCESS("Model trained successfully."))
        for key, value in metrics.items():
            self.stdout.write(f"{key}: {value}")
