from django.db.models import Sum, Q, F, Value, DecimalField
from django.db.models.functions import Coalesce
from django.utils import timezone
from .models import Expense, ExpenseCategory
from .debt_service import ZERO, money

DEFAULT_CATEGORIES = ('Elektrik','Su','Doğalgaz','Temizlik','Personel','Bakım ve onarım','Asansör','Güvenlik','Sigorta','Demirbaş','Diğer')


def categories(site):
    return sorted(set(DEFAULT_CATEGORIES) | set(ExpenseCategory.objects.filter(site=site).values_list('name',flat=True)))


def expense_rows(site):
    return Expense.objects.filter(site=site).annotate(paid_amount=Coalesce(Sum('payments__amount',filter=Q(payments__cancelled_at__isnull=True)),Value(ZERO),output_field=DecimalField(max_digits=16,decimal_places=2))).annotate(remaining=F('amount')-F('paid_amount'))


def totals(rows):
    active = [e for e in rows if not e.cancelled_at]
    today=timezone.localdate()
    return dict(expense_total=money(sum((e.amount for e in active),ZERO)), expense_paid=money(sum((e.paid_amount for e in active),ZERO)), expense_remaining=money(sum((e.remaining for e in active),ZERO)), expense_late=money(sum((e.remaining for e in active if e.due_on<today),ZERO)))
