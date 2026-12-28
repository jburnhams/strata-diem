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
