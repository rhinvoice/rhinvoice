"""Composition root: wires the adapters into the use case handlers."""

from __future__ import annotations

import platform
import threading
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from rhinvoice.application.backup.handlers import BackupHandlers
from rhinvoice.application.catalog.handlers import ArticleHandlers
from rhinvoice.application.catalog.units import UnitHandlers
from rhinvoice.application.company.currencies import CurrencyHandlers
from rhinvoice.application.company.handlers import CompanyHandlers
from rhinvoice.application.customer.handlers import CustomerHandlers
from rhinvoice.application.demo.handlers import DemoHandlers
from rhinvoice.application.document.dashboard import DashboardHandlers
from rhinvoice.application.document.export import ExportHandlers
from rhinvoice.application.document.handlers import DocumentHandlers
from rhinvoice.application.document.printing import PrintHandlers
from rhinvoice.application.dunning.handlers import DunningHandlers
from rhinvoice.application.idempotency.handlers import IdempotencyHandlers
from rhinvoice.application.identity.handlers import IdentityHandlers
from rhinvoice.application.identity.reset import PasswordReset
from rhinvoice.application.importing.handlers import ImportHandlers
from rhinvoice.application.mail.handlers import MailHandlers
from rhinvoice.application.numbering.handlers import NumberingHandlers
from rhinvoice.application.onboarding.handlers import OnboardingHandlers
from rhinvoice.application.recurring.handlers import RecurringHandlers
from rhinvoice.application.support.handlers import SupportHandlers
from rhinvoice.application.tax.handlers import TaxRateHandlers
from rhinvoice.application.text.handlers import TextHandlers
from rhinvoice.application.updates.handlers import UpdateHandlers
from rhinvoice.domain.shared.clock import Clock, SystemClock
from rhinvoice.infrastructure.db.uow import SqlUnitOfWork, make_engine
from rhinvoice.infrastructure.einvoice.cii import CiiWriter
from rhinvoice.infrastructure.export.writer import FileExportWriter
from rhinvoice.infrastructure.identity.reset_file import FileResetDelivery, open_with_system
from rhinvoice.infrastructure.importing.reader import SpreadsheetReader
from rhinvoice.infrastructure.mail.content import PrintedMailContent
from rhinvoice.infrastructure.mail.smtp import SmtpSender
from rhinvoice.infrastructure.rendering.chromium import LocalChromiumPrinter
from rhinvoice.infrastructure.rendering.html import JinjaDocumentRenderer
from rhinvoice.infrastructure.rendering.pdf import ChromiumPdfRenderer, GotenbergPrinter
from rhinvoice.infrastructure.security import Argon2PasswordHasher, PyOtpTotpService
from rhinvoice.infrastructure.support.program_log import ProgramLogFile, system_name
from rhinvoice.infrastructure.updates.feed import installed_version, release_feed

if TYPE_CHECKING:
    from sqlalchemy import Engine

    from rhinvoice.api.settings import Settings
    from rhinvoice.application.backup.ports import BackupArchive, BackupSetup
    from rhinvoice.application.document.printing import PdfRenderer
    from rhinvoice.application.updates.ports import SetupInstaller, UpdateInstaller
    from rhinvoice.infrastructure.rendering.pdf import PagePrinter


@dataclass(frozen=True, slots=True)
class Container:
    settings: Settings
    engine: Engine
    clock: Clock
    identity: IdentityHandlers
    password_reset: PasswordReset
    company: CompanyHandlers
    customers: CustomerHandlers
    articles: ArticleHandlers
    tax_rates: TaxRateHandlers
    units: UnitHandlers
    currencies: CurrencyHandlers
    numbering: NumberingHandlers
    documents: DocumentHandlers
    dashboard: DashboardHandlers
    texts: TextHandlers
    printing: PrintHandlers
    exports: ExportHandlers
    backup: BackupHandlers
    imports: ImportHandlers
    onboarding: OnboardingHandlers
    dunning: DunningHandlers
    demo: DemoHandlers
    mail: MailHandlers
    recurring: RecurringHandlers
    updates: UpdateHandlers
    support: SupportHandlers
    idempotency: IdempotencyHandlers
    demo_reset: threading.Event = field(default_factory=threading.Event)
    """Set while a public demo is being reset: the API answers 503 meanwhile."""


@dataclass(frozen=True, slots=True)
class OwnServices:
    """What the installation without Docker brings itself; nothing of it in the Docker setup."""

    installer: UpdateInstaller | None = None
    """Installs updates (ADR 0022)."""
    setup_installer: SetupInstaller | None = None
    """Downloads a new setup and hands over to it (ADR 0031)."""
    backup_setup: BackupSetup | None = None
    """Folder and recovery key of the backups (ADR 0023)."""
    backup_archive: BackupArchive | None = None
    """Where the program's own backups go (ADR 0023)."""


