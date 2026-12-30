"""Delivery notes made of invoices and quotes (ADR 0049)."""

from dataclasses import replace
from datetime import timedelta
from decimal import Decimal

from rhinvoice.domain.catalog.unit import LineUnit
from rhinvoice.domain.document.document import (
    DisplayStatus,
    Document,
    DocumentEvent,
    DocumentStatus,
    DocumentType,
    EventKind,
    OutstandingItem,
    default_due_date,
)
from rhinvoice.domain.document.lines import Discount, DiscountKind, DocumentLine, LineKind
from rhinvoice.domain.shared.errors import InvalidStateError, ValidationError
from rhinvoice.domain.shared.identifier import new_id
from tests.helpers import raises_exactly
from tests.unit.domain import factories
from tests.unit.domain.test_document import (
    CH_RATES,
    LATER,
    NOW,
    TODAY,
    content,
    draft,
    issued,
    line,
    offer,
    snapshot,
)

HOURS = LineUnit("HUR", "Std.")


def heading() -> DocumentLine:
    return DocumentLine(id=new_id(), kind=LineKind.TEXT, description="Lieferung")


def invoice(*lines: DocumentLine) -> Document:
    """Issue an invoice of a heading and the positions (two by default: 10 and 3)."""
    chosen = lines or (line(), line("3", "12.35"))
    return issued(lines=(heading(), *chosen), discount=Discount(DiscountKind.PERCENT, Decimal(5)))


def note_of(source: Document, *notes: Document, chosen: list[object] | None = None) -> Document:
    return source.delivery_note_draft(
        new_id(),
        notes,
        LATER,
        today=TODAY,
        chosen=chosen,  # type: ignore[arg-type]  # ids of the source's positions
    )


def issue_note(note: Document, number: str = "L20260001") -> Document:
    return note.issue(
        number=number,
        issue_date=TODAY,
        due_date=None,
        snapshot=replace(snapshot(), bank_account=None),
        rates=CH_RATES,
        units=factories.units(),
        now=LATER,
    )


def with_quantities(note: Document, *quantities: str) -> Document:
    """Change the quantities of the note's positions, in order, as the editor would."""
    amounts = iter(quantities)
    lines = tuple(
        replace(item, quantity=Decimal(next(amounts))) if item.is_item else item
        for item in note.content.lines
    )
    return note.edit(replace(note.content, lines=lines), LATER)


def positions(document: Document) -> list[DocumentLine]:
    return [item for item in document.content.lines if item.is_item]


# --- Drafting ----------------------------------------------------------------------


def test_a_delivery_note_takes_every_position_without_prices() -> None:
    source = invoice()
    note = note_of(source)
    assert note.type is DocumentType.DELIVERY_NOTE
    assert note.is_draft
    assert note.source_id == source.id
    assert note.delivered_source_id == source.id
    assert note.created_at == LATER
    assert note.events == (DocumentEvent(LATER, EventKind.CREATED_FROM, "R20260001"),)
    assert [item.kind for item in note.content.lines] == [
        LineKind.TEXT,
        LineKind.ITEM,
        LineKind.ITEM,
    ]
    delivered = positions(note)
    sources = positions(source)
    assert [item.delivers for item in delivered] == [item.id for item in sources]
    assert [item.ordered for item in delivered] == [Decimal(10), Decimal(3)]
    assert [item.quantity for item in delivered] == [Decimal(10), Decimal(3)]
    assert all(item.unit_price == 0 and item.discount_percent == 0 for item in delivered)
    assert all(item.tax_rate is None and item.unit is None for item in delivered)
    assert {item.id for item in note.content.lines}.isdisjoint(
        item.id for item in source.content.lines
    )
    assert note.content.discount.is_zero
    assert note.content.issue_date == TODAY
    assert note.content.due_date is None
    assert note.content.bank_account_id is None
    assert totals_are_zero(note)


def totals_are_zero(note: Document) -> bool:
    totals = note.totals(CH_RATES, cash_rounding=False, today=TODAY)
    return totals.total.amount == 0 and totals.net.amount == 0


def test_a_delivery_note_drops_the_texts_that_ask_for_payment() -> None:
    source = issued(
        intro_text="Wir stellen in Rechnung:",
        payment_text="Zahlbar in 30 Tagen.",
        closing_text="Danke.",
        subject="Möbel",
        reference="PO 7",
    )
    note = note_of(source)
    assert (note.content.intro_text, note.content.payment_text, note.content.closing_text) == (
        "",
        "",
        "",
    )
    assert (note.content.subject, note.content.reference) == ("Möbel", "PO 7")


