"""The open demo: no sign-in, invented records, a copy of their own for who changes something."""

from concurrent.futures import ThreadPoolExecutor
from datetime import date

from fastapi.testclient import TestClient

from klarflux.hosted import public_demo
from klarflux.hosted.demo import DemoResearcher, memory_database
from klarflux.hosted.public_demo import COOKIE, LIFETIME_SECONDS, MOST_VISITORS, Visitors
from klarflux.hosted.web import Config, create_app

SITE = "https://demo.example.com"
FORM = {"origin": SITE}
FIRST = "https://jobs.example.com/1"
DISMISS = {"posting_key": FIRST, "choice": "dismiss", "text": "not for me"}


class Clock:
    def __init__(self) -> None:
        self.now = 0.0

    def __call__(self) -> float:
        return self.now


def demo(clock: Clock | None = None) -> tuple[Visitors, TestClient]:
    database = memory_database()
    pages = create_app(Config(database, researcher=DemoResearcher(), demo=True))
    visitors = Visitors(pages, database, today=lambda: date(2027, 1, 4), clock=clock or Clock())
    return visitors, TestClient(visitors, base_url=SITE)


def test_the_demo_opens_without_a_sign_in_and_says_what_it_is() -> None:
    client = TestClient(public_demo.app(), base_url=SITE)
    page = client.get("/")
    assert page.status_code == 200
    assert "Demo mit erfundenen Daten" in page.text
    assert "4 offene Stellen" in page.text
    assert COOKIE not in client.cookies


def test_a_change_is_the_visitors_own() -> None:
    visitors, anna = demo()
    ben = TestClient(visitors, base_url=SITE)
    assert anna.post("/postings/decision", data=DISMISS, headers=FORM).status_code == 200
    assert "3 offene Stellen" in anna.get("/").text
    assert "4 offene Stellen" in ben.get("/").text
    cookie = anna.cookies.get(COOKIE)
    assert cookie is not None


def test_visitors_at_the_same_time_do_not_disturb_each_other() -> None:
    visitors, _ = demo()

    def visit(_: int) -> str:
        client = TestClient(visitors, base_url=SITE)
        return client.post("/postings/decision", data=DISMISS, headers=FORM).text

    with ThreadPoolExecutor(8) as pool:
        pages = list(pool.map(visit, range(24)))
    assert all("3 offene Stellen" in page for page in pages)


def test_the_cookie_is_kept_from_scripts_and_plain_connections() -> None:
    _, client = demo()
    answer = client.post("/postings/decision", data=DISMISS, headers=FORM, follow_redirects=False)
    cookie = answer.headers["set-cookie"].lower()
    assert "httponly" in cookie
    assert "secure" in cookie
    assert "samesite=lax" in cookie
    assert f"max-age={LIFETIME_SECONDS}" in cookie


def test_a_visitor_cannot_claim_to_be_someone() -> None:
    visitors, client = demo()
    client.post("/postings/decision", data=DISMISS, headers=FORM)
    (token,) = visitors.since
    other = TestClient(visitors, base_url=SITE)
    page = other.get("/", headers={"X-Auth-Request-Email": f"{token}@demo.invalid"})
    assert "4 offene Stellen" in page.text


def test_a_form_from_another_site_changes_nothing() -> None:
    visitors, client = demo()
    answer = client.post(
        "/postings/decision", data=DISMISS, headers={"origin": "https://evil.example"}
    )
    assert answer.status_code == 403
    assert not visitors.since
    assert "4 offene Stellen" in client.get("/").text


def test_a_visitors_copy_ends_after_an_hour() -> None:
    clock = Clock()
    visitors, client = demo(clock)
    client.post("/postings/decision", data=DISMISS, headers=FORM)
    clock.now = LIFETIME_SECONDS + 1
    assert "4 offene Stellen" in client.get("/").text
    assert not visitors.since
    assert len(visitors.database.invited_users()) == 1


def test_the_number_of_copies_is_limited() -> None:
    visitors, _ = demo()
    for _ in range(MOST_VISITORS + 3):
        TestClient(visitors, base_url=SITE).post("/postings/decision", data=DISMISS, headers=FORM)
    assert len(visitors.since) == MOST_VISITORS
    assert len(visitors.database.invited_users()) == MOST_VISITORS + 1
