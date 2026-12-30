# Changelog

All notable changes are listed here. The project follows [Semantic Versioning](https://semver.org/);
before 1.0, minor versions may contain breaking changes.

## [Unreleased]

## [0.19.0] – 2026-12-30

### Added
- Delivery notes (ADR 0049). *More actions → Create delivery note …* on an issued invoice or
  an open or accepted quote asks which items go out, with what is still to deliver of each,
  and opens a draft in the usual editor: quantities only, no prices, discounts, VAT, totals,
  bank account or due date. *Create* gives it a number of its own sequence (`L{YYYY}{NNNN}`,
  in *Settings → Number sequences*). An order can go out in parts: the delivery notes of an
  invoice or a quote add up, the next starts with what is left, and the PDF shows *Ordered*
  and *Delivered* with a list of what follows in a separate delivery. The PDF uses the print
  template, the customer's delivery address if there is one, names the invoice or quote it
  belongs to and ends with a line for the recipient's signature, which the print template
  can switch off. The invoice links its
  delivery notes and the invoice list shows "2 delivery notes" under the number, with a view
  *Delivery notes* of its own. A wrong delivery note is cancelled without a cancellation
  invoice and no longer counts as delivered; every copy handed out afterwards carries a
  "Cancelled" stamp. Delivery notes are sent by e-mail with a template of their own and never
  count in revenue, open amounts or reminders.

### Fixed
- The paper preview in the editor and under *Settings → Print template* shows the footer as the
  PDF prints it: three columns, company and contact on the left, at the same places and in the
  same type. With *Bank details: All accounts* and a long bank line, its right column ran over
  the edge of the page. PDFs do not change.

## [0.18.0] – 2026-12-08

### Added
- A *Department* for company customers (#118), next to the contact person. The address prints
  it right below the company name, before the "Attn." line, as DIN 5008 and the Swiss Post
  have it. Issued documents keep the address they were issued with. The e-invoice allows one
  contact point of the buyer (BT-56): the contact person, or the department when no person is
  named. The QR-bill's *Payable by* leaves it out, as the QR-bill has no field for it. The customer import takes a *Department* column, and the
  customer search finds it.

## [0.17.0] – 2026-12-04

### Added
- More currencies (#104). *Settings → Currencies* lists the currencies offered, CHF and EUR to
  start with; *Add from list …* adds any ISO 4217 currency with at most two decimals, such as
  USD, GBP, SEK or JPY. The list is sorted like the units; removing deletes an unused currency
  and hides one in use, which comes back through the same list. Invoices, quotes, customers,
  bank accounts, article prices and dunning fees take every currency offered; amounts show the
  decimals of their currency (yen none).
- VAT of invoices in a foreign currency in the national currency. An invoice with VAT in
  another currency than the country's asks for the rate the books convert with, its source and
  date: required in Germany and Austria (§ 11 Abs. 1 Z 3 lit. f UStG 1994, Art. 230
  MwStSystRL), optional in Switzerland and Liechtenstein. The PDF states the VAT per rate in
  CHF or EUR with the rate, the e-invoice carries it as BT-6 and BT-111. Rhinvoice fetches no
  rates.
- Articles show the price in the company's currency; prices in other currencies are added
  with *Price in another currency*.
- Dunning fees per currency.

### Changed
- Imports read any currency offered by its ISO code.
- Own PDF templates in a theme folder print the VAT in the national currency only once they
  take over the new `converted_vat` block of `document.html.j2`; Austrian invoices in a foreign
  currency need it.

### Fixed
- QR-bills in EUR always pay to the IBAN with a creditor reference (`RF…`), also when the
  account has a QR-IBAN. Since the SIX Implementation Guidelines QR-bill 2.4 (valid from
  14 November 2026) the QR-IBAN with QR reference is for CHF only. The embedded e-invoice names
  the same IBAN as a SEPA transfer.

## [0.16.0] – 2026-11-29

### Added
- Numbers by fiscal year (#101). *Settings → Number sequences* starts with *Fiscal year starts
  in*: sequences with *Reset every year* then start again in that month, and `{YYYY}` and `{YY}`
  stand for the year in which the fiscal year began. The new placeholders `{YYYY+1}` and
  `{YY+1}` give the year after it, so `{YYYY}{YY+1}-{NNN}` numbers 202627-001 from 1 October
  2026. The preset is January, so nothing changes unless you choose another month; a new month
  never restarts the counter of the fiscal year in progress.
- Issuing an invoice, finalising a quote or cancelling an invoice says when the document is the
  first of a new year and which number it gets.

### Fixed
- Deleting a tax rate that a draft or an article started to use at the same moment no longer
  ends in a server error; the rate stays, with the usual hint to hide it instead (#105).
- *Settings → Number sequences* shows the counter after invoices issued meanwhile. Before, saving
  a change there could offer a number already taken and failed with "Something went wrong"; a
  counter whose number is taken now says so at the counter.

## [0.15.0] – 2026-11-19

### Added
- *Duplicate* on articles and recurring invoices. It opens a new article or plan filled in with
  the one you came from; nothing is saved until you save it. The copy of an article gets the next
  number, the copy of a plan starts today and keeps an end date that is still ahead.

## [0.14.0] – 2026-11-14

### Added
- Own units per company (*Settings → Units*): each unit has the label the invoice prints, a
  description for you, its code of the EN 16931 unit list for the e-invoice (UN/ECE
  Recommendations 20 and 21, checked on saving) and, if you like, its own label on invoices in
  the other languages. Every company starts with the units of before, worded in its document
  language; *From catalogue …* adds common ones by group, among them dz (Doppelzentner, DTN),
  hectare, carton and pallet. The list sets the order of the selects, sorted by dragging, the
  arrows or Alt+↑/↓. *Remove* deletes a unit nothing uses and hides one in use; issued
  documents keep the code and label they were issued with (#95).

### Changed
- Quotes: *Finalise* instead of *Mark as sent*. It gives the quote its number and locks it;
  only then is it ready for the PDF and the e-mail. The status of such a quote is *Open*
  instead of *Sent*; a quote sent by e-mail still says so in its history.

## [0.13.0] – 2026-11-13

### Added
- `{DD}` in number patterns: the day the number is assigned, for documents the day of issuing,
  e.g. `R{YYYY}{MM}{DD}-{NN}` (#86).
- Own tax rates per company (*Settings → Tax rates*): each rate has a name, its category for the
  e-invoice (S, Z or E), an exemption reason, a notice for the invoice and percentages with the
  date they apply from; a change is added with *Change from date …*. Every company starts with
  the rates of its country, further presets are taken over with *From preset …*, among them the
  German average rates of § 24 UStG (5.5 %, 19 %, 7.8 % since 2025). Saving checks the rules of
  EN 16931 (S above 0 %, Z and E at 0 %, E with a reason), so the e-invoice stays valid. Line
  items and articles choose a rate, grouped into taxable and without tax; rates in use are
  hidden instead of deleted, and issued documents keep the rate they were issued with (#80).
- Optional and alternative items in quotes: an item's *In total* is *Yes*, *Optional* or
  *Alternative to line …*. Such items show their amount in brackets, muted, with a tag in the PDF
  and a note below the totals; VAT, discount and the total leave them out. *Turn into invoice*
  then asks which items the customer took, with the total of the choice, and the invoice gets
  them as ordinary lines (#87).

### Changed
- The editor numbers line items as the PDF does: text lines and pass-through items have no
  number, so *Line 3* in the editor is position 3 on paper.

### Fixed
- Quotes no longer say a hidden detail goes "only in the e-invoice" or that the reference is
  needed for the XRechnung: a quote has no e-invoice. A detail hidden in the print template now
  reads "Not in the PDF" there.

## [0.12.0] – 2026-11-12

### Added
- The details top right of documents in your order (*Settings → Print template*, *Details top
  right*): customer number, due date, date of supply and reference can be hidden, the date of
  supply with a warning that it is mandatory (#60). Fields add a project, contract number, purchase
  order, sales order, delivery note, tender or lot, object or cost centre: each invoice and quote
  asks for the values next to its dates, prints them when filled in and puts them into the
  e-invoice (BT-11 to BT-19). Own fields with a name of your choice print in the PDF (#62).
- Several print templates (*Settings → Print template*): one is the default, a customer or an
  invoice can take another one, chosen on the customer and at the top of the editor. Each
  template has its own design, logo place, details top right and footer. *Sample PDF* downloads
  the latest invoice with a template, marked as a sample, to send before switching. Issued
  documents keep their template; customers and drafts of a deleted one take the default (#48).

### Fixed
- Texts with the characters U+FFFE or U+FFFF are refused: they are not allowed in XML and made
  the e-invoice invalid.

## [0.11.0] – 2026-11-09

### Added
- *Attachments* on new invoices and quotes too: *Add PDF* works before the first save. The PDFs
  wait in the browser and are attached when the draft is saved; a new document that is never
  saved leaves nothing behind (#75).

### Fixed
- Saving or issuing a new invoice or quote keeps *Save* and *Issue* locked until it is done, and
  the clicked button shows that it is working. Before, they unlocked as soon as the draft had been
  created, and a further click created another document.
- Every button that saves, sends, prints or changes something does so once per click: it stays
  locked, with a spinner, until its work is done, and unlocks again on an error. Before, a held
  ⌘↵ / Ctrl+↵ could create a customer or article several times, Enter while the payment dialog
  closed recorded a payment twice, and a mail could go out twice when its dialog was closed and
  opened again while sending; duplicating, printing and confirming dialogs could run twice, too.
  Deleting an import template now reports a failure.
- An action whose answer was lost on the way, e.g. when the Wi-Fi dropped or the computer
  slept, no longer runs twice when it is tried again: creating, issuing, paying, sending,
  uploading and importing carry an `Idempotency-Key`, and the server answers a repeat from the
  first request (ADR 0041, #77). If it cannot tell whether the first went through, it says so
  instead of running it again. The setup of an update cannot be started twice.
- Keyboard shortcuts no longer report an error in the browser console when Chrome autofills a
  field.

## [0.10.0] – 2026-11-05

### Added
- Pass-through items, such as fees paid in the customer's name and for their account: a line's or an
  article's *Tax rate* offers *Pass-through item (no VAT)*, for third-party invoices made out in the
  customer's name only. Such lines carry no VAT and no document discount, count in full in the
  total, QR codes, payments and reminders, and print in a block of their own after the VAT lines,
  several with their sum. They are not revenue on the dashboard; the export shows them in a column
  of their own, the e-invoice as category E with VATEX-EU-79-C. The article import reads
  "durchlaufend" and "pass-through" (#46).
- *Attachments* on saved drafts of invoices and quotes: *Add PDF* attaches up to 10 PDFs of up to
  20 MB together, so that they fit into one e-mail, such as the third-party invoice of a
  pass-through item; the upload refuses a file beyond that. Issuing freezes them with the
  document. They go out by e-mail after the PDF and the XRechnung, and the export's ZIP puts them
  next to the document's PDF (#46).

### Changed
- The export for bookkeeping has a column *Rounding* when a document in it was cash rounded: with
  it, the amounts add up to *Gross* exactly.
- A ZIP of the export holds 2 GB at most; beyond that, the export asks for a shorter period.

### Fixed
- In the program for Windows and Mac, a click on an attachment or on the PDF of a reminder saves
  the file. It opened the default browser, which only answered "session expired". The *PDF* button
  of a document saves the file there, too.
- In the program on a Mac and in Safari, a click on a row of the document list opens that document.
  It opened the last one in the list, whichever row was clicked.

## [0.9.0] – 2026-11-01

### Added
- Choose the bank account per quote or invoice: with more than one account in the document's
  currency, the editor's *Dates* card offers *Bank details*, the default account preselected.
  Recurring invoices carry the choice to the invoices they write. Drafts and plans whose account
  is deleted fall back to the default account; issued documents keep theirs (#45).
- Accounts of a third party, e.g. a financial service provider that collects the payment: tick
  *Account belongs to a third party* and enter the holder's address. Documents paid to it list
  the payee, IBAN and BIC in a small table that stays on one page with the payment terms above it,
  the Swiss QR-bill names the holder at that address, and the e-invoice names the payee (BG-10).
  Such an account appears in the footer only on documents paid to it. The demos have an invoice
  collected by such a provider.
- Placeholders `{kontoinhaber}` and `{kontoinhaber_adresse}` for texts and e-mails: the holder of
  the account the document is paid to and their address on one line, a third party's or, for own
  accounts, the company's. A payment text naming the provider that receivables were assigned to
  follows the account chosen on the invoice.
- *Settings → Print template → Footer*: the bank details can be left out (*None*). The payment
  details and QR codes stay.
- *Share* on an issued document hands its PDF to the share sheet of the phone (and of Safari on a
  Mac), e.g. to mail or a messenger. Browsers that cannot share files show no such button.
- *Invoices → Export* downloads the issued invoices and credit notes of a month, quarter, year or
  custom period, by invoice date, for the bookkeeping: as Excel, CSV (UTF-8, semicolons, the
  company's decimal separator) or a PDF list, with net and tax per VAT rate, payments, open and
  written-off amounts and totals per currency. *Add the invoice PDFs as a ZIP* puts every PDF
  next to the list, named after its number. Invoices taken over from a previous program are
  included with their original PDF (#47).

### Changed
- Text templates ticked in the editor are separated by a blank line, and a blank line in a text
  prints as a small gap between paragraphs instead of a whole empty line.
- A new quote or invoice starts with today as its *Date*, and so do duplicates and invoices made
  from a quote. The field stays editable; cleared, the document takes the date of issuing as
  before. Existing drafts keep their dates, recurring invoices are dated by their plan.

### Fixed
- Issuing no longer reports an error when the invoice is issued but its PDF could not be stored
  right away. The editor stayed on the draft and later saves failed; now the issued invoice
  opens, and its first download stores the PDF. Issuing keeps the logo of that day, so such a
  PDF shows it even when the logo was changed meanwhile.

## [0.8.8] – 2026-10-27

### Fixed
- A cancellation invoice no longer offers *Mark as paid* and *Record payment*: it reverses its
  invoice, so nobody pays it. Rhinvoice refused such a payment before too, but with an unclear
  message.

## [0.8.7] – 2026-10-27

### Added
- *Settings → Bank accounts* points out that a Swiss euro account needs its BIC: without it, euro
  invoices to customers in the EU get no EPC QR code.

### Changed
- An installation names its maker only in *About Rhinvoice*: the foot of the navigation shows the
  version alone, and neither the login page nor the start window of the programs for Windows and
  Mac says "made by webberz" any more. The public demos still do, next to their legal pages.
- The public demos say in their banner that their bank accounts are examples and nothing should be
  transferred. Banking apps reject the Swiss QR code of a CHF invoice there, because the example
  QR-IBAN from SIX belongs to no bank; the FAQ explains it.

### Fixed
- In the Swiss demo, euro invoices to customers in the EEA carry the EPC QR code: its euro
  account had no BIC, which a Swiss account needs for the code.

## [0.8.6] – 2026-10-26

### Changed
- The programs for Windows and Mac are signed. The Mac apps (Rhinvoice and Rhinvoice Beta) carry
  the developer's Apple certificate and are notarized by Apple: macOS opens them from the first
  start, without the detour through *System Settings → Privacy & Security → Open Anyway*. The
  Windows setups are signed with Azure Artifact Signing, and Windows shows their publisher; while
  the certificate is new, SmartScreen may still ask once.
- On a Mac the running program is called *Rhinvoice Helper* (*Rhinvoice Beta Helper*) instead of
  *python3*, in the Activity Monitor and in firewalls such as Little Snitch, for example when it
  checks for updates.

## [0.8.5] – 2026-10-24

### Changed
- Each thing has one keyboard letter, the same in every language: alone it creates one, after
  *G* it opens the list. **I** new invoice (**N** keeps working), **Q** new quote, **C** new
  customer, **A** new article; *G Q* goes to the quotes (*G O* keeps working). **C** and **A**
  worked only in the customer and article lists before; the command palette now shows them.

## [0.8.4] – 2026-10-19

### Added
- A first invoice no longer ends in a dead end. A new invoice says on top when there is no
  customer yet; the customer search offers "Create “…” as a new customer" when it finds
  nothing. The full customer form opens in a panel beside the invoice, and the saved customer
  is chosen. What issuing still needs (a bank account in the invoice's currency, the company's
  VAT number or tax number, the customer's VAT number) is listed on top of the editor while
  writing, with buttons that open the form for it; the draft saves meanwhile, and *Issue* leads
  there first. The draft preview of the API names these as `issue_blockers`.
- *Save as article* beside *Apply* keeps a typed position as an article, so the line search
  finds it next time.

### Changed
- The update notice of a Docker installation that follows `latest` shows only the command
  `docker compose pull && docker compose up -d`; the line for `.env` appears only when `.env`
  pins a version. Download the current `deploy/compose.yml` once, which tells the app how
  `.env` is set; with an older one the notice shows the line "only if .env pins a version".

### Fixed
- Rhinvoice Beta now offers a newer test version of the same version number as an update, for
  example `v0.8.4-rc.3` after `v0.8.4-rc.2`, and shows the candidate beside the version.
  It is installed and, if it does not start, taken back like any update (ADR 0035).
  Installations of Rhinvoice Beta need a setup of 0.8.4 or later once.
- In a new invoice, "Discard" on the empty first position removes it. Before, it checked the
  empty position, which then stayed open with "Please fill in this field."
- Number fields name the allowed range when a value does not fit, for example "Please enter a
  number from 0 to 100." for a discount of -12 or 150. The example in the message for input
  that is no number follows the number format of the installation.
- The preview in Settings › Print template shows a sample invoice to a made-up customer before
  the first customer exists, instead of an error.
- Opening a form no longer leaves a blocked script and the note "'script-src' was not
  explicitly set" in the browser console: the form checks no longer try `eval`, which the
  Content-Security-Policy forbids.

## [0.8.3] – 2026-10-18

### Security
- The desktop updater checks more strictly: a downloaded setup is checked again right before
  it runs (on a Mac also before the disk image is opened) and removed if it changed; only one
  setup downloads at a time; release information with an unexpected version, address or
  checksum is ignored; an update folder that this program did not download and check
  completely is downloaded again instead of started.
- The Windows and Mac programs no longer look for Python modules in the folder they were
  started from (`python -P`). This applies to installations from the next setup on; the
  command for restoring a backup on Windows now includes `-P`.
- Rhinvoice now counts the size of a request while it arrives, so a request sent in pieces is
  refused at the same limit as any other (ADR 0034).
- The larger limits for imports and files only apply to file uploads; any other request is
  limited to 2 MB.
- The program for Windows and Mac only answers requests to its own address (127.0.0.1 or
  localhost), so a web page cannot reach it under another name.
- Every installation limits sign-ins, password changes and password resets to 10 per minute per
  address.
- The PDF printer of the Windows and Mac program runs no scripts and loads nothing from the
  network, like the Docker setup.
- File names of attachments lose control characters before they are sent back.
- `.env.example` no longer contains a placeholder database password: Docker Compose does not
  start until you set one.

### Changed
- Rhinvoice Beta has its own icon: Rhinvoice's with a striped edge at the bottom, so the two
  apps are easy to tell apart in the Dock, the taskbar, the Start menu and on the start card.

### Fixed
- Windows on ARM (e.g. in Parallels on a Mac) now gets updates from within the program,
  instead of a link to the releases page: the program asks for the package of its own x64
  runtime, not of the processor. Installations up to 0.8.2 need the new setup once.

## [0.8.2] – 2026-10-18

### Added
- A new setup for Windows or Mac now installs from within the program: **Update now**
  downloads it in the background with its progress, checks it like an update, and after
  asking closes Rhinvoice, installs the new version and starts it again. On a Mac the app is
  replaced in place; if that fails, the disk image opens. **Download the setup yourself**
  stays for a failed download (ADR 0031).

### Changed
- Before Rhinvoice closes or restarts for an update, it asks first and says when a form
  still holds unsaved changes; **Later** leaves everything as it is.

### Fixed
- Running a Windows setup while Rhinvoice ran stopped at files in use ("DeleteFile failed; code
  5"). The setup now asks to close Rhinvoice and checks again until it is closed, also closes
  what keeps Python modules open and stops a database left running before it replaces files.
- The error summary at the top of a form now names the field of each message
  ("Postcode: Please fill in."), not only the message.

## [0.8.1] – 2026-10-18

### Changed
- Release candidates for Windows and Mac come as **Rhinvoice Beta**, a separate program
  installed beside Rhinvoice: its own name, shortcuts, uninstall entry, data folder
  (`%LOCALAPPDATA%\Rhinvoice Beta`, `~/Library/Application Support/Rhinvoice Beta`), logs and
  backup folder. Installing a candidate no longer touches the data of Rhinvoice. Rhinvoice Beta
  is offered newer candidates as updates; Rhinvoice only released versions, also with
  `"update_channel": "test"` in `rhinvoice.json`, which is no longer read.
- On a Mac, Rhinvoice is now `ch.webberz.rhinvoice` for the system. After installing the next
  setup (not after an in-app update) you sign in once more; the data stays.

### Fixed
- On a Mac, the window of the old version goes away when an update restarts Rhinvoice. Until
  now it stayed on screen, frozen, beside the new version's window, with a second Rhinvoice
  icon in the Dock, until Rhinvoice was quit. This applies to updates from this version on:
  the update to it still leaves the frozen window once; closing the new window ends both.

## [0.8.0] – 2026-10-17

### Added
- The programs for Windows and Mac can switch the update check off: `"update_check": false` in
  `rhinvoice.json` (Docker: `RHINVOICE_UPDATE_CHECK=false`).
- Customers in Germany have the field **Leitweg-ID or fixed buyer reference**. Entered once, it
  is the buyer reference of every XRechnung to that customer; otherwise the invoice's
  *Reference* is used, as before, and with a Leitweg-ID the *Reference* goes into the
  e-invoice as the order reference (BT-13). Issued invoices keep the value of the day they
  were issued.
  The customer import recognises a "Leitweg-ID" column.
- For customers in Germany, the dialog before issuing also names what the XRechnung lacks,
  while the invoice can still be completed. The editor says below *Reference* whether the
  customer's Leitweg-ID applies or a reference is needed for the XRechnung.
- Documents in **French** and **Italian**, as written in Switzerland: invoices, quotes,
  credit notes, payment reminders, e-mails, ready-made texts and the QR-bill payment part. Legal
  notices of Swiss and Liechtenstein companies use the terms of the VAT Act in its French (LTVA)
  and Italian (LIVA) version; German and Austrian companies get the mentions of the EU VAT
  Directive ("Autoliquidation", "inversione contabile"). Choose the language per document, per
  customer or as the company's default; the dunning settings have a French and an Italian text
  per level.
- The interface in **French** and **Italian** (Swiss variants): choose *Français* or *Italiano*
  with the globe icon; a browser set to French or Italian opens in that language. Amounts and
  dates keep the Swiss style (`CHF 1’234.50`, `05.01.2026`). Both are machine translated; the
  language menu and *About Rhinvoice* say so and ask for corrections.
- rhinvoice.com in French (`/fr/`) and Italian (`/it/`), with legal notice and privacy notice.
  The docs are in French and Italian too, every page. These texts were machine-translated and say
  so at the top, with a link to report a wrong translation.

## [0.7.4] – 2026-10-16

### Added
- *About Rhinvoice* has **Report a problem**: it copies the version, the system and the end of
  the log (programs for Windows and Mac) and opens a GitHub bug report. Nothing is sent by itself.
- An update test channel: `RHINVOICE_UPDATE_CHANNEL=test` (or `"update_channel": "test"` in the
  programs' `rhinvoice.json`) also offers release candidates, for test installations.
- The programs for Windows and Mac open their window where it was closed, as large as it was
  (or maximized).

### Fixed
- Opening a page for the first time no longer blanks the whole window for a moment; the
  navigation stays. The programs for Windows and Mac load all pages shortly after the start.
- On Windows the start card and the program window open in the middle of the main screen,
  no longer near its top left.

## [0.7.3] – 2026-10-15

### Added
- *About Rhinvoice* has a button **Check for updates** that asks for a new version right away.
- The programs for Windows and Mac show a start card with the logo and the current step right
  after the double-click, until their window opens.

### Changed
- Starting the program for Windows and Mac a second time brings its open window to the front
  instead of opening another one.

### Fixed
- The notice about a new version appears within a minute of starting Rhinvoice. The page
  asked before the first check had run and then waited an hour.

## [0.7.2] – 2026-10-15

### Fixed
- Reminders, recurring invoices and the imports lead back to their list above the title, as
  the documents do.

## [0.7.1] – 2026-10-15

### Changed
- The setups for Windows and Mac are smaller: the Mac disk image is packed with LZMA, and the
  bundled Python leaves out what Rhinvoice never uses (its tests, Tk, IDLE, pip, debug symbols).
  Compiled Python files are no longer shipped; the program writes them into its cache on the
  first start, which therefore takes a few seconds longer once.
- The Windows setup always installs into `%LOCALAPPDATA%\Programs\Rhinvoice`, and uninstalling
  removes only the parts it installed there. An installation in another folder keeps it.

### Fixed
- Articles show and ask for the price in the company's currency first: euros for a company in
  Germany or Austria, also on a phone, where only that column fits.

## [0.7.0] – 2026-10-15

### Added
- **Rhinvoice without Docker (beta):** a setup for Windows 10/11 and a Mac app (macOS 12 or later,
  Apple silicon) with their own window and icon. They bring the database and everything else
  with them; PDFs are printed with Edge on Windows and with a bundled Chromium on the Mac. The
  data lies in the user's own folder and stays when the program is removed (ADR 0021). The
  setups are not signed yet: Windows and macOS ask once before they open them.
- Updates in the program: a quiet card at the foot of the sidebar and the *About* dialog say when
  a newer version exists. Without Docker one click installs it and restarts the program; a new
  version that does not start is taken back with the database from before it (ADR 0022). With
  Docker the card shows the commands. The check asks GitHub once a day for a signed `release.json`
  and can be switched off with `RHINVOICE_UPDATE_CHECK=false`.
- Backups without Docker: *Settings → Backup* chooses a folder (OneDrive, Dropbox, iCloud Drive,
  Google Drive, a network drive or a USB disk) and shows the recovery key once. The program then
  backs up as the backup container does: daily, after issuing or cancelling documents and on
  request, encrypted with restic, 7 daily, 4 weekly, 12 monthly and every yearly backup kept.
  `--restore` brings a backup back, also on a new computer (ADR 0023).
- A way back from a forgotten password: *Forgot password?* on the login page. On a server it
  names the new commands `rhinvoice user list` and `rhinvoice user reset-password`; in the
  installation without Docker it puts a one-time code into the data folder and opens the file.
  A new password also ends the account's other sessions and a lock after failed logins (ADR 0024).

### Fixed
- The overview shows the company's currency first. A company in Germany or Austria saw Swiss
  francs as soon as one document was in CHF, and before its first invoice.

## [0.6.2] – 2026-10-13

### Changed
- The original PDF of an invoice taken over from another program is fitted to the width, without
  the thumbnails of the browser's viewer (in Chromium browsers).

## [0.6.1] – 2026-10-13

### Fixed
- The backup container backs up at once after it created a new repository. Before, a repository
  made after earlier successful backups (another target, another access to the same one) stayed
  empty until the next daily backup, while the dashboard still showed the last successful one.
- A backup asked for while the repository is being created no longer fails with "config file
  already exists".

## [0.6.0] – 2026-10-13

### Added
- Writing off invoices that will not be paid: *More actions → Write off …* on an open invoice, with
  date, reason and note. The invoice stays as issued and nothing goes to the customer; it is no longer
  open, overdue or reminded, and it does not count as paid. A payment that comes in later is recorded
  as usual, and a write-off made by mistake can be taken back. Invoices taken over from another
  program can be written off too.
- The invoice list has the view *Written off* with the bad debts per year and currency: written off,
  paid later, loss, net and the tax contained. Each country names them and its tax rule in its own
  words (CH/LI Art. 41 MWSTG, DE § 17 UStG, AT § 16 UStG).

### Changed
- Backups to Google Drive are documented with an OAuth client ID of your own, because rclone retires
  its shared one during 2026: the steps in the Google Cloud console, moving an existing backup over,
  and a restore test in a second installation with every command.

## [0.5.6] – 2026-10-13

### Added
- Legal notice and privacy notice on rhinvoice.com, linked from the website, the docs and the
  login page of the public demo. Installations of your own do not show them.

## [0.5.5] – 2026-10-13

### Added
- The logo on the login page leads to rhinvoice.com, and the strip on every page of the public demo
  links it too.

## [0.5.4] – 2026-10-13

### Added
- The user documentation at [rhinvoice.com/docs](https://rhinvoice.com/docs/), in English and German:
  getting started, the rules of each country, invoices, moving over from another program, running
  it, questions, and these release notes. Features newer than the first public release are marked
  "Since version …".
- How more company countries come in: one country profile per country, with the Netherlands as the
  example (docs and landing page).

### Changed
- The interface links its guides (backup, installation, imports) to the docs in its own language
  instead of Markdown files on GitHub.

## [0.5.3] – 2026-10-13

### Fixed
- PDF footer: a long commercial register entry ran past the page edge. It now takes one line per
  comma-separated part ("Amtsgericht Kempten, HRB 12345"), and the label "Commercial register" is
  left out when the entry already names it ("Handelsregister des Kantons Zürich, …").

## [0.5.2] – 2026-10-13

### Fixed
- A session that ends while the app is open (expired, logged out elsewhere, or the hourly reset
  of the demo) now leads straight to the login, which says why. Before, pages showed "E-mail
  address or password is incorrect". The API answers such requests with the codes
  `session_expired` and `not_logged_in` instead of `authentication_failed`, which is now kept
  for wrong credentials.

## [0.5.1] – 2026-10-13

### Changed
- The public demo takes no uploads any more: importing customers, articles and invoices is
  switched off there, and the import page says how to try it on an own installation. Request
  bodies in the demo may have at most 2 MB.

## [0.5.0] – 2026-10-13

### Added
- Old invoices come over from the program used before, with their original PDFs: a list (CSV or
  Excel) and the folder of PDF files, single files or ZIP files. Each becomes a locked invoice with
  its number, date, customer and amounts, and its PDF as the invoice; reminders, corrections and
  copies of the same number are kept as attachments. Customers are found by number or name, unknown
  ones are created and archived. Imported invoices appear in lists (marked "Taken over"), search,
  the customer's history and the revenue, and open ones can be paid. The invoice sequence continues
  behind the imported numbers. See docs/import.md and ADR 0019.
- An imported invoice without PDF takes its PDF later on its page; further files become attachments.
- Uninstalling: how to remove the containers, data and images (docs/install.md), and the
  installation's name in `.env` (`COMPOSE_PROJECT_NAME`).

## [0.4.3] – 2026-10-12

### Added
- Customers keep the date they became customers: the import reads it from a column such as
  "Kunde seit", "Angelegt am" or "Created" (14.03.2019, 2019-03-14, also with a time), also when
  updating customers already imported. The customer page shows it next to the number.
- The Swiss VAT rates of 2011 to 2017 (8 / 2.5 / 3.8 %): article lists of older programs with
  "8" as their rate import, so do documents with a supply in those years.
- Article units such as "monatlich", "pro Monat", "jährlich" or "wöchentlich".

## [0.4.2] – 2026-10-12

### Changed
- A new logo: an invoice page with the Rhine and its four countries. It is the favicon and the
  home-screen icon on phones, and appears in the app, on rhinvoice.com and in the previews.

## [0.4.1] – 2026-10-12

### Changed
- The public demo takes imports of at most 200 KB and 200 rows, so it cannot be filled with junk;
  the import page says so. Installations of your own keep their limits (5 MB, 10'000 rows).

## [0.4.0] – 2026-10-12

### Added
- PDF output through Gotenberg with a live paper preview in the editor; issued documents keep
  their first PDF (SHA-256).
- Swiss QR-bill (QR reference or creditor reference) for Switzerland and Liechtenstein, EPC QR code
  (GiroCode) for Germany and Austria and for euro invoices from Switzerland and Liechtenstein to
  customers in the EEA; mandatory invoice details checked before issuing.
- Print templates (classic, modern, plain) with logo position and size, font, sender line,
  contact details, position numbers and all bank accounts in the footer; issued documents keep
  the layout of the day they were issued.
- Payment reminders and dunning letters in three levels with new deadlines, optional fees and
  texts per language; the PDF asks for the open amount plus the fee.
- Import of customers and articles from CSV, XLSX and XLS with column mapping, test run,
  duplicate handling and saved templates.
- Backups with restic in their own container: daily and after issuing, to S3, SFTP, a local
  folder or Dropbox, Google Drive and others through rclone; state on the dashboard and in the
  settings, restore with `make restore`.
- First-start wizard (country, company) and a setup checklist on the dashboard.
- A hint in the editor when an EU business customer lacks the VAT number for reverse charge.
- E-invoices: every issued invoice and cancellation embeds a ZUGFeRD / Factur-X invoice
  (EN 16931) in its PDF, for all countries and switchable in the print template; XRechnung 3.0
  download for German authorities; the invoice tells what is missing for either. Validated in CI
  with the KoSIT validator and Mustang.

- Demo data for a test installation: `rhinvoice demo` (or `make demo`) adds customers, articles and
  about 21 months of invoices, payments and quotes.

- The app refuses to start (and to migrate) on a database set up by a newer version, with a
  message that says what to do, instead of failing later on single actions.
- Recurring invoices: plans that write an invoice every month, quarter, half-year or year, as a
  draft, issued, or issued and sent by e-mail, with the covered period as service period. The web
  server writes them by itself (each period once, missed periods caught up); `rhinvoice recurring`
  does it at once. An issued invoice can be made recurring.
- Sending by e-mail: invoices, quotes, credit notes and reminders go out from Rhinvoice with their
  PDF (and the XRechnung on request) through the company's own mail server (SMTP), set up with a
  test mail under Settings → E-mail. Templates per kind and language with placeholders (new:
  `{firma}`); every mail is noted in the document's history. A refused mail shows the server's
  answer.
- Goods and services: articles and positions say what they supply. Goods to EU businesses with a
  VAT number are tax-free intra-Community supplies (e-invoice category K with the place of
  delivery), goods leaving the VAT area are tax-free export deliveries, also to private customers;
  each with its own notice, also on mixed invoices. The editor reminds of the proof of export or
  arrival.

- A language menu at the top right (also on the login page): Deutsch (Schweiz, Deutschland,
  Österreich) or English, kept per browser. Version, licence and links under "About Rhinvoice"
  in the account menu and at the foot of the sidebar.

- Country profiles: everything that differs between Switzerland, Liechtenstein, Germany and Austria
  (VAT law, rates, notices, mandatory details, payment codes, terms) lives in one profile per
  country, which the interface reads from the API. Adding a country is described in
  `docs/adding-a-country.md`.

- Demo mode (`RHINVOICE_DEMO`) for a public demo: the data is reset every hour, the login page
  logs in with one click, what would lock visitors out or send mail is refused, and logins and
  changes are rate-limited. `deploy/demo/` runs Switzerland, Germany and Austria side by side
  behind Caddy, isolated from the internet.
- At most two password checks (argon2, 64 MiB each) run at the same time; a burst of logins waits
  instead of exhausting the memory.

### Fixed
- The overview kept an empty gap at the top once the setup checklist was hidden.
- The import read a rate of 13 % as Austria's 10 % rate; rates are now read from the company's
  country (13 % is Austria's own rate, 16 % and 5 % German ones of 2020). A rate the country never
  had (e.g. 19 % for a Swiss company) is reported instead of being taken as the standard rate.
- German documents print "Ihre USt-IdNr." instead of "Ihre UID"; the tax name is "USt." everywhere.
- The first-start wizard shows the VAT rates of the day instead of fixed text.
- The 5-centime rounding and the QR-IBAN are only offered where they apply (Switzerland,
  Liechtenstein).
- Paying or cancelling invoices issued by an earlier version failed with a conflict.
- Cancellations without VAT wrote a tax total of "-0.00" into their e-invoice, which Mustang
  rejects (BR-CO-14).
- The article list's button said "Neuer Kunde".

### Changed
- Rhinvoice is licensed under the GNU Affero General Public License v3.0 or later; contributions
  come under a contributor licence agreement. The project lives at `github.com/rhinvoice/rhinvoice`
  and its images at `ghcr.io/rhinvoice/rhinvoice`.
- The overview is a cockpit: revenue this year against last year with a trend line, open and
  overdue amounts, open quotes with the acceptance rate, open invoices by age, the longest overdue
  ones, the best customers, the payments to expect per week and the latest activity, per currency.
- The architecture decision records are written in English.
- All PDFs are PDF/A-3b, made from Chromium's output without changing pages, fonts or tags.

## [0.3.0] – 2026-10-11

First preview release.

### Added
- Quotes, invoices and cancellation invoices: create, edit, issue, mark as paid (also partially),
  remove payments, cancel, duplicate, turn a quote into an invoice.
- Calculation with line and document discounts, net or gross prices, VAT per rate and Swiss
  5-cent rounding; dated VAT rates for Switzerland, Liechtenstein, Germany and Austria; automatic
  tax treatment (domestic, reverse charge, export, small business, exempt) with a logged manual
  override.
- Numbers are assigned when issuing, without gaps; issued documents are immutable (also enforced
  by the database), corrections only by cancellation.
- Invoice and quote lists with views (open, overdue, paid …) and full-text search; dashboard with
  open, overdue and paid amounts, monthly revenue and recent activity.
- Customers and articles with search, archive and document history; company, logo, bank accounts
  (IBAN/QR-IBAN) and number sequences in the settings.
- Login with optional two-factor authentication, keyboard shortcuts, command palette, light and
  dark mode, German (CH/DE/AT) and English.

### Not yet included
- PDF output, Swiss QR-bill and EPC-QR, e-invoices, import, backup, onboarding assistant.
