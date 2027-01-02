from datetime import date

from klarflux.hosted import views
from klarflux.models import DriveTime, LookupResult
from klarflux.storage import InMemoryStorage


def test_the_runs_page_tells_when_drive_times_were_looked_up() -> None:
    storage = InMemoryStorage()
    assert views.drive_times(storage) == views.DriveTimes()
    for place, day in (("Exampletown", 1), ("Samplecity", 2), ("Mockville", 2)):
        storage.drive_time_rows.append(
            DriveTime(
                place=place,
                origin="Hometown",
                looked_up_on=date(2026, 12, day),
                result=LookupResult.NOT_FOUND,
            )
        )
    assert views.drive_times(storage) == views.DriveTimes(3, date(2026, 12, 2), 2)
