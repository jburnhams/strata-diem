"""Which mail belongs to a calendar entry: invented shows, halls and senders."""

import datetime as dt

import pytest

from strata_diem.matching import Mail, Occasion, dates, judge, words

PLAY = Occasion("The Glass Orchard", dt.date(2026, 3, 12), "Old Hall")


@pytest.mark.parametrize(
    "written",
    ["12 March", "12th March", "March 12", "12 Mar 2026", "mar 12th", "2026-03-12", "12/03/2026", "12.3.26"],
)
def test_dates_as_confirmations_write_them(written: str):
    assert dates(PLAY.day).search(f"on {written.lower()} at 7pm")


@pytest.mark.parametrize("written", ["112 march", "12 marching", "2 march", "12/04/2026"])
def test_other_dates_do_not_count(written: str):
    assert not dates(PLAY.day).search(written)


def test_generic_words_do_not_name_an_occasion():
    assert words("Dinner with the Okafors") == ["okafors"]
    assert words("Lunch meeting 2026") == []


def test_a_booking_that_names_the_show_and_date_qualifies():
    v = judge(PLAY, Mail("Your booking: The Glass Orchard", "Box Office <tickets.example>",
                         "Old Hall, Thursday 12 March.", ("e-ticket.pdf",)))  # fmt: skip
    assert v
    assert {"the date", "a ticket attached", "the place"} <= set(v.why)


def test_an_advert_for_the_same_show_and_date_does_not():
    advert = Mail("The Glass Orchard on sale now", "Old Hall <news.example>", "From 12 March. Book now!", bulk=True)
    assert judge(PLAY, advert, 0.8) is None


def test_a_confirmation_from_a_mailing_system_is_not_an_advert():
    sent = Mail("Order confirmation", "shop.example", "Thank you for your order: The Glass Orchard, 12 March",
                bulk=True)  # fmt: skip
    assert judge(PLAY, sent)


def test_a_thread_you_replied_in_is_an_arrangement():
    supper = Occasion("Supper with Okafor", dt.date(2026, 3, 20))
    chat = Mail("Supper?", "Ada Okafor <ada.example>", "Okafor here, supper on Friday?", replied=True)
    v = judge(supper, chat, 0.62)
    assert v
    assert "you replied" in v.why
    assert judge(supper, Mail("Supper?", "Ada Okafor <ada.example>", "supper on Friday?"), 0.62) is None


def test_a_date_alone_is_anybodys():
    assert judge(PLAY, Mail("Your booking", "rail.example", "Travel on 12 March"), 0.5) is None


def test_a_word_many_places_share_names_nothing():
    visit = Occasion("Civic Theatre", dt.date(2026, 3, 12))
    other = Mail("Your e-tickets", "Studio Theatre <box.example>", "Studio Theatre", ("e-ticket.pdf",))
    assert judge(visit, other, 0.7) is None


def test_a_venue_alone_needs_its_date():
    visit = Occasion("Civic Theatre", dt.date(2026, 3, 12))
    booked = Mail("Your tickets", "Civic Theatre <box.example>", "Thank you for your booking")
    assert judge(visit, booked) is None
    assert judge(visit, Mail("Your tickets", "Civic Theatre <box.example>", "For 12 March"))


def test_stopwords_of_a_title_are_not_searched_for():
    assert words("Are you out on Thu?") == []


def test_a_range_of_days_names_each_of_them():
    for written in ("12-13th march", "11th & 12th march", "11 to 12 march"):
        assert dates(PLAY.day).search(written), written


def test_links_and_postcodes_are_not_searched_for():
    assert words("Call https://meet.example/x?pwd=Secret99 " + "ada" + "@" + "example.org AB1 2CD") == []


def test_a_numbered_event_with_its_ticket():
    race = Occasion("Harbour 50", dt.date(2026, 3, 12))
    sent = Mail("Here are your tickets", "Harbour 50 <notify.example>", "", ("ticket.pdf",))
    assert judge(race, sent, 0.6)


def test_a_shared_place_name_and_a_date_are_not_enough():
    clinic = Occasion("Appointment with Ada", dt.date(2026, 3, 12), "Harbour Clinic London")
    other = Mail("Re: your funds", "bank.example", "Harbour side, London. 12 March.", replied=True)
    assert judge(clinic, other) is None


def test_the_places_own_booking_system_on_the_day():
    clinic = Occasion("Appointment with Ada", dt.date(2026, 3, 12), "Harbour Clinic London")
    sent = Mail("Appointment confirmed for 12 March", "Harbour Clinic <no-reply.example>", "See you then.")
    assert judge(clinic, sent, 0.6)