def test_chosen_positions_and_what_is_left_of_them() -> None:
    first, second = line(), line("3", "12.35")
    source = invoice(first, second)
    only_second = note_of(source, chosen=[second.id])
    assert [item.delivers for item in positions(only_second)] == [second.id]
    # The heading always comes along.
    assert only_second.content.lines[0].kind is LineKind.TEXT
    partly = issue_note(with_quantities(note_of(source), "4", "3"))
    rest = note_of(source, partly)
    assert [(item.delivers, item.quantity) for item in positions(rest)] == [(first.id, Decimal(6))]
    # Delivered in full, a position chosen anyway comes with its whole quantity.
    again = note_of(source, partly, chosen=[second.id])
    assert [(item.delivers, item.quantity) for item in positions(again)] == [
        (second.id, Decimal(3))
    ]


def test_choosing_is_checked() -> None:
    source = invoice()
    with raises_exactly(ValidationError, "choose at least one position") as none:
        note_of(source, chosen=[])
    assert none.value.code == "no_positions_chosen"
    with raises_exactly(ValidationError, "the document has no such position") as foreign:
        note_of(source, chosen=[new_id()])
    assert foreign.value.code == "line_not_in_document"
    delivered = issue_note(note_of(source))
    with raises_exactly(ValidationError, "choose at least one position"):
        note_of(source, delivered)


def test_a_quote_delivers_what_counts_unless_an_option_is_chosen() -> None:
    lines = offer()
    quote = issued(DocumentType.QUOTE, lines=lines)
    note = note_of(quote)
    counted = [item.id for item in lines if item.is_item and item.counts]
    assert [item.delivers for item in positions(note)] == counted
    option = lines[-1]
    with_option = note_of(quote, chosen=[*counted, option.id])
    assert option.id in [item.delivers for item in positions(with_option)]
    assert all(item.counts for item in with_option.content.lines)
    assert all(item.alternative_to is None for item in with_option.content.lines)


def test_what_delivery_notes_are_made_of() -> None:
    issued().delivery_check()
    issued(DocumentType.QUOTE).accept(NOW).delivery_check()
    for document, message in (
        (draft(), "a draft invoice has no delivery notes"),
        (draft(DocumentType.QUOTE), "a draft quote has no delivery notes"),
        (issued(DocumentType.QUOTE).decline(NOW), "a declined quote has no delivery notes"),
    ):
        with raises_exactly(InvalidStateError, message) as error:
            document.delivery_check()
        assert error.value.code == "delivery_note_source"
    note = issue_note(note_of(invoice()))
    with raises_exactly(InvalidStateError, "a issued delivery_note has no delivery notes"):
        note.delivery_check()


def test_a_delivery_note_is_made_of_a_source_only() -> None:
    with raises_exactly(ValidationError, "delivery notes, and only they, name their source"):
        draft(DocumentType.DELIVERY_NOTE)
    with raises_exactly(ValidationError, "delivery notes, and only they, name their source"):
        Document.new_draft(new_id(), DocumentType.INVOICE, content(), NOW, source_id=new_id())
    source = invoice()
    made = Document.new_draft(
        new_id(), DocumentType.DELIVERY_NOTE, content(), NOW, source_id=source.id
    )
    assert made.source_id == source.id
    assert all(item.unit_price == 0 for item in positions(made))
    with raises_exactly(InvalidStateError, "the document is no delivery note"):
        _ = source.delivered_source_id
    with raises_exactly(
        InvalidStateError, "delivery notes are made of an invoice or a quote"
    ) as copy:
        note_of(source).copy_as_draft(new_id(), DocumentType.DELIVERY_NOTE, NOW, today=TODAY)
    assert copy.value.code == "delivery_note_copy"
    with raises_exactly(InvalidStateError, "delivery notes are made of an invoice or a quote"):
        source.copy_as_draft(new_id(), DocumentType.DELIVERY_NOTE, NOW, today=TODAY)


