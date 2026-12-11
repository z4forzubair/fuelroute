from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from routing.services.stations import build_stations_file


class Command(BaseCommand):
    help = "Read the fuel price CSV, add a location to each station and save data/stations.csv."

    def add_arguments(self, parser):
        parser.add_argument("source", help="Path to the fuel price CSV from the assignment")

    def handle(self, *args, **options):
        output = settings.FUEL_ROUTE["STATIONS_FILE"]
        try:
            report = build_stations_file(options["source"], output)
        except FileNotFoundError as exc:
            raise CommandError(str(exc))
        self.stdout.write(
            f"Rows read: {report['rows']}. Stations kept: {report['kept']}. "
            f"Skipped (no price): {report['no_price']}. "
            f"Skipped (city not found): {report['no_location']}."
        )
        self.stdout.write(f"Saved to {output}")
