"""Definiciones cerradas de los 20 indicadores. Aritmética Decimal, sin red ni modelos de IA."""

from dataclasses import dataclass
from datetime import date, datetime
from decimal import Context, Decimal, ROUND_HALF_EVEN, localcontext

from .applicability import FINANCIAL_NOT_APPLICABLE, NOT_DISCLOSED, financial_kind
from .contracts import IncomingIndicator, Metric, MetricTrace, SourceRecord, TraceInput
from .facts import Accounts, AccountsError, Fact


DEFINITIONS_VERSION = "fundamentals-6"
RATIO_STEP = Decimal("0.000001")
AMOUNT_STEP = Decimal("0.01")
# Fuera de este margen, el BPA del ejercicio y el precio pueden referirse a acciones distintas.
SPLIT_RANGE = (Decimal("0.67"), Decimal("1.5"))
_CONTEXT = Context(prec=38, rounding=ROUND_HALF_EVEN)

# Cada tupla es un orden de preferencia: se usa el primer concepto publicado en las cuentas del ejercicio.
CONCEPTS = {
    "us-gaap": {
        "revenue": ("Revenues", "RevenueFromContractWithCustomerExcludingAssessedTax", "SalesRevenueNet",
                    "RevenueFromContractWithCustomerIncludingAssessedTax"),
        "gross": ("GrossProfit",),
        "cost": ("CostOfRevenue", "CostOfGoodsAndServicesSold"),
        "ebit": ("OperatingIncomeLoss",),
        "pretax": ("IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest",
                   "IncomeLossFromContinuingOperationsBeforeIncomeTaxesMinorityInterestAndIncomeLossFromEquityMethodInvestments"),
        "interest": ("InterestExpense", "InterestExpenseNonoperating", "InterestExpenseDebt", "InterestAndDebtExpense",
                     "InterestExpenseOperating"),
        "interest_paid": ("InterestPaidNet", "InterestPaid"),
        "eps_basic": ("EarningsPerShareBasic", "EarningsPerShareBasicAndDiluted"),
        "equity_total": ("StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest",),
        "cash_restricted": ("CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents",),
        "da": ("DepreciationDepletionAndAmortization", "DepreciationAmortizationAndAccretionNet",
               "DepreciationAndAmortization"),
        "da_impairment": (),
        "depreciation": ("Depreciation",),
        "amortization": ("AmortizationOfIntangibleAssets",),
        "net_income": ("NetIncomeLoss", "ProfitLoss", "NetIncomeLossAvailableToCommonStockholdersBasic"),
        "eps": ("EarningsPerShareDiluted", "EarningsPerShareBasicAndDiluted"),
        "eps_continuing": ("IncomeLossFromContinuingOperationsPerDilutedShare",),
        "diluted_shares": ("WeightedAverageNumberOfDilutedSharesOutstanding",
                           "WeightedAverageNumberOfShareOutstandingBasicAndDiluted"),
        "equity": ("StockholdersEquity",),
        "minority": ("MinorityInterest",),
        "preferred": ("PreferredStockValue",),
        "cash": ("CashAndCashEquivalentsAtCarryingValue",),
        "current_assets": ("AssetsCurrent",),
        "current_liabilities": ("LiabilitiesCurrent",),
        "inventory": ("InventoryNet",),
        "finance_income": ("InvestmentIncomeInterest", "InvestmentIncomeInterestAndDividend", "InterestIncomeOther",
                           "InvestmentIncomeNonoperating"),
        "net_interest": ("InterestIncomeExpenseNonoperatingNet", "InterestIncomeExpenseNet"),
        "debt_next_year": ("LongTermDebtMaturitiesRepaymentsOfPrincipalInNextTwelveMonths",),
        "bonds_long": (),
        "bonds_current": (),
        "lease_total": (),
        "lease_long": (),
        "lease_current": (),
        "debt_total": ("DebtLongtermAndShorttermCombinedAmount",),
        "debt_long": ("LongTermDebtNoncurrent", "LongTermDebtAndCapitalLeaseObligations"),
        "debt_long_total": ("LongTermDebt", "LongTermDebtAndCapitalLeaseObligationsIncludingCurrentMaturities"),
        "debt_current": ("DebtCurrent",),
        "debt_current_portion": ("LongTermDebtCurrent", "LongTermDebtAndCapitalLeaseObligationsCurrent"),
        "debt_short": ("ShortTermBorrowings", "CommercialPaper"),
        "shares_outstanding": ("EntityCommonStockSharesOutstanding", "CommonStockSharesOutstanding"),
        "shares_average": ("WeightedAverageNumberOfSharesOutstandingBasic",),
    },
    "ifrs-full": {
        "revenue": ("Revenue", "RevenueFromContractsWithCustomers"),
        "gross": ("GrossProfit",),
        "cost": ("CostOfSales",),
        "ebit": ("ProfitLossFromOperatingActivities",),
        "pretax": ("ProfitLossBeforeTax",),
        "interest": ("InterestExpense", "FinanceCosts"),
        "interest_paid": ("InterestPaidClassifiedAsOperatingActivities", "InterestPaidClassifiedAsFinancingActivities"),
        "eps_basic": ("BasicEarningsLossPerShare", "BasicAndDilutedEarningsLossPerShare"),
        "equity_total": ("Equity",),
        "cash_restricted": (),
        "da": ("DepreciationAndAmortisationExpense", "AdjustmentsForDepreciationAndAmortisationExpense"),
        "da_impairment": (
            "DepreciationAmortisationAndImpairmentLossReversalOfImpairmentLossRecognisedInProfitOrLoss",
            "AdjustmentsForDepreciationAndAmortisationExpenseAndImpairmentLossReversalOfImpairmentLossRecognisedInProfitOrLoss",
        ),
        "depreciation": (),
        "amortization": (),
        "net_income": ("ProfitLossAttributableToOwnersOfParent", "ProfitLoss"),
        "eps": ("DilutedEarningsLossPerShare", "BasicAndDilutedEarningsLossPerShare"),
        "eps_continuing": ("DilutedEarningsLossPerShareFromContinuingOperations",),
        "diluted_shares": ("AdjustedWeightedAverageShares",),
        "equity": ("EquityAttributableToOwnersOfParent",),
        "minority": ("NoncontrollingInterests",),
        "preferred": (),
        "cash": ("CashAndCashEquivalents",),
        "current_assets": ("CurrentAssets",),
        "current_liabilities": ("CurrentLiabilities",),
        "inventory": ("Inventories", "InventoriesTotal"),
        "finance_income": ("FinanceIncome",),
        "net_interest": (),
        "debt_next_year": (),
        "bonds_long": ("NoncurrentPortionOfNoncurrentBondsIssued",),
        "bonds_current": ("CurrentBondsIssuedAndCurrentPortionOfNoncurrentBondsIssued",
                          "CurrentPortionOfNoncurrentBondsIssued"),
        "lease_total": ("LeaseLiabilities",),
        "lease_long": ("NoncurrentLeaseLiabilities",),
        "lease_current": ("CurrentLeaseLiabilities",),
        "debt_total": ("Borrowings",),
        "debt_long": ("LongtermBorrowings", "NoncurrentPortionOfNoncurrentBorrowings"),
        "debt_long_total": (),
        "debt_current": ("CurrentBorrowingsAndCurrentPortionOfNoncurrentBorrowings",),
        "debt_current_portion": ("CurrentPortionOfLongtermBorrowings", "CurrentPortionOfNoncurrentBorrowings"),
        "debt_short": ("ShorttermBorrowings", "CurrentBorrowings"),
        "shares_outstanding": ("EntityCommonStockSharesOutstanding", "NumberOfSharesOutstanding",
                               "NumberOfSharesIssued"),
        "shares_average": ("WeightedAverageShares",),
    },
}

