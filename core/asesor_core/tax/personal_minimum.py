"""Personal and family minimum (Ley 35/2006, arts. 56-61), state amounts.

The minimum is the sum of the taxpayer's own minimum (art. 57), the minimums for
descendants (art. 58) and ascendants (art. 59), and the disability minimum (art. 60). Ages
and circumstances are those on 31 December of the tax year (art. 61.3.ª).

Who qualifies is partly checked here (ages and degree of disability) and partly left to the
caller: only dependants who live with the taxpayer and have annual income of 8,000 € or less
must be listed (arts. 58.1 and 59.1), and none who file a return with income above 1,800 €
(art. 61.2.ª). When several taxpayers share a dependant, `share` is each one's part
(art. 61.1.ª). Not modelled: the amounts for a dependant who died during the year
(art. 61.4.ª), the increase for adoption or fostering regardless of age (art. 58.2) and the
regional amounts (art. 56.3).
"""

from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field

from asesor_core.tax.savings_tax import MinimumParams, TaxRules, default_tax_rules

_ZERO = Decimal(0)


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class Person(_Frozen):
    """Age on 31 December and degree of disability (0 if none) of a person."""

    age: int = Field(ge=0, le=130)
    disability_pct: int = Field(default=0, ge=0, le=100)
    needs_assistance: bool = False


class Dependant(Person):
    """A descendant or ascendant; `share` is the part of their minimum for this taxpayer."""

    share: Decimal = Field(default=Decimal(1), gt=0, le=1)


class Household(_Frozen):
    taxpayer: Person
    descendants: tuple[Dependant, ...] = ()
    ascendants: tuple[Dependant, ...] = ()


def _disability_minimum(person: Person, params: MinimumParams) -> Decimal:
    if person.disability_pct < params.disability_degree_pct:
        return _ZERO
    severe = person.disability_pct >= params.severe_disability_degree_pct
    amount = params.severe_disability if severe else params.disability
    if person.needs_assistance or severe:
        amount += params.assistance
    return amount


def _is_disabled(person: Person, params: MinimumParams) -> bool:
    return person.disability_pct >= params.disability_degree_pct


def _qualifying_descendants(household: Household, params: MinimumParams) -> list[Dependant]:
    """Descendants under the age limit or with a disability, oldest first (art. 58.1)."""
    qualifying = [
        child
        for child in household.descendants
        if child.age < params.descendant_age_limit or _is_disabled(child, params)
    ]
    return sorted(qualifying, key=lambda child: child.age, reverse=True)


def _qualifying_ascendants(household: Household, params: MinimumParams) -> list[Dependant]:
    """Ascendants of the senior age or over, or with a disability (art. 59.1)."""
    return [
        parent
        for parent in household.ascendants
        if parent.age >= params.senior_age or _is_disabled(parent, params)
    ]


def personal_family_minimum(
    household: Household, tax_year: int, rules: TaxRules | None = None
) -> Decimal:
    """State personal and family minimum of the taxpayer in `tax_year`, in euros.

    Descendants are numbered from the oldest (the first gets the first amount, the fourth
    and following the last one). Dependants who do not qualify by age or disability add
    nothing.
    """
    params = (rules or default_tax_rules()).scale(tax_year).personal_minimum
    taxpayer = household.taxpayer

    total = params.taxpayer
    if taxpayer.age >= params.senior_age:
        total += params.senior_increase
    if taxpayer.age >= params.elderly_age:
        total += params.elderly_increase
    total += _disability_minimum(taxpayer, params)

    amounts = params.descendants
    for order, child in enumerate(_qualifying_descendants(household, params)):
        amount = amounts[min(order, len(amounts) - 1)]
        if child.age < params.young_child_age_limit:
            amount += params.young_child_increase
        total += (amount + _disability_minimum(child, params)) * child.share

    for parent in _qualifying_ascendants(household, params):
        amount = params.ascendant
        if parent.age >= params.elderly_age:
            amount += params.ascendant_elderly_increase
        total += (amount + _disability_minimum(parent, params)) * parent.share

    return total