def test_editing_keeps_a_delivery_note_without_prices_and_with_its_customer() -> None:
    note = note_of(invoice())
    priced = tuple(
        replace(item, unit_price=Decimal(99), discount_percent=Decimal(10))
        if item.is_item
        else item
        for item in note.content.lines
    )
    edited = note.edit(
        replace(note.content, lines=priced, discount=Discount(DiscountKind.AMOUNT, Decimal(5))),
        LATER,
    )
    assert all(item.unit_price == 0 and item.discount_percent == 0 for item in positions(edited))
    assert edited.content.discount.is_zero
    with raises_exactly(
        ValidationError, "a delivery note goes to the customer of its source"
    ) as moved:
        note.edit(replace(note.content, customer_id=new_id()), LATER)
    assert moved.value.code == "delivery_note_customer"


# --- Issuing -----------------------------------------------------------------------


def test_issuing_a_delivery_note() -> None:
    note = note_of(invoice())
    done = issue_note(note)
    assert done.status is DocumentStatus.ISSUED
    assert done.number == "L20260001"
    assert done.issued_at == LATER
    assert done.content.issue_date == TODAY
    assert done.content.due_date is None
    assert done.events[-1] == DocumentEvent(LATER, EventKind.ISSUED, "L20260001")
    assert all(item.tax_rate is not None for item in positions(done))
    assert [item.unit for item in positions(done)] == [HOURS, HOURS]
    assert done.frozen_totals.total.amount == 0
    assert done.open_amount().amount == 0
    # It asks for nothing, so it is never late.
    assert done.display_status(TODAY + timedelta(days=400)) is DisplayStatus.ISSUED
    assert default_due_date(DocumentType.DELIVERY_NOTE, TODAY, 30) is None


def test_what_issuing_a_delivery_note_checks() -> None:
    note = note_of(invoice())
    with raises_exactly(ValidationError, "a delivery note has no due date"):
        note.issue(
            number="L1",
            issue_date=TODAY,
            due_date=TODAY,
            snapshot=snapshot(),
            rates=CH_RATES,
            units=factories.units(),
            now=LATER,
        )
    for quantities in (("0", "0"), ("2", "-1")):
        with raises_exactly(
            ValidationError, "a delivery note delivers something and takes nothing back"
        ) as error:
            issue_note(with_quantities(note, *quantities))
        assert error.value.code == "delivery_quantities"
    # Other documents still need their due date.
    with raises_exactly(ValidationError, "the document needs a due date"):
        draft().issue(
            number="R1",
            issue_date=TODAY,
            due_date=None,
            snapshot=snapshot(),
            rates=CH_RATES,
            units=factories.units(),
            now=LATER,
        )


def test_what_is_still_to_deliver() -> None:
    first, second = line(), line("3", "12.35")
    source = invoice(first, second)
    other = invoice()
    partly = issue_note(with_quantities(note_of(source), "4", "1"))
    cancelled = issue_note(note_of(source), "L2").cancel_delivery_note(LATER)
    pending = note_of(source)
    elsewhere = issue_note(note_of(other), "L3")
    left = source.still_to_deliver([partly, cancelled, pending, elsewhere])
    assert left == {first.id: Decimal(6), second.id: Decimal(2)}
    assert partly.delivers_from(source.id)
    assert not cancelled.delivers_from(source.id)
    assert not pending.delivers_from(source.id)
    assert not elsewhere.delivers_from(source.id)


def test_what_is_outstanding_after_a_delivery_note() -> None:
    first, second = line(), line("3", "12.35")
    source = invoice(first, second)
    partly = with_quantities(note_of(source), "4", "3")
    assert source.outstanding_after(partly, []) == (OutstandingItem("Beratung", Decimal(6), HOURS),)
    done = issue_note(partly)
    rest = note_of(source, done)
    assert source.outstanding_after(rest, [done]) == ()
    # A position added in the editor delivers nothing of the source.
    added = replace(line("1", "0"), description="Montagematerial")
    extra = rest.edit(replace(rest.content, lines=(*rest.content.lines, added)), LATER)
    assert source.outstanding_after(extra, [done]) == ()


def test_outstanding_lists_options_only_once_delivered() -> None:
    lines = offer()
    quote = issued(DocumentType.QUOTE, lines=lines)
    option = lines[-1]
    counted = [item for item in lines if item.is_item and item.counts]
    first = with_quantities(note_of(quote, chosen=[counted[0].id]), "1")
    left = quote.outstanding_after(first, [])
    assert option.description not in [item.description for item in left]
    taken = note_of(quote, chosen=[option.id])
    halves = with_quantities(taken, str(option.quantity / 2))
    assert option.description in [item.description for item in quote.outstanding_after(halves, [])]