FORMULAS = {
    Metric.MARKET_CAP: "precio × acciones en circulación",
    Metric.ENTERPRISE_VALUE: "capitalización + deuda financiera + minoritarios + preferentes − efectivo y equivalentes",
    Metric.REVENUE_GROWTH: "(ingresos del ejercicio ÷ ingresos del anterior − 1) × 100",
    Metric.GROSS_MARGIN: "beneficio bruto ÷ ingresos × 100",
    Metric.EBITDA_MARGIN: "(EBIT + depreciación y amortización) ÷ ingresos × 100",
    Metric.EBIT_MARGIN: "EBIT ÷ ingresos × 100",
    Metric.DILUTED_EPS: "BPA diluido publicado",
    Metric.HISTORICAL_PE: "precio ÷ BPA diluido del ejercicio",
    Metric.FORWARD_PE: "precio ÷ BPA medio previsto para el ejercicio siguiente al publicado",
    Metric.EV_EBITDA: "valor de empresa ÷ EBITDA",
    Metric.PRICE_SALES: "capitalización ÷ ingresos",
    Metric.NET_MARGIN: "beneficio neto de la dominante ÷ ingresos × 100",
    Metric.NET_DEBT_EBITDA: "(deuda financiera − efectivo y equivalentes) ÷ EBITDA",
    Metric.INTEREST_COVERAGE: "EBIT ÷ gasto por intereses",
    Metric.DEBT_EQUITY: "deuda financiera ÷ patrimonio de la dominante",
    Metric.CURRENT_RATIO: "activo corriente ÷ pasivo corriente",
    Metric.QUICK_RATIO: "(activo corriente − existencias) ÷ pasivo corriente",
    Metric.PRICE_BOOK: "capitalización ÷ patrimonio de la dominante",
    Metric.PEG_RATIO: "PER previsto ÷ crecimiento porcentual del BPA entre los dos ejercicios previstos",
    Metric.DILUTED_SHARES_GROWTH: "(media de acciones diluidas del ejercicio ÷ la del anterior − 1) × 100",
}
MULTIPLES = {
    Metric.HISTORICAL_PE, Metric.FORWARD_PE, Metric.EV_EBITDA, Metric.PRICE_SALES, Metric.NET_DEBT_EBITDA,
    Metric.INTEREST_COVERAGE, Metric.DEBT_EQUITY, Metric.CURRENT_RATIO, Metric.QUICK_RATIO, Metric.PRICE_BOOK,
    Metric.PEG_RATIO,
}
PRICED = {
    Metric.MARKET_CAP, Metric.ENTERPRISE_VALUE, Metric.HISTORICAL_PE, Metric.FORWARD_PE, Metric.EV_EBITDA,
    Metric.PRICE_SALES, Metric.PRICE_BOOK, Metric.PEG_RATIO,
}


