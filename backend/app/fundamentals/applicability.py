"""Reglas escritas de «no aplicable». Un dato ausente nunca basta para declarar que algo no aplica."""

from .contracts import Metric
from .facts import Accounts


APPLICABILITY_VERSION = "applicability-2"
# Sin sentido para una entidad que capta depósitos o vende seguros.
FINANCIAL_NOT_APPLICABLE = frozenset({
    Metric.GROSS_MARGIN, Metric.EBITDA_MARGIN, Metric.EBIT_MARGIN, Metric.ENTERPRISE_VALUE, Metric.EV_EBITDA,
    Metric.NET_DEBT_EBITDA, Metric.INTEREST_COVERAGE, Metric.DEBT_EQUITY, Metric.CURRENT_RATIO, Metric.QUICK_RATIO,
})
SECTOR_FACTS = {
    "banking": {"Deposits", "InterestBearingDepositLiabilities", "InterestAndDividendIncomeOperating",
                "DepositsFromCustomers", "DepositsFromBanks"},
    "insurance": {"PremiumsEarnedNet", "LiabilityForClaimsAndClaimsAdjustmentExpense", "InsuranceRevenue",
                  "InsuranceContractsIssuedThatAreLiabilities"},
}
SIC_RANGES = {"banking": range(6000, 6200), "insurance": range(6300, 6400)}
# Ausencias comprobadas a mano en el informe original: (CIK, ejercicio, indicador).
NOT_DISCLOSED = {
    ("0000320193", 2026, Metric.INTEREST_COVERAGE): "Apple no publica el gasto por intereses en sus cuentas de 2026",
}


def financial_kind(sic: str | None, accounts: Accounts | None) -> str | None:
    """Banca o seguros: código SIC contrastado con partidas propias. ESEF no trae sector."""
    if accounts is None:
        return None
    for kind, concepts in SECTOR_FACTS.items():
        has_facts = bool(concepts & accounts.facts.keys())
        if sic and sic.isdigit():
            # Intermediarios bursátiles que captan depósitos, como Goldman Sachs o Schwab.
            if kind == "banking" and int(sic) == 6211 and "Deposits" in accounts.facts:
                return kind
            if int(sic) in SIC_RANGES[kind] and has_facts:
                return kind
        # Sin código, además de las partidas hace falta un balance sin separación corriente.
        elif accounts.taxonomy == "ifrs-full" and has_facts and "CurrentAssets" not in accounts.facts:
            return kind
    return None
