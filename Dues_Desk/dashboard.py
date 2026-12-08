"""Dashboard numbers for Dues Desk.

build(dues) takes the same list of dues the voice assistant keeps (app.py: session['dues']) and returns plain JSON
for the dashboard page. It only READS the data. Nothing here changes a due.

Only things that really exist are reported: pending, overdue, due soon, new promises, per-buyer totals.
A due marked as paid on the Invoices page leaves session['dues'] (see dashboard_extras.py), so it is no longer counted here.
There is no stored bank detail in the app yet, so the dashboard does not invent one.
"""
from datetime import datetime, timedelta

WEEKS_BACK, WEEKS_AHEAD = 2, 5  # the chart shows 8 one-week bars: 2 already late, this week, 5 coming


def _days(d, today):
    return (d.date() - today).days  # negative = late


def build(dues, now=None, payments=None):
    today = (now or datetime.now()).date()
    rows, buyers = [], {}

    for i, x in enumerate(dues, 1):
        left = _days(x['date'], today)
        status = 'overdue' if left < 0 else 'today' if left == 0 else 'soon' if left < 7 else 'later'
        np = x.get('new_promise')
        rows.append({
            'ref': f'DD-{i:03d}', 'buyer': x['buyer'], 'reason': x.get('reason') or '', 'amount': x['amount'],
            'date': x['date'].date().isoformat(), 'status': status, 'late': max(0, -left), 'in': max(0, left),
            'newPromise': np.date().isoformat() if np else None, 'replied': bool(x.get('replied')), 'sample': bool(x.get('sample')),
        })
        b = buyers.setdefault(x['buyer'], {'buyer': x['buyer'], 'amount': 0, 'count': 0, 'late': 0})
        b['amount'] += x['amount']; b['count'] += 1; b['late'] = max(b['late'], -left if left < 0 else 0)

    def part(pred):
        sel = [r for r in rows if pred(r)]
        return {'amount': sum(r['amount'] for r in sel), 'count': len(sel), 'buyers': len({r['buyer'] for r in sel}), 'maxLate': max([r['late'] for r in sel], default=0)}

    total = sum(r['amount'] for r in rows)

    # same rule the voice assistant uses for "who should I remind first": biggest amount x days late
    late = [r for r in rows if r['status'] == 'overdue']
    chase = None
    if late:
        top = max(late, key=lambda r: r['amount'] * (r['late'] + 1))
        chase = {'buyer': top['buyer'], 'amount': top['amount'], 'late': top['late'], 'tone': 'final' if top['late'] >= 7 else 'firm' if top['late'] >= 3 else 'gentle'}

    # one bar per week of promised payment dates: week -2 .. week +5, older/newer dues are folded into the first/last bar
    weeks = []
    for w in range(-WEEKS_BACK, WEEKS_AHEAD + 1):
        start = today + timedelta(days=7 * w)
        weeks.append({'start': start.isoformat(), 'amount': 0, 'count': 0, 'overdue': w < 0,
                      'edge': 'before' if w == -WEEKS_BACK else 'after' if w == WEEKS_AHEAD else None})
    for x in dues:
        w = min(WEEKS_AHEAD, max(-WEEKS_BACK, _days(x['date'], today) // 7))  # floor division: day -1..-7 -> week -1
        bar = weeks[w + WEEKS_BACK]; bar['amount'] += x['amount']; bar['count'] += 1

    for b in buyers.values():
        b['share'] = round(b['amount'] / total, 4) if total else 0

    replied = [r for r in rows if r['replied'] and r['newPromise']]
    return {
        'asOf': datetime.now().isoformat(timespec='seconds'),
        'today': today.isoformat(),
        'total': {'amount': total, 'count': len(rows), 'buyers': len(buyers)},
        'overdue': part(lambda r: r['status'] == 'overdue'),
        'week': part(lambda r: r['status'] in ('today', 'soon')),   # today .. 6 days ahead
        'later': part(lambda r: r['status'] == 'later'),
        'promises': {'amount': sum(r['amount'] for r in replied), 'count': len(replied)},
        'chase': chase,
        'weeks': weeks,
        'byBuyer': sorted(buyers.values(), key=lambda b: -b['amount']),
        'rows': sorted(rows, key=lambda r: r['date']),  # oldest promise first, like the voice page
        # Where buyers pay you: what you saved on the Manage page (dashboard_more.payments). Without it, only the demo UPI id.
        'payments': payments or {'upi': {'status': 'demo', 'id': 'demo@upi'}, 'bank': {'status': 'missing'}, 'qr': {'status': 'missing'}, 'ready': 0},
    }