class Missing(Exception):
    """Motivo y estado por el que un indicador queda sin valor."""

    def __init__(self, reason: str, status: str = "not_found"):
        super().__init__(reason)
        self.status = status


@dataclass(frozen=True)
class Quote:
    """Precio en la moneda de presentación. `inputs` conserva el precio original y el FX."""

    value: Decimal
    currency: str
    day: date
    inputs: tuple[TraceInput, ...]


@dataclass(frozen=True)
class Estimate:
    year_end: date
    eps: Decimal
    source_id: str


@dataclass(frozen=True)
class Inputs:
    company_id: str
    accounts: Accounts | None
    accounts_source: SourceRecord
    sources: tuple[SourceRecord, ...]
    sector: str | None = None
    accounts_problem: str | None = None
    quote: Quote | None = None
    quote_problem: str | None = None
    estimates: tuple[Estimate, ...] = ()
    estimates_problem: str | None = None
    # None significa que no se han podido comprobar.
    splits: tuple[tuple[date, Decimal], ...] | None = None
    splits_source_id: str | None = None
    accounts_status: str = "not_found"
    quote_status: str = "not_found"
    estimates_status: str = "source_pending"
    sic: str | None = None
    cik: str | None = None
    # Acciones ordinarias que representa cada título cuyo precio se usa.
    receipt_ratio: Decimal = Decimal(1)
    share_note: str | None = None