def test_a_delivered_alternative_settles_the_position_it_replaces() -> None:
    lines = offer()
    _, hosting, larger, extra = lines
    quote = issued(DocumentType.QUOTE, lines=lines)
    assert quote.to_follow([]) == {hosting.id}
    chosen = note_of(quote, chosen=[larger.id])
    assert quote.outstanding_after(chosen, []) == ()
    done = issue_note(chosen)
    assert quote.to_follow([done]) == set()
    with raises_exactly(ValidationError, "choose at least one position"):
        note_of(quote, done)
    # A note of another source, or one not issued, settles nothing.
    other = issue_note(note_of(invoice()), "L2")
    assert quote.to_follow([other, chosen]) == {hosting.id}
    # An option delivered in part follows with the rest, beside the positions in the total.
    half = issue_note(with_quantities(note_of(quote, chosen=[extra.id]), "0.5"), "L3")
    assert quote.to_follow([half]) == {hosting.id, extra.id}


def test_a_credit_is_nothing_to_deliver() -> None:
    goods, credit = line(), line("-1", "50")
    source = invoice(goods, credit)
    assert source.still_to_deliver([]) == {goods.id: Decimal(10)}
    assert source.to_follow([]) == {goods.id}
    assert [item.delivers for item in positions(note_of(source))] == [goods.id]
    with raises_exactly(ValidationError, "the position has nothing to deliver") as error:
        note_of(source, chosen=[credit.id])
    assert error.value.code == "line_not_in_document"


def test_a_delivery_note_must_deliver_its_own_source() -> None:
    source = invoice()
    note = note_of(source)
    for changed in (
        replace(positions(note)[0], delivers=new_id()),
        replace(positions(note)[0], ordered=Decimal(999)),
    ):
        lines = tuple(
            changed if item.is_item and item.id == changed.id else item
            for item in note.content.lines
        )
        forged = note.edit(replace(note.content, lines=lines), LATER)
        with raises_exactly(ValidationError, "the source has no such position") as error:
            source.outstanding_after(forged, [])
        assert error.value.code == "line_not_in_document"
        assert error.value.field == "lines.1.delivers"


def test_cancelling_a_delivery_note() -> None:
    done = issue_note(note_of(invoice()))
    cancelled = done.cancel_delivery_note(NOW + timedelta(days=2))
    assert cancelled.status is DocumentStatus.CANCELLED
    assert cancelled.number == done.number
    assert cancelled.events[-1] == DocumentEvent(NOW + timedelta(days=2), EventKind.CANCELLED)
    with raises_exactly(InvalidStateError, "a cancelled delivery_note cannot be cancelled"):
        cancelled.cancel_delivery_note(LATER)
    with raises_exactly(InvalidStateError, "a draft delivery_note cannot be cancelled"):
        note_of(invoice()).cancel_delivery_note(LATER)
    with raises_exactly(InvalidStateError, "only delivery notes are cancelled without a document"):
        issued().cancel_delivery_note(LATER)
    # Nothing else says so, so its paper is stamped; a cancelled invoice has its cancellation.
    assert cancelled.is_void
    assert not done.is_void
    assert not replace(issued(), status=DocumentStatus.CANCELLED).is_void


# --- Lines -------------------------------------------------------------------------


def test_a_delivered_position_names_its_source_and_quantity() -> None:
    with raises_exactly(
        ValidationError, "a delivered position names its source position and its quantity"
    ):
        replace(line(), delivers=new_id())
    with raises_exactly(
        ValidationError, "a delivered position names its source position and its quantity"
    ):
        replace(line(), ordered=Decimal(1))
    with raises_exactly(ValidationError, "a text line delivers nothing"):
        replace(heading(), delivers=new_id(), ordered=Decimal(1))


def test_only_delivery_notes_deliver_positions() -> None:
    delivered = replace(line(), delivers=new_id(), ordered=Decimal(1))
    for document_type in (DocumentType.INVOICE, DocumentType.QUOTE):
        with raises_exactly(
            ValidationError, "only delivery notes deliver the positions of a document"
        ) as error:
            draft(document_type, lines=(heading(), delivered))
        assert error.value.code == "delivers_delivery_notes_only"
        assert error.value.field == "lines.1.delivers"
    invoice_draft = draft()
    with raises_exactly(ValidationError, "only delivery notes deliver the positions of a document"):
        invoice_draft.edit(replace(invoice_draft.content, lines=(delivered,)), LATER)
