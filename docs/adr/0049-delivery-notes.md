# 0049 – Delivery notes

- Status: accepted
- Date: 2026-12-29

## Context
Two people who tried the demo asked for delivery notes within a week. One sells goods on
prepayment: once the QR invoice is paid, the parcel leaves with a delivery note that lists
the articles without prices. The other delivers in parts: of five items, two that are urgent
go first and the rest later, while the services of the same order need no delivery note.
Until now Rhinvoice had only the field "Delivery note" (BT-16), a reference number printed
on an invoice.

## Decision
- **A fourth document type, `delivery_note`**, beside quote, invoice and cancellation. It is
  created from a document, never from scratch: from an issued invoice (open, partly paid,
  paid or written off) or from a sent or accepted quote. Its `source_id` names that
  document; a document has any number of delivery notes. Drafts of a source, cancelled
  invoices, cancellations and imported invoices have none (`delivery_note_source`).
- **Created like an invoice from a quote** (variants 1B, 3B and 3C chosen by Kadir): *Create
  delivery note …* in the menu of the source opens the dialog of the conversion
  ([ADR 0045](0045-optional-and-alternative-items.md)) with every item of the source and
  what is still to deliver of it, without amounts. `POST /documents/{id}/delivery-notes`
  takes the chosen `line_ids` and creates a draft, which the usual editor changes and
  *Create* issues.
- **Still to deliver** is the quantity of an item of the source minus what the issued
  delivery notes of the same source delivered of it. The items with something left are
  ticked; one fully delivered is not, and comes with its full quantity when ticked anyway.
  The draft takes each chosen item with the quantity left; text lines always come along.
- **A delivery note has no money.** Its items carry no price, no discount and the document
  no discount; the domain sets them to zero whatever the client sends. Totals of a delivery
  note are zero, so no sum of the dashboard, the export, the open amounts or the reminders
  can take it in, even where a query does not ask for the type; they ask anyway. The intro
  and payment texts of the source ask for payment and are not taken over; the closing text
  stays empty, the subject and the reference come along. Payments, reminders, write-offs,
  the e-invoice and duplicates are refused for it, and so is another customer: it goes to
  the customer of its source (`delivery_note_customer`). The tax notices of the source are
  not printed either: without amounts they say nothing.
- **Each item knows what it delivers** (`DocumentLine.delivers`): the id of the item of the
  source, which is frozen there, and `ordered`, its quantity in the source. Items added in
  the editor deliver nothing of the source and have neither.
- **Issuing** gives the number of its own sequence (`L{YYYY}{NNNN}`, in *Settings →
  Number ranges* with the others) and the date, which is the date of delivery. It needs one
  item with a quantity above zero and none below zero; the tax checks of an invoice do not
  apply, and no bank account is chosen. It locks the source while it counts, so two delivery
  notes issued at once never deliver the same quantity twice. It freezes, like every
  document, content, parties and print template, and with them what is still to deliver of
  the source after this delivery note (`IssueSnapshot.outstanding`), so the PDF stays the
  same when later delivery notes follow.
- **The PDF** (variant 2B) has its own template, `delivery_note.html.j2`, on the page of the
  print template (header, footer, info block), without prices, totals, payment part or QR
  code. The address window shows the customer's delivery address, if it
  has one; the line below the title names the source ("for invoice R20260042 of 18.12.2026").
  The items have the columns *Item*, *Ordered* and *Delivered* when anything of the source is
  still to deliver, else only *Quantity*; below them *To follow in a separate delivery* lists
  what is left. A line for the date and the signature "Goods received" closes it; the
  print layout switches it off (`delivery_signature`, on by default) for goods sent by parcel.
- **A wrong delivery note is cancelled**, without a document of its own: its status becomes
  `cancelled`, it stays with its number, and it no longer counts as delivered. As nothing
  else says so, every copy handed out from then on (download, print, mail, export) is
  rendered anew with a "Cancelled" stamp; the archived original and its hash stay as they
  were. Hence an issued delivery note's PDF is not cached as immutable.
  A theme that overrides `layout.html.j2` has to take over the `void` block, or its
  cancelled delivery notes go out without the stamp.
- **Where it shows** (variants 3B and 3C): the source lists its delivery notes in a menu button at
  the top, as a converted quote names its invoice, and the delivery note names its source. The lists
  of invoices and quotes show "2 delivery notes" under the number; the invoice list has the
  view *Delivery notes* with all of them, where the search of the list finds them by number,
  customer and subject. The customer's documents list them too. There is no menu item of
  their own, and the other views of the invoice list leave them out, as they are about money. The activity on the
  dashboard leaves them out, as it is about money. They are sent by e-mail like the others,
  with mail templates of their own kind (`delivery_note`).
- **Migration 0033** adds `delivers` and `ordered` to the lines, with a check that a line
  has both or neither. Documents have no check on their type, and sequences and mail
  templates are created when first used, so nothing else changes. The trigger of issued
  documents keeps the new columns frozen too. A downgrade stops while a delivery note
  exists, and removes the sequence and the mail templates of the new kind, which an older
  version could not read.

## Consequences
- Prepaid goods leave with a delivery note made in two clicks, and partial deliveries add up
  without a stock or a delivery planner, which stay out of Rhinvoice.
- A delivery note of a quote and one of the invoice made from that quote count apart: each
  counts against its own source.
- Themes written before keep working: the delivery note has a template of its own, which a
  theme may replace as well, and the fields of a printed invoice are unchanged.