@dataclass(frozen=True)
class Term:
    value: Decimal
    inputs: tuple[TraceInput, ...] = ()
    notes: tuple[str, ...] = ()

    def _with(self, other: "Term", value: Decimal) -> "Term":
        return Term(value, tuple(dict.fromkeys(self.inputs + other.inputs)),
                    tuple(dict.fromkeys(self.notes + other.notes)))

    def __add__(self, other: "Term") -> "Term":
        return self._with(other, self.value + other.value)

    def __sub__(self, other: "Term") -> "Term":
        return self._with(other, self.value - other.value)

    def __mul__(self, other: "Term") -> "Term":
        return self._with(other, self.value * other.value)

    def over(self, other: "Term", name: str, status: str = "not_found") -> "Term":
        if other.value <= 0:
            raise Missing(f"El múltiplo carece de sentido económico: {name} no es positivo", status)
        return self._with(other, self.value / other.value)

    def noted(self, note: str) -> "Term":
        return Term(self.value, self.inputs, self.notes + (note,))


HUNDRED = Term(Decimal(100))


class Calculator:
    def __init__(self, inputs: Inputs):
        self.data = inputs

    # Lectura de las cuentas

    @property
    def accounts(self) -> Accounts:
        if self.data.accounts is None:
            raise Missing(self.data.accounts_problem or "Sin cuentas anuales utilizables", self.data.accounts_status)
        return self.data.accounts

    def _term(self, fact: Fact) -> Term:
        return Term(fact.value, (TraceInput(
            concept=fact.concept, value=fact.value, unit=fact.unit, start=fact.start, end=fact.end,
            source_id=self.data.accounts_source.source_id,
        ),))

    def find(self, key: str, *, how: str = "year", unit: str | None = None) -> Term | None:
        accounts = self.accounts
        for concept in CONCEPTS[accounts.taxonomy][key]:
            if fact := getattr(accounts, how)(concept, unit or accounts.currency):
                return self._term(fact)
        return None

    def need(self, key: str, name: str, **options) -> Term:
        found = self.find(key, **options)
        if found is None:
            raise Missing(f"Las cuentas del ejercicio no publican {name} con un concepto reconocido")
        return found

    def growth(self, key: str, name: str, unit: str | None = None) -> Term:
        accounts = self.accounts
        unit = unit or accounts.currency
        for concept in CONCEPTS[accounts.taxonomy][key]:
            current = accounts.year(concept, unit)
            if current:
                prior = accounts.prior_year(concept, unit)
                if prior is None:
                    raise Missing(f"La misma presentación no incluye {name} del ejercicio anterior")
                ratio = self._term(current).over(self._term(prior), f"{name} del ejercicio anterior")
                return Term((ratio.value - 1) * 100, ratio.inputs)
        raise Missing(f"Las cuentas del ejercicio no publican {name} con un concepto reconocido")

    # Magnitudes intermedias

    def revenue(self) -> Term:
        return self.need("revenue", "los ingresos")

    def gross(self) -> Term:
        if found := self.find("gross"):
            return found
        cost = self.find("cost")
        if cost is None:
            raise Missing("Las cuentas del ejercicio no publican beneficio bruto ni coste de ventas")
        return (self.revenue() - cost).noted("Beneficio bruto calculado como ingresos menos coste de ventas")

    def ebit(self) -> Term:
        if found := self.find("ebit"):
            return found
        pretax, interest, income = self.find("pretax"), self.find("interest"), self.find("finance_income")
        net = self.find("net_interest")
        # Un neto positivo puede ser un error de signo del emisor: solo se admite como gasto neto.
        if (pretax and net and (interest is None or income is None) and net.value <= 0
                and (interest is None or -net.value <= interest.value)):
            return (pretax - net).noted("EBIT calculado como resultado antes de impuestos sin el interés neto")
        if pretax is None or interest is None:
            raise Missing("Las cuentas del ejercicio no publican resultado de explotación ni datos para deducirlo")
        if income is None:
            raise Missing("Sin resultado de explotación publicado y sin ingresos financieros para deducirlo")
        return (pretax + interest - income).noted(
            "EBIT calculado como resultado antes de impuestos más intereses menos ingresos financieros")

    def ebitda(self) -> Term:
        ebit = self.ebit()
        if found := self.find("da"):
            return ebit + found
        if found := self.find("da_impairment"):
            return (ebit + found).noted("La depreciación y amortización publicada incluye deterioros")
        depreciation, amortization = self.find("depreciation"), self.find("amortization")
        if depreciation is None:
            raise Missing("Las cuentas del ejercicio no publican la depreciación y amortización")
        if amortization is None:
            return (ebit + depreciation).noted("Amortización de intangibles sin publicar por separado")
        return ebit + depreciation + amortization

    def debt(self) -> Term:
        """Préstamos, valores de deuda y, con NIIF, arrendamientos. Una deuda reconocida a medias no vale."""
        if found := self.find("debt_total", how="instant"):
            return self._leases(found)
        long = self._joined(self.find("debt_long", how="instant"), self.find("bonds_long", how="instant"))
        total = self.find("debt_long_total", how="instant")
        current = self.find("debt_current", how="instant")
        short = self.find("debt_short", how="instant")
        if current is None:
            portion = self.find("debt_current_portion", how="instant")
            current = self._joined(self._joined(portion, short), self.find("bonds_current", how="instant"))
        if long is not None and current is None and total is None:
            if due := self.find("debt_next_year", how="instant"):
                current = due.noted("Parte corriente de la deuda tomada de los vencimientos a doce meses")
        if total is not None and (long is None or total.value >= long.value and current is None):
            # El total a largo plazo ya incluye su parte corriente.
            return self._leases(total + short if short is not None else total)
        if long is None and current is None:
            raise Missing("Las cuentas del ejercicio no publican deuda financiera con un concepto reconocido")
        if long is None or current is None:
            part = "corto" if long is None else "largo"
            raise Missing(f"Solo se reconoce la deuda a {part} plazo: no basta para conocer el total")
        return self._leases(long + current)

    @staticmethod
    def _joined(first: Term | None, second: Term | None) -> Term | None:
        """Suma dos líneas. Un mismo importe con dos etiquetas cuenta una vez."""
        if first is None or second is None:
            return first or second
        return second if first.value == second.value else first + second

    def _leases(self, debt: Term) -> Term:
        if self.accounts.taxonomy != "ifrs-full":
            return debt
        leases = self.find("lease_total", how="instant") or self._joined(
            self.find("lease_long", how="instant"), self.find("lease_current", how="instant"))
        if leases is None:
            return debt.noted("Sin pasivos por arrendamiento etiquetados")
        return (debt + leases).noted("Incluye pasivos por arrendamiento")

    def cash(self) -> Term:
        if found := self.find("cash", how="instant"):
            return found
        if found := self.find("cash_restricted", how="instant"):
            return found.noted("El efectivo publicado incluye efectivo restringido")
        return self.need("cash", "el efectivo y equivalentes", how="instant")

    def equity(self) -> Term:
        if found := self.find("equity", how="instant"):
            return found
        total = self.need("equity_total", "el patrimonio de la dominante", how="instant")
        if minority := self.find("minority", how="instant"):
            return (total - minority).noted("Patrimonio total menos minoritarios")
        return total.noted("Patrimonio total, sin minoritarios etiquetados")

    def eps(self) -> Term:
        unit = f"{self.accounts.currency}/shares"
        if found := self.find("eps", unit=unit):
            return found
        if found := self.find("eps_continuing", unit=unit):
            return found.noted("BPA diluido de operaciones continuadas, el único publicado")
        raise Missing("Las cuentas del ejercicio no publican un BPA diluido único")

    # Mercado

    def price(self) -> Term:
        self.accounts  # Sin cuentas, ese es el motivo que procede mostrar.
        if self.data.quote is None:
            raise Missing(self.data.quote_problem or "Sin precio utilizable al corte", self.data.quote_status)
        return Term(self.data.quote.value, self.data.quote.inputs)

    def shares(self) -> Term:
        """Títulos de la clase cotizada que representa la posición."""
        count = self._ordinary_shares()
        if self.data.receipt_ratio != 1:
            count = Term(count.value / self.data.receipt_ratio, count.inputs,
                         count.notes + (f"Cada certificado representa {self.data.receipt_ratio} acciones",))
        return count.noted(self.data.share_note) if self.data.share_note else count

    def _ordinary_shares(self) -> Term:
        accounts = self.accounts
        concepts = CONCEPTS[accounts.taxonomy]
        fact = accounts.latest_shares("EntityCommonStockSharesOutstanding")
        if fact:
            return self._shares_term(fact)
        # Sin total en la portada puede haber varias clases. Un BPA único acredita derechos económicos iguales.
        try:
            self.eps()
        except Missing:
            raise Missing("Sin recuento total de acciones: el emisor puede tener clases con derechos distintos") from None
        for concept in concepts["shares_outstanding"][1:]:
            if fact := accounts.latest_shares(concept):
                note = "Acciones en circulación según balance, con todas las clases al precio de la posición"
                if concept == "NumberOfSharesIssued":
                    note = "Acciones emitidas, sin descontar autocartera"
                return self._shares_term(fact).noted(note)
        for concept in concepts["shares_average"]:
            if fact := accounts.latest_shares(concept):
                return self._shares_term(fact).noted(
                    "Aproximación: media básica del último periodo publicado, a falta de un recuento total")
        return self._derived_shares()

    def _derived_shares(self) -> Term:
        """Beneficio de la dominante ÷ BPA básico. No sirve para medir el crecimiento de las acciones."""
        profit = self.find("net_income")
        eps = self.find("eps_basic", unit=f"{self.accounts.currency}/shares")
        if profit is None or eps is None or eps.value == 0 or profit.value / eps.value <= 0:
            raise Missing("Las cuentas no publican el número total de acciones en circulación")
        count = profit.over(eps, "el BPA básico") if eps.value > 0 else Term(
            profit.value / eps.value, profit.inputs + eps.inputs)
        return (count * self.split_factor(self.accounts.available_at.date())).noted(
            "Acciones derivadas del beneficio de la dominante entre el BPA básico, a falta de un recuento")

    def _shares_term(self, fact: Fact) -> Term:
        source = next((item.source_id for item in self.data.sources if item.source_id.endswith(fact.filing)),
                      self.data.accounts_source.source_id)
        term = self._term(fact)
        term = Term(term.value, (term.inputs[0].model_copy(update={"source_id": source}),))
        # El recuento de portada se refiere a su fecha; las demás cifras, a la de la presentación.
        cover = fact.concept == "EntityCommonStockSharesOutstanding"
        return term * self.split_factor(fact.end if cover else fact.available_at.date())

    def split_factor(self, basis: date) -> Term:
        """Acciones actuales por cada acción de la fecha del dato, según la fecha del precio."""
        if self.data.quote is None:
            return Term(Decimal(1))
        if self.data.splits is None:
            return Term(Decimal(1), notes=("Desdoblamientos sin comprobar",))
        day, factor, inputs = self.data.quote.day, Decimal(1), []
        for effective, ratio in self.data.splits:
            if basis < effective <= day or day < effective <= basis:
                factor = factor * ratio if effective <= day else factor / ratio
                inputs.append(TraceInput(concept="split_factor", value=ratio, unit="ratio", end=effective,
                                         source_id=self.data.splits_source_id))
        return Term(factor, tuple(inputs), ("Ajustado por desdoblamientos posteriores",) if inputs else ())

    def comparable_share(self) -> None:
        """Rechaza BPA y precio de acciones distintas si queda un desdoblamiento sin explicar."""
        average = self.find("diluted_shares", unit="shares")
        try:
            current = self.shares()
        except Missing:
            return
        if average and average.value > 0:
            expected = average.value * self.split_factor(self.accounts.available_at.date()).value
            if not SPLIT_RANGE[0] <= current.value * self.data.receipt_ratio / expected <= SPLIT_RANGE[1]:
                raise Missing("El número de acciones cambió tras el cierre: posible desdoblamiento sin reflejar en el BPA")

    def estimates(self) -> tuple[Term, Term | None, date, date | None]:
        """Primer ejercicio posterior al publicado y el siguiente."""
        end = self.accounts.year_end
        rows = sorted((row for row in self.data.estimates if (row.year_end - end).days > 180),
                      key=lambda row: row.year_end)
        if not rows or (rows[0].year_end - end).days > 550:
            raise Missing(self.data.estimates_problem or "Sin previsión de BPA para el ejercicio siguiente",
                          self.data.estimates_status)

        def term(row: Estimate) -> Term:
            return Term(row.eps, (TraceInput(
                concept="eps_estimate_average", value=row.eps, unit=f"{self.accounts.currency}/share",
                end=row.year_end, source_id=row.source_id,
            ),))

        second = next((row for row in rows[1:] if 300 <= (row.year_end - rows[0].year_end).days <= 430), None)
        return term(rows[0]), term(second) if second else None, rows[0].year_end, second.year_end if second else None

    # Indicadores

    def market_cap(self) -> Term:
        return self.price() * self.shares()

    def enterprise_value(self) -> Term:
        value = self.market_cap() + self.debt() - self.cash()
        for key, name in (("minority", "minoritarios"), ("preferred", "acciones preferentes")):
            found = self.find(key, how="instant")
            value = value + found if found else value.noted(f"Sin {name} en el balance")
        return value

    def revenue_growth(self) -> Term:
        return self.growth("revenue", "los ingresos")

    def _margin(self, part: Term) -> Term:
        return part.over(self.revenue(), "la cifra de ingresos") * HUNDRED

    def gross_margin(self) -> Term:
        return self._margin(self.gross())

    def ebitda_margin(self) -> Term:
        return self._margin(self.ebitda())

    def ebit_margin(self) -> Term:
        return self._margin(self.ebit())

    def net_margin(self) -> Term:
        return self._margin(self.need("net_income", "el beneficio neto"))

    def diluted_eps(self) -> Term:
        return self.eps()

    def historical_pe(self) -> Term:
        self.comparable_share()
        factor = self.split_factor(self.accounts.available_at.date())
        eps = self.eps()
        if self.data.receipt_ratio != 1:
            eps = Term(eps.value * self.data.receipt_ratio, eps.inputs, eps.notes)
        return (self.price() * factor).over(eps, "el BPA diluido", "not_applicable")

    def forward_pe(self) -> Term:
        price = self.price()
        if self.data.splits is None:
            price = price.noted("Desdoblamientos sin comprobar")
        return price.over(self.estimates()[0], "el BPA previsto", "not_applicable")

    def ev_ebitda(self) -> Term:
        return self.enterprise_value().over(self.ebitda(), "el EBITDA", "not_applicable")

    def price_sales(self) -> Term:
        return self.market_cap().over(self.revenue(), "la cifra de ingresos")

    def net_debt_ebitda(self) -> Term:
        return (self.debt() - self.cash()).over(self.ebitda(), "el EBITDA", "not_applicable")

    def interest_coverage(self) -> Term:
        interest = self.find("interest")
        if interest is None:
            if paid := self.find("interest_paid"):
                interest = Term(abs(paid.value), paid.inputs).noted("Intereses pagados en lugar del gasto devengado")
            else:
                interest = self.need("interest", "el gasto por intereses")
        if interest.value == 0 and self.debt().value == 0:
            raise Missing("Sin deuda ni intereses publicados como cero", "not_applicable")
        return self.ebit().over(interest, "el gasto por intereses")

    def debt_equity(self) -> Term:
        return self.debt().over(self.equity(), "el patrimonio", "not_applicable")

    def current_ratio(self) -> Term:
        return self.need("current_assets", "el activo corriente", how="instant").over(
            self.need("current_liabilities", "el pasivo corriente", how="instant"), "el pasivo corriente")

    def quick_ratio(self) -> Term:
        assets = self.need("current_assets", "el activo corriente", how="instant")
        inventory = self.find("inventory", how="instant")
        liquid = assets - inventory if inventory else assets.noted("Sin existencias en el balance")
        return liquid.over(self.need("current_liabilities", "el pasivo corriente", how="instant"),
                           "el pasivo corriente")

    def price_book(self) -> Term:
        return self.market_cap().over(self.equity(), "el patrimonio", "not_applicable")

    def peg_ratio(self) -> Term:
        first, second, *_ = self.estimates()
        if second is None:
            raise Missing("Sin previsión de BPA para el segundo ejercicio", "source_pending")
        ratio = second.over(first, "el BPA previsto", "not_applicable")
        growth = Term((ratio.value - 1) * 100, ratio.inputs)
        return self.forward_pe().over(growth, "el crecimiento previsto del BPA", "not_applicable")

    def diluted_shares_growth(self) -> Term:
        return self.growth("diluted_shares", "la media de acciones diluidas", unit="shares")

    # Presentación del resultado

    def _period(self, metric: Metric) -> str | None:
        if self.data.accounts is None:
            return None
        year = f"FY{self.data.accounts.year_end.year}"
        if metric in {Metric.MARKET_CAP, Metric.ENTERPRISE_VALUE}:
            return "spot"
        if metric in {Metric.FORWARD_PE, Metric.PEG_RATIO}:
            try:
                _, _, first, second = self.estimates()
            except Missing:
                return None
            if metric == Metric.FORWARD_PE:
                return f"spot/FY{first.year}E"
            return f"FY{first.year}E/FY{second.year}E" if second else None
        return f"spot/{year}" if metric in PRICED else year

    def _unit(self, metric: Metric) -> str | None:
        if metric in MULTIPLES:
            return "multiple"
        currency = self.data.accounts.currency if self.data.accounts else None
        if metric in {Metric.MARKET_CAP, Metric.ENTERPRISE_VALUE}:
            return currency
        if metric == Metric.DILUTED_EPS:
            return f"{currency}/share" if currency else None
        return "percent"

    def indicator(self, metric: Metric) -> tuple[IncomingIndicator, MetricTrace]:
        problem = term = None
        status = "value"
        kind = financial_kind(self.data.sic, self.data.accounts)
        try:
            if kind and metric in FINANCIAL_NOT_APPLICABLE:
                label = "banca" if kind == "banking" else "seguros"
                raise Missing(f"No aplica en {label}", "not_applicable")
            term = getattr(self, metric.value)()
        except Missing as error:
            problem, status = str(error), error.status
        except AccountsError as error:
            problem, status = str(error), "not_found"
        if status == "not_found" and self.data.accounts:
            checked = NOT_DISCLOSED.get((self.data.cik, self.data.accounts.year_end.year, metric))
            if checked:
                problem, status = checked, "not_disclosed"
        by_id = {source.source_id: source for source in (*self.data.sources, self.data.accounts_source)}
        used = [by_id[key] for key in dict.fromkeys(item.source_id for item in term.inputs)] if term else []
        records = used or [self.data.accounts_source]
        day = self.data.accounts.year_end if self.data.accounts else None
        if metric in PRICED:
            day = self.data.quote.day if self.data.quote else None
        published = [record.available_at for record in used]
        indicator = IncomingIndicator(
            company_id=self.data.company_id, metric=metric,
            value=_rounded(term.value, metric) if term else None, unit=self._unit(metric),
            period=self._period(metric), as_of=day, sector=self.data.sector,
            source=" + ".join(dict.fromkeys(record.label for record in records)),
            available_at=max(published) if published and all(published) else None,
            retrieved_at=max(record.retrieved_at for record in records), missing_reason=problem,
        )
        return indicator, MetricTrace(metric=metric, formula=FORMULAS[metric],
                                      inputs=term.inputs if term else (), notes=term.notes if term else (),
                                      status=status)


def _rounded(value: Decimal, metric: Metric) -> Decimal:
    if metric == Metric.DILUTED_EPS:
        return value
    step = AMOUNT_STEP if metric in {Metric.MARKET_CAP, Metric.ENTERPRISE_VALUE} else RATIO_STEP
    return value.quantize(step)


def calculate(inputs: Inputs) -> tuple[tuple[IncomingIndicator, ...], tuple[MetricTrace, ...]]:
    calculator = Calculator(inputs)
    with localcontext(_CONTEXT):
        rows = [calculator.indicator(metric) for metric in Metric]
    return tuple(row for row, _ in rows), tuple(trace for _, trace in rows)