NO_OWN_SERVICES = OwnServices()


def page_printer(settings: Settings) -> PagePrinter | None:
    """Gotenberg in the Docker setup, else a browser on this computer, else no PDFs."""
    if settings.gotenberg_url is not None:
        return GotenbergPrinter(settings.gotenberg_url)
    if settings.chromium_path is not None:
        return LocalChromiumPrinter(settings.chromium_path)
    return None


def pdf_renderer(settings: Settings, html: JinjaDocumentRenderer) -> PdfRenderer | None:
    """Return the renderer of the documents' PDFs; None without a ``page_printer``."""
    printer = page_printer(settings)
    return None if printer is None else ChromiumPdfRenderer(html, printer)


def build_container(
    settings: Settings,
    clock: Clock | None = None,
    own: OwnServices = NO_OWN_SERVICES,
) -> Container:
    """``own``: given by the installation without Docker (updates, backups)."""
    engine = make_engine(settings.database_url)
    effective_clock = clock or SystemClock(settings.zone)

    def uow() -> SqlUnitOfWork:
        return SqlUnitOfWork(engine)

    documents = DocumentHandlers(uow=uow, clock=effective_clock)
    imports = ImportHandlers(uow=uow, clock=effective_clock, reader=SpreadsheetReader())
    company = CompanyHandlers(uow=uow)
    customers = CustomerHandlers(uow=uow, clock=effective_clock)
    texts = TextHandlers(uow=uow)
    articles = ArticleHandlers(uow=uow, clock=effective_clock)
    html = JinjaDocumentRenderer(settings.theme_dir)
    printer = page_printer(settings)
    pdf = None if printer is None else ChromiumPdfRenderer(html, printer)
    printing = PrintHandlers(
        uow=uow,
        clock=effective_clock,
        documents=documents,
        renderer=html,
        pdf_renderer=pdf,
        e_invoices=CiiWriter(),
    )
    identity = IdentityHandlers(
        uow=uow,
        hasher=Argon2PasswordHasher(),
        totp=PyOtpTotpService(),
        clock=effective_clock,
        # A public demo shares one login: failed attempts must not lock it for everyone.
        lockout=not settings.demo,
    )
    mail = MailHandlers(
        uow=uow,
        clock=effective_clock,
        documents=documents,
        content=PrintedMailContent(printing),
        sender=SmtpSender(),
    )
    # A public demo is reset all the time; it has nothing to update.
    feed = (
        release_feed(settings.update_channel)
        if settings.update_check and not settings.demo
        else None
    )
    return Container(
        updates=UpdateHandlers(
            feed,
            installed_version(),
            effective_clock,
            own.installer,
            own.setup_installer,
            image_tag=settings.image_tag,
        ),
        support=SupportHandlers(
            installed_version(),
            system_name(
                platform.system(), platform.release(), platform.machine(), platform.mac_ver()[0]
            ),
            None if settings.log_file is None else ProgramLogFile(settings.log_file),
        ),
        settings=settings,
        engine=engine,
        clock=effective_clock,
        identity=identity,
        password_reset=PasswordReset(
            identity,
            None
            if settings.reset_code_dir is None
            else FileResetDelivery(settings.reset_code_dir, open_with_system),
            effective_clock,
        ),
        company=company,
        customers=customers,
        articles=articles,
        tax_rates=TaxRateHandlers(uow=uow),
        units=UnitHandlers(uow=uow),
        currencies=CurrencyHandlers(uow=uow),
        numbering=NumberingHandlers(uow=uow, clock=effective_clock),
        idempotency=IdempotencyHandlers(uow=uow, clock=effective_clock),
        documents=documents,
        dashboard=DashboardHandlers(uow=uow, clock=effective_clock),
        texts=texts,
        printing=printing,
        exports=ExportHandlers(
            uow=uow, clock=effective_clock, printing=printing, writer=FileExportWriter(printer)
        ),
        backup=BackupHandlers(uow=uow, clock=effective_clock, setup=own.backup_setup),
        imports=imports,
        onboarding=OnboardingHandlers(uow=uow, clock=effective_clock),
        dunning=DunningHandlers(uow=uow, clock=effective_clock, documents=documents),
        demo=DemoHandlers(
            uow=uow,
            clock=effective_clock,
            identity=identity,
            company=company,
            customers=customers,
            articles=articles,
            documents=documents,
            imports=imports,
            texts=texts,
        ),
        mail=mail,
        recurring=RecurringHandlers(
            uow=uow, clock=effective_clock, documents=documents, printing=printing, mail=mail
        ),
    )
